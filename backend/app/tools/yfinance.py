"""
Yahoo Finance tools for downloading stock data
"""

import atexit
import logging
import math
import os
import shutil
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Optional, TypeVar

import pandas as pd
import yfinance as yf
from curl_cffi import requests

from app.config import settings
from app.tools.rate_limit import Pacer, call_with_backoff

logger = logging.getLogger(__name__)

# yfinance keeps small SQLite caches (timezone, cookie, ISIN). Its default location is under the
# user's cache dir, which is read-only in the runtime image (USER 10001, /app/.cache), so point
# it at a writable per-process path under /tmp/yfinance (or $YFINANCE_CACHE_DIR). Per-process
# isolation prevents inter-process SQLite lock contention, while eager cache initialization under
# _cache_lock + retry on SQLite "database is locked" handles intra-process thread contention (#183).
YFINANCE_CACHE_DIR_ENV = "YFINANCE_CACHE_DIR"
DEFAULT_YFINANCE_CACHE_DIR = "/tmp/yfinance"

SQLITE_LOCK_BACKOFF_SECONDS: tuple[float, ...] = (0.2, 0.5, 1.0)

_T = TypeVar("_T")

_cache_lock = threading.Lock()
_cache_dir: Optional[str] = None
_cleanup_dirs: set[str] = set()


def _cleanup_process_caches() -> None:
    """Best-effort removal of per-process yfinance SQLite cache dirs at exit."""
    for cache_path in list(_cleanup_dirs):
        shutil.rmtree(cache_path, ignore_errors=True)
        _cleanup_dirs.discard(cache_path)


atexit.register(_cleanup_process_caches)


def _preinit_yfinance_caches() -> None:
    """Initialize yfinance's SQLite tz/cookie caches once under _cache_lock.

    yfinance's _TzCache.initialise() and _CookieCache.initialise() open Peewee SqliteDatabase
    connections and run WAL pragma + CREATE TABLE without a lock, so concurrent sync threads can
    race on SQLite write locks at startup (#183). Best-effort: ignored if internals change.
    """
    try:
        from yfinance import cache as yf_cache

        for getter_name in ("get_tz_cache", "get_cookie_cache"):
            getter = getattr(yf_cache, getter_name, None)
            if callable(getter):
                cache_obj = getter()
                init_fn = getattr(cache_obj, "initialise", None)
                if callable(init_fn):
                    init_fn()
    except Exception as exc:
        logger.debug("yfinance cache pre-init skipped: %s", exc)


def configure_cache(cache_dir: Optional[str] = None) -> str:
    """Point yfinance's caches at a writable per-process directory (once per process; idempotent).

    When ``cache_dir`` is passed explicitly, that directory is used as-is. Otherwise the base comes
    from ``$YFINANCE_CACHE_DIR`` or ``/tmp/yfinance`` and a ``pid-<pid>`` subdirectory is used so
    concurrent processes never share the same SQLite files. Created with mode 0700.
    """
    global _cache_dir
    with _cache_lock:
        if _cache_dir is not None and cache_dir is None:
            return _cache_dir
        if cache_dir is not None:
            path = cache_dir
            owned_pid_dir = False
        else:
            base = os.environ.get(YFINANCE_CACHE_DIR_ENV) or DEFAULT_YFINANCE_CACHE_DIR
            path = os.path.join(base, f"pid-{os.getpid()}")
            owned_pid_dir = True
        try:
            os.makedirs(path, mode=0o700, exist_ok=True)
            os.chmod(path, 0o700)
            if owned_pid_dir:
                _cleanup_dirs.add(path)
        except OSError as exc:
            # yfinance falls back to a no-op cache when it cannot write; downloads still work.
            logger.warning("yfinance cache dir %s is not usable: %s", path, exc)
        yf.set_tz_cache_location(path)  # public API; sets the tz, cookie and ISIN caches
        _preinit_yfinance_caches()
        _cache_dir = path
        return path


def _is_sqlite_locked_error(exc: BaseException) -> bool:
    """Return True for sqlite3 or peewee SQLite 'database is locked' OperationalErrors."""
    is_sqlite_op = isinstance(exc, sqlite3.OperationalError) or (
        type(exc).__name__ == "OperationalError"
        and type(exc).__module__.startswith(("sqlite3", "peewee"))
    )
    if not is_sqlite_op:
        return False
    msg = str(exc).lower()
    return "database is locked" in msg or "database table is locked" in msg


