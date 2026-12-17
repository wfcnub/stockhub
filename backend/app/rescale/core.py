"""Pure factor solving for the dividend rewrite (#372). No database, no network.

Yahoo's adjusted closes move every bar before an ex-date by ``f = 1 - dividend / raw close``
(the last unadjusted close before the ex-date). Two independent things must agree before a
stored bar is touched: that formula, and the ratio of fetched to stored closes.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import combinations
from math import prod

MAX_COMBINED = 4  # dividends that may share one step (no stored bar between their ex-dates)
MAX_STEP_BARS = 10  # max common bars between the step and a matching dividend's ex-date


@dataclass(frozen=True)
class Rescale:
    """Multiply every stored bar dated before ``step_date`` by ``factor``."""

    ex_date: date
    dividend: float
    factor: float
    step_date: date


@dataclass(frozen=True)
class Problem:
    reason: str  # disagree | split | no_dividend
    on_date: date  # the ex-date concerned, else the newest bar that does not fit
    detail: str


@dataclass(frozen=True)
class Plan:
    rescales: list[Rescale] = field(default_factory=list)  # newest ex-date first
    problem: Problem | None = None


def _bps(a: float, b: float) -> float:
    return abs(a / b - 1.0) * 10_000.0


def differs(
    stored: Mapping[date, float], fetched: Mapping[date, float], tolerance_bps: float
) -> bool:
    """True when any common bar moved by more than the price tolerance."""
    return any(
        _bps(fetched[d], stored[d]) > tolerance_bps
        for d in stored.keys() & fetched.keys()
        if stored[d] > 0 and fetched[d] > 0
    )


def dividend_factors(
    fetched: Mapping[date, float], dividends: Sequence[tuple[date, float]]
) -> dict[date, tuple[float, float]]:
    """``{ex_date: (dividend, factor)}`` from the adjusted series, newest dividend first.

    The fetched close of the last bar before an ex-date is already scaled by that dividend and
    by all newer ones, so ``raw = fetched / newer_factors + dividend``. An ex-date without an
    earlier fetched bar has no factor.
    """
    per_day: dict[date, float] = {}
    for ex_date, amount in dividends:
        per_day[ex_date] = per_day.get(ex_date, 0.0) + amount
    days = sorted(fetched)
    out: dict[date, tuple[float, float]] = {}
    newer = 1.0
    for ex_date in sorted(per_day, reverse=True):
        before = [d for d in days if d < ex_date]
        if not before:
            continue
        ex_close = fetched[before[-1]] / newer  # raw - dividend
        if ex_close <= 0:
            continue
        factor = ex_close / (ex_close + per_day[ex_date])
        out[ex_date] = (per_day[ex_date], factor)
        newer *= factor
    return out


def solve(
    stored: Mapping[date, float],
    fetched: Mapping[date, float],
    dividends: Sequence[tuple[date, float]],
    splits: Sequence[date] = (),
    *,
    overlap_tolerance_bps: float,
    factor_tolerance_bps: float,
    skip: Collection[date] = (),
) -> Plan:
    """Explain every change of the fetched/stored ratio with dividends, or change nothing.

    Walks the common bars from the newest to the oldest. The ratio starts at 1 (same scale).
    Each change of level must equal the factor of a dividend (or several) whose ex-date is after
    the older bar. Bars on or after an ex-date are therefore never part of its check (DPZ: a
    revision that already reached past the ex-date). ``skip`` lists ex-dates already handled.
    """
    common = sorted(
        (d for d in stored.keys() & fetched.keys() if stored[d] > 0 and fetched[d] > 0),
        reverse=True,
    )
    if not common:
        return Plan()
    factors = dividend_factors(fetched, dividends)
    unused = {d for d in factors if d not in set(skip)}
    rescales: list[Rescale] = []
    level = 1.0
    newer_bar = common[0] + timedelta(days=1)
    for idx, day in enumerate(common):
        ratio = fetched[day] / stored[day]
        if _bps(ratio, level) > overlap_tolerance_bps:
            change = ratio / level
            too_far = common[idx - MAX_STEP_BARS - 1] if idx > MAX_STEP_BARS else None
            candidates = sorted(
                (d for d in unused if d > day and (too_far is None or d <= too_far)),
                reverse=True,
            )
            match: tuple[date, ...] | None = None
            for size in range(1, min(len(candidates), MAX_COMBINED) + 1):
                match = next(
                    (
                        combo
                        for combo in combinations(candidates, size)
                        if _bps(change, prod(factors[d][1] for d in combo)) <= factor_tolerance_bps
                    ),
                    None,
                )
                if match:
                    break
            if not match:
                reason = "split" if any(s > day for s in splits) else "disagree"
                detail = f"price ratio changes by {change:.6f} at {day}; no dividend matches"
                return Plan(problem=Problem(reason, day, detail))
            for ex_date in match:
                amount, factor = factors[ex_date]
                rescales.append(Rescale(ex_date, amount, factor, newer_bar))
                unused.discard(ex_date)
            level = ratio
        newer_bar = day
    rescales.sort(key=lambda r: r.ex_date, reverse=True)
    return Plan(rescales=rescales)


def plan_daily(
    stored: Mapping[date, float],
    fetched: Mapping[date, float],
    dividends: Sequence[tuple[date, float]],
    splits: Sequence[date],
    *,
    today: date,
    logged: Collection[date],
    overlap_tolerance_bps: float,
    factor_tolerance_bps: float,
) -> Plan:
    """The plan for one sync: only the refetched window is compared (#372).

    Stricter than :func:`solve`: all window bars before the ex-date must be on one scale, so a
    step already inside the window is left to the repair command.
    """
    common = sorted(stored.keys() & fetched.keys())
    if not common or not differs(stored, fetched, overlap_tolerance_bps):
        return Plan()
    first = common[0]
    dividends = [(d, v) for d, v in dividends if d <= today]
    new = [d for d, _ in dividends if d > first and d not in logged]
    split_days = [d for d in splits if first < d <= today]
    if split_days:
        day = max(split_days)
        return Plan(problem=Problem("split", day, f"split on {day}; splits stay manual"))
    plan = solve(
        stored,
        fetched,
        dividends,
        overlap_tolerance_bps=overlap_tolerance_bps,
        factor_tolerance_bps=factor_tolerance_bps,
        skip={d for d, _ in dividends if d not in new},
    )
    if plan.problem is None:
        for item in plan.rescales:
            first_after = next((d for d in common if d >= item.ex_date), None)
            expected = first_after or common[-1] + timedelta(days=1)
            if item.step_date != expected:
                detail = f"window bars before {item.ex_date} are on two scales"
                return Plan(problem=Problem("disagree", item.ex_date, detail))
        return plan
    if new:
        return Plan(problem=Problem("disagree", max(new), plan.problem.detail))
    # No new dividend. One revised bar is an ordinary correction; a shared shift is reported.
    moved = [
        fetched[d] / stored[d]
        for d in common
        if _bps(fetched[d], stored[d]) > overlap_tolerance_bps
    ]
    if len(moved) >= 2 and all(_bps(r, moved[0]) <= overlap_tolerance_bps for r in moved):
        detail = f"{len(moved)} bars shifted by {moved[0]:.6f} without a new dividend"
        return Plan(problem=Problem("no_dividend", plan.problem.on_date, detail))
    return Plan()
