"""Liquidity and market-cap tiers on signal events (#189).

Expand-only: two nullable columns on ``signal_events``. NULL means "not tiered yet";
``python -m app.signals assign-tiers`` (and every backfill/update run) fills them once from
data available on the fire date, and they are never rewritten afterwards.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TIER_CHECK = "IN ('low', 'mid', 'high', 'unknown')"


def upgrade() -> None:
    op.add_column("signal_events", sa.Column("liquidity_tier", sa.String(16), nullable=True))
    op.add_column("signal_events", sa.Column("mcap_tier", sa.String(16), nullable=True))
    op.create_check_constraint(
        op.f("ck_signal_events_liquidity_tier_valid"),
        "signal_events",
        f"liquidity_tier IS NULL OR liquidity_tier {_TIER_CHECK}",
    )
    op.create_check_constraint(
        op.f("ck_signal_events_mcap_tier_valid"),
        "signal_events",
        f"mcap_tier IS NULL OR mcap_tier {_TIER_CHECK}",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_signal_events_mcap_tier_valid"), "signal_events", type_="check")
    op.drop_constraint(
        op.f("ck_signal_events_liquidity_tier_valid"), "signal_events", type_="check"
    )
    op.drop_column("signal_events", "mcap_tier")
    op.drop_column("signal_events", "liquidity_tier")
