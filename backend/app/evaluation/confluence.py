"""Read-only point-in-time walk-forward evaluation of confluence score weights (#221).

Validates ``CONFLUENCE_WEIGHT_*`` out-of-sample on the ``>= test_start`` split (default
``2024-01-01``) by computing each ticker's confluence score point-in-time and tabulating
forward 20-bar excess return (vs the ticker's own past-only random-entry baseline, net of
market fees) across score deciles.

Point-in-time integrity (zero look-ahead):
- Strategy edge status, CI lower bound and decay clock (``edge_window_bars``,
  ``half_edge_bars``) are computed strictly from dev signals whose outcome window resolved
  before ``test_start`` (``exit_date < test_start``), per home index scope (#318), using
  the same past-only baseline (#302) and per-group seeded cluster bootstrap (#319).
- On each test evaluation date ``t >= test_start``:
  - Only signals with ``signal_date <= t``, ``0 <= age_bars <= horizon`` and not
    invalidated by ``close[t]`` are active (matching ``drop_stale_and_duplicates``).
  - Liquidity uses the 20-bar median traded value up to ``t``, ranked within the index
    as of ``t``.
  - Fundamentals use the latest non-stale ``key_metrics`` observation with
    ``observation_date <= t``, ranked within sector (or index for small sectors) as of ``t``.
  - Forward return is ``close[t + horizon]`` vs ``close[t]`` net of market fee, minus the
    ticker's own trailing 504-bar mean return ending strictly before ``t``.

The decision view is ``score_v2`` (``app/evaluation/score_v2.py``), judged within date with
month-block CIs. ``within_date`` diagnoses the current score the same way. The pooled deciles
mix period effects into tied scores and are context only.

Never writes to the database. Run via::

    cd backend && uv run python -m app.evaluation.confluence --synthetic
    cd backend && uv run python -m app.evaluation.confluence --index JCI --format markdown
    cd backend && uv run python -m app.evaluation.confluence --holdout-check
"""

from __future__ import annotations

import argparse
import bisect
import json
import os
import sys
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

# Allow `--synthetic` runs without requiring a live DATABASE_URL in the shell;
# `app.signals.confluence` eagerly imports `app.config.settings`.
if "--synthetic" in sys.argv:
    os.environ.setdefault(
        "DATABASE_URL", "postgresql+psycopg://synthetic:synthetic@localhost:5432/synthetic"
    )

import numpy as np
import pandas as pd

from app.detectors import SignalDetector, list_detectors
from app.detectors.base import DEFAULT_HORIZON, DEFAULT_HORIZONS
from app.evaluation.baseline import PastBaseline, signed_baseline
from app.evaluation.evaluator import _cluster_bootstrap
from app.evaluation.holdout import (
    HOLDOUT_INDEX,
    format_holdout_json,
    format_holdout_markdown,
    run_holdout_check,
)
from app.evaluation.score_v2 import (
    DEFAULT_MIN_TIER,
    MIN_TIER_CHOICES,
    evaluate_score_v2,
    render_score_v2_markdown,
)
from app.evaluation.within_date import evaluate_within_date, render_within_date_markdown
from app.signals.confluence import (
    COMPONENTS,
    DIRECTIONS,
    FUNDAMENTALS_STALE_AFTER_DAYS,
    MIN_SECTOR_PEERS,
    PBV_MAX_PLAUSIBLE,
    PendingSignal,
    TickerFacts,
    _maturity,
    configured_weights,
    decay_clock,
    drop_stale_and_duplicates,
    percentile_rank,
    score_ticker,
)
from app.signals.edge import EDGE, UNPROVEN, EdgeStatus, derive_edge_status
from app.signals.grader import get_market_fee_bps
from app.signals.stats import (
    LOW_SAMPLE_THRESHOLD,
    compute_strategy_bucket_hash,
    extract_strategy_id,
    group_rng,
)
from app.signals.tiers import MIN_PEERS as TIER_MIN_PEERS
from app.signals.tiers import TIER_VALUES, tercile_tier

DEFAULT_TEST_START = date(2024, 1, 1)
DEFAULT_STEP_BARS = 5
DEFAULT_DECILES = 10
DEFAULT_BOOTSTRAP = 1000
DEFAULT_SEED = 42
LIQUIDITY_WINDOW = 20
DIAGNOSTIC_COMPONENTS: tuple[str, ...] = ("edge", "agreement", "freshness", "liquidity")
FUNDAMENTALS_MIN_COVERAGE_PCT = 50.0
LIQUIDITY_TIER_ORDER: tuple[str, ...] = ("high", "mid", "low", "unknown")
# Additional round-trip slippage (bps) on top of market fee_bps by liquidity tercile (#221).
DEFAULT_TIER_SLIPPAGE_BPS: dict[str, float] = {
    "high": 10.0,
    "mid": 50.0,
    "low": 200.0,
    "unknown": 200.0,
}


def default_tier_slippage_bps() -> dict[str, float]:
    return dict(DEFAULT_TIER_SLIPPAGE_BPS)


# --------------------------------------------------------------------------- data shapes


@dataclass(frozen=True)
class ConfluenceWalkForwardConfig:
    test_start: date = DEFAULT_TEST_START
    direction: str = "bullish"
    horizon: int = DEFAULT_HORIZON
    horizons: tuple[int, ...] = DEFAULT_HORIZONS
    step_bars: int = DEFAULT_STEP_BARS
    n_deciles: int = DEFAULT_DECILES
    include_experimental: bool = False
    weights: dict[str, float] = field(default_factory=configured_weights)
    tier_slippage_bps: dict[str, float] = field(default_factory=default_tier_slippage_bps)
    n_bootstrap: int = DEFAULT_BOOTSTRAP
    seed: int = DEFAULT_SEED
    v2_min_tier: str = DEFAULT_MIN_TIER
    # Calibrate on outcomes resolved before this date (default: ``test_start``).
    calibration_end: date | None = None
    # Last day any test forward window may reach (default: end of data).
    test_end: date | None = None

    @property
    def calibration_cutoff(self) -> date:
        return self.calibration_end or self.test_start

    def __post_init__(self) -> None:
        if self.calibration_cutoff > self.test_start:
            raise ValueError("calibration_end must not be after test_start")
        if self.test_end is not None and self.test_end < self.test_start:
            raise ValueError("test_end must not be before test_start")
        if self.v2_min_tier not in MIN_TIER_CHOICES:
            raise ValueError(f"v2_min_tier must be one of {MIN_TIER_CHOICES}")
        if self.direction not in DIRECTIONS:
            raise ValueError(f"direction must be one of {DIRECTIONS}, got {self.direction!r}")
        if self.horizon <= 0:
            raise ValueError(f"horizon must be > 0, got {self.horizon}")
        if self.step_bars <= 0:
            raise ValueError(f"step_bars must be > 0, got {self.step_bars}")
        if self.n_deciles < 2:
            raise ValueError(f"n_deciles must be >= 2, got {self.n_deciles}")
        missing = [c for c in COMPONENTS if c not in self.weights]
        if missing:
            raise ValueError(f"weights missing components: {missing}")
        if any(v < 0 for v in self.weights.values()) or sum(self.weights.values()) <= 0:
            raise ValueError("weights must be non-negative with positive sum")
        missing_tiers = [t for t in TIER_VALUES if t not in self.tier_slippage_bps]
        if missing_tiers:
            raise ValueError(f"tier_slippage_bps missing tiers: {missing_tiers}")
        if any(v < 0 for v in self.tier_slippage_bps.values()):
            raise ValueError("tier_slippage_bps values must be non-negative")


@dataclass
class TickerSeries:
    ticker_id: int
    symbol: str
    index_id: int
    index_code: str
    sector: str | None
    dates: list[date]
    closes: np.ndarray  # float64
    medians_20d: np.ndarray  # float64, rolling 20-bar median of close * volume (nan if < 20)
    is_active: bool = True
    date_to_idx: dict[date, int] = field(init=False)

    def __post_init__(self) -> None:
        self.date_to_idx = {d: i for i, d in enumerate(self.dates)}


@dataclass(frozen=True)
class FundamentalObs:
    observation_date: date
    roe: float | None
    pbv: float | None


@dataclass(frozen=True)
class HistoricalSignal:
    event_id: int
    ticker_id: int
    symbol: str
    index_id: int
    index_code: str
    detector: SignalDetector
    strategy_id: str
    direction: str
    sub_type: str
    signal_date: date
    invalidation_level: float | None
    # horizon_bars -> (status, exit_return_pct, fee_bps)
    outcomes: dict[int, tuple[str, float | None, float]]


@dataclass(frozen=True)
class StrategyDevStats:
    edge_status: EdgeStatus
    edge_ci_low: float | None
    expectancy_pct: float | None
    low_sample: bool
    edge_window_bars: int | None
    half_edge_bars: float | None


@dataclass(frozen=True)
class ScoredObservation:
    eval_date: date
    ticker_id: int
    symbol: str
    index_code: str
    score: float
    components: dict[str, float]
    missing: tuple[str, ...]
    net_return_pct: float
    baseline_pct: float
    excess_pct: float
    fee_bps: float = 0.0
    liquidity_tier: str = "unknown"
    early_exit: bool = False


