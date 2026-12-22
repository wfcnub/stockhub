"""Log of corrected late signal dates, for the restore command (#381). Expand-only.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0020"
down_revision: str | Sequence[str] | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "signal_late_date_fixes",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("event_id", sa.BigInteger(), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("market", sa.String(length=32), nullable=False),
        sa.Column("detector_id", sa.String(length=64), nullable=False),
        sa.Column("old_date", sa.Date(), nullable=False),
        sa.Column("new_date", sa.Date(), nullable=False),
        sa.Column(
            "fixed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("restored_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["signal_events.id"],
            name=op.f("fk_signal_late_date_fixes_event_id_signal_events"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signal_late_date_fixes")),
    )
    op.create_index("ix_signal_late_date_fixes_run", "signal_late_date_fixes", ["run_id"])
    op.create_index("ix_signal_late_date_fixes_event", "signal_late_date_fixes", ["event_id"])


def downgrade() -> None:
    op.drop_index("ix_signal_late_date_fixes_event", table_name="signal_late_date_fixes")
    op.drop_index("ix_signal_late_date_fixes_run", table_name="signal_late_date_fixes")
    op.drop_table("signal_late_date_fixes")
