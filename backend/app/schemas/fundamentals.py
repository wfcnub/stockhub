"""Response models for the fundamentals screener (#194)."""

from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, Field


class FundamentalsRow(BaseModel):
    symbol: str
    name: str | None
    sector: str | None
    index_code: str
    exchange: str = Field("IDX", description="Listing exchange code")
    currency: str = Field("IDR", description="Quote currency of prices and market_cap")
    asset_class: str = Field("equity")
    as_of: dt.date | None = Field(description="observation_date of the latest key_metrics row")
    stale: bool = Field(
        description="as_of is missing or more than `stale_after_days` older than the newest as_of"
    )
    pe_ratio: float | None
    pbv: float | None
    dividend_yield: float | None = Field(description="percent")
    roe: float | None = Field(description="percent")
    eps: float | None
    market_cap: int | None = Field(description="quote currency")
    missing: list[str] = Field(description="fundamental fields that are null in the latest row")
    last_date: dt.date | None
    last_close: float | None
    avg_traded_value_20d: float | None
    active_signals: int = Field(description="signal events still pending at the default horizon")


class FundamentalsScreenerResponse(BaseModel):
    total: int
    newest_as_of: dt.date | None
    stale_after_days: int
    results: list[FundamentalsRow]


class FundamentalsFieldCoverage(BaseModel):
    field: str
    available: int
    coverage_pct: float | None


class FundamentalsCoverageResponse(BaseModel):
    index_code: str | None
    active_tickers: int
    with_metrics: int
    stale: int
    newest_as_of: dt.date | None
    oldest_as_of: dt.date | None
    stale_after_days: int
    fields: list[FundamentalsFieldCoverage]
