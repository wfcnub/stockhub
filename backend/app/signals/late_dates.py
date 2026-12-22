"""In-place correction of late-dated signal events (#371).

When a ticker's first sync ran only a trailing-window scan before a full backfill, multi-bar
patterns (such as ``divergence`` and ``triangle``) were stamped on a later date than a
full-history scan emits, and ``ON CONFLICT DO NOTHING`` kept the late row.

Rules (Mirabel, 17 Dec 2026 decision on #371):
- Dry run by default; writing requires ``--write`` and the approved id list (#381).
- A write changes only ids that are both in the approved list and late in the current scan. Late
  ids outside the list are reported, never written.
- Update in place: ``signal_date``, fields derived from it (``direction``, ``sub_type``,
  ``entry_price``, ``invalidation_level``, ``target_level``, ``geometry``, ``context``, ``bucket``,
  ``liquidity_tier``, ``mcap_tier``), and all ``signal_outcomes`` rows for that event.
- Keep ``id``, ``created_at``, and ``dedup_key`` unchanged. Send no alerts.
- Never delete or alter rows that are missing from a full scan.
- ``IDX`` (JCI) rows are not rewritten until **all** late-dated ``IDX`` rows are more than
  ``min_idx_age_bars`` (default 20) trading bars old by their stored ``signal_date``. A run
  narrowed by ``symbols``, ``detector_ids`` or a non-JCI index never writes ``IDX`` rows,
  because it cannot see all of them.
- A write holds the sync lock of every affected index from the scan to the commit.
- A write logs the prior values of every changed row in the same transaction, so
  ``restore-late-dates`` can put them back (#381, ``late_date_restore``).
"""

from __future__ import annotations

import csv
import logging
import time
from collections import defaultdict
from collections.abc import Collection, Sequence
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.detectors import (
    DEFAULT_HORIZON,
    DetectedSignal,
    MarketBar,
    SignalDetector,
    resolve_detector_spec,
    stream_ticker_bars,
)
from app.markets import market_code, resolve_fee_profile
from app.models import Index, SignalEvent, SignalOutcome, Ticker, in_index
from app.rescale.repair import index_locks
from app.signals.grader import Direction, grade_signal_horizons
from app.signals.late_date_restore import log_fix, next_run_id
from app.signals.stats import (
    DEFAULT_BOOTSTRAP_SAMPLES,
    DEFAULT_BOOTSTRAP_SEED,
    rebuild_bucket_stats,
)
from app.signals.tiers import _tiers_for_exchange

logger = logging.getLogger(__name__)

DEFAULT_LATE_DETECTORS: tuple[str, ...] = ("divergence", "triangle")


@dataclass(frozen=True)
class LateDateCandidate:
    """One stored signal event whose full-history scan produces an earlier ``signal_date``."""

    event_id: int
    ticker_id: int
    symbol: str
    market: str
    exchange: str
    asset_class: str
    detector_id: str
    detector_version: str
    params_hash: str
    dedup_key: str
    old_date: date
    new_date: date
    bars_after_old_date: int
    signal: DetectedSignal


@dataclass(frozen=True)
class MissingSignal:
    """One stored signal event that a full-history scan does not find. Never changed here."""

    event_id: int
    symbol: str
    market: str
    detector_id: str
    detector_version: str
    dedup_key: str


class ApprovedListError(ValueError):
    """The approved id list is missing or unreadable; nothing was written."""


@dataclass
class _WorkerScanResult:
    tickers_scanned: int = 0
    events_checked: int = 0
    missing: list[MissingSignal] = field(default_factory=list)
    earlier_than_full_scan: int = 0
    candidates: list[LateDateCandidate] = field(default_factory=list)


@dataclass(frozen=True)
class LateDateSummary:
    """Counts-only report from ``fix_late_dates``."""

    dry_run: bool
    tickers_scanned: int
    events_checked: int
    late_found: int
    missing_from_full_scan: int
    earlier_than_full_scan: int
    idx_blocked: bool
    idx_late_count: int
    idx_min_bars_after: int | None
    eligible_count: int
    events_updated: int
    outcomes_updated: int
    outcomes_inserted: int
    run_id: int | None  # number of this write in signal_late_date_fixes
    bucket_rows_rebuilt: int
    elapsed_seconds: float
    candidates: list[LateDateCandidate] = field(default_factory=list)
    missing: list[MissingSignal] = field(default_factory=list)
    # Only filled when an approved list was given.
    not_approved: list[LateDateCandidate] = field(default_factory=list)
    approved_not_late: list[int] = field(default_factory=list)


