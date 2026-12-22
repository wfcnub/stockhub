"""Applying, reporting and reversing dividend rewrites (#372). Callers own the transaction."""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, cast

from sqlalchemy import ColumnElement, Table, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import settings
from app.markets import market_code, resolve_fee_profile
from app.models.index import Index
from app.models.price import DailyPrice
from app.models.price_rescale import PriceRescale, PriceRescaleReport
from app.models.signal import SignalEvent, SignalOutcome
from app.models.ticker import Ticker, in_index
from app.rescale.core import Plan, Problem, Rescale, differs, plan_daily

if TYPE_CHECKING:
    from app.detectors import MarketBar

# app.detectors and app.signals import app.services, which imports this module: they are
# imported inside the functions that need them.
logger = logging.getLogger(__name__)

# (symbol, suffix) -> (ex_date, "dividend" | "split", value) rows
FetchActions = Callable[[str, str], list[tuple[date, str, float]]]

SCALED_COLUMNS = ("open", "high", "low", "close", "adj_close")  # volume is never scaled
# Keys of signal geometry/context that hold a price or a price difference. Ratios, z-scores,
# RSI and index levels are not listed.
PRICE_KEYS = frozenset(
    {
        "atr",
        "atr_14",
        "close",
        "daily_sma",
        "end_price",
        "low",
        "mean",
        "midline",
        "p1_low_invalidation",
        "price",
        "rs",
        "rs_prior_high",
        "sma10",
        "sma200",
        "sma50",
        "squeeze_high",
        "squeeze_low",
        "start_price",
    }
)
OUTCOME_FIELDS = (
    "status",
    "raw_return_pct",
    "net_return_pct",
    "exit_return_pct",
    "exit_bar",
    "mfe_pct",
    "mae_pct",
    "bars_to_invalidation",
    "target_hit",
    "bars_to_target",
    "resolved_at",
)


class RewriteDeferredError(Exception):
    """This ticker needs a rewrite; the run first counts them against the ticker limit."""


class UndoError(RuntimeError):
    """The log row cannot be reversed."""


@dataclass
class Applied:
    log: PriceRescale
    pending_outcomes: int = 0  # pending before the regrade, on signals dated before the ex-date


