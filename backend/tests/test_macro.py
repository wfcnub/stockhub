"""Macro and cross-asset series (#143): FRED parsing, sync rules and the read API.

The sync and API tests run against PostgreSQL (TEST_DATABASE_URL) with fake sources.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.macro.__main__ import main as macro_cli
from app.macro.series import SERIES, SERIES_BY_CODE, get_series
from app.macro.service import MacroSyncService
from app.main import app
from app.models import MacroObservation, MacroSeries
from app.tools.fred import parse_fred_csv

NY = ZoneInfo("America/New_York")
TODAY = date(2026, 11, 16)  # Monday


def test_registry_is_consistent() -> None:
    assert len(SERIES_BY_CODE) == len(SERIES)
    assert {"USDIDR", "DXY", "GOLD", "BRENT", "BTC", "ETH", "US10Y", "VIX"} <= set(SERIES_BY_CODE)
    assert get_series(" usdidr ").source_symbol == "IDR=X"
    assert get_series("US10Y").source == "fred"
    with pytest.raises(KeyError, match="unknown macro series"):
        get_series("ID10Y")  # documented gap


def test_parse_fred_csv() -> None:
    text = "observation_date,DGS10\n2026-11-25,4.85\n2026-11-26,\n2026-11-27,.\n2026-11-30,4.93\n"
    assert parse_fred_csv(text, "DGS10") == [(date(2026, 11, 25), 4.85), (date(2026, 11, 30), 4.93)]
    with pytest.raises(ValueError, match="header"):
        parse_fred_csv("<!DOCTYPE html>", "DGS10")


def test_cli_rejects_unknown_series(capsys: pytest.CaptureFixture[str]) -> None:
    assert macro_cli(["sync", "--series", "NOPE"]) == 1
    assert "unknown macro series" in capsys.readouterr().out


# --- sync against PostgreSQL -----------------------------------------------------------------


def daily(end: date, n: int, base: float, *, weekdays_only: bool = True) -> pd.DataFrame:
    days: list[date] = []
    d = end
    while len(days) < n:
        if not weekdays_only or d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    days.reverse()
    return pd.DataFrame({"Date": days, "Close": [base + i for i in range(n)], "Volume": 0})


class FakeSources:
    def __init__(self) -> None:
        self.yahoo: dict[str, pd.DataFrame | Exception] = {}
        self.fred: dict[str, list[tuple[date, float]]] = {}
        self.yahoo_calls: list[tuple[str, str, str]] = []
        self.fred_calls: list[tuple[str, str]] = []

    def fetch_yahoo(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        self.yahoo_calls.append((symbol, start, end))
        value = self.yahoo[symbol]
        if isinstance(value, Exception):
            raise value
        s, e = date.fromisoformat(start), date.fromisoformat(end)
        return value[(value["Date"] >= s) & (value["Date"] < e)].copy()

    def fetch_fred(self, series_id: str, start: str) -> list[tuple[date, float]]:
        self.fred_calls.append((series_id, start))
        s = date.fromisoformat(start)
        return [(d, v) for d, v in self.fred[series_id] if d >= s]


@pytest.fixture()
def db_session(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


def service(db: Session, src: FakeSources, now: datetime) -> MacroSyncService:
    return MacroSyncService(
        db, fetch_yahoo=src.fetch_yahoo, fetch_fred=src.fetch_fred, now=lambda: now
    )


def stored(db: Session, code: str) -> dict[date, float]:
    rows = db.execute(
        select(MacroObservation.date, MacroObservation.value)
        .join(MacroSeries)
        .where(MacroSeries.code == code)
        .order_by(MacroObservation.date)
    ).all()
    return {d: v for d, v in rows}


def test_todays_bar_waits_for_the_series_cutoff(db_session: Session) -> None:
    src = FakeSources()
    src.yahoo["^VIX"] = daily(TODAY, 30, 15.0)
    src.yahoo["BTC-USD"] = daily(TODAY, 30, 40_000.0, weekdays_only=False)

    intraday = datetime(2026, 11, 16, 16, 0, tzinfo=NY)  # 21:00 UTC: VIX not final yet
    r = service(db_session, src, intraday).sync_series("VIX", start="2026-01-01")
    assert r.error is None and r.latest_date == TODAY - timedelta(days=3)  # Friday
    assert TODAY not in stored(db_session, "VIX")
    assert src.yahoo_calls[-1] == ("^VIX", "2026-01-01", "2026-11-17")

    btc = service(db_session, src, intraday).sync_series("BTC", start="2026-01-01")
    assert btc.latest_date == TODAY - timedelta(days=1)  # UTC day of the 16th still open
    assert date(2026, 11, 15) in stored(db_session, "BTC")  # weekends count for crypto

    after = datetime(2026, 11, 16, 17, 30, tzinfo=NY)
    r = service(db_session, src, after).sync_series("VIX")
    assert r.latest_date == TODAY and r.written == 1
    assert stored(db_session, "VIX")[TODAY] == 15.0 + 29


def test_rerun_is_idempotent_and_picks_up_revisions(db_session: Session, monkeypatch) -> None:
    from app.config import settings

    monkeypatch.setattr(settings, "MACRO_REFETCH_DAYS", 10)
    src = FakeSources()
    obs = [(TODAY - timedelta(days=i), 4.0 + i / 100) for i in range(40, 0, -1)]
    src.fred["DGS10"] = obs
    now = datetime(2026, 11, 16, 20, 0, tzinfo=NY)
    svc = service(db_session, src, now)

    first = svc.sync_series("US10Y", start="2026-01-01")
    assert first.written == 40 and first.error is None
    assert svc.sync_series("US10Y").written == 0
    last = obs[-1][0]
    assert src.fred_calls[-1] == ("DGS10", (last - timedelta(days=10)).isoformat())

    src.fred["DGS10"] = obs[:-1] + [(last, 9.99)]
    assert svc.sync_series("US10Y").written == 1
    assert stored(db_session, "US10Y")[last] == 9.99


def test_one_failing_series_never_stops_the_others(db_session: Session) -> None:
    src = FakeSources()
    for d in SERIES:
        if d.source == "yahoo":
            src.yahoo[d.source_symbol] = daily(TODAY, 10, 100.0, weekdays_only=False)
        else:
            src.fred[d.source_symbol] = [(TODAY - timedelta(days=5), 1.0)]
    src.yahoo["BZ=F"] = RuntimeError("Too Many Requests")
    src.yahoo["GC=F"] = daily(TODAY, 0, 1.0)  # empty answer counts as a failure

    now = datetime(2026, 11, 17, 12, 0, tzinfo=NY)
    results = {r.code: r for r in service(db_session, src, now).sync_all()}
    assert set(results) == {d.code for d in SERIES}
    assert "Too Many Requests" in (results["BRENT"].error or "")
    assert "no observations" in (results["GOLD"].error or "")
    assert all(r.error is None for c, r in results.items() if c not in {"BRENT", "GOLD"})
    rows = {r.code: r for r in db_session.scalars(select(MacroSeries))}
    assert rows["BRENT"].last_error and rows["BRENT"].last_synced_at is None
    assert rows["USDIDR"].last_error is None and rows["USDIDR"].last_synced_at is not None

    # An inactive series is skipped by a full run but can still be asked for by name.
    rows["ETH"].is_active = False
    db_session.commit()
    again = {r.code for r in service(db_session, src, now).sync_all()}
    assert "ETH" not in again
    assert [r.code for r in service(db_session, src, now).sync_all(["eth"])] == ["ETH"]


# --- API -------------------------------------------------------------------------------------


@pytest.fixture()
def client(db_session: Session) -> Iterator[TestClient]:
    def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_api_lists_series_and_observations(client: TestClient, db_session: Session) -> None:
    assert client.get("/api/v1/macro/series").json() == {"total": 0, "data": []}
    assert "not synced yet" in client.get("/api/v1/macro/series/USDIDR").json()["detail"]

    src = FakeSources()
    src.yahoo["IDR=X"] = daily(TODAY, 5, 16_000.0)
    now = datetime(2026, 11, 17, 12, 0, tzinfo=NY)
    service(db_session, src, now).sync_series("USDIDR", start="2026-01-01")

    body = client.get("/api/v1/macro/series").json()
    assert body["total"] == 1
    s = body["data"][0]
    assert (s["code"], s["source"], s["source_symbol"], s["frequency"]) == (
        "USDIDR",
        "yahoo",
        "IDR=X",
        "daily",
    )
    assert (s["latest_date"], s["latest_value"], s["observation_count"]) == (
        TODAY.isoformat(),
        16_004.0,
        5,
    )

    one = client.get(
        "/api/v1/macro/series/usdidr", params={"start_date": "2026-11-12", "end_date": "2026-11-13"}
    ).json()
    assert one["count"] == 2 and [o["date"] for o in one["data"]] == ["2026-11-12", "2026-11-13"]
    assert one["series"]["code"] == "USDIDR"
    assert client.get("/api/v1/macro/series/NOPE").status_code == 404
    assert db_session.scalar(select(func.count()).select_from(MacroObservation)) == 5


def _store_fx(db: Session, values: dict[str, list[tuple[date, float]]]) -> None:
    src = FakeSources()
    svc = service(db, src, datetime(2026, 11, 20, 12, 0, tzinfo=NY))
    for code, obs in values.items():
        d = get_series(code)
        src.yahoo[d.source_symbol] = pd.DataFrame(
            {"Date": [o[0] for o in obs], "Close": [o[1] for o in obs], "Volume": 0}
        )
        assert svc.sync_series(code, start="2026-01-01").error is None


def test_fx_rates_cross_and_dates(client: TestClient, db_session: Session) -> None:
    d1, d2 = date(2026, 11, 12), date(2026, 11, 13)
    _store_fx(
        db_session,
        {"USDIDR": [(d1, 16_000.0), (d2, 16_200.0)], "USDSGD": [(d1, 1.25)]},
    )

    body = client.get("/api/v1/fx/rates", params={"base": "idr", "quotes": "USD,SGD"}).json()
    assert body["base"] == "IDR" and body["source"] == "yahoo"
    assert body["date"] == "2026-11-13"  # newest observation used (#247)
    assert body["rates"]["USD"] == pytest.approx(1 / 16_200)
    assert body["rates"]["SGD"] == pytest.approx(1.25 / 16_200)
    assert body["dates"] == {"USD": "2026-11-13", "SGD": "2026-11-12"}
    assert body["as_of"] == "2026-11-12"

    usd = client.get("/api/v1/fx/rates", params={"quotes": "IDR,USD"}).json()
    assert usd["base"] == "USD" and usd["rates"] == {"IDR": 16_200.0, "USD": 1.0}
    assert usd["dates"] == {"IDR": "2026-11-13", "USD": "2026-11-13"}  # identity dated (#256)

    past = client.get(
        "/api/v1/fx/rates", params={"base": "USD", "quotes": "IDR", "date": "2026-11-12"}
    ).json()
    assert past["rates"]["IDR"] == 16_000.0 and past["date"] == "2026-11-12"

    r = client.get(
        "/api/v1/fx/rates", params={"base": "USD", "quotes": "IDR", "date": "2026-11-01"}
    )
    assert r.status_code == 404 and "IDR" in r.json()["detail"]
    r = client.get("/api/v1/fx/rates", params={"base": "IDR"})  # default quotes need HKD etc.
    assert r.status_code == 404 and "HKD" in r.json()["detail"]
    assert client.get("/api/v1/fx/rates", params={"base": "EUR"}).status_code == 400
    assert client.get("/api/v1/fx/rates", params={"quotes": "USD,XXX"}).status_code == 400
    assert client.get("/api/v1/fx/rates", params={"quotes": " , "}).status_code == 400

    # #247: quote= is an alias of quotes= (merged), not silently ignored.
    one = client.get("/api/v1/fx/rates", params={"base": "USD", "quote": "IDR"}).json()
    assert one["rates"] == {"IDR": 16_200.0} and one["date"] == "2026-11-13"
    both = client.get(
        "/api/v1/fx/rates", params={"base": "IDR", "quotes": "USD", "quote": "SGD,usd"}
    ).json()
    assert set(both["rates"]) == {"USD", "SGD"}
    assert client.get("/api/v1/fx/rates", params={"quote": "XXX"}).status_code == 400
    same = client.get("/api/v1/fx/rates", params={"base": "USD", "quote": "USD"}).json()
    assert same["rates"] == {"USD": 1.0}
    # #256: the identity rate takes the newest stored FX observation, not null.
    assert same["date"] == same["as_of"] == "2026-11-13"
    assert same["dates"] == {"USD": "2026-11-13"}
    then = client.get(
        "/api/v1/fx/rates", params={"base": "USD", "quote": "USD", "date": "2026-11-12"}
    ).json()
    assert then["date"] == "2026-11-12" and then["dates"] == {"USD": "2026-11-12"}
