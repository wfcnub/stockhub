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


class SignalAlertsResponse(BaseModel):
    items: list[SignalAlert]
    next_cursor: int | None = Field(
        default=None,
        description="Pass as `since` to continue. Null when nothing newer exists.",
    )
