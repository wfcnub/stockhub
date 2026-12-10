"""Volatility squeeze release detector (#150)."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from app.detectors import MarketBar, get_detector, list_detectors
from app.detectors.volatility_squeeze import (
    VolatilitySqueezeDetectorPlugin,
    bollinger_std,
    classify_squeeze_tier,
    classify_volume_tier,
    squeeze_flags,
)

START = date(2024, 1, 1)


def bar(i: int, close: float, rng_: float, volume: float = 1000.0) -> MarketBar:
    return MarketBar(
        date=START + timedelta(days=i),
        open=close,
        high=close + rng_,
        low=close - rng_,
        close=close,
        volume=volume,
    )


def series(flat: int, breakout: float, *, volatile: int = 60, seed: int = 3) -> list[MarketBar]:
    """Noisy bars (wide range), ``flat`` quiet bars, then one bar closing ``breakout`` away."""
    rng = np.random.default_rng(seed)
    bars: list[MarketBar] = []
    close = 100.0
    for i in range(volatile):
        close += float(rng.normal(0, 2.0))
        bars.append(bar(i, close, 2.5))
    for k in range(flat):
        bars.append(bar(volatile + k, close, 0.2))
    bars.append(bar(volatile + flat, close + breakout, 0.4, volume=2000.0))
    return bars


def test_registered_as_experimental_plugin() -> None:
    det = get_detector("volatility_squeeze")
    assert isinstance(det, VolatilitySqueezeDetectorPlugin)
    assert "volatility_squeeze" in [d.id for d in list_detectors()]
    assert det.maturity == "experimental"
    assert det.bucket_keys == ("direction", "squeeze_tier", "volume_tier")
    assert det.params_hash() == det.params_hash({"unknown_key": 1})
    assert det.params_hash() != det.params_hash({"bb_mult": 2.5})


def test_helpers() -> None:
    assert [classify_squeeze_tier(n) for n in (6, 9, 10, 19, 20, 40)] == [
        "short", "short", "medium", "medium", "long", "long",
    ]  # fmt: skip
    assert classify_volume_tier(None) == "unknown"
    assert [classify_volume_tier(v) for v in (0.5, 0.7, 1.19, 1.2)] == [
        "low", "normal", "normal", "high",
    ]  # fmt: skip
    flat = [bar(i, 10.0, 1.0) for i in range(5)]
    assert bollinger_std(flat, 3) == [None, None, 0.0, 0.0, 0.0]


def test_squeeze_on_in_quiet_stretch_and_off_after_breakout() -> None:
    bars = series(flat=25, breakout=12.0)
    flags = squeeze_flags(bars, VolatilitySqueezeDetectorPlugin.default_params)
    assert flags[10] is None  # warm-up
    assert any(flags[60:85])
    assert flags[-1] is False


def test_bullish_release_fires_once_with_far_side_invalidation() -> None:
    bars = series(flat=25, breakout=12.0)
    sigs = VolatilitySqueezeDetectorPlugin().scan(bars)
    assert len(sigs) == 1
    s = sigs[0]
    assert s.direction == "bullish" and s.sub_type == "release"
    assert s.signal_index == len(bars) - 1
    assert s.entry_price == bars[-1].close
    assert s.invalidation_level is not None and s.invalidation_level < s.entry_price
    assert s.invalidation_level == min(
        b.low for b in bars[len(bars) - 1 - s.context["squeeze_bars"] : -1]
    )
    assert s.context["volume_ratio"] == pytest.approx(2.0)
    assert s.bucket["direction"] == "bullish"
    assert s.bucket["volume_tier"] == "high"
    assert set(s.bucket) == set(VolatilitySqueezeDetectorPlugin.bucket_keys)
    assert s.dedup_key == f"{bars[-1].date.isoformat()}:bullish"


def test_bearish_release() -> None:
    sigs = VolatilitySqueezeDetectorPlugin().scan(series(flat=25, breakout=-12.0))
    assert [s.direction for s in sigs] == ["bearish"]
    assert sigs[0].invalidation_level is not None
    assert sigs[0].invalidation_level > sigs[0].entry_price


def test_min_squeeze_bars_filters_short_squeezes() -> None:
    plugin = VolatilitySqueezeDetectorPlugin()
    bars = series(flat=25, breakout=12.0)
    assert len(plugin.scan(bars)) == 1
    assert plugin.scan(bars, {"min_squeeze_bars": 500}) == []


def test_causal_and_start_idx() -> None:
    plugin = VolatilitySqueezeDetectorPlugin()
    bars = series(flat=25, breakout=12.0) + [bar(100 + k, 108.0 + k * 0.1, 0.1) for k in range(30)]
    full = plugin.scan(bars)
    cut = len(bars) - 20
    assert [s.dedup_key for s in plugin.scan(bars[:cut])] == [
        s.dedup_key for s in full if s.signal_index < cut
    ]
    first = next(s for s in full if s.signal_index == 85)  # the breakout bar
    assert plugin.scan(bars, start_idx=85)[0].dedup_key == first.dedup_key
    assert all(s.signal_index >= 86 for s in plugin.scan(bars, start_idx=86))
    # a trailing window that cuts the squeeze start still yields the same dedup key
    window = bars[45:90]
    assert first.dedup_key in {s.dedup_key for s in plugin.scan(window)}


def test_too_few_bars_and_no_volume() -> None:
    plugin = VolatilitySqueezeDetectorPlugin()
    assert plugin.scan(series(flat=25, breakout=12.0)[:20]) == []
    no_vol = [MarketBar(b.date, b.open, b.high, b.low, b.close, None) for b in series(25, 12.0)]
    sigs = plugin.scan(no_vol)
    assert sigs and sigs[0].bucket["volume_tier"] == "unknown"
