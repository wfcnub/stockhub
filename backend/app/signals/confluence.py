"""Signal confluence: one ranked row per ticker over its pending signals (#151, #340).

The 0-100 score did not pass its pre-registered holdout (#221), so the API serves no score:
rows are ranked by ``agreement_count``, then freshness, and labelled "ranking not validated".
``score_ticker`` still computes the score for the offline evaluator. It is a ranking aid, not
a recommendation. Formula signed off by Mirabel on #151:

``score = 100 * (w_edge*edge + w_agreement*agreement + w_freshness*freshness
                 + w_liquidity*liquidity + w_fundamentals*fundamentals) / sum(w)``

Every component is in [0, 1] and uses only data up to the latest session:

- **edge**: best ``baseline_excess_ci_low`` among the ticker's pending signals whose strategy
  bucket is ``edge`` at the default horizon, as a percentile rank against every pending ``edge``
  signal in the same direction. Ranking the CI *lower bound* penalises small samples. ``unproven``
  and ``no_edge`` buckets score 0; they stay visible through ``signals[].edge_status``.
- **agreement**: (distinct detectors firing in the direction - distinct detectors firing the
  opposite way) / detectors able to fire in the direction, clamped to [0, 1]. Signals whose
  bucket is ``no_edge`` do not count.
- **freshness**: ``max(0, 1 - age_bars / edge_window_bars)`` of the freshest signal, where the
  decay clock ``edge_window_bars`` is the horizon with the highest mean baseline excess E(h).
  A strategy whose every E(h) <= 0 (or has no stats) has no window and scores 0.
- **liquidity**: percentile of the 20-day median traded value within the ticker's index,
  saturated at the median: ``min(1, pct / 0.5)``. It screens out thin names only.
- **fundamentals**: mean of the within-sector percentiles of ROE (higher is better) and P/BV
  (lower is better) from the latest non-stale ``key_metrics`` row. P/BV <= 0 (negative equity)
  or implausibly large is treated as missing, never as "cheap". Missing scores 0.5 and is
  listed in ``missing``.

Pending signals are dropped when they no longer describe today's market: older than the
grading horizon (stale grading) or already through their invalidation level at the latest
close. Repeats of the same detector + strategy on one ticker keep only the newest.
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.detectors import SignalDetector, list_detectors
from app.detectors.base import DEFAULT_HORIZON, DEFAULT_HORIZONS
from app.markets import market_code, market_label
from app.models import (
    DailyPrice,
    Index,
    KeyMetric,
    SignalBucketStats,
    SignalEvent,
    SignalOutcome,
    Ticker,
)
from app.services.liquidity import fetch_ticker_median_traded_values
from app.signals.edge import (
    EDGE,
    NO_EDGE,
    UNPROVEN,
    EdgeStatus,
    edge_status_of_row,
    load_scoped_stats,
)
from app.signals.grader import ALL_BUCKET_HASH
from app.signals.market_ratings import load_market_ratings, rating_fields_dict
from app.signals.market_wide import SameDayKey, load_same_day
from app.signals.stats import SCOPE_ALL, compute_strategy_bucket_hash, extract_strategy_id

COMPONENTS: tuple[str, ...] = ("edge", "agreement", "freshness", "liquidity", "fundamentals")
DIRECTIONS: tuple[str, ...] = ("bullish", "bearish")
LIQUIDITY_SATURATION_PCT = 0.5
FUNDAMENTALS_NEUTRAL = 0.5
FUNDAMENTALS_STALE_AFTER_DAYS = 14  # same rule as the fundamentals screener
PBV_MAX_PLAUSIBLE = 100.0  # e.g. a P/BV of 57,000 is a data error, not a valuation
MIN_SECTOR_PEERS = 5  # smaller sectors fall back to index-wide percentiles
NO_PROVEN_SIGNAL_REASON = "no proven signal"
NOT_VALIDATED_REASON = "ranking not validated"


def configured_weights() -> dict[str, float]:
    """Component weights from settings (``CONFLUENCE_WEIGHT_*``), so #187 can test them."""
    return {
        "edge": settings.CONFLUENCE_WEIGHT_EDGE,
        "agreement": settings.CONFLUENCE_WEIGHT_AGREEMENT,
        "freshness": settings.CONFLUENCE_WEIGHT_FRESHNESS,
        "liquidity": settings.CONFLUENCE_WEIGHT_LIQUIDITY,
        "fundamentals": settings.CONFLUENCE_WEIGHT_FUNDAMENTALS,
    }


