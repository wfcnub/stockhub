"""Write or check the committed OpenAPI snapshot (backend/openapi.json).

    uv run python scripts/export_openapi.py          # regenerate the file
    uv run python scripts/export_openapi.py --check  # exit 1 if the file is out of date

The snapshot is the machine-readable API contract: the frontend generates its types from it
(#43) and Schemathesis reads it (#41). Regenerate it in the same PR as any route or model change.
"""

import argparse
import json
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
SNAPSHOT = BACKEND_DIR / "openapi.json"

# Importing the app builds engines lazily; no database is contacted.
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://stockhub:unused@127.0.0.1:1/stockhub")
# Keep the committed snapshot deterministic even if APP_VERSION is exported in the shell.
os.environ.pop("APP_VERSION", None)
sys.path.insert(0, str(BACKEND_DIR))


def render() -> str:
    from app.main import app

    return json.dumps(app.openapi(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail if openapi.json is stale")
    args = parser.parse_args()
    current = render()
    if args.check:
        if not SNAPSHOT.exists() or SNAPSHOT.read_text() != current:
            print(
                "backend/openapi.json is out of date: run scripts/export_openapi.py",
                file=sys.stderr,
            )
            return 1
        print("backend/openapi.json is up to date")
        return 0
    SNAPSHOT.write_text(current)
    print(f"wrote {SNAPSHOT.relative_to(BACKEND_DIR.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