@dataclass
class ConfluenceEvalDataset:
    tickers: dict[int, TickerSeries]
    signals: list[HistoricalSignal]
    fundamentals: dict[int, list[FundamentalObs]]  # ticker_id -> ascending by observation_date
    detectors: dict[tuple[str, str], SignalDetector]
    data_source: str
    is_synthetic: bool = False


# --------------------------------------------------------------------------- helpers


def _rolling_median_traded_value(closes: np.ndarray, volumes: np.ndarray) -> np.ndarray:
    """Point-in-time rolling 20-bar median of close * volume (NaN until 20 valid bars)."""
    if len(closes) == 0:
        return np.array([], dtype=np.float64)
    tv = np.where((closes > 0) & (volumes >= 0), closes * volumes, np.nan)
    return (
        pd.Series(tv)
        .rolling(LIQUIDITY_WINDOW, min_periods=LIQUIDITY_WINDOW)
        .median()
        .to_numpy(dtype=np.float64)
    )


def _rank_array(values: np.ndarray) -> np.ndarray:
    """Average-tie ranks in [1, n] for Spearman correlation (pure numpy/pandas)."""
    return pd.Series(values).rank(method="average").to_numpy(dtype=np.float64)


def spearman_correlation(x: Sequence[float], y: Sequence[float]) -> float | None:
    """Spearman rank correlation between ``x`` and ``y``, or None if undefined (< 2 or constant)."""
    if len(x) != len(y) or len(x) < 2:
        return None
    rx = _rank_array(np.asarray(x, dtype=np.float64))
    ry = _rank_array(np.asarray(y, dtype=np.float64))
    rx_c = rx - rx.mean()
    ry_c = ry - ry.mean()
    denom = float(np.sqrt(np.sum(rx_c * rx_c) * np.sum(ry_c * ry_c)))
    if denom <= 0.0:
        return None
    return float(np.sum(rx_c * ry_c) / denom)


def _compute_dev_strategy_stats(
    dataset: ConfluenceEvalDataset,
    past_baseline: PastBaseline,
    cfg: ConfluenceWalkForwardConfig,
) -> tuple[dict[tuple[str, str, str, str], StrategyDevStats], int]:
    """Compute per-(index_code, detector_id, detector_version, strategy_id) stats on dev only.

    Strictly purged: a dev signal enters horizon ``h`` only when ``dates[sig_idx + h]`` is before
    the calibration cutoff (never after ``test_start``), so no later price touches
    ``edge_status``, ``edge_ci_low`` or ``decay_clock``.
    """
    all_horizons = tuple(sorted(set(cfg.horizons) | {cfg.horizon}))
    # (index_code, det_id, det_ver, strategy_id, h) -> list[(symbol, sig_date, exit_ret, base_ret)]
    groups: dict[
        tuple[str, str, str, str, int],
        list[tuple[str, date, float, float]],
    ] = defaultdict(list)

    dev_signals_used = 0
    for sig in dataset.signals:
        if sig.signal_date >= cfg.calibration_cutoff:
            continue
        ts = dataset.tickers.get(sig.ticker_id)
        if ts is None:
            continue
        sig_idx = ts.date_to_idx.get(sig.signal_date)
        if sig_idx is None:
            continue
        used_any = False
        for h in all_horizons:
            exit_idx = sig_idx + h
            if exit_idx >= len(ts.dates) or ts.dates[exit_idx] >= cfg.calibration_cutoff:
                continue
            outcome = sig.outcomes.get(h)
            if outcome is None:
                continue
            status, exit_ret, fee_bps = outcome
            if status == "pending" or exit_ret is None:
                continue
            base_ret = signed_baseline(
                past_baseline, sig.ticker_id, h, sig.signal_date, sig.direction, fee_bps
            )
            base_val = float("nan") if base_ret is None else float(base_ret)
            groups[
                (sig.index_code, sig.detector.id, sig.detector.version, sig.strategy_id, h)
            ].append((sig.symbol, sig.signal_date, float(exit_ret), base_val))
            used_any = True
        if used_any:
            dev_signals_used += 1

    # Aggregate each (index, det, ver, strat, h) group
    per_h: dict[
        tuple[str, str, str, str],
        dict[int, tuple[bool, float | None, float | None, float | None, float | None]],
    ] = defaultdict(dict)

    for (code, det_id, det_ver, strat_id, h), rows in groups.items():
        n = len(rows)
        low_sample = n < LOW_SAMPLE_THRESHOLD
        sig_rets = np.asarray([r[2] for r in rows], dtype=np.float64)
        base_rets = np.asarray([r[3] for r in rows], dtype=np.float64)
        sig_hits = (sig_rets > 0.0).astype(np.float64)
        base_hits = np.zeros(n, dtype=np.float64)
        cluster_keys = [(r[0], r[1].isocalendar()[0], r[1].isocalendar()[1]) for r in rows]

        expectancy = float(np.mean(sig_rets))
        paired = ~np.isnan(base_rets)
        mean_excess: float | None = (
            float(np.mean(sig_rets[paired] - base_rets[paired])) if paired.any() else None
        )
        ci_low: float | None = None
        ci_high: float | None = None
        if paired.any() and n >= 2:
            rng = group_rng(cfg.seed, det_id, det_ver, compute_strategy_bucket_hash(strat_id), h)
            _, _, _, exc_ci, _ = _cluster_bootstrap(
                cluster_keys=cluster_keys,
                sig_rets=sig_rets,
                sig_hits=sig_hits,
                base_rets=base_rets,
                base_hits=base_hits,
                n_bootstrap=cfg.n_bootstrap,
                rng=rng,
            )
            if exc_ci is not None:
                ci_low, ci_high = exc_ci
        per_h[(code, det_id, det_ver, strat_id)][h] = (
            low_sample,
            expectancy,
            mean_excess,
            ci_low,
            ci_high,
        )

    out: dict[tuple[str, str, str, str], StrategyDevStats] = {}
    for key, h_map in per_h.items():
        default_tuple = h_map.get(cfg.horizon)
        if default_tuple is None:
            edge_st: EdgeStatus = UNPROVEN
            ci_low_def: float | None = None
            exp_def: float | None = None
            low_def = True
        else:
            low_def, exp_def, _, ci_low_def, ci_high_def = default_tuple
            edge_st = derive_edge_status(low_sample=low_def, ci_low=ci_low_def, ci_high=ci_high_def)
        win, half = decay_clock(
            {h: (None if low else exc) for h, (low, _, exc, _, _) in h_map.items()}
        )
        out[key] = StrategyDevStats(
            edge_status=edge_st,
            edge_ci_low=ci_low_def,
            expectancy_pct=exp_def,
            low_sample=low_def,
            edge_window_bars=win,
            half_edge_bars=half,
        )
    return out, dev_signals_used


def _asof_liquidity(
    tickers: Mapping[int, TickerSeries], eval_date: date
) -> tuple[dict[int, float], dict[int, float], dict[int, str]]:
    """Point-in-time 20-bar median traded value, percentile, and tercile tier as of eval_date."""
    values: dict[int, float] = {}
    per_index: dict[int, list[float]] = defaultdict(list)
    for tid, ts in tickers.items():
        idx = bisect.bisect_right(ts.dates, eval_date) - 1
        if idx < 0:
            continue
        val = ts.medians_20d[idx]
        if not np.isnan(val):
            fval = float(val)
            values[tid] = fval
            per_index[ts.index_id].append(fval)
    sorted_per_index = {iid: sorted(vals) for iid, vals in per_index.items()}
    pct = {
        tid: percentile_rank(sorted_per_index[tickers[tid].index_id], val)
        for tid, val in values.items()
    }
    tiers = {
        tid: tercile_tier(values.get(tid), sorted_per_index.get(ts.index_id, ()))
        for tid, ts in tickers.items()
    }
    return values, pct, tiers


