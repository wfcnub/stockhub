"""The committed OpenAPI snapshot matches the app, and every API route declares its response."""

import importlib.util
import json
from pathlib import Path

from fastapi.routing import APIRoute

from app.main import app

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "export_openapi.py"


def _load_exporter():
    spec = importlib.util.spec_from_file_location("export_openapi", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_openapi_snapshot_is_up_to_date() -> None:
    exporter = _load_exporter()
    committed = exporter.SNAPSHOT.read_text()
    assert committed == exporter.render(), (
        "backend/openapi.json is stale. Regenerate it with "
        "`uv run python scripts/export_openapi.py` and commit the result."
    )


def test_every_route_declares_a_response_model() -> None:
    missing = [
        f"{sorted(route.methods)} {route.path}"
        for route in app.routes
        if isinstance(route, APIRoute) and route.include_in_schema and route.response_model is None
    ]
    assert not missing, f"routes without response_model (see app/schemas): {missing}"


def test_every_route_is_in_the_snapshot_with_a_success_schema() -> None:
    spec = json.loads(_load_exporter().SNAPSHOT.read_text())
    for route in app.routes:
        if not isinstance(route, APIRoute) or not route.include_in_schema:
            continue
        for method in route.methods:
            ok = spec["paths"][route.path][method.lower()]["responses"]["200"]
            assert "$ref" in ok["content"]["application/json"]["schema"] or (
                "anyOf" in ok["content"]["application/json"]["schema"]
            ), f"{method} {route.path} has no typed 200 response"
