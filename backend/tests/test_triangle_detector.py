"""Triangle detector: golden tests on hand-built bars, classification table, known findings.

Bars come from tests/detector_helpers.triangle_bars: 60 bars between an upper and a lower
line (default 1100 - 1.5 i and 900 + 1.5 i), a line touch every 6 bars, closes mid-channel.
Property tests are in test_triangle_properties.py.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from app.services.triangle_detector import (
    DEFAULT_FLAT_EPS_PCT,
    DEFAULT_TREND_MIN_PCT,
    TRIANGLE_STATE_BREAKOUT,
    TRIANGLE_STATE_POTENTIAL,
    TRIANGLE_TYPE_ASCENDING,
    TRIANGLE_TYPE_DESCENDING,
    TRIANGLE_TYPE_SYMMETRICAL,
    FittedLine,
    TriangleConfig,
)
from tests.detector_helpers import (
    TRIANGLE_EVENT_KEYS,
    converging_bars,
    day_ts,
    triangle_bars,
    triangle_detector,
)

UPPER_LAST = 1100 - 1.5 * 59  # 1011.5, the default upper line at the last bar
LOWER_LAST = 900 + 1.5 * 59  # 988.5


def detect(bars, **config):
    return triangle_detector(bars, TriangleConfig(**config) if config else None).detect_for_ticker(
        0
    )


def the_event(events):
    assert len(events) == 1, events
    return events[0]


# ------------------------------------------------------------------ golden


def test_symmetrical_potential_triangle_golden() -> None:
    event = the_event(detect(triangle_bars()))
    assert set(event) == TRIANGLE_EVENT_KEYS
    assert event == {
        "triangle_type": "symmetrical",
        "state": "potential",
        "breakout_direction": None,
        "line_style": "dashed",
        "color_hex": "#06B6D4",
        "confidence_level": "medium",
        "confidence_score": 64,
        "upper_touch_count": 2,
        "lower_touch_count": 3,
        "total_touch_count": 5,
        "breakout_close_count": 0,
        "volume_ratio": 1.0091,
        "upper_line": {
            "start_timestamp": day_ts(48),
            "start_price": 1028.0,
            "end_timestamp": day_ts(59),
            "end_price": UPPER_LAST,
        },
        "lower_line": {
            "start_timestamp": day_ts(45),
            "start_price": 967.5,
            "end_timestamp": day_ts(59),
            "end_price": LOWER_LAST,
        },
        "formation_start_timestamp": day_ts(45),
        "apex_timestamp": day_ts(59 + 8),
        "signal_timestamp": day_ts(59),
        "invalidation_level": None,
        "action": "Potential symmetrical triangle compression. Await breakout confirmation.",
    }


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"upper_slope": 0.0, "lower_slope": 3.0}, TRIANGLE_TYPE_ASCENDING),
        ({"upper_slope": -3.0, "lower_slope": 0.0}, TRIANGLE_TYPE_DESCENDING),
        ({"upper_slope": -1.5, "lower_slope": 1.5}, TRIANGLE_TYPE_SYMMETRICAL),
    ],
)
def test_triangle_types_from_line_slopes(kwargs, expected) -> None:
    event = the_event(detect(triangle_bars(**kwargs)))
    assert (event["triangle_type"], event["state"]) == (expected, TRIANGLE_STATE_POTENTIAL)


def test_bullish_breakout_one_close() -> None:
    event = the_event(detect(triangle_bars(last_close=UPPER_LAST + 25)))
    assert event["state"] == TRIANGLE_STATE_BREAKOUT and event["breakout_direction"] == "bullish"
    assert event["breakout_close_count"] == 1
    assert event["line_style"] == "solid" and event["color_hex"] == "#22C55E"
    assert event["signal_timestamp"] == day_ts(59)  # the first (here: only) breakout close
    assert event["invalidation_level"] == LOWER_LAST  # a close back below the lower line
    assert event["action"] == "Bullish triangle breakout signaled (1 close)."


def test_bearish_breakout_one_close() -> None:
    event = the_event(detect(triangle_bars(last_close=LOWER_LAST - 25)))
    assert event["state"] == TRIANGLE_STATE_BREAKOUT and event["breakout_direction"] == "bearish"
    assert event["color_hex"] == "#EF4444" and event["invalidation_level"] == UPPER_LAST
    assert event["action"] == "Bearish triangle breakout signaled (1 close)."


def test_two_close_breakout_is_stamped_at_the_first_breakout_close() -> None:
    bars = triangle_bars()
    for index, offset in ((58, 1.5), (59, 0.0)):
        upper = 1100 - 1.5 * index
        bars[index] = replace(
            bars[index], close=upper + 25 + offset, high=upper + 26 + offset, low=upper - 5
        )
    # relaxed mode ignores the last two bars when fitting the lines, so both can break out
    event = the_event(detect(bars, breakout_relaxed=True))
    assert event["state"] == TRIANGLE_STATE_BREAKOUT and event["breakout_close_count"] == 2
    assert event["signal_timestamp"] == day_ts(58)
    assert event["action"] == "Bullish triangle breakout confirmed (2 closes)."


@pytest.mark.parametrize(
    "bars",
    [
        triangle_bars(n=50),  # fewer bars than lookback_bars
        triangle_bars(upper_slope=1.0, lower_slope=1.0),  # parallel channel: no convergence
        triangle_bars(upper_slope=1.5, lower_slope=-1.5),  # broadening, not converging
        triangle_bars(upper_slope=-1.0, lower_slope=1.0),  # apex beyond the allowed extension
        triangle_bars(last_close=UPPER_LAST * 1.0005),  # between "inside" and "breakout" buffers
    ],
    ids=["short", "parallel", "broadening", "apex-too-far", "buffer-gap"],
)
def test_no_event_when_the_pattern_rules_fail(bars) -> None:
    assert detect(bars) == []


def test_relaxed_breakout_halves_the_buffer_and_excludes_one_more_bar() -> None:
    strict = triangle_detector(triangle_bars())
    relaxed = triangle_detector(triangle_bars(), TriangleConfig(breakout_relaxed=True))
    assert strict._effective_breakout_buffer_ratio() == pytest.approx(0.001)
    assert relaxed._effective_breakout_buffer_ratio() == pytest.approx(0.0005)
    assert strict._formation_validation_end_index(60) == 59
    assert relaxed._formation_validation_end_index(60) == 58
    assert strict._formation_validation_end_index(0) == 0
    assert strict._formation_validation_end_index(1) == 1  # always keeps one bar


def test_pivots_need_strictly_higher_highs_and_lower_lows_than_the_window() -> None:
    d = triangle_detector(triangle_bars())
    bars = triangle_bars()
    assert d._find_pivot_highs(bars) == [6, 12, 18, 24, 30, 36, 42, 48, 54]
    assert d._find_pivot_lows(bars) == [3, 9, 15, 21, 27, 33, 39, 45, 51, 57]
    assert d._find_pivot_highs(bars[:4]) == []  # shorter than left + right + 1 bars
    flat = [replace(b, high=10.0, low=5.0) for b in bars]
    assert d._find_pivot_highs(flat) == [] and d._find_pivot_lows(flat) == []  # ties are no pivots


def test_count_breakout_closes_walks_back_from_the_last_bar() -> None:
    bars = triangle_bars()
    up = FittedLine(0.0, 1000.0, 2, 0, 1000.0, 0, 1000.0)
    down = FittedLine(0.0, 900.0, 2, 0, 900.0, 0, 900.0)
    d = triangle_detector(bars)
    closes = [1000.0] * 56 + [1002.0, 1003.0, 1004.0, 1005.0]  # buffer: 1000 * 1.001 = 1001
    bars = [replace(b, close=c) for b, c in zip(bars, closes)]
    assert d._count_breakout_closes(bars, up, down, "bullish") == 4
    bars[-2] = replace(bars[-2], close=1000.5)  # inside the 0.1 % buffer: not a breakout
    assert d._count_breakout_closes(bars, up, down, "bullish") == 1


# ------------------------------------------------------- classification / scoring


@pytest.mark.parametrize(
    ("upper_pct", "lower_pct", "expected"),
    [
        (0.0, 0.05, TRIANGLE_TYPE_ASCENDING),
        (0.02, 0.05, TRIANGLE_TYPE_ASCENDING),  # |slope| == flat_eps still counts as flat
        (-0.05, 0.0, TRIANGLE_TYPE_DESCENDING),
        (-0.05, -0.02, TRIANGLE_TYPE_DESCENDING),
        (-0.05, 0.05, TRIANGLE_TYPE_SYMMETRICAL),
        (-0.0201, 0.05, TRIANGLE_TYPE_SYMMETRICAL),
        (0.05, 0.05, None),  # both rising
        (-0.05, -0.05, None),  # both falling
        (0.0, 0.0, None),  # both flat
        (0.05, -0.05, None),  # broadening
    ],
)
def test_classify_triangle_type_table(upper_pct, lower_pct, expected) -> None:
    d = triangle_detector(triangle_bars())
    average_close = 1000.0  # slope in price units = pct * average_close / 100
    upper = FittedLine(upper_pct * average_close / 100, 0.0, 2, 0, 0.0, 0, 0.0)
    lower = FittedLine(lower_pct * average_close / 100, 0.0, 2, 0, 0.0, 0, 0.0)
    assert d._classify_triangle_type(upper, lower, average_close) == expected


def test_classify_returns_none_for_a_non_positive_average_close() -> None:
    d = triangle_detector(triangle_bars())
    line = FittedLine(1.0, 0.0, 2, 0, 0.0, 0, 0.0)
    assert d._classify_triangle_type(line, line, 0.0) is None
    assert d._classify_triangle_type(line, line, -5.0) is None


def test_confidence_levels_have_closed_lower_bounds() -> None:
    d = triangle_detector(triangle_bars())
    levels = {score: d._confidence_level(score) for score in (0, 54, 55, 74, 75, 100)}
    assert levels == {0: "low", 54: "low", 55: "medium", 74: "medium", 75: "high", 100: "high"}


def test_confidence_score_orders_potential_below_single_below_double_breakout() -> None:
    d = triangle_detector(triangle_bars())
    common = dict(
        compression_ratio=0.5, upper_touches=3, lower_touches=3, formation_span_bars=30,
        volume_ratio=1.0, apex_proximity_ratio=0.5, breakout_margin_pct=0.0,
    )  # fmt: skip
    potential = d._compute_confidence("potential", 0, **common)
    one = d._compute_confidence("breakout", 1, **common)
    two = d._compute_confidence("breakout", 2, **common)
    assert potential < one < two


# ------------------------------------------------------- known findings (strict xfail)


@pytest.mark.xfail(
    strict=True,
    reason="#52 default thresholds overlap: flat_eps_pct == trend_min_pct, so a slope of "
    "exactly -0.02% is both flat and falling and branch order decides the type. Fix by making "
    "the two ranges disjoint (and update this test to the chosen rule).",
)
def test_known_flat_and_falling_ranges_do_not_overlap() -> None:
    assert DEFAULT_FLAT_EPS_PCT < DEFAULT_TREND_MIN_PCT
    c = TriangleConfig()
    assert c.flat_eps_pct < c.trend_min_pct


@pytest.mark.xfail(
    strict=True,
    reason="#52 upper slope exactly at the falling threshold is classified as flat "
    "(ascending) because the flat branch is checked first",
)
def test_known_slope_exactly_at_the_falling_threshold_is_falling() -> None:
    d = triangle_detector(triangle_bars())
    average_close = 1000.0
    upper = FittedLine(-DEFAULT_TREND_MIN_PCT * average_close / 100, 0.0, 2, 0, 0.0, 0, 0.0)
    lower = FittedLine(0.05 * average_close / 100, 0.0, 2, 0, 0.0, 0, 0.0)
    assert d._classify_triangle_type(upper, lower, average_close) == TRIANGLE_TYPE_SYMMETRICAL


@pytest.mark.xfail(
    strict=True,
    reason="new finding, no issue yet (lead to open one): with breakout_relaxed=True the two "
    "latest bars are left out of the line validation, and a line fitted through a pivot there "
    "is reported with touch_count 1, below min_touches_upper=2",
)
def test_known_relaxed_lines_keep_the_minimum_touches() -> None:
    bars = converging_bars(83, 1067.0, 0.0, 0.0, None, 6, 224, 1.0)
    strict = the_event(detect(bars))
    assert strict["upper_touch_count"] >= TriangleConfig().min_touches_upper  # default mode: ok
    relaxed = the_event(detect(bars, breakout_relaxed=True))
    assert relaxed["upper_touch_count"] >= TriangleConfig().min_touches_upper
    assert relaxed["lower_touch_count"] >= TriangleConfig().min_touches_lower
