"""Signed outbound webhook delivery with retries on later runs (#155).

``enqueue_new_alerts`` turns fresh, edge-gated signals into pending deliveries (one per
subscription and event). ``deliver_pending`` makes ONE attempt per pending delivery within a
total time budget, so the post-sync step never holds the heavy-job lock for long. A failed
attempt gets ``next_retry_at`` and is retried on the next run, up to the attempt limit, then
marked ``failed``. Secrets come from the environment variable named by ``secret_ref``; neither
the secret nor the signature is ever logged.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.alerts.security import sign_webhook
from app.alerts.service import AlertFilter, build_alerts, select_alerts
from app.alerts.ssrf import PostResult, UnsafeUrlError, VettedTarget, post_pinned, vet_url
from app.config import settings
from app.models import Index, SignalEvent, Ticker, WebhookDelivery, WebhookSubscription

logger = logging.getLogger(__name__)

# Only variables with this prefix can be named, so a subscription can never point at
# POSTGRES_PASSWORD or any other unrelated secret in the backend environment.
SECRET_REF_PATTERN = re.compile(r"STOCKHUB_WEBHOOK_[A-Z0-9_]{1,46}")
_BACKOFF_MINUTES = (5, 30, 120, 720)  # after attempt 1..4

Poster = Callable[[VettedTarget, bytes, dict[str, str]], PostResult]
Vetter = Callable[[str], VettedTarget]


def _json_default(value: Any) -> str:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(f"not serializable: {type(value)!r}")


def encode_payload(delivery_id: int, alert: dict[str, Any], *, now: datetime) -> bytes:
    body = {
        "type": "signal.created",
        "delivery_id": delivery_id,
        "sent_at": now.isoformat(),
        "alert": alert,
    }
    return json.dumps(body, default=_json_default, separators=(",", ":"), sort_keys=True).encode()


@dataclass(frozen=True)
class DeliverySummary:
    enqueued: int = 0
    attempted: int = 0
    delivered: int = 0
    failed_permanently: int = 0
    retry_scheduled: int = 0
    skipped_budget: int = 0


def enqueue_new_alerts(db: Session, *, batch: int = 200) -> int:
    """Queue deliveries for events newer than each active subscription's cursor."""
    queued = 0
    subs = db.execute(select(WebhookSubscription).where(WebhookSubscription.active)).scalars().all()
    for sub in subs:
        flt = AlertFilter.from_json(sub.filters or {})
        while True:
            alerts, cursor = select_alerts(db, after_id=sub.cursor_event_id, flt=flt, limit=batch)
            if cursor is None:
                break
            for alert in alerts:
                db.add(WebhookDelivery(subscription_id=sub.id, event_id=alert["event_id"]))
                queued += 1
            sub.cursor_event_id = cursor
            db.flush()
        db.commit()
    return queued


def _load_alert(db: Session, event_id: int) -> dict[str, Any] | None:
    row = db.execute(
        select(SignalEvent, Ticker, Index)
        .join(Ticker, Ticker.id == SignalEvent.ticker_id)
        .join(Index, Index.id == Ticker.index_id)
        .where(SignalEvent.id == event_id)
    ).first()
    if row is None:
        return None
    return build_alerts(db, [(row[0], row[1], row[2])])[0]


def _attempt(
    db: Session,
    delivery: WebhookDelivery,
    sub: WebhookSubscription,
    *,
    vetter: Vetter,
    poster: Poster,
    now: datetime,
) -> tuple[bool, int | None, str | None]:
    """One delivery attempt. Returns ``(ok, status_code, error)``; never raises."""
    if not SECRET_REF_PATTERN.fullmatch(sub.secret_ref):
        return False, None, "secret_ref is not an allowed variable name"
    secret = os.environ.get(sub.secret_ref)
    if not secret:
        return False, None, "secret env var is not set"
    alert = _load_alert(db, delivery.event_id)
    if alert is None:
        return False, None, "signal event no longer exists"
    try:
        target = vetter(sub.url)
    except UnsafeUrlError as exc:
        return False, None, f"unsafe url: {exc}"[:200]
    body = encode_payload(delivery.id, alert, now=now)
    timestamp = str(int(now.timestamp()))
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "StockHub-Webhook/1",
        "X-StockHub-Event-Id": str(delivery.event_id),
        "X-StockHub-Delivery-Id": str(delivery.id),
        "X-StockHub-Timestamp": timestamp,
        "X-StockHub-Signature": sign_webhook(secret, timestamp, body),
    }
    try:
        result = poster(target, body, headers)
    except Exception as exc:  # network, TLS, timeout: report the class only (no URL, no secrets)
        return False, None, type(exc).__name__
    if 200 <= result.status < 300:
        return True, result.status, None
    return False, result.status, f"http {result.status}"


def deliver_pending(
    db: Session,
    *,
    budget_seconds: float | None = None,
    limit: int = 500,
    vetter: Vetter | None = None,
    poster: Poster | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    clock: Callable[[], float] = time.monotonic,
) -> DeliverySummary:
    """One attempt per due pending delivery, stopping when the time budget is spent."""
    budget = settings.ALERT_DELIVERY_BUDGET_SECONDS if budget_seconds is None else budget_seconds
    timeout = settings.ALERT_DELIVERY_TIMEOUT_SECONDS
    vet = vetter or vet_url
    post = poster or (
        lambda target, body, headers: post_pinned(
            target,
            body,
            headers,
            timeout=timeout,
            max_response_bytes=settings.ALERT_MAX_RESPONSE_BYTES,
        )
    )
    started = clock()
    stamp = now()
    due = db.execute(
        select(WebhookDelivery, WebhookSubscription)
        .join(WebhookSubscription, WebhookSubscription.id == WebhookDelivery.subscription_id)
        .where(
            WebhookDelivery.status == "pending",
            WebhookSubscription.active,
            or_(WebhookDelivery.next_retry_at.is_(None), WebhookDelivery.next_retry_at <= stamp),
        )
        .order_by(WebhookDelivery.id)
        .limit(limit)
    ).all()
    attempted = delivered = failed = retry = skipped = 0
    for delivery, sub in due:
        if clock() - started >= budget:
            skipped += 1
            continue
        ok, code, error = _attempt(db, delivery, sub, vetter=vet, poster=post, now=now())
        attempted += 1
        delivery.attempts += 1
        delivery.last_status_code = code
        delivery.last_error = error
        if ok:
            delivery.status = "delivered"
            delivery.delivered_at = now()
            delivery.next_retry_at = None
            delivered += 1
        elif delivery.attempts >= settings.ALERT_DELIVERY_MAX_ATTEMPTS:
            delivery.status = "failed"
            delivery.next_retry_at = None
            failed += 1
        else:
            minutes = _BACKOFF_MINUTES[min(delivery.attempts, len(_BACKOFF_MINUTES)) - 1]
            delivery.next_retry_at = stamp + timedelta(minutes=minutes)
            retry += 1
        db.commit()
    return DeliverySummary(
        attempted=attempted,
        delivered=delivered,
        failed_permanently=failed,
        retry_scheduled=retry,
        skipped_budget=skipped,
    )


def run_post_sync_delivery(session_factory) -> DeliverySummary:
    """Post-sync step: enqueue fresh alerts, then one budgeted delivery pass."""
    with session_factory() as db:
        queued = enqueue_new_alerts(db)
        summary = deliver_pending(db)
    return DeliverySummary(**{**summary.__dict__, "enqueued": queued})
