"""Integration tests: alert read API, edge/backfill gates, and webhook delivery (#155)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from app.alerts import delivery
from app.alerts.delivery import deliver_pending, enqueue_new_alerts
from app.alerts.security import TokenBucketLimiter, generate_api_key, sign_webhook
from app.alerts.ssrf import PostResult, UnsafeUrlError, VettedTarget
from app.db.database import get_db
from app.main import app
from app.models import (
    ApiKey,
    DailyPrice,
    Index,
    SignalEvent,
    Ticker,
    WebhookDelivery,
    WebhookSubscription,
)
from app.routers import alerts as alerts_router

TODAY = date(2026, 12, 10)  # latest session; "yesterday" is the previous session


@pytest.fixture()
def db_session(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


@pytest.fixture()
def client(db_session: Session) -> Iterator[TestClient]:
    def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    app.dependency_overrides[alerts_router.get_limiter] = lambda: TokenBucketLimiter(1000)
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


@pytest.fixture()
def api_key(db_session: Session) -> str:
    key, prefix, digest = generate_api_key()
    db_session.add(ApiKey(name="agent", key_prefix=prefix, key_hash=digest))
    db_session.commit()
    return key


def _auth(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


@pytest.fixture()
def market(db_session: Session) -> Ticker:
    index = Index(code="JCI", name="Jakarta")
    db_session.add(index)
    db_session.flush()
    ticker = Ticker(symbol="BBCA", index_id=index.id)
    db_session.add(ticker)
    db_session.flush()
    for offset in range(0, 10):
        day = TODAY - timedelta(days=offset)
        if day.weekday() < 5:
            db_session.add(
                DailyPrice(ticker_id=ticker.id, date=day, open=1, high=1, low=1, close=1, volume=1)
            )
    db_session.commit()
    return ticker


def _event(ticker: Ticker, day: date, sub_type: str = "regular", **kw) -> SignalEvent:
    return SignalEvent(
        ticker_id=ticker.id,
        detector_id="divergence",
        detector_version="1.0.0",
        params_hash="p",
        dedup_key=f"{day}-{sub_type}-{kw.pop('key', '')}",
        signal_date=day,
        direction="bullish",
        sub_type=sub_type,
        entry_price=100.0,
        invalidation_level=95.0,
        target_level=110.0,
        geometry={},
        context={},
        bucket={},
        **kw,
    )


def test_requires_valid_key(client: TestClient, api_key: str, db_session: Session) -> None:
    assert client.get("/api/v1/alerts/signals").status_code == 401
    r = client.get("/api/v1/alerts/signals", headers=_auth("shk_wrong"))
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"
    assert client.get("/api/v1/alerts/signals", headers=_auth(api_key)).status_code == 200
    db_session.execute(update(ApiKey).values(revoked_at=datetime.now(timezone.utc)))
    db_session.commit()
    assert client.get("/api/v1/alerts/signals", headers=_auth(api_key)).status_code == 401


def test_scope_enforced(client: TestClient, api_key: str, db_session: Session) -> None:
    db_session.execute(update(ApiKey).values(scopes=["other"]))
    db_session.commit()
    assert client.get("/api/v1/alerts/signals", headers=_auth(api_key)).status_code == 403


def test_rate_limit_returns_429_with_retry_after(client: TestClient, api_key: str) -> None:
    _tight = TokenBucketLimiter(2)
    app.dependency_overrides[alerts_router.get_limiter] = lambda: _tight
    assert client.get("/api/v1/alerts/signals", headers=_auth(api_key)).status_code == 200
    assert client.get("/api/v1/alerts/signals", headers=_auth(api_key)).status_code == 200
    r = client.get("/api/v1/alerts/signals", headers=_auth(api_key))
    assert r.status_code == 429
    assert int(r.headers["retry-after"]) >= 1


def test_last_used_at_written_at_most_once_a_minute(
    client: TestClient, api_key: str, db_session: Session
) -> None:
    client.get("/api/v1/alerts/signals", headers=_auth(api_key))
    first = db_session.execute(select(ApiKey.last_used_at)).scalar_one()
    assert first is not None
    client.get("/api/v1/alerts/signals", headers=_auth(api_key))
    db_session.expire_all()
    assert db_session.execute(select(ApiKey.last_used_at)).scalar_one() == first


def test_backfill_guard_and_cursor(
    client: TestClient, api_key: str, market: Ticker, db_session: Session
) -> None:
    old = _event(market, TODAY - timedelta(days=30), key="old")
    fresh = _event(market, TODAY, key="fresh")
    prev = _event(market, TODAY - timedelta(days=1), "other", key="prev")
    db_session.add_all([old, fresh, prev])
    db_session.commit()

    body = client.get("/api/v1/alerts/signals", headers=_auth(api_key)).json()
    assert [i["event_id"] for i in body["items"]] == [fresh.id, prev.id]
    assert body["next_cursor"] == prev.id
    assert body["items"][0]["symbol"] == "BBCA" and body["items"][0]["edge_status"] == "unproven"

    again = client.get(
        "/api/v1/alerts/signals", params={"since": prev.id}, headers=_auth(api_key)
    ).json()
    assert again == {"items": [], "next_cursor": None}

    allr = client.get(
        "/api/v1/alerts/signals",
        params={"include_backfill": "true"},
        headers=_auth(api_key),
    ).json()
    assert [i["event_id"] for i in allr["items"]] == [old.id, fresh.id, prev.id]


def test_no_edge_excluded_by_default(
    client: TestClient, api_key: str, market: Ticker, db_session: Session, monkeypatch
) -> None:
    keep = _event(market, TODAY, "keep", key="k")
    lose = _event(market, TODAY, "lose", key="l")
    db_session.add_all([keep, lose])
    db_session.commit()
    from app.alerts import service

    statuses = {"keep": "unproven", "lose": "no_edge"}
    real_audit = service._audit_by_event

    def fake_audit(db, rows):
        out = real_audit(db, rows)
        for event, _t, _i in rows:
            out[event.id]["edge_status"] = statuses[event.sub_type]
        return out

    # Edge columns arrive with #186; force statuses through the audit map until then.
    monkeypatch.setattr(service, "_audit_by_event", fake_audit)

    default = client.get("/api/v1/alerts/signals", headers=_auth(api_key)).json()
    assert [i["sub_type"] for i in default["items"]] == ["keep"]
    assert default["next_cursor"] == lose.id  # the cursor still moves past filtered rows
    exp = client.get(
        "/api/v1/alerts/signals",
        params={"include_experimental": "true"},
        headers=_auth(api_key),
    ).json()
    assert {i["sub_type"] for i in exp["items"]} == {"keep", "lose"}
    only = client.get(
        "/api/v1/alerts/signals", params={"edge_status": "no_edge"}, headers=_auth(api_key)
    ).json()
    assert [i["sub_type"] for i in only["items"]] == ["lose"]


def _subscription(db: Session, cursor: int = 0, **filters) -> WebhookSubscription:
    sub = WebhookSubscription(
        name="hook",
        url="https://hook.example.com/in",
        secret_ref="STOCKHUB_WEBHOOK_TEST",
        filters=filters,
        cursor_event_id=cursor,
    )
    db.add(sub)
    db.commit()
    return sub


def _vet(url: str) -> VettedTarget:
    return VettedTarget(host="hook.example.com", port=443, path="/in", ip="93.184.216.34")


def test_enqueue_skips_backfill_and_history(db_session: Session, market: Ticker) -> None:
    old = _event(market, TODAY - timedelta(days=60), key="old")
    fresh = _event(market, TODAY, key="fresh")
    db_session.add_all([old, fresh])
    db_session.commit()
    sub = _subscription(db_session)
    assert enqueue_new_alerts(db_session) == 1
    rows = db_session.execute(select(WebhookDelivery)).scalars().all()
    assert [r.event_id for r in rows] == [fresh.id]
    assert sub.cursor_event_id == fresh.id
    assert enqueue_new_alerts(db_session) == 0  # idempotent


def test_delivery_signs_and_marks_delivered(
    db_session: Session, market: Ticker, monkeypatch
) -> None:
    monkeypatch.setenv("STOCKHUB_WEBHOOK_TEST", "topsecret")
    ev = _event(market, TODAY, key="x")
    db_session.add(ev)
    db_session.commit()
    _subscription(db_session)
    enqueue_new_alerts(db_session)
    seen: dict = {}

    def poster(target, body, headers):
        seen.update(target=target, body=body, headers=headers)
        return PostResult(status=204, body=b"")

    summary = deliver_pending(db_session, vetter=_vet, poster=poster)
    assert (summary.attempted, summary.delivered) == (1, 1)
    h = seen["headers"]
    assert h["X-StockHub-Signature"] == sign_webhook(
        "topsecret", h["X-StockHub-Timestamp"], seen["body"]
    )
    assert seen["target"].ip == "93.184.216.34"
    payload = json.loads(seen["body"])
    assert payload["type"] == "signal.created"
    assert payload["alert"]["event_id"] == ev.id and payload["alert"]["symbol"] == "BBCA"
    assert "topsecret" not in seen["body"].decode()
    d = db_session.execute(select(WebhookDelivery)).scalar_one()
    assert d.status == "delivered" and d.attempts == 1 and d.delivered_at is not None


def test_failure_retries_next_run_then_fails(
    db_session: Session, market: Ticker, monkeypatch
) -> None:
    monkeypatch.setenv("STOCKHUB_WEBHOOK_TEST", "topsecret")
    db_session.add(_event(market, TODAY, key="x"))
    db_session.commit()
    _subscription(db_session)
    enqueue_new_alerts(db_session)
    calls: list[int] = []

    def poster(target, body, headers):
        calls.append(1)
        return PostResult(status=503, body=b"")

    now = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
    s1 = deliver_pending(db_session, vetter=_vet, poster=poster, now=lambda: now)
    assert s1.retry_scheduled == 1
    d = db_session.execute(select(WebhookDelivery)).scalar_one()
    assert d.status == "pending" and d.next_retry_at > now and d.last_status_code == 503
    # Not yet due: no attempt in the same run window.
    assert deliver_pending(db_session, vetter=_vet, poster=poster, now=lambda: now).attempted == 0
    for step in range(2, 6):
        now += timedelta(days=1)
        deliver_pending(db_session, vetter=_vet, poster=poster, now=lambda: now)
    db_session.refresh(d)
    assert d.status == "failed" and d.attempts == 5 and len(calls) == 5


def test_unsafe_url_and_missing_secret_are_failed_attempts(
    db_session: Session, market: Ticker, monkeypatch
) -> None:
    db_session.add(_event(market, TODAY, key="x"))
    db_session.commit()
    _subscription(db_session)
    enqueue_new_alerts(db_session)

    def poster(*_a):  # pragma: no cover - must not be reached
        raise AssertionError("must not post")

    deliver_pending(db_session, vetter=_vet, poster=poster)
    d = db_session.execute(select(WebhookDelivery)).scalar_one()
    assert d.last_error == "secret env var is not set" and d.attempts == 1

    monkeypatch.setenv("STOCKHUB_WEBHOOK_TEST", "s")

    def bad(url):
        raise UnsafeUrlError("host resolves to a non-public address")

    d.next_retry_at = None
    db_session.commit()
    deliver_pending(db_session, vetter=bad, poster=poster)
    db_session.refresh(d)
    assert d.last_error.startswith("unsafe url") and d.attempts == 2


def test_budget_limits_attempts(db_session: Session, market: Ticker, monkeypatch) -> None:
    monkeypatch.setenv("STOCKHUB_WEBHOOK_TEST", "s")
    db_session.add_all([_event(market, TODAY, key=str(i), sub_type=f"t{i}") for i in range(3)])
    db_session.commit()
    _subscription(db_session)
    enqueue_new_alerts(db_session)
    ticks = iter([0.0, 0.0, 100.0, 100.0, 100.0, 100.0])
    s = deliver_pending(
        db_session,
        budget_seconds=60,
        vetter=_vet,
        poster=lambda *_a: PostResult(200, b""),
        clock=lambda: next(ticks),
    )
    assert (s.attempted, s.skipped_budget) == (1, 2)


def test_delivery_module_does_not_log_secrets() -> None:
    import inspect

    src = inspect.getsource(delivery)
    assert "logger" in src and "secret}" not in src


def test_secret_ref_restricted_to_webhook_prefix(
    db_session: Session, market: Ticker, monkeypatch
) -> None:
    from app.alerts.delivery import SECRET_REF_PATTERN

    for good in ("STOCKHUB_WEBHOOK_X", "STOCKHUB_WEBHOOK_OPENBOT_1"):
        assert SECRET_REF_PATTERN.fullmatch(good)
    for bad in (
        "POSTGRES_PASSWORD",
        "STOCKHUB_WEBHOOK_",
        "STOCKHUB_WEBHOOK_x",
        "STOCKHUB_WEBHOOK_A\n",
        "STOCKHUB_WEBHOOK_" + "A" * 47,
    ):
        assert not SECRET_REF_PATTERN.fullmatch(bad)

    # A row that bypassed the CLI is still refused at delivery time and never reads the env var.
    monkeypatch.setenv("POSTGRES_PASSWORD", "dbpass")
    db_session.add(_event(market, TODAY, key="x"))
    db_session.commit()
    sub = _subscription(db_session)
    sub.secret_ref = "POSTGRES_PASSWORD"
    db_session.commit()
    enqueue_new_alerts(db_session)

    def poster(*_a):  # pragma: no cover - must not be reached
        raise AssertionError("must not post")

    deliver_pending(db_session, vetter=_vet, poster=poster)
    d = db_session.execute(select(WebhookDelivery)).scalar_one()
    assert d.last_error == "secret_ref is not an allowed variable name"
