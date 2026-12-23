"""Divergence detector: golden (hand-made series) tests and pinned known findings.

The series are small enough to check by hand against divergence_detector.py; see
tests/detector_helpers.py for the layout of the base series. Property tests are in
test_divergence_properties.py. Known bugs are strict xfails that name their M1 issue: when
the bug is fixed the test passes unexpectedly and CI forces the marker (and this note) out.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from app.services.divergence_detector import (
    ACTION_HINT_AGGRESSIVE,
    ACTION_HINT_EMERGING,
    AGGRESSIVE_COLOR_HEX,
    EMERGING_COLOR_HEX,
    MAX_LOOKBACK_BARS,
    DivergenceConfig,
)
from tests.detector_helpers import (
    AGGRESSIVE,
    BASE_LOWS,
    BASE_RSI,
    CONFIRMED,
    DIVERGENCE_EVENT_KEYS,
    EMERGING,
    P1,
    P2,
    day_ts,
    divergence_detector,
    make_points,
    regular_series,
    ts,
)


def only(events, strategy):
    found = [e for e in events if e["strategy_type"] == strategy]
    assert len(found) == 1, [(e["strategy_type"], e["type"]) for e in events]
    return found[0]


# ------------------------------------------------------------------ golden


def test_unix_seconds_are_midnight_utc() -> None:
    assert ts(date(2025, 1, 1)) == 1735689600
    assert divergence_detector()._to_unix_seconds(date(2025, 1, 1)) == 1735689600


def test_pivot_candidates_and_buckets_of_the_base_series() -> None:
    d = divergence_detector()
    candidates = d._find_pivot_candidates(regular_series(3))
    # (index, bars after it that stay above its low). Bar 7 is followed by 14 higher lows.
    assert candidates == [(5, 0), (6, 0), (7, 14), (19, 0), (20, 0), (21, 0), (22, 3)]
    historical, aggressive, confirmed = d._classify_pivots(candidates)
    assert historical == [7]
    assert aggressive == [(5, 0), (6, 0), (19, 0), (20, 0), (21, 0)]
    assert confirmed == [(22, 3)]


def test_confirmed_regular_divergence_golden() -> None:
    events = divergence_detector().detect_for_ticker(0, points=regular_series(3))
    assert len(events) == 1
    event = events[0]
    assert set(event) == DIVERGENCE_EVENT_KEYS
    assert event == {
        "strategy_type": CONFIRMED,
        "type": "regular",
        "logic_type": "regular",
        "line_style": "dashed",
        "color_hex": "#22C55E",
        "grade": "oversold",  # p1 RSI 25 <= 30
        "confirmation_degree": 3,
        "p1": {"timestamp": day_ts(P1), "low": 90.0, "close": 91.0, "rsi_14": 25.0},
        "p2": {"timestamp": day_ts(P2), "low": 85.0, "close": 86.0, "rsi_14": 30.0},
        "trough_timestamp": day_ts(P2),
        "confirmation_timestamp": day_ts(P2 + 3),
        "signal_timestamp": day_ts(P2 + 3),
        "invalidation_level": 90.0,  # confirmed: p1.low
        "action": "Confirmed divergence setup",
    }


def test_aggressive_divergence_golden() -> None:
    for right_bars, degree in ((0, 0), (1, 1)):
        events = divergence_detector().detect_for_ticker(0, points=regular_series(right_bars))
        event = only(events, AGGRESSIVE)
        assert [e["strategy_type"] for e in events] == [AGGRESSIVE]
        assert (event["type"], event["confirmation_degree"]) == ("regular", degree)
        assert event["line_style"] == "dotted" and event["color_hex"] == AGGRESSIVE_COLOR_HEX
        assert event["action"] == ACTION_HINT_AGGRESSIVE
        assert event["invalidation_level"] == 86.0  # aggressive: p2.close
        assert event["p1"]["timestamp"] == day_ts(P1) and event["p2"]["timestamp"] == day_ts(P2)
        assert event["trough_timestamp"] == day_ts(P2)
        assert event["confirmation_timestamp"] == day_ts(P2 + degree)
        assert event["signal_timestamp"] == day_ts(P2 + degree)


def test_hidden_bullish_divergence_golden() -> None:
    # p1 low 90 / RSI 30, p2 a HIGHER low (92) with LOWER RSI (25): hidden divergence.
    lows = [100, 99, 98, 97, 96, 95, 94, 90, 93, 94, 95, 96, 97, 98, 99, 100, 101, 100, 99, 98]
    lows += [97, 96, 95, 92, 93, 94, 95]
    rsis = [50, 48, 46, 44, 42, 40, 38, 30, 34, 38, 42, 46, 50, 52, 54, 56, 58, 52, 48, 44]
    rsis += [42, 40, 36, 25, 28, 31, 34]
    events = divergence_detector().detect_for_ticker(0, points=make_points(lows, rsis))
    event = only(events, CONFIRMED)
    assert event["type"] == "hidden" and event["color_hex"] == "#14B8A6"
    assert event["p1"]["low"] == 90.0 and event["p2"]["low"] == 92.0
    assert event["p1"]["rsi_14"] == 30.0 and event["p2"]["rsi_14"] == 25.0
    assert event["grade"] == "oversold"
    assert event["confirmation_degree"] == 3 and event["invalidation_level"] == 90.0


def test_emerging_divergence_golden() -> None:
    # One left RSI bar of p2 (idx 19) is slightly below p2's RSI: not a strict swing low, so
    # the confirmed/aggressive rules reject it, but the relaxed emerging rules accept it.
    rsis = list(BASE_RSI)
    rsis[19] = 29.8
    points = make_points(BASE_LOWS + [85, 86, 87, 88], rsis + [30, 33, 36, 38])
    events = divergence_detector().detect_for_ticker(0, points=points)
    event = only(events, EMERGING)
    assert [e["strategy_type"] for e in events] == [EMERGING]
    assert event["color_hex"] == EMERGING_COLOR_HEX and event["action"] == ACTION_HINT_EMERGING
    assert event["type"] == "regular" and event["confirmation_degree"] == 3
    assert event["trough_timestamp"] == day_ts(P2)
    assert event["confirmation_timestamp"] == day_ts(P2 + 3)
    assert event["signal_timestamp"] == day_ts(P2 + 3)
    assert event["invalidation_level"] == 86.0  # p2.close


def test_no_divergence_when_rsi_confirms_the_new_low() -> None:
    # Price makes a lower low and RSI makes a lower low too (20 < 25): no divergence.
    lows = BASE_LOWS + [85, 86, 87, 88]
    rsis = BASE_RSI + [20, 23, 26, 28]
    assert divergence_detector().detect_for_ticker(0, points=make_points(lows, rsis)) == []


def test_lookback_limit_is_inclusive_at_60_bars() -> None:
    def series(gap: int):
        """p1 = bar 7 as in the base series, p2 = bar 7 + gap, flat filler in between."""
        p2 = P1 + gap
        filler = p2 - 6 - 13 + 1  # bars 13 .. p2 - 6
        lows = BASE_LOWS[:8] + [92, 93, 94, 95, 96] + [100] * filler + [99, 98, 97, 96, 95]
        rsis = BASE_RSI[:8] + [30, 34, 38, 42, 46] + [50] * filler + [46, 42, 40, 38, 36]
        lows += [85, 86, 87, 88]
        rsis += [30, 33, 36, 38]
        points = make_points(lows, rsis)
        assert points[p2].low == 85.0
        return points

    d = divergence_detector()
    for gap, expected in ((MAX_LOOKBACK_BARS, 1), (MAX_LOOKBACK_BARS + 1, 0)):
        events = d.detect_for_ticker(0, points=series(gap))
        confirmed = [e for e in events if e["strategy_type"] == CONFIRMED]
        assert len(confirmed) == expected, (gap, confirmed)
        if expected:
            assert confirmed[0]["p2"]["timestamp"] - confirmed[0]["p1"]["timestamp"] == (
                gap * 86400
            )


def test_rsi_line_of_sight_blocks_a_divergence_with_a_deep_rsi_dip() -> None:
    d = divergence_detector()
    rsis = list(BASE_RSI)
    rsis[14] = 20.0  # RSI dips below the straight line from p1 (25) to p2 (30) between the pivots
    points = make_points(BASE_LOWS + [85, 86, 87, 88], rsis + [30, 33, 36, 38])
    assert not d._has_rsi_line_of_sight(points, P1, P2)
    assert d.detect_for_ticker(0, points=points) == []
    clean = regular_series(3)
    assert d._has_rsi_line_of_sight(clean, P1, P2)


def test_line_of_sight_tolerance_boundary() -> None:
    d = divergence_detector()
    # straight RSI line from 25 to 35 over 5 bars; the middle bar sits 0.25 below the line
    points = make_points([1] * 6, [25, 27, 28.75, 31, 33, 35])
    assert d._check_rsi_line_of_sight(points, 0, 5, tolerance=0.25)
    assert not d._check_rsi_line_of_sight(points, 0, 5, tolerance=0.2)
    assert d._check_rsi_line_of_sight(points, 0, 1, tolerance=0.0)  # adjacent bars: no bars between


def test_grade_is_oversold_at_rsi_30_inclusive() -> None:
    d = divergence_detector()
    points = make_points([10, 9, 8, 9, 10], [31, 29.9, 30.0, 35.0, 40.0])
    assert d._build_confirmed_event(points, 0, 1, "regular", 2)["grade"] == "oversold"
    assert d._build_confirmed_event(points, 0, 2, "regular", 2)["grade"] == "oversold"
    points = make_points([10, 9, 10, 11], [31, 30.1, 35.0, 40.0])
    assert d._build_confirmed_event(points, 0, 1, "regular", 2)["grade"] == "neutral"
    assert d._build_aggressive_event(points, 0, 1, "regular", 0)["grade"] == "neutral"


def test_invalidation_is_strictly_below_the_level_and_not_before_the_signal() -> None:
    d = divergence_detector()
    base = regular_series(1)  # aggressive event, invalidation level = p2.close = 86
    event = only(d.detect_for_ticker(0, points=base), AGGRESSIVE)
    level = event["invalidation_level"]
    assert level == 86.0
    # p2's own low (85) is below the level but before the signal; the signal bar closes at 87
    assert not d._is_event_invalidated(base, event)

    def after(low: float):
        return make_points([p.low for p in base] + [low], [p.rsi for p in base] + [40.0])

    assert d._is_event_invalidated(after(level - 0.01), event)
    assert not d._is_event_invalidated(after(level), event)  # equal is not below
    # events without a level or stamp, or of an unknown strategy, are never invalidated
    assert not d._is_event_invalidated(after(1.0), {**event, "invalidation_level": None})
    assert not d._is_event_invalidated(after(1.0), {**event, "signal_timestamp": None})
    assert not d._is_event_invalidated(after(1.0), {**event, "strategy_type": "OTHER"})


def test_confirmed_regular_event_is_invalidated_by_bars_that_stay_below_p1_low() -> None:
    # Characterization of API_CONTRACT "confirmed: invalidation_level = p1.low" (#72). For a
    # REGULAR divergence p2.low < p1.low, so the level can be above the price from the start.
    d = divergence_detector()
    points = regular_series(3)
    event = only(d.detect_for_ticker(0, points=points), CONFIRMED)
    assert event["invalidation_level"] == 90.0
    # The signal bar itself closes at 89, below p1.low: never listed as valid.
    assert d._is_event_invalidated(points, event)
    # With a signal bar that closes above the level, the next bar (low 89) invalidates it.
    recovered = [*points[:-1], replace(points[-1], close=91.0)]
    assert not d._is_event_invalidated(recovered, event)
    next_bar = replace(points[-1], date=date.fromordinal(points[-1].date.toordinal() + 1), low=89.0)
    assert d._is_event_invalidated([*recovered, next_bar], event)


@pytest.mark.parametrize("strategy", [CONFIRMED, AGGRESSIVE, EMERGING])
def test_signal_bar_counts_by_its_close_not_its_low(strategy: str) -> None:
    d = divergence_detector()
    points = regular_series(3)
    event = {
        "strategy_type": strategy,
        "invalidation_level": 90.0,
        "signal_timestamp": ts(points[-1].date),
    }

    def signal_bar(low: float, close: float):
        return [*points[:-1], replace(points[-1], low=low, close=close)]

    assert d._is_event_invalidated(signal_bar(88.0, 89.99), event)
    assert not d._is_event_invalidated(signal_bar(88.0, 90.0), event)  # equal is not below
    assert not d._is_event_invalidated(signal_bar(1.0, 95.0), event)  # a wick on the signal bar


def test_events_sort_by_stamp_then_strategy_priority() -> None:
    d = divergence_detector()
    assert [d._strategy_priority(s) for s in (AGGRESSIVE, CONFIRMED, EMERGING, "x")] == [0, 1, 2, 2]


def test_short_and_empty_series_give_no_events() -> None:
    d = divergence_detector()
    assert d.detect_for_ticker(0, points=[]) == []
    assert d.detect_for_ticker(0, points=make_points([5, 4, 3], [30, 29, 28])) == []
    assert d._find_pivot_candidates(make_points([5, 4, 3, 2, 1], [1] * 5)) == []  # < left + 1 bars


def test_pivot_needs_a_strictly_lower_low_than_each_of_the_five_before() -> None:
    d = divergence_detector()
    flat = make_points([10, 10, 10, 10, 10, 9], [50] * 6)
    assert d._find_pivot_candidates(flat) == [(5, 0)]
    tie = make_points([10, 10, 10, 10, 10, 10, 9, 10], [50] * 8)
    assert [i for i, _ in d._find_pivot_candidates(tie)] == [6]
    equal_to_previous = make_points([10, 10, 10, 10, 10, 10], [50] * 6)
    assert d._find_pivot_candidates(equal_to_previous) == []


def test_right_count_stops_at_the_first_low_that_is_not_higher() -> None:
    d = divergence_detector()
    points = make_points([9, 9.5, 9.6, 9.7, 9.8, 5, 6, 7, 5, 8, 9], [50] * 11)
    assert (5, 2) in d._find_pivot_candidates(points)  # 6, 7 above 5, then 5 stops the run (not >)


def test_custom_config_changes_the_buckets() -> None:
    config = DivergenceConfig(
        pivot_left_window=6, confirmed_right_min=3, confirmed_right_max=4,
        aggressive_right_min=0, aggressive_right_max=2,
    )  # fmt: skip
    d = divergence_detector(config)
    historical, aggressive, confirmed = d._classify_pivots([(10, 2), (11, 3), (12, 6), (13, 5)])
    assert (historical, aggressive, confirmed) == ([12], [(10, 2)], [(11, 3)])
    # right count 5 is below pivot_left_window=6 but outside both ranges: it lands nowhere
    assert 13 not in historical and (13, 5) not in aggressive + confirmed


# ------------------------------------------------------- known findings (strict xfail)


def test_signal_is_stamped_at_its_confirming_bar() -> None:
    points = regular_series(3)
    event = divergence_detector().detect_for_ticker(0, points=points)[0]
    confirming_bar = P2 + event["confirmation_degree"]
    assert event["trough_timestamp"] == day_ts(P2)
    assert event["signal_timestamp"] == ts(points[confirming_bar].date)
    assert event["confirmation_timestamp"] == ts(points[confirming_bar].date)


def test_confirmed_signal_reproduces_on_the_series_cut_at_its_stamp() -> None:
    points = regular_series(3)
    d = divergence_detector()
    event = d.detect_for_ticker(0, points=points)[0]
    cut = [p for p in points if ts(p.date) <= event["signal_timestamp"]]
    replay = d.detect_for_ticker(0, points=cut)
    assert any(
        e["strategy_type"] == CONFIRMED and e["p2"]["timestamp"] == event["p2"]["timestamp"]
        for e in replay
    )


def test_default_config_bucket_ordering() -> None:
    c = DivergenceConfig()
    assert (
        c.aggressive_right_min
        <= c.aggressive_right_max
        < c.confirmed_right_min
        <= c.confirmed_right_max
        < c.pivot_left_window
    )


def test_every_confirmed_right_count_reaches_the_confirmed_bucket() -> None:
    d = divergence_detector()
    c = d.config
    for right_count in range(c.confirmed_right_min, c.confirmed_right_max + 1):
        _, _, confirmed = d._classify_pivots([(10, right_count)])
        assert confirmed == [(10, right_count)], right_count


def test_emerging_degree_of_a_historical_pivot_is_its_real_right_count() -> None:
    d = divergence_detector()
    points = regular_series(11)  # p2 now has 11 higher lows after it: a historical pivot
    assert (P2, 11) in d._find_pivot_candidates(points)
    events = d.detect_for_ticker(0, points=points)
    emerging = [
        e for e in events if e["strategy_type"] == EMERGING and e["p2"]["timestamp"] == day_ts(P2)
    ]
    assert emerging, "expected the historical p2 to be reported as an emerging event"
    assert all(e["confirmation_degree"] == 11 for e in emerging)
