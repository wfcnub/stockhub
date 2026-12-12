"""US onboarding (#142): request pacing, 429 backoff, batched downloads, US symbols, info max age.

The unit tests need no database; the sync tests run against PostgreSQL (TEST_DATABASE_URL).
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.models import DailyPrice, Index, KeyMetric, Ticker
from app.sync import runner
from app.sync.batch import BatchPrefetcher
from app.tools.rate_limit import Pacer, call_with_backoff, is_rate_limited
from app.tools.ticker_list_fetchers import get_ticker_list_fetcher
from app.tools.ticker_list_fetchers.snapshot import load_snapshot_tickers
from app.tools.ticker_list_fetchers.wikipedia import parse_constituent_symbols
from app.tools.yfinance import split_batch_frame
from tests.test_sync_worker import BBCA_INFO, FakeProvider, bars, count, service_factory

NY = ZoneInfo("America/New_York")
TODAY = date(2026, 11, 16)  # Monday
US_AFTER_CLOSE = datetime(2026, 11, 16, 17, 0, tzinfo=NY)


# --- pacing and backoff ---------------------------------------------------------------------


class FakeClock:
    def __init__(self) -> None:
        self.t = 100.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.t += s


def test_pacer_spaces_request_starts() -> None:
    clock = FakeClock()
    pacer = Pacer(0.5, jitter_ratio=0.5, clock=clock, sleep=clock.sleep, rand=lambda: 1.0)
    assert pacer.wait() == 0  # first request goes at once
    assert pacer.wait() == pytest.approx(0.75)  # delay * (1 + 0.5 jitter)
    clock.t += 10  # a long pause: no wait needed
    assert pacer.wait() == 0
    assert clock.sleeps == [pytest.approx(0.75)]


def test_pacer_off_by_default() -> None:
    clock = FakeClock()
    pacer = Pacer(0.0, clock=clock, sleep=clock.sleep)
    assert [pacer.wait() for _ in range(5)] == [0.0] * 5
    assert clock.sleeps == []


class YFRateLimitError(Exception):
    """Same class name as yfinance's, which is what is_rate_limited checks."""


class HttpError(Exception):
    def __init__(self, status: int) -> None:
        super().__init__(f"HTTP {status}")
        self.response = type("R", (), {"status_code": status})()


def test_is_rate_limited() -> None:
    assert is_rate_limited(YFRateLimitError("Too Many Requests. Rate limited."))
    assert is_rate_limited(HttpError(429))
    assert is_rate_limited(RuntimeError("429 Client Error: Too Many Requests"))
    assert not is_rate_limited(HttpError(404))
    assert not is_rate_limited(RuntimeError("no data for symbol"))


def test_backoff_retries_rate_limits_then_succeeds() -> None:
    sleeps: list[float] = []
    answers: list[object] = [YFRateLimitError("x"), HttpError(429), "ok"]

    def fn():
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    out = call_with_backoff(
        fn, pacer=None, retries=3, backoff=5.0, what="T", sleep=sleeps.append, rand=lambda: 0.0
    )
    assert out == "ok"
    assert sleeps == [5.0, 10.0]  # exponential


def test_backoff_gives_up_and_never_retries_other_errors() -> None:
    sleeps: list[float] = []
    calls = {"n": 0}

    def limited():
        calls["n"] += 1
        raise YFRateLimitError("x")

    with pytest.raises(YFRateLimitError):
        call_with_backoff(
            limited, pacer=None, retries=2, backoff=1.0, what="T", sleep=sleeps.append
        )
    assert calls["n"] == 3 and len(sleeps) == 2

    calls["n"] = 0

    def broken():
        calls["n"] += 1
        raise ValueError("bad symbol")

    with pytest.raises(ValueError):
        call_with_backoff(broken, pacer=None, retries=5, backoff=1.0, what="T", sleep=sleeps.append)
    assert calls["n"] == 1


# --- batch download --------------------------------------------------------------------------


