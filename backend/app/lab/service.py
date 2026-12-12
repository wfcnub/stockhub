"""Load stored signals for a lab request and run the simulation (#153)."""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import Integer, func, literal, or_, select
from sqlalchemy.orm import Session

from app.detectors import get_detector
from app.lab.engine import (
    START_EQUITY,
    Candidate,
    cagr_pct,
    monthly_returns,
    simulate,
    trade_stats,
)
from app.macro.series import index_level_series_for
from app.markets import has_equity_benchmark
from app.models import DailyPrice, Index, MacroObservation, MacroSeries, Ticker
from app.models.signal import SignalEvent, SignalOutcome
from app.schemas.lab import LabAuditRequest

MAX_MATCHED = 50_000
MAX_TRADES_OUT = 2_000


class LabError(ValueError):
    """Bad request (unknown detector, bucket key, horizon, or too many signals)."""


class LabNotFoundError(LookupError):
    """Unknown detector or index."""


@dataclass(frozen=True)
class _Row:
    event_id: int
    ticker_id: int
    symbol: str
    rule_index: int
    detector_id: str
    sub_type: str
    direction: str
    signal_date: date
    status: str
    return_pct: float | None
    exit_bar: int | None
    liquidity_tier: str | None
    index_code: str | None
    equity_benchmark: bool = True  # False for a rates, credit or commodity ETF (#142)


def _rule_rows(db: Session, req: LabAuditRequest, k: int) -> tuple[str, list[_Row]]:
    rule = req.rules[k]
    try:
        det = get_detector(rule.detector_id, rule.version)
    except KeyError as exc:
        raise LabNotFoundError(f"Unknown detector: {rule.detector_id}") from exc
    if req.horizon not in det.grading_config.horizons:
        allowed = ", ".join(str(h) for h in det.grading_config.horizons)
        raise LabError(f"horizon {req.horizon} is not graded for {det.id}; use one of {allowed}")
    unknown = sorted(set(rule.bucket) - set(det.bucket_keys))
    if unknown:
        raise LabError(
            f"Unknown bucket key(s) for detector '{det.id}': {', '.join(unknown)}. "
            f"Allowed: {', '.join(det.bucket_keys)}"
        )
    # exit=horizon books the bar-H return, so the trade also exits at bar H. The stored
    # exit_bar of an invalidated outcome is the invalidation bar: using it here would free the
    # slot early on a return that is only known H bars later (look-ahead, #269).
    ret: Any  # a mapped column or a literal
    exit_bar: Any
    if req.exit == "invalidation":
        ret, exit_bar = SignalOutcome.exit_return_pct, SignalOutcome.exit_bar
    else:
        ret, exit_bar = SignalOutcome.net_return_pct, literal(req.horizon, Integer)
    stmt = (
        select(
            SignalEvent.id,
            SignalEvent.ticker_id,
            Ticker.symbol,
            SignalEvent.detector_id,
            SignalEvent.sub_type,
            SignalEvent.direction,
            SignalEvent.signal_date,
            SignalOutcome.status,
            ret.label("ret"),
            exit_bar.label("exit_bar"),
            SignalEvent.liquidity_tier,
            Index.code.label("index_code"),
            Ticker.exchange.label("ticker_exchange"),
            Ticker.asset_class.label("ticker_asset_class"),
        )
        .join(SignalOutcome, SignalOutcome.event_id == SignalEvent.id)
        .join(Ticker, Ticker.id == SignalEvent.ticker_id)
        .outerjoin(Index, Index.id == Ticker.index_id)
        .where(
            SignalEvent.detector_id == det.id,
            SignalEvent.detector_version == det.version,
            SignalOutcome.horizon_bars == req.horizon,
        )
    )
    if req.index_code:
        stmt = stmt.where(Index.code == req.index_code.strip().upper())
    if rule.sub_types:
        stmt = stmt.where(SignalEvent.sub_type.in_(rule.sub_types))
    if rule.direction:
        stmt = stmt.where(SignalEvent.direction == rule.direction)
    for key, values in rule.bucket.items():
        if values:
            stmt = stmt.where(or_(*(SignalEvent.bucket.contains({key: v}) for v in values)))
    if req.liquidity_tiers:
        stmt = stmt.where(SignalEvent.liquidity_tier.in_(req.liquidity_tiers))
    if req.mcap_tiers:
        stmt = stmt.where(SignalEvent.mcap_tier.in_(req.mcap_tiers))
    if req.start:
        stmt = stmt.where(SignalEvent.signal_date >= req.start)
    if req.end:
        stmt = stmt.where(SignalEvent.signal_date <= req.end)
    rows = [
        _Row(
            event_id=int(r.id),
            ticker_id=int(r.ticker_id),
            symbol=str(r.symbol),
            rule_index=k,
            detector_id=str(r.detector_id),
            sub_type=str(r.sub_type),
            direction=str(r.direction),
            signal_date=r.signal_date,
            status=str(r.status),
            return_pct=None if r.ret is None else float(r.ret),
            exit_bar=None if r.exit_bar is None else int(r.exit_bar),
            liquidity_tier=r.liquidity_tier,
            index_code=r.index_code,
            equity_benchmark=has_equity_benchmark(
                r.symbol, r.ticker_exchange, r.ticker_asset_class
            ),
        )
        for r in db.execute(stmt.limit(MAX_MATCHED + 1)).all()
    ]
    return det.version, rows


