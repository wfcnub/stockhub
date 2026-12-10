"""Liquidity and market-cap tiers frozen on signal events at fire time (#189).

Both tiers are terciles of a cross-section taken on the event's ``signal_date`` within the
ticker's home exchange, using only data dated on or before that day:

- ``liquidity_tier``: the 20-bar median of close x volume (traded value), ranked against
  every ticker of the same exchange that has 20 bars by that date.
- ``mcap_tier``: the latest ``key_metrics.market_cap`` observed on or before the fire date
  (at most ``MCAP_MAX_AGE_DAYS`` old), ranked against the same exchange's tickers that
  traded that day. No observation, or too few peers, gives ``unknown``. Market-cap history
  is short, so most older events are ``unknown``; that is reported, not back-filled with
  today's value (which would leak the future).

Tiers are written once, for events whose ``liquidity_tier`` is still NULL, and are not
part of ``bucket``/``bucket_hash``, so existing bucket stats are unchanged.
"""

from __future__ import annotations

import logging
import math
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Sequence
from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Index, KeyMetric, SignalEvent, SignalOutcome, Ticker
from app.models.price import DailyPrice

logger = logging.getLogger(__name__)

TIER_VALUES = ("low", "mid", "high", "unknown")
LIQUIDITY_WINDOW_BARS = 20
# Calendar days of price history loaded before the first fire date; covers 20 bars plus
# long market holidays (e.g. Lebaran).
_PRICE_LOOKBACK_DAYS = 60
MCAP_MAX_AGE_DAYS = 120
MIN_PEERS = 10
MIN_REPORT_N = 30
_UPDATE_CHUNK = 1000


def tercile_tier(value: float | None, sorted_population: Sequence[float]) -> str:
    """Return low/mid/high by the value's rank in the population, else ``unknown``."""
    if value is None or not math.isfinite(value) or len(sorted_population) < MIN_PEERS:
        return "unknown"
    pct = bisect_right(sorted_population, value) / len(sorted_population)
    if pct <= 1 / 3:
        return "low"
    if pct <= 2 / 3:
        return "mid"
    return "high"


def _exchange_snapshot(db: Session, exchange: str, dates: Sequence[date]) -> pd.DataFrame:
    """One row per (ticker, fire date) with the 20-bar median traded value and market cap."""
    start = dates[0] - timedelta(days=_PRICE_LOOKBACK_DAYS)
    end = dates[-1]
    price_rows = db.execute(
        select(DailyPrice.ticker_id, DailyPrice.date, DailyPrice.close, DailyPrice.volume)
        .join(Ticker, Ticker.id == DailyPrice.ticker_id)
        .where(Ticker.exchange == exchange, DailyPrice.date >= start, DailyPrice.date <= end)
        .order_by(DailyPrice.ticker_id, DailyPrice.date)
    ).all()
    columns = ["ticker_id", "date", "median_tv", "market_cap"]
    if not price_rows:
        return pd.DataFrame(columns=columns)

    px = pd.DataFrame(price_rows, columns=["ticker_id", "date", "close", "volume"])
    px["tv"] = pd.to_numeric(px["close"], errors="coerce") * pd.to_numeric(
        px["volume"], errors="coerce"
    )
    px["median_tv"] = px.groupby("ticker_id", sort=False)["tv"].transform(
        lambda s: s.rolling(LIQUIDITY_WINDOW_BARS, min_periods=LIQUIDITY_WINDOW_BARS).median()
    )
    wanted = set(dates)
    snap = px.loc[px["date"].isin(wanted), ["ticker_id", "date", "median_tv"]].copy()
    if snap.empty:
        return pd.DataFrame(columns=columns)
    snap["date"] = pd.to_datetime(snap["date"])

    km_rows = db.execute(
        select(KeyMetric.ticker_id, KeyMetric.observation_date, KeyMetric.market_cap)
        .join(Ticker, Ticker.id == KeyMetric.ticker_id)
        .where(
            Ticker.exchange == exchange,
            KeyMetric.market_cap.is_not(None),
            KeyMetric.market_cap > 0,
            KeyMetric.observation_date <= end,
            KeyMetric.observation_date >= dates[0] - timedelta(days=MCAP_MAX_AGE_DAYS),
        )
    ).all()
    if km_rows:
        km = pd.DataFrame(km_rows, columns=["ticker_id", "obs_date", "market_cap"])
        km["obs_date"] = pd.to_datetime(km["obs_date"])
        km["market_cap"] = km["market_cap"].astype("float64")
        snap = pd.merge_asof(
            snap.sort_values("date"),
            km.sort_values("obs_date"),
            left_on="date",
            right_on="obs_date",
            by="ticker_id",
            direction="backward",
            tolerance=pd.Timedelta(days=MCAP_MAX_AGE_DAYS),
        ).drop(columns=["obs_date"])
    else:
        snap["market_cap"] = np.nan
    snap["date"] = snap["date"].dt.date
    return snap[columns]


