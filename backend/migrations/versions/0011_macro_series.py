"""Add macro_series and macro_observations (#143). Expand-only.

Revision ID: 0011
Revises: 0008
Create Date: 2026-12-10

0009 (#189) and 0010 (#193) are reserved; this revision is re-chained onto the newest one
when it merges.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NOW = sa.text("now()")


def upgrade() -> None:
    op.create_table(
        "macro_series",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("source_symbol", sa.String(length=40), nullable=False),
        sa.Column("unit", sa.String(length=24), nullable=False),
        sa.Column(
            "frequency", sa.String(length=16), server_default=sa.text("'daily'"), nullable=False
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.CheckConstraint(
            "source IN ('yahoo', 'fred')", name=op.f("ck_macro_series_source_valid")
        ),
        sa.CheckConstraint(
            "frequency IN ('daily', 'monthly')", name=op.f("ck_macro_series_frequency_valid")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_macro_series")),
        sa.UniqueConstraint("code", name=op.f("uq_macro_series_code")),
    )
    op.create_table(
        "macro_observations",
        sa.Column("series_id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.ForeignKeyConstraint(
            ["series_id"],
            ["macro_series.id"],
            name=op.f("fk_macro_observations_series_id_macro_series"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("series_id", "date", name=op.f("pk_macro_observations")),
    )


def downgrade() -> None:
    op.drop_table("macro_observations")
    op.drop_table("macro_series")
