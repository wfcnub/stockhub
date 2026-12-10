"""Daily market regime per index (#144). Expand-only.

A new ``market_regimes`` table written by ``python -m app.regime compute``. No existing table
is touched.

Revision ID: 0013
Revises: 0010
Create Date: 2026-12-10

Chained onto 0010 (head after #193). If #192 (0012, corporate_actions) merges first, this is
re-chained onto 0012 at merge.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATES = "'crisis', 'bear', 'bull_volatile', 'bull', 'neutral'"


def upgrade() -> None:
    op.create_table(
        "market_regimes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "index_id",
            sa.Integer(),
            sa.ForeignKey(
                "indexes.id", ondelete="CASCADE", name=op.f("fk_market_regimes_index_id_indexes")
            ),
            nullable=False,
        ),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("regime_version", sa.String(16), nullable=False),
        sa.Column("raw_state", sa.String(16), nullable=True),
        sa.Column("state", sa.String(16), nullable=True),
        sa.Column("close", sa.Float(), nullable=False),
        sa.Column("sma200", sa.Float(), nullable=True),
        sa.Column("sma50_slope", sa.Float(), nullable=True),
        sa.Column("vol_pct", sa.Float(), nullable=True),
        sa.Column("breadth", sa.Float(), nullable=True),
        sa.Column(
            "computed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_market_regimes")),
        sa.UniqueConstraint(
            "index_id",
            "date",
            "regime_version",
            name=op.f("uq_market_regimes_index_id_date_regime_version"),
        ),
        sa.CheckConstraint(
            f"raw_state IS NULL OR raw_state IN ({_STATES})",
            name=op.f("ck_market_regimes_raw_state_valid"),
        ),
        sa.CheckConstraint(
            f"state IS NULL OR state IN ({_STATES})", name=op.f("ck_market_regimes_state_valid")
        ),
    )


def downgrade() -> None:
    op.drop_table("market_regimes")
