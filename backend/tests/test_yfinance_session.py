"""yfinance tools: one shared HTTP session per process, one retry for company info (#73).

yfinance keeps a single process-wide session, cookie and crumb. A fresh session per call swaps
it under the other worker threads, and Yahoo answers the stale crumb with 401. The fake
yfinance below reproduces that: its `info` returns nothing when another thread replaced the
session between building the Ticker and reading `info`. No network.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import pytest

from app.tools import yfinance as yft


class FakeYfData:
    """Stands in for yfinance's YfData singleton: one session shared by all tickers."""

    lock = threading.Lock()
    session: object | None = None
    ticker_sessions: list[object] = []
    info_calls: list[str] = []
    info_by_symbol: dict[str, list[dict]] = {}  # symbol -> answers, last one repeats
    raise_on_info: Exception | None = None

    @classmethod
    def reset(cls) -> None:
        cls.session = None
        cls.ticker_sessions = []
        cls.info_calls = []
        cls.info_by_symbol = {}
        cls.raise_on_info = None


class FakeTicker:
    def __init__(self, symbol: str, session: object = None) -> None:
        self.symbol = symbol
        self._session = session
        with FakeYfData.lock:
            FakeYfData.session = session  # what SingletonMeta does with a passed session
            FakeYfData.ticker_sessions.append(session)

    @property
    def info(self) -> dict:
        time.sleep(0.002)  # give other threads the chance to swap the shared session
        with FakeYfData.lock:
            FakeYfData.info_calls.append(self.symbol)
            swapped = FakeYfData.session is not self._session
            answers = FakeYfData.info_by_symbol.get(self.symbol)
            index = FakeYfData.info_calls.count(self.symbol) - 1
        if FakeYfData.raise_on_info is not None:
            raise FakeYfData.raise_on_info
        if swapped:
            return {}  # HTTP 401 Invalid Crumb: yfinance logs it and returns nothing
        if answers is not None:
            return dict(answers[min(index, len(answers) - 1)])
        return {"longName": f"PT {self.symbol} Tbk", "sector": "Financial Services"}

    def history(self, start=None, end=None) -> pd.DataFrame:
        time.sleep(0.002)
        index = pd.DatetimeIndex(["2026-12-01"], name="Date")
        return pd.DataFrame(
            {"Open": [1.0], "High": [2.0], "Low": [0.5], "Close": [1.5], "Volume": [10],
             "Dividends": [0.0]},
            index=index,
        )  # fmt: skip


class FakeSession:
    created = 0
    lock = threading.Lock()

    def __init__(self, **kwargs: object) -> None:
        time.sleep(0.005)  # a slow constructor widens any creation race
        with FakeSession.lock:
            FakeSession.created += 1


@pytest.fixture(autouse=True)
def fake_yfinance(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[float]]:
    FakeYfData.reset()
    FakeSession.created = 0
    yft._reset_session()
    yft._reset_info_memory()
    sleeps: list[float] = []
    monkeypatch.setattr(yft.yf, "Ticker", FakeTicker)
    monkeypatch.setattr(yft.requests, "Session", FakeSession)
    monkeypatch.setattr(yft, "configure_cache", lambda *a, **k: "/nonexistent")
    # the retry pause is recorded, not slept (the fakes use time.sleep for their own timing)
    real_sleep = time.sleep
    monkeypatch.setattr(
        yft.time, "sleep", lambda s: sleeps.append(s) if s >= 0.1 else real_sleep(s)
    )
    yield sleeps
    yft._reset_session()
    yft._reset_info_memory()


def test_get_session_creates_exactly_one_session_under_contention() -> None:
    with ThreadPoolExecutor(max_workers=16) as pool:
        sessions = list(pool.map(lambda _: yft.get_session(), range(64)))
    assert FakeSession.created == 1
    assert all(s is sessions[0] for s in sessions)


def test_concurrent_info_and_history_calls_share_one_session() -> None:
    symbols = [f"SYM{i}" for i in range(24)]

    def work(symbol: str):
        info = yft.fetch_company_info(symbol, ".JK")
        bars = yft.download_stock_data(symbol, "2026-11-01", "2026-12-02", ".JK")
        return info, bars

    with ThreadPoolExecutor(max_workers=4) as pool:  # SYNC_WORKERS default
        results = list(pool.map(work, symbols * 3))

    assert FakeSession.created == 1
    assert len({id(s) for s in FakeYfData.ticker_sessions}) == 1
    for (info, bars), symbol in zip(results, symbols * 3):
        assert info["longName"] == f"PT {symbol}.JK Tbk"  # never a swapped-session (401) answer
        assert list(bars["Date"]) == [pd.Timestamp("2026-12-01").date()]
        assert "Dividends" not in bars.columns
    assert FakeYfData.info_calls.count("SYM0.JK") == 3  # no retries were needed


def test_a_session_per_call_would_lose_names_under_threads() -> None:
    """Documents the bug: the same fake with a new session per call returns nothing."""

    def old_style(symbol: str) -> dict:
        return dict(FakeTicker(f"{symbol}.JK", session=object()).info)

    with ThreadPoolExecutor(max_workers=8) as pool:
        infos = list(pool.map(old_style, [f"S{i}" for i in range(64)]))
    assert sum(1 for info in infos if not info) > 0


