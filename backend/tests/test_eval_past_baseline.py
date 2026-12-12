"""The eval CLI baseline is past-only and matches the edge gate (#312, follow-up to #302)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

import numpy as np
import pytest

from app.evaluation.baseline import (
    BASELINE_MIN_RETURNS,
    BASELINE_WINDOW_BARS,
    PastBaseline,
    signed_baseline,
)
from app.evaluation.evaluator import (
    EvalBar,
    SignalRecord,
    _compute_horizon_stats,
    _precompute_baseline_stats,
)

D0 = date(2021, 1, 4)
H = 10
COST = 0.0025  # 25 bps round trip


def make_bars(n: int, seed: int = 0) -> list[EvalBar]:
    """``n`` weekday bars of a random walk."""
    rng = np.random.default_rng(seed)
    closes = 100.0 * np.exp(np.cumsum(rng.normal(0.0005, 0.02, n)))
    out: list[EvalBar] = []
    d = D0
    for c in closes:
        while d.weekday() >= 5:
            d += timedelta(days=1)
        out.append(EvalBar(date=d, high=float(c) * 1.01, low=float(c) * 0.99, close=float(c)))
        d += timedelta(days=1)
    return out


def wreck_from(bars: list[EvalBar], start: date) -> list[EvalBar]:
    """Replace every bar dated on or after ``start`` with garbage."""
    rng = np.random.default_rng(99)
    return [
        b if b.date < start else replace(b, close=float(rng.uniform(1.0, 1e6)), high=1e7, low=0.5)
        for b in bars
    ]


def reference(bars: list[EvalBar], idx: int, direction: str) -> tuple[float, float]:
    """Brute-force past-only baseline for a signal at bar ``idx``."""
    closes = np.array([b.close for b in bars])
    # Returns ending at bars h..idx-1, i.e. closes j-h..j with j < idx.
    ends = np.arange(H, idx)
    raw = (closes[ends] - closes[ends - H]) / closes[ends - H]
    raw = raw[-BASELINE_WINDOW_BARS:]
    signed = raw if direction == "bullish" else -raw
    return float(np.mean(signed) - COST), float(np.mean(signed > COST))


def signal(symbol: str, bars: list[EvalBar], idx: int, direction: str = "bullish") -> SignalRecord:
    return SignalRecord(
        symbol=symbol,
        family="triangle",
        category="BREAKOUT_BULLISH" if direction == "bullish" else "BREAKOUT_BEARISH",
        sub_type="symmetrical",
        direction=direction,
        signal_index=idx,
        signal_date=bars[idx].date,
        signal_timestamp=idx,
        entry_close=bars[idx].close,
        invalidation_level=None,
    )


@pytest.mark.parametrize("idx", [BASELINE_MIN_RETURNS + H, 300, 700])
@pytest.mark.parametrize("direction", ["bullish", "bearish"])
def test_baseline_ignores_bars_on_or_after_signal_date(idx: int, direction: str) -> None:
    bars = make_bars(900)
    sig_date = bars[idx].date
    clean = _precompute_baseline_stats({"AAA": bars}, [H], cost_frac=COST)
    dirty = _precompute_baseline_stats({"AAA": wreck_from(bars, sig_date)}, [H], cost_frac=COST)

    got = clean.get("AAA", H, sig_date, direction)
    assert got is not None
    assert dirty.get("AAA", H, sig_date, direction) == got
    ref_ret, ref_hit = reference(bars, idx, direction)
    assert got[0] == pytest.approx(ref_ret, abs=1e-6)  # float32 means
    assert got[1] == pytest.approx(ref_hit)


def test_baseline_return_matches_edge_gate() -> None:
    bars = make_bars(800, seed=3)
    ev = _precompute_baseline_stats({"AAA": bars}, [H], cost_frac=COST)
    gate = PastBaseline()
    gate.add_ticker(7, [b.date for b in bars], [b.close for b in bars], [H])
    for idx in (100, 400, 799):
        for direction in ("bullish", "bearish"):
            d = bars[idx].date
            got = ev.get("AAA", H, d, direction)
            pct = signed_baseline(gate, 7, H, d, direction, COST * 10_000.0)
            assert got is not None and pct is not None
            assert got[0] == pytest.approx(pct / 100.0)


def test_too_little_history_has_no_baseline() -> None:
    bars = make_bars(200)
    ev = _precompute_baseline_stats({"AAA": bars}, [H], cost_frac=0.0)
    # Returns ending before bar idx: idx - H of them. 59 is too few, 60 is enough.
    assert ev.get("AAA", H, bars[H + BASELINE_MIN_RETURNS - 1].date, "bullish") is None
    assert ev.get("AAA", H, bars[H + BASELINE_MIN_RETURNS].date, "bullish") is not None
    assert ev.get("ZZZ", H, bars[150].date, "bullish") is None


def test_horizon_stats_excess_unchanged_by_garbage_after_last_signal() -> None:
    """End to end: wreck every bar from the last signal date on, in the baseline input only.

    Outcomes legitimately use bars after each signal, so they read the clean bars; the
    baseline and therefore the excess and its CIs must not move. (Wrecking from the first
    signal would also change later signals' legitimate past.)
    """
    data = {"AAA": make_bars(900, seed=1), "BBB": make_bars(900, seed=2)}
    sigs = [
        signal(sym, data[sym], idx, direction)
        for sym in data
        for idx, direction in ((300, "bullish"), (450, "bearish"), (600, "bullish"))
    ]
    last = max(s.signal_date for s in sigs)
    clean = _precompute_baseline_stats(data, [H], cost_frac=COST)
    dirty = _precompute_baseline_stats(
        {k: wreck_from(v, last) for k, v in data.items()}, [H], cost_frac=COST
    )

    def run(baseline: object) -> object:
        return _compute_horizon_stats(
            sigs,
            data,
            baseline,  # type: ignore[arg-type]
            H,
            n_bootstrap=200,
            rng=np.random.default_rng(5),
            cost_frac=COST,
        )

    a, b = run(clean), run(dirty)
    assert a == b
    assert a.baseline_mean_return is not None  # type: ignore[attr-defined]
    assert a.excess_mean_return_ci is not None  # type: ignore[attr-defined]


def test_signal_without_baseline_counts_but_is_left_out_of_excess() -> None:
    bars = make_bars(900, seed=4)
    early = signal("AAA", bars, 20)  # only 10 past returns -> no baseline
    late = signal("AAA", bars, 500)
    baseline = _precompute_baseline_stats({"AAA": bars}, [H], cost_frac=0.0)
    stats = _compute_horizon_stats(
        [early, late],
        {"AAA": bars},
        baseline,
        H,
        n_bootstrap=50,
        rng=np.random.default_rng(0),
    )
    assert stats.n == 2
    base = baseline.get("AAA", H, late.signal_date, "bullish")
    assert base is not None
    late_ret = (bars[500 + H].close - bars[500].close) / bars[500].close
    assert stats.baseline_mean_return == pytest.approx(base[0])
    assert stats.excess_mean_return == pytest.approx(late_ret - base[0])
    assert stats.excess_hit_rate == pytest.approx((1.0 if late_ret > 0 else 0.0) - base[1])
