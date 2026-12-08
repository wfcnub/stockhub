"""
Yahoo Finance tools for downloading stock data
"""

import logging
import os
import threading
import time
from datetime import datetime
from typing import Any, Optional

import pandas as pd
import yfinance as yf
from curl_cffi import requests

logger = logging.getLogger(__name__)

# yfinance keeps small SQLite caches (timezone, cookie, ISIN). Its default location is under the
# user's cache dir, which is read-only in the runtime image (USER 10001, /app/.cache), so point
# it at a writable path. /tmp is writable for any user in the image.
YFINANCE_CACHE_DIR_ENV = "YFINANCE_CACHE_DIR"
DEFAULT_YFINANCE_CACHE_DIR = "/tmp/yfinance"

_cache_lock = threading.Lock()
_cache_dir: Optional[str] = None


def configure_cache(cache_dir: Optional[str] = None) -> str:
    """Point yfinance's caches at a writable directory (once per process; idempotent).

    The directory comes from the argument, else $YFINANCE_CACHE_DIR, else /tmp/yfinance. It is
    created with mode 0700. Must run before the first yfinance request; the download functions
    here call it themselves.
    """
    global _cache_dir
    with _cache_lock:
        if _cache_dir is not None and cache_dir is None:
            return _cache_dir
        path = cache_dir or os.environ.get(YFINANCE_CACHE_DIR_ENV) or DEFAULT_YFINANCE_CACHE_DIR
        try:
            os.makedirs(path, mode=0o700, exist_ok=True)
        except OSError as exc:
            # yfinance falls back to a no-op cache when it cannot write; downloads still work.
            logger.warning("yfinance cache dir %s is not usable: %s", path, exc)
        yf.set_tz_cache_location(path)  # public API; sets the tz, cookie and ISIN caches
        _cache_dir = path
        return path


# yfinance keeps ONE process-wide HTTP session, cookie and crumb (its YfData singleton). Passing
# a new session to every Ticker swaps that session under the other threads while the crumb stays
# tied to the old session's cookies, which Yahoo answers with 401 "Invalid Crumb". So the whole
# process shares one session, created lazily and under a lock (the sync runs 4 worker threads).
_session_lock = threading.Lock()
_session: Optional[requests.Session] = None


def get_session() -> requests.Session:
    """The process-wide Yahoo HTTP session (created on first use, safe to call from any thread)."""
    global _session
    with _session_lock:
        if _session is None:
            _session = requests.Session(impersonate="chrome123")
        return _session


def _reset_session() -> None:
    """Drop the shared session (tests only)."""
    global _session
    with _session_lock:
        _session = None


def _parse_history_datetime(value: str | datetime | None, fallback: datetime) -> datetime:
    """Parse date/datetime input for yfinance history calls."""
    if value is None:
        return fallback
    if isinstance(value, datetime):
        return value

    normalized = value.strip().replace("Z", "+00:00")
    return datetime.fromisoformat(normalized)


def _full_symbol(symbol: str, suffix: str) -> str:
    return f"{symbol}{suffix}" if suffix else symbol


def download_stock_data(
    symbol: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    suffix: str = "",
) -> pd.DataFrame:
    """
    Downloads historical stock data from Yahoo Finance for a given symbol

    Args:
        symbol (str): The stock symbol (e.g., 'BBCA')
        start_date (str): The start date for the data in
                          'YYYY-MM-DD' or 'YYYY-MM-DD HH:MM:SS' format
                          If empty, defaults to '2021-01-01'
        end_date (str): The end date for the data in
                        'YYYY-MM-DD' or 'YYYY-MM-DD HH:MM:SS' format
                        If empty, defaults to now
        suffix (str): The yfinance suffix for the exchange (e.g., '.JK' for IDX)
                      Default is empty string (no suffix)

    Returns:
        pd.DataFrame: The cleaned historical stock data. Empty when Yahoo has no data for the
                      symbol (yfinance then logs "possibly delisted" instead of raising).
    """
    configure_cache()
    ticker = yf.Ticker(_full_symbol(symbol, suffix), session=get_session())

    start = _parse_history_datetime(start_date, datetime.strptime("2021-01-01", "%Y-%m-%d"))
    end = _parse_history_datetime(end_date, datetime.now())
    data = ticker.history(start=start, end=end)

    columns_to_drop = [
        col for col in ("Dividends", "Stock Splits", "Capital Gains") if col in data.columns
    ]
    if columns_to_drop:
        data = data.drop(columns=columns_to_drop)

    data = data.reset_index()

    try:
        data["Date"] = data["Date"].dt.date
    except Exception:
        pass

    return data


# One retry after a short pause when Yahoo returns no company name (a transient crumb or
# rate-limit answer looks exactly like an unknown symbol). Symbols that stay empty are
# remembered, so a symbol Yahoo really does not know costs one retry per process, not one per call.
INFO_RETRY_PAUSE_SECONDS = 1.5
_no_info_symbols: set[str] = set()
_no_info_lock = threading.Lock()


def _has_name(info: dict[str, Any]) -> bool:
    return bool(info.get("longName") or info.get("shortName"))


def _reset_info_memory() -> None:
    """Forget which symbols had no company info (tests only)."""
    with _no_info_lock:
        _no_info_symbols.clear()


def fetch_company_info(symbol: str, suffix: str = "") -> dict[str, Any]:
    """Return Yahoo's quote summary ("info") for a symbol.

    Used for the company profile (name, sector, industry) and the latest key metrics. Unknown
    symbols give a near-empty dict (yfinance swallows the 404 "Quote not found"); network errors
    raise. When no name comes back the request is repeated once after INFO_RETRY_PAUSE_SECONDS,
    unless this process already saw the symbol come back empty.
    """
    configure_cache()
    full_symbol = _full_symbol(symbol, suffix)
    session = get_session()

    def request() -> dict[str, Any]:
        return dict(yf.Ticker(full_symbol, session=session).info or {})

    info = request()
    if _has_name(info):
        return info

    with _no_info_lock:
        known_empty = full_symbol in _no_info_symbols
    if not known_empty:
        time.sleep(INFO_RETRY_PAUSE_SECONDS)
        info = request()
        if _has_name(info):
            return info
    with _no_info_lock:
        _no_info_symbols.add(full_symbol)
    return info