def _asof_fundamentals(
    tickers: Mapping[int, TickerSeries],
    fundamentals: Mapping[int, list[FundamentalObs]],
    eval_date: date,
) -> dict[int, tuple[float | None, float | None]]:
    """Point-in-time ROE and inverse-P/BV percentiles as of ``eval_date``."""
    latest_per_ticker: dict[int, FundamentalObs] = {}
    newest_by_index: dict[int, date] = {}

    for tid, ts in tickers.items():
        obs_list = fundamentals.get(tid)
        if not obs_list:
            continue
        # Binary search for the latest observation_date <= eval_date
        lo, hi = 0, len(obs_list)
        while lo < hi:
            mid = (lo + hi) // 2
            if obs_list[mid].observation_date <= eval_date:
                lo = mid + 1
            else:
                hi = mid
        if lo == 0:
            continue
        obs = obs_list[lo - 1]
        latest_per_ticker[tid] = obs
        prev_newest = newest_by_index.get(ts.index_id)
        if prev_newest is None or obs.observation_date > prev_newest:
            newest_by_index[ts.index_id] = obs.observation_date

    if not latest_per_ticker:
        return {}

    roe: dict[int, float] = {}
    inv_pbv: dict[int, float] = {}
    for tid, obs in latest_per_ticker.items():
        ts = tickers[tid]
        cutoff = newest_by_index[ts.index_id] - timedelta(days=FUNDAMENTALS_STALE_AFTER_DAYS)
        if obs.observation_date < cutoff:
            continue
        if obs.roe is not None:
            roe[tid] = float(obs.roe)
        if obs.pbv is not None and 0.0 < float(obs.pbv) <= PBV_MAX_PLAUSIBLE:
            inv_pbv[tid] = -float(obs.pbv)

    def _ranks(metric: dict[int, float]) -> dict[int, float]:
        by_sector: dict[tuple[int, str | None], list[float]] = defaultdict(list)
        by_index: dict[int, list[float]] = defaultdict(list)
        for tid, v in metric.items():
            ts = tickers[tid]
            by_sector[(ts.index_id, ts.sector)].append(v)
            by_index[ts.index_id].append(v)
        ranked: dict[int, float] = {}
        for tid, v in metric.items():
            ts = tickers[tid]
            peers = by_sector[(ts.index_id, ts.sector)]
            if ts.sector is None or len(peers) < MIN_SECTOR_PEERS:
                peers = by_index[ts.index_id]
            ranked[tid] = percentile_rank(peers, v)
        return ranked

    roe_pct, pbv_pct = _ranks(roe), _ranks(inv_pbv)
    return {tid: (roe_pct.get(tid), pbv_pct.get(tid)) for tid in latest_per_ticker}


def _assign_deciles(scores: np.ndarray, n_deciles: int) -> np.ndarray:
    """Assign each observation to a 1-indexed decile bin (ties merged via duplicates='drop')."""
    if len(scores) == 0:
        return np.array([], dtype=np.int64)
    unique = np.unique(scores)
    if len(unique) <= 1:
        return np.ones(len(scores), dtype=np.int64)
    q = min(n_deciles, len(unique))
    bins = pd.qcut(scores, q=q, labels=False, duplicates="drop")
    return np.asarray(bins, dtype=np.int64) + 1


def _assign_tie_broken_deciles(values: np.ndarray, n_deciles: int) -> np.ndarray:
    """Assign 1-indexed deciles via ``qcut(rank(method='first'))`` (deterministic input order).

    When every value is identical (constant column), returns a single bin ``1`` rather than
    fabricating a slope from arbitrary tie order.
    """
    n = len(values)
    if n == 0:
        return np.array([], dtype=np.int64)
    if len(np.unique(values)) <= 1:
        return np.ones(n, dtype=np.int64)
    q = min(n_deciles, n)
    ranks = pd.Series(values).rank(method="first")
    bins = pd.qcut(ranks, q=q, labels=False)
    return np.asarray(bins, dtype=np.int64) + 1


def _compute_tie_stats(values: np.ndarray) -> dict[str, Any]:
    """Summarize score/component tie compression: unique count, tie share, and modal share."""
    n = len(values)
    if n == 0:
        return {
            "unique_values": 0,
            "tie_share": 0.0,
            "modal_value": None,
            "modal_count": 0,
            "modal_share": 0.0,
        }
    uniq, counts = np.unique(values, return_counts=True)
    tied_obs = int(np.sum(counts[counts > 1]))
    modal_idx = int(np.argmax(counts))
    modal_count = int(counts[modal_idx])
    return {
        "unique_values": int(len(uniq)),
        "tie_share": round(tied_obs / n, 4),
        "modal_value": round(float(uniq[modal_idx]), 4),
        "modal_count": modal_count,
        "modal_share": round(modal_count / n, 4),
    }


