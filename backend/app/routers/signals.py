"""Read-only signal history, audit summary, and detector registry endpoints (#133)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.detectors import (
    SignalDetector,
    detector_metadata,
    detector_versions,
    get_detector,
    list_detectors,
)
from app.detectors.base import DEFAULT_HORIZON, DEFAULT_HORIZONS
from app.markets import market_code
from app.models import (
    Index,
    SignalBucketStats,
    SignalEvent,
    SignalMarketRating,
    SignalOutcome,
    Ticker,
)
from app.schemas.common import INT64_MAX, NO_NUL_PATTERN, NoNulStr, errors
from app.schemas.signal_history import (
    ConfluenceResponse,
    DetectorsListResponse,
    SignalSummaryResponse,
    SimilarSignalsResponse,
    TickerSignalHistoryResponse,
    VersionCompareResponse,
)
from app.services.ticker_lookup import find_ticker
from app.signals.confluence import compute_confluence, decay_clock
from app.signals.edge import UNPROVEN, edge_status_of, edge_status_of_row
from app.signals.grader import ALL_BUCKET_HASH, compute_bucket_hash
from app.signals.market_ratings import (
    load_market_ratings,
    rating_fields_dict,
    rating_row_to_item_dict,
)
from app.signals.stats import (
    DEFAULT_BOOTSTRAP_SEED,
    SCOPE_ALL,
    _aggregate_group,
    _OutcomeRow,
    compute_past_baselines,
    compute_strategy_bucket_hash,
    extract_strategy_id,
    group_rng,
)

router = APIRouter(tags=["signals"])

_ALLOWED_HORIZONS: frozenset[int] = frozenset(DEFAULT_HORIZONS)
_ON_THE_FLY_BOOTSTRAP_SAMPLES: int = 500


def _empty_audit_stats(horizon: int) -> dict[str, Any]:
    return {
        "n": 0,
        "hits": 0,
        "misses": 0,
        "invalidated": 0,
        "pending": 0,
        "win_rate": None,
        "expectancy_pct": None,
        "ci_low": None,
        "ci_high": None,
        "win_rate_ci_low": None,
        "win_rate_ci_high": None,
        "avg_mfe_pct": None,
        "avg_mae_pct": None,
        "invalidation_rate": None,
        "baseline_excess_pct": None,
        "baseline_excess_ci_low": None,
        "baseline_excess_ci_high": None,
        "low_sample": True,
        "horizon": horizon,
        "edge_status": UNPROVEN,
    }


def _agg_to_dict(agg: dict[str, Any], horizon: int) -> dict[str, Any]:
    """AuditStats payload for an on-the-fly ``_aggregate_group`` result."""
    return {**agg, "horizon": horizon, "edge_status": edge_status_of(agg)}


def _stats_row_to_dict(row: SignalBucketStats) -> dict[str, Any]:
    return {
        "n": int(row.n),
        "hits": int(row.hits),
        "misses": int(row.misses),
        "invalidated": int(row.invalidated),
        "pending": int(row.pending),
        "win_rate": row.win_rate,
        "expectancy_pct": row.expectancy_pct,
        "ci_low": row.ci_low,
        "ci_high": row.ci_high,
        "win_rate_ci_low": row.win_rate_ci_low,
        "win_rate_ci_high": row.win_rate_ci_high,
        "avg_mfe_pct": row.avg_mfe_pct,
        "avg_mae_pct": row.avg_mae_pct,
        "invalidation_rate": row.invalidation_rate,
        "baseline_excess_pct": row.baseline_excess_pct,
        "baseline_excess_ci_low": row.baseline_excess_ci_low,
        "baseline_excess_ci_high": row.baseline_excess_ci_high,
        "low_sample": bool(row.low_sample),
        "horizon": int(row.horizon_bars),
        "edge_status": edge_status_of_row(row),
    }


def _validate_horizon(horizon: int, allowed: frozenset[int] = _ALLOWED_HORIZONS) -> int:
    if horizon not in allowed:
        allowed_str = ", ".join(str(h) for h in sorted(allowed))
        raise HTTPException(
            status_code=400,
            detail=f"Invalid horizon {horizon}. Allowed values: {allowed_str}",
        )
    return horizon


def _resolve_detectors_csv(detector_id_csv: str | None) -> list[SignalDetector]:
    if detector_id_csv is None or not detector_id_csv.strip():
        return list_detectors()
    ids = [part.strip() for part in detector_id_csv.split(",") if part.strip()]
    if not ids:
        raise HTTPException(status_code=400, detail="detector_id must not be empty")
    resolved: list[SignalDetector] = []
    seen: set[str] = set()
    for det_id in ids:
        if det_id in seen:
            continue
        try:
            resolved.append(get_detector(det_id))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Unknown detector: {det_id}") from exc
        seen.add(det_id)
    return resolved


def _resolve_scope(db: Session, index_code: str | None) -> str:
    if index_code is None or not index_code.strip():
        return SCOPE_ALL
    normalized = index_code.strip().upper()
    if normalized == SCOPE_ALL:
        return SCOPE_ALL
    index = db.query(Index).filter(Index.code == normalized).first()
    if not index:
        raise HTTPException(status_code=404, detail=f"Index '{index_code}' not found")
    return str(index.code).upper()


def _event_maturity(detector: SignalDetector, event: SignalEvent) -> str:
    strategy_id = extract_strategy_id(
        event.detector_id, event.direction, event.sub_type, event.context
    )
    strategy_map: dict[str, str] = dict(getattr(detector, "strategy_maturities", {}))
    return strategy_map.get(strategy_id, str(getattr(detector, "maturity", "stable")))


def _default_horizon_edge(rows: list[SignalBucketStats], default_horizon: int) -> str:
    """Edge status at the detector's default horizon (``unproven`` when missing)."""
    for row in rows:
        if int(row.horizon_bars) == default_horizon:
            return edge_status_of_row(row)
    return UNPROVEN