def scale_prices(value: Any, factor: float, keep: Collection[float] = ()) -> Any:
    """Copy of a geometry/context value with the price-valued numbers multiplied.

    Numbers in ``keep`` are left as they are.
    """
    if isinstance(value, dict):
        return {
            key: (item if item in keep else item * factor)
            if key in PRICE_KEYS and isinstance(item, (int, float)) and not isinstance(item, bool)
            else scale_prices(item, factor, keep)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [scale_prices(item, factor, keep) for item in value]
    return value


def early_signal_filter(
    ex_date: Any, ticker_id: Any, before: Any
) -> tuple[ColumnElement[bool], ColumnElement[bool]]:
    """Signals created after the ex-date bar was stored but before the older bars were rescaled.

    Yahoo rescales US history one run after the ex-date (#372), so the scan in between saw the
    dividend as a price drop (#381). ``prices.created_at`` is when a bar was first stored (later
    upserts keep it), so this finds exactly those signals. When one sync stores the ex-date bar
    and rescales the older ones (IDX), no signal can match. ``before`` is the rescale's time.
    """
    stored_at = (
        select(DailyPrice.created_at)
        .where(DailyPrice.ticker_id == ticker_id, DailyPrice.date >= ex_date)
        .order_by(DailyPrice.date)
        .limit(1)
        .scalar_subquery()
    )
    return SignalEvent.created_at > stored_at, SignalEvent.created_at < before


def early_signal_counts(db: Session, index_code: str | None = None) -> list[tuple[str, str, int]]:
    """(market, detector, signals) of the early signals behind the daily rewrites; read-only.

    A signal counts once, also when two rewrites match it. The one-time repair is left out: it
    corrects old steps, for which the time Yahoo rescaled is not known.
    """
    query = (
        select(SignalEvent.id, SignalEvent.detector_id, Ticker.exchange, Ticker.asset_class)
        .join(Ticker, Ticker.id == SignalEvent.ticker_id)
        .join(PriceRescale, PriceRescale.ticker_id == SignalEvent.ticker_id)
        .where(
            PriceRescale.source == "sync",
            PriceRescale.undone_at.is_(None),
            *early_signal_filter(
                PriceRescale.ex_date, PriceRescale.ticker_id, PriceRescale.applied_at
            ),
        )
        .distinct()
    )
    if index_code:
        index = db.scalar(select(Index).where(Index.code == index_code.upper()))
        if index is None:
            raise ValueError(f"index {index_code} not found")
        query = query.where(in_index(index.id, active_only=False))
    counts = Counter(
        (market_code(row.exchange, row.asset_class), row.detector_id) for row in db.execute(query)
    )
    return [(market, detector, n) for (market, detector), n in sorted(counts.items())]


def logged_ex_dates(db: Session, ticker_id: int, *, include_undone: bool = True) -> set[date]:
    """Ex-dates that must not be applied (again)."""
    query = select(PriceRescale.ex_date).where(PriceRescale.ticker_id == ticker_id)
    if not include_undone:
        query = query.where(PriceRescale.undone_at.is_(None))
    return set(db.scalars(query).all())


def stored_closes(db: Session, ticker_id: int, since: date | None = None) -> dict[date, float]:
    query = select(DailyPrice.date, DailyPrice.close).where(DailyPrice.ticker_id == ticker_id)
    if since is not None:
        query = query.where(DailyPrice.date >= since)
    return {d: float(c) for d, c in db.execute(query).all() if c is not None}


def fetched_closes(df: Any) -> dict[date, float]:
    return {
        record["Date"]: float(record["Close"])
        for record in df.to_dict("records")
        if record["Close"] == record["Close"] and record["Close"] is not None  # skip NaN
    }


def plan_for_sync(
    db: Session,
    ticker: Ticker,
    df: Any,
    today: date,
    fetch_actions: FetchActions,
    target: tuple[str, str],
) -> Plan:
    """Compare the refetched window with the stored bars; fetch dividends only if it moved."""
    fetched = fetched_closes(df)
    if not fetched:
        return Plan()
    stored = stored_closes(db, ticker.id, since=min(fetched))
    tolerance = settings.DIVIDEND_OVERLAP_TOLERANCE_BPS
    if not differs(stored, fetched, tolerance):
        return Plan()
    actions = fetch_actions(*target)  # a failure fails the ticker, so the window is kept
    return plan_daily(
        stored,
        fetched,
        [(d, v) for d, kind, v in actions if kind == "dividend"],
        [d for d, kind, _ in actions if kind == "split"],
        today=today,
        logged=logged_ex_dates(db, ticker.id),
        overlap_tolerance_bps=tolerance,
        factor_tolerance_bps=settings.DIVIDEND_FACTOR_TOLERANCE_BPS,
    )


def record_report(db: Session, ticker_id: int, problem: Problem) -> None:
    values = {
        "ticker_id": ticker_id,
        "ex_date": problem.on_date,
        "reason": problem.reason,
        "detail": problem.detail[:300],
        "detected_at": datetime.now(timezone.utc),
    }
    stmt = insert(PriceRescaleReport).values(values)
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=["ticker_id", "ex_date"],
            set_={k: stmt.excluded[k] for k in ("reason", "detail", "detected_at")},
        )
    )
    logger.warning(
        "Dividend rewrite not done for ticker_id=%s: %s (%s)",
        ticker_id,
        problem.reason,
        problem.detail,
    )


def clear_reports(db: Session, ticker_id: int, ex_dates: Collection[date] | None = None) -> None:
    query = delete(PriceRescaleReport).where(PriceRescaleReport.ticker_id == ticker_id)
    if ex_dates is not None:
        if not ex_dates:
            return
        query = query.where(PriceRescaleReport.ex_date.in_(ex_dates))
    db.execute(query)