# --------------------------------------------------------------------------- pure helpers


def percentile_rank(values: Sequence[float], x: float) -> float:
    """Share of ``values`` that are <= ``x`` (1.0 for the best, ties share the higher rank)."""
    if not values:
        return 0.0
    ordered = sorted(values)
    return bisect.bisect_right(ordered, x) / len(ordered)


def decay_clock(excess_by_horizon: Mapping[int, float | None]) -> tuple[int | None, float | None]:
    """Return ``(edge_window_bars, half_edge_bars)`` from mean baseline excess E(h).

    ``edge_window_bars`` is the horizon with the highest positive E(h); ``None`` when every
    E(h) <= 0 or no horizon has data. ``half_edge_bars`` linearly interpolates (from E(0)=0)
    the first horizon where E reaches half the peak; it is for reading only.
    """
    points = sorted((h, e) for h, e in excess_by_horizon.items() if e is not None)
    if not points:
        return None, None
    best_h, best_e = max(points, key=lambda p: (p[1], -p[0]))
    if best_e <= 0:
        return None, None
    half = best_e / 2
    prev_h, prev_e = 0, 0.0
    for h, e in points:
        if h > best_h:
            break
        if e >= half:
            if e == prev_e:
                return best_h, float(h)
            return best_h, round(prev_h + (half - prev_e) * (h - prev_h) / (e - prev_e), 2)
        prev_h, prev_e = h, e
    return best_h, float(best_h)  # pragma: no cover - the peak itself always reaches half


def freshness(age_bars: int, edge_window_bars: int | None) -> float:
    if not edge_window_bars:
        return 0.0
    return max(0.0, 1.0 - age_bars / edge_window_bars)


def agreement(same: int, opposite: int, able: int) -> float:
    if able <= 0:
        return 0.0
    return min(1.0, max(0.0, (same - opposite) / able))


def liquidity_component(pct: float | None) -> float:
    if pct is None:
        return 0.0
    return min(1.0, pct / LIQUIDITY_SATURATION_PCT)


def is_invalidated(direction: str, close: float | None, invalidation_level: float | None) -> bool:
    """True when the latest close is already through the signal's invalidation level."""
    if close is None or invalidation_level is None:
        return False
    if direction == "bullish":
        return close < invalidation_level
    return close > invalidation_level


# --------------------------------------------------------------------------- data shapes


@dataclass
class PendingSignal:
    event_id: int
    ticker_id: int
    symbol: str
    index_id: int
    detector: SignalDetector
    strategy_id: str
    direction: str
    sub_type: str
    signal_date: date
    age_bars: int
    invalidation_level: float | None
    edge_status: EdgeStatus = UNPROVEN
    edge_ci_low: float | None = None
    expectancy_pct: float | None = None
    low_sample: bool = True
    edge_window_bars: int | None = None
    half_edge_bars: float | None = None
    rating_market: str | None = None
    market_rating: dict[str, Any] | None = None

    def as_dict(self, *, include_market_rating: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "event_id": self.event_id,
            "detector_id": self.detector.id,
            "detector_version": self.detector.version,
            "strategy_id": self.strategy_id,
            "direction": self.direction,
            "sub_type": self.sub_type,
            "signal_date": self.signal_date.isoformat(),
            "age_bars": self.age_bars,
            "edge_status": self.edge_status,
            "expectancy_pct": self.expectancy_pct,
            "edge_window_bars": self.edge_window_bars,
            "half_edge_bars": self.half_edge_bars,
        }
        if include_market_rating:
            payload.update(
                self.market_rating
                if self.market_rating is not None
                else rating_fields_dict(
                    None, rating_market=self.rating_market, horizon_bars=DEFAULT_HORIZON
                )
            )
        return payload


@dataclass
class TickerFacts:
    ticker_id: int
    symbol: str
    index_code: str
    sector: str | None
    rating_market: str | None = None
    traded_value: float | None = None
    liquidity_pct: float | None = None
    roe_pct: float | None = None
    pbv_pct: float | None = None
    signals: list[PendingSignal] = field(default_factory=list)


