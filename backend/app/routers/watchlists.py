"""Named watchlists with live price, liquidity, active signals and per-ticker track record (#190).

Single-user for now: there is no owner column and no auth model change.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.detectors.base import DEFAULT_HORIZON
from app.models import DailyPrice, SignalEvent, SignalOutcome, Ticker
from app.models.watchlist import Watchlist, WatchlistItem
from app.schemas.common import INT32_MAX, NoNulStr, errors
from app.schemas.watchlist import (
    WatchlistCreate,
    WatchlistDetailResponse,
    WatchlistItemCreate,
    WatchlistRename,
    WatchlistsListResponse,
    WatchlistSummary,
)
from app.services.liquidity import fetch_ticker_median_traded_values
from app.services.ticker_lookup import find_ticker
from app.signals.stats import LOW_SAMPLE_THRESHOLD

router = APIRouter(prefix="/watchlists", tags=["watchlists"])

MAX_WATCHLISTS = 50
MAX_ITEMS_PER_WATCHLIST = 200
ACTIVE_SIGNALS_PER_TICKER = 5

_WatchlistId = Path(..., ge=1, le=INT32_MAX)


def _get_watchlist_or_404(db: Session, watchlist_id: int) -> Watchlist:
    watchlist = db.get(Watchlist, watchlist_id)
    if watchlist is None:
        raise HTTPException(status_code=404, detail=f"Watchlist {watchlist_id} not found")
    return watchlist


def _name_taken(db: Session, name: str, exclude_id: int | None = None) -> bool:
    stmt = select(Watchlist.id).where(func.lower(Watchlist.name) == name.lower())
    if exclude_id is not None:
        stmt = stmt.where(Watchlist.id != exclude_id)
    return db.execute(stmt.limit(1)).first() is not None


def _summary(db: Session, watchlist: Watchlist) -> WatchlistSummary:
    count = db.execute(
        select(func.count())
        .select_from(WatchlistItem)
        .where(WatchlistItem.watchlist_id == watchlist.id)
    ).scalar_one()
    return WatchlistSummary(
        id=watchlist.id,
        name=watchlist.name,
        item_count=int(count),
        created_at=watchlist.created_at,
        updated_at=watchlist.updated_at,
    )


def _commit_or_conflict(db: Session, detail: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=detail) from exc


@router.get("", response_model=WatchlistsListResponse)
def list_watchlists(db: Session = Depends(get_db)):
    """All watchlists, oldest first, with their item counts."""
    counts = (
        select(WatchlistItem.watchlist_id, func.count().label("n"))
        .group_by(WatchlistItem.watchlist_id)
        .subquery()
    )
    rows = db.execute(
        select(Watchlist, func.coalesce(counts.c.n, 0))
        .outerjoin(counts, counts.c.watchlist_id == Watchlist.id)
        .order_by(Watchlist.created_at, Watchlist.id)
    ).all()
    return {
        "watchlists": [
            WatchlistSummary(
                id=wl.id,
                name=wl.name,
                item_count=int(n),
                created_at=wl.created_at,
                updated_at=wl.updated_at,
            )
            for wl, n in rows
        ]
    }


@router.post("", response_model=WatchlistSummary, status_code=201, responses=errors(400, 409))
def create_watchlist(body: WatchlistCreate, db: Session = Depends(get_db)):
    """Create a named watchlist. Names are unique, case-insensitively."""
    if _name_taken(db, body.name):
        raise HTTPException(status_code=409, detail=f"Watchlist '{body.name}' already exists")
    total = db.execute(select(func.count()).select_from(Watchlist)).scalar_one()
    if total >= MAX_WATCHLISTS:
        raise HTTPException(
            status_code=409, detail=f"At most {MAX_WATCHLISTS} watchlists are allowed"
        )
    watchlist = Watchlist(name=body.name)
    db.add(watchlist)
    _commit_or_conflict(db, f"Watchlist '{body.name}' already exists")
    db.refresh(watchlist)
    return _summary(db, watchlist)


@router.patch("/{watchlist_id}", response_model=WatchlistSummary, responses=errors(400, 404, 409))
def rename_watchlist(
    body: WatchlistRename,
    watchlist_id: int = _WatchlistId,
    db: Session = Depends(get_db),
):
    """Rename a watchlist."""
    watchlist = _get_watchlist_or_404(db, watchlist_id)
    if _name_taken(db, body.name, exclude_id=watchlist.id):
        raise HTTPException(status_code=409, detail=f"Watchlist '{body.name}' already exists")
    watchlist.name = body.name
    _commit_or_conflict(db, f"Watchlist '{body.name}' already exists")
    db.refresh(watchlist)
    return _summary(db, watchlist)


@router.delete("/{watchlist_id}", status_code=204, responses=errors(404))
def delete_watchlist(watchlist_id: int = _WatchlistId, db: Session = Depends(get_db)):
    """Delete a watchlist and its items. Tickers and signals are untouched."""
    watchlist = _get_watchlist_or_404(db, watchlist_id)
    db.delete(watchlist)
    db.commit()
    return Response(status_code=204)


@router.post(
    "/{watchlist_id}/items",
    response_model=WatchlistSummary,
    status_code=201,
    responses=errors(400, 404, 409),
)
def add_watchlist_item(
    body: WatchlistItemCreate,
    watchlist_id: int = _WatchlistId,
    db: Session = Depends(get_db),
):
    """Add a ticker by symbol. 404 for an unknown symbol, 409 if it is already on the list."""
    watchlist = _get_watchlist_or_404(db, watchlist_id)
    symbol = body.symbol.strip().upper()
    ticker = find_ticker(db, symbol)
    if ticker is None:
        raise HTTPException(status_code=404, detail=f"Ticker '{symbol}' not found")
    current = _summary(db, watchlist)
    if current.item_count >= MAX_ITEMS_PER_WATCHLIST:
        raise HTTPException(
            status_code=409,
            detail=f"A watchlist holds at most {MAX_ITEMS_PER_WATCHLIST} tickers",
        )
    db.add(WatchlistItem(watchlist_id=watchlist.id, ticker_id=ticker.id, note=body.note))
    watchlist.updated_at = func.now()
    _commit_or_conflict(db, f"{symbol} is already on watchlist '{watchlist.name}'")
    db.refresh(watchlist)
    return _summary(db, watchlist)


@router.delete(
    "/{watchlist_id}/items/{symbol}",
    status_code=204,
    responses=errors(404),
)
def remove_watchlist_item(
    symbol: NoNulStr,
    watchlist_id: int = _WatchlistId,
    db: Session = Depends(get_db),
):
    """Remove a ticker from a watchlist. 404 if the list or the item does not exist."""
    watchlist = _get_watchlist_or_404(db, watchlist_id)
    normalized = symbol.strip().upper()
    ticker = find_ticker(db, normalized)
    item = (
        None
        if ticker is None
        else db.execute(
            select(WatchlistItem).where(
                WatchlistItem.watchlist_id == watchlist.id, WatchlistItem.ticker_id == ticker.id
            )
        ).scalar_one_or_none()
    )
    if item is None:
        raise HTTPException(
            status_code=404, detail=f"{normalized} is not on watchlist '{watchlist.name}'"
        )
    db.delete(item)
    watchlist.updated_at = func.now()
    db.commit()
    return Response(status_code=204)


def _last_two_closes(db: Session, ticker_ids: list[int]) -> dict[int, list[tuple[Any, float]]]:
    ranked = (
        select(
            DailyPrice.ticker_id,
            DailyPrice.date,
            DailyPrice.close,
            func.row_number()
            .over(partition_by=DailyPrice.ticker_id, order_by=DailyPrice.date.desc())
            .label("rn"),
        )
        .where(DailyPrice.ticker_id.in_(ticker_ids), DailyPrice.close.is_not(None))
        .subquery()
    )
    rows = db.execute(
        select(ranked.c.ticker_id, ranked.c.date, ranked.c.close)
        .where(ranked.c.rn <= 2)
        .order_by(ranked.c.ticker_id, ranked.c.date.desc())
    ).all()
    out: dict[int, list[tuple[Any, float]]] = defaultdict(list)
    for ticker_id, day, close in rows:
        out[int(ticker_id)].append((day, float(close)))
    return out


def _active_signals(db: Session, ticker_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    """Events still open at the default horizon (outcome pending), newest first."""
    rows = db.execute(
        select(SignalEvent)
        .join(SignalOutcome, SignalOutcome.event_id == SignalEvent.id)
        .where(
            SignalEvent.ticker_id.in_(ticker_ids),
            SignalOutcome.horizon_bars == DEFAULT_HORIZON,
            SignalOutcome.status == "pending",
        )
        .order_by(SignalEvent.ticker_id, SignalEvent.signal_date.desc(), SignalEvent.id.desc())
    ).scalars()
    out: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for ev in rows:
        bucket = out[int(ev.ticker_id)]
        if len(bucket) >= ACTIVE_SIGNALS_PER_TICKER:
            continue
        bucket.append(
            {
                "event_id": int(ev.id),
                "detector_id": ev.detector_id,
                "detector_version": ev.detector_version,
                "direction": ev.direction,
                "sub_type": ev.sub_type,
                "signal_date": ev.signal_date,
                "entry_price": float(ev.entry_price),
                "invalidation_level": ev.invalidation_level,
                "target_level": ev.target_level,
            }
        )
    return out


def _track_records(db: Session, ticker_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    """Resolved default-horizon outcomes per ticker and detector, net of fees."""
    resolved = SignalOutcome.status.in_(("hit", "miss", "invalidated"))
    rows = db.execute(
        select(
            SignalEvent.ticker_id,
            SignalEvent.detector_id,
            func.count().label("n"),
            func.sum(case((SignalOutcome.status == "hit", 1), else_=0)).label("hits"),
            func.avg(SignalOutcome.net_return_pct).label("avg_net"),
        )
        .join(SignalOutcome, SignalOutcome.event_id == SignalEvent.id)
        .where(
            SignalEvent.ticker_id.in_(ticker_ids),
            SignalOutcome.horizon_bars == DEFAULT_HORIZON,
            resolved,
        )
        .group_by(SignalEvent.ticker_id, SignalEvent.detector_id)
        .order_by(SignalEvent.ticker_id, SignalEvent.detector_id)
    ).all()
    out: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for ticker_id, detector_id, n, hits, avg_net in rows:
        n_int = int(n)
        out[int(ticker_id)].append(
            {
                "detector_id": detector_id,
                "horizon": DEFAULT_HORIZON,
                "n": n_int,
                "hits": int(hits or 0),
                "win_rate": (int(hits or 0) / n_int) if n_int else None,
                "avg_net_return_pct": float(avg_net) if avg_net is not None else None,
                "low_sample": n_int < LOW_SAMPLE_THRESHOLD,
            }
        )
    return out


@router.get("/{watchlist_id}", response_model=WatchlistDetailResponse, responses=errors(404))
def get_watchlist(watchlist_id: int = _WatchlistId, db: Session = Depends(get_db)):
    """A watchlist with one row per ticker: last close and change, 20-day median traded value,
    signals still open at the default horizon, and this ticker's own track record."""
    watchlist = _get_watchlist_or_404(db, watchlist_id)
    pairs = db.execute(
        select(WatchlistItem, Ticker)
        .join(Ticker, Ticker.id == WatchlistItem.ticker_id)
        .where(WatchlistItem.watchlist_id == watchlist.id)
        .order_by(WatchlistItem.added_at, WatchlistItem.id)
    ).all()
    ticker_ids = [int(t.id) for _, t in pairs]

    closes = _last_two_closes(db, ticker_ids) if ticker_ids else {}
    liquidity = fetch_ticker_median_traded_values(db, ticker_ids) if ticker_ids else {}
    active = _active_signals(db, ticker_ids) if ticker_ids else {}
    records = _track_records(db, ticker_ids) if ticker_ids else {}

    items: list[dict[str, Any]] = []
    for item, ticker in pairs:
        tid = int(ticker.id)
        last = closes.get(tid, [])
        last_date, last_close = last[0] if last else (None, None)
        prev_close = last[1][1] if len(last) > 1 else None
        change_pct = (
            (last_close - prev_close) / prev_close * 100.0
            if last_close is not None and prev_close not in (None, 0.0)
            else None
        )
        items.append(
            {
                "symbol": ticker.symbol,
                "name": ticker.name,
                "sector": ticker.sector,
                "note": item.note,
                "added_at": item.added_at,
                "last_date": last_date,
                "last_close": last_close,
                "prev_close": prev_close,
                "change_pct": change_pct,
                "avg_traded_value_20d": liquidity.get(tid),
                "active_signals": active.get(tid, []),
                "track_record": records.get(tid, []),
            }
        )
    return {
        "id": watchlist.id,
        "name": watchlist.name,
        "created_at": watchlist.created_at,
        "updated_at": watchlist.updated_at,
        "items": items,
    }