def _exit_dates(db: Session, rows: Sequence[_Row]) -> dict[int, date]:
    """Trading date ``exit_bar`` bars after each signal, from the ticker's stored bars."""
    if not rows:
        return {}
    tickers = sorted({r.ticker_id for r in rows})
    first = min(r.signal_date for r in rows)
    bars = (
        select(
            DailyPrice.ticker_id,
            DailyPrice.date,
            func.row_number()
            .over(partition_by=DailyPrice.ticker_id, order_by=DailyPrice.date)
            .label("rn"),
        )
        .where(DailyPrice.ticker_id.in_(tickers), DailyPrice.date >= first)
        .subquery()
    )
    dates: dict[int, list[date]] = {}
    index: dict[tuple[int, date], int] = {}
    for tid, d, rn in db.execute(select(bars.c.ticker_id, bars.c.date, bars.c.rn)).all():
        dates.setdefault(int(tid), []).append(d)
        index[(int(tid), d)] = int(rn) - 1
    out: dict[int, date] = {}
    for r in rows:
        pos = index.get((r.ticker_id, r.signal_date))
        series = dates.get(r.ticker_id, [])
        if pos is None or r.exit_bar is None or pos + r.exit_bar >= len(series):
            continue
        out[r.event_id] = series[pos + r.exit_bar]
    return out


def _benchmark(
    db: Session, code: str | None, first: date | None, last: date | None, points: Sequence[date]
) -> dict[str, Any] | None:
    """Buy-and-hold of the index from the first entry to the last exit, rebased to 100.

    A home index without a level series (LQ45) falls back to its exchange's broad index (#290).
    """
    exchange = (
        db.execute(select(Index.exchange).where(Index.code == code)).scalar_one_or_none()
        if code
        else None
    )
    series = index_level_series_for(code, exchange)
    if series is None or first is None or last is None:
        return None
    obs = db.execute(
        select(MacroObservation.date, MacroObservation.value)
        .join(MacroSeries, MacroSeries.id == MacroObservation.series_id)
        .where(
            MacroSeries.code == series,
            MacroObservation.date >= first - timedelta(days=14),
            MacroObservation.date <= last,
            MacroObservation.value.is_not(None),
            MacroObservation.value > 0,
        )
        .order_by(MacroObservation.date)
    ).all()
    dates = [d for d, _ in obs]
    levels = [float(v) for _, v in obs]

    def level(d: date) -> float | None:  # last close on or before d
        k = bisect_right(dates, d) - 1
        return levels[k] if k >= 0 else None

    start, end = level(first), level(last)
    if start is None or end is None:
        return None
    final = START_EQUITY * end / start
    return {
        "index_code": code,
        "series": series,
        "start": first.isoformat(),
        "end": last.isoformat(),
        "total_return_pct": round((final / START_EQUITY - 1.0) * 100.0, 4),
        "cagr_pct": _r(cagr_pct(final, first, last)),
        "equity": [
            {"date": d.isoformat(), "equity": round(START_EQUITY * lv / start, 4)}
            for d in points
            if (lv := level(d)) is not None
        ],
    }


def _benchmark_index(
    req: LabAuditRequest, taken: Sequence[Candidate], codes: dict[int, str | None]
) -> str | None:
    if req.index_code:
        return req.index_code.strip().upper()
    counts = Counter(codes.get(c.event_id) for c in taken)
    counts.pop(None, None)
    if not counts:
        return None
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0] or ""))[0][0]


def _r(x: float | None, nd: int = 4) -> float | None:
    return None if x is None else round(x, nd)


def _stats(c: Sequence[Candidate]) -> dict[str, Any]:
    s = trade_stats([x.return_pct for x in c], [x.exit_bar for x in c])
    return {k: (_r(v) if isinstance(v, float) else v) for k, v in s.items()}


SPLIT_DEV_END = date(2023, 12, 31)  # same dev/test split as the walk-forward audit (#187)
SPLIT_TEST_START = date(2024, 1, 1)


def run_audit(db: Session, req: LabAuditRequest) -> dict[str, Any]:
    out = _audit(db, req)
    if req.split:
        halves: dict[str, dict[str, Any] | None] = {"dev": None, "test": None}
        dev_end = min(req.end, SPLIT_DEV_END) if req.end else SPLIT_DEV_END
        if not req.start or req.start <= dev_end:
            halves["dev"] = _audit(db, req.model_copy(update={"end": dev_end}))
        test_start = max(req.start, SPLIT_TEST_START) if req.start else SPLIT_TEST_START
        if not req.end or req.end >= test_start:
            halves["test"] = _audit(db, req.model_copy(update={"start": test_start}))
        out["split"] = {
            "dev_end": SPLIT_DEV_END.isoformat(),
            "test_start": SPLIT_TEST_START.isoformat(),
            **halves,
        }
    return out