def _scale_bars(
    db: Session,
    ticker_id: int,
    item: Rescale,
    keep: set[date],
    kept_factor: dict[date, float],
) -> tuple[list[list[Any]], dict[date, float]]:
    """Multiply the bars before the step; return their prior values and closes.

    Dates in ``keep`` are about to be overwritten by the sync upsert and are only snapshotted,
    scaled by ``kept_factor`` so earlier log rows in the same batch are reflected in their
    snapshot and in ``closes``.
    """
    table = cast(Table, DailyPrice.__table__)
    rows = db.execute(
        select(table.c.date, *(table.c[c] for c in SCALED_COLUMNS))
        .where(table.c.ticker_id == ticker_id, table.c.date < item.ex_date)
        .order_by(table.c.date)
    ).all()
    closes = {row.date: float(row.close) * kept_factor.get(row.date, 1.0) for row in rows}
    changed = [row for row in rows if row.date < item.step_date]
    where = [table.c.ticker_id == ticker_id, table.c.date < item.step_date]
    if keep:
        where.append(table.c.date.not_in(keep))
    db.execute(
        update(table).where(*where).values({c: table.c[c] * item.factor for c in SCALED_COLUMNS})
    )
    snapshot: list[list[Any]] = []
    for row in changed:
        prior = kept_factor.get(row.date)
        values = [
            (None if row[i + 1] is None else row[i + 1] * prior)
            if prior is not None
            else row[i + 1]
            for i in range(len(SCALED_COLUMNS))
        ]
        snapshot.append([row.date.isoformat(), *values])
    for d in keep:
        if d < item.step_date:
            kept_factor[d] = kept_factor.get(d, 1.0) * item.factor
    return snapshot, closes


def _signal_levels(event: SignalEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "entry_price": event.entry_price,
        "invalidation_level": event.invalidation_level,
        "target_level": event.target_level,
        "geometry": event.geometry,
        "context": event.context,
    }


def _scale_signals(
    db: Session, ticker_id: int, item: Rescale, closes: dict[date, float]
) -> list[dict[str, Any]]:
    """Scale the levels of signals before the ex-date that were computed on the old scale."""
    events = db.scalars(
        select(SignalEvent).where(
            SignalEvent.ticker_id == ticker_id, SignalEvent.signal_date < item.ex_date
        )
    ).all()
    snapshot: list[dict[str, Any]] = []
    for event in events:
        if event.signal_date >= item.step_date:
            # The bar is already on the new scale: the signal may or may not be.
            close = closes.get(event.signal_date)
            if close is not None and abs(event.entry_price - close / item.factor) >= abs(
                event.entry_price - close
            ):
                continue
        snapshot.append(_signal_levels(event))
        event.entry_price = event.entry_price * item.factor
        if event.invalidation_level is not None:
            event.invalidation_level = event.invalidation_level * item.factor
        if event.target_level is not None:
            event.target_level = event.target_level * item.factor
        event.geometry = scale_prices(event.geometry, item.factor)
        event.context = scale_prices(event.context, item.factor)
    db.flush()
    return snapshot


def _entry_anchored(event: SignalEvent) -> set[str]:
    """Levels a detector sets as a distance from the entry price."""
    if event.detector_id == "triangle":
        return {"target_level"}  # entry + pattern height
    if event.detector_id == "mean_reversion" or "atr_k" in (event.context or {}):
        return {"invalidation_level"}  # entry - k * ATR (divergence 1.1.0 stores atr_k)
    return set()


def _scale_early_signals(db: Session, ticker_id: int, item: Rescale) -> list[dict[str, Any]]:
    """Scale the levels of signals on or after the ex-date that were taken from older bars (#381).

    The entry is the close of a bar that is not rescaled, so it stays. A level set as a distance
    from the entry keeps its anchor and only the distance is scaled. A level equal to a price of
    a bar on or after the ex-date is already on the new scale and stays.
    """
    events = db.scalars(
        select(SignalEvent).where(
            SignalEvent.ticker_id == ticker_id,
            SignalEvent.signal_date >= item.ex_date,
            *early_signal_filter(item.ex_date, ticker_id, func.now()),
        )
    ).all()
    if not events:
        return []
    keep = {
        float(value)
        for row in db.execute(
            select(DailyPrice.high, DailyPrice.low, DailyPrice.close).where(
                DailyPrice.ticker_id == ticker_id, DailyPrice.date >= item.ex_date
            )
        ).all()
        for value in row
        if value is not None
    }
    snapshot = [_signal_levels(event) for event in events]
    for event in events:
        anchored = _entry_anchored(event)
        for name in ("invalidation_level", "target_level"):
            level = getattr(event, name)
            if level is None:
                continue
            if name in anchored:
                level = event.entry_price + (level - event.entry_price) * item.factor
            elif level not in keep:
                level = level * item.factor
            setattr(event, name, level)
        event.geometry = scale_prices(event.geometry, item.factor, keep)
        event.context = scale_prices(event.context, item.factor, keep)
    db.flush()
    return snapshot