def score_ticker(
    facts: TickerFacts,
    direction: str,
    *,
    edge_universe: Sequence[float],
    able_detectors: int,
    weights: Mapping[str, float],
    include_market_rating: bool = False,
) -> dict[str, Any]:
    """Score one ticker; ``facts.signals`` holds its pending signals in both directions."""
    same = [s for s in facts.signals if s.direction == direction]
    opposite = [s for s in facts.signals if s.direction != direction]
    missing: list[str] = []

    edge_lows = [s.edge_ci_low for s in same if s.edge_status == EDGE and s.edge_ci_low is not None]
    edge_c = percentile_rank(edge_universe, max(edge_lows)) if edge_lows else 0.0
    # Losing (``no_edge``) signals agreeing with each other is not evidence: count the rest only.
    same_count = len({s.detector.id for s in same if s.edge_status != NO_EDGE})
    opposite_count = len({s.detector.id for s in opposite if s.edge_status != NO_EDGE})
    agree_c = agreement(same_count, opposite_count, able_detectors)
    fresh_c = max((freshness(s.age_bars, s.edge_window_bars) for s in same), default=0.0)
    if facts.liquidity_pct is None:
        missing.append("liquidity")
    liq_c = liquidity_component(facts.liquidity_pct)
    # A missing sub-metric scores neutral; dropping it would let a missing or implausible P/BV
    # turn the component into the ROE percentile alone (#233).
    if facts.roe_pct is None:
        missing.append("roe")
    if facts.pbv_pct is None:
        missing.append("pbv")
    fund_c = (
        (FUNDAMENTALS_NEUTRAL if facts.roe_pct is None else facts.roe_pct)
        + (FUNDAMENTALS_NEUTRAL if facts.pbv_pct is None else facts.pbv_pct)
    ) / 2

    components = {
        "edge": edge_c,
        "agreement": agree_c,
        "freshness": fresh_c,
        "liquidity": liq_c,
        "fundamentals": fund_c,
    }
    total_w = sum(weights[c] for c in COMPONENTS)
    raw = sum(weights[c] * components[c] for c in COMPONENTS) / total_w if total_w > 0 else 0.0
    # Only tickers with at least one edge or unproven signal in direction get a score (#331).
    has_viable_signal = any(s.edge_status != NO_EDGE for s in same)
    score: float | None = round(100.0 * raw, 2) if has_viable_signal else None
    score_reason: str | None = None if has_viable_signal else NO_PROVEN_SIGNAL_REASON
    out: dict[str, Any] = {
        "symbol": facts.symbol,
        "index_code": facts.index_code,
        "sector": facts.sector,
        "score": score,
        "score_reason": score_reason,
        "agreement_count": max(0, same_count - opposite_count),
        "components": {k: round(v, 4) for k, v in components.items()},
        "median_traded_value_20d": facts.traded_value,
        "signals": [
            s.as_dict(include_market_rating=include_market_rating)
            for s in sorted(
                facts.signals, key=lambda s: (s.direction != direction, s.age_bars, s.detector.id)
            )
        ],
        "missing": missing,
        "low_sample": all(s.low_sample for s in same),
    }
    if include_market_rating:
        out["rating_market"] = facts.rating_market
        out["rating_market_label"] = market_label(facts.rating_market)
        out["actionable"] = any(
            bool((s.market_rating or {}).get("actionable", False)) for s in same
        )
    return out


# --------------------------------------------------------------------------- loaders


def _maturity(detector: SignalDetector, strategy_id: str) -> str:
    strategy_map: dict[str, str] = dict(getattr(detector, "strategy_maturities", {}))
    return strategy_map.get(strategy_id, str(getattr(detector, "maturity", "stable")))