def _raw_batch(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """A yf.download(group_by="ticker") shaped frame: (symbol, field) columns, date index."""
    parts = {
        sym: f.set_index(pd.DatetimeIndex(f["Date"])).drop(columns="Date")
        for sym, f in frames.items()
    }
    raw = pd.concat(parts, axis=1)
    raw.index.name = "Date"
    return raw


def test_split_batch_frame() -> None:
    a = bars(TODAY, n=5)
    b = bars(TODAY, n=3, base=50.0)
    raw = _raw_batch(
        {"AAPL": a, "BRK-B": b, "DEAD": a.assign(**{c: np.nan for c in a.columns if c != "Date"})}
    )
    out = split_batch_frame(raw, ["AAPL", "BRK-B", "DEAD", "MISSING"])
    assert set(out) == {"AAPL", "BRK-B"}  # all-NaN and absent symbols are left out
    assert list(out["AAPL"].columns) == ["Date", "Open", "High", "Low", "Close", "Volume"]
    assert out["AAPL"]["Date"].tolist() == a["Date"].tolist()
    assert out["BRK-B"]["Close"].tolist() == b["Close"].tolist()  # shorter history kept as is
    assert split_batch_frame(pd.DataFrame(), ["AAPL"]) == {}


def test_prefetcher_one_request_per_chunk_and_fallbacks() -> None:
    data = {s: bars(TODAY, n=20) for s in ("A", "B", "C", "D")}
    batch_calls: list[tuple[list[str], str]] = []
    single_calls: list[str] = []

    def fetch_batch(symbols: list[str], start: str, end: str) -> dict[str, pd.DataFrame]:
        batch_calls.append((symbols, start))
        if "D" in symbols:
            raise RuntimeError("batch endpoint down")
        return {s: data[s] for s in symbols if s != "B"}  # B missing from the batch answer

    def fetch_single(symbol: str, start: str, end: str, suffix: str) -> pd.DataFrame:
        single_calls.append(symbol)
        return data[symbol]

    start_a = (TODAY - timedelta(days=7)).isoformat()
    early = (TODAY - timedelta(days=100)).isoformat()
    pf = BatchPrefetcher(
        [("A", start_a), ("B", early), ("C", early), ("D", early)],
        batch_size=3,
        fetch_batch=fetch_batch,
        fetch_single=fetch_single,
    )
    a = pf.fetch_bars("A", start_a, TODAY.isoformat(), "")
    pf.fetch_bars("B", early, TODAY.isoformat(), "")
    pf.fetch_bars("C", early, TODAY.isoformat(), "")
    pf.fetch_bars("D", early, TODAY.isoformat(), "")

    assert batch_calls == [(["A", "B", "C"], early), (["D"], early)]  # chunk start = its minimum
    assert a["Date"].min() >= date.fromisoformat(start_a)  # cut back to A's own start
    assert single_calls == ["B", "D"]
    assert (pf.batch_requests, pf.single_fallbacks) == (2, 2)


# --- ticker lists ----------------------------------------------------------------------------

WIKI_HTML = """
<table class="wikitable" id="other"><tr><th>Symbol</th></tr><tr><td>NOPE</td></tr></table>
<table class="wikitable sortable" id="constituents">
<tbody>
<tr><th><a href="#">Symbol</a></th><th>Security</th></tr>
<tr><td><a href="x">MMM</a></td><td>3M</td></tr>
<tr><td><a href="x">BRK.B</a></td><td>Berkshire <table><tr><td>nested</td></tr></table></td></tr>
<tr><td>bf.b</td><td>Brown-Forman</td></tr>
<tr><td>MMM</td><td>duplicate</td></tr>
<tr><td>Note [1]</td><td>footnote row</td></tr>
</tbody>
</table>
"""


def test_parse_constituent_symbols() -> None:
    assert parse_constituent_symbols(WIKI_HTML, "Symbol") == ["MMM", "BRK.B", "BF.B"]
    with pytest.raises(ValueError, match="column"):
        parse_constituent_symbols(WIKI_HTML, "Ticker")
    with pytest.raises(ValueError, match="table"):
        parse_constituent_symbols("<p>moved</p>", "Symbol")


def test_us_lists_are_registered_with_snapshots() -> None:
    sp500 = load_snapshot_tickers("SP500")
    ndx = load_snapshot_tickers("NDX")
    assert sp500 and len(sp500) >= 450 and {"AAPL", "BRK.B", "BF.B"} <= set(sp500)
    assert ndx and len(ndx) >= 90 and {"AAPL", "NVDA"} <= set(ndx)
    for code in ("SP500", "ndx", "US_ETF"):
        assert get_ticker_list_fetcher(code) is not None
    etfs = get_ticker_list_fetcher("US_ETF").fetch_tickers()
    # The ~20 ETF pilot (#142): the six named in the issue are kept, nothing is listed twice.
    assert 15 <= len(etfs) <= 25 and len(set(etfs)) == len(etfs)
    assert {"SPY", "QQQ", "EIDO", "GLD", "USO", "TLT"} <= set(etfs)
    assert all(e.isalpha() and e.isupper() for e in etfs)


# --- sync against PostgreSQL -----------------------------------------------------------------


@pytest.fixture
def us_factory(migrated_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine(migrated_url)
    with Session(engine) as s:
        s.add(
            Index(
                code="SP500",
                name="S&P 500",
                yfinance_suffix="",
                exchange="US",
                currency="USD",
                timezone="America/New_York",
            )
        )
        s.commit()
    yield sessionmaker(bind=engine, autoflush=False)
    engine.dispose()


class FakeBatch:
    def __init__(self, data: dict[str, pd.DataFrame]) -> None:
        self.data = data
        self.calls: list[list[str]] = []

    def __call__(self, symbols: list[str], start: str, end: str) -> dict[str, pd.DataFrame]:
        self.calls.append(list(symbols))
        start_d = date.fromisoformat(start[:10])
        return {s: self.data[s][self.data[s]["Date"] >= start_d] for s in symbols if s in self.data}


def _closes(factory: sessionmaker[Session]) -> dict[str, list[float]]:
    with factory() as s:
        rows = s.execute(
            select(Ticker.symbol, DailyPrice.close)
            .join(DailyPrice)
            .order_by(Ticker.symbol, DailyPrice.date)
        ).all()
    out: dict[str, list[float]] = {}
    for sym, close in rows:
        out.setdefault(sym, []).append(float(close))
    return out


def test_batched_run_matches_single_downloads(us_factory) -> None:
    symbols = ["AAPL", "BRK.B", "MSFT", "NEWCO"]
    data = {
        "AAPL": bars(TODAY, base=200.0),
        "BRK-B": bars(TODAY, base=450.0),
        "MSFT": bars(TODAY, base=400.0),
        "NEWCO": bars(TODAY, n=5, base=10.0),
    }
    # The single path sees Yahoo symbols too: BRK.B is asked for as BRK-B.
    provider = FakeProvider(data, symbols)
    batch = FakeBatch({k: v for k, v in data.items() if k != "NEWCO"})  # NEWCO: not in the batch
    out = runner.run_job(
        us_factory,
        index_code="SP500",
        workers=2,
        service_factory=service_factory(provider, US_AFTER_CLOSE),
        batch_size=3,
        fetch_bars_batch=batch,
    )
    assert out.exit_code == runner.EXIT_OK
    assert sorted(batch.calls) == sorted([["AAPL", "BRK-B", "MSFT"], ["NEWCO"]])
    assert [c[0] for c in provider.calls] == ["NEWCO"]  # only the batch miss went single
    batched = _closes(us_factory)
    assert set(batched) == set(symbols)
    assert len(batched["AAPL"]) == 60 and len(batched["NEWCO"]) == 5
    assert batched["BRK.B"] == [float(c) for c in data["BRK-B"]["Close"]]
    assert count(us_factory, DailyPrice, DailyPrice.date == TODAY) == 4  # US close passed


def test_single_downloads_ask_yahoo_for_dashed_share_classes(us_factory) -> None:
    provider = FakeProvider({"BRK-B": bars(TODAY)}, ["BRK.B"])
    out = runner.run_job(
        us_factory, index_code="SP500", service_factory=service_factory(provider, US_AFTER_CLOSE)
    )
    assert out.exit_code == runner.EXIT_OK
    assert provider.calls[0][0] == "BRK-B"
    assert count(us_factory, DailyPrice) == 60


def test_company_info_max_age(us_factory, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "SYNC_COMPANY_INFO_MAX_AGE_DAYS", 7)
    provider = FakeProvider({"AAPL": bars(TODAY)}, ["AAPL"])
    provider.info["AAPL"] = BBCA_INFO
    sf = service_factory(provider, US_AFTER_CLOSE)
    runner.run_job(us_factory, index_code="SP500", service_factory=sf)
    assert provider.info_calls == ["AAPL"]  # first sync always fetches

    def set_age(days: int) -> None:
        with us_factory() as s:
            s.execute(update(KeyMetric).values(last_updated=US_AFTER_CLOSE - timedelta(days=days)))
            s.commit()

    def rerun_with_new_prices(close: float) -> None:
        provider.data["AAPL"] = bars(TODAY, last_close=close)
        runner.run_job(us_factory, index_code="SP500", service_factory=sf)

    set_age(2)
    rerun_with_new_prices(111.0)
    assert provider.info_calls == ["AAPL"]  # fresh: skipped although prices changed

    set_age(10)
    rerun_with_new_prices(222.0)
    assert provider.info_calls == ["AAPL", "AAPL"]  # stale: refreshed

    monkeypatch.setattr(settings, "SYNC_COMPANY_INFO_MAX_AGE_DAYS", 0)  # 0 = always (default)
    set_age(0)
    rerun_with_new_prices(333.0)
    assert len(provider.info_calls) == 3
