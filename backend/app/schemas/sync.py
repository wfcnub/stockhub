"""Sync routes."""

from datetime import date
from typing import Literal

from pydantic import BaseModel

SyncApiStatus = Literal["pending", "in_progress", "completed", "failed", "cancelled"]


class SyncStartResponse(BaseModel):
    sync_id: str
    index_code: str
    status: Literal["in_progress"]
    message: str


class SyncProgress(BaseModel):
    total_tickers: int
    processed_tickers: int
    failed_tickers: int
    percent_complete: float
    current_ticker: str | None
    estimated_remaining_seconds: int


class SyncProgressResponse(BaseModel):
    sync_id: str
    status: SyncApiStatus
    progress: SyncProgress


class SyncIdleResponse(BaseModel):
    status: Literal["idle"] = "idle"


class SyncStopResponse(BaseModel):
    sync_id: str
    status: SyncApiStatus
    message: str


class MigrateMacdResponse(BaseModel):
    """Counters come from `DataSyncService.migrate_macd_modes`; the no-match answer has fewer."""

    index_code: str | None
    include_inactive: bool
    tickers_processed: int
    legacy_rows_migrated: int
    duplicate_legacy_rows_removed: int | None = None
    macd_sma_added: int
    macd_ema_added: int
    message: str


class InitIndexResponse(BaseModel):
    id: int
    code: str
    name: str
    yfinance_suffix: str


class DiscoverResponse(BaseModel):
    index_code: str
    added: int
    deactivated: int
    reactivated: int
    total_remote: int
    total_active_tickers: int


class SyncStatusResponse(BaseModel):
    symbol: str
    name: str | None
    is_active: bool
    last_sync_date: date | None
    last_sync_timestamp: str | None
    status: str