def _load_pending(
    db: Session,
    detectors: Mapping[tuple[str, str], SignalDetector],
    index_code: str | None,
    include_experimental: bool,
) -> tuple[list[PendingSignal], dict[int, tuple[str, str, str | None, str]]]:
    """Pending default-horizon signals of current detector versions, with age in bars."""
    age = (
        select(func.count())
        .select_from(DailyPrice)
        .where(
            DailyPrice.ticker_id == SignalEvent.ticker_id, DailyPrice.date > SignalEvent.signal_date
        )
        .correlate(SignalEvent)
        .scalar_subquery()
    )
    stmt = (
        select(
            SignalEvent,
            Ticker.symbol,
            Ticker.sector,
            Ticker.index_id,
            Ticker.exchange,
            Ticker.asset_class,
            Index.code,
            age.label("age"),
        )
        .join(SignalOutcome, SignalOutcome.event_id == SignalEvent.id)
        .join(Ticker, Ticker.id == SignalEvent.ticker_id)
        .join(Index, Index.id == Ticker.index_id)
        .where(
            SignalOutcome.horizon_bars == DEFAULT_HORIZON,
            SignalOutcome.status == "pending",
            Ticker.is_active.is_(True),
            SignalEvent.detector_id.in_([d for d, _ in detectors]),
        )
    )
    if index_code is not None:
        stmt = stmt.where(Index.code == index_code)

    signals: list[PendingSignal] = []
    tickers: dict[int, tuple[str, str, str | None, str]] = {}
    for event, symbol, sector, index_id, exchange, asset_class, code, age_bars in db.execute(
        stmt
    ).all():
        detector = detectors.get((event.detector_id, event.detector_version))
        if detector is None:
            continue
        strategy = extract_strategy_id(
            event.detector_id, event.direction, event.sub_type, event.context
        )
        if not include_experimental and _maturity(detector, strategy) == "experimental":
            continue
        mkt = market_code(exchange, asset_class)
        signals.append(
            PendingSignal(
                event_id=int(event.id),
                ticker_id=int(event.ticker_id),
                symbol=str(symbol),
                index_id=int(index_id),
                detector=detector,
                strategy_id=strategy,
                direction=str(event.direction),
                sub_type=str(event.sub_type),
                signal_date=event.signal_date,
                age_bars=int(age_bars or 0),
                invalidation_level=event.invalidation_level,
                rating_market=mkt,
            )
        )
        tickers[int(event.ticker_id)] = (str(symbol), str(code).upper(), sector, mkt)
    return signals, tickers


def _latest_closes(db: Session, ticker_ids: Iterable[int]) -> tuple[dict[int, float], date | None]:
    ids = list(ticker_ids)
    if not ids:
        return {}, None
    last = (
        select(DailyPrice.ticker_id, func.max(DailyPrice.date).label("d"))
        .where(DailyPrice.ticker_id.in_(ids), DailyPrice.close.is_not(None))
        .group_by(DailyPrice.ticker_id)
        .subquery()
    )
    rows = db.execute(
        select(DailyPrice.ticker_id, DailyPrice.close, DailyPrice.date).join(
            last, (last.c.ticker_id == DailyPrice.ticker_id) & (last.c.d == DailyPrice.date)
        )
    ).all()
    latest = max((r.date for r in rows), default=None)
    return {int(r.ticker_id): float(r.close) for r in rows}, latest


def drop_stale_and_duplicates(
    signals: Sequence[PendingSignal], closes: Mapping[int, float], horizon: int = DEFAULT_HORIZON
) -> list[PendingSignal]:
    """Drop signals past their horizon or through their invalidation; keep the newest repeat."""
    newest: dict[tuple[int, str, str, str], PendingSignal] = {}
    for s in signals:
        if s.age_bars > horizon:
            continue
        if is_invalidated(s.direction, closes.get(s.ticker_id), s.invalidation_level):
            continue
        key = (s.ticker_id, s.detector.id, s.strategy_id, s.direction)
        kept = newest.get(key)
        if kept is None or (s.signal_date, s.event_id) > (kept.signal_date, kept.event_id):
            newest[key] = s
    return list(newest.values())


def _attach_stats(db: Session, signals: Sequence[PendingSignal]) -> None:
    """Edge status, CI low and decay clock per signal from its home index's strategy stats.

    Only the home index scope counts (#318): without its rows the signal is ``unproven``;
    the pooled ``ALL`` scope is used only for a ticker without a home index.
    """
    wanted = {(s.detector.id, s.detector.version, s.strategy_id) for s in signals}
    if not wanted:
        return
    hash_of = {sid: compute_strategy_bucket_hash(sid) for _, _, sid in wanted}
    index_ids = {s.index_id for s in signals}
    code_of = {
        int(i): str(c).upper()
        for i, c in db.execute(select(Index.id, Index.code).where(Index.id.in_(index_ids))).all()
    }
    rows = load_scoped_stats(
        db,
        detector_ids={d for d, _, _ in wanted},
        bucket_hashes=hash_of.values(),
        horizons=DEFAULT_HORIZONS,
        home_scopes=code_of.values(),
    )
    by_key: dict[tuple[str, str, str, str], dict[int, SignalBucketStats]] = defaultdict(dict)
    for (det, ver, b_hash, h, scope), row in rows.items():
        by_key[(det, ver, b_hash, scope)][h] = row

    for s in signals:
        key = (s.detector.id, s.detector.version, hash_of[s.strategy_id])
        home = code_of.get(s.index_id)
        per_h = by_key.get((*key, home or SCOPE_ALL), {})
        default_row = per_h.get(DEFAULT_HORIZON)
        s.edge_status = edge_status_of_row(default_row)
        s.low_sample = default_row is None or bool(default_row.low_sample)
        s.edge_ci_low = default_row.baseline_excess_ci_low if default_row is not None else None
        s.expectancy_pct = default_row.expectancy_pct if default_row is not None else None
        s.edge_window_bars, s.half_edge_bars = decay_clock(
            {h: (None if r.low_sample else r.baseline_excess_pct) for h, r in per_h.items()}
        )


