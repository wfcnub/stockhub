"""Backfill and incremental post-sync signal persistence pipeline (#132)."""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import NamedTuple

from sqlalchemy import create_engine, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.detectors import (
    DetectedSignal,
    Direction,
    MarketBar,
    SignalDetector,
    list_detectors,
    resolve_detector_spec,
    stream_ticker_bars,
)
from app.detectors.loader import select_ticker_ids
from app.evaluation.loader import _normalize_requested_symbols
from app.markets import FeeProfile, resolve_fee_profile
from app.models.price import DailyPrice
from app.models.signal import SignalEvent, SignalOutcome
from app.models.ticker import Ticker, in_index
from app.signals.grader import (
    GradedOutcome,
    grade_signal_horizon,
    grade_signal_horizons,
)
from app.signals.stats import (
    DEFAULT_BOOTSTRAP_SAMPLES,
    DEFAULT_BOOTSTRAP_SEED,
    rebuild_bucket_stats,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PipelineSummary:
    """Counts and wall-clock timing for a backfill or incremental update run."""

    tickers_processed: int
    events_inserted: int
    outcomes_inserted: int
    outcomes_resolved: int
    bucket_rows_rebuilt: int
    elapsed_seconds: float
    tickers_backfilled: int = 0  # full-history scans done inside a daily update (#374)
    tickers_waiting: int = 0  # new tickers over the limit, left for the next run


def _resolve_detectors(detector_ids: Sequence[str] | None) -> list[SignalDetector]:
    if not detector_ids:
        return list_detectors()
    # "id" resolves the default version; "id@version" a specific one (#187).
    return [resolve_detector_spec(spec) for spec in detector_ids]


def _required_inputs(detectors: Sequence[SignalDetector]) -> frozenset[str]:
    merged: set[str] = set()
    for det in detectors:
        merged.update(det.required_inputs)
    return frozenset(merged) if merged else frozenset({"ohlcv"})


def _upsert_events_and_grade(
    db: Session,
    *,
    ticker_id: int,
    fee: FeeProfile,
    bars: Sequence[MarketBar],
    detector: SignalDetector,
    signals: Sequence[DetectedSignal],
    now: datetime,
) -> tuple[int, int, int]:
    """Insert new events (ON CONFLICT DO NOTHING) and grade their horizons.

    Returns ``(events_inserted, outcomes_inserted, outcomes_resolved)``.
    """
    if not signals:
        return (0, 0, 0)

    fee_bps = fee.round_trip_bps
    horizons = detector.grading_config.horizons
    invalidation_rule = detector.grading_config.invalidation_rule

    events_inserted = 0
    outcomes_inserted = 0
    outcomes_resolved = 0

    for sig in signals:
        stmt = (
            pg_insert(SignalEvent)
            .values(
                ticker_id=ticker_id,
                detector_id=sig.detector_id,
                detector_version=sig.detector_version,
                params_hash=sig.params_hash,
                dedup_key=sig.dedup_key,
                signal_date=sig.signal_date,
                direction=sig.direction,
                sub_type=sig.sub_type,
                entry_price=sig.entry_price,
                invalidation_level=sig.invalidation_level,
                target_level=sig.target_level,
                geometry=sig.geometry,
                context=sig.context,
                bucket=sig.bucket,
            )
            .on_conflict_do_nothing(constraint="uq_signal_events_natural_key")
            .returning(SignalEvent.id)
        )
        new_id = db.execute(stmt).scalar_one_or_none()
        if new_id is not None:
            events_inserted += 1
            event_id = int(new_id)
        else:
            existing_id = db.execute(
                select(SignalEvent.id).where(
                    SignalEvent.ticker_id == ticker_id,
                    SignalEvent.detector_id == sig.detector_id,
                    SignalEvent.detector_version == sig.detector_version,
                    SignalEvent.params_hash == sig.params_hash,
                    SignalEvent.dedup_key == sig.dedup_key,
                )
            ).scalar_one()
            event_id = int(existing_id)

        graded = grade_signal_horizons(
            bars=bars,
            signal_index=sig.signal_index,
            direction=sig.direction,
            entry_price=sig.entry_price,
            invalidation_level=sig.invalidation_level,
            target_level=sig.target_level,
            horizons=horizons,
            fee_bps=fee_bps,
            invalidation_rule=invalidation_rule,
            now=now,
        )
        ins, res = _persist_outcomes(db, event_id=event_id, graded=graded, fee_profile=fee.name)
        outcomes_inserted += ins
        outcomes_resolved += res

    return (events_inserted, outcomes_inserted, outcomes_resolved)


def _persist_outcomes(
    db: Session,
    *,
    event_id: int,
    graded: Sequence[GradedOutcome],
    fee_profile: str | None = None,
) -> tuple[int, int]:
    """Insert missing outcome rows and update ONLY ``pending`` rows when resolved."""
    existing_by_h = {
        row.horizon_bars: row
        for row in db.execute(
            select(SignalOutcome).where(SignalOutcome.event_id == event_id)
        ).scalars()
    }

    inserted = 0
    resolved = 0
    for g in graded:
        existing = existing_by_h.get(g.horizon_bars)
        if existing is None:
            db.add(
                SignalOutcome(
                    event_id=event_id,
                    horizon_bars=g.horizon_bars,
                    status=g.status,
                    raw_return_pct=g.raw_return_pct,
                    net_return_pct=g.net_return_pct,
                    exit_return_pct=g.exit_return_pct,
                    exit_bar=g.exit_bar,
                    fee_bps=g.fee_bps,
                    fee_profile=fee_profile,
                    mfe_pct=g.mfe_pct,
                    mae_pct=g.mae_pct,
                    bars_to_invalidation=g.bars_to_invalidation,
                    target_hit=g.target_hit,
                    bars_to_target=g.bars_to_target,
                    resolved_at=g.resolved_at,
                )
            )
            inserted += 1
            if g.status != "pending":
                resolved += 1
        elif existing.status == "pending" and g.status != "pending":
            existing.status = g.status
            existing.raw_return_pct = g.raw_return_pct
            existing.net_return_pct = g.net_return_pct
            existing.exit_return_pct = g.exit_return_pct
            existing.exit_bar = g.exit_bar
            existing.fee_bps = g.fee_bps
            existing.fee_profile = fee_profile
            existing.mfe_pct = g.mfe_pct
            existing.mae_pct = g.mae_pct
            existing.bars_to_invalidation = g.bars_to_invalidation
            existing.target_hit = g.target_hit
            existing.bars_to_target = g.bars_to_target
            existing.resolved_at = g.resolved_at
            resolved += 1

    return (inserted, resolved)


def _grade_pending_for_ticker(
    db: Session,
    *,
    ticker_id: int,
    fee: FeeProfile,
    bars: Sequence[MarketBar],
    detectors_by_id: dict[str, SignalDetector],
    now: datetime,
) -> int:
    """Re-grade all ``pending`` outcomes for ``ticker_id`` using ``bars``.

    Never modifies already-resolved rows.
    """
    pending_rows = db.execute(
        select(SignalOutcome, SignalEvent)
        .join(SignalEvent, SignalEvent.id == SignalOutcome.event_id)
        .where(
            SignalEvent.ticker_id == ticker_id,
            SignalOutcome.status == "pending",
        )
    ).all()
    if not pending_rows:
        return 0

    date_to_idx: dict[date, int] = {b.date: idx for idx, b in enumerate(bars)}
    fee_bps = fee.round_trip_bps
    resolved_count = 0

    for outcome, event in pending_rows:
        sig_idx = date_to_idx.get(event.signal_date)
        if sig_idx is None:
            continue
        det = detectors_by_id.get(event.detector_id)
        inv_rule = det.grading_config.invalidation_rule if det is not None else "close_beyond_level"
        direction: Direction = "bearish" if event.direction == "bearish" else "bullish"

        g = grade_signal_horizon(
            bars=bars,
            signal_index=sig_idx,
            direction=direction,
            entry_price=event.entry_price,
            invalidation_level=event.invalidation_level,
            target_level=event.target_level,
            horizon_bars=outcome.horizon_bars,
            fee_bps=fee_bps,
            invalidation_rule=inv_rule,
            now=now,
        )
        if g.status != "pending":
            outcome.status = g.status
            outcome.raw_return_pct = g.raw_return_pct
            outcome.net_return_pct = g.net_return_pct
            outcome.exit_return_pct = g.exit_return_pct
            outcome.exit_bar = g.exit_bar
            outcome.fee_bps = g.fee_bps
            outcome.fee_profile = fee.name
            outcome.mfe_pct = g.mfe_pct
            outcome.mae_pct = g.mae_pct
            outcome.bars_to_invalidation = g.bars_to_invalidation
            outcome.target_hit = g.target_hit
            outcome.bars_to_target = g.bars_to_target
            outcome.resolved_at = g.resolved_at
            resolved_count += 1

    return resolved_count


def _assign_tiers_safely(session_factory: sessionmaker[Session]) -> None:
    """Freeze liquidity/market-cap tiers on new events (#189); never fails the signal run."""
    from app.signals.tiers import assign_event_tiers

    try:
        with session_factory() as tier_db:
            tiered = assign_event_tiers(tier_db)
            tier_db.commit()
        if tiered:
            logger.info("Signal tiers assigned: events=%d", tiered)
    except Exception:
        logger.exception("Signal tier assignment failed; events stay untiered until the next run")


class _ScanCounts(NamedTuple):
    tickers: int = 0
    events_inserted: int = 0
    outcomes_inserted: int = 0
    outcomes_resolved: int = 0


def _scan_full_history(
    session_factory: sessionmaker[Session],
    *,
    detector_ids: Sequence[str] | None,
    now: datetime,
    chunk_size: int,
    index_code: str | None = None,
    symbols: Sequence[str] | None = None,
    ticker_ids: Sequence[int] | None = None,
    active_only: bool = False,
) -> _ScanCounts:
    """Scan, store and grade the selected tickers one at a time; commit every ``chunk_size``."""
    detectors = _resolve_detectors(detector_ids)
    bars_for_all = _bars_for_all_detectors(detectors)
    tickers_processed = 0
    events_inserted = 0
    outcomes_inserted = 0
    outcomes_resolved = 0

    with session_factory() as read_db, session_factory() as write_db:
        for batch in stream_ticker_bars(
            read_db,
            index_code=index_code,
            symbols=symbols,
            ticker_ids=ticker_ids,
            active_only=active_only,
            required_inputs=_required_inputs(detectors),
            read_only=True,
        ):
            tickers_processed += 1
            if batch.bars:
                for det in detectors:
                    if len(batch.bars) < det.min_bars:
                        continue
                    signals = det.scan(batch.bars)
                    ev_ins, out_ins, out_res = _upsert_events_and_grade(
                        write_db,
                        ticker_id=batch.ticker_id,
                        fee=resolve_fee_profile(batch.exchange, batch.asset_class),
                        bars=batch.bars,
                        detector=det,
                        signals=signals,
                        now=now,
                    )
                    events_inserted += ev_ins
                    outcomes_inserted += out_ins
                    outcomes_resolved += out_res
                if not detector_ids and len(batch.bars) >= bars_for_all:
                    write_db.execute(
                        update(Ticker)
                        .where(Ticker.id == batch.ticker_id)
                        .values(signals_backfilled_at=now)
                    )

            if tickers_processed % max(1, chunk_size) == 0:
                write_db.commit()
                write_db.expire_all()
                logger.info(
                    "Signal backfill progress: tickers=%d events_inserted=%d outcomes=%d",
                    tickers_processed,
                    events_inserted,
                    outcomes_inserted,
                )

        write_db.commit()
        write_db.expire_all()

    return _ScanCounts(tickers_processed, events_inserted, outcomes_inserted, outcomes_resolved)


_WORKER_FACTORY: sessionmaker[Session] | None = None


def _init_worker(url: str) -> None:
    global _WORKER_FACTORY
    _WORKER_FACTORY = sessionmaker(create_engine(url))


def _scan_worker(
    ticker_ids: list[int], detector_ids: Sequence[str] | None, now: datetime
) -> _ScanCounts:
    assert _WORKER_FACTORY is not None
    return _scan_full_history(
        _WORKER_FACTORY,
        ticker_ids=ticker_ids,
        detector_ids=detector_ids,
        now=now,
        chunk_size=len(ticker_ids),
    )


def _scan_in_processes(
    session_factory: sessionmaker[Session],
    ticker_ids: list[int],
    *,
    detector_ids: Sequence[str] | None,
    now: datetime,
    chunk_size: int,
    workers: int,
) -> _ScanCounts:
    """``_scan_full_history`` over worker processes, each with its own database connection.

    One task is one chunk of tickers and one commit. The first failed task stops the job: tasks
    not started yet are dropped and the error is raised. Stored chunks stay, as in a run with one
    process, and a rerun adds no duplicates.
    """
    size = max(1, min(chunk_size, math.ceil(len(ticker_ids) / (workers * 4))))
    chunks = [ticker_ids[i : i + size] for i in range(0, len(ticker_ids), size)]
    url = session_factory.kw["bind"].url.render_as_string(hide_password=False)
    total = _ScanCounts()
    with ProcessPoolExecutor(workers, initializer=_init_worker, initargs=(url,)) as pool:
        futures = [pool.submit(_scan_worker, chunk, detector_ids, now) for chunk in chunks]
        try:
            for future in as_completed(futures):
                total = _ScanCounts(*map(sum, zip(total, future.result(), strict=True)))
                logger.info(
                    "Signal backfill progress: tickers=%d/%d events_inserted=%d outcomes=%d",
                    total.tickers,
                    len(ticker_ids),
                    total.events_inserted,
                    total.outcomes_inserted,
                )
        except BaseException:
            pool.shutdown(cancel_futures=True)  # waits for the running tasks
            raise
    return total


def backfill_signals(
    session_factory: sessionmaker[Session],
    *,
    index_code: str | None = None,
    symbols: Sequence[str] | None = None,
    ticker_ids: Sequence[int] | None = None,
    detector_ids: Sequence[str] | None = None,
    active_only: bool = False,
    chunk_size: int = 25,
    workers: int = 1,
    rebuild_stats: bool = True,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
    n_bootstrap: int = DEFAULT_BOOTSTRAP_SAMPLES,
) -> PipelineSummary:
    """Stream tickers one at a time, run full-history scans, grade outcomes, and rebuild stats.

    A scan with every detector also marks the ticker as done (``signals_backfilled_at``), once it
    has enough bars for all of them. ``workers`` above 1 splits the scan over that many processes
    (#376); tiers and stats run once, after all of them.
    """
    if workers < 1:
        raise ValueError("workers must be at least 1")
    t0 = time.perf_counter()
    detectors = _resolve_detectors(detector_ids)
    now = datetime.now(timezone.utc)
    if workers == 1:
        counts = _scan_full_history(
            session_factory,
            index_code=index_code,
            symbols=symbols,
            ticker_ids=ticker_ids,
            active_only=active_only,
            detector_ids=detector_ids,
            now=now,
            chunk_size=chunk_size,
        )
    else:
        with session_factory() as db:
            selected = select_ticker_ids(
                db,
                index_code=index_code,
                symbols=symbols,
                ticker_ids=ticker_ids,
                active_only=active_only,
            )
        counts = _scan_in_processes(
            session_factory,
            selected,
            detector_ids=detector_ids,
            now=now,
            chunk_size=chunk_size,
            workers=workers,
        )

    _assign_tiers_safely(session_factory)

    bucket_rows = 0
    if rebuild_stats:
        with session_factory() as stats_db:
            bucket_rows = rebuild_bucket_stats(
                stats_db,
                detector_ids=[d.id for d in detectors],
                seed=seed,
                n_bootstrap=n_bootstrap,
            )

    elapsed = time.perf_counter() - t0
    return PipelineSummary(
        tickers_processed=counts.tickers,
        events_inserted=counts.events_inserted,
        outcomes_inserted=counts.outcomes_inserted,
        outcomes_resolved=counts.outcomes_resolved,
        bucket_rows_rebuilt=bucket_rows,
        elapsed_seconds=elapsed,
    )


def _bars_for_all_detectors(detectors: Sequence[SignalDetector]) -> int:
    return max((d.min_bars for d in detectors), default=1)


def _split_new_tickers(
    db: Session,
    *,
    index_code: str | None,
    symbols: Sequence[str] | None,
    bars_for_all: int,
    limit: int,
) -> tuple[list[int], list[int]]:
    """``(scan_now, waiting)``: active tickers with bars but no full-history scan yet (#374).

    A ticker too young for every detector is scanned in full on each run until it has enough
    bars. That costs less than the normal daily scan, so it does not count towards ``limit``.
    """
    stmt = (
        select(Ticker.id, func.count(DailyPrice.id))
        .join(DailyPrice, DailyPrice.ticker_id == Ticker.id)
        .where(
            Ticker.is_active.is_(True),
            Ticker.signals_backfilled_at.is_(None),
            DailyPrice.high.isnot(None),
            DailyPrice.low.isnot(None),
            DailyPrice.close.isnot(None),
        )
        .group_by(Ticker.id)
        .order_by(Ticker.symbol, Ticker.id)
    )
    if index_code is not None:
        stmt = stmt.where(in_index(index_code))
    if symbols:
        wanted = _normalize_requested_symbols(db, symbols, index_code=index_code)
        stmt = stmt.where(Ticker.symbol.in_(wanted))
    rows = db.execute(stmt).all()
    young = [ticker_id for ticker_id, bars in rows if bars < bars_for_all]
    full = [ticker_id for ticker_id, bars in rows if bars >= bars_for_all]
    return young + full[:limit], full[limit:]


# Minimum trailing bars an incremental pass re-scans for detectors that read the home-index
# close, which can post a day or more after the ticker's own bar (#268).
INDEX_RESCAN_BARS = 10


def run_incremental_signal_update(
    session_factory: sessionmaker[Session],
    *,
    index_code: str | None = None,
    symbols: Sequence[str] | None = None,
    detector_ids: Sequence[str] | None = None,
    extra_bars: int = 10,
    chunk_size: int = 25,
    rebuild_stats: bool = True,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
    n_bootstrap: int = DEFAULT_BOOTSTRAP_SAMPLES,
) -> PipelineSummary:
    """Post-sync incremental pass: scan trailing lookback windows and grade pending outcomes.

    A ticker without a full-history scan gets that first (#374): a trailing scan would stamp
    patterns that started earlier with today's date. Over ``SIGNAL_BACKFILL_MAX_TICKERS`` the
    rest waits for the next run and is only graded, not scanned.

    With ``index_code`` or ``symbols`` only the stats those tickers feed are rebuilt (#363).
    """
    t0 = time.perf_counter()
    detectors = _resolve_detectors(detector_ids)
    detectors_by_id = {d.id: d for d in detectors}
    req_inputs = _required_inputs(detectors)
    max_lookback = max((d.lookback_bars for d in detectors), default=120)
    max_horizon = max(
        (max(d.grading_config.horizons) for d in detectors),
        default=60,
    )
    # Load enough trailing bars to both scan the last `extra_bars` days AND resolve pending rows.
    # Detectors that need the home-index close re-scan at least INDEX_RESCAN_BARS bars, so a
    # bar whose index close posted late is still picked up (#268).
    index_rescan = (
        INDEX_RESCAN_BARS if any("index_close" in d.required_inputs for d in detectors) else 1
    )
    limit_bars = max(max_lookback, max_horizon) + max(1, extra_bars, index_rescan)
    now = datetime.now(timezone.utc)

    with session_factory() as db:
        scan_now, waiting = _split_new_tickers(
            db,
            index_code=index_code,
            symbols=symbols,
            bars_for_all=_bars_for_all_detectors(detectors),
            limit=settings.SIGNAL_BACKFILL_MAX_TICKERS,
        )
    tickers_processed = 0
    events_inserted = 0
    outcomes_inserted = 0
    outcomes_resolved = 0
    if scan_now:
        full = backfill_signals(
            session_factory,
            ticker_ids=scan_now,
            detector_ids=detector_ids,
            active_only=True,
            chunk_size=1,
            rebuild_stats=False,
        )
        events_inserted = full.events_inserted
        outcomes_inserted = full.outcomes_inserted
        outcomes_resolved = full.outcomes_resolved
    if waiting:
        logger.warning(
            "%d new tickers wait for their first signal scan: over the limit of %d per run",
            len(waiting),
            settings.SIGNAL_BACKFILL_MAX_TICKERS,
        )
    no_trailing_scan = {*scan_now, *waiting}

    with session_factory() as read_db, session_factory() as write_db:
        for batch in stream_ticker_bars(
            read_db,
            index_code=index_code,
            symbols=symbols,
            active_only=True,
            required_inputs=req_inputs,
            limit_bars=limit_bars,
            read_only=True,
        ):
            tickers_processed += 1
            if batch.bars:
                for det in detectors if batch.ticker_id not in no_trailing_scan else ():
                    if len(batch.bars) < det.min_bars:
                        continue
                    rescan = max(1, extra_bars)
                    if "index_close" in det.required_inputs:
                        rescan = max(rescan, INDEX_RESCAN_BARS)
                    start_idx = max(0, len(batch.bars) - rescan)
                    signals = det.scan(batch.bars, start_idx=start_idx)
                    ev_ins, out_ins, out_res = _upsert_events_and_grade(
                        write_db,
                        ticker_id=batch.ticker_id,
                        fee=resolve_fee_profile(batch.exchange, batch.asset_class),
                        bars=batch.bars,
                        detector=det,
                        signals=signals,
                        now=now,
                    )
                    events_inserted += ev_ins
                    outcomes_inserted += out_ins
                    outcomes_resolved += out_res

                outcomes_resolved += _grade_pending_for_ticker(
                    write_db,
                    ticker_id=batch.ticker_id,
                    fee=resolve_fee_profile(batch.exchange, batch.asset_class),
                    bars=batch.bars,
                    detectors_by_id=detectors_by_id,
                    now=now,
                )

            if tickers_processed % max(1, chunk_size) == 0:
                write_db.commit()
                write_db.expire_all()

        write_db.commit()
        write_db.expire_all()

    _assign_tiers_safely(session_factory)

    bucket_rows = 0
    if rebuild_stats:
        with session_factory() as stats_db:
            changed = None
            if index_code is not None or symbols:
                # Also the stocks that left the index: the sync has just changed them.
                changed = select_ticker_ids(
                    stats_db, index_code=index_code, symbols=symbols, active_only=False
                )
            bucket_rows = rebuild_bucket_stats(
                stats_db,
                detector_ids=[d.id for d in detectors],
                changed_ticker_ids=changed,
                seed=seed,
                n_bootstrap=n_bootstrap,
            )

    elapsed = time.perf_counter() - t0
    return PipelineSummary(
        tickers_processed=tickers_processed,
        events_inserted=events_inserted,
        outcomes_inserted=outcomes_inserted,
        outcomes_resolved=outcomes_resolved,
        bucket_rows_rebuilt=bucket_rows,
        elapsed_seconds=elapsed,
        tickers_backfilled=len(scan_now),
        tickers_waiting=len(waiting),
    )
