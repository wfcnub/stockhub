import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import DEFAULT_VERSION, __version__, get_version
from app.main import app

client = TestClient(app)


def test_app_imports_with_project_version(monkeypatch: pytest.MonkeyPatch) -> None:
    pyproject = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())
    assert DEFAULT_VERSION == pyproject["project"]["version"]
    assert app.version == __version__
    monkeypatch.delenv("APP_VERSION", raising=False)
    assert get_version() == DEFAULT_VERSION


def test_root_reports_version(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_VERSION", raising=False)
    response = client.get("/")
    assert response.status_code == 200
    assert response.json() == {"message": "StockHub API", "version": DEFAULT_VERSION}


def test_root_reports_app_version_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_VERSION", "1.4.2")
    response = client.get("/")
    assert response.status_code == 200
    assert response.json() == {"message": "StockHub API", "version": "1.4.2"}

    monkeypatch.setenv("APP_VERSION", "  1.4.3  ")
    assert client.get("/").json() == {"message": "StockHub API", "version": "1.4.3"}

    monkeypatch.setenv("APP_VERSION", "   ")
    assert client.get("/").json() == {"message": "StockHub API", "version": DEFAULT_VERSION}


def test_app_version_env_sets_fastapi_version_on_import() -> None:
    backend_dir = Path(__file__).parents[1]
    env = {
        **os.environ,
        "APP_VERSION": "1.4.2",
        "DATABASE_URL": "postgresql+psycopg://u:p@127.0.0.1:1/db",
    }
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import json; "
                "from app import __version__; "
                "from app.main import app; "
                'print(json.dumps({"pkg": __version__, "app": app.version, '
                '"openapi": app.openapi()["info"]["version"]}))'
            ),
        ],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(proc.stdout) == {"pkg": "1.4.2", "app": "1.4.2", "openapi": "1.4.2"}


def test_health(monkeypatch) -> None:
    import app.main as main_module

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, statement):
            assert str(statement) == "SELECT 1"

    class _HealthyEngine:
        def connect(self):
            return _Conn()

    monkeypatch.setattr(main_module, "engine", _HealthyEngine())
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_available_types_is_not_shadowed_by_ticker_route() -> None:
    # Regression: "/indicators/{ticker_symbol}" used to capture this path.
    response = client.get("/api/v1/indicators/available-types")
    assert response.status_code == 200
    body = response.json()
    assert "indicator_types" in body
    assert {item["type"] for item in body["indicator_types"]} >= {
        "sma",
        "ema",
        "macd",
        "rsi",
        "vwap",
    }


def test_health_returns_503_when_database_is_down(monkeypatch) -> None:
    import app.main as main_module

    class _BrokenEngine:
        def connect(self):
            raise ConnectionError("db down")

    monkeypatch.setattr(main_module, "engine", _BrokenEngine())
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "unhealthy", "detail": "database unavailable"}
