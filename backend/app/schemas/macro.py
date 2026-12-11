"""Response shapes of the macro series API (#143)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class MacroSeriesSummary(BaseModel):
    code: str = Field(description="Series code, e.g. USDIDR")
    name: str
    source: Literal["yahoo", "fred"]
    source_symbol: str = Field(description="Symbol or series id at the source, e.g. IDR=X, DGS10")
    unit: str
    frequency: Literal["daily", "monthly"]
    is_active: bool
    latest_date: Optional[str] = Field(None, description="Newest stored observation (YYYY-MM-DD)")
    latest_value: Optional[float] = None
    observation_count: int
    last_synced_at: Optional[str] = None
    last_error: Optional[str] = Field(None, description="Error of the last failed run, if any")


class MacroSeriesListResponse(BaseModel):
    total: int
    data: list[MacroSeriesSummary]


class MacroObservationItem(BaseModel):
    date: str
    value: float


class MacroSeriesObservationsResponse(BaseModel):
    series: MacroSeriesSummary
    data: list[MacroObservationItem]
    count: int


class FxRatesResponse(BaseModel):
    base: str = Field(description="Base currency (ISO 4217)")
    date: Optional[str] = Field(
        None,
        description=(
            "Date the rates are for (YYYY-MM-DD): the requested date, else the newest observation"
            " used (for USD to USD alone, the newest stored FX observation); null only without"
            " any stored FX data"
        ),
    )
    as_of: Optional[str] = Field(
        None, description="Oldest observation date used for any rate (YYYY-MM-DD)"
    )
    source: Literal["yahoo"] = "yahoo"
    rates: dict[str, float] = Field(
        description="Units of each quote currency for 1 unit of the base currency"
    )
    dates: dict[str, str] = Field(
        description=(
            "Observation date behind each rate (the older of its two USD legs; the USD to USD"
            " identity takes the response's reference date)"
        )
    )
