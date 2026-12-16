"""Separate per-market, per-direction calendar-block signal ratings (#351, #352, #353).

Expand-only: ``signal_bucket_stats`` and legacy ``edge_status`` stay untouched for the
#342 shadow logger.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0017"
down_revision: str | Sequence[str] | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "signal_market_ratings",
        sa.Column("detector_id", sa.String(length=64), nullable=False),
        sa.Column("detector_version", sa.String(length=32), nullable=False),
        sa.Column("strategy_id", sa.String(length=128), nullable=False),
        sa.Column("direction", sa.String(length=16), nullable=False),
        sa.Column("bucket_key", sa.String(length=32), nullable=False),
        sa.Column("horizon_bars", sa.Integer(), nullable=False),
        sa.Column("rating_market", sa.String(length=32), nullable=False),
        sa.Column(
            "bucket",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("sample_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("block_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("block_unit", sa.String(length=16), nullable=False),
        sa.Column("avg_excess_return_pct", sa.Float(), nullable=True),
        sa.Column("excess_ci_low", sa.Float(), nullable=True),
        sa.Column("excess_ci_high", sa.Float(), nullable=True),
        sa.Column("avg_net_return_pct", sa.Float(), nullable=True),
        sa.Column("net_ci_low", sa.Float(), nullable=True),
        sa.Column("net_ci_high", sa.Float(), nullable=True),
        sa.Column("stock_avg_return_pct", sa.Float(), nullable=True),
        sa.Column("week_excess_ci_low", sa.Float(), nullable=True),
        sa.Column("week_excess_ci_high", sa.Float(), nullable=True),
        sa.Column(
            "edge_status",
            sa.String(length=16),
            server_default=sa.text("'unproven'"),
            nullable=False,
        ),
        sa.Column(
            "profit_status",
            sa.String(length=16),
            server_default=sa.text("'unproven'"),
            nullable=False,
        ),
        sa.Column(
            "actionable",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "direction IN ('bullish', 'bearish')",
            name=op.f("ck_signal_market_ratings_direction_valid"),
        ),
        sa.CheckConstraint(
            "block_unit IN ('month', 'quarter')",
            name=op.f("ck_signal_market_ratings_block_unit_valid"),
        ),
        sa.CheckConstraint(
            "edge_status IN ('edge', 'no_edge', 'unproven')",
            name=op.f("ck_signal_market_ratings_edge_status_valid"),
        ),
        sa.CheckConstraint(
            "profit_status IN ('profitable', 'losing', 'unproven')",
            name=op.f("ck_signal_market_ratings_profit_status_valid"),
        ),
        sa.PrimaryKeyConstraint(
            "detector_id",
            "detector_version",
            "strategy_id",
            "direction",
            "bucket_key",
            "horizon_bars",
            "rating_market",
            name=op.f("pk_signal_market_ratings"),
        ),
    )
    op.create_index(
        "ix_signal_market_ratings_lookup",
        "signal_market_ratings",
        ["detector_id", "detector_version", "bucket_key", "horizon_bars", "rating_market"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_signal_market_ratings_lookup", table_name="signal_market_ratings")
    op.drop_table("signal_market_ratings")
