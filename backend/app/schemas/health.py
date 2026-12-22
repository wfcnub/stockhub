"""Response models for ``GET /health/data`` (#193)."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field

DataHealthStatus = Literal["ok", "warn", "fail"]


class DataHealthThreshold(BaseModel):
    warn: int
    fail: int


class ScheduledJob(BaseModel):
    """The last known result of one scheduled server job (#360)."""

    job: str = Field(description="Job name, e.g. sync-jci, backup or disk-check")
    state: Literal[
        "running",
        "ok",
        "failed",
        "killed",
        "timeout",
        "skipped_low_disk",
        "unknown",
        "warn",
        "critical",
    ] = Field(
        description="warn and critical only for disk-check (free disk space). unknown: no "
        "readable status file"
    )
    started_at: dt.datetime | None
    ended_at: dt.datetime | None = Field(description="For disk-check the time of the check")
    last_ok_at: dt.datetime | None = Field(description="End of the last run that went well")
    missed: bool = Field(description="A run that went well is overdue")


class DataHealthCheck(BaseModel):
    id: str = Field(
        description="stale_bars | missing_sessions | zero_null_ohlc | history_rewrites | "
        "price_spikes | sync_missed | late_macro_series | obsolete_corrections | "
        "dividend_rewrites | jobs; "
        "clients should show unknown ids as they are"
    )
    status: DataHealthStatus
    count: int = Field(
        description="Affected tickers; for sync_missed the most trading days missed by one "
        "index; for jobs the rows that need attention"
    )
    threshold: DataHealthThreshold
    sample_tickers: list[str] = Field(
        description="At most 10 symbols (index codes for sync_missed, "
        "series codes for late_macro_series)"
    )
    detail: str | None = None
    jobs: list[ScheduledJob] | None = Field(None, description="Only for the jobs check")


class DataHealthResponse(BaseModel):
    generated_at: dt.datetime
    last_run_at: dt.datetime | None = Field(description="The latest finished sync job")
    index: str | None = Field(description="The index checked; null for all active indexes")
    status: DataHealthStatus = Field(description="The worst check status")
    checks: list[DataHealthCheck]