def apply_rescales(
    db: Session,
    ticker_id: int,
    rescales: Sequence[Rescale],
    *,
    source: str,
    keep: set[date] | None = None,
) -> list[Applied]:
    """Rescale bars and signal levels and write the log rows (newest ex-date first).

    The unique log row is in the same transaction, so a dividend is applied at most once.
    Follow with the price upsert (if any), the indicators and :func:`regrade`.
    """
    keep_set = keep or set()
    kept_factor: dict[date, float] = {}
    applied: list[Applied] = []
    for item in rescales:
        bars, closes = _scale_bars(db, ticker_id, item, keep_set, kept_factor)
        signals = _scale_signals(db, ticker_id, item, closes)
        if source == "sync":
            signals += _scale_early_signals(db, ticker_id, item)
        log = PriceRescale(
            ticker_id=ticker_id,
            ex_date=item.ex_date,
            dividend=item.dividend,
            factor=item.factor,
            step_date=item.step_date,
            first_date=date.fromisoformat(bars[0][0]) if bars else None,
            last_date=date.fromisoformat(bars[-1][0]) if bars else None,
            row_count=len(bars),
            signal_count=len(signals),
            outcome_count=0,
            source=source,
            snapshot={"prices": bars, "signals": signals, "outcomes": []},
        )
        db.add(log)
        db.flush()
        applied.append(Applied(log))
    if applied:
        clear_reports(db, ticker_id, [a.log.ex_date for a in applied])
    return applied


def market_bars(db: Session, ticker_id: int) -> list[MarketBar]:
    from app.detectors import MarketBar

    rows = db.execute(
        select(
            DailyPrice.date,
            DailyPrice.open,
            DailyPrice.high,
            DailyPrice.low,
            DailyPrice.close,
        )
        .where(
            DailyPrice.ticker_id == ticker_id,
            DailyPrice.high.is_not(None),
            DailyPrice.low.is_not(None),
            DailyPrice.close.is_not(None),
        )
        .order_by(DailyPrice.date)
    ).all()
    return [
        MarketBar(date=r.date, open=r.open, high=r.high, low=r.low, close=r.close, volume=None)
        for r in rows
    ]


