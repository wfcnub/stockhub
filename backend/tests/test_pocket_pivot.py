"""Pocket pivot detector (#150)."""

from __future__ import annotations

from datetime import date, timedelta

from app.detectors import MarketBar, get_detector, list_detectors
from app.detectors.pocket_pivot import (
    PocketPivotDetectorPlugin,
    classify_extension_tier,
    classify_volume_tier,
    max_down_volume,
)

START = date(2024, 1, 1)


def bar(i: int, close: float, volume: float, low: float | None = None) -> MarketBar:
    lo = close - 0.4 if low is None else low
    return MarketBar(
        date=START + timedelta(days=i),
        open=close,
        high=close + 0.1,
        low=lo,
        close=close,
        volume=volume,
    )


def uptrend(n: int = 60) -> list[MarketBar]:
    """Gentle uptrend: +0.2 a bar, every third bar a -0.1 down day on volume 1000, else 800."""
    bars: list[MarketBar] = []
    close = 100.0
    for i in range(n):
        if i % 3 == 2:
            close -= 0.1
            bars.append(bar(i, close, 1000.0))
        else:
            close += 0.2
            bars.append(bar(i, close, 800.0))
    return bars


def with_pivot(bars: list[MarketBar], volume: float = 2000.0, step: float = 0.3) -> list[MarketBar]:
    i = len(bars)
    return [*bars, bar(i, bars[-1].close + step, volume)]


def test_registered_as_experimental_plugin() -> None:
    det = get_detector("pocket_pivot")
    assert isinstance(det, PocketPivotDetectorPlugin)
    assert "pocket_pivot" in [d.id for d in list_detectors()]
    assert det.maturity == "experimental"
    assert det.directions == ("bullish",)
    assert det.bucket_keys == ("volume_tier", "extension_tier")
    assert det.params_hash() == det.params_hash({"unknown_key": 1})
    assert det.params_hash() != det.params_hash({"max_extension": 0.1})


def test_helpers() -> None:
    assert [classify_volume_tier(r) for r in (1.01, 1.49, 1.5, 3.0)] == [
        "normal", "normal", "strong", "strong",
    ]  # fmt: skip
    assert [classify_extension_tier(e) for e in (0.0, 0.02, 0.021)] == [
        "tight", "tight", "extended",
    ]  # fmt: skip
    bars = uptrend(20)
    assert max_down_volume(bars, 19, 10) == 1000.0
    rising = [bar(i, 100.0 + i, 500.0) for i in range(12)]
    assert max_down_volume(rising, 11, 10) is None


def test_baseline_has_no_signal_and_pivot_fires() -> None:
    det = PocketPivotDetectorPlugin()
    base = uptrend()
    assert det.scan(base) == []  # up days on 800 never beat the 1000 down days
    bars = with_pivot(base)
    sigs = det.scan(bars)
    assert len(sigs) == 1
    s = sigs[0]
    assert (s.sub_type, s.direction, s.signal_index) == ("pivot", "bullish", 60)
    assert s.dedup_key == bars[60].date.isoformat()
    assert s.entry_price == bars[60].close
    assert s.invalidation_level == min(bars[60].low, s.geometry["sma10"])
    assert s.context["volume_ratio"] == 2.0
    assert s.bucket == {"volume_tier": "strong", "extension_tier": "tight"}


def test_rejections() -> None:
    det = PocketPivotDetectorPlugin()
    base = uptrend()
    assert det.scan(with_pivot(base, volume=1000.0)) == []  # must beat, not equal
    assert det.scan(with_pivot(base, step=-0.05)) == []  # down day
    assert det.scan(with_pivot(base, step=6.0)) == []  # > 5% above the 10-day SMA
    assert det.scan(with_pivot(base, step=6.0), {"max_extension": 0.1})
    weak = [*base, bar(60, base[-1].close + 0.3, 2000.0, low=base[-1].close - 5.0)]
    weak[60] = MarketBar(weak[60].date, weak[60].close, weak[60].close + 5.0,
                         weak[60].close - 0.1, weak[60].close, 2000.0)  # fmt: skip
    assert det.scan(weak) == []  # close in the lower half of its range
    down = [bar(i, 200.0 - 0.5 * i, 1000.0 if i % 3 == 2 else 800.0) for i in range(60)]
    assert det.scan(with_pivot(down)) == []  # below the 50-day SMA


def test_causal_and_start_idx() -> None:
    det = PocketPivotDetectorPlugin()
    bars = with_pivot(uptrend())
    later = [*bars, *[bar(61 + k, bars[-1].close - 0.05 * k, 500.0) for k in range(5)]]
    assert [s.dedup_key for s in det.scan(later)] == [s.dedup_key for s in det.scan(bars)]
    assert [s.dedup_key for s in det.scan(later[5:])] == [bars[60].date.isoformat()]
    assert det.scan(later, start_idx=61) == []
