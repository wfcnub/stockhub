"""FRED observations through the public CSV endpoint (#143). No API key needed.

``https://fred.stlouisfed.org/graph/fredgraph.csv?id=<SERIES>&cosd=<start>`` returns
``observation_date,<SERIES>`` rows; holidays come back as an empty value (older files use ".").
"""

from __future__ import annotations

import csv
import io
import math
from datetime import date
from typing import Optional

from curl_cffi import requests

FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"


def parse_fred_csv(text: str, series_id: str) -> list[tuple[date, float]]:
    """``[(date, value)]`` from a fredgraph CSV; missing values are skipped."""
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if not header or len(header) < 2 or header[1].strip().upper() != series_id.upper():
        raise ValueError(f"unexpected FRED CSV header for {series_id}: {header!r}")
    out: list[tuple[date, float]] = []
    for row in reader:
        if len(row) < 2:
            continue
        raw = row[1].strip()
        if raw in ("", "."):
            continue
        value = float(raw)
        if math.isfinite(value):
            out.append((date.fromisoformat(row[0].strip()), value))
    return out


def fetch_fred_series(
    series_id: str, start: Optional[str] = None, *, timeout: int = 30
) -> list[tuple[date, float]]:
    params = {"id": series_id}
    if start:
        params["cosd"] = start
    # FRED resets plain HTTP/2 clients; a browser fingerprint is answered (checked 2026-12-10).
    resp = requests.get(FRED_CSV_URL, params=params, impersonate="chrome", timeout=timeout)
    if resp.status_code == 404:
        raise LookupError(f"FRED series {series_id} not found")
    resp.raise_for_status()
    return parse_fred_csv(resp.text, series_id)
