"""API integration tests for watchlists (#190)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.main import app
from app.models import DailyPrice, Index, SignalEvent, SignalOutcome, Ticker, WatchlistItem
from app.routers import watchlists as watchlists_router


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


def _event(ticker_id: int, detector: str, key: str, day: date) -> SignalEvent:
    return SignalEvent(
        ticker_id=ticker_id,
        detector_id=detector,
        detector_version="1.0.0",
        params_hash="p",
        dedup_key=key,
        signal_date=day,
        direction="bullish",
        sub_type="regular",
        entry_price=1000.0,
        invalidation_level=950.0,
        target_level=None,
        geometry={},
        context={},
        bucket={},
    )


def _outcome(event_id: int, status: str, net: float | None) -> SignalOutcome:
    return SignalOutcome(
        event_id=event_id,
        horizon_bars=20,
        status=status,
        raw_return_pct=net,
        net_return_pct=net,
        fee_bps=40.0,
    )


@pytest.fixture()
def seeded(db_session: Session) -> dict[str, int]:
    idx = Index(code="JCI", name="Jakarta Composite Index", yfinance_suffix=".JK")
    db_session.add(idx)
    db_session.flush()
    bbca = Ticker(symbol="BBCA", name="Bank Central Asia", index_id=idx.id, sector="Financials")
    tlkm = Ticker(symbol="TLKM", name="Telkom Indonesia", index_id=idx.id)
    empty = Ticker(symbol="NOPX", name="No Prices", index_id=idx.id)
    db_session.add_all([bbca, tlkm, empty])
    db_session.flush()

    start = date(2026, 1, 1)
    for i in range(25):
        day = start + timedelta(days=i)
        db_session.add(
            DailyPrice(
                ticker_id=bbca.id,
                date=day,
                open=1000.0,
                high=1010.0,
                low=990.0,
                close=1000.0 + i * 10.0,
                volume=1_000 + i,
                adj_close=1000.0 + i * 10.0,
            )
        )
    db_session.add(
        DailyPrice(
            ticker_id=tlkm.id,
            date=start,
            open=3000.0,
            high=3000.0,
            low=3000.0,
            close=3000.0,
            volume=10,
            adj_close=3000.0,
        )
    )
    db_session.flush()

    open_ev = _event(bbca.id, "divergence", "open", date(2026, 1, 20))
    hit_ev = _event(bbca.id, "divergence", "hit", date(2026, 1, 5))
    miss_ev = _event(bbca.id, "divergence", "miss", date(2026, 1, 6))
    tri_ev = _event(bbca.id, "triangle", "tri", date(2026, 1, 7))
    db_session.add_all([open_ev, hit_ev, miss_ev, tri_ev])
    db_session.flush()
    db_session.add_all(
        [
            _outcome(open_ev.id, "pending", None),
            _outcome(hit_ev.id, "hit", 4.0),
            _outcome(miss_ev.id, "miss", -2.0),
            _outcome(tri_ev.id, "invalidated", -1.0),
        ]
    )
    db_session.commit()
    return {"bbca": bbca.id, "tlkm": tlkm.id, "open_event": open_ev.id}


def test_crud_flow(client: TestClient, seeded: dict[str, int]) -> None:
    assert client.get("/api/v1/watchlists").json() == {"watchlists": []}

    created = client.post("/api/v1/watchlists", json={"name": "  Banks   core "})
    assert created.status_code == 201
    wl = created.json()
    assert wl["name"] == "Banks core"
    assert wl["item_count"] == 0

    dup = client.post("/api/v1/watchlists", json={"name": "banks CORE"})
    assert dup.status_code == 409

    renamed = client.patch(f"/api/v1/watchlists/{wl['id']}", json={"name": "Banks"})
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Banks"

    added = client.post(
        f"/api/v1/watchlists/{wl['id']}/items", json={"symbol": "bbca", "note": " breakout "}
    )
    assert added.status_code == 201
    assert added.json()["item_count"] == 1
    again = client.post(f"/api/v1/watchlists/{wl['id']}/items", json={"symbol": "BBCA"})
    assert again.status_code == 409
    unknown = client.post(f"/api/v1/watchlists/{wl['id']}/items", json={"symbol": "ZZZZ"})
    assert unknown.status_code == 404

    listed = client.get("/api/v1/watchlists").json()["watchlists"]
    assert [(w["name"], w["item_count"]) for w in listed] == [("Banks", 1)]

    assert client.delete(f"/api/v1/watchlists/{wl['id']}/items/bbca").status_code == 204
    assert client.delete(f"/api/v1/watchlists/{wl['id']}/items/BBCA").status_code == 404

    assert client.delete(f"/api/v1/watchlists/{wl['id']}").status_code == 204
    assert client.get(f"/api/v1/watchlists/{wl['id']}").status_code == 404
    assert client.delete(f"/api/v1/watchlists/{wl['id']}").status_code == 404


def test_rejects_blank_and_too_long_names(client: TestClient) -> None:
    assert client.post("/api/v1/watchlists", json={"name": "   "}).status_code == 422
    assert client.post("/api/v1/watchlists", json={"name": "x" * 81}).status_code == 422
    assert client.post("/api/v1/watchlists", json={"name": "a\x00b"}).status_code == 422


def test_detail_rows(client: TestClient, seeded: dict[str, int]) -> None:
    wl = client.post("/api/v1/watchlists", json={"name": "Mixed"}).json()
    for symbol in ("BBCA", "TLKM", "NOPX"):
        r = client.post(f"/api/v1/watchlists/{wl['id']}/items", json={"symbol": symbol})
        assert r.status_code == 201

    body = client.get(f"/api/v1/watchlists/{wl['id']}").json()
    rows = {row["symbol"]: row for row in body["items"]}
    assert [row["symbol"] for row in body["items"]] == ["BBCA", "TLKM", "NOPX"]

    bbca = rows["BBCA"]
    assert bbca["last_date"] == "2026-01-25"
    assert bbca["last_close"] == pytest.approx(1240.0)
    assert bbca["prev_close"] == pytest.approx(1230.0)
    assert bbca["change_pct"] == pytest.approx(10.0 / 1230.0 * 100.0)
    assert bbca["avg_traded_value_20d"] is not None
    assert [s["event_id"] for s in bbca["active_signals"]] == [seeded["open_event"]]

    records = {r["detector_id"]: r for r in bbca["track_record"]}
    assert records["divergence"]["n"] == 2
    assert records["divergence"]["hits"] == 1
    assert records["divergence"]["win_rate"] == pytest.approx(0.5)
    assert records["divergence"]["avg_net_return_pct"] == pytest.approx(1.0)
    assert records["divergence"]["low_sample"] is True
    assert records["triangle"]["n"] == 1
    assert records["triangle"]["hits"] == 0

    tlkm = rows["TLKM"]
    assert tlkm["last_close"] == pytest.approx(3000.0)
    assert tlkm["prev_close"] is None
    assert tlkm["change_pct"] is None
    assert tlkm["active_signals"] == []
    assert tlkm["track_record"] == []

    nopx = rows["NOPX"]
    assert nopx["last_close"] is None
    assert nopx["avg_traded_value_20d"] is None


def test_deleting_a_watchlist_keeps_tickers(
    client: TestClient, seeded: dict[str, int], db_session: Session
) -> None:
    wl = client.post("/api/v1/watchlists", json={"name": "Temp"}).json()
    client.post(f"/api/v1/watchlists/{wl['id']}/items", json={"symbol": "BBCA"})
    assert client.delete(f"/api/v1/watchlists/{wl['id']}").status_code == 204
    db_session.expire_all()
    assert db_session.execute(select(WatchlistItem)).first() is None
    assert db_session.get(Ticker, seeded["bbca"]) is not None


def test_limits(
    client: TestClient, seeded: dict[str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(watchlists_router, "MAX_WATCHLISTS", 1)
    monkeypatch.setattr(watchlists_router, "MAX_ITEMS_PER_WATCHLIST", 1)
    wl = client.post("/api/v1/watchlists", json={"name": "One"}).json()
    assert client.post("/api/v1/watchlists", json={"name": "Two"}).status_code == 409
    assert (
        client.post(f"/api/v1/watchlists/{wl['id']}/items", json={"symbol": "BBCA"}).status_code
        == 201
    )
    assert (
        client.post(f"/api/v1/watchlists/{wl['id']}/items", json={"symbol": "TLKM"}).status_code
        == 409
    )
