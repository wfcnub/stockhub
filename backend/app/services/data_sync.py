"""
Data synchronization service for downloading and updating stock data.

Writes are set-based: prices and indicators are upserted with INSERT ... ON CONFLICT on their
natural keys, and rows whose values did not change are left alone (no N+1 queries).
"""

import json
import logging
from collections.abc import Callable, Iterable, Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import pandas as pd
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.markets import US_EXCHANGES, rewrite_market
from app.models.index import Index
from app.models.indicator import TechnicalIndicator
from app.models.key_metric import KeyMetric
from app.models.price import DailyPrice, SyncStatus
from app.models.price_revision import PriceRevision
from app.models.ticker import IndexTicker, Ticker, in_index
from app.rescale.core import Plan, Problem
from app.rescale.service import (
    Applied,
    FetchActions,
    RewriteDeferredError,
    apply_rescales,
    fetched_closes,
    plan_for_sync,
    record_report,
    regrade,
)
from app.services.company_info import parse_key_metrics, parse_profile
from app.sync.market_time import drop_unfinished_bars, local_today, now_wib
from app.sync.price_corrections import (
    CorrectionOutcome,
    apply_price_corrections,
    record_correction_outcomes,
)
from app.tools.ticker_list_fetchers import get_ticker_list_fetcher
from app.tools.ticker_list_fetchers.snapshot import (
    load_snapshot_tickers,
    load_suspended_tickers,
)
from app.tools.yfinance import download_stock_data, fetch_actions, fetch_company_info
from indicators.base import BaseIndicator, IndicatorResult
from indicators.registry import IndicatorRegistry

logger = logging.getLogger(__name__)

# (symbol, start, end, suffix) -> DataFrame with Date/Open/High/Low/Close/Volume columns
FetchBars = Callable[[str, str, str, str], Optional[pd.DataFrame]]
# index code -> ticker symbols without suffix
FetchTickerList = Callable[[str], Iterable[str]]
# (symbol, suffix) -> Yahoo-style quote summary ("info") dict
FetchInfo = Callable[[str, str], Dict[str, Any]]

PRICE_COLUMNS = ("open", "high", "low", "close", "volume", "adj_close")
UPSERT_CHUNK = 2000  # rows per statement; well below PostgreSQL's 65535 bind-parameter limit
ERROR_MESSAGE_MAX = 500
# The daily signal scan looks at the last 10 bars; a longer gap in the prices needs a full scan.
DAILY_SCAN_COVERS_DAYS = 10


class NoPriceDataError(RuntimeError):
    """The source returned no bars for a ticker that has no stored history (or a --full run).

    Typical causes on IDX: a long trading suspension or a delisting (Yahoo drops the symbol), or
    a symbol that does not exist under the index's suffix.
    """


def fetch_start(last_stored: Optional[date], start_date: Optional[str]) -> str:
    """First date to download: a refetch window before the last stored bar, else the start."""
    if last_stored:
        return (last_stored - timedelta(days=settings.SYNC_REFETCH_DAYS)).isoformat()
    return start_date or settings.DEFAULT_START_DATE


def _indicator(name: str, **params: Any) -> BaseIndicator:
    indicator = IndicatorRegistry.get(name, **params)
    if indicator is None:
        raise LookupError(f"indicator {name!r} is not registered")
    return indicator


def _default_fetch_ticker_list(index_code: str) -> Iterable[str]:
    return get_ticker_list_fetcher(index_code).fetch_tickers()


def _float_or_none(value: Any) -> Optional[float]:
    return float(value) if pd.notna(value) else None


def _chunks(rows: List[Dict[str, Any]], size: int = UPSERT_CHUNK) -> Iterable[List[Dict[str, Any]]]:
    for i in range(0, len(rows), size):
        yield rows[i : i + size]


