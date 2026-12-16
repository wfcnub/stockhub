"""Stats, indexes, tickers, prices, indicators."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.markets import ASSET_CLASSES, EXCHANGES
from app.schemas.common import NoNulStr


def _check_exchange(value: str | None) -> str | None:
    if value is None:
        return None
    code = value.strip().upper()
    if code not in EXCHANGES:
        raise ValueError(f"unknown exchange {value!r}; known: {', '.join(sorted(EXCHANGES))}")
    return code


def _check_asset_class(value: str | None) -> str | None:
    if value is None:
        return None
    code = value.strip().lower()
    if code not in ASSET_CLASSES:
        known = ", ".join(sorted(ASSET_CLASSES))
        raise ValueError(f"unknown asset_class {value!r}; known: {known}")
    return code


# --- stats and screener -------------------------------------------------------------------------
class StatsIndex(BaseModel):
    code: str
    name: str
    yfinance_suffix: str
    ticker_count: int
    last_sync: str | None


class StatsResponse(BaseModel):
    version: str
    total_tickers: int
    total_indexes: int
    last_global_sync: str | None
    indexes: list[StatsIndex]


class ScreenerRow(BaseModel):
    symbol: str
    name: str | None
    sector: str | None
    latest_close: float | None
    latest_volume: int | None


class ScreenerResponse(BaseModel):
    total: int
    results: list[ScreenerRow]


class ScreenerPresetResponse(BaseModel):
    """Returned for `preset=bullish_divergence` (not implemented yet: always empty)."""

    preset: str
    results: list[ScreenerRow]


# --- indexes ------------------------------------------------------------------------------------
class IndexCreate(BaseModel):
    code: NoNulStr = Field(..., max_length=20)
    name: NoNulStr = Field(..., max_length=255)
    yfinance_suffix: NoNulStr | None = Field(default="", max_length=10)
    exchange: NoNulStr | None = Field(
        default=None,
        max_length=16,
        description="Listing exchange of the index members (#140), default IDX; fixed after "
        "creation.",
    )
    asset_class: NoNulStr | None = Field(default=None, max_length=16, description="Default equity.")
    currency: NoNulStr | None = Field(
        default=None, min_length=3, max_length=3, description="Defaults from the exchange."
    )
    timezone: NoNulStr | None = Field(
        default=None, max_length=64, description="IANA name; defaults from the exchange."
    )

    _exchange = field_validator("exchange")(_check_exchange)
    _asset_class = field_validator("asset_class")(_check_asset_class)


class IndexUpdate(BaseModel):
    code: NoNulStr | None = Field(default=None, max_length=20)
    name: NoNulStr | None = Field(default=None, max_length=255)
    is_active: bool | None = None
    yfinance_suffix: NoNulStr | None = Field(default=None, max_length=10)
    asset_class: NoNulStr | None = Field(default=None, max_length=16)
    currency: NoNulStr | None = Field(default=None, min_length=3, max_length=3)
    timezone: NoNulStr | None = Field(default=None, max_length=64)

    _asset_class = field_validator("asset_class")(_check_asset_class)


class IndexResponse(BaseModel):
    id: int
    code: str
    name: str
    yfinance_suffix: str
    exchange: str
    currency: str
    timezone: str
    asset_class: str
    ticker_count: int
    is_active: bool
    last_synced_at: str | None
    created_at: str | None


class IndexListResponse(BaseModel):
    total: int
    data: list[IndexResponse]


class IndexDeleteResponse(BaseModel):
    """Soft delete also returns `is_active: false`; hard delete omits it."""

    deleted: bool
    hard_delete: bool
    id: int
    code: str
    is_active: bool | None = None
    message: str


# --- tickers ------------------------------------------------------------------------------------
class TickerListItem(BaseModel):
    symbol: str
    name: str | None
    sector: str | None
    industry: str | None
    index: str | None = Field(description="Home index code.")
    exchange: str
    currency: str
    asset_class: str
    timezone: str
    canonical_id: str = Field(description="EXCHANGE:SYMBOL, e.g. IDX:BBCA (#140).")


class TickerListResponse(BaseModel):
    total: int
    data: list[TickerListItem]


class KeyMetrics(BaseModel):
    market_cap: int | None
    pe_ratio: float | None
    pbv: float | None
    dividend_yield: float | None
    eps: float | None
    roe: float | None
    observation_date: str


class TickerDetail(TickerListItem):
    key_metrics: KeyMetrics | None


class MacdPoint(BaseModel):
    value: float
    signal: float | None
    histogram: float | None
    ma_type: Literal["sma", "ema"]


class ChartIndicators(BaseModel):
    """Indicator values of one chart bar.

    `ma_<period>` keys (for example `ma_20`) are numbers and vary with the stored SMA windows,
    so they are open-ended extras. `macd` is the mode picked by `macd_ma_type`; `macd_modes`
    holds every stored mode.
    """

    model_config = ConfigDict(extra="allow")
    __pydantic_extra__: dict[str, float | None]

    rsi_14: float | None = None
    macd: MacdPoint | None = None
    macd_modes: dict[str, MacdPoint] | None = None


class ChartPrice(BaseModel):
    open: float | None
    high: float | None
    low: float | None
    close: float
    volume: int | None


class ChartPoint(BaseModel):
    date: str
    price: ChartPrice
    indicators: ChartIndicators


class ChartResponse(BaseModel):
    symbol: str
    range: str
    macd_ma_type: Literal["sma", "ema"]
    data: list[ChartPoint]


# --- prices -------------------------------------------------------------------------------------
class PriceTicker(BaseModel):
    symbol: str
    name: str | None


class PriceBar(BaseModel):
    date: str
    open: float | None
    high: float | None
    low: float | None
    close: float
    volume: int | None
    adj_close: float | None


class PriceHistoryResponse(BaseModel):
    ticker: PriceTicker
    data: list[PriceBar]
    count: int


class LatestPriceBar(BaseModel):
    date: str
    open: float | None
    high: float | None
    low: float | None
    close: float
    volume: int | None
    adj_close: float | None


class LatestPriceResponse(BaseModel):
    ticker: PriceTicker
    data: LatestPriceBar


# --- indicators ---------------------------------------------------------------------------------
class IndicatorTypeInfo(BaseModel):
    type: str
    name: str
    default_periods: list[int] | None
    params: dict[str, int] | None = None
    modes: list[str] | None = None
    default_mode: str | None = None
    storage_types: list[str] | None = None


class AvailableIndicatorTypesResponse(BaseModel):
    indicator_types: list[IndicatorTypeInfo]


class IndicatorRow(BaseModel):
    date: str
    indicator_type: str
    window_period: int | None
    value: float | None
    extra_data: str | None = Field(description="JSON text (MACD signal and histogram) or null")


class IndicatorsResponse(BaseModel):
    ticker: str
    indicators: list[IndicatorRow]


class LatestIndicatorRow(BaseModel):
    indicator_type: str
    window_period: int | None
    value: float | None
    extra_data: str | None


class LatestIndicatorsResponse(BaseModel):
    ticker: str
    date: str | None
    indicators: list[LatestIndicatorRow]


class CorporateActionItem(BaseModel):
    """One dividend or split (#192)."""

    ex_date: str
    action_type: Literal["dividend", "split"]
    # Dividend per share in the quote currency, or new shares per old share for a split.
    value: float
    # Splits inside the stored price history: whether the stored bars around the ex-date are
    # on one scale. Null for dividends and for splits outside the stored history.
    history: Literal["consistent", "unadjusted", "unknown"] | None = None


class CorporateActionsResponse(BaseModel):
    """Response for GET /tickers/{symbol}/actions (#192)."""

    symbol: str
    currency: str
    source: str
    actions: list[CorporateActionItem]