def _audit(db: Session, req: LabAuditRequest) -> dict[str, Any]:
    if req.start and req.end and req.start > req.end:
        raise LabError("start must be on or before end")
    if req.index_code:
        code = req.index_code.strip().upper()
        if db.execute(select(Index.id).where(Index.code == code)).first() is None:
            raise LabNotFoundError(f"Index '{req.index_code}' not found")
    seen: dict[int, _Row] = {}
    versions: list[str] = []
    matched_per_rule: list[int] = []
    for k in range(len(req.rules)):
        version, rows = _rule_rows(db, req, k)
        versions.append(version)
        matched_per_rule.append(len(rows))
        for r in rows:
            seen.setdefault(r.event_id, r)  # an event matched by two rules counts once
        if len(seen) > MAX_MATCHED:
            raise LabError(f"more than {MAX_MATCHED} signals match; narrow the rules or dates")
    rows = list(seen.values())
    # Pending = not yet resolved for this exit mode: ungraded, an invalidated signal whose bar H
    # has not printed yet (exit=horizon), or no stored bar on the exit date.
    resolved = [
        r
        for r in rows
        if r.status != "pending" and r.return_pct is not None and r.exit_bar is not None
    ]
    exits = _exit_dates(db, resolved)
    cands = [
        Candidate(
            event_id=r.event_id,
            symbol=r.symbol,
            rule_index=r.rule_index,
            detector_id=r.detector_id,
            sub_type=r.sub_type,
            direction=r.direction,
            entry_date=r.signal_date,
            exit_date=exits[r.event_id],
            exit_bar=int(r.exit_bar or 0),
            return_pct=float(r.return_pct or 0.0),
            liquidity_tier=r.liquidity_tier,
        )
        for r in resolved
        if r.event_id in exits
    ]
    sim = simulate(
        cands, max_positions=req.max_positions, one_per_ticker=req.one_per_ticker, seed=req.seed
    )
    taken = sorted(sim.taken, key=lambda c: (c.entry_date, c.symbol, c.event_id))
    first_entry = taken[0].entry_date if taken else None
    last_exit = sim.equity[-1][0] if sim.equity else None
    trades_out = taken[-MAX_TRADES_OUT:]
    total_return = round((sim.final_equity / START_EQUITY - 1.0) * 100.0, 4)
    # An equity index is no fair benchmark for a portfolio holding a rates, credit or commodity
    # ETF (#142): such a run gets no benchmark and no excess return.
    non_equity = {r.event_id for r in rows if not r.equity_benchmark}
    bench = (
        None
        if any(c.event_id in non_equity for c in taken)
        else _benchmark(
            db,
            _benchmark_index(req, taken, {r.event_id: r.index_code for r in rows}),
            first_entry,
            last_exit,
            [d for d, _, _ in sim.equity],
        )
    )
    return {
        "horizon": req.horizon,
        "exit": req.exit,
        "matched": len(rows),
        "pending": len(rows) - len(cands),
        "all_signals": _stats(cands),
        "taken": _stats(taken),
        "portfolio": {
            "start_equity": START_EQUITY,
            "final_equity": round(sim.final_equity, 4),
            "total_return_pct": total_return,
            "excess_total_return_pct": (
                round(total_return - bench["total_return_pct"], 4) if bench else None
            ),
            "cagr_pct": _r(
                cagr_pct(sim.final_equity, first_entry, last_exit)
                if first_entry and last_exit
                else None
            ),
            "max_drawdown_pct": round(sim.max_drawdown_pct, 4),
            "first_entry": first_entry.isoformat() if first_entry else None,
            "last_exit": last_exit.isoformat() if last_exit else None,
            "skipped_capacity": sim.skipped_capacity,
            "skipped_same_ticker": sim.skipped_same_ticker,
            "capped_trades": sim.capped_trades,
        },
        "benchmark": bench,
        "seed": req.seed,
        "rules": [
            {
                "rule_index": k,
                "detector_id": req.rules[k].detector_id,
                "detector_version": versions[k],
                "matched": matched_per_rule[k],
                "skipped_capacity": sim.skipped_capacity_by_rule.get(k, 0),
                "taken": _stats([c for c in taken if c.rule_index == k]),
            }
            for k in range(len(req.rules))
        ],
        "equity": [
            {"date": d.isoformat(), "equity": round(eq, 4), "drawdown_pct": round(dd, 4)}
            for d, eq, dd in sim.equity
        ],
        "monthly": [
            {**m, "return_pct": round(float(m["return_pct"]), 4)}
            for m in monthly_returns(sim.equity, [c.exit_date for c in taken], first_entry)
        ],
        "trades": [
            {
                "event_id": c.event_id,
                "symbol": c.symbol,
                "rule_index": c.rule_index,
                "detector_id": c.detector_id,
                "sub_type": c.sub_type,
                "direction": c.direction,
                "entry_date": c.entry_date.isoformat(),
                "exit_date": c.exit_date.isoformat(),
                "exit_bar": c.exit_bar,
                "return_pct": round(c.return_pct, 4),
            }
            for c in trades_out
        ],
        "trades_truncated": len(taken) > MAX_TRADES_OUT,
    }