def _scan_with_session(
    db: Session,
    ticker_ids: Sequence[int],
    detector_ids: Sequence[str],
) -> _WorkerScanResult:
    """Scan ``ticker_ids`` in one read-only session and collect late-dated events."""
    result = _WorkerScanResult()
    if not ticker_ids:
        return result

    stored_rows = db.execute(
        select(
            SignalEvent.id,
            SignalEvent.ticker_id,
            SignalEvent.detector_id,
            SignalEvent.detector_version,
            SignalEvent.params_hash,
            SignalEvent.dedup_key,
            SignalEvent.signal_date,
        )
        .where(
            SignalEvent.ticker_id.in_(ticker_ids),
            SignalEvent.detector_id.in_(detector_ids),
        )
        .order_by(SignalEvent.id)
    ).all()
    if not stored_rows:
        return result

    events_by_ticker: dict[int, list] = defaultdict(list)
    specs_by_ticker: dict[int, set[str]] = defaultdict(set)
    detectors: dict[str, SignalDetector] = {}
    for row in stored_rows:
        spec = f"{row.detector_id}@{row.detector_version}"
        if spec not in detectors:
            try:
                detectors[spec] = resolve_detector_spec(spec)
            except KeyError:
                logger.warning("Skipping unregistered detector spec %s in late-date scan", spec)
                continue
        tid = int(row.ticker_id)
        events_by_ticker[tid].append(row)
        specs_by_ticker[tid].add(spec)

    if not detectors:
        return result

    req_inputs = frozenset().union(*(d.required_inputs for d in detectors.values())) or frozenset(
        {"ohlcv"}
    )
    for batch in stream_ticker_bars(
        db,
        ticker_ids=sorted(events_by_ticker),
        active_only=False,
        required_inputs=req_inputs,
        read_only=True,
    ):
        result.tickers_scanned += 1
        bars = batch.bars
        if not bars:
            continue
        tid = int(batch.ticker_id)
        market = market_code(batch.exchange, batch.asset_class)

        full_by_key: dict[tuple[str, str, str, str], DetectedSignal] = {}
        for spec in sorted(specs_by_ticker[tid]):
            det = detectors[spec]
            if len(bars) < det.min_bars:
                continue
            for sig in det.scan(bars):
                key = (sig.detector_id, sig.detector_version, sig.params_hash, sig.dedup_key)
                existing = full_by_key.get(key)
                if existing is None or sig.signal_date < existing.signal_date:
                    full_by_key[key] = sig

        for ev in events_by_ticker[tid]:
            result.events_checked += 1
            key = (ev.detector_id, ev.detector_version, ev.params_hash, ev.dedup_key)
            full_sig = full_by_key.get(key)
            if full_sig is None:
                result.missing.append(
                    MissingSignal(
                        event_id=int(ev.id),
                        symbol=batch.symbol,
                        market=market,
                        detector_id=ev.detector_id,
                        detector_version=ev.detector_version,
                        dedup_key=ev.dedup_key,
                    )
                )
                continue
            if full_sig.signal_date < ev.signal_date:
                bars_after = sum(1 for b in bars if b.date > ev.signal_date)
                result.candidates.append(
                    LateDateCandidate(
                        event_id=int(ev.id),
                        ticker_id=tid,
                        symbol=batch.symbol,
                        market=market,
                        exchange=batch.exchange,
                        asset_class=batch.asset_class,
                        detector_id=ev.detector_id,
                        detector_version=ev.detector_version,
                        params_hash=ev.params_hash,
                        dedup_key=ev.dedup_key,
                        old_date=ev.signal_date,
                        new_date=full_sig.signal_date,
                        bars_after_old_date=bars_after,
                        signal=full_sig,
                    )
                )
            elif full_sig.signal_date > ev.signal_date:
                result.earlier_than_full_scan += 1

    return result


