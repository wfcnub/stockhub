"""Pre-registered ``score_v2`` holdout check (#221, fixed before any score_v2 numbers).

The score_v2 terms were chosen on JCI >= 2024 data, so it is confirmed on an earlier period:
calibrate edge and decay strictly before the test period, test within date, and pass only
when both the top-minus-bottom decile and the slope month-block CIs are above 0. Everything
is frozen here. If the first split is too thin the second is used; if that is too thin as
well, the check counts as failed. Inactive tickers are always
included. Thinness depends only on sample counts, never on results, and a thin split's results
are not shown.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from typing import Any

from app.evaluation.score_v2 import (
    DEFAULT_MIN_TIER,
    NOT_VALIDATED,
    _render_score,
    _render_terms,
)

HOLDOUT_INDEX = "JCI"
# (calibration cutoff and test start, test end)
HOLDOUT_SPLITS: tuple[tuple[date, date], ...] = (
    (date(2021, 1, 1), date(2023, 12, 31)),
    (date(2019, 1, 1), date(2023, 12, 31)),
)
MIN_EDGE_STRATEGIES = 3
MIN_TEST_DATES = 60


def holdout_config(base: Any, start: date, end: date) -> Any:
    """``base`` (a ``ConfluenceWalkForwardConfig``) with the frozen spec for one split."""
    return replace(
        base,
        test_start=start,
        calibration_end=start,
        test_end=end,
        direction="bullish",
        horizon=20,
        step_bars=5,
        n_deciles=10,
        include_experimental=True,
        v2_min_tier=DEFAULT_MIN_TIER,
    )


def run_holdout_check(
    dataset: Any, base: Any, evaluate: Callable[[Any, Any], dict[str, Any]]
) -> dict[str, Any]:
    """Run the check: first split that is not thin decides."""
    splits: list[dict[str, Any]] = []
    decided: dict[str, Any] | None = None
    used: dict[str, Any] | None = None
    for start, end in HOLDOUT_SPLITS:
        report = evaluate(dataset, holdout_config(base, start, end))
        v2 = report["score_v2"]
        edge = report["summary"]["dev_edge_strategies_in_direction"]
        dates = v2["dates_used"]
        reasons = []
        if edge < MIN_EDGE_STRATEGIES:
            reasons.append(f"{edge} edge strategies (need {MIN_EDGE_STRATEGIES})")
        if dates < MIN_TEST_DATES:
            reasons.append(f"{dates} test dates (need {MIN_TEST_DATES})")
        split = {
            "calibration_before": start.isoformat(),
            "test_start": start.isoformat(),
            "test_end": end.isoformat(),
            "edge_strategies": edge,
            "sampled_test_dates": report["summary"]["eval_dates"],
            "test_dates": dates,
            "dates_left_out": v2["dates_left_out"],
            "eligible_observations": v2["eligible_observations"],
            "observations_used": v2["observations_used"],
            "inactive_tickers": report["summary"]["inactive_tickers_in_test_window"],
            "early_exits": v2["early_exits_used"],
            "too_thin": bool(reasons),
            "thin_reasons": reasons,
        }
        splits.append(split)
        if not reasons:
            used, decided = split, v2
            break

    passed = False
    if decided is not None:
        table = decided["candidate"]
        passed = table["top_minus_bottom_above_zero"] and table["slope_above_zero"]
    if passed:
        verdict = "PASSED: score_v2 may ship, labelled 'provisional'."
    elif decided is None:
        verdict = f"FAILED (every split too thin). {NOT_VALIDATED}"
    else:
        verdict = f"FAILED. {NOT_VALIDATED}"
    return {
        "check": "score_v2 pre-registered holdout (#221)",
        "data_source": dataset.data_source,
        "splits": splits,
        "split_used": used,
        "passed": passed,
        "verdict": verdict,
        "score_v2": None if decided is None else decided["candidate"],
        "terms": None if decided is None else decided["terms"],
        "sensitivity_without_early_exits": None
        if decided is None
        else decided["sensitivity_without_early_exits"],
    }


def format_holdout_markdown(result: dict[str, Any]) -> str:
    used = result["split_used"]
    split_str = (
        "none (every split too thin)"
        if used is None
        else f"calibrate < {used['calibration_before']}, "
        f"test {used['test_start']} to {used['test_end']}"
    )
    lines = [
        "# score_v2 pre-registered holdout check (#221)",
        "",
        f"- **Data source:** {result['data_source']}",
        f"- **Split used:** {split_str}",
        f"- **Verdict:** {result['verdict']}",
        "",
        "| Split | Edge strategies | Sampled dates | Test dates | Left out | Rows used | "
        "Early exits | Inactive tickers | Usable |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for s in result["splits"]:
        usable = "no: " + "; ".join(s["thin_reasons"]) if s["too_thin"] else "yes"
        lines.append(
            f"| < {s['calibration_before']} / {s['test_start']} to {s['test_end']} | "
            f"{s['edge_strategies']} | {s['sampled_test_dates']} | "
            f"{s['test_dates']} | {s['dates_left_out']} | {s['observations_used']} | "
            f"{s['early_exits']} | {s['inactive_tickers']} | {usable} |"
        )
    if result["score_v2"] is not None:
        lines += _render_score("score_v2 (frozen spec)", result["score_v2"])
        lines += _render_terms("Agreement and freshness (report only)", result["terms"])
        full = result["sensitivity_without_early_exits"]
        lines += _render_score(
            f"Early exits dropped, {full['observations_used']} rows (does not gate)", full["score"]
        )
    lines.append("")
    return "\n".join(lines)


def format_holdout_json(result: dict[str, Any]) -> str:
    return json.dumps(result, indent=2, sort_keys=False)
