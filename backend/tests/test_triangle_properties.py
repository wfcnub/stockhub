"""Triangle detector: Hypothesis property tests for the AGENTS.md section 7 invariants.

Bars are generated around two straight lines with noise and an optional breakout close, plus
plain random walks for crash safety. Most generated series contain no triangle; a guard test
checks that the generator does reach every state, so the properties are not vacuous.
"""

from __future__ import annotations

import math
from datetime import timedelta

from hypothesis import given
from hypothesis import strategies as st

from app.services.triangle_detector import (
    TRIANGLE_STATE_BREAKOUT,
    TRIANGLE_STATE_POTENTIAL,
    TRIANGLE_TYPES,
    TriangleConfig,
)
from tests.detector_helpers import (
    D0,
    TRIANGLE_EVENT_KEYS,
    converging_bars,
    random_walk_bars,
    triangle_bars,
    triangle_detector,
    ts,
)

LAST = D0 + timedelta(days=59)

channel_bars = st.builds(
    triangle_bars,
    upper_start=st.floats(500.0, 2000.0),
    upper_slope=st.floats(-4.0, 1.0),
    lower_start=st.floats(300.0, 1800.0),
    lower_slope=st.floats(-1.0, 4.0),
    period=st.integers(4, 9),
    last_close=st.one_of(st.none(), st.floats(200.0, 2200.0)),
    noise_seed=st.integers(0, 10_000),
    noise=st.floats(0.0, 4.0),
)
converging = st.builds(
    converging_bars,
    apex_index=st.integers(62, 88),
    apex_price=st.floats(300.0, 3000.0),
    upper_slope_pct=st.floats(-0.4, 0.04),
    lower_slope_pct=st.floats(-0.04, 0.4),
    last_close_move=st.one_of(st.none(), st.floats(-0.08, 0.08)),
    period=st.integers(4, 8),
    noise_seed=st.integers(0, 10_000),
    noise=st.floats(0.0, 1.5),
)
any_bars = st.one_of(converging, channel_bars)
configs = st.builds(TriangleConfig, breakout_relaxed=st.booleans())


def line_at(line: dict, timestamp: int) -> float:
    """Price of a reported line at `timestamp` (the line through its start and end points)."""
    span = line["end_timestamp"] - line["start_timestamp"]
    if span == 0:
        return line["end_price"]
    slope = (line["end_price"] - line["start_price"]) / span
    return line["start_price"] + slope * (timestamp - line["start_timestamp"])


