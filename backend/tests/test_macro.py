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
from app.tools.yfinance import YahooIntraday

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
        self.intraday: dict[str, YahooIntraday] = {}
        self.intraday_calls: list[tuple[str, str, str]] = []

    def fetch_yahoo(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        self.yahoo_calls.append((symbol, start, end))
        value = self.yahoo[symbol]
        if isinstance(value, Exception):
            raise value
        s, e = date.fromisoformat(start), date.fromisoformat(end)
        return value[(value["Date"] >= s) & (value["Date"] < e)].copy()

    def fetch_intraday(self, symbol: str, start: str, end: str) -> YahooIntraday:
        self.intraday_calls.append((symbol, start, end))
        return self.intraday.get(symbol, YahooIntraday())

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
        db,
        fetch_yahoo=src.fetch_yahoo,
        fetch_fred=src.fetch_fred,
        fetch_intraday=src.fetch_intraday,
        now=lambda: now,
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


# --- #254: Yahoo blanks the newest daily close overnight ------------------------------------

WIB = ZoneInfo("Asia/Jakarta")
FRI = date(2026, 12, 11)
THU = date(2026, 12, 10)
SAT_0630 = datetime(2026, 12, 12, 6, 30, tzinfo=WIB)  # the prod macro sync slot


def jkse(*, blank: tuple[date, ...] = (), end: date = FRI) -> pd.DataFrame:
    frame = daily(end, 30, 5000.0)
    frame.loc[frame["Date"].isin(blank), "Close"] = float("nan")
    return frame


def fill_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "app.macro.service"]


