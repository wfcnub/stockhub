"""Hidden forward shadow of ``score_v2`` (#342, pre-registration on #221).

One ``score_shadow_days`` row per logged session and one ``score_shadow_rows`` row per
ticker with a live bullish signal that day. Both are write-once: a database trigger (migration
0015) rejects UPDATE and DELETE. ``ticker_id`` has no foreign key on purpose, so later ticker
changes cannot touch the log. No API route reads these tables.
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Optional

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKeyConstraint, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class ScoreShadowDay(Base):
    __tablename__ = "score_shadow_days"

    index_code: Mapped[str] = mapped_column(String(16), primary_key=True)
    log_date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    logged_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    candidates: Mapped[int] = mapped_column(Integer, nullable=False)
    eligible_rows: Mapped[int] = mapped_column(Integer, nullable=False)
    distinct_scores: Mapped[int] = mapped_column(Integer, nullable=False)
    edge_strategies: Mapped[int] = mapped_column(Integer, nullable=False)
    edge_strategy_keys: Mapped[list[Any]] = mapped_column(JSONB, nullable=False)


class ScoreShadowRow(Base):
    __tablename__ = "score_shadow_rows"
    __table_args__ = (
        ForeignKeyConstraint(
            ["index_code", "log_date"],
            ["score_shadow_days.index_code", "score_shadow_days.log_date"],
        ),
    )

    index_code: Mapped[str] = mapped_column(String(16), primary_key=True)
    log_date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    ticker_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    symbol: Mapped[str] = mapped_column(String(20), nullable=False)
    # null when the row fails the gate (signal or liquidity)
    score: Mapped[Optional[float]] = mapped_column(Float)
    agreement: Mapped[float] = mapped_column(Float, nullable=False)
    freshness: Mapped[float] = mapped_column(Float, nullable=False)
    edge: Mapped[float] = mapped_column(Float, nullable=False)
    has_viable_signal: Mapped[bool] = mapped_column(Boolean, nullable=False)
    liquidity_tier: Mapped[str] = mapped_column(String(8), nullable=False)
    median_traded_value_20d: Mapped[Optional[float]] = mapped_column(Float)
    signals: Mapped[list[Any]] = mapped_column(JSONB, nullable=False)
