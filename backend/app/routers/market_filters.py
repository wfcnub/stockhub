"""Shared ``exchange=`` / ``asset_class=`` query filters (#140, #148).

Both take a comma-separated list; an unknown code is a 400 that names the known ones.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Optional

from fastapi import HTTPException, Query
from sqlalchemy import ColumnElement

from app.markets import ASSET_CLASSES, EXCHANGES
from app.models import Ticker
from app.schemas.common import NO_NUL_PATTERN


def csv_codes(raw: str | None, known: Iterable[str], name: str, *, upper: bool) -> list[str]:
    """Parse a comma-separated filter; unknown codes are a 400 (#140)."""
    if not raw:
        return []
    known_set = set(known)
    codes = [c.strip().upper() if upper else c.strip().lower() for c in raw.split(",")]
    codes = list(dict.fromkeys(c for c in codes if c))
    unknown = sorted(set(codes) - known_set)
    if unknown:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown {name}: {', '.join(unknown)}. Known: {', '.join(sorted(known_set))}.",
        )
    return codes


def exchange_query() -> Any:
    return Query(
        None,
        max_length=200,
        pattern=NO_NUL_PATTERN,
        description="Filter by exchange code, comma-separated for several (e.g. IDX,NASDAQ)",
    )


def asset_class_query() -> Any:
    return Query(
        None,
        max_length=200,
        pattern=NO_NUL_PATTERN,
        description="Filter by asset class, comma-separated for several (e.g. equity,etf)",
    )


class MarketFilter:
    """Parsed ``exchange`` / ``asset_class`` filters; empty lists mean no filter."""

    def __init__(self, exchange: Optional[str], asset_class: Optional[str]) -> None:
        self.exchanges = csv_codes(exchange, EXCHANGES, "exchange", upper=True)
        self.asset_classes = csv_codes(asset_class, ASSET_CLASSES, "asset_class", upper=False)

    def clauses(self) -> list[ColumnElement[bool]]:
        out: list[ColumnElement[bool]] = []
        if self.exchanges:
            out.append(Ticker.exchange.in_(self.exchanges))
        if self.asset_classes:
            out.append(Ticker.asset_class.in_(self.asset_classes))
        return out
