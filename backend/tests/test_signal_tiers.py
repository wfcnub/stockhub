"""Liquidity and market-cap tiers frozen on signal events (#189)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.detectors import list_detectors
from app.main import app
from app.models import DailyPrice, Index, KeyMetric, SignalEvent, SignalOutcome, Ticker
from app.signals.tiers import assign_event_tiers, tercile_tier, tier_breakdown

# ----------------------------------------------------------------------------- pure


def test_tercile_tier_ranks_and_unknowns() -> None:
    pop = [float(v) for v in range(1, 13)]
    assert tercile_tier(1.0, pop) == "low"
    assert tercile_tier(4.0, pop) == "low"
    assert tercile_tier(5.0, pop) == "mid"
    assert tercile_tier(8.0, pop) == "mid"
    assert tercile_tier(9.0, pop) == "high"
    assert tercile_tier(12.0, pop) == "high"
    assert tercile_tier(None, pop) == "unknown"
    assert tercile_tier(float("nan"), pop) == "unknown"
    assert tercile_tier(5.0, pop[:5]) == "unknown"  # too few peers


# ----------------------------------------------------------------------------- DB

TODAY = date(2026, 12, 9)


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
        app.dependency_overrides.clear()


def _sessions(n: int) -> list[date]:
    days: list[date] = []
    d = TODAY
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    return sorted(days)


@pytest.fixture()
def market(db_session: Session) -> dict[str, int]:
    """Twelve IDX tickers; T00 trades least and T11 most. Events return their ids by name."""
    db = db_session
    index = Index(code="JCI", name="Jakarta")
    db.add(index)
    db.flush()
    days = _sessions(30)
    tickers: list[Ticker] = []
    for i in range(12):
        t = Ticker(symbol=f"T{i:02d}", index_id=index.id, sector="Financials")
        db.add(t)
        db.flush()
        tickers.append(t)
        for d in days:
            db.add(
                DailyPrice(
                    ticker_id=t.id,
                    date=d,
                    open=100.0,
                    high=100.0,
                    low=100.0,
                    close=100.0,
                    volume=(i + 1) * 1_000_000,
                )
            )
        if 1 <= i <= 10:
            db.add(
                KeyMetric(
                    ticker_id=t.id,
                    observation_date=days[0],
                    market_cap=(i + 1) * 10**12,
                )
            )
    # T00's only market cap is too old to use on the fire date.
    db.add(
        KeyMetric(
            ticker_id=tickers[0].id,
            observation_date=TODAY - timedelta(days=400),
            market_cap=99 * 10**12,
        )
    )

    tri = next(d for d in list_detectors() if d.id == "triangle")
    ids: dict[str, int] = {}

    def event(name: str, t: Ticker, day: date, status: str, ret: float) -> None:
        e = SignalEvent(
            ticker_id=t.id,
            detector_id="triangle",
            detector_version=tri.version,
            params_hash="p",
            dedup_key=name,
            signal_date=day,
            direction="bullish",
            sub_type="ascending",
            entry_price=100.0,
            invalidation_level=90.0,
            target_level=None,
            geometry={},
            context={},
            bucket={},
        )
        db.add(e)
        db.flush()
        db.add(
            SignalOutcome(
                event_id=e.id,
                horizon_bars=20,
                status=status,
                exit_return_pct=ret,
                fee_bps=40.0,
            )
        )
        ids[name] = e.id

    event("least", tickers[0], days[-1], "miss", -1.0)
    event("low_both", tickers[1], days[-1], "miss", -2.0)
    event("middle", tickers[6], days[-1], "hit", 1.0)
    event("most", tickers[11], days[-1], "hit", 3.0)
    event("early", tickers[11], days[5], "hit", 2.0)  # only 6 bars of history by then
    db.commit()
    return ids


def _tiers(db: Session, event_id: int) -> tuple[str | None, str | None]:
    row = db.execute(
        select(SignalEvent.liquidity_tier, SignalEvent.mcap_tier).where(SignalEvent.id == event_id)
    ).one()
    return row.liquidity_tier, row.mcap_tier


def test_assign_tiers_point_in_time_and_frozen(db_session: Session, market) -> None:
    assert assign_event_tiers(db_session) == 5
    db_session.commit()

    assert _tiers(db_session, market["least"]) == ("low", "unknown")  # stale market cap
    assert _tiers(db_session, market["low_both"]) == ("low", "low")
    assert _tiers(db_session, market["middle"]) == ("mid", "mid")
    assert _tiers(db_session, market["most"]) == ("high", "unknown")  # no market cap
    # Six bars before the fire date is not 20, so there is no liquidity tier yet.
    assert _tiers(db_session, market["early"]) == ("unknown", "unknown")

    # Tiers are written once: a second run finds nothing to do and changes nothing.
    assert assign_event_tiers(db_session) == 0
    assert _tiers(db_session, market["middle"]) == ("mid", "mid")


def test_summary_filters_by_tier(client: TestClient, db_session: Session, market) -> None:
    assign_event_tiers(db_session)
    db_session.commit()

    base = {"detector_id": "triangle", "horizon": 20}
    full = client.get("/api/v1/signals/summary", params=base)
    assert full.status_code == 200
    assert full.json()["tiers"] == {}

    high = client.get("/api/v1/signals/summary", params={**base, "liquidity_tier": "high"})
    assert high.status_code == 200
    body = high.json()
    assert body["tiers"] == {"liquidity_tier": "high"}
    assert body["stats"]["n"] == 1
    assert body["stats"]["hits"] == 1

    low = client.get(
        "/api/v1/signals/summary",
        params={**base, "liquidity_tier": "low", "mcap_tier": "low"},
    )
    assert low.json()["stats"]["n"] == 1
    assert low.json()["stats"]["misses"] == 1

    unknown_cap = client.get("/api/v1/signals/summary", params={**base, "mcap_tier": "unknown"})
    assert unknown_cap.json()["stats"]["n"] == 3  # T00 stale, T11 never reported

    bad = client.get("/api/v1/signals/summary", params={**base, "liquidity_tier": "huge"})
    assert bad.status_code == 422


def test_tier_breakdown_suppresses_small_groups(db_session: Session, market) -> None:
    assign_event_tiers(db_session)
    db_session.commit()
    md = tier_breakdown(db_session, detector_ids=["triangle"], horizon=20, n_bootstrap=50)
    assert "### triangle" in md
    assert "| liquidity | low | 2 | n<30 |" in md
    assert "| market cap | unknown | 3 | n<30 |" in md
