"""Authenticated, read-only signal alert API for agents (#155)."""

from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.alerts.security import (
    SCOPE_SIGNALS_READ,
    TokenBucketLimiter,
    key_lookup_prefix,
    verify_api_key,
)
from app.alerts.service import AlertFilter, select_alerts
from app.config import settings
from app.db.database import get_db
from app.models import ApiKey
from app.schemas.alerts import SignalAlertsResponse
from app.schemas.common import INT64_MAX, NoNulStr, errors

logger = logging.getLogger(__name__)
router = APIRouter(tags=["alerts"])

_limiter = TokenBucketLimiter(settings.ALERT_RATE_LIMIT_PER_MINUTE)
_LAST_USED_INTERVAL = timedelta(minutes=1)


def get_limiter() -> TokenBucketLimiter:
    return _limiter


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="Missing or invalid API key",
        headers={"WWW-Authenticate": "Bearer"},
    )


def require_signals_read(
    response: Response,
    authorization: Annotated[str | None, Header()] = None,
    db: Session = Depends(get_db),
    limiter: TokenBucketLimiter = Depends(get_limiter),
) -> ApiKey:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise _unauthorized()
    token = authorization[7:].strip()
    if not token or len(token) > 200:
        raise _unauthorized()
    key = db.execute(
        select(ApiKey).where(ApiKey.key_prefix == key_lookup_prefix(token))
    ).scalar_one_or_none()
    if key is None or key.revoked_at is not None or not verify_api_key(token, key.key_hash):
        raise _unauthorized()
    if SCOPE_SIGNALS_READ not in (key.scopes or []):
        raise HTTPException(status_code=403, detail="API key lacks the signals:read scope")
    wait = limiter.acquire(key.id)
    if wait > 0:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(max(1, math.ceil(wait)))},
        )
    now = datetime.now(timezone.utc)
    # At most one write per key per minute.
    updated = db.execute(
        update(ApiKey)
        .where(
            ApiKey.id == key.id,
            (ApiKey.last_used_at.is_(None)) | (ApiKey.last_used_at < now - _LAST_USED_INTERVAL),
        )
        .values(last_used_at=now)
    )
    if getattr(updated, "rowcount", 0):
        db.commit()
    return key


@router.get(
    "/alerts/signals",
    response_model=SignalAlertsResponse,
    responses=errors(401, 403, 429),
    summary="Audited signal alerts (agent API)",
)
def list_signal_alerts(
    _key: Annotated[ApiKey, Depends(require_signals_read)],
    db: Session = Depends(get_db),
    since: Annotated[int, Query(ge=0, le=INT64_MAX, description="Cursor: last event_id seen")] = 0,
    index_code: Annotated[NoNulStr | None, Query(max_length=20)] = None,
    detector_id: Annotated[NoNulStr | None, Query(max_length=64)] = None,
    edge_status: Annotated[
        Literal["edge", "no_edge", "unproven"] | None,
        Query(description="Only this edge status (overrides include_experimental)"),
    ] = None,
    include_experimental: Annotated[
        bool, Query(description="Also return `no_edge` signals")
    ] = False,
    include_backfill: Annotated[
        bool, Query(description="Also return signals older than the latest session - 1")
    ] = False,
    actionable_only: Annotated[
        bool,
        Query(description="Only return actionable (20-bar edge + profitable) signals (#351)"),
    ] = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> SignalAlertsResponse:
    flt = AlertFilter(
        index_codes=frozenset({index_code}) if index_code else None,
        detector_ids=frozenset({detector_id}) if detector_id else None,
        edge_statuses=frozenset({edge_status}) if edge_status else None,
        include_experimental=include_experimental,
        include_backfill=include_backfill,
        actionable_only=actionable_only,
    )
    items, cursor = select_alerts(db, after_id=since, flt=flt, limit=limit)
    return SignalAlertsResponse(items=items, next_cursor=cursor)
