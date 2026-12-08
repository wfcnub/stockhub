"""Divergence detector: Hypothesis property tests for the AGENTS.md section 7 invariants.

Series are zig-zag price paths (so pivots and divergences actually occur) with RSI(14) from the
independent plain-Python reference, run through the same code path as production minus the DB.
Default profile: 40 derandomized examples; HYPOTHESIS_PROFILE=explore runs 1000 random ones.
"""

from __future__ import annotations

import random
from datetime import timedelta

from hypothesis import given
from hypothesis import strategies as st

from app.services.divergence_detector import (
    MAX_LOOKBACK_BARS,
    RSI_LINE_OF_SIGHT_TOLERANCE,
    DivergenceConfig,
    PriceRsiPoint,
)
from tests.detector_helpers import (
    AGGRESSIVE,
    CONFIRMED,
    D0,
    DIVERGENCE_EVENT_KEYS,
    EMERGING,
    closes_from_legs,
    divergence_detector,
    event_key,
    make_points,
    points_from_closes,
    position_of,
    ts,
)

legs_strategy = st.lists(
    st.tuples(st.integers(3, 14), st.floats(-0.03, 0.03)), min_size=8, max_size=16
)
series_strategy = st.builds(
    lambda legs, noise_seed, wick_seed: points_from_closes(
        closes_from_legs(legs, noise_seed), wick_seed
    ),
    legs_strategy,
    st.integers(0, 10_000),
    st.integers(0, 10_000),
)


def valid_configs():
    """pivot_left_window > confirmed_max >= confirmed_min > aggressive_max >= aggressive_min >= 0"""

    @st.composite
    def build(draw):
        a_min = draw(st.integers(0, 2))
        a_max = draw(st.integers(a_min, a_min + 2))
        c_min = draw(st.integers(a_max + 1, a_max + 3))
        c_max = draw(st.integers(c_min, c_min + 3))
        left = draw(st.integers(c_max + 1, c_max + 4))
        return DivergenceConfig(left, c_min, c_max, a_min, a_max)

    return build()


# ------------------------------------------------------------------ pivots


@given(
    st.lists(st.floats(1.0, 100.0, allow_nan=False), min_size=0, max_size=80),
    st.integers(1, 8),
)
def test_pivot_candidates_match_a_brute_force_definition(lows, left_window) -> None:
    d = divergence_detector(DivergenceConfig(pivot_left_window=left_window))
    points = make_points(lows, [50.0] * len(lows))
    expected = []
    for i in range(left_window, len(lows)):
        if all(lows[i] < lows[j] for j in range(i - left_window, i)):
            run = 0
            while i + 1 + run < len(lows) and lows[i + 1 + run] > lows[i]:
                run += 1
            expected.append((i, run))
    assert d._find_pivot_candidates(points) == expected


@given(valid_configs(), st.integers(0, 500), st.integers(0, 14))
def test_valid_config_buckets_are_disjoint_and_every_right_count_is_reachable(
    config, index, right_count
) -> None:
    """For a valid config (agg_min <= agg_max < conf_min <= conf_max < pivot_left_window) each
    right count lands in exactly the bucket whose range holds it, or in none when it is in a gap."""
    historical, aggressive, confirmed = divergence_detector(config)._classify_pivots(
        [(index, right_count)]
    )
    c = config
    if right_count >= c.pivot_left_window:
        expected = ([index], [], [])
    elif c.aggressive_right_min <= right_count <= c.aggressive_right_max:
        expected = ([], [(index, right_count)], [])
    elif c.confirmed_right_min <= right_count <= c.confirmed_right_max:
        expected = ([], [], [(index, right_count)])
    else:
        expected = ([], [], [])  # the gap between the ranges
    assert (historical, aggressive, confirmed) == expected


# ------------------------------------------------------------------ events


@given(series_strategy)
def test_events_are_well_formed_and_consistent(points) -> None:
    d = divergence_detector()
    events = d.detect_for_ticker(0, points=points)
    last_stamp = None
    for event in events:
        assert set(event) == DIVERGENCE_EVENT_KEYS
        assert event["strategy_type"] in (CONFIRMED, AGGRESSIVE, EMERGING)
        assert event["type"] == event["logic_type"] and event["type"] in ("regular", "hidden")
        p1_pos = position_of(points, event["p1"]["timestamp"])
        p2_pos = position_of(points, event["p2"]["timestamp"])
        p1, p2 = points[p1_pos], points[p2_pos]
        # pivot ordering and lookback (bars here are consecutive days, so bars == positions)
        assert p1_pos < p2_pos <= p1_pos + MAX_LOOKBACK_BARS
        # divergence direction
        if event["type"] == "regular":
            assert p2.low < p1.low and p2.rsi > p1.rsi
        else:
            assert p2.low > p1.low and p2.rsi < p1.rsi
        # event fields mirror the points
        assert event["p1"]["low"] == p1.low and event["p1"]["rsi_14"] == p1.rsi
        assert event["p2"]["low"] == p2.low and event["p2"]["rsi_14"] == p2.rsi
        # invalidation level is p1.low for confirmed, p2.close for the other two
        expected_level = p1.low if event["strategy_type"] == CONFIRMED else p2.close
        assert event["invalidation_level"] == expected_level
        assert event["grade"] in ("oversold", "neutral")
        # degrees: right count of p2 in its bucket
        degree = event["confirmation_degree"]
        c = d.config
        if event["strategy_type"] == AGGRESSIVE:
            assert c.aggressive_right_min <= degree <= c.aggressive_right_max
        elif event["strategy_type"] == CONFIRMED:
            assert c.confirmed_right_min <= degree <= c.pivot_left_window - 1
        # no look-ahead: trough is at p2, confirmation & signal at p2 + confirmation_degree
        confirm_pos = p2_pos + degree
        assert confirm_pos < len(points)
        confirm_ts = ts(points[confirm_pos].date)
        assert event["trough_timestamp"] == event["p2"]["timestamp"]
        assert event["confirmation_timestamp"] == confirm_ts
        assert event["signal_timestamp"] == confirm_ts
        if last_stamp is not None:
            assert event["signal_timestamp"] >= last_stamp
        last_stamp = event["signal_timestamp"]


