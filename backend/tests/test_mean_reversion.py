"""Mean-reversion z-score detector (#150)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.detectors import MarketBar, get_detector, list_detectors
from app.detectors.features import wilder_atr
from app.detectors.mean_reversion import MeanReversionDetectorPlugin, classify_trend, zscores

START = date(2024, 1, 1)


def bar(i: int, close: float) -> MarketBar:
    return MarketBar(
        date=START + timedelta(days=i),
        open=close,
        high=close + 0.5,
        low=close - 0.5,
        close=close,
        volume=1000.0,
    )


def zigzag(n: int, level: float = 100.0, drift: float = 0.0) -> list[MarketBar]:
    """Closes alternating +-1 around a level (z stays near +-1), with an optional drift."""
    return [bar(i, level + drift * i + (1.0 if i % 2 else -1.0)) for i in range(n)]


def test_registered_as_experimental_plugin() -> None:
    det = get_detector("mean_reversion")
    assert isinstance(det, MeanReversionDetectorPlugin)
    assert "mean_reversion" in [d.id for d in list_detectors()]
    assert det.maturity == "experimental"
    assert det.bucket_keys == ("direction", "trend", "depth")
    assert det.lookback_bars >= 200  # the SMA200 trend bucket must fit the incremental window
    assert det.params_hash() == det.params_hash({"unknown_key": 1})
    assert det.params_hash() != det.params_hash({"entry_z": 2.5})


def test_helpers() -> None:
    flat = [bar(i, 10.0) for i in range(5)]
    assert zscores(flat, 3) == [None, None, None, None, None]  # flat window: no z
    z = zscores([bar(0, 1.0), bar(1, 3.0)], 2)
    assert z[1] == pytest.approx(1.0)
    assert classify_trend("bullish", 110.0, 100.0) == "with_trend"  # dip in an uptrend
    assert classify_trend("bullish", 90.0, 100.0) == "against_trend"
    assert classify_trend("bearish", 90.0, 100.0) == "with_trend"  # spike in a downtrend
    assert classify_trend("bearish", 110.0, 100.0) == "against_trend"
    assert classify_trend("bullish", 90.0, None) == "unknown"


def test_oversold_fires_once_with_mean_target_and_atr_stop() -> None:
    det = MeanReversionDetectorPlugin()
    base = zigzag(240, drift=0.2)
    assert det.scan(base) == []
    bars = [*base, bar(240, base[-1].close - 8.0), bar(241, base[-1].close - 9.0)]
    sigs = det.scan(bars)
    assert len(sigs) == 1  # the second, deeper bar is the same stretch
    s = sigs[0]
    assert (s.direction, s.sub_type, s.signal_index) == ("bullish", "oversold", 240)
    mean = sum(b.close for b in bars[221:241]) / 20
    assert s.target_level == pytest.approx(mean)
    atr = wilder_atr(bars, 14)[240]
    assert atr is not None
    assert s.invalidation_level == pytest.approx(bars[240].close - 2.0 * atr)
    assert s.context["z"] <= -2.0
    assert s.bucket["direction"] == "bullish"
    assert s.bucket["trend"] == "with_trend"  # still above the rising SMA200
    assert s.dedup_key == f"{bars[240].date.isoformat()}:bullish"


def test_overbought_and_depth_and_unknown_trend() -> None:
    det = MeanReversionDetectorPlugin()
    base = zigzag(60)
    bars = [*base, bar(60, base[-1].close + 30.0)]
    (s,) = det.scan(bars)
    assert (s.direction, s.sub_type) == ("bearish", "overbought")
    assert s.invalidation_level > s.entry_price and s.target_level < s.entry_price
    assert s.bucket["trend"] == "unknown"  # fewer than 200 bars
    assert s.bucket["depth"] == "extreme"
    mild = det.scan([*base, bar(60, base[-1].close + 1.8)])
    assert [x.bucket["depth"] for x in mild] == ["normal"]


def test_causal_and_window_independent() -> None:
    det = MeanReversionDetectorPlugin()
    base = zigzag(240, drift=0.2)
    bars = [*base, bar(240, base[-1].close - 8.0), *zigzag(10, base[-1].close)]
    full = det.scan(bars)
    assert [s.dedup_key for s in det.scan(bars[:241])] == [s.dedup_key for s in full][:1]
    tail = det.scan(bars[-det.lookback_bars :])
    assert [(s.dedup_key, s.bucket) for s in tail][:1] == [(s.dedup_key, s.bucket) for s in full][
        :1
    ]
    assert all(s.signal_index >= 241 for s in det.scan(bars, start_idx=241))