def _build_track_record(
    rows: list[SignalBucketStats],
    detector_version: str,
) -> dict[str, Any] | None:
    if not rows:
        return None
    latest_computed = max(r.computed_at for r in rows)
    horizons_map: dict[str, dict[str, Any]] = {}
    for row in sorted(rows, key=lambda r: r.horizon_bars):
        horizons_map[str(row.horizon_bars)] = _stats_row_to_dict(row)
    return {
        "source": "signal_bucket_stats",
        "detector_version": detector_version,
        "evaluated_at": latest_computed.isoformat(),
        "horizons": horizons_map,
    }


def _parse_bucket_filters(
    detector: SignalDetector,
    *,
    sub_type: str | None,
    grade: str | None,
    direction: str | None,
    confidence_tier: str | None,
    volume_tier: str | None,
    bucket_filter: str | None,
) -> dict[str, str]:
    filters: dict[str, str] = {}
    named_params = {
        "sub_type": sub_type,
        "grade": grade,
        "direction": direction,
        "confidence_tier": confidence_tier,
        "volume_tier": volume_tier,
    }
    for key, val in named_params.items():
        if val is not None and val.strip():
            filters[key] = val.strip()

    if bucket_filter is not None and bucket_filter.strip():
        for pair in bucket_filter.split(","):
            item = pair.strip()
            if not item:
                continue
            if "=" not in item:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid bucket_filter entry '{item}'; expected key=value",
                )
            k, v = item.split("=", 1)
            k = k.strip()
            v = v.strip()
            if not k or not v:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid bucket_filter entry '{item}'; expected key=value",
                )
            filters[k] = v

    allowed_keys = set(detector.bucket_keys)
    unknown_keys = sorted(k for k in filters if k not in allowed_keys)
    if unknown_keys:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unknown bucket key(s) for detector '{detector.id}': "
                f"{', '.join(unknown_keys)}. Allowed: {', '.join(detector.bucket_keys)}"
            ),
        )
    return filters


@router.get(
    "/detectors",
    response_model=DetectorsListResponse,
)
def get_detectors(db: Session = Depends(get_db)):
    """List all registered signal detectors with maturity labels and measured track records."""
    detectors = list_detectors()
    if not detectors:
        return {"detectors": []}

    # Fetch all SCOPE_ALL detector-level and strategy-level stats in one small query.
    wanted_hashes: set[str] = {ALL_BUCKET_HASH}
    for det in detectors:
        strategy_map: dict[str, str] = dict(getattr(det, "strategy_maturities", {}))
        for strat_id in strategy_map:
            wanted_hashes.add(compute_strategy_bucket_hash(strat_id))

    stats_rows = (
        db.execute(
            select(SignalBucketStats).where(
                SignalBucketStats.scope == SCOPE_ALL,
                SignalBucketStats.bucket_hash.in_(list(wanted_hashes)),
            )
        )
        .scalars()
        .all()
    )

    by_key: dict[tuple[str, str, str], list[SignalBucketStats]] = defaultdict(list)
    for row in stats_rows:
        by_key[(row.detector_id, row.detector_version, row.bucket_hash)].append(row)

    # Fetch all strategy-level market ratings in one small query (#351–#353).
    mr_rows = (
        db.execute(
            select(SignalMarketRating).where(SignalMarketRating.bucket_key == ALL_BUCKET_HASH)
        )
        .scalars()
        .all()
    )
    mr_by_strategy: dict[tuple[str, str, str], list[SignalMarketRating]] = defaultdict(list)
    for mr in mr_rows:
        mr_by_strategy[(mr.detector_id, mr.detector_version, mr.strategy_id)].append(mr)

    payload: list[dict[str, Any]] = []
    for det in detectors:
        meta = detector_metadata(det)
        det_rows = by_key.get((det.id, det.version, ALL_BUCKET_HASH), [])
        default_h = int(det.grading_config.default_horizon)
        meta["edge_status"] = _default_horizon_edge(det_rows, default_h)
        meta["track_record"] = _build_track_record(det_rows, det.version)

        strategy_map = dict(getattr(det, "strategy_maturities", {}))
        strategies: list[dict[str, Any]] = []
        for strat_id, maturity in strategy_map.items():
            s_hash = compute_strategy_bucket_hash(strat_id)
            s_rows = by_key.get((det.id, det.version, s_hash), [])
            edge_window_bars, half_edge_bars = decay_clock(
                {
                    int(r.horizon_bars): (None if r.low_sample else r.baseline_excess_pct)
                    for r in s_rows
                }
            )
            strat_mrs = sorted(
                mr_by_strategy.get((det.id, det.version, strat_id), []),
                key=lambda r: (r.rating_market, r.direction, int(r.horizon_bars)),
            )
            strategies.append(
                {
                    "id": strat_id,
                    "maturity": maturity,
                    "edge_status": _default_horizon_edge(s_rows, default_h),
                    "edge_window_bars": edge_window_bars,
                    "half_edge_bars": half_edge_bars,
                    "track_record": _build_track_record(s_rows, det.version),
                    "market_ratings": [rating_row_to_item_dict(r) for r in strat_mrs],
                }
            )
        meta["strategies"] = strategies
        payload.append(meta)

    return {"detectors": payload}


