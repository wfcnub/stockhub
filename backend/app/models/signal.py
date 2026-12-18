"""Persisted historical signal events, graded outcomes, and bucket statistics (#132)."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base

SIGNAL_DIRECTION_VALUES = ("bullish", "bearish")
SIGNAL_OUTCOME_STATUS_VALUES = ("pending", "hit", "miss", "invalidated")
SIGNAL_TIER_VALUES = ("low", "mid", "high", "unknown")
SIGNAL_BLOCK_UNIT_VALUES = ("month", "quarter")
SIGNAL_EDGE_STATUS_VALUES = ("edge", "no_edge", "unproven")
SIGNAL_PROFIT_STATUS_VALUES = ("profitable", "losing", "unproven")


class SignalEvent(Base):
    """Immutable historical signal emitted by a registered detector."""

    __tablename__ = "signal_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ticker_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tickers.id", ondelete="CASCADE"), nullable=False
    )
    detector_id: Mapped[str] = mapped_column(String(64), nullable=False)
    detector_version: Mapped[str] = mapped_column(String(32), nullable=False)
    params_hash: Mapped[str] = mapped_column(String(32), nullable=False)
    dedup_key: Mapped[str] = mapped_column(String(160), nullable=False)
    signal_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    sub_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entry_price: Mapped[float] = mapped_column(Float, nullable=False)
    invalidation_level: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_level: Mapped[float | None] = mapped_column(Float, nullable=True)
    geometry: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    context: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    bucket: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    # Frozen at fire time from data on or before signal_date (#189); NULL = not tiered yet.
    liquidity_tier: Mapped[str | None] = mapped_column(String(16), nullable=True)
    mcap_tier: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "liquidity_tier IS NULL OR liquidity_tier IN ("
            + ", ".join(f"'{v}'" for v in SIGNAL_TIER_VALUES)
            + ")",
            name="liquidity_tier_valid",
        ),
        CheckConstraint(
            "mcap_tier IS NULL OR mcap_tier IN ("
            + ", ".join(f"'{v}'" for v in SIGNAL_TIER_VALUES)
            + ")",
            name="mcap_tier_valid",
        ),
        UniqueConstraint(
            "ticker_id",
            "detector_id",
            "detector_version",
            "params_hash",
            "dedup_key",
            name="uq_signal_events_natural_key",
        ),
        CheckConstraint(
            "direction IN (" + ", ".join(f"'{v}'" for v in SIGNAL_DIRECTION_VALUES) + ")",
            name="direction_valid",
        ),
        Index(
            "ix_signal_events_ticker_detector_date",
            "ticker_id",
            "detector_id",
            "signal_date",
        ),
        Index(
            "ix_signal_events_detector_date",
            "detector_id",
            "signal_date",
        ),
    )


class SignalOutcome(Base):
    """Forward outcome grade for one signal event at one trading-bar horizon."""

    __tablename__ = "signal_outcomes"

    event_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("signal_events.id", ondelete="CASCADE"), primary_key=True
    )
    horizon_bars: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    raw_return_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    net_return_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    exit_return_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    exit_bar: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fee_bps: Mapped[float] = mapped_column(Float, nullable=False)
    # Cost profile behind fee_bps (#140), e.g. "idx", "id_retail"; NULL for rows graded before.
    fee_profile: Mapped[str | None] = mapped_column(String(32), nullable=True)
    mfe_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    mae_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    bars_to_invalidation: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_hit: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    bars_to_target: Mapped[int | None] = mapped_column(Integer, nullable=True)
    resolved_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN (" + ", ".join(f"'{v}'" for v in SIGNAL_OUTCOME_STATUS_VALUES) + ")",
            name="status_valid",
        ),
        Index("ix_signal_outcomes_status_horizon", "status", "horizon_bars"),
    )


class SignalProvisionalClose(Base):
    """Provisional close of a pending outcome on a stock that stopped trading (#355).

    Read only by ``signal_market_ratings``; recomputed on every stats rebuild.
    """

    __tablename__ = "signal_provisional_closes"

    event_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    horizon_bars: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    close_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    close_price: Mapped[float] = mapped_column(Float, nullable=False)
    raw_return_pct: Mapped[float] = mapped_column(Float, nullable=False)
    exit_return_pct: Mapped[float] = mapped_column(Float, nullable=False)
    computed_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "horizon_bars"],
            ["signal_outcomes.event_id", "signal_outcomes.horizon_bars"],
            ondelete="CASCADE",
        ),
        CheckConstraint("status IN ('hit', 'miss')", name="status_valid"),
    )


class SignalBucketStats(Base):
    """Pre-aggregated market/index-wide audit stats per detector bucket and horizon."""

    __tablename__ = "signal_bucket_stats"

    detector_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    detector_version: Mapped[str] = mapped_column(String(32), primary_key=True)
    bucket_hash: Mapped[str] = mapped_column(String(32), primary_key=True)
    horizon_bars: Mapped[int] = mapped_column(Integer, primary_key=True)
    scope: Mapped[str] = mapped_column(String(32), primary_key=True)
    bucket: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    n: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    hits: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    misses: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    invalidated: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    pending: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    win_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    expectancy_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    ci_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    ci_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    win_rate_ci_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    win_rate_ci_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_mfe_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_mae_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    invalidation_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    baseline_excess_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    baseline_excess_ci_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    baseline_excess_ci_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    low_sample: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    computed_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    # Inactive tickers among the resolved signals (#355); NULL = not computed yet.
    inactive_ticker_count: Mapped[int | None] = mapped_column(Integer, nullable=True)


class SignalMarketRating(Base):
    """Per-market, per-direction calendar-block signal rating (#351, #352, #353).

    Separate from ``signal_bucket_stats`` so the #342 shadow logger keeps reading the
    frozen legacy pooled ratings.
    """

    __tablename__ = "signal_market_ratings"

    detector_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    detector_version: Mapped[str] = mapped_column(String(32), primary_key=True)
    strategy_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    direction: Mapped[str] = mapped_column(String(16), primary_key=True)
    bucket_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    horizon_bars: Mapped[int] = mapped_column(Integer, primary_key=True)
    rating_market: Mapped[str] = mapped_column(String(32), primary_key=True)
    bucket: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    sample_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    block_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    block_unit: Mapped[str] = mapped_column(String(16), nullable=False)
    avg_excess_return_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    excess_ci_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    excess_ci_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_net_return_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    net_ci_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    net_ci_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    stock_avg_return_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    week_excess_ci_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    week_excess_ci_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    edge_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unproven", server_default=text("'unproven'")
    )
    profit_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unproven", server_default=text("'unproven'")
    )
    actionable: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    # Inactive tickers and provisional closes in the sample (#355); NULL = not computed yet.
    inactive_ticker_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    provisional_close_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    computed_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "direction IN (" + ", ".join(f"'{v}'" for v in SIGNAL_DIRECTION_VALUES) + ")",
            name="direction_valid",
        ),
        CheckConstraint(
            "block_unit IN (" + ", ".join(f"'{v}'" for v in SIGNAL_BLOCK_UNIT_VALUES) + ")",
            name="block_unit_valid",
        ),
        CheckConstraint(
            "edge_status IN (" + ", ".join(f"'{v}'" for v in SIGNAL_EDGE_STATUS_VALUES) + ")",
            name="edge_status_valid",
        ),
        CheckConstraint(
            "profit_status IN (" + ", ".join(f"'{v}'" for v in SIGNAL_PROFIT_STATUS_VALUES) + ")",
            name="profit_status_valid",
        ),
        Index(
            "ix_signal_market_ratings_lookup",
            "detector_id",
            "detector_version",
            "bucket_key",
            "horizon_bars",
            "rating_market",
        ),
    )
