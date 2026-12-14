"""Within-date diagnostics for the confluence walk-forward (#221).

Pooled deciles mix period effects into a ranking: heavily tied scores are cut in date order.
Everything here compares tickers only with other tickers of the same ``eval_date``, by
demeaning excess returns per date (a date fixed effect). CIs are cluster bootstraps that
re-demean inside every resample. Read-only: it only looks at already scored observations.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from datetime import date
from typing import Any, Protocol

import numpy as np
import pandas as pd

from app.signals.stats import LOW_SAMPLE_THRESHOLD, group_rng

DISCRETE_COMPONENTS: tuple[str, ...] = ("edge", "agreement", "freshness")
PASS_RULE = (
    "The within-date edge=1 minus edge=0 CI must be above 0. Agreement and freshness only get "
    "weight if their distinct-value groups rise within date; otherwise the score becomes an "
    "edge gate plus agreement count."
)


class Observation(Protocol):
    @property
    def eval_date(self) -> date: ...
    @property
    def symbol(self) -> str: ...
    @property
    def score(self) -> float: ...
    @property
    def components(self) -> dict[str, float]: ...
    @property
    def excess_pct(self) -> float: ...


def _codes(keys: Sequence[object]) -> np.ndarray:
    seen: dict[object, int] = {}
    return np.asarray([seen.setdefault(k, len(seen)) for k in keys], dtype=np.int64)


def _symbol_week(o: Observation) -> object:
    iso = o.eval_date.isocalendar()
    return (o.symbol, iso[0], iso[1])


def _month(o: Observation) -> object:
    return (o.eval_date.year, o.eval_date.month)


def _varying_dates(
    obs: Sequence[Observation], values: np.ndarray
) -> tuple[list[Observation], np.ndarray, int]:
    """Keep dates where ``values`` differ; other dates carry no cross-sectional information."""
    if not obs:
        return [], values, 0
    by_date = pd.Series(values).groupby(_codes([o.eval_date for o in obs]))
    keep = (by_date.transform("max") > by_date.transform("min")).to_numpy()
    dropped = len({o.eval_date for o, k in zip(obs, keep, strict=True) if not k})
    return [o for o, k in zip(obs, keep, strict=True) if k], values[keep], dropped


def _bootstrap_ci(
    statistic: Callable[[np.ndarray], np.ndarray],
    clusters: np.ndarray,
    *,
    n_bootstrap: int,
    rng: np.random.Generator,
) -> list[tuple[float | None, float | None]]:
    """95% CI of each element of ``statistic(row_weights)`` over resampled clusters."""
    width = len(statistic(np.ones(len(clusters))))
    n_clusters = int(clusters.max()) + 1 if len(clusters) else 0
    if n_clusters < 2 or n_bootstrap < 1:
        return [(None, None)] * width
    draws = np.empty((n_bootstrap, width))
    for b in range(n_bootstrap):
        picked = rng.integers(0, n_clusters, size=n_clusters)
        draws[b] = statistic(np.bincount(picked, minlength=n_clusters)[clusters].astype(float))
    out: list[tuple[float | None, float | None]] = []
    for col in draws.T:
        finite = col[np.isfinite(col)]
        if len(finite) == 0:
            out.append((None, None))
            continue
        lo, hi = np.percentile(finite, [2.5, 97.5])
        out.append((round(float(lo), 4), round(float(hi), 4)))
    return out


def _weighted_mean_by(codes: np.ndarray, values: np.ndarray, w: np.ndarray, n: int) -> np.ndarray:
    total = np.bincount(codes, weights=w, minlength=n)
    sums = np.bincount(codes, weights=w * values, minlength=n)
    return np.divide(sums, total, out=np.full(n, np.nan), where=total > 0)


def _rounded(x: float) -> float | None:
    return round(float(x), 4) if math.isfinite(x) else None


def _within_slope(x: np.ndarray, y: np.ndarray, dates: np.ndarray) -> Callable[..., np.ndarray]:
    """Date-fixed-effect slope of ``y`` on ``x``.

    For a 0/1 ``x`` this is the average of the per-date (mean_1 - mean_0) differences,
    weighted by n1*n0/(n1+n0).
    """
    n = int(dates.max()) + 1 if len(dates) else 0

    def statistic(w: np.ndarray) -> np.ndarray:
        xc = x - _weighted_mean_by(dates, x, w, n)[dates]
        yc = y - _weighted_mean_by(dates, y, w, n)[dates]
        used = w > 0
        denom = float(np.sum(w[used] * xc[used] * xc[used]))
        if denom <= 1e-12:
            return np.asarray([np.nan])
        return np.asarray([float(np.sum(w[used] * xc[used] * yc[used])) / denom])

    return statistic


def _group_means(groups: np.ndarray, y: np.ndarray, dates: np.ndarray) -> Callable[..., np.ndarray]:
    """Mean date-demeaned ``y`` per group, followed by last-minus-first group."""
    n_dates = int(dates.max()) + 1 if len(dates) else 0
    n_groups = int(groups.max()) + 1 if len(groups) else 0

    def statistic(w: np.ndarray) -> np.ndarray:
        means = _weighted_mean_by(dates, y, w, n_dates)
        demeaned = np.where(w > 0, y - means[dates], 0.0)
        out = _weighted_mean_by(groups, demeaned, w, n_groups)
        spread = out[-1] - out[0] if n_groups >= 2 else np.nan
        return np.append(out, spread)

    return statistic


def _grouped_table(
    obs: Sequence[Observation],
    values: np.ndarray,
    groups: np.ndarray,
    *,
    label: str,
    seed: int,
    horizon: int,
    n_bootstrap: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """One row per group id (ascending) plus the top-minus-bottom spread."""
    if not obs:
        return [], {"top_minus_bottom_pct": None, "ci_low": None, "ci_high": None}
    ids, codes = np.unique(groups, return_inverse=True)
    y = np.asarray([o.excess_pct for o in obs], dtype=np.float64)
    dates = _codes([o.eval_date for o in obs])
    statistic = _group_means(codes, y, dates)
    point = statistic(np.ones(len(obs)))
    cis = _bootstrap_ci(
        statistic,
        _codes([_symbol_week(o) for o in obs]),
        n_bootstrap=n_bootstrap,
        rng=group_rng(seed, "confluence", "walkforward", f"within:{label}", horizon),
    )
    rows: list[dict[str, Any]] = []
    for g, group_id in enumerate(ids):
        mask = codes == g
        rows.append(
            {
                "group": int(group_id),
                "n": int(mask.sum()),
                "n_dates": int(len(np.unique(dates[mask]))),
                "value_min": round(float(values[mask].min()), 4),
                "value_max": round(float(values[mask].max()), 4),
                "mean_excess_pct": round(float(y[mask].mean()), 4),
                "mean_demeaned_excess_pct": _rounded(point[g]),
                "ci_low": cis[g][0],
                "ci_high": cis[g][1],
            }
        )
    spread = {
        "top_minus_bottom_pct": _rounded(point[-1]),
        "ci_low": cis[-1][0],
        "ci_high": cis[-1][1],
    }
    return rows, spread


def _steps(rows: Sequence[dict[str, Any]]) -> tuple[int, int]:
    means = [r["mean_demeaned_excess_pct"] for r in rows]
    return sum(b > a for a, b in zip(means, means[1:], strict=False)), max(0, len(means) - 1)


def within_date_deciles(
    obs: Sequence[Observation],
    *,
    n_deciles: int,
    label: str,
    seed: int,
    horizon: int,
    n_bootstrap: int,
) -> dict[str, Any]:
    """Score deciles ranked inside each date; tied scores always share a bin."""
    scores = np.asarray([o.score for o in obs], dtype=np.float64)
    used, scores, dropped = _varying_dates(obs, scores)
    bins = np.array([], dtype=np.int64)
    if used:
        by_date = pd.Series(scores).groupby(_codes([o.eval_date for o in used]))
        pct = (by_date.rank(method="average") - 0.5) / by_date.transform("size")
        bins = np.clip(np.ceil(pct.to_numpy() * n_deciles), 1, n_deciles).astype(np.int64)
    rows, spread = _grouped_table(
        used, scores, bins, label=label, seed=seed, horizon=horizon, n_bootstrap=n_bootstrap
    )
    rising, total = _steps(rows)
    return {
        "n": len(used),
        "dates_used": len({o.eval_date for o in used}),
        "dates_without_variation": dropped,
        "bins": rows,
        "rising_steps": rising,
        "total_steps": total,
        "spread": spread,
    }


def _discrete_component(
    obs: Sequence[Observation], comp: str, *, seed: int, horizon: int, n_bootstrap: int
) -> dict[str, Any]:
    values = np.asarray([o.components[comp] for o in obs], dtype=np.float64)
    used, values, dropped = _varying_dates(obs, values)
    distinct, groups = np.unique(values, return_inverse=True)
    rows, _ = _grouped_table(
        used,
        values,
        groups,
        label=f"comp:{comp}",
        seed=seed,
        horizon=horizon,
        n_bootstrap=n_bootstrap,
    )
    for row in rows:
        row["value"] = round(float(distinct[row.pop("group")]), 4)
        row.pop("value_min")
        row.pop("value_max")
        row["low_sample"] = row["n"] < LOW_SAMPLE_THRESHOLD

    slope: float | None = None
    ci: tuple[float | None, float | None] = (None, None)
    if used:
        y = np.asarray([o.excess_pct for o in used], dtype=np.float64)
        statistic = _within_slope(values, y, _codes([o.eval_date for o in used]))
        slope = _rounded(statistic(np.ones(len(used)))[0])
        ci = _bootstrap_ci(
            statistic,
            _codes([_symbol_week(o) for o in used]),
            n_bootstrap=n_bootstrap,
            rng=group_rng(seed, "confluence", "walkforward", f"within:slope:{comp}", horizon),
        )[0]

    judged = [r for r in rows if not r["low_sample"]]
    rising, total = _steps(judged)
    return {
        "dates_used": len({o.eval_date for o in used}),
        "dates_without_variation": dropped,
        "groups": rows,
        "slope_pct_per_unit": slope,
        "slope_ci_low": ci[0],
        "slope_ci_high": ci[1],
        "rising_steps": rising,
        "total_steps": total,
        # None: fewer than two groups with enough rows, so the rule cannot be tested.
        "rises_within_date": None if total == 0 else rising == total,
    }


def _edge_contrast(
    obs: Sequence[Observation], *, seed: int, horizon: int, n_bootstrap: int
) -> dict[str, Any]:
    """Within-date excess of tickers with a proven edge signal (edge > 0) minus the rest."""
    flag = np.asarray([float(o.components["edge"] > 0.0) for o in obs], dtype=np.float64)
    used, flag, dropped = _varying_dates(obs, flag)
    out: dict[str, Any] = {
        "dates_used": len({o.eval_date for o in used}),
        "dates_without_both": dropped,
        "n_edge": int(flag.sum()) if used else 0,
        "n_no_edge": int(len(used) - flag.sum()) if used else 0,
        "diff_pct": None,
        "ci_low": None,
        "ci_high": None,
        "month_block_ci_low": None,
        "month_block_ci_high": None,
        "equal_date_weight_diff_pct": None,
        "ci_above_zero": False,
    }
    if not used:
        return out
    y = np.asarray([o.excess_pct for o in used], dtype=np.float64)
    dates = _codes([o.eval_date for o in used])
    statistic = _within_slope(flag, y, dates)
    unit = np.ones(len(used))
    out["diff_pct"] = _rounded(statistic(unit)[0])
    for prefix, key, stream in (
        ("", _symbol_week, "within:edge_diff"),
        ("month_block_", _month, "within:edge_diff:month"),
    ):
        lo, hi = _bootstrap_ci(
            statistic,
            _codes([key(o) for o in used]),
            n_bootstrap=n_bootstrap,
            rng=group_rng(seed, "confluence", "walkforward", stream, horizon),
        )[0]
        out[f"{prefix}ci_low"], out[f"{prefix}ci_high"] = lo, hi
    per_date = pd.DataFrame({"d": dates, "f": flag, "y": y}).groupby(["d", "f"])["y"].mean()
    wide = per_date.unstack("f")
    out["equal_date_weight_diff_pct"] = _rounded(float((wide[1.0] - wide[0.0]).mean()))
    out["ci_above_zero"] = out["ci_low"] is not None and out["ci_low"] > 0.0
    return out


def _distinct_counts(obs: Sequence[Observation], values: np.ndarray) -> dict[str, Any]:
    if not obs:
        return {
            "distinct_values": 0,
            "modal_share": 0.0,
            "dates": 0,
            "dates_all_tied": 0,
            "median_distinct_per_date": 0.0,
        }
    per_date = pd.Series(values).groupby(_codes([o.eval_date for o in obs])).nunique()
    _, counts = np.unique(values, return_counts=True)
    return {
        "distinct_values": int(len(counts)),
        "modal_share": round(float(counts.max()) / len(values), 4),
        "dates": int(len(per_date)),
        "dates_all_tied": int((per_date == 1).sum()),
        "median_distinct_per_date": float(per_date.median()),
    }


def _verdict(edge_ok: bool, rises: dict[str, bool | None]) -> str:
    if not edge_ok:
        return "Not passed: the within-date edge difference CI is not above 0. No weights."
    eligible = [c for c, ok in rises.items() if ok]
    if not eligible:
        return (
            "Edge passes; neither agreement nor freshness rises within date, so the score "
            "becomes an edge gate plus agreement count."
        )
    if len(eligible) == len(rises):
        return "Edge passes; agreement and freshness both rise within date and may get weight."
    other = next(c for c in rises if c not in eligible)
    return f"Edge passes; {eligible[0]} rises within date and may get weight, {other} does not."


def evaluate_within_date(
    obs: Sequence[Observation],
    *,
    components: Sequence[str],
    n_deciles: int,
    seed: int,
    horizon: int,
    n_bootstrap: int,
) -> dict[str, Any]:
    """All within-date diagnostics and the pass-rule verdict."""
    common: dict[str, Any] = {"seed": seed, "horizon": horizon, "n_bootstrap": n_bootstrap}
    distinct = {
        "score": _distinct_counts(obs, np.asarray([o.score for o in obs], dtype=np.float64))
    }
    for comp in components:
        distinct[comp] = _distinct_counts(
            obs, np.asarray([o.components[comp] for o in obs], dtype=np.float64)
        )
    edge = _edge_contrast(obs, **common)
    discrete = {c: _discrete_component(obs, c, **common) for c in DISCRETE_COMPONENTS}
    rises = {c: discrete[c]["rises_within_date"] for c in ("agreement", "freshness")}
    return {
        "distinct_values": distinct,
        "edge_difference": edge,
        "components": discrete,
        "score_deciles": within_date_deciles(obs, n_deciles=n_deciles, label="score", **common),
        "score_deciles_edge_only": within_date_deciles(
            [o for o in obs if o.components["edge"] > 0.0],
            n_deciles=n_deciles,
            label="score:edge_only",
            **common,
        ),
        "pass_rule": {
            "rule": PASS_RULE,
            "edge_ci_above_zero": edge["ci_above_zero"],
            "agreement_rises": rises["agreement"],
            "freshness_rises": rises["freshness"],
            "verdict": _verdict(edge["ci_above_zero"], rises),
        },
    }


def _num(value: float | None) -> str:
    return "—" if value is None else f"{value:+.2f}"


def _ci(lo: float | None, hi: float | None) -> str:
    return f"[{_num(lo)}, {_num(hi)}]"


def _yes_no(value: bool | None) -> str:
    return "not testable" if value is None else "yes" if value else "no"


def render_within_date_markdown(section: dict[str, Any]) -> list[str]:
    """Markdown lines of the within-date section."""
    rule = section["pass_rule"]
    edge = section["edge_difference"]
    lines = [
        "## Within-date analysis (decision view)",
        "",
        "Tickers are compared only with others on the same date (excess demeaned by date). "
        "CIs are 95% cluster bootstraps by (symbol, ISO week).",
        "",
        f"- **Pass rule:** {rule['rule']}",
        f"- **Edge difference CI above 0:** {_yes_no(rule['edge_ci_above_zero'])}",
        f"- **Agreement rises within date:** {_yes_no(rule['agreement_rises'])}",
        f"- **Freshness rises within date:** {_yes_no(rule['freshness_rises'])}",
        f"- **Verdict:** {rule['verdict']}",
        "",
        "### Edge: within-date edge=1 minus edge=0",
        "",
        f"- **Difference:** {_num(edge['diff_pct'])}% "
        f"{_ci(edge['ci_low'], edge['ci_high'])} on {edge['dates_used']} dates "
        f"({edge['n_edge']} edge=1 rows, {edge['n_no_edge']} edge=0 rows; "
        f"{edge['dates_without_both']} dates had only one side)",
        f"- **Equal weight per date:** {_num(edge['equal_date_weight_diff_pct'])}%",
        f"- **Sensitivity, resampling whole months:** "
        f"{_ci(edge['month_block_ci_low'], edge['month_block_ci_high'])} "
        "(not part of the rule; weekly steps with overlapping forward windows make the "
        "(symbol, week) CI optimistic)",
        "",
        "### Distinct values",
        "",
        "| Column | Distinct values | Modal share | Median per date | All-tied dates |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, d in section["distinct_values"].items():
        lines.append(
            f"| `{name}` | {d['distinct_values']} | {d['modal_share'] * 100:.1f}% | "
            f"{d['median_distinct_per_date']:g} | {d['dates_all_tied']}/{d['dates']} |"
        )
    for comp, c in section["components"].items():
        lines += [
            "",
            f"### `{comp}` by distinct value",
            "",
            f"- **Within-date slope:** {_num(c['slope_pct_per_unit'])}% per unit "
            f"{_ci(c['slope_ci_low'], c['slope_ci_high'])}; rising steps "
            f"{c['rising_steps']}/{c['total_steps']} (groups with fewer than "
            f"{LOW_SAMPLE_THRESHOLD} rows are marked * and not judged)",
            "",
            "| Value | n | Dates | Mean excess % | Demeaned % | 95% CI (demeaned) |",
            "|---:|---:|---:|---:|---:|:---:|",
        ]
        for g in c["groups"]:
            mark = "*" if g["low_sample"] else ""
            lines.append(
                f"| {g['value']:g}{mark} | {g['n']} | {g['n_dates']} | "
                f"{_num(g['mean_excess_pct'])} | {_num(g['mean_demeaned_excess_pct'])} | "
                f"{_ci(g['ci_low'], g['ci_high'])} |"
            )
    for key, title in (
        ("score_deciles", "Within-date score deciles"),
        ("score_deciles_edge_only", "Within-date score deciles, edge=1 rows only"),
    ):
        d = section[key]
        lines += [
            "",
            f"### {title}",
            "",
            f"- {d['n']} rows on {d['dates_used']} dates "
            f"({d['dates_without_variation']} dates without score variation left out); "
            f"rising steps {d['rising_steps']}/{d['total_steps']}; top-bottom "
            f"{_num(d['spread']['top_minus_bottom_pct'])}% "
            f"{_ci(d['spread']['ci_low'], d['spread']['ci_high'])}",
            "",
            "| Bin | n | Score | Mean excess % | Demeaned % | 95% CI (demeaned) |",
            "|---:|---:|:---:|---:|---:|:---:|",
        ]
        for b in d["bins"]:
            lines.append(
                f"| D{b['group']} | {b['n']} | {b['value_min']:.1f}–{b['value_max']:.1f} | "
                f"{_num(b['mean_excess_pct'])} | {_num(b['mean_demeaned_excess_pct'])} | "
                f"{_ci(b['ci_low'], b['ci_high'])} |"
            )
    lines.append("")
    return lines
