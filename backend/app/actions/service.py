"""Store corporate actions and check stored prices for unadjusted splits (#192).

Stored prices are Yahoo's split- and dividend-adjusted closes (``auto_adjust=True``) as of the
day each bar was fetched. When a split happens later, Yahoo rescales all earlier history, but
the incremental sync only rewrites its recent window, so older stored bars stay on the
pre-split scale and the series jumps by the split ratio: on the ex-date when nothing before it
was rewritten, else at the start of the rewritten window, some bars before the ex-date (PRDA,
#372). ``split_checks`` finds both; it never rewrites prices (the regrade path is in AGENTS.md).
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

# The first sync on or after an ex-date rewrites the last SYNC_REFETCH_DAYS (7 days) of bars, so
# the jump then sits up to that far before the ex-date, or further back when syncs were missed.
# This many traded bars before the ex-date are searched for it.
STEP_LOOKBACK_BARS = 20
# Away from the ex-date there is no other reason to expect a jump, so the test is stricter than
# ``classify_split``: the ratio must be at least MIN_STEP_RATIO and the one-bar move within
# STEP_TOLERANCE (log scale, about 15%) of it. For a 1:5 split that is a fall of 77% to 83%;
# for the smallest ratio, 3:2, at least 22%, more than the 15% daily limit down on IDX.
MIN_STEP_RATIO = 1.5
STEP_TOLERANCE = 0.15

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


def find_split_step(closes: Sequence[float], ratio: float) -> int | None:
    """Index of the first bar after a one-bar jump by about ``ratio``, or None.

    ``closes`` are consecutive traded closes, oldest first. A jump counts only when the last close
    is still on the new scale: one odd bar that recovers (BPFI 2022-01-31) is no split step. The
    jump nearest to the ratio wins.
    """
    if ratio <= 0 or max(ratio, 1 / ratio) < MIN_STEP_RATIO:
        return None
    best: tuple[float, int] | None = None
    for i in range(1, len(closes)):
        prev, close = closes[i - 1], closes[i]
        if prev <= 0 or close <= 0:
            continue
        miss = abs(math.log(prev / close) - math.log(ratio))
        if miss > STEP_TOLERANCE or classify_split(prev, closes[-1], ratio) != UNADJUSTED:
            continue
        if best is None or miss < best[0]:
            best = (miss, i)
    return best[1] if best else None


@dataclass
class SplitCheck:
    """``prev_close`` and ``close`` are the closes on each side of the ex-date, or of the jump
    when it was found before the ex-date; ``step_date`` is the first bar after a jump."""

    symbol: str
    ex_date: date
    ratio: float
    prev_close: float | None
    close: float | None
    status: str
    step_date: date | None = None


def split_checks(db: Session, tickers: Sequence[Ticker]) -> list[SplitCheck]:
    """One check per stored split that falls inside the ticker's stored price history.

    Bars with zero volume are skipped on both sides: they are no traded session (suspension
    filler, or a placeholder bar the source posts on the ex-date, like TMAS 2023-05-23 at about
    1/7 of the real price, #249), so the check compares the last traded close before the
    ex-date with the first traded close on or after it. Bars without a volume count as traded.
    When those two are on one scale, the last ``STEP_LOOKBACK_BARS`` traded bars before the
    ex-date are searched for a jump by the split ratio.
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
            select(DailyPrice.date, DailyPrice.close)
            .where(
                DailyPrice.ticker_id == split.ticker_id,
                DailyPrice.date < split.ex_date,
                traded,
            )
            .order_by(DailyPrice.date.desc())
            .limit(STEP_LOOKBACK_BARS + 1)
        ).all()[::-1]
        after = db.execute(
            select(DailyPrice.date, DailyPrice.close)
            .where(
                DailyPrice.ticker_id == split.ticker_id,
                DailyPrice.date >= split.ex_date,
                traded,
            )
            .order_by(DailyPrice.date.asc())
            .limit(1)
        ).first()
        if not before or after is None:
            continue  # the split is outside the stored history: nothing to check
        ratio = float(split.value)
        prev_close, close = float(before[-1].close), float(after.close)
        status = classify_split(prev_close, close, ratio)
        step_date = after.date if status == UNADJUSTED else None
        if status == CONSISTENT:
            # The bar after the ex-date only shows whether a jump lasted; it is no jump itself here.
            closes = [*(float(bar.close) for bar in before), close]
            step = find_split_step(closes, ratio)
            if step is not None:
                status, step_date = UNADJUSTED, before[step].date
                prev_close, close = closes[step - 1], closes[step]
        out.append(
            SplitCheck(
                symbol=by_id[split.ticker_id].symbol,
                ex_date=split.ex_date,
                ratio=ratio,
                prev_close=prev_close,
                close=close,
                status=status,
                step_date=step_date,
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