@router.get(
    "/tickers/{symbol}/signals/history",
    response_model=TickerSignalHistoryResponse,
    responses=errors(400, 404),
)
def get_ticker_signal_history(
    symbol: NoNulStr,
    detector_id: str | None = Query(
        None,
        max_length=256,
        pattern=NO_NUL_PATTERN,
        description="CSV of detector IDs to include (default: all registered detectors)",
    ),
    start_date: date | None = Query(None, description="View range start date (YYYY-MM-DD)"),
    end_date: date | None = Query(None, description="View range end date (YYYY-MM-DD)"),
    horizon: int = Query(
        DEFAULT_HORIZON,
        ge=1,
        le=365,
        description="Primary grading horizon in trading bars (5, 10, 20, 60)",
    ),
    include_pending: bool = Query(
        True,
        description="Include signals whose outcome at the requested horizon is still pending",
    ),
    db: Session = Depends(get_db),
):
    """Return persisted historical signals, graded outcomes, and audit summaries for one ticker."""
    _validate_horizon(horizon)
    if start_date is not None and end_date is not None and start_date > end_date:
        raise HTTPException(status_code=400, detail="start_date cannot be after end_date")

    detectors = _resolve_detectors_csv(detector_id)
    detector_by_id = {d.id: d for d in detectors}

    ticker = find_ticker(db, symbol)
    if not ticker:
        raise HTTPException(status_code=404, detail="Ticker not found")

    index_code: str | None = None
    if ticker.index_id is not None:
        idx = db.query(Index).filter(Index.id == ticker.index_id).first()
        if idx is not None:
            index_code = str(idx.code).upper()

    # Load all events for this ticker & selected detectors (current detector versions).
    all_events = (
        db.execute(
            select(SignalEvent)
            .where(
                SignalEvent.ticker_id == ticker.id,
                SignalEvent.detector_id.in_(list(detector_by_id.keys())),
            )
            .order_by(SignalEvent.signal_date.asc(), SignalEvent.id.asc())
        )
        .scalars()
        .all()
    )
    # Keep current detector version for each detector.
    all_events = [
        ev for ev in all_events if ev.detector_version == detector_by_id[ev.detector_id].version
    ]

    event_ids = [ev.id for ev in all_events]
    outcomes_by_event: dict[int, dict[int, SignalOutcome]] = defaultdict(dict)
    if event_ids:
        outcome_rows = (
            db.execute(select(SignalOutcome).where(SignalOutcome.event_id.in_(event_ids)))
            .scalars()
            .all()
        )
        for out in outcome_rows:
            outcomes_by_event[out.event_id][out.horizon_bars] = out

    # Compute baseline mean once for this single ticker so ticker/view summaries include excess.
    baseline_means = compute_past_baselines(db, [ticker.id] if all_events else [], [horizon])

    def _to_outcome_row(ev: SignalEvent, out: SignalOutcome) -> _OutcomeRow:
        return _OutcomeRow(
            ticker_id=ticker.id,
            symbol=ticker.symbol,
            index_code=index_code,
            detector_id=ev.detector_id,
            detector_version=ev.detector_version,
            signal_date=ev.signal_date,
            direction=ev.direction,
            sub_type=ev.sub_type,
            context=dict(ev.context) if ev.context else {},
            bucket=dict(ev.bucket) if ev.bucket else {},
            horizon_bars=out.horizon_bars,
            status=out.status,
            exit_return_pct=out.exit_return_pct,
            fee_bps=out.fee_bps,
            mfe_pct=out.mfe_pct,
            mae_pct=out.mae_pct,
        )

    full_rows_by_det: dict[str, list[_OutcomeRow]] = defaultdict(list)
    view_rows_by_det: dict[str, list[_OutcomeRow]] = defaultdict(list)
    latest_event_by_det: dict[str, SignalEvent] = {}
    view_events: list[SignalEvent] = []

    for ev in all_events:
        primary_outcome = outcomes_by_event.get(ev.id, {}).get(horizon)
        if primary_outcome is not None:
            full_rows_by_det[ev.detector_id].append(_to_outcome_row(ev, primary_outcome))

        in_view = True
        if start_date is not None and ev.signal_date < start_date:
            in_view = False
        if end_date is not None and ev.signal_date > end_date:
            in_view = False

        if in_view:
            if primary_outcome is not None:
                view_rows_by_det[ev.detector_id].append(_to_outcome_row(ev, primary_outcome))
            if include_pending or (
                primary_outcome is not None and primary_outcome.status != "pending"
            ):
                view_events.append(ev)

        latest_event_by_det[ev.detector_id] = ev

    ticker_market = market_code(ticker.exchange, ticker.asset_class)
    mr_by_key = load_market_ratings(
        db,
        detector_ids=list(detector_by_id.keys()),
        horizons=[horizon],
        rating_markets=[ticker_market],
    )

    ticker_summary: dict[str, dict[str, Any]] = {}
    view_summary: dict[str, dict[str, Any]] = {}
    similar_summary: dict[str, dict[str, Any]] = {}

    for det in detectors:
        full_rows = full_rows_by_det.get(det.id, [])
        if full_rows:
            agg = _aggregate_group(
                full_rows,
                baseline_means,
                n_bootstrap=_ON_THE_FLY_BOOTSTRAP_SAMPLES,
                rng=group_rng(DEFAULT_BOOTSTRAP_SEED, det.id, det.version, "ticker", horizon),
            )
            ticker_summary[det.id] = _agg_to_dict(agg, horizon)
        else:
            ticker_summary[det.id] = _empty_audit_stats(horizon)

        v_rows = view_rows_by_det.get(det.id, [])
        if v_rows:
            agg_v = _aggregate_group(
                v_rows,
                baseline_means,
                n_bootstrap=_ON_THE_FLY_BOOTSTRAP_SAMPLES,
                rng=group_rng(DEFAULT_BOOTSTRAP_SEED, det.id, det.version, "view", horizon),
            )
            view_summary[det.id] = _agg_to_dict(agg_v, horizon)
        else:
            view_summary[det.id] = _empty_audit_stats(horizon)

        # Similar bucket stats from the ticker's home index scope only (#318 review): a ticker
        # with a home index never borrows the pooled ALL row; ALL only without a home index.
        latest_ev = latest_event_by_det.get(det.id)
        matched_keys: dict[str, str] = (
            {str(k): str(v) for k, v in latest_ev.bucket.items()}
            if latest_ev and latest_ev.bucket
            else {}
        )
        candidate_hashes = (
            [compute_bucket_hash(matched_keys), ALL_BUCKET_HASH]
            if matched_keys
            else [ALL_BUCKET_HASH]
        )
        candidate_scopes = [index_code] if index_code else [SCOPE_ALL]

        found_stat: SignalBucketStats | None = None
        used_keys: dict[str, str] = {}
        for b_hash in candidate_hashes:
            for scope in candidate_scopes:
                stat = db.get(
                    SignalBucketStats,
                    (det.id, det.version, b_hash, horizon, scope),
                )
                if stat is not None:
                    found_stat = stat
                    used_keys = matched_keys if b_hash != ALL_BUCKET_HASH else {}
                    break
            if found_stat is not None:
                break

        mr_sim: SignalMarketRating | None = None
        if latest_ev is not None:
            latest_strat = extract_strategy_id(
                latest_ev.detector_id, latest_ev.direction, latest_ev.sub_type, latest_ev.context
            )
            for b_hash in candidate_hashes:
                mr_sim = mr_by_key.get(
                    (
                        det.id,
                        det.version,
                        latest_strat,
                        latest_ev.direction,
                        b_hash,
                        horizon,
                        ticker_market,
                    )
                )
                if mr_sim is not None:
                    break
        sim_mr_fields = rating_fields_dict(
            mr_sim, rating_market=ticker_market, horizon_bars=horizon
        )

        if found_stat is not None:
            similar_summary[det.id] = {
                **_stats_row_to_dict(found_stat),
                **sim_mr_fields,
                "matched_keys": used_keys,
            }
        else:
            similar_summary[det.id] = {
                **_empty_audit_stats(horizon),
                **sim_mr_fields,
                "matched_keys": {},
            }

    serialized_events: list[dict[str, Any]] = []
    for ev in view_events:
        det = detector_by_id[ev.detector_id]
        ev_outcomes = outcomes_by_event.get(ev.id, {})
        ev_strat = extract_strategy_id(ev.detector_id, ev.direction, ev.sub_type, ev.context)
        ev_mr = mr_by_key.get(
            (
                ev.detector_id,
                ev.detector_version,
                ev_strat,
                ev.direction,
                ALL_BUCKET_HASH,
                horizon,
                ticker_market,
            )
        )
        serialized_outcomes = {
            str(h): {
                "status": out.status,
                "raw_return_pct": out.raw_return_pct,
                "net_return_pct": out.net_return_pct,
                "exit_return_pct": out.exit_return_pct,
                "exit_bar": out.exit_bar,
                "fee_bps": out.fee_bps,
                "mfe_pct": out.mfe_pct,
                "mae_pct": out.mae_pct,
                "bars_to_invalidation": out.bars_to_invalidation,
                "target_hit": out.target_hit,
                "bars_to_target": out.bars_to_target,
            }
            for h, out in sorted(ev_outcomes.items())
        }
        serialized_events.append(
            {
                "id": ev.id,
                "detector_id": ev.detector_id,
                "detector_version": ev.detector_version,
                "signal_date": ev.signal_date.isoformat(),
                "direction": ev.direction,
                "sub_type": ev.sub_type,
                "entry_price": ev.entry_price,
                "invalidation_level": ev.invalidation_level,
                "target_level": ev.target_level,
                "bucket": {str(k): str(v) for k, v in (ev.bucket or {}).items()},
                "geometry": dict(ev.geometry or {}),
                "context": dict(ev.context or {}),
                "maturity": _event_maturity(det, ev),
                "outcomes": serialized_outcomes,
                **rating_fields_dict(ev_mr, rating_market=ticker_market, horizon_bars=horizon),
            }
        )

    return {
        "symbol": ticker.symbol,
        "horizon": horizon,
        "events": serialized_events,
        "ticker_summary": ticker_summary,
        "view_summary": view_summary,
        "similar_summary": similar_summary,
    }


