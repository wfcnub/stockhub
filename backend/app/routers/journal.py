"""Manual trade journal (#191): log real trades, link them to signals, measure P&L and R.

Read-only bookkeeping. There is no broker connection and no order execution.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.detectors.base import DEFAULT_HORIZON
from app.models import SignalEvent, SignalOutcome, Ticker
from app.models.journal import JournalTrade
from app.schemas.common import INT64_MAX, NoNulStr, errors
from app.schemas.journal import (
    JournalSummaryResponse,
    JournalTradeCreate,
    JournalTradeRow,
    JournalTradesListResponse,
    JournalTradeUpdate,
    check_trade_fields,
)
from app.signals.stats import LOW_SAMPLE_THRESHOLD

router = APIRouter(prefix="/journal", tags=["journal"])

MAX_TRADES = 10_000
_TradeId = Path(..., ge=1, le=INT64_MAX)
_RESOLVED = ("hit", "miss", "invalidated")


def _get_trade_or_404(db: Session, trade_id: int) -> JournalTrade:
    trade = db.get(JournalTrade, trade_id)
    if trade is None:
        raise HTTPException(status_code=404, detail=f"Trade {trade_id} not found")
    return trade


def _check_signal_link(db: Session, event_id: int, ticker_id: int | None, symbol: str) -> None:
    event = db.get(SignalEvent, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail=f"Signal event {event_id} not found")
    if ticker_id is None or event.ticker_id != ticker_id:
        raise HTTPException(
            status_code=400, detail=f"Signal event {event_id} is not a {symbol} signal"
        )


def _metrics(trade: JournalTrade) -> dict[str, Any]:
    sign = 1.0 if trade.side == "long" else -1.0
    gross = net = ret = r = None
    holding = None
    risk = None
    if trade.stop_price is not None:
        per_share = (trade.entry_price - trade.stop_price) * sign
        if per_share > 0:
            risk = per_share * trade.quantity
    if trade.exit_price is not None and trade.exit_date is not None:
        gross = (trade.exit_price - trade.entry_price) * trade.quantity * sign
        net = gross - trade.entry_fees - trade.exit_fees
        ret = net / (trade.entry_price * trade.quantity) * 100.0
        r = net / risk if risk else None
        holding = (trade.exit_date - trade.entry_date).days
    return {
        "status": "closed" if net is not None else "open",
        "gross_pnl": gross,
        "net_pnl": net,
        "net_return_pct": ret,
        "initial_risk": risk,
        "r_multiple": r,
        "holding_days": holding,
    }


def _linked_signals(db: Session, event_ids: set[int]) -> dict[int, tuple[SignalEvent, Any]]:
    if not event_ids:
        return {}
    rows = db.execute(
        select(SignalEvent, SignalOutcome)
        .outerjoin(
            SignalOutcome,
            (SignalOutcome.event_id == SignalEvent.id)
            & (SignalOutcome.horizon_bars == DEFAULT_HORIZON),
        )
        .where(SignalEvent.id.in_(event_ids))
    ).all()
    return {int(ev.id): (ev, outcome) for ev, outcome in rows}


def _row(trade: JournalTrade, linked: dict[int, tuple[SignalEvent, Any]]) -> dict[str, Any]:
    metrics = _metrics(trade)
    signal = None
    if trade.signal_event_id is not None and trade.signal_event_id in linked:
        ev, outcome = linked[trade.signal_event_id]
        status = outcome.status if outcome is not None else None
        agrees = None
        if metrics["net_pnl"] is not None and status in _RESOLVED:
            agrees = (metrics["net_pnl"] > 0) == (status == "hit")
        signal = {
            "event_id": int(ev.id),
            "detector_id": ev.detector_id,
            "detector_version": ev.detector_version,
            "direction": ev.direction,
            "sub_type": ev.sub_type,
            "signal_date": ev.signal_date,
            "entry_price": float(ev.entry_price),
            "side_matches": (trade.side == "long") == (ev.direction == "bullish"),
            "horizon": DEFAULT_HORIZON,
            "outcome_status": status,
            "outcome_net_return_pct": outcome.net_return_pct if outcome is not None else None,
            "agrees": agrees,
        }
    return {
        "id": int(trade.id),
        "symbol": trade.symbol,
        "side": trade.side,
        "entry_date": trade.entry_date,
        "entry_price": trade.entry_price,
        "quantity": trade.quantity,
        "entry_fees": trade.entry_fees,
        "exit_date": trade.exit_date,
        "exit_price": trade.exit_price,
        "exit_fees": trade.exit_fees,
        "stop_price": trade.stop_price,
        "target_price": trade.target_price,
        "thesis": trade.thesis,
        "exit_note": trade.exit_note,
        "signal_event_id": trade.signal_event_id,
        "signal": signal,
        "created_at": trade.created_at,
        "updated_at": trade.updated_at,
        **metrics,
    }


def _rows(db: Session, trades: list[JournalTrade]) -> list[dict[str, Any]]:
    ids = {int(t.signal_event_id) for t in trades if t.signal_event_id is not None}
    linked = _linked_signals(db, ids)
    return [_row(t, linked) for t in trades]


@router.get("/trades", response_model=JournalTradesListResponse)
def list_trades(
    symbol: NoNulStr | None = Query(None, max_length=20, description="Filter by symbol"),
    status: Literal["open", "closed"] | None = Query(None, description="open or closed"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0, le=MAX_TRADES),
    db: Session = Depends(get_db),
):
    """Journal entries, newest entry date first, with P&L, R and the linked signal's outcome."""
    stmt = select(JournalTrade)
    if symbol:
        stmt = stmt.where(JournalTrade.symbol == symbol.strip().upper())
    if status == "open":
        stmt = stmt.where(JournalTrade.exit_date.is_(None))
    elif status == "closed":
        stmt = stmt.where(JournalTrade.exit_date.is_not(None))
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    trades = list(
        db.execute(
            stmt.order_by(JournalTrade.entry_date.desc(), JournalTrade.id.desc())
            .limit(limit)
            .offset(offset)
        ).scalars()
    )
    return {"total": int(total), "trades": _rows(db, trades)}


