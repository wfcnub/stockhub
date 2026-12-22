"""Log and restore of the late-date correction (#381).

``fix-late-dates --write`` logs every changed row in ``signal_late_date_fixes`` in the same
transaction. ``restore-late-dates`` puts the old date, the dependent fields, the tiers and the
outcomes back from that log, without a backup restore. Dry run by default.

- Outcomes come back exactly as logged. One that was still pending then is graded again on the
  current bars, as the daily run would have done. Outcome rows added by the correction go away.
- A row is skipped and reported when it changed since: another date, or a dividend rewrite of its
  ticker applied or undone after the correction (its logged levels are on another price scale).
- Floats are logged as text: JSONB has no negative zero, and a zero move of a bearish signal is
  graded as -0.0. As a number it would come back as 0 and change a row checksum.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import DateTime, Float, delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.detectors import resolve_detector_spec
from app.models import PriceRescale, SignalEvent, SignalLateDateFix, SignalOutcome
from app.rescale.repair import index_locks
from app.rescale.service import market_bars
from app.signals.grader import grade_signal_horizon
from app.signals.stats import (
    DEFAULT_BOOTSTRAP_SAMPLES,
    DEFAULT_BOOTSTRAP_SEED,
    rebuild_bucket_stats,
)

RUN_ID_LOCK = 0x4C415445  # "LATE": advisory lock while a write picks its run number

EVENT_FIELDS = (
    "direction",
    "sub_type",
    "entry_price",
    "invalidation_level",
    "target_level",
    "geometry",
    "context",
    "bucket",
    "liquidity_tier",
    "mcap_tier",
)
OUTCOME_FIELDS = tuple(c.name for c in SignalOutcome.__table__.columns if c.name != "event_id")
GRADED_FIELDS = tuple(f for f in OUTCOME_FIELDS if f not in ("horizon_bars", "fee_profile"))


class RestoreError(RuntimeError):
    """The restore cannot run; nothing was written."""


@dataclass
class RestoreSummary:
    dry_run: bool
    run_id: int
    fixed_at: datetime
    logged: int = 0
    events_restored: int = 0
    outcomes_restored: int = 0
    outcomes_regraded: int = 0
    outcomes_removed: int = 0
    bucket_rows_rebuilt: int = 0
    by_market: dict[str, int] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)


def _dump(row: SignalEvent | SignalOutcome, names: Iterable[str]) -> dict[str, Any]:
    columns = row.__table__.columns
    out: dict[str, Any] = {}
    for name in names:
        value = getattr(row, name)
        if value is not None and isinstance(columns[name].type, Float):
            value = repr(float(value))
        elif value is not None and isinstance(columns[name].type, DateTime):
            value = value.isoformat()
        out[name] = value
    return out


def _load(row: SignalEvent | SignalOutcome, values: dict[str, Any]) -> None:
    columns = row.__table__.columns
    for name, value in values.items():
        if value is not None and isinstance(columns[name].type, Float):
            value = float(value)
        elif value is not None and isinstance(columns[name].type, DateTime):
            value = datetime.fromisoformat(value)
        setattr(row, name, value)


def _outcomes(db: Session, event_id: int) -> dict[int, SignalOutcome]:
    rows = db.scalars(
        select(SignalOutcome)
        .where(SignalOutcome.event_id == event_id)
        .order_by(SignalOutcome.horizon_bars)
    ).all()
    return {row.horizon_bars: row for row in rows}


def next_run_id(db: Session) -> int:
    """Number of this write; the lock is held until its transaction ends."""
    db.execute(select(func.pg_advisory_xact_lock(RUN_ID_LOCK)))
    return (db.scalar(select(func.max(SignalLateDateFix.run_id))) or 0) + 1


def log_fix(
    db: Session, run_id: int, event: SignalEvent, *, symbol: str, market: str, new_date: Any
) -> None:
    """Log ``event`` and its outcomes as they are now. Call before changing them."""
    db.add(
        SignalLateDateFix(
            run_id=run_id,
            event_id=event.id,
            symbol=symbol,
            market=market,
            detector_id=event.detector_id,
            old_date=event.signal_date,
            new_date=new_date,
            snapshot={
                "event": _dump(event, EVENT_FIELDS),
                "outcomes": [
                    _dump(row, OUTCOME_FIELDS) for row in _outcomes(db, event.id).values()
                ],
            },
        )
    )


def _changed_since(fix: SignalLateDateFix, event: SignalEvent, rescales: list[Any]) -> str | None:
    if event.signal_date != fix.new_date:
        return f"date is now {event.signal_date}"
    for row in rescales:
        if row.applied_at > fix.fixed_at and row.undone_at is None:
            return f"dividend rewrite {row.id} was applied later"
        if row.applied_at <= fix.fixed_at and row.undone_at and row.undone_at > fix.fixed_at:
            return f"dividend rewrite {row.id} was undone later"
    return None


def _regrade_pending(event: SignalEvent, outcome: SignalOutcome, bars: list, now: datetime) -> bool:
    start = next((i for i, bar in enumerate(bars) if bar.date == event.signal_date), None)
    if start is None:
        return False
    detector = resolve_detector_spec(f"{event.detector_id}@{event.detector_version}")
    graded = grade_signal_horizon(
        bars=bars,
        signal_index=start,
        direction="bearish" if event.direction == "bearish" else "bullish",
        entry_price=event.entry_price,
        invalidation_level=event.invalidation_level,
        target_level=event.target_level,
        horizon_bars=outcome.horizon_bars,
        fee_bps=outcome.fee_bps,
        invalidation_rule=detector.grading_config.invalidation_rule,
        now=now,
    )
    if graded.status == "pending":
        return False
    for name in GRADED_FIELDS:
        setattr(outcome, name, getattr(graded, name))
    return True


def _restore_event(
    db: Session, fix: SignalLateDateFix, event: SignalEvent, now: datetime, out: RestoreSummary
) -> None:
    event.signal_date = fix.old_date
    _load(event, fix.snapshot["event"])
    stored = _outcomes(db, event.id)
    logged = {row["horizon_bars"]: row for row in fix.snapshot["outcomes"]}
    extra = [h for h in stored if h not in logged]
    if extra:
        db.execute(
            delete(SignalOutcome).where(
                SignalOutcome.event_id == event.id, SignalOutcome.horizon_bars.in_(extra)
            )
        )
        out.outcomes_removed += len(extra)
    bars: list | None = None
    for horizon, values in logged.items():
        outcome = stored.get(horizon)
        if outcome is None:
            outcome = SignalOutcome(event_id=event.id)
            db.add(outcome)
        _load(outcome, values)
        out.outcomes_restored += 1
        if outcome.status == "pending":
            if bars is None:
                bars = market_bars(db, event.ticker_id)
            out.outcomes_regraded += _regrade_pending(event, outcome, bars, now)
    fix.restored_at = now
    out.events_restored += 1
    out.by_market[fix.market] = out.by_market.get(fix.market, 0) + 1


def _pick_run(db: Session, run_id: int | None) -> int:
    active = select(func.max(SignalLateDateFix.run_id)).where(
        SignalLateDateFix.restored_at.is_(None)
    )
    if run_id is not None:
        active = active.where(SignalLateDateFix.run_id == run_id)
    found = db.scalar(active)
    if found is None:
        what = "no correction" if run_id is None else f"run {run_id}: nothing"
        raise RestoreError(f"{what} left to restore")
    return found


def restore_late_dates(
    session_factory: sessionmaker[Session],
    *,
    run_id: int | None = None,
    write: bool = False,
    rebuild_stats: bool = True,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
    n_bootstrap: int = DEFAULT_BOOTSTRAP_SAMPLES,
) -> RestoreSummary:
    """Reverse one logged correction (the newest by default). Sends no alerts.

    A dry run does the same work in a transaction that is rolled back.
    """
    with session_factory() as db:
        run_id = _pick_run(db, run_id)
        ticker_ids = db.scalars(
            select(SignalEvent.ticker_id)
            .join(SignalLateDateFix, SignalLateDateFix.event_id == SignalEvent.id)
            .where(SignalLateDateFix.run_id == run_id)
            .distinct()
        ).all()

    with index_locks(session_factory, ticker_ids) if write else nullcontext():
        with session_factory() as db:
            now = datetime.now(timezone.utc)
            rows = db.execute(
                select(SignalLateDateFix, SignalEvent)
                .join(SignalEvent, SignalEvent.id == SignalLateDateFix.event_id)
                .where(SignalLateDateFix.run_id == run_id, SignalLateDateFix.restored_at.is_(None))
                .order_by(SignalLateDateFix.id)
            ).all()
            if not rows:
                raise RestoreError(f"run {run_id}: nothing left to restore")
            rescales: dict[int, list[Any]] = defaultdict(list)
            for row in db.execute(
                select(
                    PriceRescale.id,
                    PriceRescale.ticker_id,
                    PriceRescale.applied_at,
                    PriceRescale.undone_at,
                ).where(PriceRescale.ticker_id.in_(ticker_ids))
            ):
                rescales[row.ticker_id].append(row)
            out = RestoreSummary(not write, run_id, rows[0][0].fixed_at, logged=len(rows))
            detectors: set[str] = set()
            for fix, event in rows:
                reason = _changed_since(fix, event, rescales[event.ticker_id])
                if reason is not None:
                    out.skipped.append(f"{fix.symbol} id {event.id}: {reason}")
                    continue
                _restore_event(db, fix, event, now, out)
                detectors.add(event.detector_id)
            db.flush()
            if write:
                db.commit()
            else:
                db.rollback()
        if write and detectors and rebuild_stats:
            with session_factory() as stats_db:
                out.bucket_rows_rebuilt = rebuild_bucket_stats(
                    stats_db,
                    detector_ids=sorted(detectors),
                    seed=seed,
                    n_bootstrap=n_bootstrap,
                )
    return out