class DataSyncService:
    """Service for syncing stock data (default source: Yahoo Finance via yfinance)."""

    # Moving average windows from config
    MA_PERIODS = settings.MA_WINDOWS
    MACD_LEGACY_TYPE = "macd"
    MACD_SMA_TYPE = "macd_sma"
    MACD_EMA_TYPE = "macd_ema"

    def __init__(
        self,
        db: Session,
        fetch_bars: Optional[FetchBars] = None,
        fetch_ticker_list: Optional[FetchTickerList] = None,
        now: Optional[Callable[[], datetime]] = None,
        fetch_info: Optional[FetchInfo] = None,
        sync_id: Optional[str] = None,
        fetch_actions_fn: Optional[FetchActions] = None,
    ):
        self.db = db
        # Stamped on price_revisions rows (#193); None outside a sync job.
        self.sync_id = sync_id
        self.fetch_bars = fetch_bars or download_stock_data
        self.fetch_ticker_list = fetch_ticker_list or _default_fetch_ticker_list
        self.now = now or now_wib
        self.fetch_info = fetch_info or fetch_company_info
        self.fetch_actions = fetch_actions_fn or fetch_actions
        # What to do when a dividend rewrite is needed (#372): "apply" it, "defer" the ticker
        # (the run counts them first) or "report" it because the run is over its limit.
        self.rewrite_mode = "apply"

    def _activate(self, ticker: Ticker) -> None:
        """Mark a listed ticker active. After a long absence it needs a full signal scan (#374)."""
        if ticker.is_active:
            return
        ticker.is_active = True
        last_bar = self.db.scalar(
            select(func.max(DailyPrice.date)).where(DailyPrice.ticker_id == ticker.id)
        )
        if last_bar is None or (now_wib().date() - last_bar).days > DAILY_SCAN_COVERS_DAYS:
            ticker.signals_backfilled_at = None

    def sync_index_ticker_list(self, index: Index) -> Dict[str, Any]:
        """
        Sync the ticker list for an index from the remote source.
        Adds new tickers, deactivates removed tickers, reactivates returned tickers.

        When the remote source fails and a bundled snapshot exists for the index, the snapshot is
        used instead: tickers are added and reactivated but never deactivated, because a snapshot
        can be older than the database.
        """
        source = "remote"
        try:
            remote_tickers = set(self.fetch_ticker_list(index.code))
        except Exception as exc:
            snapshot = load_snapshot_tickers(index.code)
            if not snapshot:
                raise
            logger.warning(
                "Ticker list for %s: remote failed (%s: %s); using bundled snapshot (%d codes)",
                index.code,
                type(exc).__name__,
                exc,
                len(snapshot),
            )
            remote_tickers = set(snapshot)
            source = "snapshot"

        suspended_symbols = set(load_suspended_tickers(index.code))
        remote_tickers -= suspended_symbols

        # Membership (#140): a ticker belongs to an index through index_tickers, so one listing
        # (exchange, symbol) can sit in several indexes. tickers.is_active stays the "any active
        # membership" flag that the rest of the app filters on.
        memberships = {
            m.ticker.symbol: m
            for m in self.db.query(IndexTicker)
            .options(joinedload(IndexTicker.ticker))
            .filter(IndexTicker.index_id == index.id)
            .all()
        }
        db_symbols = set(memberships.keys())

        new_symbols = remote_tickers - db_symbols
        removed_symbols = db_symbols - remote_tickers
        existing_symbols = db_symbols & remote_tickers

        exchange = index.exchange or "IDX"
        listed = (
            {
                t.symbol: t
                for t in self.db.query(Ticker)
                .filter(Ticker.exchange == exchange, Ticker.symbol.in_(new_symbols))
                .all()
            }
            if new_symbols
            else {}
        )
        for symbol in sorted(new_symbols):
            ticker = listed.get(symbol)
            if ticker is None:
                ticker = Ticker(
                    symbol=symbol,
                    index_id=index.id,
                    exchange=exchange,
                    currency=index.currency or "IDR",
                    timezone=index.timezone or "Asia/Jakarta",
                    asset_class=index.asset_class or "equity",
                    is_active=True,
                )
                # The home-index membership row is added by the Ticker after_insert hook.
                self.db.add(ticker)
            else:
                self._activate(ticker)
                self.db.add(IndexTicker(index=index, ticker=ticker, is_active=True))
        self.db.flush()

        deactivated_count = 0
        to_deactivate = removed_symbols if source == "remote" else (db_symbols & suspended_symbols)
        for symbol in to_deactivate:
            membership = memberships[symbol]
            if membership.is_active:
                membership.is_active = False
                deactivated_count += 1
        self.db.flush()
        for symbol in to_deactivate:
            ticker = memberships[symbol].ticker
            still_listed = self.db.scalar(
                select(func.count())
                .select_from(IndexTicker)
                .where(IndexTicker.ticker_id == ticker.id, IndexTicker.is_active.is_(True))
            )
            if ticker.is_active and not still_listed:
                ticker.is_active = False

        reactivated_count = 0
        for symbol in existing_symbols:
            membership = memberships[symbol]
            if not membership.is_active:
                membership.is_active = True
                reactivated_count += 1
            self._activate(membership.ticker)

        self.db.commit()

        return {
            "added": len(new_symbols),
            "deactivated": deactivated_count,
            "reactivated": reactivated_count,
            "total_remote": len(remote_tickers),
            "total_db": len(db_symbols),
            "source": source,
        }

    def get_last_sync_date(self, ticker_id: int) -> Optional[date]:
        """Get the last date for which we have price data"""
        return self.db.scalar(
            select(func.max(DailyPrice.date)).where(DailyPrice.ticker_id == ticker_id)
        )

    def get_or_create_sync_status(self, ticker_id: int) -> SyncStatus:
        """Get or create sync status for a ticker"""
        sync_status = self.db.query(SyncStatus).filter(SyncStatus.ticker_id == ticker_id).first()
        if not sync_status:
            sync_status = SyncStatus(ticker_id=ticker_id)
            self.db.add(sync_status)
            self.db.commit()
            self.db.refresh(sync_status)
        return sync_status

    def fetch_target(self, ticker: Ticker) -> tuple[str, str]:
        """``(symbol, suffix)`` to ask the data source for (#140, #142)."""
        if ticker.provider_symbol:
            # Full source symbol override (#140), e.g. "BRK-B" or "0700.HK".
            return ticker.provider_symbol, ""
        if ticker.exchange in US_EXCHANGES:
            # Yahoo writes US share classes with a dash: BRK.B -> BRK-B (#142).
            return ticker.symbol.replace(".", "-"), ""
        index = self.db.get(Index, ticker.index_id)
        suffix = index.yfinance_suffix if index and index.yfinance_suffix else ""
        return ticker.symbol, suffix

    def _company_info_fresh(self, ticker_id: int, now: datetime) -> bool:
        """True while the newest key_metrics row is younger than SYNC_COMPANY_INFO_MAX_AGE_DAYS."""
        max_age = settings.SYNC_COMPANY_INFO_MAX_AGE_DAYS
        if max_age <= 0:
            return False
        newest = self.db.scalar(
            select(func.max(KeyMetric.last_updated)).where(KeyMetric.ticker_id == ticker_id)
        )
        if newest is None:
            return False
        return now - newest < timedelta(days=max_age)

    def sync_ticker(
        self,
        ticker: Ticker,
        start_date: Optional[str] = None,
        full_recompute: bool = False,
    ) -> Dict[str, Any]:
        """
        Sync one ticker: download bars, upsert prices, recompute and upsert indicators.

        - Re-fetches SYNC_REFETCH_DAYS before the last stored bar so revisions are picked up.
        - Never stores a bar that may still change, judged on the listing's own clock and close
          (``tickers.timezone``/``exchange``/``asset_class``, see app.sync.market_time, #141).
        - Indicators are recomputed on the full history but only rows from the earliest changed
          price date onward are written (all rows when full_recompute=True).
        On failure the error is recorded in sync_status and the exception is re-raised.
        """
        ticker_id, symbol = ticker.id, ticker.symbol
        sync_status = self.get_or_create_sync_status(ticker_id)
        previous_status, previous_error = sync_status.status, sync_status.error_message
        try:
            sync_status.status = "syncing"
            sync_status.error_message = None
            self.db.commit()

            fetch_symbol, suffix = self.fetch_target(ticker)

            now = self.now()
            last_stored = self.get_last_sync_date(ticker_id)
            start = fetch_start(last_stored, start_date)
            listing_today = local_today(now, ticker.timezone)
            end = f"{listing_today.isoformat()} 23:59:59"

            df = self.fetch_bars(fetch_symbol, start, end, suffix)
            if (df is None or df.empty) and (last_stored is None or full_recompute):
                # Empty on an incremental run is normal (holiday, no trade yet); on a first or
                # full sync it means the source does not know the symbol, so it must show up
                # as a failure instead of a silent "completed" with no data.
                raise NoPriceDataError(
                    f"source returned no price data for {fetch_symbol}{suffix} "
                    "(suspended, delisted or unknown symbol)"
                )
            if df is not None and not df.empty:
                df = drop_unfinished_bars(
                    df,
                    now,
                    exchange=ticker.exchange,
                    asset_class=ticker.asset_class,
                    tz=ticker.timezone,
                )

            prices_written = 0
            indicators_written = 0
            correction_outcomes: list[CorrectionOutcome] = []
            if df is not None and not df.empty:
                df, correction_outcomes = apply_price_corrections(
                    df,
                    exchange=ticker.exchange,
                    symbol=ticker.symbol,
                )
                if correction_outcomes:
                    record_correction_outcomes(self.db, correction_outcomes, now)
            if df is not None and not df.empty:
                applied = self._rewrite_for_dividends(ticker, df, last_stored, listing_today)
                prices_written, earliest_changed = self._upsert_prices(ticker_id, df)
                if applied:
                    earliest_changed = applied[-1].log.first_date or earliest_changed
                if full_recompute or last_stored is None or applied:
                    since = None
                else:
                    since = earliest_changed
                if full_recompute or earliest_changed is not None:
                    indicators_written = self._calculate_and_upsert_indicators(ticker_id, since)
                regrade(self.db, ticker, applied)
                # Commit prices and indicators atomically in one transaction (#53).
                self.db.commit()
            elif correction_outcomes:
                self.db.commit()

            # Prices and indicators are committed at this point; company info is best effort
            # and never fails the ticker (see update_company_info).
            info_updated = False
            refresh_info = (prices_written > 0 or last_stored is None or full_recompute) and (
                full_recompute
                or last_stored is None
                or not self._company_info_fresh(ticker_id, now)
            )
            if settings.SYNC_COMPANY_INFO and refresh_info:
                info_updated = self.update_company_info(
                    ticker, suffix, listing_today, fetch_symbol=fetch_symbol
                )

            sync_status.status = "completed"
            sync_status.last_sync_date = self.get_last_sync_date(ticker_id)
            sync_status.last_sync_timestamp = datetime.now(timezone.utc)
            self.db.commit()

            result: Dict[str, Any] = {
                "symbol": symbol,
                "new_prices": prices_written,
                "indicators_calculated": indicators_written,
                "company_info_updated": info_updated,
            }
            if prices_written == 0:
                result["message"] = "No new data available"
            return result

        except RewriteDeferredError:
            self.db.rollback()  # nothing was written; the run comes back to this ticker
            sync_status.status = previous_status
            sync_status.error_message = previous_error
            self.db.commit()
            raise
        except Exception as exc:
            self.db.rollback()
            self.record_ticker_error(ticker_id, exc)
            raise

    def _rewrite_for_dividends(
        self,
        ticker: Ticker,
        df: pd.DataFrame,
        last_stored: Optional[date],
        listing_today: date,
    ) -> list[Applied]:
        """Scale the older bars by a new dividend's factor, before the window is upserted."""
        market = rewrite_market(ticker.exchange)
        limit = settings.dividend_rewrite_limit(market)
        if limit is None or last_stored is None:
            return []
        plan: Plan = plan_for_sync(
            self.db,
            ticker,
            df,
            listing_today,
            self.fetch_actions,
            self.fetch_target(ticker),
        )
        if plan.problem is not None:
            record_report(self.db, ticker.id, plan.problem)
            return []
        if not plan.rescales:
            return []
        if self.rewrite_mode == "defer":
            raise RewriteDeferredError(ticker.symbol)
        if self.rewrite_mode == "report":
            detail = f"more than {limit} {market} tickers in one run"
            record_report(
                self.db, ticker.id, Problem("over_limit", plan.rescales[0].ex_date, detail)
            )
            return []
        return apply_rescales(
            self.db, ticker.id, plan.rescales, source="sync", keep=set(fetched_closes(df))
        )

    def update_company_info(
        self,
        ticker: Ticker,
        suffix: str,
        observed: date,
        fetch_symbol: Optional[str] = None,
    ) -> bool:
        """Refresh name/sector/industry and upsert today's key_metrics row from the source.

        Best effort, in its own transaction: a failure is logged and rolled back, and the ticker
        still counts as synced (prices are the critical data). Returns True if anything was
        written. Empty fields never overwrite stored values.
        """
        ticker_id = ticker.id
        symbol = fetch_symbol or ticker.symbol
        try:
            info = self.fetch_info(symbol, suffix) or {}
            profile = parse_profile(info)
            metrics = parse_key_metrics(info)
            if not profile and not metrics:
                logger.info("No company info from source for %s%s", symbol, suffix)
                return False
            row = self.db.get(Ticker, ticker_id)
            if row is not None:
                for field, value in profile.items():
                    setattr(row, field, value)
            if metrics:
                values = {"ticker_id": ticker_id, "observation_date": observed, **metrics}
                stmt = insert(KeyMetric).values(values)
                self.db.execute(
                    stmt.on_conflict_do_update(
                        constraint="uq_key_metrics_ticker_id_observation_date",
                        set_={
                            **{col: stmt.excluded[col] for col in metrics},
                            "last_updated": func.now(),
                        },
                    )
                )
            self.db.commit()
            return True
        except Exception as exc:
            self.db.rollback()
            logger.warning(
                "Company info update failed for %s: %s: %s", symbol, type(exc).__name__, exc
            )
            return False

    def record_ticker_error(self, ticker_id: int, exc: BaseException) -> None:
        """Persist a per-ticker failure in sync_status (best effort, own transaction)."""
        message = f"{type(exc).__name__}: {exc}"[:ERROR_MESSAGE_MAX]
        try:
            status = self.db.query(SyncStatus).filter(SyncStatus.ticker_id == ticker_id).first()
            if status is None:
                status = SyncStatus(ticker_id=ticker_id)
                self.db.add(status)
            status.status = "error"
            status.error_message = message
            status.last_sync_timestamp = datetime.now(timezone.utc)
            self.db.commit()
        except Exception:
            self.db.rollback()
            logger.exception("Could not record sync error for ticker_id=%s", ticker_id)

    def _upsert_prices(self, ticker_id: int, df: pd.DataFrame) -> tuple[int, Optional[date]]:
        """Upsert bars; return (rows inserted or changed, earliest such date)."""
        rows: List[Dict[str, Any]] = []
        for record in df.to_dict("records"):
            close = record.get("Close")
            if pd.isna(close):
                continue  # a bar without a close is unusable; leave it for a later run
            volume = record.get("Volume")
            adj_close = record.get("Adj Close", close)
            rows.append(
                {
                    "ticker_id": ticker_id,
                    "date": record["Date"],
                    "open": _float_or_none(record.get("Open")),
                    "high": _float_or_none(record.get("High")),
                    "low": _float_or_none(record.get("Low")),
                    "close": float(close),
                    "volume": int(volume) if pd.notna(volume) else None,
                    "adj_close": _float_or_none(adj_close),
                }
            )

        # One row per date: a multi-row ON CONFLICT DO UPDATE may not touch the same key twice,
        # and the source occasionally repeats a date. The last occurrence wins.
        rows = list({row["date"]: row for row in rows}.values())

        changed_dates: List[date] = []
        table = DailyPrice.__table__
        for chunk in _chunks(rows):
            stored_closes = self._stored_closes(ticker_id, [row["date"] for row in chunk])
            stmt = insert(DailyPrice).values(chunk)
            upsert = stmt.on_conflict_do_update(
                constraint="uq_prices_ticker_id_date",
                set_={col: stmt.excluded[col] for col in PRICE_COLUMNS},
                where=or_(
                    *(table.c[col].is_distinct_from(stmt.excluded[col]) for col in PRICE_COLUMNS)
                ),
            ).returning(table.c.date)
            changed = self.db.scalars(upsert).all()
            changed_dates.extend(changed)
            self._record_revisions(ticker_id, chunk, changed, stored_closes)
        self.db.flush()
        return len(changed_dates), (min(changed_dates) if changed_dates else None)

    def _stored_closes(self, ticker_id: int, dates: List[date]) -> Dict[date, float]:
        rows = self.db.execute(
            select(DailyPrice.date, DailyPrice.close).where(
                DailyPrice.ticker_id == ticker_id, DailyPrice.date.in_(dates)
            )
        ).all()
        return {d: float(c) for d, c in rows if c is not None}

    def _record_revisions(
        self,
        ticker_id: int,
        chunk: List[Dict[str, Any]],
        changed: Sequence[date],
        stored_closes: Dict[date, float],
    ) -> None:
        """Log every stored close this upsert changed (#193 history_rewrites)."""
        new_close = {row["date"]: row["close"] for row in chunk}
        revisions = [
            PriceRevision(
                ticker_id=ticker_id,
                date=d,
                old_close=stored_closes[d],
                new_close=new_close[d],
                sync_id=self.sync_id,
            )
            for d in changed
            if d in stored_closes and stored_closes[d] != new_close[d]
        ]
        if revisions:
            self.db.add_all(revisions)

    def _calculate_and_upsert_indicators(self, ticker_id: int, since: Optional[date] = None) -> int:
        """Recompute all indicators on the full price history; upsert rows from `since` on."""
        prices = (
            self.db.query(DailyPrice)
            .filter(DailyPrice.ticker_id == ticker_id)
            .order_by(DailyPrice.date.asc())
            .all()
        )
        if not prices:
            return 0

        df = pd.DataFrame(
            [
                {
                    "date": p.date,
                    "open": p.open,
                    "high": p.high,
                    "low": p.low,
                    "close": p.close,
                    "volume": p.volume,
                }
                for p in prices
            ]
        )

        written = 0
        for period in self.MA_PERIODS:
            results = _indicator("sma", window=period).calculate(df)
            written += self._save_indicator_results(ticker_id, "sma", period, results, since)
            results = _indicator("ema", window=period).calculate(df)
            written += self._save_indicator_results(ticker_id, "ema", period, results, since)

        # MACD in both modes so chart endpoints can switch without recomputing.
        for ma_type, indicator_type in (("sma", self.MACD_SMA_TYPE), ("ema", self.MACD_EMA_TYPE)):
            results = _indicator("macd", ma_type=ma_type).calculate(df)
            written += self._save_indicator_results(ticker_id, indicator_type, None, results, since)

        results = _indicator("rsi").calculate(df)
        written += self._save_indicator_results(ticker_id, "rsi", 14, results, since)

        results = _indicator("vwap").calculate(df)
        written += self._save_indicator_results(ticker_id, "vwap", None, results, since)

        return written

    def _save_macd_for_dataframe(
        self,
        ticker_id: int,
        df: pd.DataFrame,
        ma_type: str,
        indicator_type: str,
    ) -> int:
        """Calculate and store MACD values for a DataFrame in one MA mode."""
        macd_indicator = _indicator("macd", ma_type=ma_type)
        results = macd_indicator.calculate(df)
        return self._save_indicator_results(
            ticker_id=ticker_id,
            indicator_type=indicator_type,
            window_period=None,
            results=results,
        )

    def migrate_macd_modes(
        self, index_id: Optional[int] = None, include_inactive: bool = False
    ) -> Dict[str, Any]:
        """
        Migrate legacy MACD rows and backfill mode-specific MACD datasets.

        Steps:
        1. Rename legacy `macd` rows to `macd_ema`.
        2. Recalculate and upsert both `macd_ema` and `macd_sma` from price history.
        """
        ticker_query = self.db.query(Ticker)
        if index_id is not None:
            ticker_query = ticker_query.filter(in_index(index_id, active_only=not include_inactive))
        if not include_inactive:
            ticker_query = ticker_query.filter(Ticker.is_active == True)

        tickers = ticker_query.all()
        ticker_ids = [ticker.id for ticker in tickers]

        if not ticker_ids:
            return {
                "tickers_processed": 0,
                "legacy_rows_migrated": 0,
                "macd_sma_added": 0,
                "macd_ema_added": 0,
                "message": "No tickers matched migration filter",
            }

        legacy_rows = (
            self.db.query(TechnicalIndicator)
            .filter(
                TechnicalIndicator.ticker_id.in_(ticker_ids),
                TechnicalIndicator.indicator_type == self.MACD_LEGACY_TYPE,
            )
            .all()
        )

        legacy_rows_migrated = 0
        duplicate_legacy_rows_removed = 0
        for row in legacy_rows:
            existing_ema = (
                self.db.query(TechnicalIndicator)
                .filter(
                    and_(
                        TechnicalIndicator.ticker_id == row.ticker_id,
                        TechnicalIndicator.date == row.date,
                        TechnicalIndicator.indicator_type == self.MACD_EMA_TYPE,
                        TechnicalIndicator.window_period == row.window_period,
                    )
                )
                .first()
            )

            if existing_ema:
                if not existing_ema.extra_data and row.extra_data:
                    existing_ema.extra_data = row.extra_data
                self.db.delete(row)
                duplicate_legacy_rows_removed += 1
                continue

            row.indicator_type = self.MACD_EMA_TYPE
            legacy_rows_migrated += 1

        self.db.commit()

        macd_sma_added = 0
        macd_ema_added = 0
        tickers_processed = 0

        for ticker in tickers:
            prices = (
                self.db.query(DailyPrice)
                .filter(DailyPrice.ticker_id == ticker.id)
                .order_by(DailyPrice.date.asc())
                .all()
            )

            if not prices:
                continue

            df = pd.DataFrame(
                [
                    {
                        "date": p.date,
                        "open": p.open,
                        "high": p.high,
                        "low": p.low,
                        "close": p.close,
                        "volume": p.volume,
                    }
                    for p in prices
                ]
            )

            macd_ema_added += self._save_macd_for_dataframe(
                ticker_id=ticker.id,
                df=df,
                ma_type="ema",
                indicator_type=self.MACD_EMA_TYPE,
            )
            macd_sma_added += self._save_macd_for_dataframe(
                ticker_id=ticker.id,
                df=df,
                ma_type="sma",
                indicator_type=self.MACD_SMA_TYPE,
            )
            self.db.commit()
            tickers_processed += 1

        return {
            "tickers_processed": tickers_processed,
            "legacy_rows_migrated": legacy_rows_migrated,
            "duplicate_legacy_rows_removed": duplicate_legacy_rows_removed,
            "macd_sma_added": macd_sma_added,
            "macd_ema_added": macd_ema_added,
            "message": "MACD mode migration completed",
        }

    def _save_indicator_results(
        self,
        ticker_id: int,
        indicator_type: str,
        window_period: Optional[int],
        results: List[IndicatorResult],
        since: Optional[date] = None,
    ) -> int:
        """Upsert indicator values on the natural key; return rows inserted or changed."""
        rows = [
            {
                "ticker_id": ticker_id,
                "date": r.date,
                "indicator_type": indicator_type,
                "window_period": window_period,
                "value": r.value,
                "extra_data": json.dumps(r.metadata) if r.metadata else None,
            }
            for r in results
            if since is None or r.date >= since
        ]
        table = TechnicalIndicator.__table__
        written = 0
        for chunk in _chunks(rows):
            stmt = insert(TechnicalIndicator).values(chunk)
            upsert = stmt.on_conflict_do_update(
                constraint="uq_technical_indicators_natural_key",
                set_={"value": stmt.excluded.value, "extra_data": stmt.excluded.extra_data},
                where=or_(
                    table.c.value.is_distinct_from(stmt.excluded.value),
                    table.c.extra_data.is_distinct_from(stmt.excluded.extra_data),
                ),
            ).returning(table.c.id)
            written += len(self.db.scalars(upsert).all())
        self.db.flush()
        return written
