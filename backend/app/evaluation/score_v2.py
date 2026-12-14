"""Candidate confluence ``score_v2`` and its pass rule (#221), evaluated read-only.

Nothing here changes the live score. ``score_v2`` is, for tickers that pass the gate (an
``edge`` or ``unproven`` signal in the direction, and a liquidity tier at or above the
minimum)::

    100 * (0.60 * A + 0.25 * F + 0.15 * E)

A is ``min(agreeing detectors, 2) / 2``, F the freshness component, E 1 with any ``edge``
signal. All pass-rule CIs are within-date and resample whole calendar months. Only the two
score CIs gate; the terms are reported, never dropped or re-weighted. A date counts only with
at least ``MIN_DATE_ROWS`` eligible rows and 2 distinct scores.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Any

import numpy as np

from app.evaluation.within_date import (
    _ci,
    _cis,
    _grouped_table,
    _num,
    _varying_dates,
    date_codes,
    render_bin_table,
    within_date_deciles,
    within_slope,
)

SCORE_V2_WEIGHTS: dict[str, float] = {"agreement": 0.60, "freshness": 0.25, "edge": 0.15}
MIN_TIER_CHOICES: tuple[str, ...] = ("low", "mid", "high")
DEFAULT_MIN_TIER = "mid"
AGREEING_CAP = 2
MIN_DATE_ROWS = 10
FRESHNESS_BINS: tuple[str, ...] = ("0", "(0, 0.5]", "(0.5, 0.8]", "(0.8, 1]")
PASS_RULE = (
    "Within date, with month-block CIs: score_v2 top-minus-bottom decile CI above 0 and "
    "score_v2 slope CI above 0. The agreement and freshness slopes are report-only. Only dates "
    f"with at least {MIN_DATE_ROWS} eligible rows and 2 distinct scores count."
)
NOT_VALIDATED = (
    "Not passed: no score ships. Rank by agreement count, then freshness, labelled "
    "'ranking not validated'."
)


@dataclass(frozen=True)
class V2Row:
    """One gated observation with its three ``score_v2`` terms."""

    index_code: str
    eval_date: date
    symbol: str
    excess_pct: float
    components: dict[str, float]
    score: float = 0.0
    early_exit: bool = False


def gate(
    obs: Sequence[Any], *, min_tier: str, able_detectors: int
) -> tuple[list[V2Row], dict[str, int]]:
    """Apply the liquidity gate; the signal gate already holds for every scored row (#331).

    An ``unknown`` tier cannot show tradability, so it fails any minimum above ``low``.
    """
    allowed = set(MIN_TIER_CHOICES[MIN_TIER_CHOICES.index(min_tier) :])
    if min_tier == MIN_TIER_CHOICES[0]:
        allowed.add("unknown")
    rows: list[V2Row] = []
    excluded: dict[str, int] = {}
    for o in obs:
        if o.liquidity_tier not in allowed:
            excluded[o.liquidity_tier] = excluded.get(o.liquidity_tier, 0) + 1
            continue
        # agreement = max(0, same - opposite) / able: recover the agreeing detector count.
        agreeing = round(o.components["agreement"] * able_detectors)
        rows.append(
            V2Row(
                index_code=o.index_code,
                eval_date=o.eval_date,
                symbol=o.symbol,
                excess_pct=o.excess_pct,
                early_exit=o.early_exit,
                components={
                    "agreement": min(agreeing, AGREEING_CAP) / AGREEING_CAP,
                    "freshness": o.components["freshness"],
                    "edge": 1.0 if o.components["edge"] > 0.0 else 0.0,
                },
            )
        )
    return rows, excluded


def _scored(rows: Sequence[V2Row]) -> list[V2Row]:
    return [
        replace(
            r,
            score=round(100.0 * sum(w * r.components[c] for c, w in SCORE_V2_WEIGHTS.items()), 2),
        )
        for r in rows
    ]


def _usable_dates(rows: Sequence[V2Row]) -> tuple[list[V2Row], int]:
    """Rows on dates that can form within-date deciles, and the number of dates left out."""
    scores: dict[tuple[str, date], list[float]] = defaultdict(list)
    for r in rows:
        scores[(r.index_code, r.eval_date)].append(r.score)
    keep = {k for k, v in scores.items() if len(v) >= MIN_DATE_ROWS and len(set(v)) >= 2}
    return [r for r in rows if (r.index_code, r.eval_date) in keep], len(scores) - len(keep)


def _score_table(
    scored: Sequence[V2Row],
    *,
    label: str,
    n_deciles: int,
    seed: int,
    horizon: int,
    n_bootstrap: int,
) -> dict[str, Any]:
    """Within-date deciles and slope of the score."""
    common: dict[str, Any] = {"seed": seed, "horizon": horizon, "n_bootstrap": n_bootstrap}
    scores = np.asarray([r.score for r in scored], dtype=np.float64)
    deciles = within_date_deciles(scored, n_deciles=n_deciles, label=f"v2:{label}", **common)
    # Per 100 score points, so the number is readable next to the other slopes.
    slope = within_slope(scored, scores / 100.0, label=f"v2:{label}", **common)

    # Tie-robust check: each date's highest score against its lowest (not part of the rule).
    used, values, _ = _varying_dates(scored, scores)
    extremes: dict[str, Any] = {"n": 0, "slope_pct_per_unit": None}
    if used:
        codes = date_codes(used)
        lo = np.full(int(codes.max()) + 1, np.inf)
        hi = np.full(int(codes.max()) + 1, -np.inf)
        np.minimum.at(lo, codes, values)
        np.maximum.at(hi, codes, values)
        keep = (values == lo[codes]) | (values == hi[codes])
        extremes = within_slope(
            [r for r, k in zip(used, keep, strict=True) if k],
            (values == hi[codes])[keep].astype(np.float64),
            label=f"v2:{label}:extremes",
            **common,
        )
    spread = deciles["spread"]
    return {
        "weights": dict(SCORE_V2_WEIGHTS),
        "deciles": deciles,
        "slope": slope,
        "max_minus_min_score": extremes,
        "top_minus_bottom_above_zero": spread["ci_low"] is not None and spread["ci_low"] > 0.0,
        "slope_above_zero": slope["ci_above_zero"],
    }


def _term_tables(
    rows: Sequence[V2Row], *, label: str, seed: int, horizon: int, n_bootstrap: int
) -> dict[str, Any]:
    """Within-date slopes of the agreement and freshness terms, and the 4 freshness bins."""
    common: dict[str, Any] = {"seed": seed, "horizon": horizon, "n_bootstrap": n_bootstrap}
    out: dict[str, Any] = {}
    for term in ("agreement", "freshness"):
        values = np.asarray([r.components[term] for r in rows], dtype=np.float64)
        out[term] = within_slope(rows, values, label=f"v2:{label}:{term}", **common)

    values = np.asarray([r.components["freshness"] for r in rows], dtype=np.float64)
    used, values, _ = _varying_dates(rows, values)
    bins = np.searchsorted([0.0, 0.5, 0.8], values, side="left")
    table, _ = _grouped_table(used, values, bins, label=f"v2:{label}:freshness_bins", **common)
    for row in table:
        row["bin"] = FRESHNESS_BINS[row.pop("group")]
    out["freshness_bins"] = table
    return out


def evaluate_score_v2(
    obs: Sequence[Any],
    *,
    sensitivity_dates: set[date],
    sensitivity_step_bars: int,
    min_tier: str,
    able_detectors: int,
    n_deciles: int,
    seed: int,
    horizon: int,
    n_bootstrap: int,
) -> dict[str, Any]:
    """Evaluate the frozen candidate, apply the pass rule, and report non-overlapping steps."""
    common: dict[str, Any] = {"seed": seed, "horizon": horizon, "n_bootstrap": n_bootstrap}
    rows, excluded = gate(obs, min_tier=min_tier, able_detectors=able_detectors)
    used, dates_left_out = _usable_dates(_scored(rows))
    terms = _term_tables(used, label="main", **common)
    candidate = _score_table(used, label="candidate", n_deciles=n_deciles, **common)
    passed = candidate["top_minus_bottom_above_zero"] and candidate["slope_above_zero"]

    # Early exits dropped (dates re-filtered); does not gate.
    full, _ = _usable_dates([r for r in _scored(rows) if not r.early_exit])
    # Non-overlapping forward windows.
    sparse = [r for r in used if r.eval_date in sensitivity_dates]
    return {
        "min_liquidity_tier": min_tier,
        "eligible_observations": len(rows),
        "excluded_by_liquidity_tier": excluded,
        "dates_used": len({(r.index_code, r.eval_date) for r in used}),
        "dates_left_out": dates_left_out,
        "observations_used": len(used),
        "early_exits_used": sum(r.early_exit for r in used),
        "terms": terms,
        "candidate": candidate,
        "pass_rule": {
            "rule": PASS_RULE,
            "top_minus_bottom_above_zero": candidate["top_minus_bottom_above_zero"],
            "slope_above_zero": candidate["slope_above_zero"],
            "passed": passed,
            "verdict": ("Both score_v2 CIs are above 0." if passed else "Not passed.")
            + " Diagnostic view: only --holdout-check decides whether score_v2 ships.",
        },
        "sensitivity_without_early_exits": {
            "observations_used": len(full),
            # Same bootstrap stream as the candidate, so only the rows differ.
            "score": _score_table(full, label="candidate", n_deciles=n_deciles, **common),
        },
        "sensitivity_non_overlapping": {
            "step_bars": sensitivity_step_bars,
            "eligible_observations": len(sparse),
            "terms": _term_tables(sparse, label="sparse", **common),
            "score": _score_table(sparse, label="sparse", n_deciles=n_deciles, **common),
        },
    }


def _weights_str(weights: dict[str, float]) -> str:
    return ", ".join(f"{k}={v:g}" for k, v in weights.items())


def _yes(value: bool) -> str:
    return "yes" if value else "no"


def _render_score(title: str, table: dict[str, Any]) -> list[str]:
    d, slope, extremes = table["deciles"], table["slope"], table["max_minus_min_score"]
    spread = d["spread"]
    compared = (
        f" (D{spread['top_bin']}, n={spread['top_n']}, minus D{spread['bottom_bin']}, "
        f"n={spread['bottom_n']})"
        if "top_bin" in spread
        else ""
    )
    lines = [
        "",
        f"### {title}",
        "",
        f"- **Weights:** {_weights_str(table['weights'])}",
        f"- **Top minus bottom decile:** {_num(spread['top_minus_bottom_pct'])}%{compared}"
        + (f" {_cis(spread)}" if "week_ci_low" in spread else ""),
        f"- **Slope per 100 points:** {_num(slope['slope_pct_per_unit'])}% {_cis(slope)} "
        f"on {slope['dates_used']} dates in {slope['month_blocks']} month blocks",
    ]
    if extremes["n"]:
        lines.append(
            f"- **Highest minus lowest score per date (tie check, not in the rule):** "
            f"{_num(extremes['slope_pct_per_unit'])}% "
            f"{_ci(extremes['ci_low'], extremes['ci_high'])}"
        )
    return [*lines, "", *render_bin_table(d["bins"])]


def _render_terms(title: str, terms: dict[str, Any]) -> list[str]:
    lines = ["", f"### {title}", ""]
    for term in ("agreement", "freshness"):
        t = terms[term]
        lines.append(f"- **{term} slope:** {_num(t['slope_pct_per_unit'])}% per unit {_cis(t)}")
    lines += [
        "",
        "| Freshness bin | n | Mean excess % | Demeaned % | 95% CI (demeaned) |",
        "|:---:|---:|---:|---:|:---:|",
    ]
    for b in terms["freshness_bins"]:
        lines.append(
            f"| {b['bin']} | {b['n']} | {_num(b['mean_excess_pct'])} | "
            f"{_num(b['mean_demeaned_excess_pct'])} | {_ci(b['ci_low'], b['ci_high'])} |"
        )
    return lines


def render_score_v2_markdown(section: dict[str, Any]) -> list[str]:
    """Markdown lines of the ``score_v2`` decision view."""
    rule = section["pass_rule"]
    excluded = section["excluded_by_liquidity_tier"]
    excluded_str = ", ".join(f"{k}={v}" for k, v in sorted(excluded.items())) or "none"
    sens = section["sensitivity_non_overlapping"]
    full = section["sensitivity_without_early_exits"]
    lines = [
        "## Candidate score_v2 (decision view)",
        "",
        f"- **Pass rule:** {rule['rule']}",
        f"- **Verdict:** {rule['verdict']}",
        f"- **Checks:** top-bottom {_yes(rule['top_minus_bottom_above_zero'])}, score slope "
        f"{_yes(rule['slope_above_zero'])}",
        f"- **Gate:** edge or unproven signal, liquidity tier at least "
        f"`{section['min_liquidity_tier']}`; {section['eligible_observations']} rows eligible, "
        f"excluded by tier: {excluded_str}",
        f"- **Dates:** {section['dates_used']} used, {section['dates_left_out']} left out "
        f"(under {MIN_DATE_ROWS} rows or 2 distinct scores); "
        f"{section['observations_used']} rows used, "
        f"{section['early_exits_used']} of them early exits",
        *_render_terms("Terms (report only)", section["terms"]),
        *_render_score("score_v2 as specified", section["candidate"]),
    ]
    lines += [
        "",
        "## Sensitivity: early exits dropped (does not gate)",
        "",
        f"- {full['observations_used']} rows used",
        *_render_score("score_v2 (early exits dropped)", full["score"]),
        "",
        f"## Sensitivity: non-overlapping steps ({sens['step_bars']} bars, does not gate)",
        "",
        f"- {sens['eligible_observations']} eligible rows",
        *_render_terms("Terms (non-overlapping)", sens["terms"]),
        *_render_score("score_v2 (non-overlapping)", sens["score"]),
        "",
    ]
    return lines
