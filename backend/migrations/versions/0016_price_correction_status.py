"""Persisted status for versioned price corrections (#350). Expand-only.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | Sequence[str] | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "price_correction_status",
        sa.Column("correction_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "checked_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("detail", sa.String(length=300), nullable=True),
        sa.CheckConstraint(
            "status IN ('applied', 'obsolete', 'uncovered')",
            name=op.f("ck_price_correction_status_status_valid"),
        ),
        sa.PrimaryKeyConstraint("correction_id", name=op.f("pk_price_correction_status")),
    )


def downgrade() -> None:
    op.drop_table("price_correction_status")
