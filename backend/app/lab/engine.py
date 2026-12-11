"""Pure portfolio simulation over graded signals (#153). No database.

Each matched signal is one candidate trade: entry at the signal-bar close (the grader's entry),
exit at the close of bar ``exit_bar`` after it with ``return_pct`` (net of the grading fee).
Capital is split into ``max_positions`` equal slots: a trade takes ``equity / max_positions``
at entry, where equity counts open trades at cost, and pays back ``slot * (1 + return / 100)``
at exit (never below 0; such capped short losses are counted). Trades are taken in date order;
same-day ties go by a ranking known at fire time: ``liquidity_tier`` (high first), then a seeded
hash of the event id, so no ticker is always preferred (#272). A trade is skipped when every
slot is busy, or when ``one_per_ticker`` and that ticker is held.

Equity is realised: it moves only on exit dates and open trades stay at cost, so the drawdown
is a floor of the intra-trade drawdown, not the full mark-to-market figure.
"""

from __future__ import annotations

import hashlib
import math
import statistics
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date

START_EQUITY = 100.0


@dataclass(frozen=True)
class Candidate:
    event_id: int
    symbol: str
    rule_index: int
    detector_id: str
    sub_type: str
    direction: str
    entry_date: date
    exit_date: date
    exit_bar: int
    return_pct: float
    liquidity_tier: str | None = None


_TIER_RANK = {"high": 0, "mid": 1, "low": 2}


def tie_break_key(c: Candidate, seed: int) -> tuple[date, int, str]:
    """Entry date, then liquidity tier (high first), then a seeded hash of the event id."""
    h = hashlib.sha256(f"{seed}:{c.event_id}".encode()).hexdigest()
    return (c.entry_date, _TIER_RANK.get(c.liquidity_tier or "", 3), h)


@dataclass
class _Open:
    trade: Candidate
    slot: float


@dataclass
class SimulationResult:
    taken: list[Candidate] = field(default_factory=list)
    skipped_capacity: int = 0
    skipped_same_ticker: int = 0
    skipped_capacity_by_rule: dict[int, int] = field(default_factory=dict)
    capped_trades: int = 0  # taken trades whose loss exceeded the slot (shorts), paid back 0
    equity: list[tuple[date, float, float]] = field(default_factory=list)  # date, equity, dd %
    final_equity: float = START_EQUITY
    max_drawdown_pct: float = 0.0


def simulate(
    candidates: Sequence[Candidate],
    *,
    max_positions: int,
    one_per_ticker: bool = True,
    seed: int = 0,
) -> SimulationResult:
    if max_positions < 1:
        raise ValueError("max_positions must be >= 1")
    order = sorted(candidates, key=lambda c: tie_break_key(c, seed))
    res = SimulationResult()
    cash = START_EQUITY
    open_: list[_Open] = []
    peak = START_EQUITY

    def close_until(day: date | None) -> None:
        nonlocal cash, open_, peak
        due = sorted(
            (o for o in open_ if day is None or o.trade.exit_date <= day),
            key=lambda o: (o.trade.exit_date, o.trade.symbol, o.trade.event_id),
        )
        for o in due:
            open_.remove(o)
            if o.trade.return_pct < -100.0:
                res.capped_trades += 1
            cash += max(0.0, o.slot * (1.0 + o.trade.return_pct / 100.0))
            eq = cash + sum(x.slot for x in open_)
            peak = max(peak, eq)
            dd = (eq / peak - 1.0) * 100.0
            res.max_drawdown_pct = min(res.max_drawdown_pct, dd)
            d = o.trade.exit_date
            if res.equity and res.equity[-1][0] == d:
                res.equity[-1] = (d, eq, dd)
            else:
                res.equity.append((d, eq, dd))

    for c in order:
        close_until(c.entry_date)  # exits on the entry date free their slot first
        if len(open_) >= max_positions:
            res.skipped_capacity += 1
            k = c.rule_index
            res.skipped_capacity_by_rule[k] = res.skipped_capacity_by_rule.get(k, 0) + 1
            continue
        if one_per_ticker and any(o.trade.symbol == c.symbol for o in open_):
            res.skipped_same_ticker += 1
            continue
        equity = cash + sum(o.slot for o in open_)
        slot = equity / max_positions
        cash -= slot
        open_.append(_Open(c, slot))
        res.taken.append(c)
    close_until(None)
    res.final_equity = cash
    return res


def trade_stats(
    returns: Sequence[float], hold_bars: Sequence[int]
) -> dict[str, float | int | None]:
    """Per-trade statistics on net returns in percent."""
    n = len(returns)
    if n == 0:
        return {
            "n": 0,
            "win_rate": None,
            "avg_return_pct": None,
            "median_return_pct": None,
            "profit_factor": None,
            "avg_hold_bars": None,
        }
    gains = sum(r for r in returns if r > 0)
    losses = -sum(r for r in returns if r < 0)
    return {
        "n": n,
        "win_rate": sum(1 for r in returns if r > 0) / n,
        "avg_return_pct": sum(returns) / n,
        "median_return_pct": statistics.median(returns),
        "profit_factor": gains / losses if losses > 0 else None,
        "avg_hold_bars": sum(hold_bars) / n if hold_bars else None,
    }


def monthly_returns(
    equity: Sequence[tuple[date, float, float]], exits: Sequence[date], start: date | None
) -> list[dict[str, float | int]]:
    """Month-by-month realised return from the equity curve, every month from start to end."""
    if not equity:
        return []
    first = start or equity[0][0]
    month_end: dict[tuple[int, int], float] = {}
    for d, eq, _ in equity:
        month_end[(d.year, d.month)] = eq
    exit_count: dict[tuple[int, int], int] = defaultdict(int)
    for d in exits:
        exit_count[(d.year, d.month)] += 1
    out: list[dict[str, float | int]] = []
    y, m = first.year, first.month
    last = (equity[-1][0].year, equity[-1][0].month)
    prev = START_EQUITY
    while (y, m) <= last:
        eq = month_end.get((y, m), prev)
        out.append(
            {
                "year": y,
                "month": m,
                "return_pct": (eq / prev - 1.0) * 100.0,
                "trades": exit_count[(y, m)],
            }
        )
        prev = eq
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def cagr_pct(final_equity: float, first: date, last: date) -> float | None:
    """Annualised growth; None under 90 days, where it means little."""
    days = (last - first).days
    if days < 90:
        return None
    if final_equity <= 0:
        return -100.0
    return (math.pow(final_equity / START_EQUITY, 365.25 / days) - 1.0) * 100.0
