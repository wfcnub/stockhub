"""Shadow paper portfolios and the live detector leaderboard (#154).

A **live** signal is one the pipeline stored within ``LIVE_LAG_DAYS`` calendar days of its
signal date, so it was found by the daily scan rather than by a later backfill. Backfills of a
new detector store old signals long after their date and are left out (only the last few days
of a first backfill can pass as live).

Live trades are re-priced from when the signal was **seen**: entry at the close of the first
stored bar after the local date of ``created_at`` (the daily scan runs after the close, so the
signal-bar close itself was not tradeable). The exit is on the graded exit bar (invalidation bar
or bar H), and both prices are closes read from the same stored bar series, so
``live_return_pct`` = signed move from the seen entry close to the exit-bar close, less the
grading fee. Reading both from one series keeps the return right after a split adjustment of the
history (the stored ``entry_price`` may be in old units, #270). A signal already resolved by the
time it was seen gives no trade.

Known edge cases of the live definition:

- The last ``LIVE_LAG_DAYS`` days of any backfill (a new detector or a version bump) pass as
  live.
- A repair that deletes and re-inserts events (for example after a price-history rewrite)
  resets ``created_at``, so those signals drop out of live (conservative).
- A missed sync caught up more than ``LIVE_LAG_DAYS`` later leaves genuinely live signals out
  (conservative).
- ``func.date(created_at)`` is the UTC date while the seen date uses the ticker's timezone;
  harmless at a 5-day tolerance.

The leaderboard's rolling expectancy is the mean ``live_return_pct`` of live trades whose exit
date falls in the last ``window_days`` up to ``as_of``. A detector is ``negative`` when that
mean is below 0 with at least ``min_trades`` trades, ``low_sample`` below that.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.detectors import list_detectors
from app.lab.engine import START_EQUITY, Candidate, simulate, trade_stats
from app.models import DailyPrice, Index, Ticker
from app.models.signal import SignalEvent, SignalOutcome

LIVE_LAG_DAYS = 5


def live_return_pct(direction: str, entry_px: float, exit_px: float, fee_bps: float) -> float:
    """Signed net return from the seen entry to the graded exit, both closes of one series.

    Both prices come from the same stored bar series, so a later split adjustment of the
    history rescales them together and the return is unchanged (#270).
    """
    fee = fee_bps / 100.0
    if direction == "bullish":
        return (exit_px / entry_px - 1.0) * 100.0 - fee
    return (1.0 - exit_px / entry_px) * 100.0 - fee


def local_date(ts: datetime, tz: str) -> date:
    try:
        return ts.astimezone(ZoneInfo(tz)).date()
    except Exception:  # unknown zone name: fall back to UTC
        return ts.date()


@dataclass(frozen=True)
class LiveTrade:
    candidate: Candidate
    graded_return_pct: float
    seen_date: date
    lag_bars: int  # bars between the signal bar and the entry bar


def load_live_trades(
    db: Session, *, horizon: int | None, index_code: str | None
) -> tuple[dict[str, list[LiveTrade]], dict[str, int], dict[str, int]]:
    """Live trades per detector (default versions), plus live and pending counts."""
    dets = {d.id: d for d in list_detectors()}
    trades: dict[str, list[LiveTrade]] = {k: [] for k in dets}
    live_n: dict[str, int] = dict.fromkeys(dets, 0)
    pending_n: dict[str, int] = dict.fromkeys(dets, 0)
    rows_all = []
    for det in dets.values():
        h = horizon if horizon is not None else det.grading_config.default_horizon
        if h not in det.grading_config.horizons:
            continue
        stmt = (
            select(
                SignalEvent.id,
                SignalEvent.ticker_id,
                Ticker.symbol,
                Ticker.timezone,
                SignalEvent.detector_id,
                SignalEvent.sub_type,
                SignalEvent.direction,
                SignalEvent.signal_date,
                SignalEvent.created_at,
                SignalOutcome.status,
                SignalOutcome.exit_return_pct,
                SignalOutcome.exit_bar,
                SignalOutcome.fee_bps,
            )
            .join(Ticker, Ticker.id == SignalEvent.ticker_id)
            .join(
                SignalOutcome,
                and_(SignalOutcome.event_id == SignalEvent.id, SignalOutcome.horizon_bars == h),
            )
            .where(
                SignalEvent.detector_id == det.id,
                SignalEvent.detector_version == det.version,
                func.date(SignalEvent.created_at)
                <= SignalEvent.signal_date + timedelta(days=LIVE_LAG_DAYS),
            )
        )
        if index_code:
            stmt = stmt.join(Index, Index.id == Ticker.index_id).where(Index.code == index_code)
        rows = db.execute(stmt).all()
        live_n[det.id] = len(rows)
        for r in rows:
            if r.status == "pending" or r.exit_return_pct is None or r.exit_bar is None:
                pending_n[det.id] += 1
            else:
                rows_all.append(r)
    if not rows_all:
        return trades, live_n, pending_n
    tickers = sorted({int(r.ticker_id) for r in rows_all})
    first = min(r.signal_date for r in rows_all)
    series: dict[int, list[tuple[date, float]]] = {}
    for tid, d, c in db.execute(
        select(DailyPrice.ticker_id, DailyPrice.date, DailyPrice.close)
        .where(DailyPrice.ticker_id.in_(tickers), DailyPrice.date >= first)
        .order_by(DailyPrice.ticker_id, DailyPrice.date)
    ).all():
        series.setdefault(int(tid), []).append((d, float(c)))
    positions: dict[int, dict[date, int]] = {}
    for r in rows_all:
        tid = int(r.ticker_id)
        bars = series.get(tid, [])
        if tid not in positions:
            positions[tid] = {d: k for k, (d, _) in enumerate(bars)}
        pos_or_none = positions[tid].get(r.signal_date)
        if pos_or_none is None:
            continue
        pos = pos_or_none
        exit_pos = pos + int(r.exit_bar)
        if exit_pos >= len(bars):
            continue
        seen = local_date(r.created_at, str(r.timezone or "UTC"))
        entry_pos = next((k for k in range(pos + 1, len(bars)) if bars[k][0] > seen), None)
        if entry_pos is None or entry_pos >= exit_pos:
            continue  # resolved before it could be traded
        ret = live_return_pct(
            str(r.direction), bars[entry_pos][1], bars[exit_pos][1], float(r.fee_bps)
        )
        trades[str(r.detector_id)].append(
            LiveTrade(
                candidate=Candidate(
                    event_id=int(r.id),
                    symbol=str(r.symbol),
                    rule_index=0,
                    detector_id=str(r.detector_id),
                    sub_type=str(r.sub_type),
                    direction=str(r.direction),
                    entry_date=bars[entry_pos][0],
                    exit_date=bars[exit_pos][0],
                    exit_bar=exit_pos - entry_pos,
                    return_pct=ret,
                ),
                graded_return_pct=float(r.exit_return_pct),
                seen_date=seen,
                lag_bars=entry_pos - pos,
            )
        )
    return trades, live_n, pending_n


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 4)


def leaderboard_row(
    detector_id: str,
    version: str,
    trades: Sequence[LiveTrade],
    *,
    live_signals: int,
    pending: int,
    as_of: date,
    window_days: int,
    min_trades: int,
    max_positions: int,
) -> dict[str, Any]:
    lo = as_of - timedelta(days=window_days)
    recent = [t for t in trades if lo < t.candidate.exit_date <= as_of]
    rs = [t.candidate.return_pct for t in recent]
    stats = trade_stats(rs, [t.candidate.exit_bar for t in recent])
    exp = stats["avg_return_pct"]
    if not recent:
        status = "no_live_data"
    elif len(recent) < min_trades:
        status = "low_sample"
    elif exp is not None and exp < 0:
        status = "negative"
    else:
        status = "positive"
    sim = simulate([t.candidate for t in trades], max_positions=max_positions)
    return {
        "detector_id": detector_id,
        "detector_version": version,
        "live_signals": live_signals,
        "pending": pending,
        "window_trades": len(recent),
        "window_expectancy_pct": _r(exp),  # type: ignore[arg-type]
        "window_graded_expectancy_pct": _r(
            sum(t.graded_return_pct for t in recent) / len(recent) if recent else None
        ),
        "window_win_rate": _r(stats["win_rate"]),  # type: ignore[arg-type]
        "avg_lag_bars": _r(sum(t.lag_bars for t in trades) / len(trades) if trades else None),
        "status": status,
        "paper": {
            "trades": len(sim.taken),
            "final_equity": round(sim.final_equity, 4),
            "total_return_pct": round((sim.final_equity / START_EQUITY - 1.0) * 100.0, 4),
            "max_drawdown_pct": round(sim.max_drawdown_pct, 4),
            "first_entry": min(c.entry_date for c in sim.taken).isoformat() if sim.taken else None,
            "equity": [
                {"date": d.isoformat(), "equity": round(eq, 4), "drawdown_pct": round(dd, 4)}
                for d, eq, dd in sim.equity
            ],
        },
    }
