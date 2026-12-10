"""Corporate actions per ticker (#192). Expand-only.

A new ``corporate_actions`` table (cash dividends and stock splits from Yahoo). No existing
table is touched and no stored price is rewritten.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-10

Chained onto 0011 (#143). If #193 (0010, price_revisions) merges first, this is re-chained
onto 0010 at merge.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | Sequence[str] | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "corporate_actions",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("ticker_id", sa.Integer(), nullable=False),
        sa.Column("ex_date", sa.Date(), nullable=False),
        sa.Column("action_type", sa.String(length=16), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("source", sa.String(length=16), server_default="yahoo", nullable=False),
        sa.Column(
            "detected_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action_type IN ('dividend', 'split')",
            name=op.f("ck_corporate_actions_action_type_valid"),
        ),
        sa.CheckConstraint("value > 0", name=op.f("ck_corporate_actions_value_positive")),
        sa.ForeignKeyConstraint(
            ["ticker_id"],
            ["tickers.id"],
            name=op.f("fk_corporate_actions_ticker_id_tickers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_corporate_actions")),
        sa.UniqueConstraint(
            "ticker_id",
            "ex_date",
            "action_type",
            name=op.f("uq_corporate_actions_ticker_id_ex_date_action_type"),
        ),
    )
    op.create_index(
        "ix_corporate_actions_ticker_id_ex_date",
        "corporate_actions",
        ["ticker_id", "ex_date"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_corporate_actions_ticker_id_ex_date", table_name="corporate_actions")
    op.drop_table("corporate_actions")
