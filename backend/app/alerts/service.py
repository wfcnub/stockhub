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
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.detectors import get_detector
from app.markets import market_code
from app.models import DailyPrice, Index, SignalEvent, Ticker
from app.signals.edge import edge_status_of_row, label_row, load_scoped_stats
from app.signals.grader import ALL_BUCKET_HASH
from app.signals.market_ratings import load_market_ratings, rating_fields_dict
from app.signals.market_wide import SameDayKey, load_same_day
from app.signals.stats import compute_strategy_bucket_hash, extract_strategy_id

EdgeStatus = Literal["edge", "no_edge", "unproven"]
EDGE_STATUSES: tuple[str, ...] = ("edge", "no_edge", "unproven")
_SESSION_LOOKBACK_DAYS = 30


@dataclass(frozen=True)
class AlertFilter:
    index_codes: frozenset[str] | None = None
    detector_ids: frozenset[str] | None = None
    edge_statuses: frozenset[str] | None = None
    include_experimental: bool = False
    include_backfill: bool = False
    actionable_only: bool = False

    def allows_edge(self, status: str) -> bool:
        if self.edge_statuses is not None:
            return status in self.edge_statuses
        return self.include_experimental or status != "no_edge"

    def allows_alert(self, alert: Mapping[str, Any]) -> bool:
        if self.actionable_only:
            if not bool(alert.get("actionable", False)):
                return False
            if self.edge_statuses is not None:
                return str(alert["edge_status"]) in self.edge_statuses
            return True
        return self.allows_edge(str(alert["edge_status"]))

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
            actionable_only=bool(data.get("actionable_only", False)),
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

    # Home index scope only; the pooled ALL scope only without a home index (#318).
    home_of = {event.id: str(index.code).upper() for event, _ticker, index in rows if index}
    stats = load_scoped_stats(
        db,
        detector_ids={g[0] for g in wanted},
        bucket_hashes={compute_strategy_bucket_hash(s) for v in wanted.values() for s in v},
        horizons={g[2] for g in wanted},
        home_scopes=home_of.values(),
    )

    result: dict[int, dict[str, Any]] = {}
    for event_id, (group, strategy) in event_key.items():
        row = label_row(
            stats,
            group[0],
            group[1],
            compute_strategy_bucket_hash(strategy),
            group[2],
            home_of.get(event_id),
        )
        horizon = group[2]
        if row is None:
            result[event_id] = {
                "edge_status": "unproven",
                "audit": {"horizon_bars": horizon, "n": 0, "low_sample": True},
            }
            continue
        result[event_id] = {
            "edge_status": edge_status_of_row(row),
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


def _market_ratings_by_event(
    db: Session, rows: Sequence[tuple[SignalEvent, Ticker, Index]]
) -> dict[int, dict[str, Any]]:
    """Per-market, per-direction calendar-block rating fields per event id (#351–#353)."""
    event_meta: dict[int, tuple[str, str, str, str, int, str]] = {}
    for event, ticker, _index in rows:
        try:
            horizon = get_detector(event.detector_id).grading_config.default_horizon
        except KeyError:
            horizon = 20
        strategy = extract_strategy_id(
            event.detector_id, event.direction, event.sub_type, event.context
        )
        mkt = market_code(ticker.exchange, ticker.asset_class)
        event_meta[event.id] = (
            event.detector_id,
            event.detector_version,
            strategy,
            event.direction,
            horizon,
            mkt,
        )
    if not event_meta:
        return {}
    mr_rows = load_market_ratings(
        db,
        detector_ids={m[0] for m in event_meta.values()},
        horizons={m[4] for m in event_meta.values()},
        rating_markets={m[5] for m in event_meta.values()},
        bucket_keys=[ALL_BUCKET_HASH],
        strategy_ids={m[2] for m in event_meta.values()},
    )
    out: dict[int, dict[str, Any]] = {}
    for event_id, (det, ver, strat, direction, horizon, mkt) in event_meta.items():
        mr = mr_rows.get((det, ver, strat, direction, ALL_BUCKET_HASH, horizon, mkt))
        out[event_id] = rating_fields_dict(mr, rating_market=mkt, horizon_bars=horizon)
    return out


def _attach_same_day(db: Session, alerts: Sequence[dict[str, Any]]) -> None:
    """Market-wide move fields (#354), one query for the whole list. Never filters."""

    def key(alert: Mapping[str, Any]) -> SameDayKey:
        return SameDayKey(
            alert["rating_market"],
            alert["detector_id"],
            alert["detector_version"],
            alert["direction"],
            alert["signal_date"],
        )

    same_day = load_same_day(db, (key(a) for a in alerts))
    for alert in alerts:
        alert.update(same_day[key(alert)])


def build_alerts(
    db: Session, rows: Sequence[tuple[SignalEvent, Ticker, Index]]
) -> list[dict[str, Any]]:
    alerts = _rated_alerts(db, rows)
    _attach_same_day(db, alerts)
    return alerts


def _rated_alerts(
    db: Session, rows: Sequence[tuple[SignalEvent, Ticker, Index]]
) -> list[dict[str, Any]]:
    audits = _audit_by_event(db, rows)
    market_ratings = _market_ratings_by_event(db, rows)
    alerts: list[dict[str, Any]] = []
    for event, ticker, index in rows:
        audit = audits.get(event.id, {"edge_status": "unproven", "audit": None})
        mkt = market_code(ticker.exchange, ticker.asset_class)
        mr_fields = market_ratings.get(
            event.id, rating_fields_dict(None, rating_market=mkt, horizon_bars=20)
        )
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
                **mr_fields,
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
        built = _rated_alerts(db, fresh)
        by_id = {a["event_id"]: a for a in built}
        for event, _t, _i in batch:
            if len(alerts) >= limit:
                break
            cursor = event.id
            alert = by_id.get(event.id)
            if alert is not None and flt.allows_alert(alert):
                alerts.append(alert)
        if len(batch) < batch_size:
            break
    # Once for the returned alerts, not once per scanned batch.
    _attach_same_day(db, alerts)
    return alerts, (cursor if cursor > after_id else None)