_WORKER_FACTORY: sessionmaker[Session] | None = None


def _init_worker(url: str) -> None:
    global _WORKER_FACTORY
    _WORKER_FACTORY = sessionmaker(create_engine(url))


def _scan_worker(ticker_ids: list[int], detector_ids: tuple[str, ...]) -> _WorkerScanResult:
    assert _WORKER_FACTORY is not None
    with _WORKER_FACTORY() as db:
        return _scan_with_session(db, ticker_ids, detector_ids)


def _select_candidate_ticker_ids(
    db: Session,
    *,
    index_code: str | None,
    symbols: Sequence[str] | None,
    detector_ids: Sequence[str],
) -> list[int]:
    query = (
        select(Ticker.id)
        .where(
            Ticker.id.in_(
                select(SignalEvent.ticker_id)
                .where(SignalEvent.detector_id.in_(detector_ids))
                .distinct()
            )
        )
        .order_by(Ticker.symbol)
    )
    if index_code:
        index = db.scalar(select(Index).where(Index.code == index_code.upper()))
        if index is None:
            raise ValueError(f"Index {index_code!r} not found")
        query = query.where(in_index(index.id, active_only=False))
    if symbols:
        normalized = [s.strip().upper() for s in symbols if s.strip()]
        if not normalized:
            return []
        query = query.where(Ticker.symbol.in_(normalized))
    return [int(tid) for tid in db.scalars(query).all()]


def _chunk_ids(ids: Sequence[int], n_chunks: int) -> list[list[int]]:
    chunks: list[list[int]] = [[] for _ in range(max(1, n_chunks))]
    for idx, item in enumerate(ids):
        chunks[idx % len(chunks)].append(item)
    return [c for c in chunks if c]


def _update_event_and_outcomes(
    db: Session,
    *,
    cand: LateDateCandidate,
    bars: Sequence[MarketBar],
    detector: SignalDetector,
    now: datetime,
    run_id: int,
) -> tuple[int, int]:
    """Log one ``SignalEvent``, update it in place and re-grade all its ``SignalOutcome`` rows."""
    event = db.get(SignalEvent, cand.event_id)
    if event is None:
        return (0, 0)
    log_fix(
        db, run_id, event, symbol=cand.symbol, market=cand.market, new_date=cand.signal.signal_date
    )

    sig = cand.signal
    event.signal_date = sig.signal_date
    event.direction = sig.direction
    event.sub_type = sig.sub_type
    event.entry_price = sig.entry_price
    event.invalidation_level = sig.invalidation_level
    event.target_level = sig.target_level
    event.geometry = dict(sig.geometry)
    event.context = dict(sig.context)
    event.bucket = dict(sig.bucket)

    fee = resolve_fee_profile(cand.exchange, cand.asset_class)
    direction: Direction = "bearish" if sig.direction == "bearish" else "bullish"
    graded = grade_signal_horizons(
        bars=bars,
        signal_index=sig.signal_index,
        direction=direction,
        entry_price=sig.entry_price,
        invalidation_level=sig.invalidation_level,
        target_level=sig.target_level,
        horizons=detector.grading_config.horizons,
        fee_bps=fee.round_trip_bps,
        invalidation_rule=detector.grading_config.invalidation_rule,
        now=now,
    )

    existing_by_h = {
        row.horizon_bars: row
        for row in db.scalars(select(SignalOutcome).where(SignalOutcome.event_id == event.id)).all()
    }
    updated = 0
    inserted = 0
    for g in graded:
        existing = existing_by_h.get(g.horizon_bars)
        if existing is None:
            db.add(
                SignalOutcome(
                    event_id=event.id,
                    horizon_bars=g.horizon_bars,
                    status=g.status,
                    raw_return_pct=g.raw_return_pct,
                    net_return_pct=g.net_return_pct,
                    exit_return_pct=g.exit_return_pct,
                    exit_bar=g.exit_bar,
                    fee_bps=g.fee_bps,
                    fee_profile=fee.name,
                    mfe_pct=g.mfe_pct,
                    mae_pct=g.mae_pct,
                    bars_to_invalidation=g.bars_to_invalidation,
                    target_hit=g.target_hit,
                    bars_to_target=g.bars_to_target,
                    resolved_at=g.resolved_at,
                )
            )
            inserted += 1
        else:
            existing.status = g.status
            existing.raw_return_pct = g.raw_return_pct
            existing.net_return_pct = g.net_return_pct
            existing.exit_return_pct = g.exit_return_pct
            existing.exit_bar = g.exit_bar
            existing.fee_bps = g.fee_bps
            existing.fee_profile = fee.name
            existing.mfe_pct = g.mfe_pct
            existing.mae_pct = g.mae_pct
            existing.bars_to_invalidation = g.bars_to_invalidation
            existing.target_hit = g.target_hit
            existing.bars_to_target = g.bars_to_target
            existing.resolved_at = g.resolved_at
            updated += 1

    return (updated, inserted)