@router.post(
    "/trades", response_model=JournalTradeRow, status_code=201, responses=errors(400, 404, 409)
)
def create_trade(body: JournalTradeCreate, db: Session = Depends(get_db)):
    """Log a trade. 404 for an unknown symbol or signal event; 400 when the signal is for
    another ticker."""
    symbol = body.symbol.strip().upper()
    ticker = db.execute(select(Ticker).where(Ticker.symbol == symbol)).scalar_one_or_none()
    if ticker is None:
        raise HTTPException(status_code=404, detail=f"Ticker '{symbol}' not found")
    if body.signal_event_id is not None:
        _check_signal_link(db, body.signal_event_id, int(ticker.id), symbol)
    total = db.execute(select(func.count()).select_from(JournalTrade)).scalar_one()
    if total >= MAX_TRADES:
        raise HTTPException(
            status_code=409, detail=f"The journal holds at most {MAX_TRADES} trades"
        )
    trade = JournalTrade(
        symbol=symbol,
        ticker_id=int(ticker.id),
        **body.model_dump(exclude={"symbol"}),
    )
    db.add(trade)
    db.commit()
    db.refresh(trade)
    return _rows(db, [trade])[0]


@router.get("/trades/{trade_id}", response_model=JournalTradeRow, responses=errors(404))
def get_trade(trade_id: int = _TradeId, db: Session = Depends(get_db)):
    """One journal entry."""
    return _rows(db, [_get_trade_or_404(db, trade_id)])[0]


@router.patch("/trades/{trade_id}", response_model=JournalTradeRow, responses=errors(400, 404))
def update_trade(
    body: JournalTradeUpdate,
    trade_id: int = _TradeId,
    db: Session = Depends(get_db),
):
    """Edit, close (set exit_date and exit_price) or reopen (clear both) a trade."""
    trade = _get_trade_or_404(db, trade_id)
    changes = body.model_dump(exclude_unset=True)
    required = {"side", "entry_date", "entry_price", "quantity", "entry_fees", "exit_fees"}
    for field in required & changes.keys():
        if changes[field] is None:
            raise HTTPException(status_code=400, detail=f"{field} cannot be null")
    merged = {
        "entry_date": changes.get("entry_date", trade.entry_date),
        "exit_date": changes.get("exit_date", trade.exit_date),
        "exit_price": changes.get("exit_price", trade.exit_price),
    }
    try:
        check_trade_fields(**merged)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if changes.get("signal_event_id") is not None:
        _check_signal_link(db, changes["signal_event_id"], trade.ticker_id, trade.symbol)
    for field, value in changes.items():
        setattr(trade, field, value)
    db.commit()
    db.refresh(trade)
    return _rows(db, [trade])[0]


@router.delete("/trades/{trade_id}", status_code=204, responses=errors(404))
def delete_trade(trade_id: int = _TradeId, db: Session = Depends(get_db)):
    """Delete a journal entry."""
    db.delete(_get_trade_or_404(db, trade_id))
    db.commit()
    return Response(status_code=204)


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


@router.get("/summary", response_model=JournalSummaryResponse)
def journal_summary(db: Session = Depends(get_db)):
    """Win rate, average R and signal agreement over closed trades, overall and per detector."""
    rows = _rows(db, list(db.execute(select(JournalTrade)).scalars()))
    closed = [r for r in rows if r["status"] == "closed"]
    wins = [r for r in closed if r["net_pnl"] > 0]
    losses = [r for r in closed if r["net_pnl"] < 0]
    r_values = [r["r_multiple"] for r in closed if r["r_multiple"] is not None]
    linked = [r for r in closed if r["signal"] is not None]
    agreements = [r["signal"]["agrees"] for r in linked if r["signal"]["agrees"] is not None]

    per_detector: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in linked:
        per_detector[r["signal"]["detector_id"]].append(r)
    by_detector = []
    for detector_id in sorted(per_detector):
        group = per_detector[detector_id]
        group_wins = sum(1 for r in group if r["net_pnl"] > 0)
        by_detector.append(
            {
                "detector_id": detector_id,
                "closed_trades": len(group),
                "wins": group_wins,
                "win_rate": group_wins / len(group),
                "avg_r": _mean([r["r_multiple"] for r in group if r["r_multiple"] is not None]),
            }
        )

    return {
        "open_trades": len(rows) - len(closed),
        "closed_trades": len(closed),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": len(wins) / len(closed) if closed else None,
        "avg_r": _mean(r_values),
        "r_trades": len(r_values),
        "avg_net_return_pct": _mean([r["net_return_pct"] for r in closed]),
        "total_net_pnl": sum(r["net_pnl"] for r in closed),
        "linked_closed_trades": len(linked),
        "signal_agreement_rate": (sum(agreements) / len(agreements)) if agreements else None,
        "low_sample": len(closed) < LOW_SAMPLE_THRESHOLD,
        "by_detector": by_detector,
    }
