"""The ``jobs`` data-health check (#360): results of the scheduled server jobs.

``deploy/bin/job-record`` writes one small JSON file per job into a folder that this process only
reads (``JOB_STATUS_DIR``). The files are untrusted input: a fixed list of names, regular files
only, a size limit, and any bad value makes the whole row ``unknown``. Only the job name, its
state, its times and ``missed`` leave this module; exit codes, sizes and texts do not.
"""

from __future__ import annotations

import json
import os
import stat
from datetime import datetime, timedelta, timezone
from typing import Any

EXPECTED_JOBS = ("backup", "data-jobs", "disk-check", "sync-jci", "sync-us")
# Shown once they have a file: their timers are optional or run rarely.
OPTIONAL_JOBS = ("deploy", "restore-test", "sync-hk", "sync-jp", "sync-my", "sync-sg")
DISK_JOB = "disk-check"
END_STATES = ("ok", "failed", "killed", "timeout", "skipped_low_disk")
DISK_LEVELS = ("ok", "warn", "critical")
HEALTHY_STATES = ("ok", "running")
MAX_FILE_BYTES = 16 * 1024
# The disk check runs with every recorded job, so at least daily.
DISK_MAX_AGE = timedelta(hours=48)
# Allowed clock difference before a time in the future counts as a bad value.
CLOCK_SLACK = timedelta(minutes=5)


def _load(path: str) -> dict[str, Any]:
    # O_NONBLOCK: a FIFO with this name must not hang the request.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("not a regular file")
        raw = f.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError("too large")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("not an object")
    return data


def _time(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("not a time")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("no time zone")
    return parsed.astimezone(timezone.utc)


def _past(value: Any, now: datetime) -> datetime:
    parsed = _time(value)
    if parsed > now + CLOCK_SLACK:
        raise ValueError("in the future")
    return parsed


def _past_or_none(value: Any, now: datetime) -> datetime | None:
    return None if value is None else _past(value, now)


def _row(
    job: str,
    state: str = "unknown",
    started_at: datetime | None = None,
    ended_at: datetime | None = None,
    last_ok_at: datetime | None = None,
    missed: bool = False,
) -> dict:
    return {
        "job": job,
        "state": state,
        "started_at": started_at,
        "ended_at": ended_at,
        "last_ok_at": last_ok_at,
        "missed": missed,
    }


def _parse(job: str, data: dict[str, Any], now: datetime) -> dict:
    if type(data.get("schema")) is not int or data["schema"] != 1 or data.get("job") != job:
        raise ValueError("wrong schema or job")
    if job == DISK_JOB:
        level = data.get("level")
        if level not in DISK_LEVELS:
            raise ValueError("unknown level")
        checked_at = _past(data.get("checked_at"), now)
        return _row(job, level, ended_at=checked_at, missed=now - checked_at > DISK_MAX_AGE)
    state = data.get("state")
    # Without a due time a stopped job could never show up as missed, so it is required.
    missed = now > _time(data.get("expected_by"))
    last_ok_at = _past_or_none(data.get("last_ok_at"), now)
    if state == "running":
        return _row(job, state, _past(data.get("started_at"), now), None, last_ok_at, missed)
    if state not in END_STATES:
        raise ValueError("unknown state")
    return _row(
        job,
        state,
        _past_or_none(data.get("started_at"), now),
        _past(data.get("ended_at"), now),
        last_ok_at,
        missed,
    )


def needs_attention(row: dict) -> bool:
    return row["missed"] or row["state"] not in HEALTHY_STATES


def read_jobs(folder: str, now: datetime) -> list[dict]:
    """One row per known job, rows that need attention first, then by name."""
    rows = []
    for job in sorted(EXPECTED_JOBS + OPTIONAL_JOBS):
        try:
            rows.append(_parse(job, _load(os.path.join(folder, f"{job}.json")), now))
        except FileNotFoundError:
            if job in EXPECTED_JOBS:
                rows.append(_row(job))
        except OSError, ValueError, TypeError, OverflowError, RecursionError:
            rows.append(_row(job))
    return sorted(rows, key=lambda r: not needs_attention(r))
