"""Asia Wave 2 large-cap onboarding (#142): presets, fetchers, snapshots, benchmarks, and fees."""

from __future__ import annotations

import re
from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.macro.series import EXCHANGE_BROAD_INDEX, INDEX_LEVEL_SERIES, get_series
from app.markets import market_code, resolve_fee_profile
from app.models import Index
from app.sync.index_presets import ensure_index
from app.sync.market_time import market_cutoff
from app.tools.ticker_list_fetchers import get_ticker_list_fetcher
from app.tools.ticker_list_fetchers.asia import (
    parse_hsi_symbols,
    parse_klci_symbols,
    parse_n225_symbols,
    parse_sti_symbols,
)
from app.tools.ticker_list_fetchers.snapshot import load_snapshot_tickers

STI_HTML = """
<table><tr><th>Year</th><th>Close</th></tr><tr><td>2025</td><td>4000</td></tr></table>
<table>
  <tr><th>Stock symbol</th><th>Company</th></tr>
  <tr><td>SGX: D05</td><td>DBS Group</td></tr>
  <tr><td>SGX: A17U</td><td>CapitaLand Ascendas REIT</td></tr>
  <tr><td>SGX: 9CI</td><td>CapitaLand Investment</td></tr>
  <tr><td>SGX: D05</td><td>Duplicate</td></tr>
  <tr><td>invalid symbol</td><td>Skip</td></tr>
</table>
"""

HSI_HTML = """
<table id="constituents">
  <tr><th>Ticker</th><th>Name</th><th>Sub-index</th></tr>
  <tr><td>SEHK: 5</td><td>HSBC</td><td>Finance</td></tr>
  <tr><td>SEHK: 700</td><td>Tencent</td><td>Commerce</td></tr>
  <tr><td>SEHK: 9988</td><td>Alibaba</td><td>Commerce</td></tr>
  <tr><td>SEHK: 5</td><td>Duplicate</td><td>Finance</td></tr>
</table>
"""

KLCI_HTML = """
<table>
  <tr><th>Constituent Name</th><th>Stock Code</th><th>Sector</th></tr>
  <tr><td>Malayan Banking</td><td>1155</td><td>Financial Services</td></tr>
  <tr><td>99 Speed Mart</td><td>5326</td><td>Retailers</td></tr>
  <tr><td>Duplicate</td><td>1155</td><td>Financial Services</td></tr>
  <tr><td>Bad</td><td>N/A</td><td>Other</td></tr>
</table>
"""

N225_HTML = """
<ul>
  <li>Toyota Motor (<span>TYO</span>: <a href="#">7203</a>)</li>
  <li>Kioxia (TYO: 285A)</li>
  <li>Some Co (TYO: 543A)</li>
  <li>Duplicate (TYO: 7203)</li>
</ul>
"""


def test_parse_sti_symbols() -> None:
    assert parse_sti_symbols(STI_HTML) == ["D05", "A17U", "9CI"]
    with pytest.raises(ValueError, match="not found"):
        parse_sti_symbols("<p>no table</p>")


def test_parse_hsi_symbols_zero_pads_to_four_digits() -> None:
    assert parse_hsi_symbols(HSI_HTML) == ["0005", "0700", "9988"]
    with pytest.raises(ValueError, match="not found"):
        parse_hsi_symbols("<table><tr><th>Ticker</th></tr></table>")


def test_parse_klci_symbols() -> None:
    assert parse_klci_symbols(KLCI_HTML) == ["1155", "5326"]
    with pytest.raises(ValueError, match="not found"):
        parse_klci_symbols("<table><tr><th>Other</th></tr></table>")


def test_parse_n225_symbols_supports_alphanumeric_tse_codes() -> None:
    assert parse_n225_symbols(N225_HTML) == ["7203", "285A", "543A"]
    with pytest.raises(ValueError, match="no TYO"):
        parse_n225_symbols("<p>nothing here</p>")


@pytest.mark.parametrize(
    ("code", "min_count", "max_count", "pattern", "must_include"),
    [
        ("STI", 25, 35, r"^[A-Z0-9]{2,5}$", {"D05", "O39", "U11"}),
        ("HSI", 70, 100, r"^\d{4}$", {"0005", "0700", "9988"}),
        ("N225", 200, 230, r"^[0-9A-Z]{4}$", {"7203", "9984", "6758"}),
        ("KLCI", 25, 35, r"^\d{4}$", {"1155", "1295", "1023"}),
    ],
)
def test_asia_snapshots_and_fetchers(
    code: str,
    min_count: int,
    max_count: int,
    pattern: str,
    must_include: set[str],
) -> None:
    assert get_ticker_list_fetcher(code) is not None
    tickers = load_snapshot_tickers(code)
    assert tickers is not None
    assert min_count <= len(tickers) <= max_count
    assert len(tickers) == len(set(tickers))
    assert must_include <= set(tickers)
    assert all(re.fullmatch(pattern, t) for t in tickers)


def test_asia_macro_index_series_and_benchmarks() -> None:
    expected = {
        "STI": ("^STI", "SGX", "Asia/Singapore"),
        "HSI": ("^HSI", "HKEX", "Asia/Hong_Kong"),
        "N225": ("^N225", "TSE", "Asia/Tokyo"),
        "KLCI": ("^KLSE", "KLSE", "Asia/Kuala_Lumpur"),
    }
    for code, (yahoo_sym, exchange, tz) in expected.items():
        series = get_series(code)
        assert series.source == "yahoo"
        assert series.source_symbol == yahoo_sym
        assert series.tz == tz
        assert series.final_after is not None
        assert INDEX_LEVEL_SERIES[code] == code
        assert EXCHANGE_BROAD_INDEX[exchange] == code


@pytest.fixture
def factory(migrated_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine(migrated_url)
    yield sessionmaker(bind=engine, autoflush=False)
    engine.dispose()


@pytest.mark.parametrize(
    ("code", "exchange", "currency", "tz", "suffix", "expected_bps"),
    [
        ("STI", "SGX", "SGD", "Asia/Singapore", ".SI", 55.0),
        ("HSI", "HKEX", "HKD", "Asia/Hong_Kong", ".HK", 55.0),
        ("N225", "TSE", "JPY", "Asia/Tokyo", ".T", 30.0),
        ("KLCI", "KLSE", "MYR", "Asia/Kuala_Lumpur", ".KL", 100.0),
    ],
)
def test_asia_presets_get_signed_off_market_defaults(
    factory: sessionmaker[Session],
    code: str,
    exchange: str,
    currency: str,
    tz: str,
    suffix: str,
    expected_bps: float,
) -> None:
    with factory() as db:
        result = ensure_index(db, code)
        assert result.created and not result.mismatches
        row = db.scalar(select(Index).where(Index.code == code))
    assert row is not None
    assert (row.exchange, row.currency, row.timezone, row.asset_class, row.yfinance_suffix) == (
        exchange,
        currency,
        tz,
        "equity",
        suffix,
    )
    assert market_code(row.exchange, row.asset_class) == exchange
    assert market_cutoff(row.exchange, row.asset_class) is not None
    prof = resolve_fee_profile(row.exchange, row.asset_class, {})
    assert (prof.name, prof.round_trip_bps) == ("intl_broker", expected_bps)