@router.get(
    "/signals/summary",
    response_model=SignalSummaryResponse,
    responses=errors(400, 404),
)
def get_signals_summary(
    detector_id: str = Query(
        ...,
        min_length=1,
        max_length=64,
        pattern=NO_NUL_PATTERN,
        description="Registered detector ID (e.g. divergence, triangle)",
    ),
    horizon: int = Query(
        DEFAULT_HORIZON,
        ge=1,
        le=365,
        description="Grading horizon in trading bars (5, 10, 20, 60)",
    ),
    index_code: str | None = Query(
        None,
        max_length=20,
        pattern=NO_NUL_PATTERN,
        description="Optional index scope (e.g. JCI); omit for ALL markets",
    ),
    sub_type: str | None = Query(None, max_length=64, pattern=NO_NUL_PATTERN),
    grade: str | None = Query(None, max_length=64, pattern=NO_NUL_PATTERN),
    direction: str | None = Query(None, max_length=64, pattern=NO_NUL_PATTERN),
    confidence_tier: str | None = Query(None, max_length=64, pattern=NO_NUL_PATTERN),
    volume_tier: str | None = Query(None, max_length=64, pattern=NO_NUL_PATTERN),
    bucket_filter: str | None = Query(
        None,
        max_length=256,
        pattern=NO_NUL_PATTERN,
        description="Optional generic bucket filters as CSV key=value pairs",
    ),
    liquidity_tier: Literal["low", "mid", "high", "unknown"] | None = Query(
        None,
        description=(
            "Optional liquidity tier frozen at fire time: tercile of the 20-bar median traded "
            "value within the home exchange (#189)"
        ),
    ),
    mcap_tier: Literal["low", "mid", "high", "unknown"] | None = Query(
        None,
        description=(
            "Optional market-cap tier frozen at fire time: tercile within the home exchange, "
            "'unknown' when no market cap was observed by then (#189)"
        ),
    ),
    db: Session = Depends(get_db),
):
    """Return market-wide AuditStats for a detector and optional bucket filters."""
    _validate_horizon(horizon)
    try:
        detector = get_detector(detector_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Unknown detector: {detector_id}") from exc

    scope = _resolve_scope(db, index_code)
    bucket_filters = _parse_bucket_filters(
        detector,
        sub_type=sub_type,
        grade=grade,
        direction=direction,
        confidence_tier=confidence_tier,
        volume_tier=volume_tier,
        bucket_filter=bucket_filter,
    )

    tiers = {k: v for k, v in (("liquidity_tier", liquidity_tier), ("mcap_tier", mcap_tier)) if v}

    # Full-bucket or no-filter lookup hits signal_bucket_stats by PK in O(1).
    # Tier filters are not part of the bucket hash, so they always aggregate on demand.
    if not tiers and (
        not bucket_filters or set(bucket_filters.keys()) == set(detector.bucket_keys)
    ):
        b_hash = compute_bucket_hash(bucket_filters) if bucket_filters else ALL_BUCKET_HASH
        row = db.get(
            SignalBucketStats,
            (detector.id, detector.version, b_hash, horizon, scope),
        )
        if row is not None:
            return {
                "detector_id": detector.id,
                "detector_version": detector.version,
                "scope": scope,
                "bucket": bucket_filters,
                "tiers": tiers,
                "stats": _stats_row_to_dict(row),
                "computed_at": row.computed_at.isoformat(),
            }
        return {
            "detector_id": detector.id,
            "detector_version": detector.version,
            "scope": scope,
            "bucket": bucket_filters,
            "tiers": tiers,
            "stats": _empty_audit_stats(horizon),
            "computed_at": None,
        }

    # Partial bucket filter: aggregate matching persisted events + outcomes on demand.
    stmt = (
        select(
            SignalEvent.ticker_id,
            Ticker.symbol,
            Index.code.label("index_code"),
            SignalEvent.detector_id,
            SignalEvent.detector_version,
            SignalEvent.signal_date,
            SignalEvent.direction,
            SignalEvent.sub_type,
            SignalEvent.context,
            SignalEvent.bucket,
            SignalOutcome.horizon_bars,
            SignalOutcome.status,
            SignalOutcome.exit_return_pct,
            SignalOutcome.fee_bps,
            SignalOutcome.mfe_pct,
            SignalOutcome.mae_pct,
        )
        .join(SignalOutcome, SignalOutcome.event_id == SignalEvent.id)
        .join(Ticker, Ticker.id == SignalEvent.ticker_id)
        .outerjoin(Index, Index.id == Ticker.index_id)
        .where(
            SignalEvent.detector_id == detector.id,
            SignalEvent.detector_version == detector.version,
            SignalOutcome.horizon_bars == horizon,
            SignalEvent.bucket.contains(bucket_filters),
        )
    )
    if scope != SCOPE_ALL:
        stmt = stmt.where(Index.code == scope)
    if liquidity_tier:
        stmt = stmt.where(SignalEvent.liquidity_tier == liquidity_tier)
    if mcap_tier:
        stmt = stmt.where(SignalEvent.mcap_tier == mcap_tier)

    raw_rows = db.execute(stmt).all()
    if not raw_rows:
        return {
            "detector_id": detector.id,
            "detector_version": detector.version,
            "scope": scope,
            "bucket": bucket_filters,
            "tiers": tiers,
            "stats": _empty_audit_stats(horizon),
            "computed_at": None,
        }

    outcome_rows = [
        _OutcomeRow(
            ticker_id=int(r.ticker_id),
            symbol=str(r.symbol),
            index_code=str(r.index_code).upper() if r.index_code else None,
            detector_id=str(r.detector_id),
            detector_version=str(r.detector_version),
            signal_date=r.signal_date,
            direction=str(r.direction),
            sub_type=str(r.sub_type),
            context=dict(r.context) if r.context else {},
            bucket=dict(r.bucket) if r.bucket else {},
            horizon_bars=int(r.horizon_bars),
            status=str(r.status),
            exit_return_pct=float(r.exit_return_pct) if r.exit_return_pct is not None else None,
            fee_bps=float(r.fee_bps),
            mfe_pct=float(r.mfe_pct) if r.mfe_pct is not None else None,
            mae_pct=float(r.mae_pct) if r.mae_pct is not None else None,
        )
        for r in raw_rows
    ]
    tids = sorted({r.ticker_id for r in outcome_rows})
    baseline_means = compute_past_baselines(db, tids, [horizon])
    agg = _aggregate_group(
        outcome_rows,
        baseline_means,
        n_bootstrap=_ON_THE_FLY_BOOTSTRAP_SAMPLES,
        rng=group_rng(
            DEFAULT_BOOTSTRAP_SEED,
            detector.id,
            detector.version,
            compute_bucket_hash(bucket_filters) if bucket_filters else ALL_BUCKET_HASH,
            horizon,
        ),
    )
    return {
        "detector_id": detector.id,
        "detector_version": detector.version,
        "scope": scope,
        "bucket": bucket_filters,
        "tiers": tiers,
        "stats": _agg_to_dict(agg, horizon),
        "computed_at": None,
    }


def _version_key(version: str) -> tuple:
    """Sort key: numeric dotted parts compare as numbers, anything else as text."""
    return tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in version.split("."))