def test_info_without_a_name_is_retried_once_after_a_pause(fake_yfinance) -> None:
    FakeYfData.info_by_symbol = {"BBCA.JK": [{}, {"longName": "PT Bank Central Asia Tbk"}]}
    info = yft.fetch_company_info("BBCA", ".JK")
    assert info["longName"] == "PT Bank Central Asia Tbk"
    assert FakeYfData.info_calls == ["BBCA.JK", "BBCA.JK"]
    assert fake_yfinance == [yft.INFO_RETRY_PAUSE_SECONDS]


def test_a_name_on_the_first_try_is_not_retried(fake_yfinance) -> None:
    FakeYfData.info_by_symbol = {"BBCA.JK": [{"shortName": "Bank Central Asia Tbk"}]}
    assert yft.fetch_company_info("BBCA", ".JK")["shortName"]
    assert FakeYfData.info_calls == ["BBCA.JK"]
    assert fake_yfinance == []


def test_symbol_without_company_info_costs_one_retry_per_process(fake_yfinance) -> None:
    FakeYfData.info_by_symbol = {"WSKT.JK": [{"trailingPegRatio": None}]}  # Yahoo's 404 answer
    assert not yft._has_name(yft.fetch_company_info("WSKT", ".JK"))
    assert FakeYfData.info_calls == ["WSKT.JK", "WSKT.JK"]  # first try + exactly one retry
    assert not yft._has_name(yft.fetch_company_info("WSKT", ".JK"))
    assert FakeYfData.info_calls == ["WSKT.JK"] * 3  # remembered: a single attempt, no retry
    assert fake_yfinance == [yft.INFO_RETRY_PAUSE_SECONDS]  # only the first call paused


def test_a_remembered_symbol_is_still_picked_up_when_yahoo_recovers() -> None:
    FakeYfData.info_by_symbol = {"BBCA.JK": [{}, {}, {"longName": "PT Bank Central Asia Tbk"}]}
    assert not yft._has_name(yft.fetch_company_info("BBCA", ".JK"))  # tries 1 and 2 (retry)
    assert yft.fetch_company_info("BBCA", ".JK")["longName"]  # try 3, no retry needed


def test_network_errors_still_raise_without_a_retry(fake_yfinance) -> None:
    FakeYfData.raise_on_info = ConnectionError("down")
    with pytest.raises(ConnectionError):
        yft.fetch_company_info("BBCA", ".JK")
    assert FakeYfData.info_calls == ["BBCA.JK"] and fake_yfinance == []


def test_symbols_are_joined_with_the_exchange_suffix() -> None:
    yft.fetch_company_info("BBCA", ".JK")
    yft.fetch_company_info("AAPL")
    assert FakeYfData.info_calls == ["BBCA.JK", "AAPL"]


def test_download_retries_on_sqlite_database_is_locked(
    fake_yfinance, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3

    import peewee

    attempts = 0
    orig_history = FakeTicker.history

    def flaky_history(self, start=None, end=None) -> pd.DataFrame:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise peewee.OperationalError("database is locked")
        if attempts == 2:
            raise sqlite3.OperationalError("database is locked")
        return orig_history(self, start=start, end=end)

    monkeypatch.setattr(FakeTicker, "history", flaky_history)

    df = yft.download_stock_data("AADI", "2026-11-01", "2026-12-09", ".JK")
    assert len(df) == 1
    assert attempts == 3
    assert fake_yfinance == list(yft.SQLITE_LOCK_BACKOFF_SECONDS[:2])


def test_fetch_company_info_retries_on_sqlite_database_is_locked(
    fake_yfinance, monkeypatch: pytest.MonkeyPatch
) -> None:
    import peewee

    attempts = 0

    class FlakyInfoTicker(FakeTicker):
        @property
        def info(self) -> dict:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise peewee.OperationalError("database is locked")
            return {"longName": "PT Adaro Andalan Indonesia Tbk"}

    monkeypatch.setattr(yft.yf, "Ticker", FlakyInfoTicker)

    info = yft.fetch_company_info("AADI", ".JK")
    assert info["longName"] == "PT Adaro Andalan Indonesia Tbk"
    assert attempts == 2
    assert fake_yfinance == [yft.SQLITE_LOCK_BACKOFF_SECONDS[0]]


def test_sqlite_lock_retry_exhaustion_raises(
    fake_yfinance, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3

    attempts = 0

    def always_locked(self, start=None, end=None) -> pd.DataFrame:
        nonlocal attempts
        attempts += 1
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(FakeTicker, "history", always_locked)

    with pytest.raises(sqlite3.OperationalError, match="database is locked"):
        yft.download_stock_data("AADI", "2026-11-01", "2026-12-09", ".JK")
    assert attempts == len(yft.SQLITE_LOCK_BACKOFF_SECONDS) + 1
    assert fake_yfinance == list(yft.SQLITE_LOCK_BACKOFF_SECONDS)


def test_non_lock_errors_are_not_retried_by_sqlite_retry(
    fake_yfinance, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3

    class OtherOperationalError(Exception):
        pass

    OtherOperationalError.__name__ = "OperationalError"

    assert not yft._is_sqlite_locked_error(OtherOperationalError("database is locked"))
    assert not yft._is_sqlite_locked_error(sqlite3.OperationalError("no such table: tkr_tz"))

    def raise_other(self, start=None, end=None) -> pd.DataFrame:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(FakeTicker, "history", raise_other)
    with pytest.raises(sqlite3.OperationalError, match="disk I/O error"):
        yft.download_stock_data("AADI", "2026-11-01", "2026-12-09", ".JK")
    assert fake_yfinance == []
