"""Market time across timezones, DST, 24-hour assets and zero/null volume (#141)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.config import DEFAULT_MARKET_BAR_FINAL_AFTER, Settings
from app.db.database import get_db
from app.main import app
from app.models import DailyPrice, Index, Ticker
from app.services.data_sync import DataSyncService
from app.sync.market_time import (
    drop_unfinished_bars,
    is_bar_final,
    is_listing_bar_final,
    local_today,
    market_cutoff,
    zone,
)
from indicators.registry import IndicatorRegistry

NY = ZoneInfo("America/New_York")
UTC = timezone.utc


def us_final(bar_date: date, now: datetime) -> bool:
    return is_listing_bar_final(
        bar_date, now, exchange="NASDAQ", asset_class="equity", tz="America/New_York"
    )


# --- cutoffs ------------------------------------------------------------------------------------


def test_market_cutoffs() -> None:
    assert market_cutoff("IDX", "equity") == time(17, 0)
    assert market_cutoff("NASDAQ", "equity") == time(16, 30)
    assert market_cutoff("NYSEARCA", "etf") == time(16, 30)
    assert market_cutoff("HKEX", "equity") == time(16, 40)
    # 24-hour assets and unknown markets: no same-day cutoff.
    assert market_cutoff("NASDAQ", "crypto") is None
    assert market_cutoff(None, "fx") is None
    assert market_cutoff("MARS", "equity") is None


def test_cutoff_setting_merges_and_validates() -> None:
    s = Settings(MARKET_BAR_FINAL_AFTER='{"sgx": "18:00"}')
    assert s.MARKET_BAR_FINAL_AFTER["SGX"] == "18:00"
    assert s.MARKET_BAR_FINAL_AFTER["US_EQ"] == DEFAULT_MARKET_BAR_FINAL_AFTER["US_EQ"]
    assert (
        Settings(MARKET_BAR_FINAL_AFTER="").MARKET_BAR_FINAL_AFTER == DEFAULT_MARKET_BAR_FINAL_AFTER
    )
    with pytest.raises(ValueError, match="HH:MM"):
        Settings(MARKET_BAR_FINAL_AFTER='{"SGX": "late"}')


def test_unknown_timezone_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown timezone"):
        zone("Mars/Olympus")


# --- daylight saving ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("utc_now", "expected"),
    [
        # Summer (EDT, UTC-4): 16:30 ET is 20:30 UTC.
        (datetime(2026, 7, 15, 20, 29, tzinfo=UTC), False),
        (datetime(2026, 7, 15, 20, 30, tzinfo=UTC), True),
    ],
)
def test_us_cutoff_in_summer(utc_now: datetime, expected: bool) -> None:
    assert us_final(date(2026, 7, 15), utc_now) is expected


@pytest.mark.parametrize(
    ("utc_now", "expected"),
    [
        # Winter (EST, UTC-5): 16:30 ET is 21:30 UTC; 20:30 UTC is still before the cutoff.
        (datetime(2026, 1, 15, 20, 30, tzinfo=UTC), False),
        (datetime(2026, 1, 15, 21, 29, tzinfo=UTC), False),
        (datetime(2026, 1, 15, 21, 30, tzinfo=UTC), True),
    ],
)
def test_us_cutoff_in_winter(utc_now: datetime, expected: bool) -> None:
    assert us_final(date(2026, 1, 15), utc_now) is expected


def test_us_date_comes_from_new_york_not_jakarta() -> None:
    # 2026-07-16 08:00 WIB is 2026-07-15 21:00 ET: the 15th bar is final, the 16th is future.
    now = datetime(2026, 7, 16, 1, 0, tzinfo=UTC)
    assert local_today(now, "America/New_York") == date(2026, 7, 15)
    assert us_final(date(2026, 7, 15), now) is True
    assert us_final(date(2026, 7, 16), now) is False


def test_dst_switch_days() -> None:
    # 2026-03-08 (spring forward) and 2026-11-01 (fall back): the cutoff stays 16:30 local.
    assert us_final(date(2026, 3, 8), datetime(2026, 3, 8, 16, 30, tzinfo=NY)) is True
    assert us_final(date(2026, 3, 8), datetime(2026, 3, 8, 16, 29, tzinfo=NY)) is False
    assert us_final(date(2026, 11, 1), datetime(2026, 11, 1, 16, 30, tzinfo=NY)) is True
    assert us_final(date(2026, 11, 1), datetime(2026, 11, 1, 16, 29, tzinfo=NY)) is False


# --- 24-hour assets -----------------------------------------------------------------------------


def test_crypto_bar_final_only_after_utc_midnight() -> None:
    def final(bar: date, now: datetime) -> bool:
        return is_listing_bar_final(bar, now, exchange="CRYPTO", asset_class="crypto", tz="UTC")

    assert final(date(2026, 12, 9), datetime(2026, 12, 9, 23, 59, tzinfo=UTC)) is False
    assert final(date(2026, 12, 9), datetime(2026, 12, 10, 0, 0, tzinfo=UTC)) is True
    # A Jakarta evening is still the same UTC day: not final yet.
    assert (
        final(date(2026, 12, 10), datetime(2026, 12, 10, 22, 0, tzinfo=ZoneInfo("Asia/Jakarta")))
        is False
    )


def test_fx_bar_uses_london_day() -> None:
    def final(bar: date, now: datetime) -> bool:
        return is_listing_bar_final(bar, now, exchange="FX", asset_class="fx", tz="Europe/London")

    # BST (UTC+1): London's day ends at 23:00 UTC.
    assert final(date(2026, 7, 15), datetime(2026, 7, 15, 22, 59, tzinfo=UTC)) is False
    assert final(date(2026, 7, 15), datetime(2026, 7, 15, 23, 0, tzinfo=UTC)) is True


def test_idx_rule_unchanged_without_listing_fields() -> None:
    wib_evening = datetime(2026, 11, 16, 10, 0, tzinfo=UTC)  # 17:00 WIB
    assert is_bar_final(date(2026, 11, 16), wib_evening) is True
    assert (
        is_listing_bar_final(
            date(2026, 11, 16), wib_evening, exchange="IDX", asset_class="equity", tz="Asia/Jakarta"
        )
        is True
    )


def test_drop_unfinished_bars_per_listing() -> None:
    df = pd.DataFrame({"Date": [date(2026, 7, 14), date(2026, 7, 15)], "Close": [1.0, 2.0]})
    now = datetime(2026, 7, 15, 20, 0, tzinfo=UTC)  # 16:00 ET, before the US cutoff
    us = drop_unfinished_bars(
        df, now, exchange="NASDAQ", asset_class="equity", tz="America/New_York"
    )
    assert list(us["Date"]) == [date(2026, 7, 14)]
    # Same instant is 03:00 WIB on the 16th: under the IDX rule both bars are final.
    assert len(drop_unfinished_bars(df, now)) == 2


# --- zero and null volume -----------------------------------------------------------------------


def _bars(volumes: list[float | None]) -> pd.DataFrame:
    n = len(volumes)
    return pd.DataFrame(
        {
            "date": pd.date_range("2026-01-01", periods=n).date,
            "open": [100.0] * n,
            "high": [101.0] * n,
            "low": [99.0] * n,
            "close": [100.0 + i for i in range(n)],
            "volume": volumes,
        }
    )


@pytest.mark.parametrize(
    "volumes",
    [[None] * 5, [0] * 5, [0, 0, 100, None, 50], [None, 10, 0, None, 20]],
)
def test_vwap_survives_zero_and_null_volume(volumes: list[float | None]) -> None:
    vwap = IndicatorRegistry.get("vwap")
    assert vwap is not None
    results = vwap.calculate(_bars(volumes))
    for r in results:
        assert r.value == r.value  # not NaN
        assert r.value not in (float("inf"), float("-inf"))
    if all(not v for v in volumes):
        assert results == []


# --- PostgreSQL ---------------------------------------------------------------------------------


@pytest.fixture()
def db(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


def _us_ticker(db: Session) -> Ticker:
    idx = Index(
        code="SPX",
        name="SPX",
        yfinance_suffix="",
        exchange="NASDAQ",
        currency="USD",
        timezone="America/New_York",
    )
    db.add(idx)
    db.flush()
    t = Ticker(
        symbol="AAPL",
        index_id=idx.id,
        exchange="NASDAQ",
        currency="USD",
        timezone="America/New_York",
    )
    db.add(t)
    db.commit()
    return t


def test_sync_uses_listing_clock(db: Session) -> None:
    t = _us_ticker(db)
    ends: list[str] = []

    def fetch(symbol: str, start: str, end: str, suffix: str) -> pd.DataFrame:
        ends.append(end)
        days = [date(2026, 7, 13), date(2026, 7, 14), date(2026, 7, 15)]
        return pd.DataFrame(
            {
                "Date": days,
                "Open": [10.0, 11.0, 12.0],
                "High": [11.0, 12.0, 13.0],
                "Low": [9.0, 10.0, 11.0],
                "Close": [10.5, 11.5, 12.5],
                "Volume": [0, None, 300],
            }
        )

    # 2026-07-16 03:00 WIB = 2026-07-15 16:00 ET: Jakarta is on the 16th, New York's 15th
    # session closed but its bar is not final until 16:30 ET.
    now = datetime(2026, 7, 15, 20, 0, tzinfo=UTC)
    svc = DataSyncService(db, fetch_bars=fetch, now=lambda: now, fetch_info=lambda s, x: {})
    svc.sync_ticker(t)

    assert ends == ["2026-07-15 23:59:59"]
    stored = db.scalars(
        select(DailyPrice).where(DailyPrice.ticker_id == t.id).order_by(DailyPrice.date)
    ).all()
    assert [p.date for p in stored] == [date(2026, 7, 13), date(2026, 7, 14)]
    assert [p.volume for p in stored] == [0, None]


def test_prices_endpoint_keeps_zero_volume(db: Session) -> None:
    t = _us_ticker(db)
    db.add(
        DailyPrice(ticker_id=t.id, date=date(2026, 7, 13), open=0, high=1, low=0, close=1, volume=0)
    )
    db.add(
        DailyPrice(
            ticker_id=t.id, date=date(2026, 7, 14), open=1, high=1, low=1, close=1, volume=None
        )
    )
    db.commit()

    def _override():
        yield db

    app.dependency_overrides[get_db] = _override
    try:
        r = TestClient(app).get("/api/v1/prices/AAPL")
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert r.status_code == 200, r.text
    rows = {row["date"]: row for row in r.json()["data"]}
    assert rows["2026-07-13"]["volume"] == 0
    assert rows["2026-07-13"]["open"] == 0
    assert rows["2026-07-14"]["volume"] is None