def _tiers_for_exchange(
    db: Session, exchange: str, events: Sequence[tuple[int, int, date]]
) -> list[dict[str, Any]]:
    dates = sorted({d for _, _, d in events})
    snap = _exchange_snapshot(db, exchange, dates)

    values: dict[tuple[int, date], tuple[float | None, float | None]] = {}
    liq_pop: dict[date, list[float]] = {}
    mcap_pop: dict[date, list[float]] = {}
    for d, group in snap.groupby("date", sort=False):
        liq = group["median_tv"].to_numpy(dtype="float64")
        cap = group["market_cap"].to_numpy(dtype="float64")
        liq_pop[d] = sorted(float(v) for v in liq if math.isfinite(v))
        mcap_pop[d] = sorted(float(v) for v in cap if math.isfinite(v))
        for tid, lv, cv in zip(group["ticker_id"].to_numpy(), liq, cap, strict=True):
            values[(int(tid), d)] = (
                float(lv) if math.isfinite(lv) else None,
                float(cv) if math.isfinite(cv) else None,
            )

    out: list[dict[str, Any]] = []
    for event_id, ticker_id, d in events:
        liq_v, cap_v = values.get((ticker_id, d), (None, None))
        out.append(
            {
                "id": event_id,
                "liquidity_tier": tercile_tier(liq_v, liq_pop.get(d, [])),
                "mcap_tier": tercile_tier(cap_v, mcap_pop.get(d, [])),
            }
        )
    return out


def assign_event_tiers(db: Session) -> int:
    """Tier every event whose ``liquidity_tier`` is NULL; returns the number of rows set.

    The caller commits. Already-tiered events are never touched.
    """
    rows = db.execute(
        select(SignalEvent.id, SignalEvent.ticker_id, SignalEvent.signal_date, Ticker.exchange)
        .join(Ticker, Ticker.id == SignalEvent.ticker_id)
        .where(SignalEvent.liquidity_tier.is_(None))
    ).all()
    if not rows:
        return 0

    by_exchange: dict[str, list[tuple[int, int, date]]] = defaultdict(list)
    for r in rows:
        by_exchange[str(r.exchange)].append((int(r.id), int(r.ticker_id), r.signal_date))

    total = 0
    for exchange, events in sorted(by_exchange.items()):
        params = _tiers_for_exchange(db, exchange, events)
        for i in range(0, len(params), _UPDATE_CHUNK):
            db.execute(update(SignalEvent), params[i : i + _UPDATE_CHUNK])
        total += len(params)
        logger.info("Signal tiers: exchange=%s events=%d", exchange, len(params))
    return total


