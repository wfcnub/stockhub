"""When a ticker's full signal history was scanned (#374). Expand-only.

Tickers whose history was already scanned are marked: a short daily scan only finds signals of
the last 10 bars, so an event stored more than 30 days after its own date proves a full scan.
Any other ticker stays NULL and gets one full scan in a later daily update.

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | Sequence[str] | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tickers", sa.Column("signals_backfilled_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute(
        """
        UPDATE tickers t SET signals_backfilled_at = now()
        WHERE EXISTS (
            SELECT 1 FROM signal_events e
            WHERE e.ticker_id = t.id
              AND e.signal_date < (e.created_at AT TIME ZONE 'UTC')::date - 30
        )
        """
    )


def downgrade() -> None:
    op.drop_column("tickers", "signals_backfilled_at")
