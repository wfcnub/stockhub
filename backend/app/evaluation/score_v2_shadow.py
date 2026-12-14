"""Log ``score_v2`` point-in-time after the daily JCI sync (#342, pre-registration on #221).

The spec is frozen: the terms, gate and weights come from ``score_ticker`` and
``app.evaluation.score_v2``; edge status is the live pooled ``signal_bucket_stats`` row of that
day. The universe is every JCI ticker (active or not) with a bar on the session. A session is
written once, only on its own date (Jakarta), and never recomputed or backfilled. Nothing is
served: until the evaluation, read only health counts (the ``score_v2_shadow_days`` columns).
No returns are read or stored here.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from types import SimpleNamespace
from typing import Any

import numpy as np
from sqlalchemy import select, true
from sqlalchemy.orm import Session

from app.detectors import list_detectors
from app.evaluation.confluence import LIQUIDITY_WINDOW, _rolling_median_traded_value
from app.evaluation.score_v2 import DEFAULT_MIN_TIER, MIN_TIER_CHOICES, _scored, gate
from app.models import DailyPrice, Index, SignalEvent, SignalOutcome, Ticker
from app.models.score_shadow import ScoreShadowDay, ScoreShadowRow
from app.signals.confluence import (
    PendingSignal,
    TickerFacts,
    _attach_stats,
    configured_weights,
    drop_stale_and_duplicates,
    score_ticker,
)
from app.signals.edge import EDGE, edge_status_of_row, load_scoped_stats
from app.signals.stats import compute_strategy_bucket_hash, extract_strategy_id
from app.signals.tiers import tercile_tier
from app.sync.market_time import local_today, now_utc

logger = logging.getLogger(__name__)

SHADOW_INDEX = "JCI"
SHADOW_TZ = "Asia/Jakarta"
DIRECTION = "bullish"
HORIZON = 20


def _recent_bars(db: Session, index_id: int, session: date) -> dict[int, tuple[str, list[Any]]]:
    """Each index ticker's last ``HORIZON + 1`` closes up to ``session``, oldest first."""
    recent = (
        select(DailyPrice.date, DailyPrice.close, DailyPrice.volume)
        .where(
            DailyPrice.ticker_id == Ticker.id,
            DailyPrice.close.is_not(None),
            DailyPrice.date <= session,
        )
        .order_by(DailyPrice.date.desc())
        .limit(HORIZON + 1)
        .lateral("recent")
    )
    rows = db.execute(
        select(Ticker.id, Ticker.symbol, recent.c.date, recent.c.close, recent.c.volume)
        .select_from(Ticker)
        .join(recent, true())
        .where(Ticker.index_id == index_id)
        .order_by(Ticker.id, recent.c.date)
    ).all()
    out: dict[int, tuple[str, list[Any]]] = {}
    for r in rows:
        out.setdefault(int(r.id), (str(r.symbol), []))[1].append(r)
    return out


def _median_traded_value(bars: list[Any]) -> float | None:
    last = bars[-LIQUIDITY_WINDOW:]
    closes = np.asarray([b.close for b in last], dtype=np.float64)
    volumes = np.asarray([np.nan if b.volume is None else b.volume for b in last], dtype=np.float64)
    value = _rolling_median_traded_value(closes, volumes)[-1]
    return None if np.isnan(value) else float(value)


def _edge_strategies(db: Session, index_id: int) -> list[list[str]]:
    """Strategies whose pooled edge status is ``edge`` with a bullish signal in their stats."""
    detectors = {(d.id, d.version) for d in list_detectors()}
    strategy_type = SignalEvent.context["strategy_type"].as_string()
    graded = db.execute(
        select(
            SignalEvent.detector_id,
            SignalEvent.detector_version,
            SignalEvent.sub_type,
            strategy_type,
        )
        .join(SignalOutcome, SignalOutcome.event_id == SignalEvent.id)
        .join(Ticker, Ticker.id == SignalEvent.ticker_id)
        .where(
            Ticker.index_id == index_id,
            SignalEvent.direction == DIRECTION,
            SignalOutcome.horizon_bars == HORIZON,
            SignalOutcome.status != "pending",
            SignalOutcome.exit_return_pct.is_not(None),
        )
        .distinct()
    ).all()
    keys = {
        (det, ver, extract_strategy_id(det, DIRECTION, sub, {"strategy_type": st}))
        for det, ver, sub, st in graded
        if (det, ver) in detectors
    }
    stats = load_scoped_stats(
        db,
        detector_ids={k[0] for k in keys},
        bucket_hashes={compute_strategy_bucket_hash(k[2]) for k in keys},
        horizons=[HORIZON],
        home_scopes=[SHADOW_INDEX],
    )
    return sorted(
        [det, ver, strategy]
        for det, ver, strategy in keys
        if edge_status_of_row(
            stats.get((det, ver, compute_strategy_bucket_hash(strategy), HORIZON, SHADOW_INDEX))
        )
        == EDGE
    )


