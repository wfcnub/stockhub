"""Multi-timeframe confluence detector (#150)."""

from __future__ import annotations

from datetime import date, timedelta

from app.detectors import MarketBar, get_detector, list_detectors
from app.detectors.mtf_confluence import MtfConfluenceDetectorPlugin, weekly_closes, weekly_trend

MONDAY = date(2024, 1, 1)


def day(i: int) -> date:
    """The i-th weekday from Monday 2024-01-01 (five bars per ISO week)."""
    return MONDAY + timedelta(days=7 * (i // 5) + i % 5)


def bar(i: int, close: float) -> MarketBar:
    return MarketBar(
        date=day(i), open=close, high=close + 1.0, low=close - 1.0, close=close, volume=1000.0
    )


def trend_with_pullback(sign: float, n: int = 120) -> list[MarketBar]:
    """Steady trend (0.5 a bar), a 4-bar pullback at 100-103 and resumption at 104."""
    closes = [200.0 + sign * 0.5 * i for i in range(n)]
    for k in range(100, 104):
        closes[k] = closes[k] - sign * 8.0
    return [bar(i, c) for i, c in enumerate(closes)]


def scan(bars: list[MarketBar], start_idx: int = 0) -> list:
    return MtfConfluenceDetectorPlugin().scan(bars, start_idx=start_idx)


def test_registered_as_experimental_plugin() -> None:
    det = get_detector("mtf_confluence")
    assert isinstance(det, MtfConfluenceDetectorPlugin)
    assert det.maturity == "experimental"
    assert set(det.directions) == {"bullish", "bearish"}
    assert "mtf_confluence" in {d.id for d in list_detectors()}


def test_weekly_closes_only_count_finished_weeks() -> None:
    bars = [bar(i, float(i)) for i in range(12)]  # weeks: 0-4, 5-9, 10-11
    closes, done = weekly_closes(bars)
    assert closes == [4.0, 9.0, 11.0]
    assert done == [0] * 5 + [1] * 5 + [2] * 2


def test_weekly_trend_needs_rising_sma() -> None:
    up = [float(w) for w in range(12)]
    assert weekly_trend(up, 12, 10) is not None and weekly_trend(up, 12, 10)[0] == "bullish"
    assert weekly_trend(up, 10, 10) is None  # needs period + 1 finished weeks
    flat = [5.0] * 12
    assert weekly_trend(flat, 12, 10) is None


def test_bullish_resume_in_weekly_uptrend() -> None:
    bars = trend_with_pullback(+1.0)
    sigs = scan(bars)
    assert [(s.signal_index, s.sub_type, s.direction) for s in sigs] == [
        (104, "bullish_resume", "bullish")
    ]
    s = sigs[0]
    assert s.dedup_key == day(104).isoformat()
    assert s.invalidation_level < s.entry_price
    assert s.target_level is None
    assert s.bucket["pullback"] == "long"  # four bars under the SMA
    assert s.context["pullback_bars"] == 4
    assert s.bucket["weekly_strength"] in {"strong", "moderate"}


def test_bearish_resume_and_no_counter_trend_signal() -> None:
    # In a weekly downtrend the pullback's upward cross at bar 100 is ignored.
    bars = trend_with_pullback(-1.0)
    sigs = scan(bars)
    assert [(s.signal_index, s.sub_type) for s in sigs] == [(104, "bearish_resume")]
    assert sigs[0].invalidation_level > sigs[0].entry_price


def test_window_independent_and_causal() -> None:
    bars = trend_with_pullback(+1.0, n=130)
    full = {s.dedup_key for s in scan(bars)}
    assert {s.dedup_key for s in scan(bars, start_idx=100)} == full
    assert {s.dedup_key for s in scan(bars[:105])} == full
    assert scan(bars[:104]) == []
