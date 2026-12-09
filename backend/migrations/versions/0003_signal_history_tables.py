"""Add signal_events, signal_outcomes, and signal_bucket_stats tables (#132).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "signal_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("ticker_id", sa.Integer(), nullable=False),
        sa.Column("detector_id", sa.String(length=64), nullable=False),
        sa.Column("detector_version", sa.String(length=32), nullable=False),
        sa.Column("params_hash", sa.String(length=32), nullable=False),
        sa.Column("dedup_key", sa.String(length=160), nullable=False),
        sa.Column("signal_date", sa.Date(), nullable=False),
        sa.Column("direction", sa.String(length=16), nullable=False),
        sa.Column("sub_type", sa.String(length=64), nullable=False),
        sa.Column("entry_price", sa.Float(), nullable=False),
        sa.Column("invalidation_level", sa.Float(), nullable=True),
        sa.Column("target_level", sa.Float(), nullable=True),
        sa.Column(
            "geometry",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "context",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "bucket",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "direction IN ('bullish', 'bearish')",
            name=op.f("ck_signal_events_direction_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["ticker_id"],
            ["tickers.id"],
            name=op.f("fk_signal_events_ticker_id_tickers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signal_events")),
        sa.UniqueConstraint(
            "ticker_id",
            "detector_id",
            "detector_version",
            "params_hash",
            "dedup_key",
            name="uq_signal_events_natural_key",
        ),
    )
    op.create_index(
        "ix_signal_events_ticker_detector_date",
        "signal_events",
        ["ticker_id", "detector_id", "signal_date"],
        unique=False,
    )
    op.create_index(
        "ix_signal_events_detector_date",
        "signal_events",
        ["detector_id", "signal_date"],
        unique=False,
    )

    op.create_table(
        "signal_outcomes",
        sa.Column("event_id", sa.BigInteger(), nullable=False),
        sa.Column("horizon_bars", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("raw_return_pct", sa.Float(), nullable=True),
        sa.Column("net_return_pct", sa.Float(), nullable=True),
        sa.Column("exit_return_pct", sa.Float(), nullable=True),
        sa.Column("exit_bar", sa.Integer(), nullable=True),
        sa.Column("fee_bps", sa.Float(), nullable=False),
        sa.Column("mfe_pct", sa.Float(), nullable=True),
        sa.Column("mae_pct", sa.Float(), nullable=True),
        sa.Column("bars_to_invalidation", sa.Integer(), nullable=True),
        sa.Column("target_hit", sa.Boolean(), nullable=True),
        sa.Column("bars_to_target", sa.Integer(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'hit', 'miss', 'invalidated')",
            name=op.f("ck_signal_outcomes_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["signal_events.id"],
            name=op.f("fk_signal_outcomes_event_id_signal_events"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("event_id", "horizon_bars", name=op.f("pk_signal_outcomes")),
    )
    op.create_index(
        "ix_signal_outcomes_status_horizon",
        "signal_outcomes",
        ["status", "horizon_bars"],
        unique=False,
    )

    op.create_table(
        "signal_bucket_stats",
        sa.Column("detector_id", sa.String(length=64), nullable=False),
        sa.Column("detector_version", sa.String(length=32), nullable=False),
        sa.Column("bucket_hash", sa.String(length=32), nullable=False),
        sa.Column("horizon_bars", sa.Integer(), nullable=False),
        sa.Column("scope", sa.String(length=32), nullable=False),
        sa.Column(
            "bucket",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("n", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("hits", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("misses", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("invalidated", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("pending", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("win_rate", sa.Float(), nullable=True),
        sa.Column("expectancy_pct", sa.Float(), nullable=True),
        sa.Column("ci_low", sa.Float(), nullable=True),
        sa.Column("ci_high", sa.Float(), nullable=True),
        sa.Column("win_rate_ci_low", sa.Float(), nullable=True),
        sa.Column("win_rate_ci_high", sa.Float(), nullable=True),
        sa.Column("avg_mfe_pct", sa.Float(), nullable=True),
        sa.Column("avg_mae_pct", sa.Float(), nullable=True),
        sa.Column("invalidation_rate", sa.Float(), nullable=True),
        sa.Column("baseline_excess_pct", sa.Float(), nullable=True),
        sa.Column("low_sample", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint(
            "detector_id",
            "detector_version",
            "bucket_hash",
            "horizon_bars",
            "scope",
            name=op.f("pk_signal_bucket_stats"),
        ),
    )


def downgrade() -> None:
    op.drop_table("signal_bucket_stats")
    op.drop_index("ix_signal_outcomes_status_horizon", table_name="signal_outcomes")
    op.drop_table("signal_outcomes")
    op.drop_index("ix_signal_events_detector_date", table_name="signal_events")
    op.drop_index("ix_signal_events_ticker_detector_date", table_name="signal_events")
    op.drop_table("signal_events")