def check_event(event: dict, bars, config: TriangleConfig) -> None:
    assert set(event) == TRIANGLE_EVENT_KEYS
    assert event["triangle_type"] in TRIANGLE_TYPES
    assert event["state"] in (TRIANGLE_STATE_POTENTIAL, TRIANGLE_STATE_BREAKOUT)

    # potential and breakout fields are mutually consistent
    if event["state"] == TRIANGLE_STATE_POTENTIAL:
        assert event["breakout_direction"] is None
        assert event["breakout_close_count"] == 0
        assert event["invalidation_level"] is None
        assert event["line_style"] == "dashed"
        assert event["signal_timestamp"] == ts(bars[-1].date)  # signalled on the last bar
    else:
        assert event["breakout_direction"] in ("bullish", "bearish")
        assert event["breakout_close_count"] >= 1
        assert event["invalidation_level"] is not None
        assert event["line_style"] == "solid"
        assert ts(bars[0].date) <= event["signal_timestamp"] <= ts(bars[-1].date)
        if event["breakout_direction"] == "bullish":
            assert event["invalidation_level"] == event["lower_line"]["end_price"]
        else:
            assert event["invalidation_level"] == event["upper_line"]["end_price"]

    # confidence: an int score in [0, 100] and the matching level
    score = event["confidence_score"]
    assert isinstance(score, int) and 0 <= score <= 100
    assert event["confidence_level"] == (
        "high" if score >= 75 else "medium" if score >= 55 else "low"
    )

    # touches
    assert event["total_touch_count"] == event["upper_touch_count"] + event["lower_touch_count"]
    # Relaxed mode can report a line with a single touch (known, see
    # test_triangle_detector.py::test_known_relaxed_lines_keep_the_minimum_touches).
    min_upper = 1 if config.breakout_relaxed else config.min_touches_upper
    min_lower = 1 if config.breakout_relaxed else config.min_touches_lower
    assert event["upper_touch_count"] >= min_upper and event["lower_touch_count"] >= min_lower

    # geometry: lines converge and are ordered; compression ratio in (0, 0.8]
    upper, lower = event["upper_line"], event["lower_line"]
    start = event["formation_start_timestamp"]
    end = ts(bars[-1].date)
    assert start == min(upper["start_timestamp"], lower["start_timestamp"])
    gap_start = line_at(upper, start) - line_at(lower, start)
    gap_end = line_at(upper, end) - line_at(lower, end)
    tolerance = 1e-3 * max(1.0, abs(gap_start))  # prices are rounded to 4 decimals
    assert gap_start + tolerance > gap_end > 0
    assert gap_end / gap_start <= 0.8 + 1e-3
    assert upper["end_price"] > lower["end_price"]

    # apex: not before the last bar, within lookback * max_apex_extension_ratio days after it
    assert end <= event["apex_timestamp"] <= end + 31 * 86400

    assert isinstance(event["action"], str) and event["action"]
    if event["volume_ratio"] is not None:
        assert event["volume_ratio"] > 0 and math.isfinite(event["volume_ratio"])


@given(any_bars, configs)
def test_generated_bars_yield_well_formed_events(bars, config) -> None:
    events = triangle_detector(bars, config).detect_for_ticker(0)
    assert len(events) <= 1
    for event in events:
        check_event(event, bars, config)


@given(st.integers(0, 100_000), st.floats(0.002, 0.04), configs)
def test_random_walks_never_raise_and_stay_well_formed(seed, vol, config) -> None:
    bars = random_walk_bars(seed, vol=vol)
    for event in triangle_detector(bars, config).detect_for_ticker(0):
        check_event(event, bars, config)


@given(any_bars)
def test_detection_is_deterministic(bars) -> None:
    d = triangle_detector(bars)
    assert d.detect_for_ticker(0) == d.detect_for_ticker(0)


def test_generator_reaches_every_state_and_type() -> None:
    """Guards the properties against passing vacuously."""
    seen_states, seen_types = set(), set()
    for slopes in ((-1.5, 1.5), (0.0, 3.0), (-3.0, 0.0)):
        for last_close in (None, 1200.0, 700.0):
            bars = triangle_bars(
                upper_slope=slopes[0], lower_slope=slopes[1], last_close=last_close
            )
            for event in triangle_detector(bars).detect_for_ticker(0):
                seen_states.add(event["state"])
                seen_types.add(event["triangle_type"])
    assert seen_states == {TRIANGLE_STATE_POTENTIAL, TRIANGLE_STATE_BREAKOUT}
    assert seen_types == TRIANGLE_TYPES


# ------------------------------------------------------------- _compute_confidence

finite = st.floats(-1e6, 1e6)
any_float = st.one_of(finite, st.sampled_from([math.nan, math.inf, -math.inf]))


@given(
    st.sampled_from([TRIANGLE_STATE_POTENTIAL, TRIANGLE_STATE_BREAKOUT, "anything"]),
    st.integers(0, 60),
    any_float,
    st.integers(0, 40),
    st.integers(0, 40),
    st.integers(0, 120),
    st.one_of(st.none(), any_float),
    any_float,
    any_float,
)
def test_confidence_is_an_int_between_0_and_100_for_any_input(
    state, closes, compression, upper, lower, span, volume_ratio, apex, margin
) -> None:
    score = triangle_detector(triangle_bars())._compute_confidence(
        state, closes, compression, upper, lower, span, volume_ratio, apex, margin
    )
    assert isinstance(score, int) and 0 <= score <= 100