@given(series_strategy)
def test_detection_is_deterministic_and_leaves_the_input_alone(points) -> None:
    d = divergence_detector()
    snapshot = list(points)
    first = d.detect_for_ticker(0, points=points)
    assert d.detect_for_ticker(0, points=points) == first
    assert points == snapshot


@given(series_strategy, st.integers(1, 6))
def test_closed_signals_never_vanish_when_later_bars_arrive(points, step) -> None:
    """A signal whose p2 run was already closed by a later bar is final: more bars never remove
    its (p1, p2, type). Open runs may legitimately change (aggressive -> confirmed -> historical).
    """
    d = divergence_detector()
    full_keys = {event_key(e) for e in d.detect_for_ticker(0, points=points)}
    for cut in range(30, len(points), step):
        prefix = points[:cut]
        later = {event_key(e) for e in d.detect_for_ticker(0, points=points[: cut + 1])}
        for event in d.detect_for_ticker(0, points=prefix):
            if event["strategy_type"] == EMERGING:
                continue  # emerging events use relaxed, partly fixed windows (#51)
            p2_pos = position_of(prefix, event["p2"]["timestamp"])
            run_closed = p2_pos + event["confirmation_degree"] < cut - 1
            if run_closed:
                assert event_key(event) in later
                assert event_key(event) in full_keys


@given(series_strategy)
def test_events_never_reference_bars_after_the_end_of_the_series(points) -> None:
    d = divergence_detector()
    for cut in (len(points) // 2, len(points) - 3):
        prefix = points[:cut]
        last = max(ts(p.date) for p in prefix)
        for event in d.detect_for_ticker(0, points=prefix):
            assert event["p1"]["timestamp"] < event["p2"]["timestamp"] <= last
            assert event["signal_timestamp"] <= last


def test_series_generator_exercises_every_strategy() -> None:
    """Guards the property tests against passing vacuously on series without any event."""
    d = divergence_detector()
    seen = {CONFIRMED: 0, AGGRESSIVE: 0, EMERGING: 0}
    for seed in range(60):
        rng = random.Random(seed)
        legs = [(rng.randint(3, 14), rng.uniform(-0.03, 0.03)) for _ in range(12)]
        points = points_from_closes(closes_from_legs(legs, seed), seed)
        for event in d.detect_for_ticker(0, points=points):
            seen[event["strategy_type"]] += 1
    assert all(count > 0 for count in seen.values()), seen


# ------------------------------------------------------------- RSI line of sight


@given(
    st.lists(st.floats(0.0, 100.0, allow_nan=False), min_size=2, max_size=40),
    st.floats(0.0, 5.0),
    st.floats(0.0, 5.0),
)
def test_line_of_sight_is_monotone_in_tolerance(rsis, tol_a, tol_b) -> None:
    d = divergence_detector()
    points = make_points([1.0] * len(rsis), rsis)
    low, high = sorted((tol_a, tol_b))
    narrow = d._check_rsi_line_of_sight(points, 0, len(rsis) - 1, low)
    wide = d._check_rsi_line_of_sight(points, 0, len(rsis) - 1, high)
    assert (not narrow) or wide  # accepted with a small tolerance => accepted with a larger one


@given(st.floats(0.0, 100.0), st.floats(0.0, 100.0), st.integers(2, 30))
def test_a_straight_rsi_line_is_always_in_sight(start, end, span) -> None:
    d = divergence_detector()
    rsis = [start + (end - start) * i / span for i in range(span + 1)]
    points = make_points([1.0] * len(rsis), rsis)
    assert d._check_rsi_line_of_sight(points, 0, span, 1e-6)
    assert d._has_rsi_line_of_sight(points, 0, span)  # default tolerance
    assert RSI_LINE_OF_SIGHT_TOLERANCE == 0.25


@given(
    st.lists(st.floats(1.0, 100.0), min_size=0, max_size=30),
    st.lists(st.floats(0.0, 100.0), min_size=0, max_size=30),
)
def test_detector_never_raises_on_arbitrary_finite_series(lows, rsis) -> None:
    n = min(len(lows), len(rsis))
    points = [
        PriceRsiPoint(D0 + timedelta(days=i), lows[i], lows[i] + 1.0, rsis[i]) for i in range(n)
    ]
    divergence_detector().detect_for_ticker(0, points=points)
