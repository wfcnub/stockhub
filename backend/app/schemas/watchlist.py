"""Request and response models for watchlists (#190)."""

from __future__ import annotations

import datetime as dt
from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field

from app.models.watchlist import WATCHLIST_NAME_MAX_LENGTH, WATCHLIST_NOTE_MAX_LENGTH
from app.schemas.common import NoNulStr


def _strip_name(value: str) -> str:
    stripped = " ".join(value.split())
    if not stripped:
        raise ValueError("name must not be blank")
    if len(stripped) > WATCHLIST_NAME_MAX_LENGTH:
        raise ValueError(f"name must be at most {WATCHLIST_NAME_MAX_LENGTH} characters")
    return stripped


def _strip_note(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


WatchlistName = Annotated[NoNulStr, AfterValidator(_strip_name)]
WatchlistNote = Annotated[
    NoNulStr | None,
    Field(default=None, max_length=WATCHLIST_NOTE_MAX_LENGTH),
    AfterValidator(_strip_note),
]


class WatchlistCreate(BaseModel):
    name: WatchlistName


class WatchlistRename(BaseModel):
    name: WatchlistName


class WatchlistItemCreate(BaseModel):
    symbol: Annotated[NoNulStr, Field(min_length=1, max_length=20)]
    note: WatchlistNote = None


class WatchlistSummary(BaseModel):
    id: int
    name: str
    item_count: int
    created_at: dt.datetime
    updated_at: dt.datetime


class WatchlistsListResponse(BaseModel):
    watchlists: list[WatchlistSummary]


class WatchlistActiveSignal(BaseModel):
    event_id: int
    detector_id: str
    detector_version: str
    direction: str
    sub_type: str
    signal_date: dt.date
    entry_price: float
    invalidation_level: float | None
    target_level: float | None


class WatchlistTrackRecord(BaseModel):
    """This ticker's resolved outcomes for one detector at the default horizon (net of fees)."""

    detector_id: str
    horizon: int
    n: int
    hits: int
    win_rate: float | None
    avg_net_return_pct: float | None
    low_sample: bool


class WatchlistItemRow(BaseModel):
    symbol: str
    name: str | None
    sector: str | None
    note: str | None
    added_at: dt.datetime
    last_date: dt.date | None
    last_close: float | None
    prev_close: float | None
    change_pct: float | None
    avg_traded_value_20d: float | None
    active_signals: list[WatchlistActiveSignal]
    track_record: list[WatchlistTrackRecord]


class WatchlistDetailResponse(BaseModel):
    id: int
    name: str
    created_at: dt.datetime
    updated_at: dt.datetime
    items: list[WatchlistItemRow]
