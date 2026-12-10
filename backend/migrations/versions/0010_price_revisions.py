"""Price revisions log for the data-health monitor (#193).

Expand-only: a new ``price_revisions`` table. The sync writes one row per stored close that
the data source changed, just before the upsert overwrites it; ``python -m app.health check``
prunes rows older than ``DATA_HEALTH_RETENTION_DAYS``. No existing table is touched.

Chained onto 0011 (#143 merged first); 0010 was the number reserved for this table.

Revision ID: 0010
Revises: 0011
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | Sequence[str] | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "price_revisions",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column(
            "ticker_id",
            sa.Integer(),
            sa.ForeignKey(
                "tickers.id", ondelete="CASCADE", name=op.f("fk_price_revisions_ticker_id_tickers")
            ),
            nullable=False,
        ),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("old_close", sa.Float(), nullable=False),
        sa.Column("new_close", sa.Float(), nullable=False),
        sa.Column(
            "detected_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("sync_id", sa.String(100), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_price_revisions")),
    )
    op.create_index("ix_price_revisions_detected_at", "price_revisions", ["detected_at"])
    op.create_index("ix_price_revisions_ticker_id_date", "price_revisions", ["ticker_id", "date"])


def downgrade() -> None:
    op.drop_index("ix_price_revisions_ticker_id_date", table_name="price_revisions")
    op.drop_index("ix_price_revisions_detected_at", table_name="price_revisions")
    op.drop_table("price_revisions")
