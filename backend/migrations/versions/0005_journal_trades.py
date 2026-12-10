"""Add journal_trades table (#191).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "journal_trades",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("symbol", sa.String(length=20), nullable=False),
        sa.Column("ticker_id", sa.Integer(), nullable=True),
        sa.Column("side", sa.String(length=8), nullable=False),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("entry_price", sa.Float(), nullable=False),
        sa.Column("quantity", sa.Float(), nullable=False),
        sa.Column("entry_fees", sa.Float(), server_default=sa.text("0"), nullable=False),
        sa.Column("exit_date", sa.Date(), nullable=True),
        sa.Column("exit_price", sa.Float(), nullable=True),
        sa.Column("exit_fees", sa.Float(), server_default=sa.text("0"), nullable=False),
        sa.Column("stop_price", sa.Float(), nullable=True),
        sa.Column("target_price", sa.Float(), nullable=True),
        sa.Column("signal_event_id", sa.BigInteger(), nullable=True),
        sa.Column("thesis", sa.String(length=2000), nullable=True),
        sa.Column("exit_note", sa.String(length=2000), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("side IN ('long', 'short')", name=op.f("ck_journal_trades_side_valid")),
        sa.CheckConstraint(
            "(exit_date IS NULL) = (exit_price IS NULL)",
            name=op.f("ck_journal_trades_exit_complete"),
        ),
        sa.CheckConstraint(
            "(stop_price IS NULL OR stop_price > 0) AND (target_price IS NULL OR target_price > 0)",
            name=op.f("ck_journal_trades_levels_positive"),
        ),
        sa.CheckConstraint(
            "entry_fees >= 0 AND exit_fees >= 0", name=op.f("ck_journal_trades_fees_non_negative")
        ),
        sa.CheckConstraint(
            "entry_price > 0 AND quantity > 0", name=op.f("ck_journal_trades_entry_positive")
        ),
        sa.CheckConstraint(
            "exit_date IS NULL OR exit_date >= entry_date",
            name=op.f("ck_journal_trades_exit_after_entry"),
        ),
        sa.CheckConstraint(
            "exit_price IS NULL OR exit_price > 0",
            name=op.f("ck_journal_trades_exit_price_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["signal_event_id"],
            ["signal_events.id"],
            name=op.f("fk_journal_trades_signal_event_id_signal_events"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["ticker_id"],
            ["tickers.id"],
            name=op.f("fk_journal_trades_ticker_id_tickers"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_journal_trades")),
    )
    op.create_index(
        op.f("ix_journal_trades_signal_event_id"),
        "journal_trades",
        ["signal_event_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_journal_trades_ticker_id"), "journal_trades", ["ticker_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_journal_trades_ticker_id"), table_name="journal_trades")
    op.drop_index(op.f("ix_journal_trades_signal_event_id"), table_name="journal_trades")
    op.drop_table("journal_trades")
