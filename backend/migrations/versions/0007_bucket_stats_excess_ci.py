"""Add baseline-excess bootstrap CI columns to signal_bucket_stats (#186).

Expand-only: two nullable columns. Existing rows read as ``unproven`` until the
next ``rebuild_bucket_stats`` run fills them.

Revision ID: 0007
Revises: 0005 (becomes 0006 once #207 lands)
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "signal_bucket_stats",
        sa.Column("baseline_excess_ci_low", sa.Float(), nullable=True),
    )
    op.add_column(
        "signal_bucket_stats",
        sa.Column("baseline_excess_ci_high", sa.Float(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("signal_bucket_stats", "baseline_excess_ci_high")
    op.drop_column("signal_bucket_stats", "baseline_excess_ci_low")
