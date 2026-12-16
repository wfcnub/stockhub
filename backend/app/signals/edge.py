"""Edge gate: classify a detector version, strategy or bucket by measured edge (#186).

A signal group has an *edge* only when the 95% cluster-bootstrap CI of its
baseline excess (net signal exit return minus the same ticker's random-entry
return over the same horizon, both net of fee) lies entirely above zero.

- ``edge``: ``baseline_excess_ci_low > 0``
- ``no_edge``: ``baseline_excess_ci_high < 0``
- ``unproven``: the CI straddles zero, the sample is ``low_sample``
  (n < 30), or no stats exist yet.

The default horizon is the detector's ``default_horizon`` (20 bars).

Scope (#318): a ticker's label comes only from the stats of its own home index (``scope`` =
the index code its events are counted under); with no row there it is ``unproven``. The
pooled ``ALL`` scope mixes markets (IDX and US ETF outcomes since the #142 pilot), so it is
used only for a ticker without a home index.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.detectors import SignalDetector, get_detector
from app.models import Index, SignalBucketStats, Ticker
from app.signals.stats import SCOPE_ALL, compute_strategy_bucket_hash

EdgeStatus = Literal["edge", "no_edge", "unproven"]
EDGE: EdgeStatus = "edge"
NO_EDGE: EdgeStatus = "no_edge"
UNPROVEN: EdgeStatus = "unproven"


def derive_edge_status(
    *,
    low_sample: bool,
    ci_low: float | None,
    ci_high: float | None,
) -> EdgeStatus:
    """Map a baseline-excess CI to an edge status (``low_sample`` wins)."""
    if low_sample or ci_low is None or ci_high is None:
        return UNPROVEN
    if ci_low > 0.0:
        return EDGE
    if ci_high < 0.0:
        return NO_EDGE
    return UNPROVEN


def edge_status_of(stats: Mapping[str, Any]) -> EdgeStatus:
    """Edge status for an AuditStats-shaped mapping."""
    return derive_edge_status(
        low_sample=bool(stats.get("low_sample", True)),
        ci_low=stats.get("baseline_excess_ci_low"),
        ci_high=stats.get("baseline_excess_ci_high"),
    )


def edge_status_of_row(row: SignalBucketStats | None) -> EdgeStatus:
    """Edge status for a persisted ``signal_bucket_stats`` row (``None`` = unproven)."""
    if row is None:
        return UNPROVEN
    return derive_edge_status(
        low_sample=bool(row.low_sample),
        ci_low=row.baseline_excess_ci_low,
        ci_high=row.baseline_excess_ci_high,
    )


StatsKey = tuple[str, str, str, int, str]  # detector, version, bucket hash, horizon, scope


def load_scoped_stats(
    db: Session,
    *,
    detector_ids: Iterable[str],
    bucket_hashes: Iterable[str],
    horizons: Iterable[int],
    home_scopes: Iterable[str | None],
) -> dict[StatsKey, SignalBucketStats]:
    """Stats rows for the given home scopes plus ``ALL``, keyed by their primary key."""
    scopes = {SCOPE_ALL} | {str(c).upper() for c in home_scopes if c}
    dets, hashes, hs = set(detector_ids), set(bucket_hashes), {int(h) for h in horizons}
    if not dets or not hashes or not hs:
        return {}
    rows = (
        db.execute(
            select(SignalBucketStats).where(
                SignalBucketStats.detector_id.in_(dets),
                SignalBucketStats.bucket_hash.in_(hashes),
                SignalBucketStats.horizon_bars.in_(hs),
                SignalBucketStats.scope.in_(scopes),
            )
        )
        .scalars()
        .all()
    )
    return {
        (r.detector_id, r.detector_version, r.bucket_hash, int(r.horizon_bars), r.scope): r
        for r in rows
    }


def label_row(
    stats: Mapping[StatsKey, SignalBucketStats],
    detector_id: str,
    version: str,
    bucket_hash: str,
    horizon: int,
    home_scope: str | None,
) -> SignalBucketStats | None:
    """The row a ticker's label comes from (#318).

    A ticker with a home index reads only that scope: no row there means ``None`` (so
    ``unproven``), never the pooled ``ALL`` row, which is mostly another market's outcomes
    (Mirabel's review of #320). ``ALL`` is used only for a ticker without a home index.
    """
    scope = home_scope.upper() if home_scope else SCOPE_ALL
    return stats.get((detector_id, version, bucket_hash, horizon, scope))


def home_scope_by_listing(
    db: Session, listings: Iterable[tuple[str | None, str]]
) -> dict[tuple[str, str], str]:
    """Home index code per ``(exchange, symbol)``; listings without an index are left out."""
    wanted = {((ex or "").upper(), sym.upper()) for ex, sym in listings if sym}
    if not wanted:
        return {}
    rows = db.execute(
        select(Ticker.exchange, Ticker.symbol, Index.code)
        .join(Index, Index.id == Ticker.index_id)
        .where(Ticker.symbol.in_({sym for _, sym in wanted}))
    ).all()
    out: dict[tuple[str, str], str] = {}
    for ex, sym, code in rows:
        key = (str(ex).upper(), str(sym).upper())
        if key in wanted:
            out[key] = str(code).upper()
    return out


def load_strategy_edge_statuses(
    db: Session,
    detector: SignalDetector,
    strategy_ids: Iterable[str],
    *,
    scope: str = SCOPE_ALL,
    horizon: int | None = None,
) -> dict[str, EdgeStatus]:
    """Edge status per strategy for the detector's current version, in one query.

    Strategies without a stats row map to ``unproven``.
    """
    wanted = sorted(set(strategy_ids))
    if not wanted:
        return {}
    h = horizon if horizon is not None else detector.grading_config.default_horizon
    hash_to_strategy = {compute_strategy_bucket_hash(s): s for s in wanted}
    rows = (
        db.execute(
            select(SignalBucketStats).where(
                SignalBucketStats.detector_id == detector.id,
                SignalBucketStats.detector_version == detector.version,
                SignalBucketStats.horizon_bars == h,
                SignalBucketStats.scope == scope,
                SignalBucketStats.bucket_hash.in_(list(hash_to_strategy)),
            )
        )
        .scalars()
        .all()
    )
    result: dict[str, EdgeStatus] = dict.fromkeys(wanted, UNPROVEN)
    for row in rows:
        result[hash_to_strategy[row.bucket_hash]] = edge_status_of_row(row)
    return result


def annotate_screener_rows(
    db: Session,
    detector_id: str,
    rows: list[dict[str, Any]],
    strategy_of: Callable[[dict[str, Any]], str | None],
    direction_of: Callable[[dict[str, Any]], str | None] | None = None,
) -> list[dict[str, Any]]:
    """Set legacy ``edge_status``/``expectancy_pct`` (#318, #324) and the new market-rating
    fields (#351–#353) on each screener row.

    ``strategy_of(row)`` returns the row's strategy id, or ``None`` when the row is
    not a gradable signal (e.g. a triangle still in ``potential`` state), which maps
    to ``unproven``. Rows are annotated in place; the backend never filters.
    """
    if not rows:
        return rows
    from app.markets import market_code
    from app.signals.grader import ALL_BUCKET_HASH
    from app.signals.market_ratings import load_market_ratings, rating_fields_dict

    try:
        detector = get_detector(detector_id)
    except KeyError:
        for row in rows:
            mkt = market_code(row.get("exchange"), row.get("asset_class"))
            row["edge_status"] = UNPROVEN
            row["expectancy_pct"] = None
            row.update(rating_fields_dict(None, rating_market=mkt, horizon_bars=20))
        return rows
    strategies = {s for s in (strategy_of(r) for r in rows) if s}
    h = detector.grading_config.default_horizon
    hash_of = {sid: compute_strategy_bucket_hash(sid) for sid in strategies}

    def listing(row: dict[str, Any]) -> tuple[str, str]:
        return (str(row.get("exchange") or "IDX").upper(), str(row.get("symbol") or "").upper())

    homes = home_scope_by_listing(db, {listing(r) for r in rows})
    stats = load_scoped_stats(
        db,
        detector_ids=[detector.id],
        bucket_hashes=hash_of.values(),
        horizons=[h],
        home_scopes=homes.values(),
    )
    markets = {market_code(r.get("exchange"), r.get("asset_class")) for r in rows}
    mr_rows = (
        load_market_ratings(
            db,
            detector_ids=[detector.id],
            horizons=[h],
            rating_markets=markets,
            bucket_keys=[ALL_BUCKET_HASH],
            strategy_ids=strategies,
        )
        if strategies
        else {}
    )
    for row in rows:
        sid = strategy_of(row)
        found = (
            label_row(
                stats, detector.id, detector.version, hash_of[sid], h, homes.get(listing(row))
            )
            if sid
            else None
        )
        row["edge_status"] = edge_status_of_row(found) if sid else UNPROVEN
        # Same row as the badge, so the badge and its number share one scope (#324).
        row["expectancy_pct"] = found.expectancy_pct if found is not None else None

        mkt = market_code(row.get("exchange"), row.get("asset_class"))
        direction = direction_of(row) if direction_of is not None else None
        mr_row = (
            mr_rows.get((detector.id, detector.version, sid, direction, ALL_BUCKET_HASH, h, mkt))
            if sid and direction
            else None
        )
        row.update(rating_fields_dict(mr_row, rating_market=mkt, horizon_bars=h))
    return rows