def regrade(db: Session, ticker: Ticker, applied: Sequence[Applied]) -> None:
    """Grade again the outcomes whose period reaches the old step or the ex-date.

    Outcomes that ended before the step keep their rows: both ends of their returns moved by
    the same factor. Fees and the first ``resolved_at`` stay. No alerts are sent.
    """
    if not applied:
        return
    from app.detectors import list_detectors
    from app.signals.grader import grade_signal_horizon

    db.flush()
    bars = market_bars(db, ticker.id)
    index_of = {bar.date: i for i, bar in enumerate(bars)}
    rules = {d.id: d.grading_config.invalidation_rule for d in list_detectors()}
    default_fee = resolve_fee_profile(ticker.exchange, ticker.asset_class)
    for entry in applied:
        log = entry.log
        rows = db.execute(
            select(SignalOutcome, SignalEvent)
            .join(SignalEvent, SignalEvent.id == SignalOutcome.event_id)
            .where(
                SignalEvent.ticker_id == ticker.id,
                or_(
                    SignalEvent.signal_date < log.ex_date,
                    SignalEvent.id.in_([row["id"] for row in log.snapshot["signals"]]),
                ),
            )
        ).all()
        entry.pending_outcomes = sum(1 for outcome, _ in rows if outcome.status == "pending")
        snapshot: list[dict[str, Any]] = []
        for outcome, event in rows:
            start = index_of.get(event.signal_date)
            if start is None:
                continue
            end = start + outcome.horizon_bars
            if end < len(bars) and bars[end].date < log.step_date:
                continue
            graded = grade_signal_horizon(
                bars=bars,
                signal_index=start,
                direction="bearish" if event.direction == "bearish" else "bullish",
                entry_price=event.entry_price,
                invalidation_level=event.invalidation_level,
                target_level=event.target_level,
                horizon_bars=outcome.horizon_bars,
                fee_bps=outcome.fee_bps
                if outcome.fee_bps is not None
                else default_fee.round_trip_bps,
                invalidation_rule=rules.get(event.detector_id, "close_beyond_level"),
            )
            new = {f: getattr(graded, f) for f in OUTCOME_FIELDS}
            if outcome.resolved_at is not None and graded.status != "pending":
                new["resolved_at"] = outcome.resolved_at
            old = {f: getattr(outcome, f) for f in OUTCOME_FIELDS}
            if old == new:
                continue
            old["resolved_at"] = old["resolved_at"].isoformat() if old["resolved_at"] else None
            snapshot.append({"event_id": event.id, "horizon_bars": outcome.horizon_bars, **old})
            for name, value in new.items():
                setattr(outcome, name, value)
        db.flush()
        log.outcome_count = len(snapshot)
        log.snapshot = {**log.snapshot, "outcomes": snapshot}
    db.flush()


def clear_old_snapshots(db: Session, now: datetime | None = None) -> int:
    """Empty the undo data of rewrites past the retention (#380); returns the count.

    The log row stays, so its dividend is still applied at most once.
    """
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=settings.DIVIDEND_SNAPSHOT_RETENTION_DAYS)
    result: Any = db.execute(
        update(PriceRescale)
        .where(PriceRescale.applied_at < cutoff, PriceRescale.snapshot.has_key("prices"))
        .values(snapshot={})
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return int(result.rowcount or 0)


def undo(db: Session, log_id: int) -> PriceRescale:
    """Restore the bars, signal levels and outcomes of one log row.

    The caller recomputes indicators and commits. Rows of one ticker are reversed newest first.
    """
    log = db.get(PriceRescale, log_id, with_for_update=True)
    if log is None:
        raise UndoError(f"no log row {log_id}")
    if log.undone_at is not None:
        raise UndoError(f"log row {log_id} is already undone")
    if "prices" not in log.snapshot:
        raise UndoError(
            f"log row {log_id} can no longer be undone: its saved values were cleared after "
            f"{settings.DIVIDEND_SNAPSHOT_RETENTION_DAYS} days"
        )
    later = db.scalars(
        select(PriceRescale.id).where(
            PriceRescale.ticker_id == log.ticker_id,
            PriceRescale.id > log.id,
            PriceRescale.undone_at.is_(None),
        )
    ).all()
    if later:
        raise UndoError(f"undo the later log rows first: {sorted(later, reverse=True)}")
    table = cast(Table, DailyPrice.__table__)
    for day, *values in log.snapshot["prices"]:
        db.execute(
            update(table)
            .where(table.c.ticker_id == log.ticker_id, table.c.date == date.fromisoformat(day))
            .values(dict(zip(SCALED_COLUMNS, values, strict=True)))
        )
    for row in log.snapshot["signals"]:
        db.execute(
            update(SignalEvent)
            .where(SignalEvent.id == row["id"])
            .values({k: v for k, v in row.items() if k != "id"})
        )
    for row in log.snapshot["outcomes"]:
        resolved = row["resolved_at"]
        db.execute(
            update(SignalOutcome)
            .where(
                SignalOutcome.event_id == row["event_id"],
                SignalOutcome.horizon_bars == row["horizon_bars"],
            )
            .values(
                {
                    **{f: row[f] for f in OUTCOME_FIELDS},
                    "resolved_at": datetime.fromisoformat(resolved) if resolved else None,
                }
            )
        )
    log.undone_at = datetime.now(timezone.utc)
    db.flush()
    return log