def tier_breakdown(
    db: Session,
    *,
    detector_ids: Sequence[str],
    horizon: int,
    index_code: str | None = None,
    n_bootstrap: int = 1000,
    seed: int = 42,
) -> str:
    """Markdown breakdown of resolved outcomes by liquidity and market-cap tier."""
    from app.detectors import get_detector
    from app.signals.stats import _aggregate_group, _compute_ticker_baseline_means, _OutcomeRow

    lines: list[str] = [
        f"Horizon {horizon} bars, net of fees, scope {index_code.upper() if index_code else 'ALL'}."
        f" Groups with n < {MIN_REPORT_N} are suppressed. Excess = signal minus the same"
        " ticker's unconditional return, 95% cluster-bootstrap CI.",
        "",
    ]
    for det_id in detector_ids:
        det = get_detector(det_id)
        stmt = (
            select(
                SignalEvent.ticker_id,
                Ticker.symbol,
                SignalEvent.signal_date,
                SignalEvent.direction,
                SignalEvent.sub_type,
                SignalEvent.liquidity_tier,
                SignalEvent.mcap_tier,
                SignalOutcome.status,
                SignalOutcome.exit_return_pct,
                SignalOutcome.fee_bps,
                SignalOutcome.mfe_pct,
                SignalOutcome.mae_pct,
            )
            .join(SignalOutcome, SignalOutcome.event_id == SignalEvent.id)
            .join(Ticker, Ticker.id == SignalEvent.ticker_id)
            .outerjoin(Index, Index.id == Ticker.index_id)
            .where(
                SignalEvent.detector_id == det.id,
                SignalEvent.detector_version == det.version,
                SignalOutcome.horizon_bars == horizon,
            )
        )
        if index_code:
            stmt = stmt.where(Index.code == index_code.upper())
        raw = db.execute(stmt).all()
        baseline = _compute_ticker_baseline_means(
            db, sorted({int(r.ticker_id) for r in raw}), [horizon]
        )

        groups: dict[tuple[str, str], list[_OutcomeRow]] = defaultdict(list)
        for r in raw:
            row = _OutcomeRow(
                ticker_id=int(r.ticker_id),
                symbol=str(r.symbol),
                index_code=None,
                detector_id=det.id,
                detector_version=det.version,
                signal_date=r.signal_date,
                direction=str(r.direction),
                sub_type=str(r.sub_type),
                context={},
                bucket={},
                horizon_bars=horizon,
                status=str(r.status),
                exit_return_pct=r.exit_return_pct,
                fee_bps=float(r.fee_bps),
                mfe_pct=r.mfe_pct,
                mae_pct=r.mae_pct,
            )
            groups[("all", "all")].append(row)
            groups[("liquidity", r.liquidity_tier or "untiered")].append(row)
            groups[("market cap", r.mcap_tier or "untiered")].append(row)

        lines += [
            f"### {det.id} v{det.version}",
            "",
            "| Dimension | Tier | n | Win rate | Expectancy % | Excess % [95% CI] |",
            "|---|---|---:|---:|---:|---|",
        ]
        order = ("low", "mid", "high", "unknown", "untiered")
        keys = [("all", "all")] + [
            (dim, t) for dim in ("liquidity", "market cap") for t in order if (dim, t) in groups
        ]
        for dim, tier in keys:
            agg = _aggregate_group(
                groups[(dim, tier)],
                baseline,
                n_bootstrap=n_bootstrap,
                rng=np.random.default_rng(seed),
            )
            n = int(agg["n"])
            if n < MIN_REPORT_N:
                lines.append(f"| {dim} | {tier} | {n} | n<{MIN_REPORT_N} | | |")
                continue
            exc = agg["baseline_excess_pct"]
            exc_txt = (
                f"{exc:+.2f} [{agg['baseline_excess_ci_low']:+.2f}, "
                f"{agg['baseline_excess_ci_high']:+.2f}]"
                if exc is not None
                else "n/a"
            )
            lines.append(
                f"| {dim} | {tier} | {n} | {agg['win_rate'] * 100:.1f}% | "
                f"{agg['expectancy_pct']:+.2f} | {exc_txt} |"
            )
        lines.append("")
    return "\n".join(lines)