def _live_signals(
    db: Session, index_id: int, bars: dict[int, tuple[str, list[Any]]], session: date
) -> list[PendingSignal]:
    """Signals at most ``HORIZON`` bars old on tickers that traded on ``session``."""
    detectors = {(d.id, d.version): d for d in list_detectors()}
    today = {tid: v for tid, v in bars.items() if v[1][-1].date == session}
    if not today:
        return []
    ages = {
        tid: {b.date: len(rows) - 1 - i for i, b in enumerate(rows)}
        for tid, (_, rows) in today.items()
    }
    events = db.scalars(
        select(SignalEvent)
        .where(
            SignalEvent.ticker_id.in_(list(today)),
            SignalEvent.signal_date >= min(rows[0].date for _, rows in today.values()),
            SignalEvent.signal_date <= session,
        )
        .order_by(SignalEvent.id)
    ).all()
    signals: list[PendingSignal] = []
    for e in events:
        detector = detectors.get((e.detector_id, e.detector_version))
        age = ages[e.ticker_id].get(e.signal_date)
        if detector is None or age is None:
            continue
        signals.append(
            PendingSignal(
                event_id=int(e.id),
                ticker_id=int(e.ticker_id),
                symbol=today[e.ticker_id][0],
                index_id=index_id,
                detector=detector,
                strategy_id=extract_strategy_id(e.detector_id, e.direction, e.sub_type, e.context),
                direction=str(e.direction),
                sub_type=str(e.sub_type),
                signal_date=e.signal_date,
                age_bars=age,
                invalidation_level=e.invalidation_level,
            )
        )
    closes = {tid: float(rows[-1].close) for tid, (_, rows) in today.items()}
    live = drop_stale_and_duplicates(signals, closes, horizon=HORIZON)
    _attach_stats(db, live)
    return live


def log_shadow_scores(db: Session, *, now: datetime | None = None) -> ScoreShadowDay | None:
    """Write today's session once. Returns ``None`` when there is nothing to write."""
    index = db.scalar(select(Index).where(Index.code == SHADOW_INDEX))
    if index is None:
        return None
    today = local_today(now or now_utc(), SHADOW_TZ)
    bars = _recent_bars(db, index.id, today)
    if not any(rows[-1].date == today for _, rows in bars.values()):
        logger.info("score_v2 shadow: no %s session on %s, nothing logged", SHADOW_INDEX, today)
        return None
    if db.get(ScoreShadowDay, (SHADOW_INDEX, today)) is not None:
        logger.info("score_v2 shadow: %s already logged, left unchanged", today)
        return None

    medians = {tid: _median_traded_value(rows) for tid, (_, rows) in bars.items()}
    population = sorted(v for v in medians.values() if v is not None)

    facts: dict[int, TickerFacts] = {}
    for s in _live_signals(db, index.id, bars, today):
        facts.setdefault(
            s.ticker_id, TickerFacts(s.ticker_id, s.symbol, SHADOW_INDEX, None)
        ).signals.append(s)
    facts = {t: f for t, f in facts.items() if any(s.direction == DIRECTION for s in f.signals)}

    able = sum(1 for d in list_detectors() if DIRECTION in d.directions)
    universe = [
        s.edge_ci_low
        for f in facts.values()
        for s in f.signals
        if s.direction == DIRECTION and s.edge_status == EDGE and s.edge_ci_low is not None
    ]
    weights = configured_weights()  # required by score_ticker; score_v2 has its own weights
    observations = []
    viable: dict[str, bool] = {}
    for tid, f in facts.items():
        scored = score_ticker(
            f, DIRECTION, edge_universe=universe, able_detectors=able, weights=weights
        )
        viable[f.symbol] = scored["score"] is not None
        observations.append(
            SimpleNamespace(
                index_code=SHADOW_INDEX,
                eval_date=today,
                symbol=f.symbol,
                excess_pct=0.0,  # no outcome exists or is read at logging time
                early_exit=False,
                components=scored["components"],
                liquidity_tier=tercile_tier(medians.get(tid), population),
            )
        )
    terms, _ = gate(observations, min_tier=MIN_TIER_CHOICES[0], able_detectors=able)
    passing, _ = gate(
        [o for o in observations if viable[o.symbol]],
        min_tier=DEFAULT_MIN_TIER,
        able_detectors=able,
    )
    scores = {r.symbol: r.score for r in _scored(passing)}
    term_of = {r.symbol: r.components for r in terms}
    tier_of = {o.symbol: o.liquidity_tier for o in observations}
    edge_keys = _edge_strategies(db, index.id)

    day = ScoreShadowDay(
        index_code=SHADOW_INDEX,
        log_date=today,
        candidates=len(facts),
        eligible_rows=len(scores),
        distinct_scores=len(set(scores.values())),
        edge_strategies=len(edge_keys),
        edge_strategy_keys=edge_keys,
    )
    db.add(day)
    db.flush()
    for tid, f in facts.items():
        db.add(
            ScoreShadowRow(
                index_code=SHADOW_INDEX,
                log_date=today,
                ticker_id=tid,
                symbol=f.symbol,
                score=scores.get(f.symbol),
                agreement=term_of[f.symbol]["agreement"],
                freshness=term_of[f.symbol]["freshness"],
                edge=term_of[f.symbol]["edge"],
                has_viable_signal=viable[f.symbol],
                liquidity_tier=tier_of[f.symbol],
                median_traded_value_20d=medians.get(tid),
                signals=[s.as_dict() for s in sorted(f.signals, key=lambda s: s.event_id)],
            )
        )
    db.commit()
    logger.info(
        "score_v2 shadow %s: candidates=%d eligible=%d edge_strategies=%d",
        today,
        day.candidates,
        day.eligible_rows,
        day.edge_strategies,
    )
    return day
