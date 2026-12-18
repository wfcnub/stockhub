"""Divergence and triangle responses."""

from typing import Literal

from pydantic import BaseModel, Field


class DivergencePoint(BaseModel):
    timestamp: int
    low: float
    close: float
    rsi_14: float


class DivergenceEvent(BaseModel):
    strategy_type: Literal["BULLISH_CONFIRMED", "BULLISH_AGGRESSIVE", "BULLISH_EMERGING"]
    type: Literal["regular", "hidden"]
    logic_type: Literal["regular", "hidden"]
    line_style: Literal["dashed", "dotted"]
    color_hex: str
    grade: Literal["oversold", "neutral"]
    confirmation_degree: int
    p1: DivergencePoint
    p2: DivergencePoint
    trough_timestamp: int
    confirmation_timestamp: int
    signal_timestamp: int
    invalidation_level: float
    action: str
    is_invalidated: bool


class DivergenceScreenerEvent(DivergenceEvent):
    symbol: str
    name: str | None
    exchange: str = Field("IDX", description="Listing exchange code")
    currency: str = Field("IDR", description="Quote currency of the prices")
    asset_class: str = Field("equity")
    avg_traded_value_20d: float | None = None
    edge_status: Literal["edge", "no_edge", "unproven"] = "unproven"
    expectancy_pct: float | None = Field(
        None,
        description=(
            "Net expectancy (%) of the row's strategy at the detector's default horizon (20 "
            "bars), from the same home-index stats row as edge_status; null without one (#324)."
        ),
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


class TickerDivergencesResponse(BaseModel):
    symbol: str
    include_invalidated: bool
    events: list[DivergenceEvent]


class DivergenceScreenerResponse(BaseModel):
    lookback_days: int
    include_invalidated: bool
    min_traded_value: float | None = None
    count: int
    results: list[DivergenceScreenerEvent]


class TriangleLine(BaseModel):
    start_timestamp: int
    start_price: float
    end_timestamp: int
    end_price: float


class TriangleEvent(BaseModel):
    triangle_type: Literal["symmetrical", "ascending", "descending"]
    state: Literal["potential", "breakout"]
    breakout_direction: Literal["bullish", "bearish"] | None
    line_style: Literal["dashed", "solid"]
    color_hex: str
    confidence_level: Literal["low", "medium", "high"]
    confidence_score: int
    upper_touch_count: int
    lower_touch_count: int
    total_touch_count: int
    breakout_close_count: int
    volume_ratio: float | None
    upper_line: TriangleLine
    lower_line: TriangleLine
    formation_start_timestamp: int
    apex_timestamp: int
    signal_timestamp: int
    invalidation_level: float | None
    action: str


class TriangleScreenerEvent(TriangleEvent):
    symbol: str
    name: str | None
    exchange: str = Field("IDX", description="Listing exchange code")
    currency: str = Field("IDR", description="Quote currency of the prices")
    asset_class: str = Field("equity")
    avg_traded_value_20d: float | None = None
    edge_status: Literal["edge", "no_edge", "unproven"] = "unproven"
    expectancy_pct: float | None = Field(
        None,
        description=(
            "Net expectancy (%) of the row's strategy at the detector's default horizon (20 "
            "bars), from the same home-index stats row as edge_status; null without one (#324)."
        ),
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


class TickerTrianglesResponse(BaseModel):
    symbol: str
    events: list[TriangleEvent]


class TriangleScreenerResponse(BaseModel):
    lookback_days: int
    min_traded_value: float | None = None
    count: int
    results: list[TriangleScreenerEvent]