def _call_with_sqlite_lock_retry(
    fn: Callable[[], _T],
    *,
    symbol: str,
    operation: str,
) -> _T:
    """Run ``fn``, retrying with backoff on transient yfinance SQLite cache lock errors (#183)."""
    delays = SQLITE_LOCK_BACKOFF_SECONDS
    for attempt in range(len(delays) + 1):
        try:
            return fn()
        except Exception as exc:
            if not _is_sqlite_locked_error(exc) or attempt >= len(delays):
                raise
            delay = delays[attempt]
            logger.warning(
                "yfinance SQLite cache locked during %s for %s (attempt %d/%d); retrying in %.2fs",
                operation,
                symbol,
                attempt + 1,
                len(delays) + 1,
                delay,
            )
            time.sleep(delay)
    raise AssertionError("unreachable")  # pragma: no cover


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


_pacer_lock = threading.Lock()
_pacer: Optional[Pacer] = None


def get_pacer() -> Pacer:
    """The process-wide Yahoo request pacer (YFINANCE_RATE_LIMIT_DELAY, #142)."""
    global _pacer
    with _pacer_lock:
        if _pacer is None:
            _pacer = Pacer(settings.YFINANCE_RATE_LIMIT_DELAY)
        return _pacer


def _reset_pacer() -> None:
    """Drop the pacer so the next call re-reads settings (tests only)."""
    global _pacer
    with _pacer_lock:
        _pacer = None


def yahoo_call(fn: Callable[[], _T], *, what: str) -> _T:
    """Run one Yahoo request: paced, SQLite-lock retried, and 429 backed off (#142)."""
    return call_with_backoff(
        lambda: _call_with_sqlite_lock_retry(fn, symbol=what, operation="request"),
        pacer=get_pacer(),
        retries=settings.YFINANCE_MAX_RETRIES,
        backoff=settings.YFINANCE_BACKOFF_SECONDS,
        what=what,
    )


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
    full_symbol = _full_symbol(symbol, suffix)
    ticker = yf.Ticker(full_symbol, session=get_session())

    start = _parse_history_datetime(start_date, datetime.strptime("2021-01-01", "%Y-%m-%d"))
    end = _parse_history_datetime(end_date, datetime.now())
    data = yahoo_call(lambda: ticker.history(start=start, end=end), what=full_symbol)
    return _clean_history(data)


@dataclass(frozen=True)
class YahooIntraday:
    """Yahoo's last regular-session quote and hourly closes for one symbol (#254).

    ``market_time`` and the hourly timestamps are timezone-aware.
    """

    market_price: Optional[float] = None
    market_time: Optional[datetime] = None
    hourly: tuple[tuple[datetime, float], ...] = ()


def fetch_intraday(symbol: str, start: str, end: str) -> YahooIntraday:
    """Hourly closes for ``[start, end)`` plus ``history_metadata``'s regular-market quote.

    One request: the hourly ``history`` call also fills the ticker's history metadata. Used to
    recover the newest daily close when Yahoo blanks it overnight (#254).
    """
    configure_cache()
    ticker = yf.Ticker(symbol, session=get_session())
    frame = yahoo_call(
        lambda: ticker.history(start=start, end=end, interval="1h"), what=f"{symbol} 1h"
    )
    hourly: list[tuple[datetime, float]] = []
    if frame is not None and not frame.empty and "Close" in frame.columns:
        for ts, close in zip(frame.index, frame["Close"]):
            if pd.notna(close) and math.isfinite(float(close)) and getattr(ts, "tzinfo", None):
                hourly.append((pd.Timestamp(ts).to_pydatetime(), float(close)))
    meta = ticker.get_history_metadata() or {}
    price = meta.get("regularMarketPrice")
    raw_time = meta.get("regularMarketTime")
    market_time: Optional[datetime] = None
    if isinstance(raw_time, datetime) and raw_time.tzinfo is not None:
        market_time = pd.Timestamp(raw_time).to_pydatetime()
    elif isinstance(raw_time, (int, float)) and not isinstance(raw_time, bool):
        market_time = datetime.fromtimestamp(raw_time, tz=timezone.utc)
    market_price: Optional[float] = None
    if isinstance(price, (int, float)) and not isinstance(price, bool):
        if math.isfinite(float(price)) and price > 0:
            market_price = float(price)
    return YahooIntraday(
        market_price=market_price,
        market_time=market_time,
        hourly=tuple(hourly),
    )


def _clean_history(data: pd.DataFrame) -> pd.DataFrame:
    """Drop action columns and turn the date index into a ``Date`` column of ``date``s."""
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


