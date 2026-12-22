"""The daily signal step rebuilds only the stats of the market that synced (#363)."""

from __future__ import annotations

import random
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.models import DailyPrice, Index, SignalEvent, SignalOutcome, Ticker
from app.models.signal import SignalBucketStats, SignalMarketRating, SignalProvisionalClose
from app.models.ticker import IndexTicker
from app.signals.pipeline import run_incremental_signal_update
from app.signals.provisional import STOPPED_SESSIONS
from app.signals.stats import rebuild_bucket_stats

N_BOOTSTRAP = 40
DAYS = [date(2024, 1, 1) + timedelta(days=k) for k in range(140)]
SYNCED_FROM = 130  # the bars after this one arrive with the sync under test
MARKETS = {  # index: (exchange, asset class, rating market)
    "JCI": ("IDX", "equity", "IDX"),
    "SP500": ("NYSE", "equity", "US_EQ"),
    "NDX": ("NASDAQ", "equity", "US_EQ"),
    "US_ETF": ("NYSEARCA", "etf", "US_ETF"),
}
STRATEGIES = {"mean_reversion": ("oversold", "overbought"), "volatility_squeeze": ("release",)}

Rows = dict[str, list[tuple[Any, ...]]]


@pytest.fixture()
def factory(migrated_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine(migrated_url)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        _seed(db)
        rebuild_bucket_stats(db, n_bootstrap=N_BOOTSTRAP)
    try:
        yield factory
    finally:
        engine.dispose()


def _bars(db: Session, ticker: Ticker, first: int, last: int, volume: int = 1000) -> None:
    rng = random.Random(f"{ticker.symbol}-{first}")
    for day in DAYS[first:last]:
        close = 100.0 + rng.uniform(-8, 8)
        db.add(
            DailyPrice(
                ticker_id=ticker.id,
                date=day,
                open=close,
                high=close + 1,
                low=close - 1,
                close=close,
                volume=volume,
            )
        )


def _seed(db: Session) -> None:
    rng = random.Random(7)
    indexes = {
        code: Index(code=code, name=code, exchange=exchange, asset_class=asset_class)
        for code, (exchange, asset_class, _) in MARKETS.items()
    }
    db.add_all(indexes.values())
    db.flush()
    tickers = [
        Ticker(
            symbol=f"{code}{k}",
            name=code,
            index_id=indexes[code].id,
            exchange=MARKETS[code][0],
            asset_class=MARKETS[code][1],
            is_active=True,
        )
        for k in range(4)
        for code in indexes
    ]
    db.add_all(tickers)
    db.flush()
    # In both US indexes; its home stays SP500.
    shared = next(t for t in tickers if t.symbol == "SP5001")
    db.add(IndexTicker(index_id=indexes["NDX"].id, ticker_id=shared.id, is_active=True))
    halted_from = SYNCED_FROM - STOPPED_SESSIONS
    for ticker in tickers:
        if ticker.symbol.endswith("3"):  # no trades at the end: provisional closes
            _bars(db, ticker, 0, halted_from)
            _bars(db, ticker, halted_from, SYNCED_FROM, volume=0)
        else:
            _bars(db, ticker, 0, SYNCED_FROM)
    db.flush()
    # Ids go round the markets, as they do on the server after a few daily runs.
    for k in range(480):
        detector = rng.choice(sorted(STRATEGIES))
        day = rng.randrange(20, SYNCED_FROM - 1)
        ticker = tickers[k % len(tickers)]
        last_graded = halted_from if ticker.symbol.endswith("3") else SYNCED_FROM
        event = SignalEvent(
            ticker_id=ticker.id,
            detector_id=detector,
            detector_version="1.0.0",
            params_hash="p",
            dedup_key=f"e{k}",
            signal_date=DAYS[day],
            direction=rng.choice(["bullish", "bearish"]),
            sub_type=rng.choice(STRATEGIES[detector]),
            entry_price=100.0,
            bucket={"trend": rng.choice(["with", "counter"])},
        )
        db.add(event)
        db.flush()
        for horizon in (5, 20):
            pending = day + horizon >= last_graded
            ret = rng.uniform(-6, 6)
            db.add(
                SignalOutcome(
                    event_id=event.id,
                    horizon_bars=horizon,
                    status="pending" if pending else rng.choice(["hit", "miss", "invalidated"]),
                    raw_return_pct=None if pending else ret + 0.4,
                    exit_return_pct=None if pending else ret,
                    fee_bps=40.0,
                    mfe_pct=None if pending else abs(ret),
                    mae_pct=None if pending else -abs(ret),
                )
            )
    db.commit()


def _sync(db: Session, code: str) -> None:
    """What a sync changes before the signal step: new bars, and one stock leaves the index."""
    members = db.scalars(
        select(Ticker)
        .join(IndexTicker, IndexTicker.ticker_id == Ticker.id)
        .join(Index, Index.id == IndexTicker.index_id)
        .where(Index.code == code)
    ).all()
    for ticker in members:
        _bars(db, ticker, SYNCED_FROM, len(DAYS))
    gone = next(t for t in members if t.symbol == f"{code}2")
    gone.is_active = False
    membership = db.scalars(select(IndexTicker).where(IndexTicker.ticker_id == gone.id)).one()
    membership.is_active = False
    db.commit()


def _rows(factory: sessionmaker[Session]) -> Rows:
    """Every column of every row, except when it was computed."""
    out: Rows = {}
    with factory() as db:
        for model in (SignalBucketStats, SignalMarketRating, SignalProvisionalClose):
            table = model.__table__
            columns = [c for c in table.columns if c.name != "computed_at"]
            stmt = select(*columns).order_by(*table.primary_key.columns)
            out[table.name] = [tuple(row) for row in db.execute(stmt)]
    return out


def _update(factory: sessionmaker[Session], code: str | None) -> None:
    run_incremental_signal_update(factory, index_code=code, n_bootstrap=N_BOOTSTRAP)


@pytest.mark.parametrize("code", sorted(MARKETS))
def test_one_market_and_full_rebuild_give_the_same_rows(
    factory: sessionmaker[Session], code: str
) -> None:
    before = _rows(factory)
    assert all(before.values())
    with factory() as db:
        _sync(db, code)
    _update(factory, code)
    partial = _rows(factory)

    with factory() as db:
        rebuild_bucket_stats(db, n_bootstrap=N_BOOTSTRAP)

    assert partial["signal_bucket_stats"] != before["signal_bucket_stats"]
    assert partial["signal_market_ratings"] != before["signal_market_ratings"]
    assert partial == _rows(factory)


@pytest.mark.parametrize(
    ("code", "scopes"),
    [
        ("JCI", {"ALL", "JCI"}),
        ("SP500", {"ALL", "SP500"}),
        ("NDX", {"ALL", "NDX", "SP500"}),  # one NDX member has its home in SP500
        ("US_ETF", {"ALL", "US_ETF"}),
        (None, {"ALL", *MARKETS}),
    ],
)
def test_only_the_figures_of_the_market_are_rebuilt(
    factory: sessionmaker[Session], code: str | None, scopes: set[str]
) -> None:
    scope_time = select(SignalBucketStats.scope, SignalBucketStats.computed_at).distinct()
    market_time = select(
        SignalMarketRating.rating_market, SignalMarketRating.computed_at
    ).distinct()
    with factory() as db:
        old_scopes = {tuple(r) for r in db.execute(scope_time)}
        old_markets = {tuple(r) for r in db.execute(market_time)}

    _update(factory, code)

    with factory() as db:
        new_scopes = {tuple(r) for r in db.execute(scope_time)} - old_scopes
        new_markets = {tuple(r) for r in db.execute(market_time)} - old_markets
    assert {scope for scope, _ in new_scopes} == scopes
    assert {market for market, _ in new_markets} == {
        MARKETS[c][2] for c in (MARKETS if code is None else [code])
    }
