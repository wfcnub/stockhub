"""Shared fixtures.

Unit tests never open a DB connection: engines are lazy, so a syntactically valid PostgreSQL
URL pointing at a closed port is enough. Integration tests (marker `pg`) need a real
PostgreSQL 18 server given by TEST_DATABASE_URL; each test gets its own scratch database,
created and dropped around it, so a dev or CI database is never modified.

Local opt-in: with LOCAL_PG=1 (and no TEST_DATABASE_URL), the user-space server from
scripts/local-pg.sh is started for the session and stopped afterwards if this session
started it. Run `scripts/local-pg.sh setup` once first. Default stays skip.
"""

import os
import subprocess
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://stockhub:unused@127.0.0.1:1/stockhub_unit"
)

from hypothesis import HealthCheck, settings  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import URL, make_url  # noqa: E402
from sqlalchemy.exc import ProgrammingError  # noqa: E402

from app.config import _normalize_database_url  # noqa: E402

# Property tests: the default profile is derandomized (same examples on every run, so CI cannot
# flake) and small. HYPOTHESIS_PROFILE=explore runs a thousand random examples per test.
settings.register_profile(
    "stockhub",
    max_examples=40,
    derandomize=True,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.register_profile(
    "explore", max_examples=1000, deadline=None, suppress_health_check=[HealthCheck.too_slow]
)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "stockhub"))

BACKEND_DIR = Path(__file__).resolve().parents[1]
LOCAL_PG_SCRIPT = BACKEND_DIR / "scripts" / "local-pg.sh"
LOCAL_PG_DIR = Path(os.environ.get("LOCAL_PG_DIR", BACKEND_DIR / ".local-pg"))


def _local_pg(command: str) -> str:
    result = subprocess.run(
        [str(LOCAL_PG_SCRIPT), command], check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


@pytest.fixture(scope="session")
def pg_server_url() -> Iterator[URL]:
    """Server URL for integration tests: TEST_DATABASE_URL, else opt-in local-pg, else skip."""
    raw = os.environ.get("TEST_DATABASE_URL")
    if raw:
        yield make_url(_normalize_database_url(raw))
        return
    # REQUIRE_PG=1 (set by scripts/check.sh and CI) turns a missing database into a failure, so
    # the gate cannot pass with the integration tests silently skipped.
    unavailable = pytest.fail if os.environ.get("REQUIRE_PG") == "1" else pytest.skip
    if os.environ.get("LOCAL_PG") != "1":
        unavailable("TEST_DATABASE_URL not set: PostgreSQL integration tests unavailable")
    if not (LOCAL_PG_DIR / "data" / "PG_VERSION").exists():
        unavailable("LOCAL_PG=1 but no local server; run: scripts/local-pg.sh setup")
    started_here = _local_pg("status") != "running"
    _local_pg("start")
    try:
        yield make_url(_normalize_database_url(_local_pg("url")))
    finally:
        if started_here:
            _local_pg("stop")


@pytest.fixture
def scratch_db_url(pg_server_url: URL) -> Iterator[str]:
    server = pg_server_url
    name = f"stockhub_test_{uuid.uuid4().hex[:12]}"
    admin = create_engine(server, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
        yield server.set(database=name).render_as_string(hide_password=False)
    finally:
        # FORCE cannot terminate an autovacuum worker as a non-superuser test role
        # ("permission denied to terminate process"); it exits within moments, so retry.
        for attempt in range(10):
            try:
                with admin.connect() as conn:
                    conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
                break
            except ProgrammingError:
                if attempt == 9:
                    raise
                time.sleep(0.5)
        admin.dispose()


def alembic_config(url: str):
    from alembic.config import Config

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.attributes["url"] = url
    cfg.attributes["configure_logger"] = False
    return cfg


@pytest.fixture
def migrated_url(scratch_db_url: str) -> str:
    from alembic import command

    command.upgrade(alembic_config(scratch_db_url), "head")
    return scratch_db_url
