"""API integration tests for the fundamentals screener (#194)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.main import app
from app.models import DailyPrice, Index, KeyMetric, SignalEvent, SignalOutcome, Ticker

URL = "/api/v1/screener/fundamentals"


@pytest.fixture()
def db_session(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


@pytest.fixture()
def client(db_session: Session) -> Iterator[TestClient]:
    def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture()
def seeded(db_session: Session) -> None:
    jci = Index(code="JCI", name="Jakarta Composite Index", yfinance_suffix=".JK")
    other = Index(code="LQ45", name="LQ45", yfinance_suffix=".JK")
    db_session.add_all([jci, other])
    db_session.flush()
    bank = Ticker(symbol="BBCA", name="BCA", index_id=jci.id, sector="Financial Services")
    tel = Ticker(symbol="TLKM", name="Telkom", index_id=jci.id, sector="Communication Services")
    old = Ticker(symbol="OLDX", name="Old metrics", index_id=jci.id, sector="Energy")
    none = Ticker(symbol="NONE", name="No metrics", index_id=jci.id)
    gone = Ticker(symbol="GONE", name="Inactive", index_id=jci.id, is_active=False)
    lq = Ticker(symbol="LQAA", name="Other index", index_id=other.id)
    db_session.add_all([bank, tel, old, none, gone, lq])
    db_session.flush()

    today = date(2026, 12, 9)
    db_session.add_all(
        [
            KeyMetric(
                ticker_id=bank.id,
                observation_date=today - timedelta(days=5),
                pe_ratio=30.0,
                market_cap=100,
            ),
            KeyMetric(
                ticker_id=bank.id,
                observation_date=today,
                pe_ratio=24.0,
                pbv=4.5,
                dividend_yield=2.9,
                roe=21.0,
                eps=400.0,
                market_cap=1_200_000_000_000_000,
            ),
            KeyMetric(
                ticker_id=tel.id,
                observation_date=today,
                pe_ratio=12.0,
                pbv=2.0,
                dividend_yield=6.5,
                roe=None,
                eps=230.0,
                market_cap=300_000_000_000_000,
            ),
            KeyMetric(
                ticker_id=old.id,
                observation_date=today - timedelta(days=40),
                pe_ratio=5.0,
                pbv=0.8,
                dividend_yield=9.0,
                roe=15.0,
                market_cap=10_000_000_000_000,
            ),
            KeyMetric(ticker_id=lq.id, observation_date=today, pe_ratio=8.0),
        ]
    )
    for i in range(20):
        day = today - timedelta(days=19 - i)
        db_session.add(
            DailyPrice(
                ticker_id=bank.id, date=day, open=1, high=1, low=1, close=9000.0, volume=1_000_000
            )
        )
        db_session.add(
            DailyPrice(ticker_id=tel.id, date=day, open=1, high=1, low=1, close=3000.0, volume=10)
        )
    db_session.flush()
    ev = SignalEvent(
        ticker_id=tel.id,
        detector_id="divergence",
        detector_version="1.0.0",
        params_hash="p",
        dedup_key="k",
        signal_date=today,
        direction="bullish",
        sub_type="regular",
        entry_price=3000.0,
        geometry={},
        context={},
        bucket={},
    )
    db_session.add(ev)
    db_session.flush()
    db_session.add(SignalOutcome(event_id=ev.id, horizon_bars=20, status="pending", fee_bps=40.0))
    db_session.commit()


def _symbols(body: dict) -> list[str]:
    return [r["symbol"] for r in body["results"]]


def test_rows_use_latest_metrics_and_flags(client: TestClient, seeded: None) -> None:
    body = client.get(URL, params={"index_code": "jci"}).json()
    assert body["total"] == 4
    assert body["newest_as_of"] == "2026-12-09"
    assert _symbols(body) == ["BBCA", "TLKM", "OLDX", "NONE"]
    rows = {r["symbol"]: r for r in body["results"]}
    assert rows["BBCA"]["pe_ratio"] == pytest.approx(24.0)
    assert rows["BBCA"]["missing"] == []
    assert rows["BBCA"]["stale"] is False
    assert rows["BBCA"]["last_close"] == pytest.approx(9000.0)
    assert rows["BBCA"]["avg_traded_value_20d"] == pytest.approx(9_000_000_000.0)
    assert rows["TLKM"]["missing"] == ["roe"]
    assert rows["TLKM"]["active_signals"] == 1
    assert rows["OLDX"]["stale"] is True
    assert rows["NONE"]["as_of"] is None
    assert rows["NONE"]["stale"] is True
    assert rows["NONE"]["missing"] == [
        "pe_ratio",
        "pbv",
        "dividend_yield",
        "roe",
        "eps",
        "market_cap",
    ]


def test_range_filters_drop_missing_values(client: TestClient, seeded: None) -> None:
    get = lambda **p: _symbols(client.get(URL, params={"index_code": "JCI", **p}).json())  # noqa: E731
    assert get(max_pe=15) == ["TLKM", "OLDX"]
    assert get(min_roe=10) == ["BBCA", "OLDX"]
    assert get(min_dividend_yield=6, exclude_stale=True) == ["TLKM"]
    assert get(min_traded_value=1_000_000) == ["BBCA"]
    assert get(has_active_signal=True) == ["TLKM"]
    assert get(has_active_signal=True, signal_detector="triangle") == []
    assert get(has_active_signal=False) == ["BBCA", "OLDX", "NONE"]
    assert get(sector="energy") == ["OLDX"]


def test_sort_and_paging(client: TestClient, seeded: None) -> None:
    body = client.get(URL, params={"index_code": "JCI", "sort": "pe_ratio", "order": "asc"}).json()
    assert _symbols(body) == ["OLDX", "TLKM", "BBCA", "NONE"]
    page = client.get(
        URL, params={"index_code": "JCI", "sort": "symbol", "order": "asc", "limit": 2, "offset": 1}
    )
    assert page.json()["total"] == 4
    assert _symbols(page.json()) == ["NONE", "OLDX"]
    everything = client.get(URL).json()
    assert "LQAA" in _symbols(everything) and "GONE" not in _symbols(everything)


def test_errors(client: TestClient, seeded: None) -> None:
    assert client.get(URL, params={"index_code": "NOPE"}).status_code == 404
    assert client.get(URL, params={"signal_detector": "nope"}).status_code == 404
    assert client.get(URL, params={"min_pe": 10, "max_pe": 5}).status_code == 400
    assert client.get(URL, params={"sort": "price"}).status_code == 422


def test_coverage(client: TestClient, seeded: None) -> None:
    body = client.get(f"{URL}/coverage", params={"index_code": "JCI"}).json()
    assert body["index_code"] == "JCI"
    assert body["active_tickers"] == 4
    assert body["with_metrics"] == 3
    assert body["stale"] == 2
    assert body["oldest_as_of"] == "2026-10-30"
    fields = {f["field"]: f for f in body["fields"]}
    assert fields["pe_ratio"]["available"] == 3
    assert fields["pe_ratio"]["coverage_pct"] == pytest.approx(75.0)
    assert fields["roe"]["available"] == 2


def test_empty_database(client: TestClient) -> None:
    assert client.get(URL).json() == {
        "total": 0,
        "newest_as_of": None,
        "stale_after_days": 14,
        "results": [],
    }
    assert client.get(f"{URL}/coverage").json()["fields"][0]["coverage_pct"] is None
