"""Pydantic response schemas for signal history, audit stats, and detector registry (#133)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

MaturityLiteral = Literal["stable", "experimental"]
DirectionLiteral = Literal["bullish", "bearish"]
OutcomeStatusLiteral = Literal["pending", "hit", "miss", "invalidated"]
EdgeStatusLiteral = Literal["edge", "no_edge", "unproven"]
ProfitStatusLiteral = Literal["profitable", "losing", "unproven"]
BlockUnitLiteral = Literal["month", "quarter"]


class AuditStatsResponse(BaseModel):
    """Summary grading statistics for a set of signals at one horizon."""

    n: int
    hits: int
    misses: int
    invalidated: int
    pending: int
    win_rate: float | None
    expectancy_pct: float | None
    ci_low: float | None
    ci_high: float | None
    win_rate_ci_low: float | None
    win_rate_ci_high: float | None
    avg_mfe_pct: float | None
    avg_mae_pct: float | None
    invalidation_rate: float | None
    baseline_excess_pct: float | None
    baseline_excess_ci_low: float | None = None
    baseline_excess_ci_high: float | None = None
    low_sample: bool
    horizon: int
    inactive_ticker_count: int | None = None
    edge_status: EdgeStatusLiteral = "unproven"
    rating_market: str | None = None
    rating_market_label: str | None = None
    market_edge_status: EdgeStatusLiteral = "unproven"
    profit_status: ProfitStatusLiteral = "unproven"
    actionable: bool = False
    info_only: bool = False
    market_sample_count: int | None = None
    block_count: int | None = None
    block_unit: BlockUnitLiteral | None = None
    market_avg_net_return_pct: float | None = None
    net_ci_low: float | None = None
    net_ci_high: float | None = None
    market_avg_excess_return_pct: float | None = None
    market_excess_ci_low: float | None = None
    market_excess_ci_high: float | None = None
    stock_avg_return_pct: float | None = None
    market_inactive_ticker_count: int | None = None
    market_provisional_close_count: int | None = None


class SimilarAuditStatsResponse(AuditStatsResponse):
    """Market-wide bucket stats plus the bucket key-values that were matched."""

    matched_keys: dict[str, str]


class StrategyTrackRecordResponse(BaseModel):
    """Measured track record sourced from persisted signal_bucket_stats (no hardcoded numbers)."""

    source: str
    detector_version: str
    evaluated_at: str
    horizons: dict[str, AuditStatsResponse]


class MarketRatingItemResponse(BaseModel):
    """Per-market, per-direction calendar-block rating for one strategy (#351, #352, #353)."""

    direction: DirectionLiteral
    rating_market: str
    rating_market_label: str
    horizon_bars: int
    sample_count: int
    block_count: int
    block_unit: BlockUnitLiteral
    avg_excess_return_pct: float | None = None
    excess_ci_low: float | None = None
    excess_ci_high: float | None = None
    avg_net_return_pct: float | None = None
    net_ci_low: float | None = None
    net_ci_high: float | None = None
    stock_avg_return_pct: float | None = None
    week_excess_ci_low: float | None = None
    week_excess_ci_high: float | None = None
    market_edge_status: EdgeStatusLiteral = "unproven"
    profit_status: ProfitStatusLiteral = "unproven"
    actionable: bool = False
    info_only: bool = False
    inactive_ticker_count: int | None = None
    provisional_close_count: int | None = None


class DetectorStrategyResponse(BaseModel):
    """Per-strategy maturity label and measured track record."""

    id: str
    maturity: MaturityLiteral
    edge_status: EdgeStatusLiteral = "unproven"
    edge_window_bars: int | None = None
    half_edge_bars: float | None = None
    track_record: StrategyTrackRecordResponse | None
    market_ratings: list[MarketRatingItemResponse] = Field(default_factory=list)


class DetectorRegistryItemResponse(BaseModel):
    """Public metadata for one registered detector plugin."""

    id: str
    name: str
    version: str
    description: str
    maturity: MaturityLiteral
    directions: list[str]
    sub_types: list[str]
    horizons: list[int]
    default_horizon: int
    bucket_keys: list[str]
    overlay_kind: str
    default_params: dict[str, Any]
    edge_status: EdgeStatusLiteral = "unproven"
    track_record: StrategyTrackRecordResponse | None
    strategies: list[DetectorStrategyResponse]


class DetectorsListResponse(BaseModel):
    """Response envelope for GET /api/v1/detectors."""

    detectors: list[DetectorRegistryItemResponse]


class SignalOutcomeResponse(BaseModel):
    """Graded forward outcome for one signal event at one horizon."""

    status: OutcomeStatusLiteral
    raw_return_pct: float | None
    net_return_pct: float | None
    exit_return_pct: float | None
    exit_bar: int | None
    fee_bps: float
    mfe_pct: float | None
    mae_pct: float | None
    bars_to_invalidation: int | None
    target_hit: bool | None
    bars_to_target: int | None


class SignalHistoryEventResponse(BaseModel):
    """One persisted historical signal event with its chart geometry and graded outcomes."""

    id: int
    detector_id: str
    detector_version: str
    signal_date: str
    direction: DirectionLiteral
    sub_type: str
    entry_price: float
    invalidation_level: float | None
    target_level: float | None
    bucket: dict[str, str]
    geometry: dict[str, Any]
    context: dict[str, Any]
    maturity: MaturityLiteral
    outcomes: dict[str, SignalOutcomeResponse]
    rating_market: str | None = None
    rating_market_label: str | None = None
    market_edge_status: EdgeStatusLiteral = "unproven"
    profit_status: ProfitStatusLiteral = "unproven"
    actionable: bool = False
    info_only: bool = False
    market_sample_count: int | None = None
    block_count: int | None = None
    block_unit: BlockUnitLiteral | None = None
    market_avg_net_return_pct: float | None = None
    net_ci_low: float | None = None
    net_ci_high: float | None = None
    market_avg_excess_return_pct: float | None = None
    market_excess_ci_low: float | None = None
    market_excess_ci_high: float | None = None
    stock_avg_return_pct: float | None = None
    market_inactive_ticker_count: int | None = None
    market_provisional_close_count: int | None = None


class TickerSignalHistoryResponse(BaseModel):
    """Response envelope for GET /api/v1/tickers/{symbol}/signals/history."""

    symbol: str
    horizon: int
    events: list[SignalHistoryEventResponse]
    ticker_summary: dict[str, AuditStatsResponse]
    view_summary: dict[str, AuditStatsResponse]
    similar_summary: dict[str, SimilarAuditStatsResponse]


class SignalSummaryResponse(BaseModel):
    """Response envelope for GET /api/v1/signals/summary."""

    detector_id: str
    detector_version: str
    scope: str
    bucket: dict[str, str]
    # Fire-time tier filters applied (#189): liquidity_tier and/or mcap_tier.
    tiers: dict[str, str] = Field(default_factory=dict)
    stats: AuditStatsResponse
    computed_at: str | None


class VersionCompareHorizon(BaseModel):
    """One grading horizon of GET /signals/compare: stats for both versions side by side."""

    horizon: int
    a: AuditStatsResponse
    b: AuditStatsResponse
    # b minus a, only when both have a value; positive means version b did better.
    baseline_excess_diff_pct: float | None
    win_rate_diff: float | None


class VersionCompareResponse(BaseModel):
    """Response envelope for GET /api/v1/signals/compare (#188)."""

    detector_id: str
    scope: str
    version_a: str
    version_b: str
    default_version: str
    # Registered versions plus any version with stored stats, oldest first.
    versions: list[str]
    horizons: list[VersionCompareHorizon]
    computed_at: str | None


class SimilarExampleResponse(BaseModel):
    """One recent historical signal from the same similarity bucket."""

    event_id: int
    symbol: str
    signal_date: str
    entry_price: float
    net_return_pct: float | None
    exit_return_pct: float | None
    status: OutcomeStatusLiteral


class SimilarSignalsResponse(BaseModel):
    """Response envelope for GET /api/v1/signals/{event_id}/similar."""

    event_id: int
    detector_id: str
    detector_version: str
    horizon: int
    scope: str
    matched_keys: dict[str, str]
    stats: AuditStatsResponse
    recent_examples: list[SimilarExampleResponse]


class ConfluenceComponentsResponse(BaseModel):
    """Score components, each in [0, 1] (#151)."""

    edge: float
    agreement: float
    freshness: float
    liquidity: float
    fundamentals: float


class MarketWideMoveResponse(BaseModel):
    """The largest market-wide move behind a confluence row (#354)."""

    detector_id: str
    direction: DirectionLiteral
    signal_date: str
    same_day_count: int
    same_day_share: float


class ConfluenceSignalResponse(BaseModel):
    """One live pending signal behind a confluence row."""

    event_id: int
    detector_id: str
    detector_version: str
    strategy_id: str
    direction: DirectionLiteral
    sub_type: str
    signal_date: str
    age_bars: int
    edge_status: EdgeStatusLiteral
    expectancy_pct: float | None = Field(
        default=None,
        description=(
            "Absolute net expectancy (%) of the strategy bucket at the default horizon, "
            "from the same home-index stats row as edge_status (#302, #318)."
        ),
    )
    edge_window_bars: int | None
    half_edge_bars: float | None
    same_day_count: int = Field(
        description=(
            "Active tickers of the same market (rating_market) with a signal from this detector "
            "in this direction on signal_date (#354)."
        )
    )
    same_day_share: float = Field(
        description="same_day_count over all active tickers of that market, 0 to 1."
    )
    market_wide: bool = Field(
        description="same_day_share of 0.05 or more and same_day_count of 10 or more."
    )
    rating_market: str | None = None
    rating_market_label: str | None = None
    market_edge_status: EdgeStatusLiteral = "unproven"
    profit_status: ProfitStatusLiteral = "unproven"
    actionable: bool = False
    info_only: bool = False
    market_sample_count: int | None = None
    block_count: int | None = None
    block_unit: BlockUnitLiteral | None = None
    market_avg_net_return_pct: float | None = None
    net_ci_low: float | None = None
    net_ci_high: float | None = None
    market_avg_excess_return_pct: float | None = None
    market_excess_ci_low: float | None = None
    market_excess_ci_high: float | None = None
    stock_avg_return_pct: float | None = None
    market_inactive_ticker_count: int | None = None
    market_provisional_close_count: int | None = None


class ConfluenceItemResponse(BaseModel):
    """One ticker's confluence row."""

    symbol: str
    index_code: str
    sector: str | None
    rating_market: str | None = None
    rating_market_label: str | None = None
    actionable: bool = False
    score: float | None = Field(description="Always null: the score is not validated (#221).")
    score_reason: str | None = None
    agreement_count: int = Field(
        description=(
            "Distinct detectors firing in the direction minus distinct ones firing the opposite "
            "way, floor 0; no_edge signals are not counted. First sort key."
        )
    )
    components: ConfluenceComponentsResponse
    market_wide_move: MarketWideMoveResponse | None = Field(
        description=(
            "The row's market-wide signal in the requested direction with the highest "
            "same_day_count; null when it has none. Information only (#354)."
        )
    )
    median_traded_value_20d: float | None
    signals: list[ConfluenceSignalResponse]
    missing: list[str]
    low_sample: bool


class ConfluenceResponse(BaseModel):
    """Response envelope for GET /api/v1/signals/confluence."""

    as_of: str | None
    direction: DirectionLiteral
    horizon_bars: int
    weights: ConfluenceComponentsResponse
    total: int
    limit: int
    offset: int
    items: list[ConfluenceItemResponse]
