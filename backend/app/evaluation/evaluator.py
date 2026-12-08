"""Core read-only signal evaluation engine.

Extracts signals walk-forward (expanding prefix for divergences, rolling window
for triangles) so every signal is evaluated from the first bar it becomes
visible (`signal_timestamp`, the confirming bar — never `p2`) without
look-ahead bias or post-hoc survivorship bias.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timezone
from typing import cast

import numpy as np
from sqlalchemy.orm import Session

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
    """Forward return, hit rate, baseline comparison, and invalidation stats at one horizon."""

    horizon: int
    n: int
    mean_return: float | None
    median_return: float | None
    mean_return_ci: tuple[float, float] | None
    hit_rate: float | None
    hit_rate_ci: tuple[float, float] | None
    mean_mfe: float | None
    mean_mae: float | None
    baseline_mean_return: float | None
    baseline_hit_rate: float | None
    excess_mean_return: float | None
    excess_mean_return_ci: tuple[float, float] | None
    excess_hit_rate: float | None
    excess_hit_rate_ci: tuple[float, float] | None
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
    total_signals: int
    groups: tuple[GroupReport, ...]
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


@dataclass(frozen=True)
class _SignalOutcome:
    symbol: str
    direction: str
    directional_return: float
    mfe: float
    mae: float
    invalidated: bool


def _measure_outcome(
    signal: SignalRecord,
    bars: Sequence[EvalBar],
    horizon: int,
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

    if signal.direction == BREAKOUT_DIRECTION_BEARISH:
        ret = (entry - exit_close) / entry
        mfe = max((entry - b.low) / entry for b in future)
        mae = min((entry - b.high) / entry for b in future)
        invalidated = inv is not None and any(b.high > inv for b in future)
    else:
        ret = (exit_close - entry) / entry
        mfe = max((b.high - entry) / entry for b in future)
        mae = min((b.low - entry) / entry for b in future)
        invalidated = inv is not None and any(b.low < inv for b in future)

    return _SignalOutcome(
        symbol=signal.symbol,
        direction=signal.direction,
        directional_return=ret,
        mfe=mfe,
        mae=mae,
        invalidated=invalidated,
    )


def _precompute_baseline_pools(
    bars_by_symbol: Mapping[str, Sequence[EvalBar]],
    horizons: Sequence[int],
) -> dict[tuple[str, int], np.ndarray]:
    """Precompute long (bullish) forward returns for every valid bar of each ticker."""
    pools: dict[tuple[str, int], np.ndarray] = {}
    for symbol, bars in bars_by_symbol.items():
        closes = np.array([b.close for b in bars], dtype=np.float64)
        n_bars = len(closes)
        for h in horizons:
            if n_bars <= h:
                pools[(symbol, h)] = np.empty(0, dtype=np.float64)
                continue
            entry = closes[:-h]
            exit_ = closes[h:]
            valid = entry > 0.0
            if not np.any(valid):
                pools[(symbol, h)] = np.empty(0, dtype=np.float64)
            else:
                pools[(symbol, h)] = (exit_[valid] - entry[valid]) / entry[valid]
    return pools


def _percentile_ci(samples: np.ndarray) -> tuple[float, float]:
    lo, hi = np.percentile(samples, [2.5, 97.5])
    return (float(lo), float(hi))


def _compute_horizon_stats(
    signals: Sequence[SignalRecord],
    bars_by_symbol: Mapping[str, Sequence[EvalBar]],
    baseline_pools: Mapping[tuple[str, int], np.ndarray],
    horizon: int,
    n_bootstrap: int,
    rng: np.random.Generator,
) -> HorizonStats:
    outcomes: list[_SignalOutcome] = []
    for sig in signals:
        bars = bars_by_symbol.get(sig.symbol)
        if bars is None:
            continue
        outcome = _measure_outcome(sig, bars, horizon)
        if outcome is not None:
            outcomes.append(outcome)

    n = len(outcomes)
    if n == 0:
        return HorizonStats(
            horizon=horizon,
            n=0,
            mean_return=None,
            median_return=None,
            mean_return_ci=None,
            hit_rate=None,
            hit_rate_ci=None,
            mean_mfe=None,
            mean_mae=None,
            baseline_mean_return=None,
            baseline_hit_rate=None,
            excess_mean_return=None,
            excess_mean_return_ci=None,
            excess_hit_rate=None,
            excess_hit_rate_ci=None,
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

    # Bootstrap CIs for signal return & hit rate
    boot_indices = rng.integers(0, n, size=(n_bootstrap, n))
    boot_sig_mean = rets[boot_indices].mean(axis=1)
    boot_sig_hit = hits[boot_indices].mean(axis=1)
    mean_return_ci = _percentile_ci(boot_sig_mean)
    hit_rate_ci = _percentile_ci(boot_sig_hit)

    # Ticker-matched, direction-matched random-date baseline draws
    base_matrix = np.empty((n_bootstrap, n), dtype=np.float64)
    has_baseline = True
    for col, outcome in enumerate(outcomes):
        pool = baseline_pools.get((outcome.symbol, horizon))
        if pool is None or len(pool) == 0:
            has_baseline = False
            break
        draw_idx = rng.integers(0, len(pool), size=n_bootstrap)
        drawn = pool[draw_idx]
        if outcome.direction == BREAKOUT_DIRECTION_BEARISH:
            drawn = -drawn
        base_matrix[:, col] = drawn

    if has_baseline:
        boot_base_mean = base_matrix.mean(axis=1)
        boot_base_hit = (base_matrix > 0.0).mean(axis=1)
        baseline_mean_return = float(np.mean(boot_base_mean))
        baseline_hit_rate = float(np.mean(boot_base_hit))
        excess_mean_return = mean_return - baseline_mean_return
        excess_hit_rate = hit_rate - baseline_hit_rate
        excess_mean_return_ci = _percentile_ci(boot_sig_mean - boot_base_mean)
        excess_hit_rate_ci = _percentile_ci(boot_sig_hit - boot_base_hit)
    else:
        baseline_mean_return = None
        baseline_hit_rate = None
        excess_mean_return = None
        excess_hit_rate = None
        excess_mean_return_ci = None
        excess_hit_rate_ci = None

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
        mean_return=mean_return,
        median_return=median_return,
        mean_return_ci=mean_return_ci,
        hit_rate=hit_rate,
        hit_rate_ci=hit_rate_ci,
        mean_mfe=mean_mfe,
        mean_mae=mean_mae,
        baseline_mean_return=baseline_mean_return,
        baseline_hit_rate=baseline_hit_rate,
        excess_mean_return=excess_mean_return,
        excess_mean_return_ci=excess_mean_return_ci,
        excess_hit_rate=excess_hit_rate,
        excess_hit_rate_ci=excess_hit_rate_ci,
        invalidation_rate=invalidation_rate,
        surviving_n=surviving_n,
        surviving_mean_return=surviving_mean_return,
        surviving_hit_rate=surviving_hit_rate,
        invalidated_n=invalidated_n,
        invalidated_mean_return=invalidated_mean_return,
        invalidated_hit_rate=invalidated_hit_rate,
    )


def evaluate_signals(
    bars_by_symbol: Mapping[str, Sequence[EvalBar]],
    *,
    horizons: Sequence[int] = DEFAULT_HORIZONS,
    seed: int = DEFAULT_SEED,
    bootstrap_samples: int = DEFAULT_BOOTSTRAP_SAMPLES,
    data_source: str = "database",
    is_synthetic: bool = False,
    divergence_config: DivergenceConfig | None = None,
    triangle_config: TriangleConfig | None = None,
) -> EvaluationReport:
    """Run full read-only signal evaluation across all provided tickers."""
    if not horizons or any(h <= 0 for h in horizons):
        raise ValueError("horizons must contain positive integers")
    if bootstrap_samples < 10:
        raise ValueError("bootstrap_samples must be at least 10")

    sorted_horizons = tuple(sorted(set(int(h) for h in horizons)))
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

    baseline_pools = _precompute_baseline_pools(bars_by_symbol, sorted_horizons)

    # Group signals in a stable, readable order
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

    group_reports: list[GroupReport] = []
    for key in ordered_keys:
        sigs = grouped.get(key, [])
        if not sigs and key not in (
            f"divergence:{STRATEGY_CONFIRMED}",
            f"divergence:{STRATEGY_AGGRESSIVE}",
            f"divergence:{STRATEGY_EMERGING}",
            "triangle:BREAKOUT_BULLISH",
            "triangle:BREAKOUT_BEARISH",
        ):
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
                signals=sigs,
                bars_by_symbol=bars_by_symbol,
                baseline_pools=baseline_pools,
                horizon=h,
                n_bootstrap=bootstrap_samples,
                rng=rng,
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

    notes = (
        "All returns are measured from the confirming bar (signal_timestamp), not p2.",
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
        total_signals=len(all_signals),
        groups=tuple(group_reports),
        notes=notes,
    )
