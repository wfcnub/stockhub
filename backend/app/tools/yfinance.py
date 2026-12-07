"""
Yahoo Finance tools for downloading stock data
"""

import logging
import os
import threading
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
    session = requests.Session(impersonate="chrome123")
    ticker = yf.Ticker(_full_symbol(symbol, suffix), session=session)

    start = _parse_history_datetime(start_date, datetime.strptime("2021-01-01", "%Y-%m-%d"))
    end = _parse_history_datetime(end_date, datetime.now())
    data = ticker.history(start=start, end=end)

    columns_to_drop = ["Dividends", "Stock Splits", "Capital Gains"]
    for col in columns_to_drop:
        if col in data.columns:
            data.drop(columns=[col], inplace=True)

    data.reset_index(inplace=True)

    try:
        data["Date"] = data["Date"].dt.date
    except Exception:
        pass

    return data


def fetch_company_info(symbol: str, suffix: str = "") -> dict[str, Any]:
    """Return Yahoo's quote summary ("info") for a symbol.

    Used for the company profile (name, sector, industry) and the latest key metrics. Unknown
    symbols give a near-empty dict (yfinance swallows the 404 "Quote not found"); network errors
    raise.
    """
    configure_cache()
    session = requests.Session(impersonate="chrome123")
    info = yf.Ticker(_full_symbol(symbol, suffix), session=session).info
    return dict(info or {})
