"""Build audited signal alerts and apply the shared freshness and edge filters (#155).

Used by both the read API and webhook delivery, so they always agree on what an alert is:

- Backfill guard: an alert is "fresh" only when ``signal_date`` is at most one session behind
  the index's latest stored session. Signals created by a backfill or rebuild are old, so they
  are excluded unless ``include_backfill`` is set.
- Edge gate: every alert carries ``edge_status``; ``no_edge`` is excluded unless
  ``include_experimental`` is set, so agents never receive unlabelled losing signals.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.detectors import get_detector
from app.models import DailyPrice, Index, SignalBucketStats, SignalEvent, Ticker
from app.signals.stats import SCOPE_ALL, compute_strategy_bucket_hash, extract_strategy_id

EdgeStatus = Literal["edge", "no_edge", "unproven"]
EDGE_STATUSES: tuple[str, ...] = ("edge", "no_edge", "unproven")
_SESSION_LOOKBACK_DAYS = 30


def derive_edge_status(
    *, low_sample: bool, ci_low: float | None, ci_high: float | None
) -> EdgeStatus:
    """Edge rule of #186: the baseline-excess CI must lie fully above (or below) zero.

    Duplicates ``app.signals.edge.derive_edge_status``; swap for an import once #186 is merged.
    """
    if low_sample or ci_low is None or ci_high is None:
        return "unproven"
    if ci_low > 0.0:
        return "edge"
    if ci_high < 0.0:
        return "no_edge"
    return "unproven"


@dataclass(frozen=True)
class AlertFilter:
    index_codes: frozenset[str] | None = None
    detector_ids: frozenset[str] | None = None
    edge_statuses: frozenset[str] | None = None
    include_experimental: bool = False
    include_backfill: bool = False

    def allows_edge(self, status: str) -> bool:
        if self.edge_statuses is not None:
            return status in self.edge_statuses
        return self.include_experimental or status != "no_edge"

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> AlertFilter:
        def _set(key: str) -> frozenset[str] | None:
            value = data.get(key)
            return frozenset(str(v) for v in value) if value else None

        return cls(
            index_codes=_set("index_codes"),
            detector_ids=_set("detector_ids"),
            edge_statuses=_set("edge_statuses"),
            include_experimental=bool(data.get("include_experimental", False)),
        )


def freshness_cutoffs(db: Session, index_ids: Iterable[int]) -> dict[int, date]:
    """Per index: the oldest ``signal_date`` still counted as fresh (latest session - 1)."""
    cutoffs: dict[int, date] = {}
    for index_id in set(index_ids):
        latest = db.execute(
            select(DailyPrice.date)
            .join(Ticker, Ticker.id == DailyPrice.ticker_id)
            .where(Ticker.index_id == index_id)
            .order_by(DailyPrice.date.desc())
            .limit(1)
        ).scalar_one_or_none()
        if latest is None:
            continue
        sessions = (
            db.execute(
                select(DailyPrice.date)
                .join(Ticker, Ticker.id == DailyPrice.ticker_id)
                .where(
                    Ticker.index_id == index_id,
                    DailyPrice.date >= latest - timedelta(days=_SESSION_LOOKBACK_DAYS),
                )
                .distinct()
                .order_by(DailyPrice.date.desc())
                .limit(2)
            )
            .scalars()
            .all()
        )
        cutoffs[index_id] = sessions[-1]
    return cutoffs


def _audit_by_event(
    db: Session, rows: Sequence[tuple[SignalEvent, Ticker, Index]]
) -> dict[int, dict[str, Any]]:
    """Audit stats (strategy rollup at the detector's default horizon) per event id."""
    wanted: dict[tuple[str, str, int], set[str]] = defaultdict(set)
    event_key: dict[int, tuple[tuple[str, str, int], str]] = {}
    for event, _ticker, _index in rows:
        try:
            horizon = get_detector(event.detector_id).grading_config.default_horizon
        except KeyError:
            continue
        strategy = extract_strategy_id(
            event.detector_id, event.direction, event.sub_type, event.context
        )
        group = (event.detector_id, event.detector_version, horizon)
        wanted[group].add(strategy)
        event_key[event.id] = (group, strategy)

    stats: dict[tuple[tuple[str, str, int], str], SignalBucketStats] = {}
    for (detector_id, version, horizon), strategies in wanted.items():
        hashes = {compute_strategy_bucket_hash(s): s for s in strategies}
        found = (
            db.execute(
                select(SignalBucketStats).where(
                    SignalBucketStats.detector_id == detector_id,
                    SignalBucketStats.detector_version == version,
                    SignalBucketStats.horizon_bars == horizon,
                    SignalBucketStats.scope == SCOPE_ALL,
                    SignalBucketStats.bucket_hash.in_(list(hashes)),
                )
            )
            .scalars()
            .all()
        )
        for found_row in found:
            stats[((detector_id, version, horizon), hashes[found_row.bucket_hash])] = found_row

    result: dict[int, dict[str, Any]] = {}
    for event_id, (group, strategy) in event_key.items():
        row = stats.get((group, strategy))
        horizon = group[2]
        if row is None:
            result[event_id] = {
                "edge_status": "unproven",
                "audit": {"horizon_bars": horizon, "n": 0, "low_sample": True},
            }
            continue
        result[event_id] = {
            "edge_status": derive_edge_status(
                low_sample=bool(row.low_sample),
                # Columns arrive with #186; until then every alert is honestly "unproven".
                ci_low=getattr(row, "baseline_excess_ci_low", None),
                ci_high=getattr(row, "baseline_excess_ci_high", None),
            ),
            "audit": {
                "horizon_bars": horizon,
                "n": row.n,
                "win_rate": row.win_rate,
                "expectancy_pct": row.expectancy_pct,
                "baseline_excess_pct": row.baseline_excess_pct,
                "low_sample": bool(row.low_sample),
            },
        }
    return result


def build_alerts(
    db: Session, rows: Sequence[tuple[SignalEvent, Ticker, Index]]
) -> list[dict[str, Any]]:
    audits = _audit_by_event(db, rows)
    alerts: list[dict[str, Any]] = []
    for event, ticker, index in rows:
        audit = audits.get(event.id, {"edge_status": "unproven", "audit": None})
        alerts.append(
            {
                "event_id": event.id,
                "symbol": ticker.symbol,
                "index_code": index.code,
                "detector_id": event.detector_id,
                "detector_version": event.detector_version,
                "signal_date": event.signal_date,
                "direction": event.direction,
                "sub_type": event.sub_type,
                "entry_price": event.entry_price,
                "invalidation_level": event.invalidation_level,
                "target_level": event.target_level,
                "edge_status": audit["edge_status"],
                "audit": audit["audit"],
            }
        )
    return alerts


def select_alerts(
    db: Session,
    *,
    after_id: int,
    flt: AlertFilter,
    limit: int,
    max_scan: int = 1000,
) -> tuple[list[dict[str, Any]], int | None]:
    """Alerts with ``event_id > after_id`` passing ``flt``, oldest first.

    Returns ``(alerts, next_cursor)``. ``next_cursor`` is the highest event id examined, so a
    caller advances even when every examined event was filtered out; ``None`` means nothing new.
    """
    alerts: list[dict[str, Any]] = []
    cursor = after_id
    scanned = 0
    batch_size = max(limit * 2, 50)
    cutoffs: dict[int, date] = {}
    while len(alerts) < limit and scanned < max_scan:
        stmt = (
            select(SignalEvent, Ticker, Index)
            .join(Ticker, Ticker.id == SignalEvent.ticker_id)
            .join(Index, Index.id == Ticker.index_id)
            .where(SignalEvent.id > cursor)
            .order_by(SignalEvent.id)
            .limit(batch_size)
        )
        if flt.index_codes:
            stmt = stmt.where(Index.code.in_(sorted(flt.index_codes)))
        if flt.detector_ids:
            stmt = stmt.where(SignalEvent.detector_id.in_(sorted(flt.detector_ids)))
        batch = [(r[0], r[1], r[2]) for r in db.execute(stmt).all()]
        if not batch:
            break
        scanned += len(batch)
        if not flt.include_backfill:
            missing = {t.index_id for _e, t, _i in batch} - cutoffs.keys()
            if missing:
                cutoffs.update(freshness_cutoffs(db, missing))
            fresh = [
                r
                for r in batch
                if r[1].index_id in cutoffs and r[0].signal_date >= cutoffs[r[1].index_id]
            ]
        else:
            fresh = batch
        built = build_alerts(db, fresh)
        by_id = {a["event_id"]: a for a in built}
        for event, _t, _i in batch:
            if len(alerts) >= limit:
                break
            cursor = event.id
            alert = by_id.get(event.id)
            if alert is not None and flt.allows_edge(alert["edge_status"]):
                alerts.append(alert)
        if len(batch) < batch_size:
            break
    return alerts, (cursor if cursor > after_id else None)