def _attach_market_ratings(db: Session, signals: Sequence[PendingSignal]) -> None:
    """Attach per-market, per-direction calendar-block ratings (#351–#353).

    Kept separate from ``_attach_stats`` so the #342 shadow logger never queries
    ``signal_market_ratings``.
    """
    if not signals:
        return
    markets = {s.rating_market for s in signals if s.rating_market}
    mr_rows = (
        load_market_ratings(
            db,
            detector_ids={s.detector.id for s in signals},
            horizons=[DEFAULT_HORIZON],
            rating_markets=markets,
            bucket_keys=[ALL_BUCKET_HASH],
            strategy_ids={s.strategy_id for s in signals},
        )
        if markets
        else {}
    )
    for s in signals:
        row = (
            mr_rows.get(
                (
                    s.detector.id,
                    s.detector.version,
                    s.strategy_id,
                    s.direction,
                    ALL_BUCKET_HASH,
                    DEFAULT_HORIZON,
                    s.rating_market,
                )
            )
            if s.rating_market
            else None
        )
        s.market_rating = rating_fields_dict(
            row, rating_market=s.rating_market, horizon_bars=DEFAULT_HORIZON
        )


def _index_liquidity(
    db: Session, index_ids: Iterable[int]
) -> tuple[dict[int, float], dict[int, float]]:
    """Median traded value and its within-index percentile for every active ticker."""
    rows = db.execute(
        select(Ticker.id, Ticker.index_id).where(
            Ticker.index_id.in_(list(index_ids)), Ticker.is_active.is_(True)
        )
    ).all()
    values = fetch_ticker_median_traded_values(db, [int(r.id) for r in rows])
    per_index: dict[int, list[float]] = defaultdict(list)
    for tid, iid in rows:
        if int(tid) in values:
            per_index[int(iid)].append(values[int(tid)])
    pct = {
        int(tid): percentile_rank(per_index[int(iid)], values[int(tid)])
        for tid, iid in rows
        if int(tid) in values
    }
    return values, pct


def _fundamentals_percentiles(
    db: Session, index_ids: Iterable[int]
) -> dict[int, tuple[float | None, float | None]]:
    """Within-sector (index-wide for small sectors) ROE and inverse-P/BV percentiles."""
    latest_obs = (
        select(KeyMetric.ticker_id, func.max(KeyMetric.observation_date).label("obs"))
        .group_by(KeyMetric.ticker_id)
        .subquery()
    )
    rows = db.execute(
        select(
            Ticker.id,
            Ticker.index_id,
            Ticker.sector,
            KeyMetric.roe,
            KeyMetric.pbv,
            KeyMetric.observation_date,
        )
        .join(latest_obs, latest_obs.c.ticker_id == Ticker.id)
        .join(
            KeyMetric,
            (KeyMetric.ticker_id == Ticker.id) & (KeyMetric.observation_date == latest_obs.c.obs),
        )
        .where(Ticker.index_id.in_(list(index_ids)), Ticker.is_active.is_(True))
    ).all()
    newest = max((r.observation_date for r in rows), default=None)
    if newest is None:
        return {}
    cutoff = newest - timedelta(days=FUNDAMENTALS_STALE_AFTER_DAYS)

    roe: dict[int, float] = {}
    inv_pbv: dict[int, float] = {}
    group_of: dict[int, tuple[int, str | None]] = {}
    for tid, iid, sector, r, p, obs in rows:
        tid = int(tid)
        group_of[tid] = (int(iid), sector)
        if obs < cutoff:
            continue
        if r is not None:
            roe[tid] = float(r)
        if p is not None and 0.0 < float(p) <= PBV_MAX_PLAUSIBLE:
            inv_pbv[tid] = -float(p)

    def ranks(metric: dict[int, float]) -> dict[int, float]:
        by_sector: dict[tuple[int, str | None], list[float]] = defaultdict(list)
        by_index: dict[int, list[float]] = defaultdict(list)
        for tid, v in metric.items():
            iid, sector = group_of[tid]
            by_sector[(iid, sector)].append(v)
            by_index[iid].append(v)
        out: dict[int, float] = {}
        for tid, v in metric.items():
            iid, sector = group_of[tid]
            peers = by_sector[(iid, sector)]
            if sector is None or len(peers) < MIN_SECTOR_PEERS:
                peers = by_index[iid]
            out[tid] = percentile_rank(peers, v)
        return out

    roe_pct, pbv_pct = ranks(roe), ranks(inv_pbv)
    return {tid: (roe_pct.get(tid), pbv_pct.get(tid)) for tid in group_of}


