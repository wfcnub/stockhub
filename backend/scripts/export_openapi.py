"""Print the FastAPI app's OpenAPI schema as stable JSON (sorted keys, 2-space indent).

    cd backend && uv run python scripts/export_openapi.py > openapi.json

Importing the app only needs a syntactically valid DATABASE_URL; no database connection is
made, so a placeholder is used when the variable is not set. Used by the frontend type
generation (`npm run types:gen` in frontend/) and by CI.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://x:x@localhost/x")

from app.main import app  # noqa: E402  (after the path and the placeholder URL are set)

print(json.dumps(app.openapi(), indent=2, sort_keys=True))
