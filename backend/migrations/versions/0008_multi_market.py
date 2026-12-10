"""Multi-market schema (#140): market columns, (exchange, symbol) key, index_tickers M:N.

Expand-only, no rows deleted or rewritten except the backfill of the new columns:

- ``indexes``: ``exchange``, ``currency``, ``timezone``, ``asset_class`` (defaults for
  tickers added through the index). Existing rows get IDX / IDR / Asia/Jakarta / equity.
- ``tickers``: ``exchange``, ``currency``, ``asset_class``, ``timezone`` copied from the home
  index, plus nullable ``provider_symbol``. ``UNIQUE(symbol)`` becomes
  ``UNIQUE(exchange, symbol)``; ``tickers.index_id`` stays as the home index.
- ``index_tickers`` (index_id, ticker_id, is_active, added_at), backfilled with one row per
  existing ticker from ``tickers.index_id`` / ``tickers.is_active``.
- ``signal_outcomes.fee_profile`` (nullable): the cost profile behind ``fee_bps``.

Downgrade restores ``UNIQUE(symbol)``; it fails if two exchanges list the same symbol.

Revision ID: 0008
Revises: 0006 (re-chain to 0007 once #199 lands)
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_MARKET_COLUMNS = (
    ("exchange", sa.String(length=16), "'IDX'"),
    ("currency", sa.String(length=3), "'IDR'"),
    ("timezone", sa.String(length=64), "'Asia/Jakarta'"),
    ("asset_class", sa.String(length=16), "'equity'"),
)


def upgrade() -> None:
    for table in ("indexes", "tickers"):
        for name, type_, default in _MARKET_COLUMNS:
            op.add_column(
                table,
                sa.Column(name, type_, server_default=sa.text(default), nullable=False),
            )
    op.add_column("tickers", sa.Column("provider_symbol", sa.String(length=32), nullable=True))

    # Tickers inherit the market of their home index (all IDX today, so this is a no-op
    # in value but keeps the rule explicit for any non-default index row).
    op.execute(
        """
        UPDATE tickers AS t
           SET exchange = i.exchange,
               currency = i.currency,
               timezone = i.timezone,
               asset_class = i.asset_class
          FROM indexes AS i
         WHERE i.id = t.index_id
        """
    )

    op.drop_constraint("uq_tickers_symbol", "tickers", type_="unique")
    op.create_unique_constraint("uq_tickers_exchange_symbol", "tickers", ["exchange", "symbol"])

    op.create_table(
        "index_tickers",
        sa.Column("index_id", sa.Integer(), nullable=False),
        sa.Column("ticker_id", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "added_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["index_id"],
            ["indexes.id"],
            name=op.f("fk_index_tickers_index_id_indexes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["ticker_id"],
            ["tickers.id"],
            name=op.f("fk_index_tickers_ticker_id_tickers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("index_id", "ticker_id", name=op.f("pk_index_tickers")),
    )
    op.create_index(op.f("ix_index_tickers_ticker_id"), "index_tickers", ["ticker_id"])
    op.execute(
        """
        INSERT INTO index_tickers (index_id, ticker_id, is_active, added_at)
        SELECT index_id, id, is_active, created_at FROM tickers
        """
    )

    op.add_column("signal_outcomes", sa.Column("fee_profile", sa.String(length=32), nullable=True))


def downgrade() -> None:
    op.drop_column("signal_outcomes", "fee_profile")
    op.drop_index(op.f("ix_index_tickers_ticker_id"), table_name="index_tickers")
    op.drop_table("index_tickers")
    op.drop_constraint("uq_tickers_exchange_symbol", "tickers", type_="unique")
    op.create_unique_constraint("uq_tickers_symbol", "tickers", ["symbol"])
    op.drop_column("tickers", "provider_symbol")
    for table in ("tickers", "indexes"):
        for name, _type, _default in reversed(_MARKET_COLUMNS):
            op.drop_column(table, name)
