"""Unit tests (no DB, no network) for the Yahoo info mapping and the yfinance cache setup."""

from __future__ import annotations

import os
import stat

import pytest

from app.services.company_info import parse_key_metrics, parse_profile
from app.tools import yfinance as yft


def test_profile_prefers_long_name_and_drops_empty_fields() -> None:
    info = {"longName": "  PT Bank  Central Asia Tbk ", "shortName": "BCA", "sector": ""}
    assert parse_profile(info) == {"name": "PT Bank Central Asia Tbk"}
    assert parse_profile({"shortName": "Telkom"}) == {"name": "Telkom"}
    assert parse_profile({}) == {}
    assert parse_profile({"longName": None, "sector": 5}) == {}


def test_profile_respects_column_lengths() -> None:
    p = parse_profile({"longName": "x" * 400, "sector": "s" * 400, "industry": "i" * 400})
    assert (len(p["name"]), len(p["sector"]), len(p["industry"])) == (255, 100, 100)


def test_key_metrics_units_and_fiscal_period() -> None:
    m = parse_key_metrics(
        {
            "marketCap": 737257443033088,
            "trailingPE": 12.4,
            "priceToBook": 2.6,
            "dividendYield": 5.92,  # Yahoo: already percent
            "trailingEps": 483.0,
            "returnOnEquity": 0.212,  # Yahoo: fraction
            "mostRecentQuarter": 1790726400,  # 2026-09-30 UTC
            "lastFiscalYearEnd": 1767139200,  # 2025-12-31 UTC
        }
    )
    assert m["market_cap"] == 737257443033088 and isinstance(m["market_cap"], int)
    assert m["dividend_yield"] == 5.92
    assert m["roe"] == pytest.approx(21.2)
    assert (m["fiscal_year"], m["fiscal_quarter"]) == (2026, 3)


@pytest.mark.parametrize("bad", [None, "Infinity", float("nan"), float("inf"), "n/a", True, {}])
def test_key_metrics_reject_non_finite_values(bad) -> None:
    m = parse_key_metrics({"trailingPE": bad, "priceToBook": 1.5, "marketCap": bad})
    assert m["pe_ratio"] is None and m["market_cap"] is None and m["pbv"] == 1.5


def test_key_metrics_empty_when_no_metric_and_no_fiscal_for_non_calendar_year() -> None:
    assert parse_key_metrics({"longName": "X", "mostRecentQuarter": 1790726400}) == {}
    m = parse_key_metrics(
        {"trailingEps": 1.0, "mostRecentQuarter": 1790726400, "lastFiscalYearEnd": 1751241600}
    )  # fiscal year ending 2025-06-30
    assert (m["fiscal_year"], m["fiscal_quarter"]) == (None, None)


def test_negative_market_cap_is_dropped() -> None:
    assert parse_key_metrics({"marketCap": -5, "trailingEps": 1.0})["market_cap"] is None


@pytest.fixture
def fresh_cache_state(monkeypatch):
    monkeypatch.setattr(yft, "_cache_dir", None)
    monkeypatch.setattr(yft, "_preinit_yfinance_caches", lambda: None)
    calls: list[str] = []
    monkeypatch.setattr(yft.yf, "set_tz_cache_location", calls.append)
    return calls


def test_cache_dir_from_env_is_created_private(tmp_path, monkeypatch, fresh_cache_state) -> None:
    base = tmp_path / "yf"
    expected = base / f"pid-{os.getpid()}"
    monkeypatch.setenv(yft.YFINANCE_CACHE_DIR_ENV, str(base))
    assert yft.configure_cache() == str(expected)
    assert fresh_cache_state == [str(expected)]
    assert stat.S_IMODE(os.stat(expected).st_mode) & 0o077 == 0
    # idempotent: no second set_cache_location call
    assert yft.configure_cache() == str(expected)
    assert fresh_cache_state == [str(expected)]


def test_cache_dir_defaults_to_tmp(monkeypatch, fresh_cache_state) -> None:
    expected = f"/tmp/yfinance/pid-{os.getpid()}"
    monkeypatch.delenv(yft.YFINANCE_CACHE_DIR_ENV, raising=False)
    monkeypatch.setattr(yft.os, "makedirs", lambda *a, **k: None)
    monkeypatch.setattr(yft.os, "chmod", lambda *a, **k: None)
    assert yft.configure_cache() == expected
    assert fresh_cache_state == [expected]


def test_unwritable_cache_dir_only_warns(tmp_path, monkeypatch, fresh_cache_state, caplog) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x")
    expected = blocker / "sub" / f"pid-{os.getpid()}"
    monkeypatch.setenv(yft.YFINANCE_CACHE_DIR_ENV, str(blocker / "sub"))
    yft.configure_cache()
    assert "not usable" in caplog.text
    assert fresh_cache_state == [str(expected)]


def test_pbv_dropped_when_book_value_is_in_another_currency() -> None:
    # BREN-like: IDR price, USD book value -> Yahoo's ratio is ~16,000x too high (#233).
    usd_books = {"currency": "IDR", "financialCurrency": "USD", "priceToBook": 475000.0}
    m = parse_key_metrics({**usd_books, "trailingPE": 140.0})
    assert m["pbv"] is None and m["pe_ratio"] == 140.0
    same = {"currency": "IDR", "financialCurrency": "idr", "priceToBook": 2.6}
    assert parse_key_metrics(same)["pbv"] == 2.6
    assert parse_key_metrics({"priceToBook": 2.6})["pbv"] == 2.6  # currencies unknown: keep


@pytest.mark.parametrize(("raw", "kept"), [(999.0, 999.0), (1000.0, 1000.0), (1000.1, None)])
def test_pbv_above_sanity_bound_is_dropped(raw, kept) -> None:
    assert parse_key_metrics({"priceToBook": raw, "trailingEps": 1.0})["pbv"] == kept
