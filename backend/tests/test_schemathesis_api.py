"""Schemathesis against the OpenAPI schema with a real PostgreSQL database (#41).

Every operation is called with generated inputs; each response must be a documented status,
match its schema and never be a 5xx. The seed gives detectors, charts and sync routes something to
return. Known findings are listed in KNOWN_FAILURES with their issue and are expected to fail
(strict: when one stops failing, remove it from the list).
"""

import uuid
from collections.abc import Iterator
from datetime import date, timedelta

import pytest
import schemathesis
from hypothesis import settings
from schemathesis.specs.openapi.checks import positive_data_acceptance
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.main import app
from app.models import DailyPrice, Index, KeyMetric, TechnicalIndicator, Ticker
from tests.conftest import alembic_config

schema = schemathesis.openapi.from_asgi("/openapi.json", app)


@pytest.fixture(scope="module")
def api_db(pg_server_url: URL) -> Iterator[str]:
    """One migrated and seeded scratch database for the whole module."""
    name = f"stockhub_schemathesis_{uuid.uuid4().hex[:10]}"
    admin = create_engine(pg_server_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    url = pg_server_url.set(database=name).render_as_string(hide_password=False)
    try:
        from alembic import command

        command.upgrade(alembic_config(url), "head")
        engine = create_engine(url)
        today = date.today()
        with Session(engine) as s:
            index = Index(code="JCI", name="Jakarta Composite Index", yfinance_suffix=".JK")
            s.add(index)
            s.flush()
            for symbol in ("BBCA", "TLKM"):
                ticker = Ticker(
                    symbol=symbol, name=f"{symbol} Tbk", sector="Financial Services",
                    index_id=index.id,
                )  # fmt: skip
                s.add(ticker)
                s.flush()
                s.add(KeyMetric(ticker_id=ticker.id, observation_date=today, market_cap=10**12))
                for i in range(40):
                    d = today - timedelta(days=39 - i)
                    base = 1000.0 + i
                    s.add(
                        DailyPrice(
                            ticker_id=ticker.id, date=d, open=base, high=base + 5, low=base - 5,
                            close=base + 1, volume=1000 + i, adj_close=base + 1,
                        )
                    )  # fmt: skip
                    s.add(
                        TechnicalIndicator(
                            ticker_id=ticker.id, date=d, indicator_type="rsi", window_period=14,
                            value=50.0 + i % 7,
                        )
                    )  # fmt: skip
                    s.add(
                        TechnicalIndicator(
                            ticker_id=ticker.id, date=d, indicator_type="macd_sma",
                            window_period=None, value=1.0, extra_data='{"signal": 0.5}',
                        )
                    )  # fmt: skip
            s.commit()
        engine.dispose()
        yield url
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture(scope="module", autouse=True)
def isolated_app(api_db: str) -> Iterator[None]:
    """Point the app at the scratch database and keep it away from the network and subprocesses."""
    import app.routers.sync as sync_router
    from app.services.data_sync import DataSyncService

    engine = create_engine(api_db)

    def override() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override
    import app.main as main_module

    mp = pytest.MonkeyPatch()
    mp.setattr(main_module, "engine", engine)  # /health pings the database
    mp.setattr(sync_router, "_spawn_sync_worker", lambda sync_id, start_date: None)
    mp.setattr(
        DataSyncService,
        "sync_index_ticker_list",
        lambda self, index: {
            "added": 0, "deactivated": 0, "reactivated": 0, "total_remote": 0,
            "total_db": 0, "source": "test",
        },
    )  # fmt: skip
    yield
    mp.undo()
    app.dependency_overrides.pop(get_db, None)
    engine.dispose()


# Many parameters are plain strings or integers in the schema and checked in the handler (a 400
# with a message), so a schema-valid value can be rejected. That is documented behaviour, not a
# finding; the other checks (no 5xx, documented status, content type, response schema) all run.
EXCLUDED_CHECKS = [positive_data_acceptance]

# Operations with a known finding, each pinned to its issue. They run in a strict xfail test, so
# fixing one makes the test XPASS and fails: delete its entry then and the fix is guarded.
KNOWN_FAILURES: dict[str, str] = {
    "POST /api/v1/indexes": "#54 code longer than 20 characters -> 500",
    "PATCH /api/v1/indexes/{index_id}": "#54 string fields longer than DB column -> 500",
    "POST /api/v1/sync/init-index": "#54 code longer than 20 characters -> 500",
}


def _is_known(ctx) -> bool:
    return ctx.operation.label in KNOWN_FAILURES


# Run known findings before the passing suite so DELETE /indexes/{index_id} (which runs
# hard_delete=true on the seeded index) does not mask #54 on PATCH /indexes/{index_id}.
@schema.include(func=_is_known).parametrize()
@settings(derandomize=True, deadline=None, max_examples=60)
@pytest.mark.xfail(strict=True, reason="known findings, see KNOWN_FAILURES")
def test_known_findings_still_fail(case: schemathesis.Case) -> None:
    case.call_and_validate(excluded_checks=EXCLUDED_CHECKS)


# derandomize: the same inputs on every run, so the known findings fail every time and a new one
# cannot flake in or out.
@schema.exclude(func=_is_known).parametrize()
@settings(derandomize=True, deadline=None, max_examples=60)
def test_api_matches_its_schema(case: schemathesis.Case) -> None:
    case.call_and_validate(excluded_checks=EXCLUDED_CHECKS)


def test_known_failures_name_real_operations() -> None:
    labels = {op.ok().label for op in schema.get_all_operations()}
    assert set(KNOWN_FAILURES) <= labels


def test_out_of_range_integers_and_nul_bytes_return_422() -> None:
    from fastapi.testclient import TestClient

    client = TestClient(app)
    huge = 9_223_372_036_854_775_808
    assert client.get(f"/api/v1/indexes/{huge}").status_code == 422
    assert client.patch(f"/api/v1/indexes/{huge}", json={"name": "x"}).status_code == 422
    assert client.delete(f"/api/v1/indexes/{huge}").status_code == 422
    assert client.get(f"/api/v1/tickers/?skip={huge}").status_code == 422
    assert client.get(f"/api/v1/tickers/?offset={huge}").status_code == 422
    assert client.get(f"/api/v1/screener?min_volume={huge}").status_code == 422
    assert client.post("/api/v1/sync/start", params={"index_code": "\x00"}).status_code == 422
    assert (
        client.post("/api/v1/sync/init-index", params={"code": "X", "name": "a\x00b"}).status_code
        == 422
    )
