"""Market-wide move flag (#354): the rule, the market definition and both endpoints."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

from app.alerts.service import AlertFilter, build_alerts, select_alerts
from app.db.database import get_db
from app.main import app
from app.markets import US_EXCHANGES, market_code
from app.models import DailyPrice, Index, SignalEvent, SignalOutcome, Ticker
from app.signals.confluence import compute_confluence
from app.signals.market_wide import (
    SameDayKey,
    is_market_wide,
    load_same_day,
    market_code_sql,
    same_day_fields,
)

DETECTOR = "triangle"
VERSION = "1.0.0"
MOVE_DAY = date(2026, 12, 10)
LONE_DAY = date(2026, 12, 9)


@pytest.mark.parametrize(
    ("count", "active", "expected"),
    [
        (10, 200, True),  # exactly 5% and exactly 10
        (10, 201, False),  # just under 5%
        (9, 20, False),  # 45% but under 10 tickers
        (57, 518, True),
        (1, 518, False),
        (0, 0, False),
    ],
)
def test_rule(count, active, expected):
    assert is_market_wide(count, active) is expected


def test_same_day_fields_share_is_a_fraction():
    assert same_day_fields(57, 518) == {
        "same_day_count": 57,
        "same_day_share": 0.11,
        "market_wide": True,
    }
    assert same_day_fields()["same_day_share"] == 0.0


@pytest.fixture()
def db(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture()
def client(db: Session) -> Iterator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.pop(get_db, None)


def _index(db: Session, code: str) -> Index:
    index = Index(code=code, name=code, exchange="US", currency="USD", timezone="America/New_York")
    db.add(index)
    db.flush()
    return index


def _tickers(db: Session, index: Index, prefix: str, n: int, **kw) -> list[Ticker]:
    kw.setdefault("exchange", "US")
    tickers = [Ticker(symbol=f"{prefix}{i:03d}", index_id=index.id, **kw) for i in range(n)]
    db.add_all(tickers)
    db.flush()
    return tickers


def _signal(
    db: Session,
    ticker: Ticker,
    day: date,
    *,
    detector_id: str = DETECTOR,
    version: str = VERSION,
    direction: str = "bearish",
    key: str = "k",
) -> SignalEvent:
    row = SignalEvent(
        ticker_id=ticker.id,
        detector_id=detector_id,
        detector_version=version,
        params_hash="p",
        dedup_key=f"{key}:{day}:{direction}",
        signal_date=day,
        direction=direction,
        sub_type="BREAKOUT_BEARISH",
        entry_price=100.0,
    )
    db.add(row)
    db.flush()
    db.add(SignalOutcome(event_id=row.id, horizon_bars=20, status="pending", fee_bps=0.0))
    return row


@pytest.fixture()
def move(db: Session) -> dict[str, list[Ticker]]:
    """The 10 Dec case: 57 of 518 US stocks, some listed outside the S&P 500; one lone signal."""
    sp500, ndx, etfs = _index(db, "SP500"), _index(db, "NDX"), _index(db, "US_ETF")
    stocks = _tickers(db, sp500, "S", 503)
    nasdaq_only = _tickers(db, ndx, "N", 15, exchange="NASDAQ")
    funds = _tickers(db, etfs, "E", 20, asset_class="etf")
    delisted = _tickers(db, sp500, "X", 3, is_active=False)

    moved = stocks[:52] + nasdaq_only[:5]
    for t in moved:
        _signal(db, t, MOVE_DAY)
    # Neither counts: an inactive ticker, a second signal of one ticker.
    _signal(db, delisted[0], MOVE_DAY)
    _signal(db, moved[0], MOVE_DAY, key="again")
    # Same day, other detector / direction / market: separate groups.
    _signal(db, stocks[60], MOVE_DAY, detector_id="pocket_pivot")
    _signal(db, stocks[61], MOVE_DAY, direction="bullish")
    for t in funds[:9]:
        _signal(db, t, MOVE_DAY)
    _signal(db, stocks[70], LONE_DAY)

    for t in stocks[:80] + nasdaq_only + funds:
        db.add(DailyPrice(ticker_id=t.id, date=date(2026, 12, 11), close=100.0))
    db.commit()
    return {"moved": moved, "stocks": stocks, "funds": funds, "delisted": delisted}


def _key(market: str, day: date = MOVE_DAY, detector_id: str = DETECTOR) -> SameDayKey:
    return SameDayKey(market, detector_id, VERSION, "bearish", day)


def test_counts_by_market_in_one_query(db: Session, move) -> None:
    keys = [
        _key("US_EQ"),
        _key("US_EQ", LONE_DAY),
        _key("US_ETF"),
        _key("US_EQ", detector_id="pocket_pivot"),
        _key("IDX"),
    ]
    statements: list[str] = []
    engine = db.get_bind()

    def record(_conn, _cursor, statement, *_args) -> None:
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        found = load_same_day(db, keys)
    finally:
        event.remove(engine, "before_cursor_execute", record)

    assert len(statements) == 1
    assert found[keys[0]] == {"same_day_count": 57, "same_day_share": 0.11, "market_wide": True}
    assert found[keys[1]]["same_day_count"] == 1
    assert found[keys[1]]["market_wide"] is False
    # 9 of 20 ETFs is 45% but under 10 tickers.
    assert found[keys[2]] == {"same_day_count": 9, "same_day_share": 0.45, "market_wide": False}
    assert found[keys[3]]["same_day_count"] == 1
    assert found[keys[4]] == same_day_fields()


def test_sql_market_matches_market_code(db: Session) -> None:
    index = _index(db, "SP500")
    listings = [(e, a) for e in sorted(US_EXCHANGES) for a in ("equity", "etf")]
    listings += [("IDX", "equity"), ("idx", "equity"), ("SGX", "etf"), ("HKEX", "equity")]
    for i, (exchange, asset_class) in enumerate(listings):
        _tickers(db, index, f"M{i}-", 1, exchange=exchange, asset_class=asset_class)
    rows = db.execute(select(Ticker.exchange, Ticker.asset_class, market_code_sql())).all()
    assert len(rows) == len(listings)
    for exchange, asset_class, market in rows:
        assert market == market_code(exchange, asset_class)


def test_confluence_flags_the_move_and_keeps_the_order(
    client: TestClient, db: Session, move, monkeypatch
) -> None:
    body = client.get(
        "/api/v1/signals/confluence",
        params={"direction": "bearish", "include_experimental": True, "limit": 200},
    ).json()
    rows = {r["symbol"]: r for r in body["items"]}

    flagged = rows["S001"]
    assert flagged["market_wide_move"] == {
        "detector_id": DETECTOR,
        "direction": "bearish",
        "signal_date": "2026-12-10",
        "same_day_count": 57,
        "same_day_share": 0.11,
    }
    assert flagged["signals"][0]["market_wide"] is True
    # A Nasdaq-only name belongs to the same US group.
    assert rows["N000"]["market_wide_move"]["same_day_count"] == 57

    lone = rows["S070"]
    assert lone["market_wide_move"] is None
    assert lone["signals"][0]["same_day_count"] == 1
    assert lone["signals"][0]["market_wide"] is False
    assert rows["E000"]["market_wide_move"] is None

    # Information only: without the counting step, rows come out in the same order.
    monkeypatch.setattr("app.signals.confluence._attach_same_day", lambda *a: None)
    plain = compute_confluence(db, direction="bearish", include_experimental=True)["items"]
    assert [r["symbol"] for r in plain][:200] == [r["symbol"] for r in body["items"]]


def test_alerts_carry_the_fields(db: Session, move) -> None:
    flt = AlertFilter(include_experimental=True, include_backfill=True)
    alerts, _ = select_alerts(db, after_id=0, flt=flt, limit=200)
    by_key = {(a["symbol"], a["detector_id"], a["signal_date"]): a for a in alerts}

    flagged = by_key[("S001", DETECTOR, MOVE_DAY)]
    assert (flagged["same_day_count"], flagged["same_day_share"]) == (57, 0.11)
    assert flagged["market_wide"] is True
    lone = by_key[("S070", DETECTOR, LONE_DAY)]
    assert (lone["same_day_count"], lone["market_wide"]) == (1, False)
    # An inactive ticker's own alert reports the active tickers of its group.
    gone = by_key[("X000", DETECTOR, MOVE_DAY)]
    assert gone["same_day_count"] == 57

    # One alert alone (webhook delivery) counts the whole group too.
    row = db.execute(
        select(SignalEvent, Ticker, Index)
        .join(Ticker, Ticker.id == SignalEvent.ticker_id)
        .join(Index, Index.id == Ticker.index_id)
        .where(SignalEvent.id == flagged["event_id"])
    ).one()
    assert build_alerts(db, [(row[0], row[1], row[2])])[0]["same_day_count"] == 57
