"""exchange= / asset_class= filters on the screeners, plus market fields on their rows (#148)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.main import app
from app.models import Index, Ticker
from app.routers.market_filters import MarketFilter
from app.services.divergence_detector import DivergenceDetectorService
from app.services.triangle_detector import TriangleDetectorService
from tests.detector_helpers import regular_series

FUND = "/api/v1/screener/fundamentals"
DIV = "/api/v1/screener/divergences"
TRI = "/api/v1/screener/triangles"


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
    us = Index(code="SP500", name="S&P 500", yfinance_suffix="")
    db_session.add_all([jci, us])
    db_session.flush()
    usd = {"currency": "USD", "timezone": "America/New_York"}
    db_session.add_all(
        [
            Ticker(symbol="BBCA", name="BCA", index_id=jci.id),
            Ticker(symbol="AAPL", name="Apple", index_id=us.id, exchange="NASDAQ", **usd),
            Ticker(symbol="KO", name="Coca-Cola", index_id=us.id, exchange="NYSE", **usd),
            Ticker(
                symbol="SPY",
                name="SPDR S&P 500",
                index_id=us.id,
                exchange="NYSEARCA",
                asset_class="etf",
                **usd,
            ),
        ]
    )
    db_session.flush()


def _symbols(body: dict) -> list[str]:
    return sorted(r["symbol"] for r in body["results"])


def test_fundamentals_filters_and_row_fields(client: TestClient, seeded: None) -> None:
    assert _symbols(client.get(FUND).json()) == ["AAPL", "BBCA", "KO", "SPY"]
    assert _symbols(client.get(FUND, params={"exchange": "idx"}).json()) == ["BBCA"]
    body = client.get(FUND, params={"exchange": "NASDAQ, NYSE"}).json()
    assert _symbols(body) == ["AAPL", "KO"]
    assert {r["currency"] for r in body["results"]} == {"USD"}
    assert {r["exchange"] for r in body["results"]} == {"NASDAQ", "NYSE"}
    assert _symbols(client.get(FUND, params={"asset_class": "ETF"}).json()) == ["SPY"]
    both = client.get(FUND, params={"exchange": "NYSEARCA,NASDAQ", "asset_class": "equity"})
    assert _symbols(both.json()) == ["AAPL"]
    bbca = client.get(FUND, params={"exchange": "IDX"}).json()["results"][0]
    assert (bbca["exchange"], bbca["currency"], bbca["asset_class"]) == ("IDX", "IDR", "equity")
    coverage = client.get(f"{FUND}/coverage", params={"asset_class": "etf"}).json()
    assert coverage["active_tickers"] == 1


@pytest.mark.parametrize("url", [FUND, f"{FUND}/coverage", DIV, TRI])
def test_unknown_codes_are_400(client: TestClient, url: str) -> None:
    bad = client.get(url, params={"exchange": "IDX,LSE"})
    assert bad.status_code == 400
    assert "Unknown exchange: LSE" in bad.json()["detail"]
    bad = client.get(url, params={"asset_class": "bond"})
    assert bad.status_code == 400
    assert "Unknown asset_class: bond" in bad.json()["detail"]


def test_routers_pass_market_filter_to_detectors(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, Any] = {}

    def _capture(name: str):
        def _detect(self, **kwargs):
            seen[name] = kwargs["ticker_filters"]
            return []

        return _detect

    monkeypatch.setattr(
        DivergenceDetectorService, "detect_recent_market_divergences", _capture("div")
    )
    monkeypatch.setattr(TriangleDetectorService, "detect_recent_market_triangles", _capture("tri"))
    assert client.get(DIV, params={"exchange": "NYSE", "asset_class": "equity"}).status_code == 200
    assert client.get(TRI).status_code == 200
    assert len(seen["div"]) == 2
    assert seen["tri"] == []


def _now_ts() -> int:
    return int(datetime.now(timezone.utc).timestamp())


def test_divergence_service_filters_tickers(
    db_session: Session, seeded: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = DivergenceDetectorService(db_session)
    monkeypatch.setattr(svc, "_fetch_joined_price_rsi", lambda **_: [object()])
    monkeypatch.setattr(
        svc,
        "detect_for_ticker",
        lambda **_: [{"signal_timestamp": _now_ts(), "strategy_type": "BULLISH_CONFIRMED"}],
    )
    monkeypatch.setattr(svc, "_is_event_invalidated", lambda *_: False)

    rows = svc.detect_recent_market_divergences(
        ticker_filters=MarketFilter("NASDAQ,NYSEARCA", None).clauses()
    )
    by_symbol = {r["symbol"]: r for r in rows}
    assert sorted(by_symbol) == ["AAPL", "SPY"]
    assert by_symbol["SPY"]["exchange"] == "NYSEARCA"
    assert by_symbol["SPY"]["asset_class"] == "etf"
    assert by_symbol["AAPL"]["currency"] == "USD"
    assert len(svc.detect_recent_market_divergences()) == 4


@pytest.mark.parametrize(("signal_close", "valid"), [(89.0, False), (91.0, True)])
def test_signal_that_closes_below_its_level_is_not_listed_as_valid(
    client: TestClient,
    seeded: None,
    monkeypatch: pytest.MonkeyPatch,
    signal_close: float,
    valid: bool,
) -> None:
    # Confirmed regular divergence, level 90 (p1.low), signal on the newest bar (today).
    points = regular_series(3)
    shift = datetime.now(timezone.utc).date() - points[-1].date
    points = [replace(p, date=p.date + shift) for p in points]
    points[-1] = replace(points[-1], close=signal_close)
    monkeypatch.setattr(
        DivergenceDetectorService, "_fetch_joined_price_rsi", lambda *_a, **_k: points
    )

    for url, key in ((DIV, "results"), ("/api/v1/charts/BBCA/divergences", "events")):
        params = {"include_invalidated": True}
        rows = client.get(url, params=params).json()[key]
        assert rows and all(r["invalidation_level"] == 90.0 for r in rows)
        assert {r["is_invalidated"] for r in rows} == {not valid}
        assert bool(client.get(url).json()[key]) is valid


def test_triangle_service_filters_tickers(
    db_session: Session, seeded: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = TriangleDetectorService(db_session)
    monkeypatch.setattr(
        svc,
        "detect_for_ticker",
        lambda *_a, **_k: [
            {"signal_timestamp": _now_ts(), "state": "potential", "confidence_score": 50}
        ],
    )
    rows = svc.detect_recent_market_triangles(
        ticker_filters=MarketFilter("IDX", "equity").clauses()
    )
    assert [(r["symbol"], r["exchange"], r["currency"]) for r in rows] == [("BBCA", "IDX", "IDR")]