def test_blank_newest_close_is_filled_from_regular_market_price(
    db_session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    src = FakeSources()
    src.yahoo["^JKSE"] = jkse(blank=(FRI,))
    src.intraday["^JKSE"] = YahooIntraday(
        market_price=5194.49,
        market_time=datetime(2026, 12, 11, 16, 0, 4, tzinfo=WIB),
        hourly=((datetime(2026, 12, 11, 16, 0, tzinfo=WIB), 5190.0),),
    )
    with caplog.at_level("WARNING", logger="app.macro.service"):
        r = service(db_session, src, SAT_0630).sync_series("JKSE", start="2026-01-01")
    assert r.error is None and r.latest_date == FRI
    assert stored(db_session, "JKSE")[FRI] == 5194.49
    assert stored(db_session, "JKSE")[THU] == 5000.0 + 28
    assert src.intraday_calls == [("^JKSE", "2026-12-07", "2026-12-12")]
    assert any("filled 5194.49 from regularMarketPrice" in m for m in fill_warnings(caplog))


def test_dropped_newest_row_is_filled_too(db_session: Session) -> None:
    # Prod's history() call (auto_adjust=True) drops the blank row instead of returning NaN.
    src = FakeSources()
    src.yahoo["^JKSE"] = jkse(end=THU)
    src.intraday["^JKSE"] = YahooIntraday(
        market_price=5194.49, market_time=datetime(2026, 12, 11, 16, 0, 4, tzinfo=WIB)
    )
    r = service(db_session, src, SAT_0630).sync_series("JKSE", start="2026-01-01")
    assert r.latest_date == FRI and stored(db_session, "JKSE")[FRI] == 5194.49


def test_quote_from_another_date_falls_back_to_the_last_hourly_close(
    db_session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    src = FakeSources()
    src.yahoo["^JKSE"] = jkse(blank=(FRI,))
    src.intraday["^JKSE"] = YahooIntraday(
        market_price=5312.35,
        market_time=datetime(2026, 12, 10, 16, 0, 2, tzinfo=WIB),  # Thursday: mismatch
        hourly=(
            (datetime(2026, 12, 10, 16, 0, tzinfo=WIB), 5312.35),
            (datetime(2026, 12, 11, 16, 0, tzinfo=WIB), 5194.49),
            (datetime(2026, 12, 11, 15, 0, tzinfo=WIB), 5201.13),
        ),
    )
    with caplog.at_level("WARNING", logger="app.macro.service"):
        r = service(db_session, src, SAT_0630).sync_series("JKSE", start="2026-01-01")
    assert r.latest_date == FRI and stored(db_session, "JKSE")[FRI] == 5194.49
    assert any("filled 5194.49 from last 1h close" in m for m in fill_warnings(caplog))


def test_date_mismatch_without_hourly_bars_skips_the_bar(
    db_session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    src = FakeSources()
    src.yahoo["^JKSE"] = jkse(blank=(FRI,))
    src.intraday["^JKSE"] = YahooIntraday(
        market_price=5312.35,
        market_time=datetime(2026, 12, 10, 16, 0, 2, tzinfo=WIB),
        hourly=((datetime(2026, 12, 10, 16, 0, tzinfo=WIB), 5312.35),),
    )
    with caplog.at_level("WARNING", logger="app.macro.service"):
        r = service(db_session, src, SAT_0630).sync_series("JKSE", start="2026-01-01")
    assert r.error is None and r.latest_date == THU
    assert FRI not in stored(db_session, "JKSE")
    assert any("2026-12-11 has no close" in m and "skipped" in m for m in fill_warnings(caplog))


def test_older_blank_bar_is_skipped_with_a_warning(
    db_session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    src = FakeSources()
    src.yahoo["^JKSE"] = jkse(blank=(date(2026, 12, 9),))
    with caplog.at_level("WARNING", logger="app.macro.service"):
        r = service(db_session, src, SAT_0630).sync_series("JKSE", start="2026-01-01")
    assert r.latest_date == FRI
    assert date(2026, 12, 9) not in stored(db_session, "JKSE")
    assert src.intraday_calls == []  # the newest bar is fine: no extra request
    assert any("2026-12-09 has no close" in m for m in fill_warnings(caplog))


def test_unfinished_or_holiday_bars_are_not_filled(
    db_session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    src = FakeSources()
    src.yahoo["^JKSE"] = jkse(blank=(FRI,))
    src.intraday["^JKSE"] = YahooIntraday(
        market_price=5201.0, market_time=datetime(2026, 12, 11, 15, 0, tzinfo=WIB)
    )
    intraday = datetime(2026, 12, 11, 15, 30, tzinfo=WIB)  # before the 17:00 cutoff
    r = service(db_session, src, intraday).sync_series("JKSE", start="2026-01-01")
    assert r.latest_date == THU and src.intraday_calls == []

    # Friday a holiday: no row, and Yahoo's last quote is Thursday's. Nothing is invented.
    src.yahoo["^JKSE"] = jkse(end=THU)
    src.intraday["^JKSE"] = YahooIntraday(
        market_price=5028.0, market_time=datetime(2026, 12, 10, 16, 0, tzinfo=WIB)
    )
    with caplog.at_level("WARNING", logger="app.macro.service"):
        r = service(db_session, src, SAT_0630).sync_series("JKSE")
    assert r.latest_date == THU and FRI not in stored(db_session, "JKSE")
    assert len(src.intraday_calls) == 1 and fill_warnings(caplog) == []


def test_quotes_after_the_cutoff_are_not_that_days_close(db_session: Session) -> None:
    # COMEX gold reopens at 18:00 New York under the same calendar date; that quote belongs to
    # the next session, so the fallback takes the last hourly close before the cutoff.
    src = FakeSources()
    src.yahoo["GC=F"] = daily(THU, 30, 2600.0)
    src.intraday["GC=F"] = YahooIntraday(
        market_price=2700.0,
        market_time=datetime(2026, 12, 11, 19, 30, tzinfo=NY),
        hourly=(
            (datetime(2026, 12, 11, 16, 0, tzinfo=NY), 2650.0),
            (datetime(2026, 12, 11, 19, 0, tzinfo=NY), 2700.0),
        ),
    )
    now = datetime(2026, 12, 11, 20, 0, tzinfo=NY)
    r = service(db_session, src, now).sync_series("GOLD", start="2026-01-01")
    assert r.latest_date == FRI and stored(db_session, "GOLD")[FRI] == 2650.0


def test_moving_round_the_clock_bar_never_asks_for_intraday(db_session: Session) -> None:
    # At 06:30 WIB (23:30 London), Friday's FX bar is still moving and Thursday is already present.
    src = FakeSources()
    frame = daily(FRI, 30, 16000.0, weekdays_only=False)
    frame.loc[frame["Date"] == FRI, "Close"] = float("nan")
    src.yahoo["IDR=X"] = frame
    r = service(db_session, src, SAT_0630).sync_series("USDIDR", start="2026-01-01")
    assert r.latest_date == THU and src.intraday_calls == []


# --- #356: 07:15 WIB run sees a moving bar after a blank/missing final day ------------------

JST = ZoneInfo("Asia/Tokyo")
LON = ZoneInfo("Europe/London")
UTC = ZoneInfo("UTC")
TUE_15 = date(2026, 12, 15)
WED_16 = date(2026, 12, 16)
THU_17 = date(2026, 12, 17)
THU_0715 = datetime(2026, 12, 17, 7, 15, tzinfo=WIB)  # 00:15 UTC, 09:15 JST, 00:15 London


def _with_moving_day(
    end: date,
    n: int,
    base: float,
    *,
    mode: str,
    moving_day: date,
    moving_close: float,
    weekdays_only: bool = True,
) -> pd.DataFrame:
    frame = daily(end, n, base, weekdays_only=weekdays_only)
    if mode == "blank":
        frame.loc[frame["Date"] == end, "Close"] = float("nan")
    elif mode == "missing":
        frame = frame[frame["Date"] != end].copy()
    else:
        raise ValueError(mode)
    moving = pd.DataFrame({"Date": [moving_day], "Close": [moving_close], "Volume": [0]})
    return pd.concat([frame, moving], ignore_index=True)


@pytest.mark.parametrize("mode", ["blank", "missing"])
def test_n225_at_0715_wib_ignores_moving_bar_and_fills_final_day(
    db_session: Session, mode: str
) -> None:
    src = FakeSources()
    src.yahoo["^N225"] = _with_moving_day(
        WED_16, 30, 57000.0, mode=mode, moving_day=THU_17, moving_close=58100.0
    )
    src.intraday["^N225"] = YahooIntraday(
        market_price=58100.0,
        market_time=datetime(2026, 12, 17, 9, 15, tzinfo=JST),  # Thursday moving quote
        hourly=(
            (datetime(2026, 12, 16, 14, 0, tzinfo=JST), 57900.0),
            (datetime(2026, 12, 16, 15, 0, tzinfo=JST), 58033.11),
            (datetime(2026, 12, 17, 9, 0, tzinfo=JST), 58100.0),
        ),
    )
    r = service(db_session, src, THU_0715).sync_series("N225", start="2026-01-01")
    assert r.error is None and r.latest_date == WED_16
    obs = stored(db_session, "N225")
    assert obs[WED_16] == 58033.11 and THU_17 not in obs
    assert src.intraday_calls == [("^N225", "2026-12-12", "2026-12-17")]


@pytest.mark.parametrize("mode", ["blank", "missing"])
def test_btc_at_0715_wib_fills_from_final_hour_only(db_session: Session, mode: str) -> None:
    src = FakeSources()
    src.yahoo["BTC-USD"] = _with_moving_day(
        WED_16,
        30,
        43000.0,
        mode=mode,
        moving_day=THU_17,
        moving_close=44100.0,
        weekdays_only=False,
    )
    src.intraday["BTC-USD"] = YahooIntraday(
        market_price=44500.0,
        market_time=datetime(2026, 12, 16, 23, 30, tzinfo=UTC),  # ignored for 24h series
        hourly=(
            (datetime(2026, 12, 16, 22, 0, tzinfo=UTC), 43900.0),
            (datetime(2026, 12, 16, 23, 0, tzinfo=UTC), 43988.54),
            (datetime(2026, 12, 17, 0, 0, tzinfo=UTC), 44100.0),
        ),
    )
    r = service(db_session, src, THU_0715).sync_series("BTC", start="2026-01-01")
    assert r.error is None and r.latest_date == WED_16
    obs = stored(db_session, "BTC")
    assert obs[WED_16] == 43988.54 and THU_17 not in obs


@pytest.mark.parametrize("mode", ["blank", "missing"])
def test_fx_at_0715_wib_fills_from_final_hour_only(db_session: Session, mode: str) -> None:
    src = FakeSources()
    src.yahoo["IDR=X"] = _with_moving_day(
        WED_16, 30, 16000.0, mode=mode, moving_day=THU_17, moving_close=16100.0
    )
    src.intraday["IDR=X"] = YahooIntraday(
        market_price=16150.0,
        market_time=datetime(2026, 12, 16, 23, 30, tzinfo=LON),  # ignored for 24h series
        hourly=(
            (datetime(2026, 12, 16, 22, 0, tzinfo=LON), 16040.0),
            (datetime(2026, 12, 16, 23, 0, tzinfo=LON), 16055.0),
            (datetime(2026, 12, 17, 0, 0, tzinfo=LON), 16100.0),
        ),
    )
    r = service(db_session, src, THU_0715).sync_series("USDIDR", start="2026-01-01")
    assert r.error is None and r.latest_date == WED_16
    obs = stored(db_session, "USDIDR")
    assert obs[WED_16] == 16055.0 and THU_17 not in obs


@pytest.mark.parametrize(
    ("code", "symbol", "tz", "weekdays_only"),
    [
        ("BTC", "BTC-USD", UTC, False),
        ("USDIDR", "IDR=X", LON, True),
    ],
)
def test_round_the_clock_skips_when_final_hour_is_missing(
    db_session: Session,
    caplog: pytest.LogCaptureFixture,
    code: str,
    symbol: str,
    tz: ZoneInfo,
    weekdays_only: bool,
) -> None:
    src = FakeSources()
    src.yahoo[symbol] = _with_moving_day(
        WED_16,
        30,
        100.0,
        mode="blank",
        moving_day=THU_17,
        moving_close=105.0,
        weekdays_only=weekdays_only,
    )
    src.intraday[symbol] = YahooIntraday(
        market_price=104.0,
        market_time=datetime(2026, 12, 16, 22, 30, tzinfo=tz),
        hourly=(
            (datetime(2026, 12, 16, 21, 0, tzinfo=tz), 101.0),
            (datetime(2026, 12, 16, 22, 0, tzinfo=tz), 102.0),  # 23:00 hour missing
            (datetime(2026, 12, 17, 0, 0, tzinfo=tz), 105.0),
        ),
    )
    with caplog.at_level("WARNING", logger="app.macro.service"):
        r = service(db_session, src, THU_0715).sync_series(code, start="2026-01-01")
    assert r.error is None and r.latest_date == TUE_15
    assert WED_16 not in stored(db_session, code)
    assert any("no final hour" in m for m in fill_warnings(caplog))


def test_tokyo_holiday_at_0715_wib_is_not_filled(
    db_session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    # Wednesday 16 Dec is a Tokyo holiday: Yahoo omits it and returns Thursday's moving bar.
    src = FakeSources()
    src.yahoo["^N225"] = _with_moving_day(
        WED_16, 30, 57000.0, mode="missing", moving_day=THU_17, moving_close=58100.0
    )
    src.intraday["^N225"] = YahooIntraday(
        market_price=58100.0,
        market_time=datetime(2026, 12, 17, 9, 15, tzinfo=JST),
        hourly=(
            (datetime(2026, 12, 15, 15, 0, tzinfo=JST), 57028.0),
            (datetime(2026, 12, 17, 9, 0, tzinfo=JST), 58100.0),
        ),
    )
    with caplog.at_level("WARNING", logger="app.macro.service"):
        r = service(db_session, src, THU_0715).sync_series("N225", start="2026-01-01")
    assert r.error is None and r.latest_date == TUE_15
    obs = stored(db_session, "N225")
    assert WED_16 not in obs and THU_17 not in obs
    assert len(src.intraday_calls) == 1 and fill_warnings(caplog) == []


def test_weekend_at_0715_wib_fills_crypto_saturday_but_not_fx_or_n225(
    db_session: Session,
) -> None:
    fri_18 = date(2026, 12, 18)
    sat_19 = date(2026, 12, 19)
    sun_20 = date(2026, 12, 20)
    sun_0715 = datetime(2026, 12, 20, 7, 15, tzinfo=WIB)  # 00:15 UTC/London, 09:15 JST

    src = FakeSources()
    src.yahoo["BTC-USD"] = _with_moving_day(
        sat_19,
        30,
        44000.0,
        mode="missing",
        moving_day=sun_20,
        moving_close=44300.0,
        weekdays_only=False,
    )
    src.intraday["BTC-USD"] = YahooIntraday(
        hourly=(
            (datetime(2026, 12, 19, 23, 0, tzinfo=UTC), 44210.5),
            (datetime(2026, 12, 20, 0, 0, tzinfo=UTC), 44300.0),
        ),
    )
    src.yahoo["IDR=X"] = daily(fri_18, 30, 16000.0)
    src.yahoo["^N225"] = daily(fri_18, 30, 57000.0)

    svc = service(db_session, src, sun_0715)
    btc = svc.sync_series("BTC", start="2026-01-01")
    assert btc.error is None and btc.latest_date == sat_19
    assert stored(db_session, "BTC")[sat_19] == 44210.5 and sun_20 not in stored(db_session, "BTC")

    src.intraday_calls.clear()
    fx = svc.sync_series("USDIDR", start="2026-01-01")
    n225 = svc.sync_series("N225", start="2026-01-01")
    assert fx.error is None and fx.latest_date == fri_18
    assert n225.error is None and n225.latest_date == fri_18
    assert src.intraday_calls == []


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
