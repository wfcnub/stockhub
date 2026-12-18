"""Response models for the signal alert API (#155)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class AlertAudit(BaseModel):
    horizon_bars: int
    n: int
    win_rate: float | None = None
    expectancy_pct: float | None = None
    baseline_excess_pct: float | None = None
    low_sample: bool


class SignalAlert(BaseModel):
    event_id: int
    symbol: str
    index_code: str
    detector_id: str
    detector_version: str
    signal_date: date
    direction: str
    sub_type: str
    entry_price: float
    invalidation_level: float | None = None
    target_level: float | None = None
    edge_status: Literal["edge", "no_edge", "unproven"]
    audit: AlertAudit | None = None
    same_day_count: int = Field(
        description="Active tickers of the market with this detector and direction that day (#354)."
    )
    same_day_share: float = Field(
        description="same_day_count over all active tickers of the market, 0 to 1."
    )
    market_wide: bool = Field(
        description="same_day_share of 0.05 or more and same_day_count of 10 or more."
    )
    rating_market: str | None = None
    rating_market_label: str | None = None
    market_edge_status: Literal["edge", "no_edge", "unproven"] = "unproven"
    profit_status: Literal["profitable", "losing", "unproven"] = "unproven"
    actionable: bool = False
    info_only: bool = False
    market_sample_count: int | None = None
    block_count: int | None = None
    block_unit: Literal["month", "quarter"] | None = None
    market_avg_net_return_pct: float | None = None
    net_ci_low: float | None = None
    net_ci_high: float | None = None
    market_avg_excess_return_pct: float | None = None
    market_excess_ci_low: float | None = None
    market_excess_ci_high: float | None = None
    stock_avg_return_pct: float | None = None
    market_inactive_ticker_count: int | None = None
    market_provisional_close_count: int | None = None


class SignalAlertsResponse(BaseModel):
    items: list[SignalAlert]
    next_cursor: int | None = Field(
        default=None,
        description="Pass as `since` to continue. Null when nothing newer exists.",
    )
