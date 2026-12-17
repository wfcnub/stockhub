"""Response models for ``GET /health/data`` (#193)."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field

DataHealthStatus = Literal["ok", "warn", "fail"]


class DataHealthThreshold(BaseModel):
    warn: int
    fail: int


class DataHealthCheck(BaseModel):
    id: str = Field(
        description="stale_bars | missing_sessions | zero_null_ohlc | history_rewrites | "
        "price_spikes | sync_missed | late_macro_series | obsolete_corrections | "
        "dividend_rewrites; "
        "clients should show unknown ids as they are"
    )
    status: DataHealthStatus
    count: int = Field(
        description="Affected tickers; for sync_missed the most trading days missed by one index"
    )
    threshold: DataHealthThreshold
    sample_tickers: list[str] = Field(
        description="At most 10 symbols (index codes for sync_missed, "
        "series codes for late_macro_series)"
    )
    detail: str | None = None


class DataHealthResponse(BaseModel):
    generated_at: dt.datetime
    last_run_at: dt.datetime | None = Field(description="The latest finished sync job")
    index: str | None = Field(description="The index checked; null for all active indexes")
    status: DataHealthStatus = Field(description="The worst check status")
    checks: list[DataHealthCheck]
