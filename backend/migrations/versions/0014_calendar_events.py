"""Calendar events: earnings and central-bank meeting dates (#282). Expand-only.

A new ``calendar_events`` table. No existing table is touched and no stored price is rewritten.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | Sequence[str] | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "calendar_events",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("ticker_id", sa.Integer(), nullable=True),
        sa.Column("event_date", sa.Date(), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="scheduled", nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("source_url", sa.String(length=255), nullable=True),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "kind IN ('earnings', 'fomc', 'boj', 'bi_rdg')",
            name=op.f("ck_calendar_events_kind_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('scheduled', 'reported')", name=op.f("ck_calendar_events_status_valid")
        ),
        sa.CheckConstraint(
            "(kind = 'earnings') = (ticker_id IS NOT NULL)",
            name=op.f("ck_calendar_events_ticker_only_for_earnings"),
        ),
        sa.ForeignKeyConstraint(
            ["ticker_id"],
            ["tickers.id"],
            name=op.f("fk_calendar_events_ticker_id_tickers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_calendar_events")),
    )
    op.create_index(
        "uq_calendar_events_kind_ticker_id_event_date",
        "calendar_events",
        ["kind", "ticker_id", "event_date"],
        unique=True,
        postgresql_where=sa.text("ticker_id IS NOT NULL"),
    )
    op.create_index(
        "uq_calendar_events_kind_event_date",
        "calendar_events",
        ["kind", "event_date"],
        unique=True,
        postgresql_where=sa.text("ticker_id IS NULL"),
    )
    op.create_index("ix_calendar_events_event_date", "calendar_events", ["event_date"])
    op.create_index(
        "ix_calendar_events_ticker_id_event_date", "calendar_events", ["ticker_id", "event_date"]
    )


def downgrade() -> None:
    op.drop_index("ix_calendar_events_ticker_id_event_date", table_name="calendar_events")
    op.drop_index("ix_calendar_events_event_date", table_name="calendar_events")
    op.drop_index("uq_calendar_events_kind_event_date", table_name="calendar_events")
    op.drop_index("uq_calendar_events_kind_ticker_id_event_date", table_name="calendar_events")
    op.drop_table("calendar_events")