def download_bars_batch(
    full_symbols: list[str],
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> dict[str, pd.DataFrame]:
    """Daily bars for many Yahoo symbols in one request (#142).

    Returns ``{full symbol: frame}`` in the same shape as ``download_stock_data``. Symbols Yahoo
    returns nothing for are left out, so the caller can fall back to a single download.
    """
    if not full_symbols:
        return {}
    configure_cache()
    start = _parse_history_datetime(start_date, datetime.strptime("2021-01-01", "%Y-%m-%d"))
    end = _parse_history_datetime(end_date, datetime.now())
    what = f"batch of {len(full_symbols)} ({full_symbols[0]}..)"
    raw = yahoo_call(
        lambda: yf.download(
            full_symbols,
            start=start,
            end=end,
            group_by="ticker",
            auto_adjust=True,
            actions=False,
            threads=False,
            progress=False,
            session=get_session(),
            multi_level_index=True,
        ),
        what=what,
    )
    return split_batch_frame(raw, full_symbols)


def split_batch_frame(
    raw: Optional[pd.DataFrame], full_symbols: list[str]
) -> dict[str, pd.DataFrame]:
    """Split a ``group_by="ticker"`` yf.download frame into one cleaned frame per symbol."""
    out: dict[str, pd.DataFrame] = {}
    if raw is None or raw.empty:
        return out
    multi = isinstance(raw.columns, pd.MultiIndex)
    for sym in full_symbols:
        if multi:
            if sym not in raw.columns.get_level_values(0):
                continue
            frame = raw[sym].copy()
        elif len(full_symbols) == 1:
            frame = raw.copy()
        else:
            continue
        frame = frame.dropna(how="all")
        if "Close" not in frame.columns:
            continue
        frame = frame[frame["Close"].notna()]
        if frame.empty:
            continue
        frame.index.name = "Date"
        out[sym] = _clean_history(frame)
    return out


def fetch_actions(symbol: str, suffix: str = "") -> list[tuple[date, str, float]]:
    """Every cash dividend and stock split Yahoo knows for a symbol (#192).

    Returns ``(ex_date, "dividend" | "split", value)`` rows, oldest first: the dividend per
    share in the quote currency, or the split ratio as new shares per old share. Yahoo omits
    the ``Stock Splits`` column when a symbol never split.
    """
    configure_cache()
    full_symbol = _full_symbol(symbol, suffix)
    ticker = yf.Ticker(full_symbol, session=get_session())
    frame = yahoo_call(lambda: ticker.actions, what=f"{full_symbol} actions")
    return parse_actions(frame)


def parse_actions(frame: Optional[pd.DataFrame]) -> list[tuple[date, str, float]]:
    """Turn a yfinance ``actions`` frame into positive, finite action rows."""
    if frame is None or frame.empty:
        return []
    rows: list[tuple[date, str, float]] = []
    for column, kind in (("Dividends", "dividend"), ("Stock Splits", "split")):
        if column not in frame.columns:
            continue
        for stamp, raw in frame[column].items():
            value = float(raw) if raw is not None else 0.0
            if not math.isfinite(value) or value <= 0 or (kind == "split" and value == 1.0):
                continue
            day = stamp.date() if hasattr(stamp, "date") else stamp
            rows.append((day, kind, value))
    rows.sort(key=lambda r: (r[0], r[1]))
    return rows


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
        return yahoo_call(
            lambda: dict(yf.Ticker(full_symbol, session=session).info or {}),
            what=f"{full_symbol} info",
        )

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


def fetch_earnings_dates(
    symbol: str, suffix: str = "", tz: str = "UTC", limit: int = 16
) -> list[tuple[date, str]]:
    """Earnings dates Yahoo knows for a symbol (#282): ``(local date, status)``, oldest first.

    ``status`` is ``reported`` when Yahoo has the reported EPS for that date, else ``scheduled``
    (a company-confirmed date or Yahoo's estimate; the source does not say which). Timestamps
    are converted to the ticker's exchange time zone before taking the date.
    """
    configure_cache()
    full_symbol = _full_symbol(symbol, suffix)
    ticker = yf.Ticker(full_symbol, session=get_session())
    frame = yahoo_call(
        lambda: ticker.get_earnings_dates(limit=limit), what=f"{full_symbol} earnings dates"
    )
    return parse_earnings_dates(frame, tz)


def parse_earnings_dates(frame: Optional[pd.DataFrame], tz: str = "UTC") -> list[tuple[date, str]]:
    """Turn a yfinance ``get_earnings_dates`` frame into ``(date, status)`` rows."""
    if frame is None or frame.empty:
        return []
    rows: dict[date, str] = {}
    reported = frame["Reported EPS"] if "Reported EPS" in frame.columns else None
    for pos, stamp in enumerate(frame.index):
        try:
            ts = pd.Timestamp(stamp)
            ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts
            day = ts.tz_convert(tz).date()
        except Exception:  # an unparsable stamp is skipped, not fatal
            continue
        done = reported is not None and pd.notna(reported.iloc[pos])
        rows[day] = "reported" if done or rows.get(day) == "reported" else "scheduled"
    return sorted(rows.items())
