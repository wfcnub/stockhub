"""Market regime responses (#144)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel

RegimeState = Literal["crisis", "bear", "bull_volatile", "bull", "neutral"]


class RegimeDayOut(BaseModel):
    date: str
    state: Optional[RegimeState]
    raw_state: Optional[RegimeState]
    close: float
    sma200: Optional[float]
    sma50_slope: Optional[float]
    vol_pct: Optional[float]
    breadth: Optional[float]


class MarketRegimeResponse(BaseModel):
    index_code: str
    regime_version: str
    validated: bool
    latest: Optional[RegimeDayOut]
    history: list[RegimeDayOut]
