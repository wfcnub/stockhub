"""Provisional closes for open signals on stocks that stopped trading (#355).

A stock has **stopped trading** when it has had no traded volume for ``STOPPED_SESSIONS``:

- at least that many stored bars with volume 0 after its last traded bar (Yahoo sends those
  during a suspension), or
- it is off the list of a market whose list is the whole exchange (IDX) and the exchange has
  traded that many sessions since the stock last did. Yahoo returns nothing for delisted IDX
  names, and they are no longer fetched.

Missing bars alone never stop a listed stock: that is also what a data-source outage looks like.

Its still-pending outcomes are closed at the last traded close. The closes live in
``signal_provisional_closes`` and are read only by ``signal_market_ratings``; ``signal_outcomes``
and ``signal_bucket_stats`` (frozen for #342) never see them. Every refresh recomputes them from
the current prices, so a close disappears as soon as the stock trades again.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, aliased

from app.models.price import DailyPrice
from app.models.signal import SignalEvent, SignalOutcome, SignalProvisionalClose
from app.models.ticker import Ticker

# About one trading month. An assumption, not an exchange rule.
STOPPED_SESSIONS: int = 20
# Exchanges whose ticker list is the whole market, so leaving it means leaving the market.
# Other indexes are selections: a stock dropped from one usually keeps trading.
WHOLE_MARKET_EXCHANGES: frozenset[str] = frozenset({"IDX"})
# Volume 0 means "did not trade" only for these (FX and index levels never report volume).
TRADED_ASSET_CLASSES: tuple[str, ...] = ("equity", "etf")


@dataclass(frozen=True)
class LastTrade:
    date: date
    close: float


def stopped_tickers(db: Session, ticker_ids: Sequence[int]) -> dict[int, LastTrade]:
    """The tickers among ``ticker_ids`` that have stopped trading, with their last trade."""
    if not ticker_ids:
        return {}
    traded = (
        select(DailyPrice.ticker_id, func.max(DailyPrice.date).label("last_date"))
        .where(
            DailyPrice.ticker_id.in_(list(ticker_ids)),
            DailyPrice.volume > 0,
            DailyPrice.close > 0,
        )
        .group_by(DailyPrice.ticker_id)
        .subquery()
    )
    later = aliased(DailyPrice)
    zero_bars = (
        select(func.count())
        .select_from(later)
        .where(
            later.ticker_id == traded.c.ticker_id,
            later.date > traded.c.last_date,
            later.volume == 0,
        )
        .scalar_subquery()
    )
    rows = db.execute(
        select(
            Ticker.id,
            Ticker.exchange,
            Ticker.is_active,
            DailyPrice.date,
            DailyPrice.close,
            zero_bars.label("zero_bars"),
        )
        .join(traded, traded.c.ticker_id == Ticker.id)
        .join(
            DailyPrice,
            (DailyPrice.ticker_id == traded.c.ticker_id) & (DailyPrice.date == traded.c.last_date),
        )
        .where(Ticker.asset_class.in_(TRADED_ASSET_CLASSES))
    ).all()

    stopped: dict[int, LastTrade] = {}
    delisted: list[tuple[int, str, LastTrade]] = []
    for row in rows:
        last = LastTrade(row.date, float(row.close))
        if row.zero_bars >= STOPPED_SESSIONS:
            stopped[row.id] = last
        elif not row.is_active and row.exchange in WHOLE_MARKET_EXCHANGES:
            delisted.append((row.id, row.exchange, last))

    for exchange in {exchange for _, exchange, _ in delisted}:
        since = min(last.date for _, ex, last in delisted if ex == exchange)
        sessions = list(
            db.scalars(
                select(DailyPrice.date)
                .join(Ticker, Ticker.id == DailyPrice.ticker_id)
                .where(Ticker.exchange == exchange, DailyPrice.date > since, DailyPrice.volume > 0)
                .distinct()
                .order_by(DailyPrice.date)
            )
        )
        for ticker_id, ex, last in delisted:
            if ex == exchange and len(sessions) - bisect_right(sessions, last.date) >= (
                STOPPED_SESSIONS
            ):
                stopped[ticker_id] = last
    return stopped


def refresh_provisional_closes(db: Session, *, detector_ids: Sequence[str] | None = None) -> int:
    """Recompute the provisional closes (all detectors by default). Does not commit.

    A signal dated on or after the last traded bar is left pending: there was no later trade to
    enter and leave on.
    """
    pending = (
        select(
            SignalOutcome.event_id,
            SignalOutcome.horizon_bars,
            SignalOutcome.fee_bps,
            SignalEvent.ticker_id,
            SignalEvent.signal_date,
            SignalEvent.direction,
            SignalEvent.entry_price,
        )
        .join(SignalEvent, SignalEvent.id == SignalOutcome.event_id)
        .where(SignalOutcome.status == "pending")
    )
    ids_stmt = (
        select(SignalEvent.ticker_id)
        .join(SignalOutcome, SignalOutcome.event_id == SignalEvent.id)
        .where(SignalOutcome.status == "pending")
    )
    clear = delete(SignalProvisionalClose)
    if detector_ids:
        wanted = list(detector_ids)
        pending = pending.where(SignalEvent.detector_id.in_(wanted))
        ids_stmt = ids_stmt.where(SignalEvent.detector_id.in_(wanted))
        clear = clear.where(
            SignalProvisionalClose.event_id.in_(
                select(SignalEvent.id).where(SignalEvent.detector_id.in_(wanted))
            )
        )
    db.execute(clear)

    stopped = stopped_tickers(db, list(db.scalars(ids_stmt.distinct())))
    if not stopped:
        return 0

    closed = 0
    for row in db.execute(pending.where(SignalEvent.ticker_id.in_(list(stopped)))).all():
        last = stopped[row.ticker_id]
        if row.signal_date >= last.date or row.entry_price <= 0:
            continue
        sign = 1.0 if row.direction == "bullish" else -1.0
        raw = sign * (last.close - row.entry_price) / row.entry_price * 100.0
        net = raw - row.fee_bps / 100.0
        db.add(
            SignalProvisionalClose(
                event_id=row.event_id,
                horizon_bars=row.horizon_bars,
                status="hit" if net > 0.0 else "miss",
                close_date=last.date,
                close_price=last.close,
                raw_return_pct=raw,
                exit_return_pct=net,
            )
        )
        closed += 1
    db.flush()
    return closed
