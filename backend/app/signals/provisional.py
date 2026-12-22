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

Each refresh also reports what changed (#385): the closes it replaces are the previous set, so a
stock with a close now and none before has stopped, and a stock that had one and no longer meets
the rule has restarted. ``rebuild_bucket_stats`` logs the report once the rebuild is committed.
"""

from __future__ import annotations

import logging
from bisect import bisect_right
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, aliased

from app.markets import market_code
from app.models.price import DailyPrice
from app.models.signal import SignalEvent, SignalOutcome, SignalProvisionalClose
from app.models.ticker import Ticker

logger = logging.getLogger(__name__)

# About one trading month. An assumption, not an exchange rule.
STOPPED_SESSIONS: int = 20
# Exchanges whose ticker list is the whole market, so leaving it means leaving the market.
# Other indexes are selections: a stock dropped from one usually keeps trading.
WHOLE_MARKET_EXCHANGES: frozenset[str] = frozenset({"IDX"})
# Volume 0 means "did not trade" only for these (FX and index levels never report volume).
TRADED_ASSET_CLASSES: tuple[str, ...] = ("equity", "etf")


RULE_ZERO_VOLUME: str = "zero_volume"
RULE_OFF_LIST: str = "off_list"


@dataclass(frozen=True)
class LastTrade:
    date: date
    close: float
    rule: str


@dataclass(frozen=True)
class Stop:
    symbol: str
    market: str
    last_trade: date
    rule: str


@dataclass(frozen=True)
class Restart:
    symbol: str
    market: str
    last_trade: date  # the date its closes used
    traded_again: date | None  # None: no newer trade, e.g. the stock is back on the list


@dataclass
class ProvisionalReport:
    """What one refresh found. Counts are per market code (``app.markets.market_code``)."""

    stops: list[Stop] = field(default_factory=list)
    restarts: list[Restart] = field(default_factory=list)
    # Stopped stocks with an open signal, by (market, rule); some have no close to make.
    stopped: Counter[tuple[str, str]] = field(default_factory=Counter)
    closes: Counter[str] = field(default_factory=Counter)

    @property
    def total_closes(self) -> int:
        return self.closes.total()

    def log(self) -> None:
        for stop in self.stops:
            logger.info(
                "provisional stop ticker=%s market=%s last_trade=%s rule=%s",
                stop.symbol,
                stop.market,
                stop.last_trade,
                stop.rule,
            )
        for restart in self.restarts:
            logger.info(
                "provisional restart ticker=%s market=%s last_trade=%s traded_again=%s",
                restart.symbol,
                restart.market,
                restart.last_trade,
                restart.traded_again or "none",
            )
        new_stops = Counter(stop.market for stop in self.stops)
        restarts = Counter(restart.market for restart in self.restarts)
        stopped = Counter[str]()
        for (market, _), n in self.stopped.items():
            stopped[market] += n
        for market in ["ALL", *sorted(stopped.keys() | self.closes.keys() | restarts.keys())]:
            every = market == "ALL"
            logger.info(
                "provisional report market=%s stopped=%d zero_volume=%d off_list=%d closes=%d "
                "new_stops=%d restarts=%d",
                market,
                stopped.total() if every else stopped[market],
                *(
                    sum(
                        n
                        for (m, r), n in self.stopped.items()
                        if r == rule and (every or m == market)
                    )
                    for rule in (RULE_ZERO_VOLUME, RULE_OFF_LIST)
                ),
                self.closes.total() if every else self.closes[market],
                new_stops.total() if every else new_stops[market],
                restarts.total() if every else restarts[market],
            )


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
        if row.zero_bars >= STOPPED_SESSIONS:
            stopped[row.id] = LastTrade(row.date, float(row.close), RULE_ZERO_VOLUME)
        elif not row.is_active and row.exchange in WHOLE_MARKET_EXCHANGES:
            last = LastTrade(row.date, float(row.close), RULE_OFF_LIST)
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


def _first_trade_after(db: Session, ticker_id: int, day: date) -> date | None:
    return db.scalar(
        select(func.min(DailyPrice.date)).where(
            DailyPrice.ticker_id == ticker_id,
            DailyPrice.date > day,
            DailyPrice.volume > 0,
            DailyPrice.close > 0,
        )
    )


def refresh_provisional_closes(
    db: Session,
    *,
    detector_ids: Sequence[str] | None = None,
    ticker_ids: Sequence[int] | None = None,
) -> ProvisionalReport:
    """Recompute the provisional closes (all detectors by default). Does not commit or log.

    ``ticker_ids`` limits the refresh and its report to those tickers (#363).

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
    # Last trade date behind the closes of the previous refresh, read before they are cleared.
    previous_stmt = (
        select(SignalEvent.ticker_id, func.max(SignalProvisionalClose.close_date))
        .join(SignalEvent, SignalEvent.id == SignalProvisionalClose.event_id)
        .group_by(SignalEvent.ticker_id)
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
    if ticker_ids is not None:
        only = list(ticker_ids)
        pending = pending.where(SignalEvent.ticker_id.in_(only))
        ids_stmt = ids_stmt.where(SignalEvent.ticker_id.in_(only))
        previous_stmt = previous_stmt.where(SignalEvent.ticker_id.in_(only))
        clear = clear.where(
            SignalProvisionalClose.event_id.in_(
                select(SignalEvent.id).where(SignalEvent.ticker_id.in_(only))
            )
        )
    previous: dict[int, date] = {row[0]: row[1] for row in db.execute(previous_stmt)}
    db.execute(clear)

    report = ProvisionalReport()
    open_ids = set(db.scalars(ids_stmt.distinct()))
    candidates = sorted(open_ids | previous.keys())
    stopped = stopped_tickers(db, candidates)
    names = {
        row.id: (row.symbol, market_code(row.exchange, row.asset_class))
        for row in db.execute(
            select(Ticker.id, Ticker.symbol, Ticker.exchange, Ticker.asset_class).where(
                Ticker.id.in_(sorted(stopped.keys() | previous.keys()))
            )
        )
    }
    for ticker_id in stopped.keys() & open_ids:
        report.stopped[names[ticker_id][1], stopped[ticker_id].rule] += 1

    closed: set[int] = set()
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
        closed.add(row.ticker_id)
        report.closes[names[row.ticker_id][1]] += 1
    db.flush()

    for ticker_id in sorted(closed - previous.keys(), key=lambda i: names[i]):
        last = stopped[ticker_id]
        report.stops.append(Stop(*names[ticker_id], last.date, last.rule))
    # A stock whose closes went away because its signals were graded is still stopped.
    for ticker_id in sorted(previous.keys() - stopped.keys(), key=lambda i: names[i]):
        day = previous[ticker_id]
        report.restarts.append(
            Restart(*names[ticker_id], day, _first_trade_after(db, ticker_id, day))
        )
    return report
