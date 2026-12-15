"""Multi-market schema (#140): markets, fee profiles, membership, lookup, migration backfill."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone

import pandas as pd
import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.main import app
from app.markets import (
    canonical_id,
    market_code,
    resolve_fee_profile,
    split_ticker_ref,
    validate_fee_overrides,
)
from app.models import Index, IndexTicker, Ticker, in_index
from app.services.data_sync import DataSyncService
from app.services.ticker_lookup import find_ticker
from tests.conftest import alembic_config

# --- pure functions ------------------------------------------------------------------------------


def test_market_code() -> None:
    assert market_code("IDX") == "IDX"
    assert market_code(None) == "IDX"
    assert market_code("nasdaq", "equity") == "US_EQ"
    assert market_code("NYSEARCA", "etf") == "US_ETF"
    assert market_code("SGX") == "SGX"


def test_fee_profiles_match_signed_off_costs() -> None:
    assert resolve_fee_profile("IDX", "equity", {}).round_trip_bps == 40.0
    us = resolve_fee_profile("NASDAQ", "equity", {})
    assert (us.name, us.round_trip_bps) == ("id_retail", 70.0)
    etf = resolve_fee_profile("NYSEARCA", "etf", {"US_ETF": "us_zero_commission"})
    assert (etf.name, etf.round_trip_bps) == ("us_zero_commission", 25.0)
    # Asia Wave 2 signed-off intl_broker defaults (#142).
    for ex, expected_bps in (
        ("SGX", 55.0),
        ("HKEX", 55.0),
        ("TSE", 30.0),
        ("KLSE", 100.0),
    ):
        prof = resolve_fee_profile(ex, "equity", {})
        assert (prof.name, prof.round_trip_bps) == ("intl_broker", expected_bps)
    # Unknown market: conservative placeholder, never the cheaper IDX cost.
    unknown = resolve_fee_profile("LSE", "equity", {})
    assert (unknown.name, unknown.round_trip_bps) == ("placeholder", 70.0)


def test_fee_override_validation() -> None:
    assert validate_fee_overrides({"us_eq": "us_zero_commission", "sgx": "intl_broker"}) == {
        "US_EQ": "us_zero_commission",
        "SGX": "intl_broker",
    }
    with pytest.raises(ValueError, match="unknown market"):
        validate_fee_overrides({"MARS": "idx"})
    with pytest.raises(ValueError, match="unknown fee profile"):
        validate_fee_overrides({"IDX": "us_zero_commission"})
    with pytest.raises(ValueError, match="unknown fee profile"):
        validate_fee_overrides({"SGX": "placeholder"})


def test_canonical_id_round_trip() -> None:
    assert canonical_id("idx", "bbca") == "IDX:BBCA"
    assert split_ticker_ref("IDX:BBCA") == ("IDX", "BBCA")
    assert split_ticker_ref(" bbca ") == (None, "BBCA")


# --- PostgreSQL ----------------------------------------------------------------------------------


@pytest.fixture()
def db(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


@pytest.fixture()
def client(db: Session) -> Iterator[TestClient]:
    def _override():
        yield db

    app.dependency_overrides[get_db] = _override
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)


def _us_index(db: Session, code: str = "SPX") -> Index:
    idx = Index(
        code=code,
        name=code,
        yfinance_suffix="",
        exchange="NASDAQ",
        currency="USD",
        timezone="America/New_York",
    )
    db.add(idx)
    db.flush()
    return idx


def test_new_ticker_gets_home_membership(db: Session) -> None:
    jci = Index(code="JCI", name="JCI", yfinance_suffix=".JK")
    db.add(jci)
    db.flush()
    t = Ticker(symbol="BBCA", index_id=jci.id)
    db.add(t)
    db.commit()
    assert t.canonical_id == "IDX:BBCA"
    assert (t.exchange, t.currency, t.timezone, t.asset_class) == (
        "IDX",
        "IDR",
        "Asia/Jakarta",
        "equity",
    )
    m = db.get(IndexTicker, (jci.id, t.id))
    assert m is not None and m.is_active
    assert db.scalars(select(Ticker).where(in_index("JCI"))).all() == [t]


def test_same_symbol_on_two_exchanges(db: Session) -> None:
    jci = Index(code="JCI", name="JCI", yfinance_suffix=".JK")
    db.add(jci)
    spx = _us_index(db)
    db.flush()
    idx_t = Ticker(symbol="BUMI", index_id=jci.id)
    us_t = Ticker(symbol="BUMI", index_id=spx.id, exchange="NASDAQ", currency="USD")
    db.add_all([idx_t, us_t])
    db.commit()

    assert find_ticker(db, "IDX:BUMI") is idx_t
    assert find_ticker(db, "NASDAQ:BUMI") is us_t
    assert find_ticker(db, "nasdaq:bumi") is us_t
    assert find_ticker(db, "LSE:BUMI") is None
    # Bare symbol: ACTIVE_EXCHANGES order (default ["IDX"]) wins, deterministically.
    assert find_ticker(db, "BUMI") is idx_t
    idx_t.is_active = False
    db.commit()
    assert find_ticker(db, "BUMI") is us_t  # active first
    assert find_ticker(db, "IDX:BUMI", active_only=True) is None

    db.add(Ticker(symbol="BUMI", index_id=jci.id))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_membership_sync_across_two_indexes(db: Session) -> None:
    jci = Index(code="TESTA", name="A", yfinance_suffix=".JK")
    lq = Index(code="TESTB", name="B", yfinance_suffix=".JK")
    db.add_all([jci, lq])
    db.commit()

    lists = {"TESTA": ["BBCA", "TLKM"], "TESTB": ["BBCA"]}
    svc = DataSyncService(db, fetch_ticker_list=lambda code: lists[code])
    assert svc.sync_index_ticker_list(jci)["added"] == 2
    res = svc.sync_index_ticker_list(lq)
    assert res["added"] == 1
    # BBCA exists once, with two memberships and TESTA as home index.
    bbca = db.scalars(select(Ticker).where(Ticker.symbol == "BBCA")).one()
    assert bbca.index_id == jci.id
    assert {m.index_id for m in bbca.memberships} == {jci.id, lq.id}

    # Leaves TESTA only: still listed in TESTB, so the ticker stays active.
    lists["TESTA"] = ["TLKM"]
    assert svc.sync_index_ticker_list(jci)["deactivated"] == 1
    db.refresh(bbca)
    assert bbca.is_active
    assert db.scalars(select(Ticker.symbol).where(in_index(jci.id))).all() == ["TLKM"]
    assert "BBCA" in db.scalars(select(Ticker.symbol).where(in_index(lq.id))).all()

    # Leaves TESTB too: no active membership remains.
    lists["TESTB"] = []
    svc.sync_index_ticker_list(lq)
    db.refresh(bbca)
    assert not bbca.is_active

    # Returns to TESTB: membership and ticker reactivated.
    lists["TESTB"] = ["BBCA"]
    assert svc.sync_index_ticker_list(lq)["reactivated"] == 1
    db.refresh(bbca)
    assert bbca.is_active


def test_us_index_members_inherit_market_fields(db: Session) -> None:
    spx = _us_index(db)
    db.commit()
    svc = DataSyncService(db, fetch_ticker_list=lambda code: ["AAPL"])
    svc.sync_index_ticker_list(spx)
    aapl = db.scalars(select(Ticker).where(Ticker.symbol == "AAPL")).one()
    assert (aapl.exchange, aapl.currency, aapl.timezone) == ("NASDAQ", "USD", "America/New_York")
    assert aapl.canonical_id == "NASDAQ:AAPL"


def test_provider_symbol_overrides_fetch_symbol(db: Session) -> None:
    spx = _us_index(db)
    t = Ticker(symbol="BRK.B", index_id=spx.id, exchange="NYSE", provider_symbol="BRK-B")
    db.add(t)
    db.commit()
    calls: list[tuple[str, str]] = []

    def fetch(symbol: str, start: str, end: str, suffix: str) -> pd.DataFrame:
        calls.append((symbol, suffix))
        return pd.DataFrame()

    svc = DataSyncService(
        db,
        fetch_bars=fetch,
        now=lambda: datetime(2026, 12, 10, 20, tzinfo=timezone.utc),
    )
    with pytest.raises(Exception, match="BRK-B"):
        svc.sync_ticker(t)
    assert calls == [("BRK-B", "")]


def test_api_market_fields_and_canonical_lookup(client: TestClient, db: Session) -> None:
    r = client.post("/api/v1/indexes", json={"code": "spx", "name": "S&P", "exchange": "nasdaq"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["exchange"], body["currency"], body["timezone"], body["asset_class"]) == (
        "NASDAQ",
        "USD",
        "America/New_York",
        "equity",
    )
    bad = client.post("/api/v1/indexes", json={"code": "X", "name": "X", "exchange": "MARS"})
    assert bad.status_code == 422

    db.add(Ticker(symbol="MSFT", index_id=body["id"], exchange="NASDAQ", currency="USD"))
    db.commit()
    detail = client.get("/api/v1/tickers/NASDAQ:MSFT")
    assert detail.status_code == 200, detail.text
    assert detail.json()["canonical_id"] == "NASDAQ:MSFT"
    assert detail.json()["currency"] == "USD"
    assert client.get("/api/v1/tickers/MSFT").json()["canonical_id"] == "NASDAQ:MSFT"
    assert client.get("/api/v1/tickers/IDX:MSFT").status_code == 404
    listed = client.get("/api/v1/tickers", params={"index": "SPX"}).json()
    assert [row["canonical_id"] for row in listed["data"]] == ["NASDAQ:MSFT"]


def test_migration_backfills_existing_rows(scratch_db_url: str) -> None:
    cfg = alembic_config(scratch_db_url)
    command.upgrade(cfg, "0007")
    engine = create_engine(scratch_db_url)
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO indexes (id, code, name, yfinance_suffix) "
                    "VALUES (1, 'JCI', 'JCI', '.JK')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO tickers (id, symbol, index_id, is_active) VALUES "
                    "(1, 'BBCA', 1, true), (2, 'OLD', 1, false)"
                )
            )
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            rows = conn.execute(
                text("SELECT symbol, exchange, currency, timezone FROM tickers ORDER BY id")
            ).all()
            assert [tuple(r) for r in rows] == [
                ("BBCA", "IDX", "IDR", "Asia/Jakarta"),
                ("OLD", "IDX", "IDR", "Asia/Jakarta"),
            ]
            members = conn.execute(
                text("SELECT index_id, ticker_id, is_active FROM index_tickers ORDER BY ticker_id")
            ).all()
            assert [tuple(m) for m in members] == [(1, 1, True), (1, 2, False)]
        command.downgrade(cfg, "0007")
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM tickers")).scalar_one() == 2
    finally:
        engine.dispose()


def test_ticker_list_exchange_and_asset_class_filters(client: TestClient, db: Session) -> None:
    spx = _us_index(db)
    db.add(Ticker(symbol="AAPL", index_id=spx.id, exchange="NASDAQ", currency="USD"))
    db.add(Ticker(symbol="SPY", index_id=spx.id, exchange="NYSEARCA", asset_class="etf"))
    db.commit()

    def symbols(params: str) -> set[str]:
        r = client.get(f"/api/v1/tickers/?{params}")
        assert r.status_code == 200, r.text
        return {row["symbol"] for row in r.json()["data"]}

    assert symbols("exchange=nasdaq") == {"AAPL"}
    assert symbols("exchange=NASDAQ,NYSEARCA") == {"AAPL", "SPY"}
    assert symbols("asset_class=ETF") == {"SPY"}
    assert symbols("exchange=NASDAQ&asset_class=etf") == set()
    assert client.get("/api/v1/tickers/?exchange=MARS").status_code == 400
    assert client.get("/api/v1/tickers/?asset_class=bonds").status_code == 400
