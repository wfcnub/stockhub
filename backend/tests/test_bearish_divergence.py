"""Bearish RSI divergence detector (#150)."""

from __future__ import annotations

from datetime import date, timedelta

from app.detectors import MarketBar, get_detector, list_detectors
from app.detectors.bearish_divergence import (
    BearishDivergenceDetectorPlugin,
    classify_rsi_zone,
    has_line_of_sight,
    is_swing_high,
)

START = date(2024, 1, 1)


def bar(i: int, high: float, rsi: float | None = 50.0, close: float | None = None) -> MarketBar:
    c = high - 1.0 if close is None else close
    return MarketBar(
        date=START + timedelta(days=i),
        open=c,
        high=high,
        low=c - 1.0,
        close=c,
        volume=1000.0,
        indicators={} if rsi is None else {"rsi_14": rsi},
    )


def series(
    peaks: dict[int, tuple[float, float]], n: int = 60, base: float = 100.0
) -> list[MarketBar]:
    """Flat bars at ``base`` with swing highs ``{index: (high, rsi)}``."""
    return [bar(i, peaks[i][0], peaks[i][1]) if i in peaks else bar(i, base) for i in range(n)]


def test_registered_as_experimental_plugin() -> None:
    det = get_detector("bearish_divergence")
    assert isinstance(det, BearishDivergenceDetectorPlugin)
    assert "bearish_divergence" in [d.id for d in list_detectors()]
    assert det.maturity == "experimental"
    assert det.directions == ("bearish",)
    assert det.bucket_keys == ("sub_type", "rsi_zone")
    assert det.params_hash() == det.params_hash({"unknown_key": 1})
    assert det.params_hash() != det.params_hash({"pivot_window": 3})


def test_helpers() -> None:
    assert [classify_rsi_zone(r) for r in (45.0, 59.9, 60.0, 69.9, 70.0, 85.0)] == [
        "neutral", "neutral", "elevated", "elevated", "overbought", "overbought",
    ]  # fmt: skip
    bars = series({20: (110.0, 75.0)})
    assert is_swing_high(bars, 20, 5)
    assert not is_swing_high(bars, 21, 5)
    assert not is_swing_high(bars, 57, 5)  # not enough bars after it yet
    tied = series({20: (110.0, 75.0), 23: (110.0, 70.0)})
    assert not is_swing_high(tied, 23, 5)  # needs a strictly higher high than the left side
    assert is_swing_high(tied, 20, 5)  # ties on the right are allowed
    assert has_line_of_sight(series({20: (110.0, 75.0), 40: (112.0, 65.0)}), 20, 40)
    blocked = series({20: (110.0, 75.0), 30: (115.0, 60.0), 40: (112.0, 65.0)})
    assert not has_line_of_sight(blocked, 20, 40)


def test_regular_divergence_fires_at_confirming_bar() -> None:
    bars = series({20: (110.0, 75.0), 40: (112.0, 65.0)})
    sigs = BearishDivergenceDetectorPlugin().scan(bars)
    assert len(sigs) == 1
    s = sigs[0]
    assert (s.sub_type, s.direction) == ("regular", "bearish")
    assert s.signal_index == 45  # p2 + pivot_window
    assert s.signal_date == START + timedelta(days=45)
    assert s.entry_price == bars[45].close
    assert s.invalidation_level == 112.0
    assert s.target_level is None
    assert s.dedup_key == f"{START + timedelta(days=20)}:{START + timedelta(days=40)}:regular"
    assert s.bucket == {"sub_type": "regular", "rsi_zone": "overbought"}
    assert s.context == {"separation_bars": 20, "rsi_gap": 10.0}
    assert s.geometry["p1"]["price"] == 110.0 and s.geometry["p2"]["rsi"] == 65.0


def test_hidden_divergence() -> None:
    sigs = BearishDivergenceDetectorPlugin().scan(series({20: (112.0, 55.0), 40: (110.0, 64.0)}))
    assert [(s.sub_type, s.bucket["rsi_zone"]) for s in sigs] == [("hidden", "neutral")]


def test_no_signal_when_rsi_agrees_or_gap_too_small() -> None:
    det = BearishDivergenceDetectorPlugin()
    assert det.scan(series({20: (110.0, 65.0), 40: (112.0, 70.0)})) == []  # both higher
    assert det.scan(series({20: (110.0, 66.0), 40: (112.0, 65.0)})) == []  # gap 1 < 2
    assert det.scan(series({20: (110.0, 66.0), 40: (112.0, 65.0)}), {"min_rsi_gap": 0.5})


def test_separation_bounds_and_line_of_sight() -> None:
    det = BearishDivergenceDetectorPlugin()
    assert det.scan(series({20: (110.0, 75.0), 24: (112.0, 65.0)})) == []  # 4 < 5 apart
    far = series({5: (110.0, 75.0), 70: (112.0, 65.0)}, n=80)
    assert det.scan(far) == []  # 65 > 60 apart
    assert det.scan(far, {"max_separation": 70})
    blocked = series({20: (110.0, 75.0), 30: (118.0, 60.0), 40: (112.0, 65.0)})
    # 20 -> 30 is regular (higher high, lower RSI). 20 -> 40 is blocked by the 118 peak, so
    # p2 = 40 pairs only with 30: a lower high with a higher RSI, i.e. hidden.
    d = [(START + timedelta(days=k)).isoformat() for k in (20, 30, 40)]
    assert [s.dedup_key for s in det.scan(blocked)] == [
        f"{d[0]}:{d[1]}:regular",
        f"{d[1]}:{d[2]}:hidden",
    ]


def test_missing_rsi_pivot_is_ignored() -> None:
    bars = series({20: (110.0, 75.0), 40: (112.0, 65.0)})
    bars[40] = bar(40, 112.0, None)
    assert BearishDivergenceDetectorPlugin().scan(bars) == []


def test_close_above_p2_high_at_confirmation_skips() -> None:
    bars = series({20: (110.0, 75.0), 40: (112.0, 65.0)})
    bars[45] = bar(45, 112.0, close=112.0)
    assert BearishDivergenceDetectorPlugin().scan(bars) == []


def test_causal_and_window_independent_dedup() -> None:
    det = BearishDivergenceDetectorPlugin()
    bars = series({20: (110.0, 75.0), 40: (112.0, 65.0)}, n=80)
    full = det.scan(bars)
    # Truncated right after confirmation: same signal (no look-ahead).
    assert [s.dedup_key for s in det.scan(bars[:46])] == [s.dedup_key for s in full]
    assert det.scan(bars[:45]) == []  # p2 not confirmed yet
    # A trailing window that still holds p1 gives the same key; start_idx past it gives none.
    tail = det.scan(bars[10:])
    assert [s.dedup_key for s in tail] == [s.dedup_key for s in full]
    assert det.scan(bars, start_idx=46) == []
