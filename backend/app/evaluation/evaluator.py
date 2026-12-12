"""Core read-only signal evaluation engine.

Extracts signals walk-forward (expanding prefix for divergences, rolling window
for triangles) so every signal is evaluated from the first bar it becomes
visible (`signal_timestamp`, the confirming bar — never `p2`) without
look-ahead bias or post-hoc survivorship bias.

Confidence intervals use cluster bootstrap by both ticker and calendar week
(ISO year-week) to account for within-ticker horizon overlap and cross-sectional
market-regime clustering, using O(B * C) sufficient statistics per cluster.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timezone
from typing import cast

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.evaluation.baseline import (
    BASELINE_MIN_RETURNS,
    BASELINE_WINDOW_BARS,
    PastBaseline,
    signed_baseline,
)
from app.services._coerce import as_float, as_int
from app.services.divergence_detector import (
    SCREENER_RECENT_BARS,
    STRATEGY_AGGRESSIVE,
    STRATEGY_CONFIRMED,
    STRATEGY_EMERGING,
    DivergenceConfig,
    DivergenceDetectorService,
    PriceRsiPoint,
)
from app.services.triangle_detector import (
    BREAKOUT_DIRECTION_BEARISH,
    BREAKOUT_DIRECTION_BULLISH,
    TRIANGLE_STATE_BREAKOUT,
    PriceBar,
    TriangleConfig,
    TriangleDetectorService,
)

DEFAULT_HORIZONS: tuple[int, ...] = (5, 10, 20)
DEFAULT_SEED: int = 42
DEFAULT_BOOTSTRAP_SAMPLES: int = 1000
DEFAULT_COST_BPS: float = 0.0

_NO_DB = cast(Session, None)


@dataclass(frozen=True)
class EvalBar:
    """Single OHLCV + RSI(14) bar for read-only evaluation."""

    date: date
    high: float
    low: float
    close: float
    volume: float | None = None
    rsi: float | None = None


@dataclass(frozen=True)
class SignalRecord:
    """Point-in-time signal captured at its confirming bar (`signal_timestamp`)."""

    symbol: str
    family: str  # "divergence" | "triangle"
    category: str  # e.g. "BULLISH_CONFIRMED", "BREAKOUT_BULLISH"
    sub_type: str  # e.g. "regular", "hidden", "ascending", "symmetrical"
    direction: str  # "bullish" | "bearish"
    signal_index: int
    signal_date: date
    signal_timestamp: int
    entry_close: float
    invalidation_level: float | None


@dataclass(frozen=True)
class HorizonStats:
    """Forward return, hit rate, baseline comparison, cluster CIs, and invalidation stats."""

    horizon: int
    n: int
    n_ticker_clusters: int
    n_week_clusters: int
    mean_return: float | None
    median_return: float | None
    mean_return_ci: tuple[float, float] | None
    mean_return_ci_ticker: tuple[float, float] | None
    mean_return_ci_week: tuple[float, float] | None
    hit_rate: float | None
    hit_rate_ci: tuple[float, float] | None
    hit_rate_ci_ticker: tuple[float, float] | None
    hit_rate_ci_week: tuple[float, float] | None
    mean_mfe: float | None
    mean_mae: float | None
    baseline_mean_return: float | None
    baseline_hit_rate: float | None
    excess_mean_return: float | None
    excess_mean_return_ci: tuple[float, float] | None
    excess_mean_return_ci_ticker: tuple[float, float] | None
    excess_mean_return_ci_week: tuple[float, float] | None
    excess_hit_rate: float | None
    excess_hit_rate_ci: tuple[float, float] | None
    excess_hit_rate_ci_ticker: tuple[float, float] | None
    excess_hit_rate_ci_week: tuple[float, float] | None
    invalidation_rate: float | None
    surviving_n: int
    surviving_mean_return: float | None
    surviving_hit_rate: float | None
    invalidated_n: int
    invalidated_mean_return: float | None
    invalidated_hit_rate: float | None


@dataclass(frozen=True)
class GroupReport:
    """Evaluation summary for one signal group across all requested horizons."""

    group: str
    family: str
    direction: str
    total_signals: int
    horizons: tuple[HorizonStats, ...]


@dataclass(frozen=True)
class SurvivorshipDelta:
    """Active-only vs all-tickers (including inactive) delta for one group and horizon."""

    group: str
    horizon: int
    active_n: int
    all_n: int
    active_mean_return: float | None
    all_mean_return: float | None
    signal_return_delta: float | None
    active_baseline_return: float | None
    all_baseline_return: float | None
    baseline_return_delta: float | None


@dataclass(frozen=True)
class SurvivorshipSummary:
    """Summary of inactive/delisted tickers and their impact on signal/baseline returns."""

    active_tickers_with_bars: int
    inactive_tickers_with_bars: int
    inactive_tickers_without_bars: int
    note: str
    deltas: tuple[SurvivorshipDelta, ...]


@dataclass(frozen=True)
class EvaluationReport:
    """Complete read-only signal evaluation report."""

    data_source: str
    is_synthetic: bool
    ticker_count: int
    total_bars: int
    date_start: str | None
    date_end: str | None
    horizons: tuple[int, ...]
    seed: int
    bootstrap_samples: int
    cost_bps: float
    total_signals: int
    groups: tuple[GroupReport, ...]
    dedup_groups: tuple[GroupReport, ...]
    survivorship: SurvivorshipSummary | None
    notes: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _to_unix_seconds(value: date) -> int:
    return int(datetime.combine(value, time.min, tzinfo=timezone.utc).timestamp())


def extract_divergence_signals(
    symbol: str,
    bars: Sequence[EvalBar],
    config: DivergenceConfig | None = None,
) -> list[SignalRecord]:
    """Extract divergence signals walk-forward at their first confirming bar.

    Running `DivergenceDetectorService` on expanding prefixes ensures:
    1. Zero look-ahead: each signal is stamped at `signal_timestamp` (confirming bar).
    2. Zero post-hoc survivorship bias: confirmed/aggressive pivots that later
       rally for >= `pivot_left_window` bars are still captured when they fire,
       rather than disappearing into `historical_pivots`.
    3. Deduplication: each `(p1_timestamp, p2_timestamp, strategy_type)` is
       recorded once at the earliest bar it becomes visible.
    """
    cfg = config or DivergenceConfig()
    detector = DivergenceDetectorService(_NO_DB, cfg)

    points: list[PriceRsiPoint] = []
    date_to_bar_idx: dict[date, int] = {}
    for idx, bar in enumerate(bars):
        date_to_bar_idx[bar.date] = idx
        if bar.rsi is not None:
            points.append(
                PriceRsiPoint(
                    date=bar.date,
                    low=bar.low,
                    close=bar.close,
                    rsi=bar.rsi,
                )
            )

    if len(points) < cfg.pivot_left_window + 1:
        return []

    seen: set[tuple[int, int, str]] = set()
    signals: list[SignalRecord] = []

    for end_idx in range(cfg.pivot_left_window, len(points)):
        start_idx = max(0, end_idx - SCREENER_RECENT_BARS + 1)
        window = points[start_idx : end_idx + 1]
        target_ts = _to_unix_seconds(points[end_idx].date)

        events = detector.detect_for_ticker(ticker_id=0, points=window)
        for event in events:
            sig_ts = as_int(event["signal_timestamp"])
            if sig_ts != target_ts:
                continue

            strategy_type = str(event["strategy_type"])
            p1_obj = cast(dict[str, object], event["p1"])
            p2_obj = cast(dict[str, object], event["p2"])
            dedup_key = (as_int(p1_obj["timestamp"]), as_int(p2_obj["timestamp"]), strategy_type)
            if dedup_key in seen:
                continue
            seen.add(dedup_key)

            bar_idx = date_to_bar_idx[points[end_idx].date]
            inv_raw = event.get("invalidation_level")
            invalidation_level = as_float(inv_raw) if inv_raw is not None else None
            direction = (
                BREAKOUT_DIRECTION_BEARISH
                if strategy_type.upper().startswith("BEARISH")
                else BREAKOUT_DIRECTION_BULLISH
            )

            signals.append(
                SignalRecord(
                    symbol=symbol,
                    family="divergence",
                    category=strategy_type,
                    sub_type=str(event.get("type", "unknown")),
                    direction=direction,
                    signal_index=bar_idx,
                    signal_date=bars[bar_idx].date,
                    signal_timestamp=sig_ts,
                    entry_close=bars[bar_idx].close,
                    invalidation_level=invalidation_level,
                )
            )

    return signals


def extract_triangle_breakouts(
    symbol: str,
    bars: Sequence[EvalBar],
    config: TriangleConfig | None = None,
) -> list[SignalRecord]:
    """Extract triangle breakout signals walk-forward on rolling lookback windows.

    Only `state == "breakout"` events are recorded. Each breakout is captured
    once at its first bar (`(formation_start_timestamp, triangle_type, direction)`).
    """
    cfg = config or TriangleConfig()
    if len(bars) < cfg.lookback_bars:
        return []

    detector = TriangleDetectorService(_NO_DB, cfg)
    price_bars = [
        PriceBar(
            date=b.date,
            high=b.high,
            low=b.low,
            close=b.close,
            volume=b.volume,
        )
        for b in bars
    ]

    seen: set[tuple[int, str, str]] = set()
    signals: list[SignalRecord] = []

    for end_idx in range(cfg.lookback_bars - 1, len(price_bars)):
        window = price_bars[end_idx - cfg.lookback_bars + 1 : end_idx + 1]
        target_ts = _to_unix_seconds(price_bars[end_idx].date)

        events = detector.detect_for_ticker(ticker_id=0, bars=window)
        for event in events:
            if str(event.get("state")) != TRIANGLE_STATE_BREAKOUT:
                continue
            sig_ts = as_int(event["signal_timestamp"])
            if sig_ts != target_ts:
                continue

            direction_raw = event.get("breakout_direction")
            if direction_raw not in (BREAKOUT_DIRECTION_BULLISH, BREAKOUT_DIRECTION_BEARISH):
                continue
            direction = str(direction_raw)
            triangle_type = str(event.get("triangle_type", "unknown"))
            formation_start_ts = as_int(event["formation_start_timestamp"])
            dedup_key = (formation_start_ts, triangle_type, direction)
            if dedup_key in seen:
                continue
            seen.add(dedup_key)

            inv_raw = event.get("invalidation_level")
            invalidation_level = as_float(inv_raw) if inv_raw is not None else None
            category = f"BREAKOUT_{direction.upper()}"

            signals.append(
                SignalRecord(
                    symbol=symbol,
                    family="triangle",
                    category=category,
                    sub_type=triangle_type,
                    direction=direction,
                    signal_index=end_idx,
                    signal_date=bars[end_idx].date,
                    signal_timestamp=sig_ts,
                    entry_close=bars[end_idx].close,
                    invalidation_level=invalidation_level,
                )
            )

    return signals


def deduplicate_within_horizon(
    signals: Sequence[SignalRecord],
    horizon: int,
) -> list[SignalRecord]:
    """Keep the first signal per ticker and drop subsequent ones within `horizon` bars."""
    ordered = sorted(signals, key=lambda s: (s.symbol, s.signal_index, s.signal_timestamp))
    kept: list[SignalRecord] = []
    last_idx_by_symbol: dict[str, int] = {}
    for sig in ordered:
        prev = last_idx_by_symbol.get(sig.symbol)
        if prev is not None and sig.signal_index < prev + horizon:
            continue
        kept.append(sig)
        last_idx_by_symbol[sig.symbol] = sig.signal_index
    return kept


@dataclass(frozen=True)
class _SignalOutcome:
    symbol: str
    signal_date: date
    week_key: tuple[int, int]
    direction: str
    directional_return: float
    mfe: float
    mae: float
    invalidated: bool


class _EvalBaseline:
    """Past-only random-entry baseline for the eval CLI (#312), the same as the edge gate (#302).

    The return leg reuses :class:`PastBaseline` / :func:`signed_baseline`: the mean of the
    ticker's H-bar returns that end before the signal date (last ``BASELINE_WINDOW_BARS``, at
    least ``BASELINE_MIN_RETURNS``), bearish negated, net of cost. The hit leg is the share of
    those same past returns that beat the cost in the signal's direction. No bar dated on or
    after the signal date is used.
    """

    def __init__(self, cost_frac: float) -> None:
        self.cost_frac = cost_frac
        self.past = PastBaseline()
        self._ids: dict[str, int] = {}
        self._dates: dict[int, np.ndarray] = {}
        self._hits: dict[tuple[int, int], tuple[np.ndarray, np.ndarray]] = {}

    def add_symbol(self, symbol: str, bars: Sequence[EvalBar], horizons: Sequence[int]) -> None:
        kept = [b for b in bars if b.close > 0.0]
        n = len(kept)
        if n < 2:
            return
        tid = self._ids.setdefault(symbol, len(self._ids))
        dates = [b.date for b in kept]
        closes = np.array([b.close for b in kept], dtype=np.float64)
        self.past.add_ticker(tid, dates, closes.tolist(), horizons)
        self._dates[tid] = np.fromiter((d.toordinal() for d in dates), np.int32, n)
        for h in sorted(set(horizons)):
            if n <= h:
                continue
            raw = (closes[h:] - closes[:-h]) / closes[:-h]
            pair: list[np.ndarray] = []
            for wins in (raw > self.cost_frac, -raw > self.cost_frac):
                arr = np.full(n, np.nan, dtype=np.float64)
                arr[h:] = (
                    pd.Series(wins.astype(np.float64))
                    .rolling(BASELINE_WINDOW_BARS, min_periods=BASELINE_MIN_RETURNS)
                    .mean()
                    .to_numpy()
                )
                pair.append(arr)
            self._hits[(tid, h)] = (pair[0], pair[1])

    def get(
        self, symbol: str, horizon: int, signal_date: date, direction: str
    ) -> tuple[float, float] | None:
        """(net return as a fraction, hit rate) of the baseline for one signal, or None."""
        tid = self._ids.get(symbol)
        if tid is None:
            return None
        pct = signed_baseline(
            self.past, tid, horizon, signal_date, direction, self.cost_frac * 10_000.0
        )
        hits = self._hits.get((tid, horizon))
        if pct is None or hits is None:
            return None
        last = int(np.searchsorted(self._dates[tid], signal_date.toordinal(), side="left")) - 1
        bearish = direction == BREAKOUT_DIRECTION_BEARISH
        hit = float((hits[1] if bearish else hits[0])[last])
        if np.isnan(hit):
            return None
        return (pct / 100.0, hit)


def _measure_outcome(
    signal: SignalRecord,
    bars: Sequence[EvalBar],
    horizon: int,
    cost_frac: float = 0.0,
) -> _SignalOutcome | None:
    idx = signal.signal_index
    if idx < 0 or idx + horizon >= len(bars):
        return None
    entry = bars[idx].close
    if entry <= 0.0:
        return None

    exit_close = bars[idx + horizon].close
    future = bars[idx + 1 : idx + horizon + 1]
    inv = signal.invalidation_level
    iso = signal.signal_date.isocalendar()

    if signal.direction == BREAKOUT_DIRECTION_BEARISH:
        ret = ((entry - exit_close) / entry) - cost_frac
        mfe = max((entry - b.low) / entry for b in future)
        mae = min((entry - b.high) / entry for b in future)
        invalidated = inv is not None and any(b.high > inv for b in future)
    else:
        ret = ((exit_close - entry) / entry) - cost_frac
        mfe = max((b.high - entry) / entry for b in future)
        mae = min((b.low - entry) / entry for b in future)
        invalidated = inv is not None and any(b.low < inv for b in future)

    return _SignalOutcome(
        symbol=signal.symbol,
        signal_date=signal.signal_date,
        week_key=(int(iso.year), int(iso.week)),
        direction=signal.direction,
        directional_return=ret,
        mfe=mfe,
        mae=mae,
        invalidated=invalidated,
    )


def _precompute_baseline_stats(
    bars_by_symbol: Mapping[str, Sequence[EvalBar]],
    horizons: Sequence[int],
    cost_frac: float = 0.0,
) -> _EvalBaseline:
    """Precompute the past-only ticker-matched random-entry baseline (#302, #312)."""
    baseline = _EvalBaseline(cost_frac)
    for symbol, bars in bars_by_symbol.items():
        baseline.add_symbol(symbol, bars, horizons)
    return baseline


def _percentile_ci(samples: np.ndarray) -> tuple[float, float]:
    lo, hi = np.percentile(samples, [2.5, 97.5])
    return (float(lo), float(hi))


def _union_ci(
    ci_a: tuple[float, float] | None,
    ci_b: tuple[float, float] | None,
) -> tuple[float, float] | None:
    if ci_a is None:
        return ci_b
    if ci_b is None:
        return ci_a
    return (min(ci_a[0], ci_b[0]), max(ci_a[1], ci_b[1]))


_BOOTSTRAP_CHUNK_CELLS = 2_000_000  # about 16 MB of int64 draw indices per chunk


def _cluster_bootstrap(
    *,
    cluster_keys: Sequence[object],
    sig_rets: np.ndarray,
    sig_hits: np.ndarray,
    base_rets: np.ndarray | None,
    base_hits: np.ndarray | None,
    n_bootstrap: int,
    rng: np.random.Generator,
) -> tuple[
    int,
    tuple[float, float],
    tuple[float, float],
    tuple[float, float] | None,
    tuple[float, float] | None,
]:
    """O(B * C) cluster bootstrap over per-cluster sufficient statistics.

    A NaN in ``base_rets`` marks a signal without a baseline (#302): it counts for the signal
    CIs but not for the excess CIs, whose means are over the paired signals of each resample.
    """
    key_to_idx: dict[object, int] = {}
    cluster_ids = np.empty(len(cluster_keys), dtype=np.int64)
    for i, key in enumerate(cluster_keys):
        cid = key_to_idx.get(key)
        if cid is None:
            cid = len(key_to_idx)
            key_to_idx[key] = cid
        cluster_ids[i] = cid

    n_clusters = len(key_to_idx)
    counts = np.bincount(cluster_ids, minlength=n_clusters).astype(np.float64)
    sum_sig_ret = np.bincount(cluster_ids, weights=sig_rets, minlength=n_clusters)
    sum_sig_hit = np.bincount(cluster_ids, weights=sig_hits, minlength=n_clusters)

    has_base = base_rets is not None and base_hits is not None
    exc_counts = counts
    if has_base:
        assert base_rets is not None and base_hits is not None
        paired = ~np.isnan(base_rets)
        if not paired.all():
            exc_counts = np.bincount(
                cluster_ids, weights=paired.astype(np.float64), minlength=n_clusters
            )
        exc_ret = np.where(paired, sig_rets - np.nan_to_num(base_rets), 0.0)
        exc_hit = np.where(paired, sig_hits - base_hits, 0.0)
        sum_exc_ret = np.bincount(cluster_ids, weights=exc_ret, minlength=n_clusters)
        sum_exc_hit = np.bincount(cluster_ids, weights=exc_hit, minlength=n_clusters)
        has_base = bool(paired.any())

    if n_clusters == 1:
        total_w = float(counts[0])
        m_ret = float(sum_sig_ret[0] / total_w)
        m_hit = float(sum_sig_hit[0] / total_w)
        if has_base:
            m_exc_ret = float(sum_exc_ret[0] / exc_counts[0])
            m_exc_hit = float(sum_exc_hit[0] / exc_counts[0])
            return (
                1,
                (m_ret, m_ret),
                (m_hit, m_hit),
                (m_exc_ret, m_exc_ret),
                (m_exc_hit, m_exc_hit),
            )
        return (1, (m_ret, m_ret), (m_hit, m_hit), None, None)

    # Resamples are drawn in row chunks of about _BOOTSTRAP_CHUNK_CELLS indices (#302): a
    # 50k-cluster group would otherwise hold a (B, C) int64 matrix plus gathered copies, several
    # hundred MB. Chunked draws of a numpy Generator give the same numbers in the same order and
    # leave it in the same state, so the CIs are unchanged.
    rows = max(1, _BOOTSTRAP_CHUNK_CELLS // n_clusters)
    boot_ret = np.empty(n_bootstrap)
    boot_hit = np.empty(n_bootstrap)
    boot_exc_ret = np.empty(n_bootstrap) if has_base else None
    boot_exc_hit = np.empty(n_bootstrap) if has_base else None
    for lo in range(0, n_bootstrap, rows):
        hi = min(n_bootstrap, lo + rows)
        draw = rng.integers(0, n_clusters, size=(hi - lo, n_clusters))
        denom = counts[draw].sum(axis=1)
        boot_ret[lo:hi] = sum_sig_ret[draw].sum(axis=1) / denom
        boot_hit[lo:hi] = sum_sig_hit[draw].sum(axis=1) / denom
        if boot_exc_ret is not None and boot_exc_hit is not None:
            exc_denom = denom if exc_counts is counts else exc_counts[draw].sum(axis=1)
            with np.errstate(invalid="ignore", divide="ignore"):
                boot_exc_ret[lo:hi] = sum_exc_ret[draw].sum(axis=1) / exc_denom
                boot_exc_hit[lo:hi] = sum_exc_hit[draw].sum(axis=1) / exc_denom

    ret_ci = _percentile_ci(boot_ret)
    hit_ci = _percentile_ci(boot_hit)

    if boot_exc_ret is not None and boot_exc_hit is not None:
        # A resample that drew no paired signal has no excess; it is left out.
        ok = ~np.isnan(boot_exc_ret)
        return (
            n_clusters,
            ret_ci,
            hit_ci,
            _percentile_ci(boot_exc_ret[ok]),
            _percentile_ci(boot_exc_hit[ok]),
        )
    return (n_clusters, ret_ci, hit_ci, None, None)


def _compute_horizon_stats(
    signals: Sequence[SignalRecord],
    bars_by_symbol: Mapping[str, Sequence[EvalBar]],
    baseline_stats: _EvalBaseline,
    horizon: int,
    n_bootstrap: int,
    rng: np.random.Generator,
    cost_frac: float = 0.0,
) -> HorizonStats:
    outcomes: list[_SignalOutcome] = []
    for sig in signals:
        bars = bars_by_symbol.get(sig.symbol)
        if bars is None:
            continue
        outcome = _measure_outcome(sig, bars, horizon, cost_frac=cost_frac)
        if outcome is not None:
            outcomes.append(outcome)

    n = len(outcomes)
    if n == 0:
        return HorizonStats(
            horizon=horizon,
            n=0,
            n_ticker_clusters=0,
            n_week_clusters=0,
            mean_return=None,
            median_return=None,
            mean_return_ci=None,
            mean_return_ci_ticker=None,
            mean_return_ci_week=None,
            hit_rate=None,
            hit_rate_ci=None,
            hit_rate_ci_ticker=None,
            hit_rate_ci_week=None,
            mean_mfe=None,
            mean_mae=None,
            baseline_mean_return=None,
            baseline_hit_rate=None,
            excess_mean_return=None,
            excess_mean_return_ci=None,
            excess_mean_return_ci_ticker=None,
            excess_mean_return_ci_week=None,
            excess_hit_rate=None,
            excess_hit_rate_ci=None,
            excess_hit_rate_ci_ticker=None,
            excess_hit_rate_ci_week=None,
            invalidation_rate=None,
            surviving_n=0,
            surviving_mean_return=None,
            surviving_hit_rate=None,
            invalidated_n=0,
            invalidated_mean_return=None,
            invalidated_hit_rate=None,
        )

    rets = np.array([o.directional_return for o in outcomes], dtype=np.float64)
    hits = (rets > 0.0).astype(np.float64)
    mfes = np.array([o.mfe for o in outcomes], dtype=np.float64)
    maes = np.array([o.mae for o in outcomes], dtype=np.float64)

    mean_return = float(np.mean(rets))
    median_return = float(np.median(rets))
    hit_rate = float(np.mean(hits))
    mean_mfe = float(np.mean(mfes))
    mean_mae = float(np.mean(maes))

    # Past-only, ticker- and direction-matched baseline per signal (#312). NaN marks a signal
    # with too little history: it counts in the signal stats but not in the excess.
    base_all = np.full(n, np.nan, dtype=np.float64)
    base_hit_all = np.full(n, np.nan, dtype=np.float64)
    for i, o in enumerate(outcomes):
        got = baseline_stats.get(o.symbol, horizon, o.signal_date, o.direction)
        if got is not None:
            base_all[i], base_hit_all[i] = got
    paired = ~np.isnan(base_all)
    has_baseline = bool(paired.any())
    base_rets = base_all if has_baseline else None
    base_hits = base_hit_all if has_baseline else None

    if has_baseline:
        base_mean = float(np.mean(base_all[paired]))
        base_hit = float(np.mean(base_hit_all[paired]))
        baseline_mean_return: float | None = base_mean
        baseline_hit_rate: float | None = base_hit
        excess_mean_return: float | None = float(np.mean(rets[paired] - base_all[paired]))
        excess_hit_rate: float | None = float(np.mean(hits[paired] - base_hit_all[paired]))
    else:
        baseline_mean_return = None
        baseline_hit_rate = None
        excess_mean_return = None
        excess_hit_rate = None

    # 1) Ticker-cluster bootstrap (controls for within-ticker overlap & serial correlation)
    n_ticker_clusters, ret_ci_t, hit_ci_t, exc_ret_ci_t, exc_hit_ci_t = _cluster_bootstrap(
        cluster_keys=[o.symbol for o in outcomes],
        sig_rets=rets,
        sig_hits=hits,
        base_rets=base_rets,
        base_hits=base_hits,
        n_bootstrap=n_bootstrap,
        rng=rng,
    )

    # 2) Calendar-week-cluster bootstrap (controls for cross-sectional market-regime clustering)
    n_week_clusters, ret_ci_w, hit_ci_w, exc_ret_ci_w, exc_hit_ci_w = _cluster_bootstrap(
        cluster_keys=[o.week_key for o in outcomes],
        sig_rets=rets,
        sig_hits=hits,
        base_rets=base_rets,
        base_hits=base_hits,
        n_bootstrap=n_bootstrap,
        rng=rng,
    )

    # Conservative envelope (wider of ticker-cluster and week-cluster CIs)
    mean_return_ci = _union_ci(ret_ci_t, ret_ci_w)
    hit_rate_ci = _union_ci(hit_ci_t, hit_ci_w)
    excess_mean_return_ci = _union_ci(exc_ret_ci_t, exc_ret_ci_w)
    excess_hit_rate_ci = _union_ci(exc_hit_ci_t, exc_hit_ci_w)

    # Invalidation split (diagnostic — conditions on future price path within 1..h)
    surviving = [o for o in outcomes if not o.invalidated]
    invalidated = [o for o in outcomes if o.invalidated]
    invalidation_rate = len(invalidated) / n

    surviving_n = len(surviving)
    surviving_mean_return = (
        float(np.mean([o.directional_return for o in surviving])) if surviving else None
    )
    surviving_hit_rate = (
        float(np.mean([1.0 if o.directional_return > 0.0 else 0.0 for o in surviving]))
        if surviving
        else None
    )

    invalidated_n = len(invalidated)
    invalidated_mean_return = (
        float(np.mean([o.directional_return for o in invalidated])) if invalidated else None
    )
    invalidated_hit_rate = (
        float(np.mean([1.0 if o.directional_return > 0.0 else 0.0 for o in invalidated]))
        if invalidated
        else None
    )

    return HorizonStats(
        horizon=horizon,
        n=n,
        n_ticker_clusters=n_ticker_clusters,
        n_week_clusters=n_week_clusters,
        mean_return=mean_return,
        median_return=median_return,
        mean_return_ci=mean_return_ci,
        mean_return_ci_ticker=ret_ci_t,
        mean_return_ci_week=ret_ci_w,
        hit_rate=hit_rate,
        hit_rate_ci=hit_rate_ci,
        hit_rate_ci_ticker=hit_ci_t,
        hit_rate_ci_week=hit_ci_w,
        mean_mfe=mean_mfe,
        mean_mae=mean_mae,
        baseline_mean_return=baseline_mean_return,
        baseline_hit_rate=baseline_hit_rate,
        excess_mean_return=excess_mean_return,
        excess_mean_return_ci=excess_mean_return_ci,
        excess_mean_return_ci_ticker=exc_ret_ci_t,
        excess_mean_return_ci_week=exc_ret_ci_w,
        excess_hit_rate=excess_hit_rate,
        excess_hit_rate_ci=excess_hit_rate_ci,
        excess_hit_rate_ci_ticker=exc_hit_ci_t,
        excess_hit_rate_ci_week=exc_hit_ci_w,
        invalidation_rate=invalidation_rate,
        surviving_n=surviving_n,
        surviving_mean_return=surviving_mean_return,
        surviving_hit_rate=surviving_hit_rate,
        invalidated_n=invalidated_n,
        invalidated_mean_return=invalidated_mean_return,
        invalidated_hit_rate=invalidated_hit_rate,
    )


def _group_signals(
    all_signals: Sequence[SignalRecord],
) -> tuple[list[str], dict[str, list[SignalRecord]]]:
    grouped: dict[str, list[SignalRecord]] = defaultdict(list)
    for sig in all_signals:
        if sig.family == "divergence":
            grouped[f"divergence:{sig.category}"].append(sig)
            grouped[f"divergence:{sig.category}:{sig.sub_type}"].append(sig)
            grouped["divergence:ALL"].append(sig)
        else:
            grouped[f"triangle:{sig.category}"].append(sig)
            grouped["triangle:BREAKOUT_ALL"].append(sig)

    ordered_keys = [
        "divergence:ALL",
        f"divergence:{STRATEGY_CONFIRMED}",
        f"divergence:{STRATEGY_CONFIRMED}:regular",
        f"divergence:{STRATEGY_CONFIRMED}:hidden",
        f"divergence:{STRATEGY_AGGRESSIVE}",
        f"divergence:{STRATEGY_AGGRESSIVE}:regular",
        f"divergence:{STRATEGY_AGGRESSIVE}:hidden",
        f"divergence:{STRATEGY_EMERGING}",
        f"divergence:{STRATEGY_EMERGING}:regular",
        f"divergence:{STRATEGY_EMERGING}:hidden",
        "triangle:BREAKOUT_ALL",
        "triangle:BREAKOUT_BULLISH",
        "triangle:BREAKOUT_BEARISH",
    ]
    for key in sorted(grouped):
        if key not in ordered_keys:
            ordered_keys.append(key)

    return ordered_keys, grouped


def _build_group_reports(
    ordered_keys: Sequence[str],
    grouped: Mapping[str, Sequence[SignalRecord]],
    bars_by_symbol: Mapping[str, Sequence[EvalBar]],
    baseline_stats: _EvalBaseline,
    sorted_horizons: Sequence[int],
    n_bootstrap: int,
    rng: np.random.Generator,
    *,
    cost_frac: float,
    deduplicate: bool,
) -> tuple[GroupReport, ...]:
    required_keys = {
        f"divergence:{STRATEGY_CONFIRMED}",
        f"divergence:{STRATEGY_AGGRESSIVE}",
        f"divergence:{STRATEGY_EMERGING}",
        "triangle:BREAKOUT_BULLISH",
        "triangle:BREAKOUT_BEARISH",
    }
    group_reports: list[GroupReport] = []
    for key in ordered_keys:
        sigs = grouped.get(key, ())
        if not sigs and key not in required_keys:
            continue
        family = "divergence" if key.startswith("divergence:") else "triangle"
        if "BEARISH" in key:
            direction = BREAKOUT_DIRECTION_BEARISH
        elif "BULLISH" in key or family == "divergence":
            direction = BREAKOUT_DIRECTION_BULLISH
        else:
            direction = "mixed"

        h_stats = tuple(
            _compute_horizon_stats(
                signals=deduplicate_within_horizon(sigs, h) if deduplicate else sigs,
                bars_by_symbol=bars_by_symbol,
                baseline_stats=baseline_stats,
                horizon=h,
                n_bootstrap=n_bootstrap,
                rng=rng,
                cost_frac=cost_frac,
            )
            for h in sorted_horizons
        )
        group_reports.append(
            GroupReport(
                group=key,
                family=family,
                direction=direction,
                total_signals=len(sigs),
                horizons=h_stats,
            )
        )
    return tuple(group_reports)


def _compute_survivorship_summary(
    *,
    all_signals: Sequence[SignalRecord],
    bars_by_symbol: Mapping[str, Sequence[EvalBar]],
    baseline_stats: _EvalBaseline,
    sorted_horizons: Sequence[int],
    active_symbols: set[str],
    inactive_without_bars: int,
    cost_frac: float,
) -> SurvivorshipSummary:
    active_with_bars = sum(1 for s in bars_by_symbol if s in active_symbols)
    inactive_with_bars = len(bars_by_symbol) - active_with_bars

    if inactive_with_bars == 0:
        note = (
            f"0 inactive tickers have stored price bars ({inactive_without_bars} inactive "
            "tickers have no price history in the DB). Active-only and --include-inactive "
            "results are therefore identical; pre-sync delisting survivorship bias cannot "
            "be quantified from the current database."
        )
        return SurvivorshipSummary(
            active_tickers_with_bars=active_with_bars,
            inactive_tickers_with_bars=0,
            inactive_tickers_without_bars=inactive_without_bars,
            note=note,
            deltas=(),
        )

    headline_groups = (
        "divergence:ALL",
        f"divergence:{STRATEGY_CONFIRMED}",
        "triangle:BREAKOUT_BULLISH",
        "triangle:BREAKOUT_BEARISH",
    )
    _, grouped_all = _group_signals(all_signals)
    _, grouped_active = _group_signals([s for s in all_signals if s.symbol in active_symbols])

    deltas: list[SurvivorshipDelta] = []
    for grp in headline_groups:
        sigs_all = grouped_all.get(grp, [])
        sigs_act = grouped_active.get(grp, [])
        if not sigs_all and not sigs_act:
            continue
        for h in sorted_horizons:
            out_all = [
                o
                for s in sigs_all
                if (o := _measure_outcome(s, bars_by_symbol[s.symbol], h, cost_frac=cost_frac))
                is not None
            ]
            out_act = [
                o
                for s in sigs_act
                if (o := _measure_outcome(s, bars_by_symbol[s.symbol], h, cost_frac=cost_frac))
                is not None
            ]
            mean_all = float(np.mean([o.directional_return for o in out_all])) if out_all else None
            mean_act = float(np.mean([o.directional_return for o in out_act])) if out_act else None
            sig_delta = (
                (mean_all - mean_act) if (mean_all is not None and mean_act is not None) else None
            )

            def _mean_base(outs: list[_SignalOutcome], horizon: int) -> float | None:
                vals: list[float] = []
                for o in outs:
                    got = baseline_stats.get(o.symbol, horizon, o.signal_date, o.direction)
                    if got is not None:
                        vals.append(got[0])
                return float(np.mean(vals)) if vals else None

            base_all = _mean_base(out_all, h)
            base_act = _mean_base(out_act, h)
            base_delta = (
                (base_all - base_act) if (base_all is not None and base_act is not None) else None
            )

            deltas.append(
                SurvivorshipDelta(
                    group=grp,
                    horizon=h,
                    active_n=len(out_act),
                    all_n=len(out_all),
                    active_mean_return=mean_act,
                    all_mean_return=mean_all,
                    signal_return_delta=sig_delta,
                    active_baseline_return=base_act,
                    all_baseline_return=base_all,
                    baseline_return_delta=base_delta,
                )
            )

    note = (
        f"Compared {active_with_bars} active tickers vs {len(bars_by_symbol)} total tickers "
        f"({inactive_with_bars} inactive with price bars, {inactive_without_bars} inactive "
        "without price bars). Delta = (all tickers) - (active only)."
    )
    return SurvivorshipSummary(
        active_tickers_with_bars=active_with_bars,
        inactive_tickers_with_bars=inactive_with_bars,
        inactive_tickers_without_bars=inactive_without_bars,
        note=note,
        deltas=tuple(deltas),
    )


def evaluate_signals(
    bars_by_symbol: Mapping[str, Sequence[EvalBar]],
    *,
    horizons: Sequence[int] = DEFAULT_HORIZONS,
    seed: int = DEFAULT_SEED,
    bootstrap_samples: int = DEFAULT_BOOTSTRAP_SAMPLES,
    cost_bps: float = DEFAULT_COST_BPS,
    data_source: str = "database",
    is_synthetic: bool = False,
    divergence_config: DivergenceConfig | None = None,
    triangle_config: TriangleConfig | None = None,
    active_symbols: set[str] | None = None,
    inactive_without_bars: int = 0,
) -> EvaluationReport:
    """Run full read-only signal evaluation across all provided tickers."""
    if not horizons or any(h <= 0 for h in horizons):
        raise ValueError("horizons must contain positive integers")
    if bootstrap_samples < 10:
        raise ValueError("bootstrap_samples must be at least 10")
    if cost_bps < 0.0:
        raise ValueError("cost_bps must be non-negative")

    sorted_horizons = tuple(sorted(set(int(h) for h in horizons)))
    cost_frac = float(cost_bps) / 10_000.0
    rng = np.random.default_rng(seed)

    all_signals: list[SignalRecord] = []
    all_dates: list[date] = []
    total_bars = 0

    for symbol in sorted(bars_by_symbol):
        bars = bars_by_symbol[symbol]
        if not bars:
            continue
        total_bars += len(bars)
        all_dates.append(bars[0].date)
        all_dates.append(bars[-1].date)

        all_signals.extend(extract_divergence_signals(symbol, bars, config=divergence_config))
        all_signals.extend(extract_triangle_breakouts(symbol, bars, config=triangle_config))

    baseline_stats = _precompute_baseline_stats(
        bars_by_symbol, sorted_horizons, cost_frac=cost_frac
    )
    ordered_keys, grouped = _group_signals(all_signals)

    groups = _build_group_reports(
        ordered_keys,
        grouped,
        bars_by_symbol,
        baseline_stats,
        sorted_horizons,
        bootstrap_samples,
        rng,
        cost_frac=cost_frac,
        deduplicate=False,
    )
    dedup_groups = _build_group_reports(
        ordered_keys,
        grouped,
        bars_by_symbol,
        baseline_stats,
        sorted_horizons,
        bootstrap_samples,
        rng,
        cost_frac=cost_frac,
        deduplicate=True,
    )

    survivorship = (
        _compute_survivorship_summary(
            all_signals=all_signals,
            bars_by_symbol=bars_by_symbol,
            baseline_stats=baseline_stats,
            sorted_horizons=sorted_horizons,
            active_symbols=active_symbols,
            inactive_without_bars=inactive_without_bars,
            cost_frac=cost_frac,
        )
        if active_symbols is not None
        else None
    )

    notes = (
        "All returns are measured from the confirming bar (signal_timestamp), not p2.",
        (
            "95% CIs use cluster bootstrap by ticker (within-ticker overlap) and by ISO calendar "
            "week (cross-sectional market-regime clustering); `mean_return_ci` / "
            "`excess_mean_return_ci` in JSON take the conservative union of both."
        ),
        (
            "The random-entry baseline of a signal is the mean of the same ticker's H-bar "
            f"returns that end before the signal date (last {BASELINE_WINDOW_BARS}, at least "
            f"{BASELINE_MIN_RETURNS}); its hit rate is the share of those returns that beat the "
            "cost. Signals with less history are left out of the excess only (#302, #312)."
        ),
        (
            f"Round-trip transaction cost applied to both signal and random-date baseline "
            f"returns: {cost_bps:.1f} bps ({cost_frac * 100.0:.2f}% per trade). Note: "
            "subtracting the same round-trip cost from both leaves mean excess unchanged while "
            "reducing net returns and hit rates; active-vs-buy-and-hold excess is "
            f"excess - {cost_frac * 100.0:.2f}%."
        ),
        (
            "Per-ticker horizon deduplication keeps the first signal on a ticker and drops "
            "subsequent signals in the same group occurring within `horizon` bars."
        ),
        (
            "Bearish triangle breakouts use directional returns: "
            "(entry - exit) / entry, so positive = favorable."
        ),
        (
            "Current DivergenceDetectorService emits bullish divergences only; "
            "bearish divergence slots are supported when added."
        ),
        (
            "Confirmed regular divergences use p1.low as invalidation_level (#72 decision), "
            "which sits above p2.low and causes high post-signal invalidation rates."
        ),
        (
            "Surviving vs invalidated splits condition on future price paths within 1..h bars "
            "and are diagnostic, not an ex-ante trading filter."
        ),
    )

    return EvaluationReport(
        data_source=data_source,
        is_synthetic=is_synthetic,
        ticker_count=len(bars_by_symbol),
        total_bars=total_bars,
        date_start=min(all_dates).isoformat() if all_dates else None,
        date_end=max(all_dates).isoformat() if all_dates else None,
        horizons=sorted_horizons,
        seed=seed,
        bootstrap_samples=bootstrap_samples,
        cost_bps=float(cost_bps),
        total_signals=len(all_signals),
        groups=groups,
        dedup_groups=dedup_groups,
        survivorship=survivorship,
        notes=notes,
    )
