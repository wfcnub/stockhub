"""Strategy lab request and response (#153)."""

from __future__ import annotations

from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.schemas.common import NoNulStr

Tier = Literal["low", "mid", "high", "unknown"]


class LabRule(BaseModel):
    detector_id: NoNulStr = Field(..., min_length=1, max_length=64)
    version: Optional[NoNulStr] = Field(
        None, max_length=32, description="Detector version; default the registry default"
    )
    sub_types: Optional[list[NoNulStr]] = Field(None, max_length=16)
    direction: Optional[Literal["bullish", "bearish"]] = None
    bucket: dict[NoNulStr, list[NoNulStr]] = Field(
        default_factory=dict,
        description="Bucket key -> allowed values (any of); keys must be the detector's",
    )


class LabAuditRequest(BaseModel):
    rules: list[LabRule] = Field(..., min_length=1, max_length=8)
    index_code: Optional[NoNulStr] = Field(None, max_length=20)
    liquidity_tiers: Optional[list[Tier]] = None
    mcap_tiers: Optional[list[Tier]] = None
    start: Optional[date] = None
    end: Optional[date] = None
    horizon: int = Field(20, ge=1, le=365)
    exit: Literal["invalidation", "horizon"] = "invalidation"
    max_positions: int = Field(10, ge=1, le=100)
    one_per_ticker: bool = True
    seed: int = Field(
        0,
        ge=0,
        le=2_147_483_647,
        description="Seed of the same-day tie-break hash (after liquidity tier)",
    )
    split: bool = Field(
        False,
        description=(
            "Also return the audit of the dev half (signals up to 2023-12-31) and the test "
            "half (2024-01-01 onward) separately, to check a rule set out of sample"
        ),
    )


class LabTradeStats(BaseModel):
    n: int
    win_rate: Optional[float]
    avg_return_pct: Optional[float]
    median_return_pct: Optional[float]
    profit_factor: Optional[float]
    avg_hold_bars: Optional[float]


class LabRuleStats(BaseModel):
    rule_index: int
    detector_id: str
    detector_version: str
    matched: int
    skipped_capacity: int
    taken: LabTradeStats


class LabPortfolio(BaseModel):
    start_equity: float
    final_equity: float
    total_return_pct: float
    excess_total_return_pct: Optional[float]
    cagr_pct: Optional[float]
    max_drawdown_pct: float
    first_entry: Optional[str]
    last_exit: Optional[str]
    skipped_capacity: int
    skipped_same_ticker: int
    capped_trades: int


class LabBenchmarkPoint(BaseModel):
    date: str
    equity: float


class LabBenchmark(BaseModel):
    index_code: str
    series: str
    start: str
    end: str
    total_return_pct: float
    cagr_pct: Optional[float]
    equity: list[LabBenchmarkPoint]


class LabEquityPoint(BaseModel):
    date: str
    equity: float
    drawdown_pct: float


class LabMonth(BaseModel):
    year: int
    month: int
    return_pct: float
    trades: int


class LabTrade(BaseModel):
    event_id: int
    symbol: str
    rule_index: int
    detector_id: str
    sub_type: str
    direction: str
    entry_date: str
    exit_date: str
    exit_bar: int
    return_pct: float


class LabAuditCore(BaseModel):
    horizon: int
    exit: str
    matched: int
    pending: int
    all_signals: LabTradeStats
    taken: LabTradeStats
    portfolio: LabPortfolio
    benchmark: Optional[LabBenchmark]
    seed: int
    rules: list[LabRuleStats]
    equity: list[LabEquityPoint]
    monthly: list[LabMonth]
    trades: list[LabTrade]
    trades_truncated: bool


class LabSplit(BaseModel):
    dev_end: str
    test_start: str
    dev: Optional[LabAuditCore] = Field(
        None, description="null when start is after dev_end (no dev-period signals requested)"
    )
    test: Optional[LabAuditCore] = Field(
        None, description="null when end is before test_start (no test-period signals requested)"
    )


class LabAuditResponse(LabAuditCore):
    split: Optional[LabSplit] = Field(None, description="Only when the request sets split")


class ShadowEquityPoint(BaseModel):
    date: str
    equity: float
    drawdown_pct: float


class ShadowPaper(BaseModel):
    trades: int
    final_equity: float
    total_return_pct: float
    max_drawdown_pct: float
    first_entry: Optional[str]
    equity: list[ShadowEquityPoint]


class ShadowDetectorRow(BaseModel):
    detector_id: str
    detector_version: str
    live_signals: int
    pending: int
    resolved_before_entry: int
    window_trades: int
    window_expectancy_pct: Optional[float]
    window_graded_expectancy_pct: Optional[float]
    window_index_return_pct: Optional[float]
    window_excess_pct: Optional[float]
    window_index_trades: int
    window_win_rate: Optional[float]
    avg_lag_bars: Optional[float]
    status: Literal["above_zero", "below_zero", "low_sample", "no_live_data"]
    paper: ShadowPaper


class ShadowLeaderboardResponse(BaseModel):
    as_of: str
    window_days: int
    min_trades: int
    live_lag_days: int
    index_code: Optional[str]
    detectors: list[ShadowDetectorRow]
