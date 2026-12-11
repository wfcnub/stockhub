"""Store corporate actions and check stored prices for unadjusted splits (#192).

Stored prices are Yahoo's split- and dividend-adjusted closes (``auto_adjust=True``) as of the
day each bar was fetched. When a split happens later, Yahoo rescales all earlier history, but
the incremental sync only rewrites its recent window, so older stored bars stay on the
pre-split scale and the series jumps by the split ratio on the ex-date. ``split_checks``
finds those jumps; it never rewrites prices (the regrade path is in AGENTS.md).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import CorporateAction, DailyPrice, Ticker

FetchActions = Callable[[str, str], list[tuple[date, str, float]]]

# A split must move the price by at least this factor before a jump can be told apart from an
# ordinary (limit-up/limit-down) session.
MIN_CHECKABLE_RATIO = 1.25

CONSISTENT = "consistent"
UNADJUSTED = "unadjusted"
UNKNOWN = "unknown"


def store_actions(db: Session, ticker_id: int, rows: Iterable[tuple[date, str, float]]) -> int:
    """Insert actions not stored yet; a changed value replaces the stored one. Returns new rows."""
    rows = list(rows)
    if not rows:
        return 0
    existing = {
        (d, kind)
        for d, kind in db.execute(
            select(CorporateAction.ex_date, CorporateAction.action_type).where(
                CorporateAction.ticker_id == ticker_id
            )
        )
    }
    stmt = insert(CorporateAction).values(
        [
            {"ticker_id": ticker_id, "ex_date": d, "action_type": kind, "value": value}
            for d, kind, value in rows
        ]
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["ticker_id", "ex_date", "action_type"],
        set_={"value": stmt.excluded.value},
        where=CorporateAction.value != stmt.excluded.value,
    )
    db.execute(stmt)
    return sum(1 for d, kind, _ in rows if (d, kind) not in existing)


def classify_split(prev_close: float | None, close: float | None, ratio: float) -> str:
    """Whether the stored bars around a split ex-date are on one scale.

    ``prev_close`` is the last stored close before the ex-date and ``close`` the first on or
    after it. Unadjusted history jumps by about ``ratio`` (5000 -> 1000 for a 1:5 split);
    adjusted history moves like any other session. The verdict is the nearer of the two.
    """
    if not prev_close or not close or prev_close <= 0 or close <= 0 or ratio <= 0:
        return UNKNOWN
    if max(ratio, 1 / ratio) < MIN_CHECKABLE_RATIO:
        return UNKNOWN
    jump = math.log(prev_close / close)
    return UNADJUSTED if abs(jump - math.log(ratio)) < abs(jump) else CONSISTENT


@dataclass
class SplitCheck:
    symbol: str
    ex_date: date
    ratio: float
    prev_close: float | None
    close: float | None
    status: str


def split_checks(db: Session, tickers: Sequence[Ticker]) -> list[SplitCheck]:
    """One check per stored split that falls inside the ticker's stored price history.

    Bars with zero volume are skipped on both sides: they are no traded session (suspension
    filler, or a placeholder bar the source posts on the ex-date, like TMAS 2023-05-23 at about
    1/7 of the real price, #249), so the check compares the last traded close before the
    ex-date with the first traded close on or after it. Bars without a volume count as traded.
    """
    traded = or_(DailyPrice.volume.is_(None), DailyPrice.volume > 0)
    by_id = {t.id: t for t in tickers}
    if not by_id:
        return []
    splits = db.scalars(
        select(CorporateAction)
        .where(
            CorporateAction.ticker_id.in_(list(by_id)),
            CorporateAction.action_type == "split",
        )
        .order_by(CorporateAction.ticker_id, CorporateAction.ex_date)
    ).all()
    out: list[SplitCheck] = []
    for split in splits:
        before = db.execute(
            select(DailyPrice.close)
            .where(
                DailyPrice.ticker_id == split.ticker_id,
                DailyPrice.date < split.ex_date,
                traded,
            )
            .order_by(DailyPrice.date.desc())
            .limit(1)
        ).scalar()
        after = db.execute(
            select(DailyPrice.close)
            .where(
                DailyPrice.ticker_id == split.ticker_id,
                DailyPrice.date >= split.ex_date,
                traded,
            )
            .order_by(DailyPrice.date.asc())
            .limit(1)
        ).scalar()
        if before is None or after is None:
            continue  # the split is outside the stored history: nothing to check
        prev_close, close = float(before), float(after)
        out.append(
            SplitCheck(
                symbol=by_id[split.ticker_id].symbol,
                ex_date=split.ex_date,
                ratio=float(split.value),
                prev_close=prev_close,
                close=close,
                status=classify_split(prev_close, close, float(split.value)),
            )
        )
    return out


@dataclass
class SyncResult:
    tickers: int = 0
    new_actions: int = 0
    failed: list[str] | None = None


def select_tickers(
    db: Session, index_code: str | None = None, symbols: Sequence[str] = ()
) -> list[Ticker]:
    """Active tickers of one index (or all), optionally narrowed to some symbols."""
    from app.models import in_index

    stmt = select(Ticker).where(Ticker.is_active.is_(True))
    if index_code:
        stmt = stmt.where(in_index(index_code.upper()))
    if symbols:
        stmt = stmt.where(Ticker.symbol.in_([s.upper() for s in symbols]))
    return list(db.scalars(stmt.order_by(Ticker.symbol)).all())


def sync_actions(
    db: Session, tickers: Sequence[Ticker], fetch: FetchActions | None = None
) -> SyncResult:
    """Fetch and store the actions of each ticker, committing per ticker."""
    from app.services.data_sync import DataSyncService
    from app.tools.yfinance import fetch_actions

    fetch = fetch or fetch_actions
    target = DataSyncService(db)
    result = SyncResult(failed=[])
    for ticker in tickers:
        symbol, suffix = target.fetch_target(ticker)
        try:
            rows = fetch(symbol, suffix)
            result.new_actions += store_actions(db, ticker.id, rows)
            db.commit()
            result.tickers += 1
        except Exception as exc:  # one bad symbol must not stop the run
            db.rollback()
            assert result.failed is not None
            result.failed.append(f"{ticker.symbol}: {type(exc).__name__}")
    return result