def _diff(a: float | None, b: float | None) -> float | None:
    return round(b - a, 6) if a is not None and b is not None else None


@router.get(
    "/signals/compare",
    response_model=VersionCompareResponse,
    responses=errors(400, 404),
)
def compare_detector_versions(
    detector_id: str = Query(
        ...,
        min_length=1,
        max_length=64,
        pattern=NO_NUL_PATTERN,
        description="Registered detector ID (e.g. divergence)",
    ),
    version_a: str | None = Query(
        None,
        min_length=1,
        max_length=32,
        pattern=NO_NUL_PATTERN,
        description="Baseline version; defaults to the detector's default version",
    ),
    version_b: str | None = Query(
        None,
        min_length=1,
        max_length=32,
        pattern=NO_NUL_PATTERN,
        description="Candidate version; defaults to the newest version other than version_a",
    ),
    index_code: str | None = Query(
        None,
        max_length=20,
        pattern=NO_NUL_PATTERN,
        description="Optional index scope (e.g. JCI); omit for ALL markets",
    ),
    db: Session = Depends(get_db),
):
    """Per-horizon AuditStats of two detector versions over all their buckets (#188)."""
    try:
        detector = get_detector(detector_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Unknown detector: {detector_id}") from exc
    scope = _resolve_scope(db, index_code)

    stored = db.scalars(
        select(SignalBucketStats.detector_version)
        .where(SignalBucketStats.detector_id == detector.id)
        .distinct()
    ).all()
    versions = sorted(set(detector_versions(detector.id)) | set(stored), key=_version_key)

    a = version_a or detector.version
    others = [v for v in versions if v != a]
    b = version_b or (others[-1] if others else None)
    if b is None:
        raise HTTPException(
            status_code=400, detail=f"{detector.id} has only one version ({a}); nothing to compare"
        )
    unknown = [v for v in (a, b) if v not in versions]
    if unknown:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown version for {detector.id}: {', '.join(unknown)} "
            f"(known: {', '.join(versions)})",
        )
    if a == b:
        raise HTTPException(status_code=400, detail="version_a and version_b must differ")

    rows = db.scalars(
        select(SignalBucketStats).where(
            SignalBucketStats.detector_id == detector.id,
            SignalBucketStats.detector_version.in_([a, b]),
            SignalBucketStats.bucket_hash == ALL_BUCKET_HASH,
            SignalBucketStats.scope == scope,
        )
    ).all()
    by_key = {(r.detector_version, int(r.horizon_bars)): r for r in rows}
    horizons = sorted(set(DEFAULT_HORIZONS) | {h for _, h in by_key})

    def stats(version: str, horizon: int) -> dict[str, Any]:
        row = by_key.get((version, horizon))
        return _stats_row_to_dict(row) if row is not None else _empty_audit_stats(horizon)

    out = []
    for h in horizons:
        sa, sb = stats(a, h), stats(b, h)
        out.append(
            {
                "horizon": h,
                "a": sa,
                "b": sb,
                "baseline_excess_diff_pct": _diff(
                    sa["baseline_excess_pct"], sb["baseline_excess_pct"]
                ),
                "win_rate_diff": _diff(sa["win_rate"], sb["win_rate"]),
            }
        )
    computed = max((r.computed_at for r in rows), default=None)
    return {
        "detector_id": detector.id,
        "scope": scope,
        "version_a": a,
        "version_b": b,
        "default_version": detector.version,
        "versions": versions,
        "horizons": out,
        "computed_at": computed.isoformat() if computed else None,
    }


