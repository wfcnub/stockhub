"""Response models must not change the JSON the routes return (#39).

These pin the shapes where a model could add, drop or coerce keys: omitted keys stay omitted
(`response_model_exclude_unset`), open-ended chart indicator keys survive, and the 200
`{"error": ...}` body of the indicator routes is still accepted.
"""

from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.database import get_db
from app.main import app
from app.models import DailyPrice, Index, KeyMetric, TechnicalIndicator, Ticker

TODAY = date.today()


@pytest.fixture
def client(migrated_url: str) -> Iterator[TestClient]:
    engine = create_engine(migrated_url)
    factory = sessionmaker(bind=engine, autoflush=False)
    with factory() as s:
        index = Index(code="JCI", name="Jakarta Composite Index", yfinance_suffix=".JK")
        s.add(index)
        s.flush()
        ticker = Ticker(symbol="BBCA", name="Bank Central Asia", index_id=index.id)
        s.add(ticker)
        s.flush()
        s.add(KeyMetric(ticker_id=ticker.id, observation_date=TODAY, market_cap=737257443033088))
        s.add(
            DailyPrice(
                ticker_id=ticker.id, date=TODAY, open=None, high=10.0, low=9.0, close=9.5, volume=0
            )
        )
        s.add_all(
            TechnicalIndicator(
                ticker_id=ticker.id,
                date=TODAY,
                indicator_type=kind,
                window_period=window,
                value=value,
                extra_data=extra,
            )
            for kind, window, value, extra in (
                ("sma", 20, 9.25, None),
                ("rsi", 14, 55.0, None),
                ("macd_sma", None, 1.5, '{"signal": 1.0, "histogram": 0.5}'),
                ("macd_ema", None, 2.5, '{"signal": 2.0}'),
            )
        )
        s.commit()

    def override() -> Iterator[Session]:
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override
    yield TestClient(app)
    app.dependency_overrides.pop(get_db, None)
    engine.dispose()


def test_chart_keeps_dynamic_indicator_keys_and_mode_payloads(client: TestClient) -> None:
    body = client.get("/api/v1/tickers/BBCA/chart", params={"macd_ma_type": "ema"}).json()
    assert list(body) == ["symbol", "range", "macd_ma_type", "data"]
    point = body["data"][0]
    # A stored zero volume stays 0; only a NULL column maps to null (#141).
    assert point["price"] == {"open": None, "high": 10.0, "low": 9.0, "close": 9.5, "volume": 0}
    indicators = point["indicators"]
    assert indicators["ma_20"] == 9.25
    assert indicators["rsi_14"] == 55.0
    assert indicators["macd"] == {"value": 2.5, "signal": 2.0, "histogram": None, "ma_type": "ema"}
    assert set(indicators["macd_modes"]) == {"sma", "ema"}
    assert set(indicators) == {"ma_20", "rsi_14", "macd", "macd_modes"}


def test_chart_bar_without_indicators_has_an_empty_object(
    client: TestClient, migrated_url: str
) -> None:
    engine = create_engine(migrated_url)
    with Session(engine) as s:
        ticker = s.query(Ticker).one()
        s.add(DailyPrice(ticker_id=ticker.id, date=TODAY - timedelta(days=1), close=5.0))
        s.commit()
    engine.dispose()
    body = client.get("/api/v1/tickers/BBCA/chart").json()
    assert body["data"][0]["indicators"] == {}


def test_ticker_detail_metrics_and_index_delete_shapes(client: TestClient) -> None:
    detail = client.get("/api/v1/tickers/BBCA").json()
    assert detail["key_metrics"] == {
        "market_cap": 737257443033088,
        "pe_ratio": None,
        "pbv": None,
        "dividend_yield": None,
        "eps": None,
        "roe": None,
        "observation_date": TODAY.isoformat(),
    }
    created = client.post("/api/v1/indexes", json={"code": "tmp", "name": "Temp"}).json()
    soft = client.delete(f"/api/v1/indexes/{created['id']}").json()
    assert soft["is_active"] is False
    hard = client.delete(f"/api/v1/indexes/{created['id']}", params={"hard_delete": True}).json()
    assert "is_active" not in hard and hard["hard_delete"] is True


def test_indicator_routes_keep_the_200_error_body_and_omit_unset_keys(client: TestClient) -> None:
    assert client.get("/api/v1/indicators/NOPE").json() == {"error": "Ticker not found"}
    assert client.get("/api/v1/indicators/NOPE/latest").json() == {"error": "Ticker not found"}
    types = client.get("/api/v1/indicators/available-types").json()["indicator_types"]
    assert "params" not in types[0] and "modes" not in types[0]
    assert types[2]["modes"] == ["sma", "ema"]
    latest = client.get("/api/v1/indicators/BBCA/latest").json()
    assert latest["date"] == TODAY.isoformat()
    assert {row["indicator_type"] for row in latest["indicators"]} == {
        "sma",
        "rsi",
        "macd_sma",
        "macd_ema",
    }


def test_latest_price_with_null_fields_is_not_a_server_error(
    client: TestClient, migrated_url: str
) -> None:
    engine = create_engine(migrated_url)
    with Session(engine) as s:
        ticker = s.query(Ticker).one()
        s.add(DailyPrice(ticker_id=ticker.id, date=TODAY + timedelta(days=1), close=5.0))
        s.commit()
    engine.dispose()
    resp = client.get("/api/v1/prices/BBCA/latest")
    assert resp.status_code == 200
    assert resp.json()["data"] == {
        "date": (TODAY + timedelta(days=1)).isoformat(),
        "open": None,
        "high": None,
        "low": None,
        "close": 5.0,
        "volume": None,
        "adj_close": None,
    }
