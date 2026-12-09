"""API integration tests for signal history, audit stats, and detector registry (#133)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.main import app
from app.models import DailyPrice, Index, SignalEvent, SignalOutcome, Ticker
from app.signals.stats import rebuild_bucket_stats


@pytest.fixture()
def db_session(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


def _client_for(db_session: Session) -> TestClient:
    def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    return TestClient(app)


def _seed_signals(db: Session) -> dict[str, int]:
    """Seed two tickers with daily prices, persisted signal events, outcomes, and bucket stats."""
    idx = Index(code="JCI", name="Jakarta Composite Index", yfinance_suffix=".JK")
    db.add(idx)
    db.flush()

    bbni = Ticker(symbol="BBNI", name="Bank Negara Indonesia", index_id=idx.id, is_active=True)
    bbca = Ticker(symbol="BBCA", name="Bank Central Asia", index_id=idx.id, is_active=True)
    db.add_all([bbni, bbca])
    db.flush()

    start = date(2026, 1, 2)
    for t in (bbni, bbca):
        for i in range(40):
            d = start + timedelta(days=i)
            price = 4000.0 + i * 10.0
            db.add(
                DailyPrice(
                    ticker_id=t.id,
                    date=d,
                    open=price,
                    high=price + 20.0,
                    low=price - 20.0,
                    close=price,
                    volume=1_000_000,
                    adj_close=price,
                )
            )
    db.flush()

    ev1 = SignalEvent(
        ticker_id=bbni.id,
        detector_id="divergence",
        detector_version="1.0.0",
        params_hash="abc123",
        dedup_key="div-1",
        signal_date=date(2026, 1, 10),
        direction="bullish",
        sub_type="regular",
        entry_price=4080.0,
        invalidation_level=3950.0,
        target_level=None,
        geometry={"p1": {"price": 3950.0}, "p2": {"price": 4000.0}},
        context={"strategy_type": "BULLISH_CONFIRMED", "grade": "oversold"},
        bucket={"sub_type": "regular", "grade": "oversold"},
    )
    ev2 = SignalEvent(
        ticker_id=bbni.id,
        detector_id="divergence",
        detector_version="1.0.0",
        params_hash="abc123",
        dedup_key="div-2",
        signal_date=date(2026, 1, 25),
        direction="bullish",
        sub_type="regular",
        entry_price=4230.0,
        invalidation_level=4100.0,
        target_level=None,
        geometry={"p1": {"price": 4100.0}, "p2": {"price": 4150.0}},
        context={"strategy_type": "BULLISH_AGGRESSIVE", "grade": "oversold"},
        bucket={"sub_type": "regular", "grade": "oversold"},
    )
    ev3 = SignalEvent(
        ticker_id=bbca.id,
        detector_id="divergence",
        detector_version="1.0.0",
        params_hash="abc123",
        dedup_key="div-3",
        signal_date=date(2026, 1, 12),
        direction="bullish",
        sub_type="regular",
        entry_price=4100.0,
        invalidation_level=3980.0,
        target_level=None,
        geometry={},
        context={"strategy_type": "BULLISH_EMERGING", "grade": "oversold"},
        bucket={"sub_type": "regular", "grade": "oversold"},
    )
    ev4 = SignalEvent(
        ticker_id=bbni.id,
        detector_id="triangle",
        detector_version="1.0.0",
        params_hash="tri123",
        dedup_key="tri-1",
        signal_date=date(2026, 1, 15),
        direction="bullish",
        sub_type="symmetrical",
        entry_price=4130.0,
        invalidation_level=4050.0,
        target_level=4400.0,
        geometry={},
        context={"breakout_direction": "bullish", "confidence_score": 80, "volume_ratio": 1.5},
        bucket={"direction": "bullish", "confidence_tier": "high", "volume_tier": "high"},
    )
    db.add_all([ev1, ev2, ev3, ev4])
    db.flush()

    db.add_all(
        [
            # ev1: hit at 5 and 20
            SignalOutcome(
                event_id=ev1.id,
                horizon_bars=5,
                status="hit",
                raw_return_pct=2.5,
                net_return_pct=2.1,
                exit_return_pct=2.1,
                exit_bar=5,
                fee_bps=40.0,
                mfe_pct=3.1,
                mae_pct=-0.4,
            ),
            SignalOutcome(
                event_id=ev1.id,
                horizon_bars=20,
                status="hit",
                raw_return_pct=5.4,
                net_return_pct=5.0,
                exit_return_pct=5.0,
                exit_bar=20,
                fee_bps=40.0,
                mfe_pct=6.0,
                mae_pct=-0.5,
            ),
            # ev2: pending at 20, miss at 5
            SignalOutcome(
                event_id=ev2.id,
                horizon_bars=5,
                status="miss",
                raw_return_pct=-0.5,
                net_return_pct=-0.9,
                exit_return_pct=-0.9,
                exit_bar=5,
                fee_bps=40.0,
                mfe_pct=0.2,
                mae_pct=-1.2,
            ),
            SignalOutcome(
                event_id=ev2.id,
                horizon_bars=20,
                status="pending",
                raw_return_pct=None,
                net_return_pct=None,
                exit_return_pct=None,
                exit_bar=None,
                fee_bps=40.0,
                mfe_pct=0.4,
                mae_pct=-1.2,
            ),
            # ev3: invalidated at 20
            SignalOutcome(
                event_id=ev3.id,
                horizon_bars=20,
                status="invalidated",
                raw_return_pct=-1.0,
                net_return_pct=-1.4,
                exit_return_pct=-3.4,
                exit_bar=4,
                fee_bps=40.0,
                mfe_pct=0.3,
                mae_pct=-3.5,
                bars_to_invalidation=4,
            ),
            # ev4: triangle hit at 20
            SignalOutcome(
                event_id=ev4.id,
                horizon_bars=20,
                status="hit",
                raw_return_pct=4.4,
                net_return_pct=4.0,
                exit_return_pct=4.0,
                exit_bar=20,
                fee_bps=40.0,
                mfe_pct=5.2,
                mae_pct=-0.3,
                target_hit=True,
                bars_to_target=12,
            ),
        ]
    )
    db.commit()
    rebuild_bucket_stats(db, n_bootstrap=50)
    return {"ev1": ev1.id, "ev2": ev2.id, "ev3": ev3.id, "ev4": ev4.id}


def test_get_detectors_includes_maturity_and_measured_track_record(db_session: Session):
    client = _client_for(db_session)
    try:
        # Before backfill: track_record is null (no hardcoded numbers)
        resp_empty = client.get("/api/v1/detectors")
        assert resp_empty.status_code == 200
        body_empty = resp_empty.json()
        by_id_empty = {d["id"]: d for d in body_empty["detectors"]}
        assert set(by_id_empty) >= {"divergence", "triangle"}
        assert by_id_empty["divergence"]["track_record"] is None

        div_strats = {s["id"]: s for s in by_id_empty["divergence"]["strategies"]}
        assert div_strats["BULLISH_CONFIRMED"]["maturity"] == "stable"
        assert div_strats["BULLISH_AGGRESSIVE"]["maturity"] == "experimental"
        assert div_strats["BULLISH_EMERGING"]["maturity"] == "experimental"
        assert div_strats["BULLISH_AGGRESSIVE"]["track_record"] is None

        # After backfill/rebuild: track_record is populated from signal_bucket_stats
        _seed_signals(db_session)
        resp = client.get("/api/v1/detectors")
        assert resp.status_code == 200
        by_id = {d["id"]: d for d in resp.json()["detectors"]}

        div_tr = by_id["divergence"]["track_record"]
        assert div_tr is not None
        assert div_tr["source"] == "signal_bucket_stats"
        assert div_tr["detector_version"] == "1.0.0"
        assert div_tr["horizons"]["20"]["n"] == 2
        assert div_tr["horizons"]["20"]["hits"] == 1
        assert div_tr["horizons"]["20"]["invalidated"] == 1
        assert div_tr["horizons"]["20"]["pending"] == 1

        div_strats_pop = {s["id"]: s for s in by_id["divergence"]["strategies"]}
        assert div_strats_pop["BULLISH_CONFIRMED"]["track_record"]["horizons"]["20"]["hits"] == 1
        assert (
            div_strats_pop["BULLISH_EMERGING"]["track_record"]["horizons"]["20"]["invalidated"] == 1
        )
        assert div_strats_pop["BULLISH_AGGRESSIVE"]["track_record"]["horizons"]["5"]["misses"] == 1
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_ticker_signal_history_filters_and_summaries(db_session: Session):
    _seed_signals(db_session)
    client = _client_for(db_session)
    try:
        resp = client.get("/api/v1/tickers/bbni/signals/history?horizon=20")
        assert resp.status_code == 200
        data = resp.json()
        assert data["symbol"] == "BBNI"
        assert data["horizon"] == 20
        assert len(data["events"]) == 3

        # Maturity is attached per event based on strategy_type
        by_date = {(e["detector_id"], e["signal_date"]): e for e in data["events"]}
        assert by_date[("divergence", "2026-01-10")]["maturity"] == "stable"
        assert by_date[("divergence", "2026-01-25")]["maturity"] == "experimental"
        assert "5" in by_date[("divergence", "2026-01-10")]["outcomes"]
        assert "20" in by_date[("divergence", "2026-01-10")]["outcomes"]

        # Full history vs view range
        resp_view = client.get(
            "/api/v1/tickers/BBNI/signals/history",
            params={
                "detector_id": "divergence",
                "start_date": "2026-01-20",
                "end_date": "2026-01-31",
                "horizon": 20,
            },
        )
        assert resp_view.status_code == 200
        view_data = resp_view.json()
        assert len(view_data["events"]) == 1
        assert view_data["ticker_summary"]["divergence"]["n"] == 1
        assert view_data["ticker_summary"]["divergence"]["pending"] == 1
        assert view_data["view_summary"]["divergence"]["n"] == 0
        assert view_data["view_summary"]["divergence"]["pending"] == 1
        assert view_data["similar_summary"]["divergence"]["n"] == 2
        assert view_data["similar_summary"]["divergence"]["matched_keys"] == {
            "sub_type": "regular",
            "grade": "oversold",
        }

        # include_pending=false excludes ev2 at horizon=20
        resp_no_pending = client.get(
            "/api/v1/tickers/BBNI/signals/history",
            params={"detector_id": "divergence", "horizon": 20, "include_pending": "false"},
        )
        assert resp_no_pending.status_code == 200
        assert len(resp_no_pending.json()["events"]) == 1
        assert resp_no_pending.json()["events"][0]["signal_date"] == "2026-01-10"

        # Error cases
        assert client.get("/api/v1/tickers/UNKNOWN/signals/history").status_code == 404
        assert (
            client.get("/api/v1/tickers/BBNI/signals/history?detector_id=nope").status_code == 404
        )
        assert client.get("/api/v1/tickers/BBNI/signals/history?horizon=7").status_code == 400
        assert (
            client.get(
                "/api/v1/tickers/BBNI/signals/history?start_date=2026-02-01&end_date=2026-01-01"
            ).status_code
            == 400
        )
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_signals_summary_full_partial_and_errors(db_session: Session):
    _seed_signals(db_session)
    client = _client_for(db_session)
    try:
        # Detector-wide rollup
        r_all = client.get("/api/v1/signals/summary", params={"detector_id": "divergence"})
        assert r_all.status_code == 200
        d_all = r_all.json()
        assert d_all["scope"] == "ALL"
        assert d_all["stats"]["n"] == 2
        assert d_all["stats"]["hits"] == 1
        assert d_all["stats"]["invalidated"] == 1
        assert d_all["computed_at"] is not None

        # Full bucket lookup + index scope
        r_full = client.get(
            "/api/v1/signals/summary",
            params={
                "detector_id": "divergence",
                "sub_type": "regular",
                "grade": "oversold",
                "index_code": "JCI",
                "horizon": 20,
            },
        )
        assert r_full.status_code == 200
        assert r_full.json()["scope"] == "JCI"
        assert r_full.json()["stats"]["n"] == 2

        # Partial bucket filter (on-demand aggregation)
        r_partial = client.get(
            "/api/v1/signals/summary",
            params={"detector_id": "triangle", "direction": "bullish", "horizon": 20},
        )
        assert r_partial.status_code == 200
        assert r_partial.json()["stats"]["n"] == 1
        assert r_partial.json()["stats"]["hits"] == 1

        # Errors
        assert client.get("/api/v1/signals/summary?detector_id=unknown").status_code == 404
        assert (
            client.get("/api/v1/signals/summary?detector_id=divergence&index_code=NOPE").status_code
            == 404
        )
        assert (
            client.get(
                "/api/v1/signals/summary?detector_id=divergence&confidence_tier=high"
            ).status_code
            == 400
        )
        assert (
            client.get(
                "/api/v1/signals/summary?detector_id=divergence&bucket_filter=badformat"
            ).status_code
            == 400
        )
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_similar_signals_endpoint(db_session: Session):
    ids = _seed_signals(db_session)
    client = _client_for(db_session)
    try:
        resp = client.get(f"/api/v1/signals/{ids['ev1']}/similar", params={"horizon": 20})
        assert resp.status_code == 200
        data = resp.json()
        assert data["event_id"] == ids["ev1"]
        assert data["detector_id"] == "divergence"
        assert data["matched_keys"] == {"sub_type": "regular", "grade": "oversold"}
        assert data["stats"]["n"] == 2
        # Excludes ev1 itself, includes ev2 (BBNI) and ev3 (BBCA) ordered newest first
        example_ids = [e["event_id"] for e in data["recent_examples"]]
        assert ids["ev1"] not in example_ids
        assert example_ids == [ids["ev2"], ids["ev3"]]
        assert data["recent_examples"][0]["symbol"] == "BBNI"
        assert data["recent_examples"][1]["symbol"] == "BBCA"

        assert client.get("/api/v1/signals/999999/similar").status_code == 404
        assert client.get(f"/api/v1/signals/{ids['ev1']}/similar?horizon=99").status_code == 400
    finally:
        app.dependency_overrides.pop(get_db, None)