@router.get(
    "/signals/confluence",
    response_model=ConfluenceResponse,
    responses=errors(400, 404),
)
def get_signal_confluence(
    direction: Literal["bullish", "bearish"] = Query(
        "bullish", description="Rank tickers by pending signals in this direction"
    ),
    index_code: str | None = Query(
        None,
        max_length=20,
        pattern=NO_NUL_PATTERN,
        description="Optional index scope (e.g. JCI); omit for ALL markets",
    ),
    min_traded_value: float | None = Query(
        None, ge=0, description="Drop tickers whose 20-day median close x volume is below this"
    ),
    include_experimental: bool = Query(
        False, description="Include signals from experimental detectors and strategies"
    ),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0, le=INT64_MAX),
    db: Session = Depends(get_db),
):
    """Rank tickers by agreement count, then freshness (#151, #340). Ranking not validated."""
    scope = _resolve_scope(db, index_code)
    result = compute_confluence(
        db,
        direction=direction,
        index_code=None if scope == SCOPE_ALL else scope,
        min_traded_value=min_traded_value,
        include_experimental=include_experimental,
    )
    items = result.pop("items")
    return {
        **result,
        "total": len(items),
        "limit": limit,
        "offset": offset,
        "items": items[offset : offset + limit],
    }


@router.get(
    "/signals/{event_id}/similar",
    response_model=SimilarSignalsResponse,
    responses=errors(400, 404),
)
def get_similar_signals(
    event_id: int = Path(..., ge=1, le=INT64_MAX, description="Persisted signal_events.id"),
    horizon: int = Query(
        DEFAULT_HORIZON,
        ge=1,
        le=365,
        description="Grading horizon in trading bars (5, 10, 20, 60)",
    ),
    index_code: str | None = Query(
        None,
        max_length=20,
        pattern=NO_NUL_PATTERN,
        description="Optional index scope (e.g. JCI); omit for ALL markets",
    ),
    limit: int = Query(
        10,
        ge=1,
        le=50,
        description="Maximum number of recent similar examples to return",
    ),
    db: Session = Depends(get_db),
):
    """Return bucket AuditStats and recent similar historical examples for one signal event."""
    _validate_horizon(horizon)
    event = db.get(SignalEvent, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Signal event not found")

    scope = _resolve_scope(db, index_code)
    matched_keys = {str(k): str(v) for k, v in (event.bucket or {}).items()}
    b_hash = compute_bucket_hash(matched_keys) if matched_keys else ALL_BUCKET_HASH

    stat_row = db.get(
        SignalBucketStats,
        (event.detector_id, event.detector_version, b_hash, horizon, scope),
    )
    if stat_row is None and b_hash != ALL_BUCKET_HASH:
        stat_row = db.get(
            SignalBucketStats,
            (event.detector_id, event.detector_version, ALL_BUCKET_HASH, horizon, scope),
        )
        if stat_row is not None:
            matched_keys = {}

    stats_dict = (
        _stats_row_to_dict(stat_row) if stat_row is not None else _empty_audit_stats(horizon)
    )
    ev_ticker = db.get(Ticker, event.ticker_id)
    ev_market = (
        market_code(ev_ticker.exchange, ev_ticker.asset_class) if ev_ticker is not None else None
    )
    ev_strat = extract_strategy_id(
        event.detector_id, event.direction, event.sub_type, event.context
    )
    mr_row: SignalMarketRating | None = None
    if ev_market is not None:
        mr_row = db.get(
            SignalMarketRating,
            (
                event.detector_id,
                event.detector_version,
                ev_strat,
                event.direction,
                b_hash,
                horizon,
                ev_market,
            ),
        )
        if mr_row is None and b_hash != ALL_BUCKET_HASH:
            mr_row = db.get(
                SignalMarketRating,
                (
                    event.detector_id,
                    event.detector_version,
                    ev_strat,
                    event.direction,
                    ALL_BUCKET_HASH,
                    horizon,
                    ev_market,
                ),
            )
    stats_dict.update(rating_fields_dict(mr_row, rating_market=ev_market, horizon_bars=horizon))

    examples_stmt = (
        select(
            SignalEvent.id,
            Ticker.symbol,
            SignalEvent.signal_date,
            SignalEvent.entry_price,
            SignalOutcome.net_return_pct,
            SignalOutcome.exit_return_pct,
            SignalOutcome.status,
        )
        .join(Ticker, Ticker.id == SignalEvent.ticker_id)
        .join(SignalOutcome, SignalOutcome.event_id == SignalEvent.id)
        .outerjoin(Index, Index.id == Ticker.index_id)
        .where(
            SignalEvent.id != event.id,
            SignalEvent.detector_id == event.detector_id,
            SignalEvent.detector_version == event.detector_version,
            SignalOutcome.horizon_bars == horizon,
        )
        .order_by(SignalEvent.signal_date.desc(), SignalEvent.id.desc())
        .limit(limit)
    )
    if matched_keys:
        examples_stmt = examples_stmt.where(SignalEvent.bucket == matched_keys)
    if scope != SCOPE_ALL:
        examples_stmt = examples_stmt.where(Index.code == scope)

    example_rows = db.execute(examples_stmt).all()
    recent_examples = [
        {
            "event_id": int(r.id),
            "symbol": str(r.symbol),
            "signal_date": r.signal_date.isoformat(),
            "entry_price": float(r.entry_price),
            "net_return_pct": float(r.net_return_pct) if r.net_return_pct is not None else None,
            "exit_return_pct": float(r.exit_return_pct) if r.exit_return_pct is not None else None,
            "status": str(r.status),
        }
        for r in example_rows
    ]

    return {
        "event_id": event.id,
        "detector_id": event.detector_id,
        "detector_version": event.detector_version,
        "horizon": horizon,
        "scope": scope,
        "matched_keys": matched_keys,
        "stats": stats_dict,
        "recent_examples": recent_examples,
    }