def _aggregate_decile_bins(
    observations: Sequence[ScoredObservation],
    values: np.ndarray,
    bin_ids: np.ndarray,
    *,
    seed: int,
    bucket_prefix: str,
    horizon: int,
    n_bootstrap: int,
    include_component_means: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Aggregate observations into decile rows with cluster-bootstrap CIs and monotonicity."""
    decile_rows: list[dict[str, Any]] = []
    if observations:
        unique_deciles = sorted(int(d) for d in np.unique(bin_ids))
        for d_id in unique_deciles:
            mask = bin_ids == d_id
            grp = [o for o, m_flag in zip(observations, mask, strict=True) if bool(m_flag)]
            d_vals = values[mask]
            d_net = np.asarray([o.net_return_pct for o in grp], dtype=np.float64)
            d_base = np.asarray([o.baseline_pct for o in grp], dtype=np.float64)
            d_exc = np.asarray([o.excess_pct for o in grp], dtype=np.float64)
            ci_low: float | None = None
            ci_high: float | None = None
            if len(grp) >= 2:
                rng = group_rng(
                    seed, "confluence", "walkforward", f"{bucket_prefix}:{d_id}", horizon
                )
                cluster_keys = [
                    (o.symbol, o.eval_date.isocalendar()[0], o.eval_date.isocalendar()[1])
                    for o in grp
                ]
                _, _, _, exc_ci, _ = _cluster_bootstrap(
                    cluster_keys=cluster_keys,
                    sig_rets=d_net,
                    sig_hits=(d_net > 0.0).astype(np.float64),
                    base_rets=d_base,
                    base_hits=np.zeros(len(grp), dtype=np.float64),
                    n_bootstrap=n_bootstrap,
                    rng=rng,
                )
                if exc_ci is not None:
                    ci_low, ci_high = round(exc_ci[0], 4), round(exc_ci[1], 4)

            row: dict[str, Any] = {
                "decile": d_id,
                "n": len(grp),
                "score_min": round(float(np.min(d_vals)), 4),
                "score_max": round(float(np.max(d_vals)), 4),
                "score_mean": round(float(np.mean(d_vals)), 4),
                "mean_net_return_pct": round(float(np.mean(d_net)), 4),
                "mean_baseline_pct": round(float(np.mean(d_base)), 4),
                "mean_excess_pct": round(float(np.mean(d_exc)), 4),
                "excess_ci_low": ci_low,
                "excess_ci_high": ci_high,
            }
            if include_component_means:
                row["component_means"] = {
                    c: round(float(np.mean([o.components[c] for o in grp])), 4) for c in COMPONENTS
                }
            decile_rows.append(row)

    decile_excesses = [r["mean_excess_pct"] for r in decile_rows]
    decile_indices = [float(r["decile"]) for r in decile_rows]
    decile_rho = spearman_correlation(decile_indices, decile_excesses)
    obs_rho = spearman_correlation(values.tolist(), [o.excess_pct for o in observations])
    total_steps = max(0, len(decile_rows) - 1)
    monotonic_steps = sum(
        1 for a, b in zip(decile_excesses, decile_excesses[1:], strict=False) if b > a
    )
    strictly_monotonic = total_steps > 0 and monotonic_steps == total_steps
    top_minus_bottom: float | None = (
        round(decile_excesses[-1] - decile_excesses[0], 4) if len(decile_excesses) >= 2 else None
    )
    top_ci_above_bottom_ci = False
    if len(decile_rows) >= 2:
        top_lo = decile_rows[-1]["excess_ci_low"]
        bot_hi = decile_rows[0]["excess_ci_high"]
        if top_lo is not None and bot_hi is not None:
            top_ci_above_bottom_ci = bool(top_lo > bot_hi)
    positive_trend = (
        decile_rho is not None
        and decile_rho > 0.0
        and top_minus_bottom is not None
        and top_minus_bottom > 0.0
    )
    monotonicity = {
        "decile_spearman_rho": None if decile_rho is None else round(decile_rho, 4),
        "obs_spearman_rho": None if obs_rho is None else round(obs_rho, 4),
        "monotonic_steps": monotonic_steps,
        "total_steps": total_steps,
        "strictly_monotonic": strictly_monotonic,
        "top_minus_bottom_excess_pct": top_minus_bottom,
        "top_ci_above_bottom_ci": top_ci_above_bottom_ci,
        "positive_trend": positive_trend,
    }
    return decile_rows, monotonicity


def _evaluate_component_deciles(
    sorted_obs: Sequence[ScoredObservation],
    cfg: ConfluenceWalkForwardConfig,
    fund_cov_pct: float,
) -> dict[str, Any]:
    """Evaluate forward excess by tie-broken decile of each component on its own (#221)."""
    out: dict[str, Any] = {}
    for comp in DIAGNOSTIC_COMPONENTS:
        vals = np.asarray([o.components[comp] for o in sorted_obs], dtype=np.float64)
        tie_stats = _compute_tie_stats(vals)
        bin_ids = _assign_tie_broken_deciles(vals, cfg.n_deciles)
        rows, mono = _aggregate_decile_bins(
            sorted_obs,
            vals,
            bin_ids,
            seed=cfg.seed,
            bucket_prefix=f"comp:{comp}",
            horizon=cfg.horizon,
            n_bootstrap=cfg.n_bootstrap,
            include_component_means=False,
        )
        out[comp] = {
            "skipped": False,
            "is_constant": tie_stats["unique_values"] <= 1,
            "tie_stats": tie_stats,
            "actual_deciles": len(rows),
            "deciles": rows,
            "monotonicity": mono,
        }

    # Fundamentals stays excluded until point-in-time coverage > 50% (Mirabel, #221).
    if fund_cov_pct <= FUNDAMENTALS_MIN_COVERAGE_PCT:
        out["fundamentals"] = {
            "skipped": True,
            "reason": (
                f"point-in-time coverage {fund_cov_pct:.1f}% <= "
                f"{FUNDAMENTALS_MIN_COVERAGE_PCT:g}% threshold"
            ),
            "coverage_pct": fund_cov_pct,
            "actual_deciles": 0,
            "deciles": [],
            "monotonicity": None,
        }
    else:
        vals = np.asarray([o.components["fundamentals"] for o in sorted_obs], dtype=np.float64)
        tie_stats = _compute_tie_stats(vals)
        bin_ids = _assign_tie_broken_deciles(vals, cfg.n_deciles)
        rows, mono = _aggregate_decile_bins(
            sorted_obs,
            vals,
            bin_ids,
            seed=cfg.seed,
            bucket_prefix="comp:fundamentals",
            horizon=cfg.horizon,
            n_bootstrap=cfg.n_bootstrap,
            include_component_means=False,
        )
        out["fundamentals"] = {
            "skipped": False,
            "coverage_pct": fund_cov_pct,
            "is_constant": tie_stats["unique_values"] <= 1,
            "tie_stats": tie_stats,
            "actual_deciles": len(rows),
            "deciles": rows,
            "monotonicity": mono,
        }
    return out


def _evaluate_liquidity_tiers(
    sorted_obs: Sequence[ScoredObservation],
    cfg: ConfluenceWalkForwardConfig,
) -> list[dict[str, Any]]:
    """Forward excess by liquidity tercile tier, net of market fee + tier slippage bps (#221).

    Trade returns deduct ``fee_bps + tier_slippage_bps``; the past-only baseline deducts
    ``fee_bps`` only so execution slippage drag is visible in both net and excess returns.
    """
    by_tier: dict[str, list[ScoredObservation]] = defaultdict(list)
    for o in sorted_obs:
        by_tier[o.liquidity_tier].append(o)

    rows: list[dict[str, Any]] = []
    for tier in LIQUIDITY_TIER_ORDER:
        grp = by_tier.get(tier, [])
        if not grp:
            continue
        slip_bps = float(cfg.tier_slippage_bps[tier])
        slip_pct = slip_bps / 100.0
        mean_fee_bps = float(np.mean([o.fee_bps for o in grp]))
        d_net = np.asarray([o.net_return_pct - slip_pct for o in grp], dtype=np.float64)
        d_base = np.asarray([o.baseline_pct for o in grp], dtype=np.float64)
        d_exc = d_net - d_base
        ci_low: float | None = None
        ci_high: float | None = None
        if len(grp) >= 2:
            rng = group_rng(cfg.seed, "confluence", "walkforward", f"liq_tier:{tier}", cfg.horizon)
            cluster_keys = [
                (o.symbol, o.eval_date.isocalendar()[0], o.eval_date.isocalendar()[1]) for o in grp
            ]
            _, _, _, exc_ci, _ = _cluster_bootstrap(
                cluster_keys=cluster_keys,
                sig_rets=d_net,
                sig_hits=(d_net > 0.0).astype(np.float64),
                base_rets=d_base,
                base_hits=np.zeros(len(grp), dtype=np.float64),
                n_bootstrap=cfg.n_bootstrap,
                rng=rng,
            )
            if exc_ci is not None:
                ci_low, ci_high = round(exc_ci[0], 4), round(exc_ci[1], 4)

        rows.append(
            {
                "tier": tier,
                "n": len(grp),
                "fee_bps": round(mean_fee_bps, 2),
                "slippage_bps": round(slip_bps, 2),
                "total_cost_bps": round(mean_fee_bps + slip_bps, 2),
                "mean_net_return_pct": round(float(np.mean(d_net)), 4),
                "mean_baseline_pct": round(float(np.mean(d_base)), 4),
                "mean_excess_pct": round(float(np.mean(d_exc)), 4),
                "excess_ci_low": ci_low,
                "excess_ci_high": ci_high,
            }
        )
    return rows


# --------------------------------------------------------------------------- core evaluator


def _resolve_exit(
    dates: Sequence[date],
    idx_t: int,
    market_dates: Sequence[date],
    market_idx: int,
    horizon: int,
    test_end: date | None,
) -> tuple[int | None, str]:
    """Exit bar of a forward window: ``full``, ``early``, ``unresolved`` or ``purged``.

    A ticker stopped trading when the market has ``horizon`` bars after the eval date (within
    ``test_end``) but the ticker's last bar in that window comes before the market's last one;
    it exits at that last close (#221). Nothing after ``test_end`` is used. When the market
    itself lacks the bars, the data or test window just ended.
    """
    exit_idx = idx_t + horizon
    if exit_idx < len(dates) and (test_end is None or dates[exit_idx] <= test_end):
        return exit_idx, "full"
    market_exit = market_idx + horizon
    if market_exit < len(market_dates) and (
        test_end is None or market_dates[market_exit] <= test_end
    ):
        last = (len(dates) if test_end is None else bisect_right(dates, test_end)) - 1
        if dates[last] < market_dates[market_exit]:
            return last, "early"
    return None, "unresolved" if exit_idx >= len(dates) else "purged"


def evaluate_confluence_walkforward(
    dataset: ConfluenceEvalDataset,
    cfg: ConfluenceWalkForwardConfig,
) -> dict[str, Any]:
    """Run point-in-time confluence walk-forward evaluation and return a report dict."""
    all_horizons = tuple(sorted(set(cfg.horizons) | {cfg.horizon}))
    past_baseline = PastBaseline()
    for tid, ts in dataset.tickers.items():
        if len(ts.dates) >= 2:
            past_baseline.add_ticker(tid, ts.dates, ts.closes.tolist(), all_horizons)

    dev_stats, dev_signals_used = _compute_dev_strategy_stats(dataset, past_baseline, cfg)
    # Strategies with a resolved ``horizon`` calibration signal in the direction (#221 thin
    # rule). Their edge status stays the pooled one the score uses.
    direction_stats, _ = _compute_dev_strategy_stats(
        replace(dataset, signals=[s for s in dataset.signals if s.direction == cfg.direction]),
        past_baseline,
        replace(cfg, horizons=(cfg.horizon,)),
    )

    # Index signals per ticker sorted by signal_date for fast point-in-time lookup
    signals_by_ticker: dict[int, list[HistoricalSignal]] = defaultdict(list)
    for sig in dataset.signals:
        if (
            not cfg.include_experimental
            and _maturity(sig.detector, sig.strategy_id) == "experimental"
        ):
            continue
        signals_by_ticker[sig.ticker_id].append(sig)
    for sig_list in signals_by_ticker.values():
        sig_list.sort(key=lambda s: (s.signal_date, s.event_id))

    able_detectors = sum(1 for d in dataset.detectors.values() if cfg.direction in d.directions)

    all_test_dates = sorted(
        {
            d
            for ts in dataset.tickers.values()
            for d in ts.dates
            if d >= cfg.test_start and (cfg.test_end is None or d <= cfg.test_end)
        }
    )
    eval_dates = all_test_dates[:: cfg.step_bars]

    # Each index's trading calendar, to tell a stopped ticker from the end of the data.
    calendars: dict[str, set[date]] = defaultdict(set)
    for ts in dataset.tickers.values():
        calendars[ts.index_code].update(ts.dates)
    market_dates = {code: sorted(days) for code, days in calendars.items()}
    market_pos = {code: {d: i for i, d in enumerate(days)} for code, days in market_dates.items()}

    observations: list[ScoredObservation] = []
    unresolved_count = 0
    no_baseline_count = 0
    null_score_count = 0
    purged_count = 0
    with_any_fundamental = 0

    for eval_date in eval_dates:
        # Tickers trading on eval_date
        active_today = [ts for ts in dataset.tickers.values() if eval_date in ts.date_to_idx]
        if not active_today:
            continue

        closes_today = {
            ts.ticker_id: float(ts.closes[ts.date_to_idx[eval_date]]) for ts in active_today
        }
        raw_pending: list[PendingSignal] = []

        for ts in active_today:
            ticker_sigs = signals_by_ticker.get(ts.ticker_id)
            if not ticker_sigs:
                continue
            idx_t = ts.date_to_idx[eval_date]
            # Earliest bar index that can still be within age_bars <= cfg.horizon
            min_sig_date = ts.dates[max(0, idx_t - cfg.horizon)]
            for sig in ticker_sigs:
                if sig.signal_date < min_sig_date:
                    continue
                if sig.signal_date > eval_date:
                    break
                sig_idx = ts.date_to_idx.get(sig.signal_date)
                if sig_idx is None:
                    continue
                age_bars = idx_t - sig_idx
                if age_bars < 0 or age_bars > cfg.horizon:
                    continue
                st = dev_stats.get(
                    (ts.index_code, sig.detector.id, sig.detector.version, sig.strategy_id)
                )
                raw_pending.append(
                    PendingSignal(
                        event_id=sig.event_id,
                        ticker_id=ts.ticker_id,
                        symbol=ts.symbol,
                        index_id=ts.index_id,
                        detector=sig.detector,
                        strategy_id=sig.strategy_id,
                        direction=sig.direction,
                        sub_type=sig.sub_type,
                        signal_date=sig.signal_date,
                        age_bars=age_bars,
                        invalidation_level=sig.invalidation_level,
                        edge_status=st.edge_status if st is not None else UNPROVEN,
                        edge_ci_low=st.edge_ci_low if st is not None else None,
                        expectancy_pct=st.expectancy_pct if st is not None else None,
                        low_sample=st.low_sample if st is not None else True,
                        edge_window_bars=st.edge_window_bars if st is not None else None,
                        half_edge_bars=st.half_edge_bars if st is not None else None,
                    )
                )

        if not raw_pending:
            continue

        live_signals = drop_stale_and_duplicates(raw_pending, closes_today, horizon=cfg.horizon)
        facts_by_tid: dict[int, TickerFacts] = {}
        for ps in live_signals:
            ts = dataset.tickers[ps.ticker_id]
            facts_by_tid.setdefault(
                ps.ticker_id, TickerFacts(ts.ticker_id, ts.symbol, ts.index_code, ts.sector)
            ).signals.append(ps)

        facts_by_tid = {
            tid: f
            for tid, f in facts_by_tid.items()
            if any(s.direction == cfg.direction for s in f.signals)
        }
        if not facts_by_tid:
            continue

        traded_vals, liq_pcts, liq_tiers = _asof_liquidity(dataset.tickers, eval_date)
        fund_pcts = _asof_fundamentals(dataset.tickers, dataset.fundamentals, eval_date)

        for tid, f in facts_by_tid.items():
            f.traded_value = traded_vals.get(tid)
            f.liquidity_pct = liq_pcts.get(tid)
            f.roe_pct, f.pbv_pct = fund_pcts.get(tid, (None, None))

        edge_universe = [
            s.edge_ci_low
            for f in facts_by_tid.values()
            for s in f.signals
            if s.direction == cfg.direction and s.edge_status == EDGE and s.edge_ci_low is not None
        ]

        for tid, f in facts_by_tid.items():
            ts = dataset.tickers[tid]
            idx_t = ts.date_to_idx[eval_date]
            exit_idx, exit_kind = _resolve_exit(
                ts.dates,
                idx_t,
                market_dates[ts.index_code],
                market_pos[ts.index_code][eval_date],
                cfg.horizon,
                cfg.test_end,
            )
            if exit_idx is None:
                if exit_kind == "purged":
                    purged_count += 1
                else:
                    unresolved_count += 1
                continue
            entry_close = float(ts.closes[idx_t])
            exit_close = float(ts.closes[exit_idx])
            if entry_close <= 0.0:
                unresolved_count += 1
                continue

            fee_bps = get_market_fee_bps(ts.index_code)
            raw_ret = (exit_close - entry_close) / entry_close * 100.0
            signed_raw = raw_ret if cfg.direction == "bullish" else -raw_ret
            net_ret = signed_raw - fee_bps / 100.0

            base_ret = signed_baseline(
                past_baseline, tid, cfg.horizon, eval_date, cfg.direction, fee_bps
            )
            if base_ret is None:
                no_baseline_count += 1
                continue

            scored = score_ticker(
                f,
                cfg.direction,
                edge_universe=edge_universe,
                able_detectors=able_detectors,
                weights=cfg.weights,
            )
            if scored["score"] is None:
                null_score_count += 1
                continue
            if f.roe_pct is not None or f.pbv_pct is not None:
                with_any_fundamental += 1
            observations.append(
                ScoredObservation(
                    eval_date=eval_date,
                    ticker_id=tid,
                    symbol=ts.symbol,
                    index_code=ts.index_code,
                    score=float(scored["score"]),
                    components={k: float(v) for k, v in scored["components"].items()},
                    missing=tuple(scored["missing"]),
                    net_return_pct=net_ret,
                    baseline_pct=base_ret,
                    excess_pct=net_ret - base_ret,
                    fee_bps=fee_bps,
                    liquidity_tier=liq_tiers.get(tid, "unknown"),
                    early_exit=exit_kind == "early",
                )
            )

    # Deterministic order (eval_date, symbol) for rank(method="first") tie-breaking (#221)
    sorted_obs = sorted(observations, key=lambda o: (o.eval_date, o.symbol))
    scores_arr = np.asarray([o.score for o in sorted_obs], dtype=np.float64)
    tie_stats = _compute_tie_stats(scores_arr)

    quantile_bins = _assign_deciles(scores_arr, cfg.n_deciles)
    decile_rows, monotonicity = _aggregate_decile_bins(
        sorted_obs,
        scores_arr,
        quantile_bins,
        seed=cfg.seed,
        bucket_prefix="decile",
        horizon=cfg.horizon,
        n_bootstrap=cfg.n_bootstrap,
        include_component_means=True,
    )

    tie_broken_bins = _assign_tie_broken_deciles(scores_arr, cfg.n_deciles)
    decile_rows_tb, monotonicity_tb = _aggregate_decile_bins(
        sorted_obs,
        scores_arr,
        tie_broken_bins,
        seed=cfg.seed,
        bucket_prefix="decile_tb",
        horizon=cfg.horizon,
        n_bootstrap=cfg.n_bootstrap,
        include_component_means=True,
    )

    dev_edge_count = sum(1 for st in dev_stats.values() if st.edge_status == EDGE)
    dev_edge_in_direction = sum(1 for key in direction_stats if dev_stats[key].edge_status == EDGE)
    inactive_tickers = sum(
        1
        for ts in dataset.tickers.values()
        if not ts.is_active
        and any(
            d >= cfg.test_start and (cfg.test_end is None or d <= cfg.test_end) for d in ts.dates
        )
    )
    dev_window_count = sum(1 for st in dev_stats.values() if st.edge_window_bars is not None)
    fund_cov_pct = round(100.0 * with_any_fundamental / len(sorted_obs), 2) if sorted_obs else 0.0

    component_deciles = _evaluate_component_deciles(sorted_obs, cfg, fund_cov_pct)
    liquidity_tiers = _evaluate_liquidity_tiers(sorted_obs, cfg)

    within_date = evaluate_within_date(
        sorted_obs,
        components=COMPONENTS,
        n_deciles=cfg.n_deciles,
        seed=cfg.seed,
        horizon=cfg.horizon,
        n_bootstrap=cfg.n_bootstrap,
    )

    # Every k-th test date, so forward windows of ``horizon`` bars do not overlap.
    sparse_every = -(-cfg.horizon // cfg.step_bars)
    score_v2 = evaluate_score_v2(
        sorted_obs,
        sensitivity_dates=set(eval_dates[::sparse_every]),
        sensitivity_step_bars=sparse_every * cfg.step_bars,
        min_tier=cfg.v2_min_tier,
        able_detectors=able_detectors,
        n_deciles=cfg.n_deciles,
        seed=cfg.seed,
        horizon=cfg.horizon,
        n_bootstrap=cfg.n_bootstrap,
    )

    return {
        "plan": {
            "data_source": dataset.data_source,
            "is_synthetic": dataset.is_synthetic,
            "test_start": cfg.test_start.isoformat(),
            "test_end": None if cfg.test_end is None else cfg.test_end.isoformat(),
            "calibration_before": cfg.calibration_cutoff.isoformat(),
            "direction": cfg.direction,
            "horizon_bars": cfg.horizon,
            "step_bars": cfg.step_bars,
            "requested_deciles": cfg.n_deciles,
            "actual_deciles": len(decile_rows),
            "actual_deciles_tie_broken": len(decile_rows_tb),
            "tie_break_order": "(eval_date, symbol) ascending via qcut(rank(method='first'))",
            "include_experimental": cfg.include_experimental,
            "weights": dict(cfg.weights),
            "tier_definition": (
                f"within-index 20-bar median traded value terciles as of eval_date "
                f"(low <= 1/3, mid <= 2/3, high > 2/3; unknown if < {TIER_MIN_PEERS} peers)"
            ),
            "tier_slippage_bps": dict(cfg.tier_slippage_bps),
            "n_bootstrap": cfg.n_bootstrap,
            "seed": cfg.seed,
        },
        "summary": {
            "tickers": len(dataset.tickers),
            "eval_dates": len(eval_dates),
            "dev_signals_used": dev_signals_used,
            "dev_strategies_evaluated": len(dev_stats),
            "dev_edge_strategies": dev_edge_count,
            "dev_edge_strategies_in_direction": dev_edge_in_direction,
            "dev_decay_window_strategies": dev_window_count,
            "scored_observations": len(sorted_obs),
            "null_score_observations": null_score_count,
            "unresolved_observations": unresolved_count,
            "purged_at_test_end": purged_count,
            "early_exit_observations": sum(o.early_exit for o in sorted_obs),
            "inactive_tickers_in_test_window": inactive_tickers,
            "no_baseline_observations": no_baseline_count,
            "fundamentals_coverage_pct": fund_cov_pct,
            "tie_stats": tie_stats,
        },
        "deciles": decile_rows,
        "monotonicity": monotonicity,
        "deciles_tie_broken": decile_rows_tb,
        "monotonicity_tie_broken": monotonicity_tb,
        "component_deciles": component_deciles,
        "liquidity_tiers": liquidity_tiers,
        "within_date": within_date,
        "score_v2": score_v2,
    }


# --------------------------------------------------------------------------- loaders


def load_confluence_eval_data(
    db: Any,
    *,
    index_code: str | None = None,
    include_inactive: bool = False,
) -> ConfluenceEvalDataset:
    """Read-only PostgreSQL loader for confluence walk-forward evaluation."""
    from sqlalchemy import select  # noqa: PLC0415

    from app.models import (  # noqa: PLC0415
        DailyPrice,
        Index,
        KeyMetric,
        SignalEvent,
        SignalOutcome,
        Ticker,
    )

    detectors = {(d.id, d.version): d for d in list_detectors()}
    ticker_stmt = select(
        Ticker.id, Ticker.symbol, Ticker.index_id, Index.code, Ticker.sector, Ticker.is_active
    ).join(Index, Index.id == Ticker.index_id)
    if not include_inactive:
        ticker_stmt = ticker_stmt.where(Ticker.is_active.is_(True))
    if index_code is not None:
        ticker_stmt = ticker_stmt.where(Index.code == index_code.upper())

    ticker_rows = db.execute(ticker_stmt).all()
    if not ticker_rows:
        scope = f"index={index_code.upper()}" if index_code else "all indexes"
        return ConfluenceEvalDataset(
            tickers={},
            signals=[],
            fundamentals={},
            detectors=detectors,
            data_source=f"PostgreSQL (read-only, {scope})",
            is_synthetic=False,
        )

    t_meta: dict[int, tuple[str, int, str, str | None, bool]] = {
        int(tid): (str(sym), int(iid), str(code).upper(), sector, bool(active))
        for tid, sym, iid, code, sector, active in ticker_rows
    }
    t_ids = list(t_meta.keys())

    # Load daily prices ordered by (ticker_id, date)
    price_rows = db.execute(
        select(DailyPrice.ticker_id, DailyPrice.date, DailyPrice.close, DailyPrice.volume)
        .where(DailyPrice.ticker_id.in_(t_ids), DailyPrice.close.is_not(None))
        .order_by(DailyPrice.ticker_id, DailyPrice.date)
    ).all()

    raw_prices: dict[int, tuple[list[date], list[float], list[float]]] = defaultdict(
        lambda: ([], [], [])
    )
    for tid, dt_val, close_val, vol_val in price_rows:
        dates_l, closes_l, vols_l = raw_prices[int(tid)]
        dates_l.append(dt_val)
        closes_l.append(float(close_val))
        vols_l.append(float(vol_val) if vol_val is not None else float("nan"))

    tickers: dict[int, TickerSeries] = {}
    for tid, (sym, iid, code, sector, active) in t_meta.items():
        if tid not in raw_prices:
            continue
        dates_l, closes_l, vols_l = raw_prices[tid]
        closes_arr = np.asarray(closes_l, dtype=np.float64)
        vols_arr = np.asarray(vols_l, dtype=np.float64)
        tickers[tid] = TickerSeries(
            ticker_id=tid,
            symbol=sym,
            index_id=iid,
            index_code=code,
            sector=sector,
            is_active=active,
            dates=dates_l,
            closes=closes_arr,
            medians_20d=_rolling_median_traded_value(closes_arr, vols_arr),
        )

    # Load persisted signals & outcomes for current detector versions
    det_ids = {d for d, _ in detectors}
    sig_rows = db.execute(
        select(
            SignalEvent.id,
            SignalEvent.ticker_id,
            SignalEvent.detector_id,
            SignalEvent.detector_version,
            SignalEvent.direction,
            SignalEvent.sub_type,
            SignalEvent.signal_date,
            SignalEvent.invalidation_level,
            SignalEvent.context,
        ).where(
            SignalEvent.ticker_id.in_(list(tickers.keys())),
            SignalEvent.detector_id.in_(list(det_ids)),
        )
    ).all()

    event_ids: list[int] = []
    filtered_sigs: list[Any] = []
    for row in sig_rows:
        if (row.detector_id, row.detector_version) in detectors:
            event_ids.append(int(row.id))
            filtered_sigs.append(row)

    outcomes_by_event: dict[int, dict[int, tuple[str, float | None, float]]] = defaultdict(dict)
    if event_ids:
        # Chunk IN queries so large universes stay comfortable in PostgreSQL
        chunk_size = 10_000
        for start in range(0, len(event_ids), chunk_size):
            chunk = event_ids[start : start + chunk_size]
            out_rows = db.execute(
                select(
                    SignalOutcome.event_id,
                    SignalOutcome.horizon_bars,
                    SignalOutcome.status,
                    SignalOutcome.exit_return_pct,
                    SignalOutcome.fee_bps,
                ).where(SignalOutcome.event_id.in_(chunk))
            ).all()
            for eid, h, status, exit_ret, fee_bps in out_rows:
                outcomes_by_event[int(eid)][int(h)] = (
                    str(status),
                    None if exit_ret is None else float(exit_ret),
                    float(fee_bps),
                )

    signals: list[HistoricalSignal] = []
    for row in filtered_sigs:
        tid = int(row.ticker_id)
        ts = tickers[tid]
        det = detectors[(row.detector_id, row.detector_version)]
        strat = extract_strategy_id(row.detector_id, row.direction, row.sub_type, row.context)
        signals.append(
            HistoricalSignal(
                event_id=int(row.id),
                ticker_id=tid,
                symbol=ts.symbol,
                index_id=ts.index_id,
                index_code=ts.index_code,
                detector=det,
                strategy_id=strat,
                direction=str(row.direction),
                sub_type=str(row.sub_type),
                signal_date=row.signal_date,
                invalidation_level=(
                    None if row.invalidation_level is None else float(row.invalidation_level)
                ),
                outcomes=outcomes_by_event.get(int(row.id), {}),
            )
        )

    # Load historical fundamentals ordered by (ticker_id, observation_date)
    km_rows = db.execute(
        select(KeyMetric.ticker_id, KeyMetric.observation_date, KeyMetric.roe, KeyMetric.pbv)
        .where(KeyMetric.ticker_id.in_(list(tickers.keys())))
        .order_by(KeyMetric.ticker_id, KeyMetric.observation_date)
    ).all()
    fundamentals: dict[int, list[FundamentalObs]] = defaultdict(list)
    for tid, obs_date, roe_val, pbv_val in km_rows:
        fundamentals[int(tid)].append(
            FundamentalObs(
                observation_date=obs_date,
                roe=None if roe_val is None else float(roe_val),
                pbv=None if pbv_val is None else float(pbv_val),
            )
        )

    scope = f"index={index_code.upper()}" if index_code else "all indexes"
    if include_inactive:
        scope = f"{scope}, include-inactive"
    return ConfluenceEvalDataset(
        tickers=tickers,
        signals=signals,
        fundamentals=fundamentals,
        detectors=detectors,
        data_source=f"PostgreSQL (read-only, {scope})",
        is_synthetic=False,
    )


def generate_synthetic_confluence_dataset(
    *,
    num_tickers: int = 20,
    seed: int = DEFAULT_SEED,
) -> ConfluenceEvalDataset:
    """Generate a deterministic synthetic multi-year dataset (2021-2026) for zero-DB runs."""
    rng = np.random.default_rng(seed)
    detectors = {(d.id, d.version): d for d in list_detectors()}
    bull_dets = [d for d in detectors.values() if "bullish" in d.directions]
    if not bull_dets:
        raise RuntimeError("No registered bullish detectors found")

    # ~1,300 weekday sessions: 2021-01-04 through ~2025-12-31
    dates = [d.date() for d in pd.bdate_range("2021-01-04", periods=1300)]
    sectors = ["Financials", "Consumer", "Energy", "Infrastructure"]
    tickers: dict[int, TickerSeries] = {}
    fundamentals: dict[int, list[FundamentalObs]] = {}
    signals: list[HistoricalSignal] = []
    event_id = 1

    for i in range(num_tickers):
        tid = i + 1
        symbol = f"SYN{tid:02d}"
        sector = sectors[i % len(sectors)]
        # Random walk prices with mild positive drift
        rets = rng.normal(0.0003, 0.018, size=len(dates))
        closes = 1000.0 * np.exp(np.cumsum(rets))
        base_vol = float(10 ** rng.uniform(5.0, 7.5))
        volumes = base_vol * rng.uniform(0.5, 1.8, size=len(dates))
        ts = TickerSeries(
            ticker_id=tid,
            symbol=symbol,
            index_id=1,
            index_code="JCI",
            sector=sector,
            dates=dates,
            closes=closes,
            medians_20d=_rolling_median_traded_value(closes, volumes),
        )
        tickers[tid] = ts

        # Weekly fundamental snapshots across the full date range
        base_roe = float(rng.uniform(2.0, 25.0))
        base_pbv = float(rng.uniform(0.6, 5.0))
        fundamentals[tid] = [
            FundamentalObs(
                observation_date=dates[j],
                roe=round(base_roe + float(rng.normal(0.0, 0.5)), 2),
                pbv=round(max(0.2, base_pbv + float(rng.normal(0.0, 0.1))), 2),
            )
            for j in range(0, len(dates), 5)
        ]

        # Plant deterministic signals across both dev and test periods
        fee_bps = get_market_fee_bps("JCI")
        for j in range(60, len(dates) - 25, 25):
            det = bull_dets[(i + j) % len(bull_dets)]
            strats = [
                sid
                for sid, mat in getattr(det, "strategy_maturities", {}).items()
                if mat == "stable" and "BEARISH" not in sid
            ]
            strat_id = strats[0] if strats else f"{det.id.upper()}_BULLISH"
            outcomes: dict[int, tuple[str, float | None, float]] = {}
            for h in DEFAULT_HORIZONS:
                if j + h < len(dates):
                    raw_r = (closes[j + h] - closes[j]) / closes[j] * 100.0
                    net_r = float(raw_r - fee_bps / 100.0)
                    outcomes[h] = ("hit" if net_r > 0 else "miss", net_r, fee_bps)
            signals.append(
                HistoricalSignal(
                    event_id=event_id,
                    ticker_id=tid,
                    symbol=symbol,
                    index_id=1,
                    index_code="JCI",
                    detector=det,
                    strategy_id=strat_id,
                    direction="bullish",
                    sub_type="regular",
                    signal_date=dates[j],
                    invalidation_level=float(closes[j] * 0.90),
                    outcomes=outcomes,
                )
            )
            event_id += 1

    return ConfluenceEvalDataset(
        tickers=tickers,
        signals=signals,
        fundamentals=fundamentals,
        detectors=detectors,
        data_source=f"synthetic ({num_tickers} tickers, seed={seed})",
        is_synthetic=True,
    )


# --------------------------------------------------------------------------- formatting


def _fmt_num(val: float | None, signed: bool = False) -> str:
    if val is None:
        return "—"
    return f"{val:+.2f}" if signed else f"{val:.2f}"


def _render_decile_table(rows: Sequence[dict[str, Any]], *, decimals: int = 1) -> list[str]:
    lines = [
        "| Decile | n | Range | Mean | Mean net % | Mean excess % | 95% CI (excess) |",
        "|---:|---:|:---:|---:|---:|---:|:---:|",
    ]
    for r in rows:
        ci = f"[{_fmt_num(r['excess_ci_low'], True)}, {_fmt_num(r['excess_ci_high'], True)}]"
        lo = f"{r['score_min']:.{decimals}f}"
        hi = f"{r['score_max']:.{decimals}f}"
        mean = f"{r['score_mean']:.{decimals}f}"
        lines.append(
            f"| D{r['decile']} | {r['n']} | {lo}–{hi} | {mean} | "
            f"{_fmt_num(r['mean_net_return_pct'], True)} | "
            f"{_fmt_num(r['mean_excess_pct'], True)} | {ci} |"
        )
    return lines


def format_markdown_report(report: dict[str, Any]) -> str:
    """Render a compact Markdown report suitable for Mirabel's #221 review."""
    p = report["plan"]
    s = report["summary"]
    m = report["monotonicity"]
    m_tb = report["monotonicity_tie_broken"]
    ts = s["tie_stats"]
    w_str = ", ".join(f"{c}={p['weights'][c]:g}" for c in COMPONENTS)
    slip_str = ", ".join(f"{t}={p['tier_slippage_bps'][t]:g}bps" for t in LIQUIDITY_TIER_ORDER)

    exp_label = "yes" if p["include_experimental"] else "no"
    strict_label = "yes" if m["strictly_monotonic"] else "no"
    pos_label = "yes" if m["positive_trend"] else "no"
    top_bottom_str = _fmt_num(m["top_minus_bottom_excess_pct"], True)
    ci_sep_label = "yes" if m["top_ci_above_bottom_ci"] else "no"

    strict_tb = "yes" if m_tb["strictly_monotonic"] else "no"
    pos_tb = "yes" if m_tb["positive_trend"] else "no"
    top_bottom_tb = _fmt_num(m_tb["top_minus_bottom_excess_pct"], True)
    ci_sep_tb = "yes" if m_tb["top_ci_above_bottom_ci"] else "no"

    modal_val = "—" if ts["modal_value"] is None else f"{ts['modal_value']:.2f}"
    lines = [
        "# Confluence score walk-forward report (#221)",
        "",
        f"- **Data source:** {p['data_source']}",
        f"- **Test split:** `>= {p['test_start']}`"
        + (f" `<= {p['test_end']}`" if p["test_end"] else "")
        + f" | **Direction:** `{p['direction']}` | "
        f"**Horizon:** {p['horizon_bars']} bars | **Step:** every {p['step_bars']} trading bars",
        f"- **Weights:** `{w_str}` | **Include experimental:** {exp_label}",
        f"- **Dev calibration (strictly purged `< {p['calibration_before']}`):** "
        f"{s['dev_signals_used']} signals, {s['dev_strategies_evaluated']} strategies "
        f"({s['dev_edge_strategies']} `edge`, {s['dev_decay_window_strategies']} decay window)",
        f"- **Test sample:** {s['scored_observations']} scored observations across "
        f"{s['eval_dates']} dates ({s['tickers']} tickers; "
        f"{s['null_score_observations']} all-`no_edge` null-score skipped, "
        f"{s['unresolved_observations']} unresolved, "
        f"{s['no_baseline_observations']} without baseline; "
        f"fundamentals coverage {s['fundamentals_coverage_pct']:.1f}%)",
        f"- **Score ties:** {ts['unique_values']} unique scores, "
        f"tie share {ts['tie_share'] * 100:.1f}%, "
        f"modal score {modal_val} ({ts['modal_count']} rows, {ts['modal_share'] * 100:.1f}%)",
        "",
        *render_score_v2_markdown(report["score_v2"]),
        *render_within_date_markdown(report["within_date"]),
        "The pooled tables below mix time periods into ties; they are context only.",
        "",
        f"## Forward {p['horizon_bars']}d excess return by score decile "
        f"(quantile edges: {p['actual_deciles']} of {p['requested_deciles']} bins)",
        "",
        *_render_decile_table(report["deciles"], decimals=1),
        "",
        f"- **Quantile-edge monotonicity:** decile rho {_fmt_num(m['decile_spearman_rho'], True)}, "
        f"obs rho {_fmt_num(m['obs_spearman_rho'], True)}, "
        f"top-bottom {top_bottom_str}%, "
        f"steps {m['monotonic_steps']}/{m['total_steps']} (strict: {strict_label}), "
        f"top CI > bottom CI: {ci_sep_label}, positive trend: {pos_label}",
        "",
        f"## Tie-broken score deciles "
        f"({p['actual_deciles_tie_broken']} of {p['requested_deciles']} bins; "
        f"{p['tie_break_order']})",
        "",
        *_render_decile_table(report["deciles_tie_broken"], decimals=1),
        "",
        f"- **Tie-broken monotonicity:** decile rho {_fmt_num(m_tb['decile_spearman_rho'], True)}, "
        f"obs rho {_fmt_num(m_tb['obs_spearman_rho'], True)}, "
        f"top-bottom {top_bottom_tb}%, "
        f"steps {m_tb['monotonic_steps']}/{m_tb['total_steps']} (strict: {strict_tb}), "
        f"top CI > bottom CI: {ci_sep_tb}, positive trend: {pos_tb}",
        "",
        "## Per-component deciles (tie-broken)",
        "",
        "| Component | Bins | Tie share | Decile rho | Obs rho | Top-Bottom % | "
        "Top CI > Bottom CI |",
        "|---|---:|---:|---:|---:|---:|:---:|",
    ]
    for comp in (*DIAGNOSTIC_COMPONENTS, "fundamentals"):
        entry = report["component_deciles"][comp]
        if entry.get("skipped"):
            lines.append(f"| `{comp}` | 0 | — | — | — | — | skipped ({entry['reason']}) |")
            continue
        cm = entry["monotonicity"]
        ct = entry["tie_stats"]
        ci_ok = "yes" if cm["top_ci_above_bottom_ci"] else "no"
        note = " (constant)" if entry.get("is_constant") else ""
        lines.append(
            f"| `{comp}`{note} | {entry['actual_deciles']} | {ct['tie_share'] * 100:.1f}% | "
            f"{_fmt_num(cm['decile_spearman_rho'], True)} | "
            f"{_fmt_num(cm['obs_spearman_rho'], True)} | "
            f"{_fmt_num(cm['top_minus_bottom_excess_pct'], True)} | {ci_ok} |"
        )

    for comp in DIAGNOSTIC_COMPONENTS:
        entry = report["component_deciles"][comp]
        if entry["deciles"] and not entry.get("is_constant"):
            lines += [
                "",
                f"### Component: `{comp}` ({entry['actual_deciles']} bins)",
                "",
                *_render_decile_table(entry["deciles"], decimals=2),
            ]

    lines += [
        "",
        "## Excess return by liquidity tier (net of market fee + tier slippage)",
        "",
        f"- **Tier definition:** {p['tier_definition']}",
        f"- **Tier slippage schedule:** `{slip_str}` "
        "(trade leg deducts fee + slippage; past-only baseline deducts fee only)",
        "",
        "| Tier | n | Fee bps | Slippage bps | Total bps | Mean net % | Mean excess % | "
        "95% CI (excess) |",
        "|---|---:|---:|---:|---:|---:|---:|:---:|",
    ]
    for tr in report["liquidity_tiers"]:
        ci = f"[{_fmt_num(tr['excess_ci_low'], True)}, {_fmt_num(tr['excess_ci_high'], True)}]"
        lines.append(
            f"| `{tr['tier']}` | {tr['n']} | {tr['fee_bps']:.0f} | {tr['slippage_bps']:.0f} | "
            f"{tr['total_cost_bps']:.0f} | {_fmt_num(tr['mean_net_return_pct'], True)} | "
            f"{_fmt_num(tr['mean_excess_pct'], True)} | {ci} |"
        )

    lines.append("")
    return "\n".join(lines)


def format_json_report(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=False)


# --------------------------------------------------------------------------- CLI


def _parse_weights(raw: str) -> dict[str, float]:
    weights = configured_weights()
    for pair in raw.split(","):
        item = pair.strip()
        if not item:
            continue
        if "=" not in item:
            raise argparse.ArgumentTypeError(f"expected component=value, got {item!r}")
        k, v = item.split("=", 1)
        k = k.strip().lower()
        if k not in COMPONENTS:
            raise argparse.ArgumentTypeError(
                f"unknown component {k!r}; expected one of {', '.join(COMPONENTS)}"
            )
        try:
            fval = float(v.strip())
        except ValueError as exc:
            raise argparse.ArgumentTypeError(f"invalid weight for {k}: {v!r}") from exc
        if fval < 0:
            raise argparse.ArgumentTypeError(f"weight for {k} must be >= 0, got {fval}")
        weights[k] = fval
    if sum(weights.values()) <= 0:
        raise argparse.ArgumentTypeError("weights must have a positive sum")
    return weights


def _parse_tier_slippage(raw: str) -> dict[str, float]:
    slip = default_tier_slippage_bps()
    for pair in raw.split(","):
        item = pair.strip()
        if not item:
            continue
        if "=" not in item:
            raise argparse.ArgumentTypeError(f"expected tier=bps, got {item!r}")
        k, v = item.split("=", 1)
        k = k.strip().lower()
        if k not in TIER_VALUES:
            raise argparse.ArgumentTypeError(
                f"unknown liquidity tier {k!r}; expected one of {', '.join(TIER_VALUES)}"
            )
        try:
            fval = float(v.strip())
        except ValueError as exc:
            raise argparse.ArgumentTypeError(f"invalid slippage bps for {k}: {v!r}") from exc
        if fval < 0:
            raise argparse.ArgumentTypeError(f"slippage bps for {k} must be >= 0, got {fval}")
        slip[k] = fval
    return slip


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.evaluation.confluence",
        description=(
            "Read-only point-in-time walk-forward evaluation of StockHub confluence weights "
            "(#221): forward excess return by score decile on the >= test_start split."
        ),
    )
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="Evaluate a deterministic synthetic dataset instead of reading PostgreSQL.",
    )
    parser.add_argument(
        "--synthetic-tickers",
        type=int,
        default=20,
        help="Number of tickers when --synthetic is set (default: 20).",
    )
    parser.add_argument(
        "--index",
        dest="index_code",
        default=None,
        help="Filter database tickers by index code (e.g. JCI).",
    )
    parser.add_argument(
        "--include-inactive",
        action="store_true",
        help="Include inactive/suspended tickers when reading from PostgreSQL.",
    )
    parser.add_argument(
        "--direction",
        choices=DIRECTIONS,
        default="bullish",
        help="Signal direction to score (default: bullish).",
    )
    parser.add_argument(
        "--test-start",
        type=date.fromisoformat,
        default=DEFAULT_TEST_START,
        help=(
            "Out-of-sample split start date YYYY-MM-DD "
            f"(default: {DEFAULT_TEST_START.isoformat()})."
        ),
    )
    parser.add_argument(
        "--calibration-end",
        type=date.fromisoformat,
        default=None,
        help="Calibrate on outcomes resolved before YYYY-MM-DD (default: --test-start).",
    )
    parser.add_argument(
        "--test-end",
        type=date.fromisoformat,
        default=None,
        help="Last day any test forward window may reach, YYYY-MM-DD (default: end of data).",
    )
    parser.add_argument(
        "--holdout-check",
        action="store_true",
        help=(
            "Run the frozen, pre-registered score_v2 holdout check (#221) on JCI and print "
            "the split used and the verdict. Inactive tickers are always included. Only "
            "--format, --output and --synthetic may be combined with it."
        ),
    )
    parser.add_argument(
        "--horizon",
        type=int,
        default=DEFAULT_HORIZON,
        help=f"Forward return horizon in trading bars (default: {DEFAULT_HORIZON}).",
    )
    parser.add_argument(
        "--step-bars",
        type=int,
        default=DEFAULT_STEP_BARS,
        help=f"Evaluate every N trading sessions in the test split (default: {DEFAULT_STEP_BARS}).",
    )
    parser.add_argument(
        "--deciles",
        type=int,
        default=DEFAULT_DECILES,
        help=f"Target number of score quantile bins (default: {DEFAULT_DECILES}).",
    )
    parser.add_argument(
        "--include-experimental",
        action="store_true",
        help="Include experimental detectors and strategies (default: stable only).",
    )
    parser.add_argument(
        "--weights",
        type=_parse_weights,
        default=None,
        help=(
            "Optional override for CONFLUENCE_WEIGHT_* as CSV, e.g. "
            "edge=0.4,agreement=0.2,freshness=0.2,liquidity=0.1,fundamentals=0.1"
        ),
    )
    parser.add_argument(
        "--tier-slippage-bps",
        type=_parse_tier_slippage,
        default=None,
        help=(
            "Optional round-trip slippage bps by liquidity tier as CSV "
            "(default: high=10,mid=50,low=200,unknown=200)."
        ),
    )
    parser.add_argument(
        "--v2-min-tier",
        choices=MIN_TIER_CHOICES,
        default=DEFAULT_MIN_TIER,
        help=(
            "Lowest liquidity tercile eligible for score_v2 "
            f"(default: {DEFAULT_MIN_TIER}, i.e. drop the bottom tier)."
        ),
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"Deterministic RNG seed (default: {DEFAULT_SEED}).",
    )
    parser.add_argument(
        "--bootstrap",
        type=int,
        default=DEFAULT_BOOTSTRAP,
        help=f"Bootstrap resamples for 95%% cluster CIs (default: {DEFAULT_BOOTSTRAP}).",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format (default: markdown).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Write report to this file instead of stdout.",
    )
    return parser


def _check_frozen(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Refuse options that would change the pre-registered holdout check."""
    frozen = (
        "test_start",
        "calibration_end",
        "test_end",
        "direction",
        "horizon",
        "step_bars",
        "deciles",
        "include_experimental",
        "weights",
        "tier_slippage_bps",
        "v2_min_tier",
        "seed",
        "bootstrap",
        "include_inactive",
    )
    changed = [n for n in frozen if getattr(args, n) != parser.get_default(n)]
    if args.index_code is not None and args.index_code.upper() != HOLDOUT_INDEX:
        changed.append("index")
    if changed:
        flags = ", ".join(f"--{n.replace('_', '-')}" for n in changed)
        parser.error(f"--holdout-check is frozen; remove {flags}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.holdout_check:
        _check_frozen(parser, args)
        args.index_code = HOLDOUT_INDEX
        args.include_inactive = True

    if args.synthetic:
        dataset = generate_synthetic_confluence_dataset(
            num_tickers=args.synthetic_tickers,
            seed=args.seed,
        )
    else:
        from app.db.database import SessionLocal  # noqa: PLC0415

        db = SessionLocal()
        try:
            dataset = load_confluence_eval_data(
                db,
                index_code=args.index_code,
                include_inactive=args.include_inactive,
            )
        finally:
            db.close()

    cfg = ConfluenceWalkForwardConfig(
        test_start=args.test_start,
        direction=args.direction,
        horizon=args.horizon,
        step_bars=args.step_bars,
        n_deciles=args.deciles,
        include_experimental=args.include_experimental,
        weights=args.weights if args.weights is not None else configured_weights(),
        tier_slippage_bps=(
            args.tier_slippage_bps
            if args.tier_slippage_bps is not None
            else default_tier_slippage_bps()
        ),
        n_bootstrap=args.bootstrap,
        seed=args.seed,
        v2_min_tier=args.v2_min_tier,
        calibration_end=args.calibration_end,
        test_end=args.test_end,
    )
    if not dataset.tickers:
        sys.stderr.write(f"warning: no tickers found for {dataset.data_source}\n")
    as_json = args.format == "json"
    if args.holdout_check:
        result = run_holdout_check(dataset, cfg, evaluate_confluence_walkforward)
        rendered = format_holdout_json(result) if as_json else format_holdout_markdown(result)
    else:
        report = evaluate_confluence_walkforward(dataset, cfg)
        rendered = format_json_report(report) if as_json else format_markdown_report(report)
    if args.output is not None:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
        if not rendered.endswith("\n"):
            sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
