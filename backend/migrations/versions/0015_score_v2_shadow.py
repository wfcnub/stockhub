"""Hidden score_v2 forward shadow log (#342). Expand-only.

Two new write-once tables; a trigger rejects UPDATE and DELETE on them. No existing table is
touched and nothing is backfilled.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0015"
down_revision: str | Sequence[str] | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("score_shadow_days", "score_shadow_rows")


def upgrade() -> None:
    op.create_table(
        "score_shadow_days",
        sa.Column("index_code", sa.String(length=16), nullable=False),
        sa.Column("log_date", sa.Date(), nullable=False),
        sa.Column(
            "logged_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("candidates", sa.Integer(), nullable=False),
        sa.Column("eligible_rows", sa.Integer(), nullable=False),
        sa.Column("distinct_scores", sa.Integer(), nullable=False),
        sa.Column("edge_strategies", sa.Integer(), nullable=False),
        sa.Column("edge_strategy_keys", postgresql.JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("index_code", "log_date", name=op.f("pk_score_shadow_days")),
    )
    op.create_table(
        "score_shadow_rows",
        sa.Column("index_code", sa.String(length=16), nullable=False),
        sa.Column("log_date", sa.Date(), nullable=False),
        sa.Column("ticker_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("symbol", sa.String(length=20), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("agreement", sa.Float(), nullable=False),
        sa.Column("freshness", sa.Float(), nullable=False),
        sa.Column("edge", sa.Float(), nullable=False),
        sa.Column("has_viable_signal", sa.Boolean(), nullable=False),
        sa.Column("liquidity_tier", sa.String(length=8), nullable=False),
        sa.Column("median_traded_value_20d", sa.Float(), nullable=True),
        sa.Column("signals", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(
            ["index_code", "log_date"],
            ["score_shadow_days.index_code", "score_shadow_days.log_date"],
            name=op.f("fk_score_shadow_rows_index_code_score_shadow_days"),
        ),
        sa.PrimaryKeyConstraint(
            "index_code", "log_date", "ticker_id", name=op.f("pk_score_shadow_rows")
        ),
    )
    op.execute(
        "CREATE FUNCTION score_shadow_write_once() RETURNS trigger LANGUAGE plpgsql AS $$ "
        "BEGIN RAISE EXCEPTION 'score_v2 shadow log is write-once (#342)'; END $$"
    )
    for table in TABLES:
        op.execute(
            f"CREATE TRIGGER {table}_write_once BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION score_shadow_write_once()"
        )


def downgrade() -> None:
    op.drop_table("score_shadow_rows")
    op.drop_table("score_shadow_days")
    op.execute("DROP FUNCTION score_shadow_write_once()")
