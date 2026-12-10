"""Resolve a ticker reference from a URL or request body (#140).

A reference is either the canonical ``EXCHANGE:SYMBOL`` (``IDX:BBCA``), which is exact, or a
bare ``SYMBOL`` (``BBCA``), kept for backward compatibility. A bare symbol listed on more than
one exchange resolves deterministically: active tickers first, then the order of
``settings.ACTIVE_EXCHANGES``, then the lowest id. Clients that may meet such symbols should
send the canonical id.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.config import settings
from app.markets import split_ticker_ref
from app.models.ticker import Ticker


def find_ticker(db: Session, ref: str, *, active_only: bool = False) -> Ticker | None:
    exchange, symbol = split_ticker_ref(ref)
    if not symbol:
        return None
    stmt = select(Ticker).where(Ticker.symbol == symbol)
    if exchange is not None:
        stmt = stmt.where(Ticker.exchange == exchange)
    if active_only:
        stmt = stmt.where(Ticker.is_active.is_(True))
    order: list[Any] = [Ticker.is_active.desc()]
    preferred = [e.strip().upper() for e in settings.ACTIVE_EXCHANGES if e.strip()]
    if preferred:
        rank = case(
            {ex: i for i, ex in enumerate(preferred)},
            value=Ticker.exchange,
            else_=len(preferred),
        )
        order.append(rank)
    order.append(Ticker.id)
    return db.execute(stmt.order_by(*order).limit(1)).scalar_one_or_none()