def _refresh_event_tiers(db: Session, candidates: Sequence[LateDateCandidate]) -> None:
    """Recompute ``liquidity_tier`` and ``mcap_tier`` on the corrected ``signal_date``."""
    by_exchange: dict[str, list[tuple[int, int, date]]] = defaultdict(list)
    for cand in candidates:
        by_exchange[cand.exchange].append((cand.event_id, cand.ticker_id, cand.new_date))
    for exchange, events in sorted(by_exchange.items()):
        params = _tiers_for_exchange(db, exchange, events)
        if params:
            db.execute(update(SignalEvent), params)


def write_candidates_csv(path: Path, candidates: Sequence[LateDateCandidate]) -> None:
    """Write the exact late-date list (no outcome returns or scores)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "id",
                "ticker",
                "market",
                "detector",
                "old_date",
                "new_date",
                "bars_after_old_date",
            ],
        )
        writer.writeheader()
        for c in candidates:
            writer.writerow(
                {
                    "id": c.event_id,
                    "ticker": c.symbol,
                    "market": c.market,
                    "detector": c.detector_id,
                    "old_date": c.old_date.isoformat(),
                    "new_date": c.new_date.isoformat(),
                    "bars_after_old_date": c.bars_after_old_date,
                }
            )


def read_approved_ids(path: Path) -> set[int]:
    """Event ids of an approved list: a CSV with an ``id`` column; other columns are ignored."""
    try:
        with path.open(newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            if "id" not in (reader.fieldnames or []):
                raise ApprovedListError(f"{path}: no 'id' column")
            ids: set[int] = set()
            for row in reader:
                value = (row["id"] or "").strip()
                if not (value.isascii() and value.isdigit()):
                    raise ApprovedListError(f"{path} line {reader.line_num}: bad id {value!r}")
                ids.add(int(value))
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise ApprovedListError(f"cannot read {path}: {exc}") from exc
    if not ids:
        raise ApprovedListError(f"{path}: the list has no ids")
    return ids


def fix_late_dates(
    session_factory: sessionmaker[Session],
    *,
    index_code: str | None = None,
    symbols: Sequence[str] | None = None,
    detector_ids: Sequence[str] = DEFAULT_LATE_DETECTORS,
    min_idx_age_bars: int = DEFAULT_HORIZON,
    write: bool = False,
    approved_ids: Collection[int] | None = None,
    rebuild_stats: bool = True,
    workers: int = 2,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
    n_bootstrap: int = DEFAULT_BOOTSTRAP_SAMPLES,
) -> LateDateSummary:
    """Find and (with ``write=True``) correct late-dated signals in place (#371).

    A write needs ``approved_ids``. A dry run with it shows what that write would change.
    """
    if write and approved_ids is None:
        raise ApprovedListError("a write needs the approved id list; nothing written")
    t0 = time.perf_counter()
    det_tuple = tuple(detector_ids) or DEFAULT_LATE_DETECTORS

    with session_factory() as db:
        ticker_ids = _select_candidate_ticker_ids(
            db, index_code=index_code, symbols=symbols, detector_ids=det_tuple
        )
    narrowed = (
        bool(symbols)
        or not set(DEFAULT_LATE_DETECTORS) <= set(det_tuple)
        or (index_code is not None and index_code.upper() != "JCI")
    )

    with index_locks(session_factory, ticker_ids) if write else nullcontext():
        worker_results: list[_WorkerScanResult] = []
        if workers <= 1 or len(ticker_ids) <= 1:
            with session_factory() as db:
                worker_results.append(_scan_with_session(db, ticker_ids, det_tuple))
        else:
            url = session_factory.kw["bind"].url.render_as_string(hide_password=False)
            chunks = _chunk_ids(ticker_ids, min(workers * 4, len(ticker_ids)))
            with ProcessPoolExecutor(
                max_workers=workers, initializer=_init_worker, initargs=(url,)
            ) as pool:
                futures = [pool.submit(_scan_worker, chunk, det_tuple) for chunk in chunks]
                worker_results = [f.result() for f in futures]

        tickers_scanned = sum(r.tickers_scanned for r in worker_results)
        events_checked = sum(r.events_checked for r in worker_results)
        missing = sorted((m for r in worker_results for m in r.missing), key=lambda m: m.event_id)
        earlier_than_full = sum(r.earlier_than_full_scan for r in worker_results)
        all_candidates = sorted(
            (c for r in worker_results for c in r.candidates),
            key=lambda c: (c.market, c.symbol, c.detector_id, c.event_id),
        )

        idx_candidates = [c for c in all_candidates if c.market == "IDX"]
        idx_min_bars = min((c.bars_after_old_date for c in idx_candidates), default=None)
        idx_blocked = idx_min_bars is not None and (narrowed or idx_min_bars <= min_idx_age_bars)
        approved = None if approved_ids is None else set(approved_ids)
        not_approved = [
            c for c in all_candidates if approved is not None and c.event_id not in approved
        ]
        eligible = [
            c
            for c in all_candidates
            if not (idx_blocked and c.market == "IDX")
            and (approved is None or c.event_id in approved)
        ]

        events_updated = 0
        outcomes_updated = 0
        outcomes_inserted = 0
        run_id: int | None = None
        bucket_rows = 0

        if write and eligible:
            now = datetime.now(timezone.utc)
            by_ticker: dict[int, list[LateDateCandidate]] = defaultdict(list)
            for cand in eligible:
                by_ticker[cand.ticker_id].append(cand)

            detectors = {
                f"{c.detector_id}@{c.detector_version}": resolve_detector_spec(
                    f"{c.detector_id}@{c.detector_version}"
                )
                for c in eligible
            }

            with session_factory() as read_db, session_factory() as write_db:
                run_id = next_run_id(write_db)
                for batch in stream_ticker_bars(
                    read_db,
                    ticker_ids=sorted(by_ticker),
                    active_only=False,
                    required_inputs=frozenset({"ohlcv"}),
                    read_only=True,
                ):
                    for cand in by_ticker[int(batch.ticker_id)]:
                        det = detectors[f"{cand.detector_id}@{cand.detector_version}"]
                        upd, ins = _update_event_and_outcomes(
                            write_db,
                            cand=cand,
                            bars=batch.bars,
                            detector=det,
                            now=now,
                            run_id=run_id,
                        )
                        events_updated += 1
                        outcomes_updated += upd
                        outcomes_inserted += ins
                write_db.flush()
                _refresh_event_tiers(write_db, eligible)
                write_db.commit()

            if rebuild_stats:
                with session_factory() as stats_db:
                    bucket_rows = rebuild_bucket_stats(
                        stats_db,
                        detector_ids=sorted({c.detector_id for c in eligible}),
                        seed=seed,
                        n_bootstrap=n_bootstrap,
                    )

        return LateDateSummary(
            dry_run=not write,
            tickers_scanned=tickers_scanned,
            events_checked=events_checked,
            late_found=len(all_candidates),
            missing_from_full_scan=len(missing),
            earlier_than_full_scan=earlier_than_full,
            idx_blocked=idx_blocked,
            idx_late_count=len(idx_candidates),
            idx_min_bars_after=idx_min_bars,
            eligible_count=len(eligible),
            events_updated=events_updated,
            outcomes_updated=outcomes_updated,
            outcomes_inserted=outcomes_inserted,
            run_id=run_id,
            bucket_rows_rebuilt=bucket_rows,
            elapsed_seconds=time.perf_counter() - t0,
            candidates=all_candidates,
            missing=missing,
            not_approved=not_approved,
            approved_not_late=sorted((approved or set()) - {c.event_id for c in all_candidates}),
        )
