"""API integration tests for the trade journal (#191)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.main import app
from app.models import Index, JournalTrade, SignalEvent, SignalOutcome, Ticker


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


def _event(ticker_id: int, detector: str, key: str, direction: str = "bullish") -> SignalEvent:
    return SignalEvent(
        ticker_id=ticker_id,
        detector_id=detector,
        detector_version="1.0.0",
        params_hash="p",
        dedup_key=key,
        signal_date=date(2026, 3, 2),
        direction=direction,
        sub_type="regular",
        entry_price=1000.0,
        invalidation_level=950.0,
        target_level=None,
        geometry={},
        context={},
        bucket={},
    )


@pytest.fixture()
def seeded(db_session: Session) -> dict[str, int]:
    idx = Index(code="JCI", name="Jakarta Composite Index", yfinance_suffix=".JK")
    db_session.add(idx)
    db_session.flush()
    bbca = Ticker(symbol="BBCA", name="Bank Central Asia", index_id=idx.id)
    tlkm = Ticker(symbol="TLKM", name="Telkom Indonesia", index_id=idx.id)
    db_session.add_all([bbca, tlkm])
    db_session.flush()
    hit = _event(bbca.id, "divergence", "hit")
    miss = _event(bbca.id, "triangle", "miss")
    other = _event(tlkm.id, "divergence", "other")
    db_session.add_all([hit, miss, other])
    db_session.flush()
    db_session.add_all(
        [
            SignalOutcome(
                event_id=hit.id, horizon_bars=20, status="hit", net_return_pct=5.0, fee_bps=40.0
            ),
            SignalOutcome(
                event_id=miss.id, horizon_bars=20, status="miss", net_return_pct=-3.0, fee_bps=40.0
            ),
        ]
    )
    db_session.commit()
    return {"hit": hit.id, "miss": miss.id, "other": other.id, "bbca": bbca.id}


def _trade(**overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "symbol": "bbca",
        "side": "long",
        "entry_date": "2026-03-03",
        "entry_price": 1000.0,
        "quantity": 100.0,
        "entry_fees": 150.0,
        "stop_price": 950.0,
        "target_price": 1200.0,
        "thesis": "  bullish divergence at support ",
    }
    body.update(overrides)
    return body


def test_open_then_close_long_trade(client: TestClient, seeded: dict[str, int]) -> None:
    created = client.post("/api/v1/journal/trades", json=_trade(signal_event_id=seeded["hit"]))
    assert created.status_code == 201, created.text
    row = created.json()
    assert row["symbol"] == "BBCA"
    assert row["status"] == "open"
    assert row["thesis"] == "bullish divergence at support"
    assert row["net_pnl"] is None
    assert row["initial_risk"] == pytest.approx(5000.0)
    assert row["signal"]["outcome_status"] == "hit"
    assert row["signal"]["side_matches"] is True
    assert row["signal"]["agrees"] is None

    closed = client.patch(
        f"/api/v1/journal/trades/{row['id']}",
        json={"exit_date": "2026-03-20", "exit_price": 1100.0, "exit_fees": 250.0},
    )
    assert closed.status_code == 200, closed.text
    row = closed.json()
    assert row["status"] == "closed"
    assert row["gross_pnl"] == pytest.approx(10_000.0)
    assert row["net_pnl"] == pytest.approx(9_600.0)
    assert row["net_return_pct"] == pytest.approx(9.6)
    assert row["r_multiple"] == pytest.approx(9_600.0 / 5_000.0)
    assert row["holding_days"] == 17
    assert row["signal"]["agrees"] is True

    reopened = client.patch(
        f"/api/v1/journal/trades/{row['id']}", json={"exit_date": None, "exit_price": None}
    )
    assert reopened.json()["status"] == "open"

    assert client.get(f"/api/v1/journal/trades/{row['id']}").status_code == 200
    assert client.delete(f"/api/v1/journal/trades/{row['id']}").status_code == 204
    assert client.get(f"/api/v1/journal/trades/{row['id']}").status_code == 404
    assert client.delete(f"/api/v1/journal/trades/{row['id']}").status_code == 404


def test_short_trade_pnl_and_stop_on_wrong_side(client: TestClient, seeded: dict[str, int]) -> None:
    body = _trade(
        side="short",
        stop_price=1050.0,
        entry_fees=0.0,
        exit_date="2026-03-10",
        exit_price=900.0,
    )
    row = client.post("/api/v1/journal/trades", json=body).json()
    assert row["gross_pnl"] == pytest.approx(10_000.0)
    assert row["r_multiple"] == pytest.approx(10_000.0 / 5_000.0)

    wrong_stop = client.post("/api/v1/journal/trades", json=_trade(stop_price=1050.0)).json()
    assert wrong_stop["initial_risk"] is None
    assert wrong_stop["r_multiple"] is None


def test_validation(client: TestClient, seeded: dict[str, int]) -> None:
    post = lambda **kw: client.post("/api/v1/journal/trades", json=_trade(**kw))  # noqa: E731
    assert post(symbol="ZZZZ").status_code == 404
    assert post(signal_event_id=999_999).status_code == 404
    assert post(signal_event_id=seeded["other"]).status_code == 400
    assert post(exit_date="2026-03-10").status_code == 422
    assert post(exit_date="2026-03-01", exit_price=1.0).status_code == 422
    assert post(entry_price=0).status_code == 422
    assert post(quantity=-1).status_code == 422
    assert post(side="sideways").status_code == 422

    trade_id = post().json()["id"]
    patch = lambda body: client.patch(f"/api/v1/journal/trades/{trade_id}", json=body)  # noqa: E731
    assert patch({"exit_price": 1100.0}).status_code == 400
    assert patch({"exit_date": "2026-03-01", "exit_price": 1.0}).status_code == 400
    assert patch({"quantity": None}).status_code == 400
    assert patch({"signal_event_id": seeded["other"]}).status_code == 400
    assert patch({"signal_event_id": seeded["miss"]}).json()["signal"]["detector_id"] == "triangle"
    assert patch({"signal_event_id": None}).json()["signal"] is None
    assert client.patch("/api/v1/journal/trades/999999", json={}).status_code == 404


def test_list_filters_and_summary(client: TestClient, seeded: dict[str, int]) -> None:
    trades = [
        _trade(signal_event_id=seeded["hit"], exit_date="2026-03-20", exit_price=1100.0),
        _trade(signal_event_id=seeded["miss"], exit_date="2026-03-21", exit_price=900.0),
        _trade(entry_date="2026-03-05", exit_date="2026-03-06", exit_price=1000.0, entry_fees=0),
        _trade(symbol="TLKM", entry_date="2026-03-04"),
    ]
    for body in trades:
        assert client.post("/api/v1/journal/trades", json=body).status_code == 201

    listed = client.get("/api/v1/journal/trades").json()
    assert listed["total"] == 4
    assert listed["trades"][0]["entry_date"] == "2026-03-05"
    assert client.get("/api/v1/journal/trades?status=open").json()["total"] == 1
    assert client.get("/api/v1/journal/trades?status=closed&symbol=bbca").json()["total"] == 3
    page = client.get("/api/v1/journal/trades?limit=1&offset=1").json()
    assert page["total"] == 4 and len(page["trades"]) == 1

    summary = client.get("/api/v1/journal/summary").json()
    assert summary["open_trades"] == 1
    assert summary["closed_trades"] == 3
    assert summary["wins"] == 1
    assert summary["losses"] == 1
    assert summary["win_rate"] == pytest.approx(1 / 3)
    assert summary["r_trades"] == 3
    expected_r = [(10_000 - 150) / 5_000, (-10_000 - 150) / 5_000, 0.0]
    assert summary["avg_r"] == pytest.approx(sum(expected_r) / 3)
    assert summary["linked_closed_trades"] == 2
    assert summary["signal_agreement_rate"] == pytest.approx(1.0)
    assert summary["low_sample"] is True
    by_detector = {d["detector_id"]: d for d in summary["by_detector"]}
    assert by_detector["divergence"]["wins"] == 1
    assert by_detector["triangle"]["win_rate"] == pytest.approx(0.0)


def test_empty_summary(client: TestClient) -> None:
    summary = client.get("/api/v1/journal/summary").json()
    assert summary["closed_trades"] == 0
    assert summary["win_rate"] is None
    assert summary["avg_r"] is None
    assert summary["total_net_pnl"] == 0


def test_trade_survives_signal_and_ticker_deletion(
    client: TestClient, db_session: Session, seeded: dict[str, int]
) -> None:
    trade_id = client.post(
        "/api/v1/journal/trades", json=_trade(signal_event_id=seeded["hit"])
    ).json()["id"]
    db_session.delete(db_session.get(SignalEvent, seeded["hit"]))
    db_session.delete(db_session.get(Ticker, seeded["bbca"]))
    db_session.commit()
    db_session.expire_all()
    trade = db_session.get(JournalTrade, trade_id)
    assert trade is not None
    assert trade.ticker_id is None and trade.signal_event_id is None
    row = client.get(f"/api/v1/journal/trades/{trade_id}").json()
    assert row["symbol"] == "BBCA" and row["signal"] is None
