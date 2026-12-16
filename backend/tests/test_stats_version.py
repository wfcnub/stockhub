"""Tests for #356 backend: /api/v1/stats version and late_macro_series data-health check."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import get_version
from app.db.database import get_db
from app.health.checks import run_data_checks
from app.main import app
from app.models import DailyPrice, Index, MacroObservation, MacroSeries, Ticker

# Wednesday 2026-12-16 07:15 WIB = 2026-12-16 00:15 UTC (and 00:15 Europe/London)
NOW_WED_0715_WIB = datetime(2026, 12, 16, 0, 15, tzinfo=timezone.utc)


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


def _seed_series(db: Session, code: str, frequency: str, latest: date | None) -> None:
    s = MacroSeries(
        code=code,
        name=code,
        source="fred" if code in ("US10Y", "COAL_M") else "yahoo",
        source_symbol=code,
        unit="u",
        frequency=frequency,
    )
    db.add(s)
    db.flush()
    if latest is not None:
        db.add(MacroObservation(series_id=s.id, date=latest, value=1.0))
    db.commit()


def test_stats_endpoint_includes_running_version(client: TestClient) -> None:
    resp = client.get("/api/v1/stats")
    assert resp.status_code == 200
    body = resp.json()
    assert body["version"] == get_version()
    assert isinstance(body["version"], str) and len(body["version"]) > 0


def test_late_macro_series_warns_only_when_more_than_one_session_behind(
    db_session: Session,
) -> None:
    # Expected on Wed 2026-12-16 00:15 UTC:
    # - USDIDR (FX, London midnight passed): expected Tue 2026-12-15.
    #   Showing Fri 2026-12-11 -> 2 weekdays behind (Mon 14, Tue 15) -> WARN.
    # - USDSGD (FX): showing Mon 2026-12-14 -> 1 weekday behind -> OK.
    # - BTC (crypto, 7d/wk, UTC midnight passed): expected Tue 2026-12-15.
    #   Showing Sun 2026-12-13 -> 2 days behind -> WARN.
    # - ETH (crypto): showing Tue 2026-12-15 -> 0 days behind -> OK.
    # - US10Y (FRED, NY prev weekday = Mon 2026-12-14):
    #   Showing Fri 2026-12-11 -> 1 session behind -> OK.
    # - COAL_M (monthly): ignored even if old.
    _seed_series(db_session, "USDIDR", "daily", date(2026, 12, 11))
    _seed_series(db_session, "USDSGD", "daily", date(2026, 12, 14))
    _seed_series(db_session, "BTC", "daily", date(2026, 12, 13))
    _seed_series(db_session, "ETH", "daily", date(2026, 12, 15))
    _seed_series(db_session, "US10Y", "daily", date(2026, 12, 11))
    _seed_series(db_session, "COAL_M", "monthly", date(2026, 10, 1))

    result = run_data_checks(db_session, None, NOW_WED_0715_WIB)
    check = {c["id"]: c for c in result["checks"]}["late_macro_series"]
    assert check["status"] == "warn"
    assert check["count"] == 2
    assert set(check["sample_tickers"]) == {"USDIDR", "BTC"}
    assert "USDIDR 2 (latest 2026-12-11)" in (check["detail"] or "")
    assert "BTC 2 (latest 2026-12-13)" in (check["detail"] or "")


def _seed_idx_bars(db: Session, days: list[date]) -> None:
    index = Index(
        code="JCI",
        name="Jakarta Composite Index",
        yfinance_suffix=".JK",
        exchange="IDX",
        currency="IDR",
        timezone="Asia/Jakarta",
        asset_class="equity",
        is_active=True,
    )
    db.add(index)
    db.flush()
    ticker = Ticker(
        symbol="BBCA",
        name="BBCA",
        index_id=index.id,
        exchange="IDX",
        currency="IDR",
        timezone="Asia/Jakarta",
        asset_class="equity",
        is_active=True,
    )
    db.add(ticker)
    db.flush()
    db.add_all(DailyPrice(ticker_id=ticker.id, date=d, close=100.0) for d in days)
    db.commit()


@pytest.mark.parametrize(
    ("traded", "count"),
    [
        # 24 and 25 Dec are exchange holidays: only Mon 28 Dec is missing, which is normal
        # between the evening price sync and the next morning's data job.
        ([date(2026, 12, 23), date(2026, 12, 28)], 0),
        # The exchange traded on both days, so the index level really is late.
        ([date(2026, 12, 23), date(2026, 12, 24), date(2026, 12, 28)], 1),
    ],
)
def test_exchange_holidays_do_not_make_an_index_level_late(
    db_session: Session, traded: list[date], count: int
) -> None:
    _seed_series(db_session, "JKSE", "daily", date(2026, 12, 23))
    _seed_idx_bars(db_session, traded)
    now = datetime(2026, 12, 28, 11, 0, tzinfo=timezone.utc)  # Monday 18:00 WIB
    check = {c["id"]: c for c in run_data_checks(db_session, None, now)["checks"]}[
        "late_macro_series"
    ]
    assert check["count"] == count
