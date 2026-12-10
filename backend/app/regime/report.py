"""Pure parts of the regime validation report (#144, Mirabel's review of #243).

Signals on the same date share one market-wide state, so they are strongly correlated across
symbols. The per-cell confidence interval therefore resamples whole confirmed-regime
*episodes* (one run of the same confirmed state), not symbols or weeks, and the report prints
the number of distinct episodes behind each cell.

The decision rule is pre-registered (Mirabel, #243): a regime separates the outcomes of a
detector strategy only if the 20-bar baseline-excess interval excludes 0 with the same sign in
both halves (``SPLIT``: up to 2023-12-31, and 2024-01-01 onward), with at least
``MIN_EPISODES`` episodes in each half and ``MIN_N`` closed signals in each half, at a
significance level corrected for the number of cells (Bonferroni). Stricter than "3 episodes
in total": a half with one or two episodes has no real resampling variability. Nothing in the
rule is tuned on the output; a change ships as a new ``regime_version`` on a fresh split.
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np

SPLIT = date(2024, 1, 1)  # second half starts here
MIN_N = 30
MIN_EPISODES = 3
ALPHA = 0.05
BOOTSTRAP_SAMPLES = 5000
BOOTSTRAP_SEED = 42
ASOF_MAX_DAYS = 7  # a signal date maps to the latest tagged day at most this far back


@dataclass(frozen=True)
class SignalExcess:
    """One closed signal: its net return minus the paired random-entry baseline (percent)."""

    signal_date: date
    detector_id: str
    strategy: str
    excess_pct: float


def episodes(dates: Sequence[date], states: Sequence[str | None]) -> list[tuple[date, str, int]]:
    """Tagged days as ``(date, state, episode_id)``; the id grows when the state changes."""
    out: list[tuple[date, str, int]] = []
    current: str | None = None
    ep = -1
    for d, s in zip(dates, states):
        if s is None:
            continue
        if s != current:
            ep += 1
            current = s
        out.append((d, s, ep))
    return out


def tag_signals(
    tagged: Sequence[tuple[date, str, int]], signals: Sequence[SignalExcess]
) -> list[tuple[SignalExcess, str, int]]:
    """Attach the regime and episode in force on each signal date (latest tagged day <= it)."""
    days = [t[0] for t in tagged]
    out: list[tuple[SignalExcess, str, int]] = []
    for sig in signals:
        k = bisect.bisect_right(days, sig.signal_date) - 1
        if k < 0 or (sig.signal_date - days[k]).days > ASOF_MAX_DAYS:
            continue
        out.append((sig, tagged[k][1], tagged[k][2]))
    return out


def episode_bootstrap(
    values: Sequence[float],
    clusters: Sequence[int],
    alpha: float,
    rng: np.random.Generator,
    n_boot: int = BOOTSTRAP_SAMPLES,
) -> tuple[float, float, float, int]:
    """Mean, ``1 - alpha`` percentile interval (resampling clusters) and the cluster count."""
    vals = np.asarray(values, dtype=float)
    ids = np.unique(np.asarray(clusters))
    idx_of = {int(c): i for i, c in enumerate(ids)}
    pos = np.fromiter((idx_of[int(c)] for c in clusters), dtype=np.int64, count=len(vals))
    sums = np.bincount(pos, weights=vals, minlength=len(ids))
    counts = np.bincount(pos, minlength=len(ids)).astype(float)
    mean = float(vals.mean())
    k = len(ids)
    draw = rng.integers(0, k, size=(n_boot, k))
    stat = sums[draw].sum(axis=1) / counts[draw].sum(axis=1)
    lo, hi = np.quantile(stat, [alpha / 2.0, 1.0 - alpha / 2.0])
    return mean, float(lo), float(hi), k


def _half(
    rows: Sequence[tuple[SignalExcess, str, int]], alpha: float, rng: np.random.Generator
) -> dict[str, Any]:
    n = len(rows)
    n_ep = len({ep for _, _, ep in rows})
    base: dict[str, Any] = {
        "n": n,
        "episodes": n_ep,
        "excess_pct": None,
        "ci_low": None,
        "ci_high": None,
    }
    if n == 0:
        return base
    mean, lo, hi, _ = episode_bootstrap(
        [r.excess_pct for r, _, _ in rows], [ep for _, _, ep in rows], alpha, rng
    )
    base.update(excess_pct=mean, ci_low=lo, ci_high=hi)
    return base


def _excludes_zero_same_sign(a: dict[str, Any], b: dict[str, Any]) -> bool:
    if None in (a["ci_low"], a["ci_high"], b["ci_low"], b["ci_high"]):
        return False
    pos = a["ci_low"] > 0 and b["ci_low"] > 0
    neg = a["ci_high"] < 0 and b["ci_high"] < 0
    return bool(pos or neg)


def regime_cells(
    tagged: Sequence[tuple[date, str, int]], signals: Sequence[SignalExcess]
) -> dict[str, Any]:
    """Per (detector, strategy, regime) cell stats and the pre-registered verdict."""
    grouped: dict[tuple[str, str, str], list[tuple[SignalExcess, str, int]]] = defaultdict(list)
    for sig, state, ep in tag_signals(tagged, signals):
        grouped[(sig.detector_id, sig.strategy, state)].append((sig, state, ep))

    n_cells = len(grouped)
    alpha_corrected = ALPHA / n_cells if n_cells else ALPHA
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    cells: list[dict[str, Any]] = []
    for (detector_id, strategy, state), rows in sorted(grouped.items()):
        first = [r for r in rows if r[0].signal_date < SPLIT]
        second = [r for r in rows if r[0].signal_date >= SPLIT]
        halves = {
            "first": _half(first, alpha_corrected, rng),
            "second": _half(second, alpha_corrected, rng),
        }
        enough = all(h["n"] >= MIN_N and h["episodes"] >= MIN_EPISODES for h in halves.values())
        cells.append(
            {
                "detector_id": detector_id,
                "strategy": strategy,
                "regime": state,
                "n": len(rows),
                "episodes": len({ep for _, _, ep in rows}),
                "halves": halves,
                "enough_evidence": enough,
                "separates": enough and _excludes_zero_same_sign(halves["first"], halves["second"]),
            }
        )
    return {
        "rule": {
            "split": SPLIT.isoformat(),
            "alpha": ALPHA,
            "cells": n_cells,
            "alpha_corrected": alpha_corrected,
            "min_n_per_half": MIN_N,
            "min_episodes_per_half": MIN_EPISODES,
            "resampling": "confirmed-regime episodes",
        },
        "cells": cells,
        "separating_cells": [c for c in cells if c["separates"]],
        "verdict": "bucket_key_candidate" if any(c["separates"] for c in cells) else "badge_only",
    }
