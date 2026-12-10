"""Request and response models for the trade journal (#191)."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, model_validator

from app.models.journal import JOURNAL_SYMBOL_MAX_LENGTH, JOURNAL_TEXT_MAX_LENGTH
from app.schemas.common import INT64_MAX, NoNulStr

Side = Literal["long", "short"]
Price = Annotated[float, Field(gt=0, le=1e9, allow_inf_nan=False)]
Quantity = Annotated[float, Field(gt=0, le=1e12, allow_inf_nan=False)]
Fees = Annotated[float, Field(ge=0, le=1e12, allow_inf_nan=False)]
TradeDate = Annotated[dt.date, Field(ge=dt.date(1970, 1, 1), le=dt.date(2100, 12, 31))]
EventId = Annotated[int, Field(ge=1, le=INT64_MAX)]


def _strip_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


JournalText = Annotated[
    NoNulStr | None,
    Field(default=None, max_length=JOURNAL_TEXT_MAX_LENGTH),
    AfterValidator(_strip_text),
]


def check_trade_fields(
    entry_date: dt.date,
    exit_date: dt.date | None,
    exit_price: float | None,
) -> None:
    """Rules shared by create and the merged result of an update. Raises ValueError."""
    if (exit_date is None) != (exit_price is None):
        raise ValueError("exit_date and exit_price must be set together")
    if exit_date is not None and exit_date < entry_date:
        raise ValueError("exit_date must not be before entry_date")


class JournalTradeCreate(BaseModel):
    symbol: Annotated[NoNulStr, Field(min_length=1, max_length=JOURNAL_SYMBOL_MAX_LENGTH)]
    side: Side = "long"
    entry_date: TradeDate
    entry_price: Price
    quantity: Quantity
    entry_fees: Fees = 0.0
    exit_date: TradeDate | None = None
    exit_price: Price | None = None
    exit_fees: Fees = 0.0
    stop_price: Price | None = None
    target_price: Price | None = None
    signal_event_id: EventId | None = None
    thesis: JournalText = None
    exit_note: JournalText = None

    @model_validator(mode="after")
    def _check(self) -> JournalTradeCreate:
        check_trade_fields(self.entry_date, self.exit_date, self.exit_price)
        return self


class JournalTradeUpdate(BaseModel):
    """Partial update. Omitted fields stay; an explicit null clears an optional field.

    Close a trade by sending `exit_date` and `exit_price`; reopen it by clearing both.
    The symbol cannot change: delete the entry and log it again.
    """

    side: Side | None = None
    entry_date: TradeDate | None = None
    entry_price: Price | None = None
    quantity: Quantity | None = None
    entry_fees: Fees | None = None
    exit_date: TradeDate | None = None
    exit_price: Price | None = None
    exit_fees: Fees | None = None
    stop_price: Price | None = None
    target_price: Price | None = None
    signal_event_id: EventId | None = None
    thesis: JournalText = None
    exit_note: JournalText = None


class JournalLinkedSignal(BaseModel):
    event_id: int
    detector_id: str
    detector_version: str
    direction: str
    sub_type: str
    signal_date: dt.date
    entry_price: float
    side_matches: bool = Field(
        description="long with a bullish signal, or short with a bearish one"
    )
    horizon: int
    outcome_status: str | None = Field(
        description="pending, hit, miss or invalidated at `horizon`; null if not graded yet"
    )
    outcome_net_return_pct: float | None
    agrees: bool | None = Field(
        description=(
            "For a closed trade with a resolved signal: true when the trade made money and the "
            "signal hit, or lost money and the signal did not. Null otherwise."
        )
    )


class JournalTradeRow(BaseModel):
    id: int
    symbol: str
    side: Side
    status: Literal["open", "closed"]
    entry_date: dt.date
    entry_price: float
    quantity: float
    entry_fees: float
    exit_date: dt.date | None
    exit_price: float | None
    exit_fees: float
    stop_price: float | None
    target_price: float | None
    thesis: str | None
    exit_note: str | None
    gross_pnl: float | None = Field(description="(exit - entry) * quantity, sign-flipped for short")
    net_pnl: float | None = Field(description="gross_pnl minus entry and exit fees")
    net_return_pct: float | None = Field(description="net_pnl / (entry_price * quantity) * 100")
    initial_risk: float | None = Field(
        description="|entry - stop| * quantity when the stop is on the losing side of entry"
    )
    r_multiple: float | None = Field(description="net_pnl / initial_risk")
    holding_days: int | None
    signal_event_id: int | None
    signal: JournalLinkedSignal | None
    created_at: dt.datetime
    updated_at: dt.datetime


class JournalTradesListResponse(BaseModel):
    total: int
    trades: list[JournalTradeRow]


class JournalDetectorSummary(BaseModel):
    detector_id: str
    closed_trades: int
    wins: int
    win_rate: float | None
    avg_r: float | None


class JournalSummaryResponse(BaseModel):
    open_trades: int
    closed_trades: int
    wins: int = Field(description="closed trades with net_pnl > 0")
    losses: int = Field(description="closed trades with net_pnl < 0")
    win_rate: float | None
    avg_r: float | None = Field(description="mean r_multiple over closed trades that have one")
    r_trades: int = Field(description="closed trades with an r_multiple")
    avg_net_return_pct: float | None
    total_net_pnl: float = Field(
        description="Sum of net_pnl in each quote currency; meaningful only for one currency"
    )
    linked_closed_trades: int
    signal_agreement_rate: float | None
    low_sample: bool = Field(description="true when closed_trades < 30")
    by_detector: list[JournalDetectorSummary]