def _attach_same_day(db: Session, items: Sequence[dict[str, Any]], direction: str) -> None:
    """Market-wide move fields per signal and per row (#354); changes no order or rating."""

    def key(item: Mapping[str, Any], s: Mapping[str, Any]) -> SameDayKey:
        return SameDayKey(
            item["rating_market"],
            s["detector_id"],
            s["detector_version"],
            s["direction"],
            date.fromisoformat(s["signal_date"]),
        )

    same_day = load_same_day(db, (key(i, s) for i in items for s in i["signals"]))
    for item in items:
        for s in item["signals"]:
            s.update(same_day[key(item, s)])
        wide = [s for s in item["signals"] if s["direction"] == direction and s["market_wide"]]
        top = max(
            wide,
            key=lambda s: (s["same_day_count"], s["signal_date"], s["detector_id"]),
            default=None,
        )
        item["market_wide_move"] = (
            None
            if top is None
            else {
                k: top[k]
                for k in (
                    "detector_id",
                    "direction",
                    "signal_date",
                    "same_day_count",
                    "same_day_share",
                )
            }
        )


def compute_confluence(
    db: Session,
    *,
    direction: str = "bullish",
    index_code: str | None = None,
    min_traded_value: float | None = None,
    include_experimental: bool = False,
    actionable_only: bool = False,
    weights: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Rank every ticker with a live pending signal in ``direction``; no score is served."""
    weights = dict(weights or configured_weights())
    detectors = {(d.id, d.version): d for d in list_detectors()}
    able = sum(1 for d in detectors.values() if direction in d.directions)

    raw, tickers = _load_pending(db, detectors, index_code, include_experimental or actionable_only)
    closes, as_of = _latest_closes(db, tickers)
    signals = drop_stale_and_duplicates(raw, closes)
    _attach_stats(db, signals)
    _attach_market_ratings(db, signals)

    facts: dict[int, TickerFacts] = {}
    for s in signals:
        symbol, code, sector, mkt = tickers[s.ticker_id]
        facts.setdefault(
            s.ticker_id, TickerFacts(s.ticker_id, symbol, code, sector, rating_market=mkt)
        ).signals.append(s)
    facts = {tid: f for tid, f in facts.items() if any(s.direction == direction for s in f.signals)}

    index_ids = {s.index_id for s in signals if s.ticker_id in facts}
    traded, liq_pct = _index_liquidity(db, index_ids) if index_ids else ({}, {})
    fundamentals = _fundamentals_percentiles(db, index_ids) if index_ids else {}
    for tid, f in facts.items():
        f.traded_value = traded.get(tid)
        f.liquidity_pct = liq_pct.get(tid)
        f.roe_pct, f.pbv_pct = fundamentals.get(tid, (None, None))

    edge_universe = [
        s.edge_ci_low
        for f in facts.values()
        for s in f.signals
        if s.direction == direction and s.edge_status == EDGE and s.edge_ci_low is not None
    ]
    items = [
        score_ticker(
            f,
            direction,
            edge_universe=edge_universe,
            able_detectors=able,
            weights=weights,
            include_market_rating=True,
        )
        for f in facts.values()
    ]
    if min_traded_value is not None:
        items = [
            i
            for i in items
            if i["median_traded_value_20d"] is not None
            and i["median_traded_value_20d"] >= min_traded_value
        ]
    if actionable_only:
        items = [i for i in items if i["actionable"]]
    # #221 fallback: the score failed its holdout, so it is withheld and does not order rows.
    for i in items:
        i["score"] = None
        i["score_reason"] = i["score_reason"] or NOT_VALIDATED_REASON
    items.sort(
        key=lambda i: (
            i["score_reason"] == NO_PROVEN_SIGNAL_REASON,
            -i["agreement_count"],
            -i["components"]["freshness"],
            i["symbol"],
        )
    )
    _attach_same_day(db, items, direction)
    return {
        "as_of": as_of.isoformat() if as_of else None,
        "direction": direction,
        "horizon_bars": DEFAULT_HORIZON,
        "weights": weights,
        "items": items,
    }
