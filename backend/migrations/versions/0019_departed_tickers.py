"""Membership history, provisional closes, inactive counts (#355). Expand-only.

``index_tickers`` keeps one row per index and ticker, so a stock that left and came back would
lose its first period. ``index_membership_periods`` keeps every period, written by a trigger on
``index_tickers`` so no write path can skip it. Memberships already inactive when this runs have
no stored departure date: their period ends at migration time and is marked estimated.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: str | Sequence[str] | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "index_membership_periods",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("index_id", sa.Integer(), nullable=False),
        sa.Column("ticker_id", sa.Integer(), nullable=False),
        sa.Column(
            "joined_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "removed_at_estimated", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["index_id"],
            ["indexes.id"],
            name=op.f("fk_index_membership_periods_index_id_indexes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["ticker_id"],
            ["tickers.id"],
            name=op.f("fk_index_membership_periods_ticker_id_tickers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_index_membership_periods")),
    )
    op.create_index(
        "ix_index_membership_periods_ticker", "index_membership_periods", ["ticker_id", "index_id"]
    )
    op.create_index(
        "uq_index_membership_periods_open",
        "index_membership_periods",
        ["index_id", "ticker_id"],
        unique=True,
        postgresql_where=sa.text("removed_at IS NULL"),
    )
    op.execute(
        """
        INSERT INTO index_membership_periods
            (index_id, ticker_id, joined_at, removed_at, removed_at_estimated)
        SELECT index_id, ticker_id, added_at,
               CASE WHEN is_active THEN NULL ELSE now() END, NOT is_active
        FROM index_tickers
        """
    )
    op.execute(
        """
        CREATE FUNCTION record_index_membership() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.is_active THEN
                    INSERT INTO index_membership_periods (index_id, ticker_id, joined_at)
                    VALUES (NEW.index_id, NEW.ticker_id, NEW.added_at);
                END IF;
            ELSIF OLD.is_active AND NOT NEW.is_active THEN
                UPDATE index_membership_periods SET removed_at = now()
                WHERE index_id = NEW.index_id AND ticker_id = NEW.ticker_id
                  AND removed_at IS NULL;
            ELSIF NEW.is_active AND NOT OLD.is_active THEN
                INSERT INTO index_membership_periods (index_id, ticker_id, joined_at)
                VALUES (NEW.index_id, NEW.ticker_id, now());
            END IF;
            RETURN NULL;
        END
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER index_tickers_membership_history
        AFTER INSERT OR UPDATE OF is_active ON index_tickers
        FOR EACH ROW EXECUTE FUNCTION record_index_membership()
        """
    )

    op.create_table(
        "signal_provisional_closes",
        sa.Column("event_id", sa.BigInteger(), nullable=False),
        sa.Column("horizon_bars", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("close_date", sa.Date(), nullable=False),
        sa.Column("close_price", sa.Float(), nullable=False),
        sa.Column("raw_return_pct", sa.Float(), nullable=False),
        sa.Column("exit_return_pct", sa.Float(), nullable=False),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('hit', 'miss')", name=op.f("ck_signal_provisional_closes_status_valid")
        ),
        sa.ForeignKeyConstraint(
            ["event_id", "horizon_bars"],
            ["signal_outcomes.event_id", "signal_outcomes.horizon_bars"],
            name=op.f("fk_signal_provisional_closes_event_id_signal_outcomes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "event_id", "horizon_bars", name=op.f("pk_signal_provisional_closes")
        ),
    )

    op.add_column("signal_bucket_stats", sa.Column("inactive_ticker_count", sa.Integer()))
    op.add_column("signal_market_ratings", sa.Column("inactive_ticker_count", sa.Integer()))
    op.add_column("signal_market_ratings", sa.Column("provisional_close_count", sa.Integer()))


def downgrade() -> None:
    op.drop_column("signal_market_ratings", "provisional_close_count")
    op.drop_column("signal_market_ratings", "inactive_ticker_count")
    op.drop_column("signal_bucket_stats", "inactive_ticker_count")
    op.drop_table("signal_provisional_closes")
    op.execute("DROP TRIGGER index_tickers_membership_history ON index_tickers")
    op.execute("DROP FUNCTION record_index_membership()")
    op.drop_table("index_membership_periods")
