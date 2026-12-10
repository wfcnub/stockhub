"""Detector version comparison (#188): GET /signals/compare."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.main import app
from app.models import Index, SignalBucketStats
from app.routers.signals import _version_key
from app.signals.grader import ALL_BUCKET_HASH
from app.signals.stats import SCOPE_ALL

URL = "/api/v1/signals/compare"


@pytest.fixture
def db_session(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


@pytest.fixture
def client(db_session: Session) -> Iterator[TestClient]:
    def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)


def _stat(version: str, horizon: int, *, excess: float, win: float, n: int = 500, scope=SCOPE_ALL):
    return SignalBucketStats(
        detector_id="divergence",
        detector_version=version,
        bucket_hash=ALL_BUCKET_HASH,
        horizon_bars=horizon,
        scope=scope,
        bucket={},
        n=n,
        hits=int(n * win),
        misses=n - int(n * win),
        invalidated=5,
        pending=0,
        win_rate=win,
        expectancy_pct=0.2,
        ci_low=-0.1,
        ci_high=0.5,
        win_rate_ci_low=win - 0.05,
        win_rate_ci_high=win + 0.05,
        avg_mfe_pct=3.0,
        avg_mae_pct=-2.0,
        invalidation_rate=0.01,
        baseline_excess_pct=excess,
        baseline_excess_ci_low=excess - 0.3,
        baseline_excess_ci_high=excess + 0.3,
        low_sample=n < 30,
        computed_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
    )


def test_version_key_orders_numerically():
    assert sorted(["1.10.0", "1.2.0", "1.0.0", "1.1.0-rc"], key=_version_key) == [
        "1.0.0",
        "1.1.0-rc",
        "1.2.0",
        "1.10.0",
    ]


def test_compare_defaults_to_default_vs_newest(client: TestClient, db_session: Session):
    db_session.add_all(
        [
            _stat("1.0.0", 20, excess=0.4, win=0.52),
            _stat("1.1.0", 20, excess=1.0, win=0.55),
            _stat("1.1.0", 60, excess=0.8, win=0.6, n=12),
        ]
    )
    db_session.flush()
    r = client.get(URL, params={"detector_id": "divergence"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["version_a"], body["version_b"], body["default_version"]) == (
        "1.0.0",
        "1.1.0",
        "1.0.0",
    )
    assert body["versions"] == ["1.0.0", "1.1.0"]
    assert body["scope"] == SCOPE_ALL and body["computed_at"].startswith("2026-12-10")
    by_h = {h["horizon"]: h for h in body["horizons"]}
    assert sorted(by_h) == [5, 10, 20, 60]
    h20 = by_h[20]
    assert h20["a"]["n"] == 500 and h20["b"]["baseline_excess_ci_low"] == pytest.approx(0.7)
    assert h20["baseline_excess_diff_pct"] == pytest.approx(0.6)
    assert h20["win_rate_diff"] == pytest.approx(0.03)
    assert h20["b"]["edge_status"] == "edge"
    # only b has 60-bar stats: a is empty, no diff, low-sample flag passes through
    h60 = by_h[60]
    assert h60["a"]["n"] == 0 and h60["baseline_excess_diff_pct"] is None
    assert h60["b"]["low_sample"] is True
    assert by_h[5]["a"]["n"] == by_h[5]["b"]["n"] == 0


def test_compare_explicit_versions_and_scope(client: TestClient, db_session: Session):
    db_session.add(Index(code="JCI", name="Jakarta"))
    db_session.add_all(
        [
            _stat("1.0.0", 20, excess=0.4, win=0.5, scope="JCI"),
            _stat("1.1.0", 20, excess=0.1, win=0.5, scope="JCI"),
            _stat("1.1.0", 20, excess=9.0, win=0.9),  # ALL scope: must not leak into JCI
        ]
    )
    db_session.flush()
    r = client.get(
        URL,
        params={
            "detector_id": "divergence",
            "version_a": "1.1.0",
            "version_b": "1.0.0",
            "index_code": "jci",
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["scope"] == "JCI" and (body["version_a"], body["version_b"]) == ("1.1.0", "1.0.0")
    h20 = next(h for h in body["horizons"] if h["horizon"] == 20)
    assert h20["baseline_excess_diff_pct"] == pytest.approx(0.3)


@pytest.mark.parametrize(
    ("params", "status"),
    [
        ({"detector_id": "nope"}, 404),
        ({"detector_id": "divergence", "version_b": "9.9.9"}, 404),
        ({"detector_id": "divergence", "version_a": "1.0.0", "version_b": "1.0.0"}, 400),
        ({"detector_id": "triangle"}, 400),  # one version only
        ({"detector_id": "divergence", "index_code": "NOPE"}, 404),
    ],
)
def test_compare_errors(client: TestClient, params, status):
    assert client.get(URL, params=params).status_code == status
