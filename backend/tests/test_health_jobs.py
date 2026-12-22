"""The jobs data-health check (#360): status files of the scheduled server jobs."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.config import settings
from app.health.checks import run_data_checks
from app.health.jobs import EXPECTED_JOBS, MAX_FILE_BYTES, read_jobs
from app.schemas.health import DataHealthResponse

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)


def _iso(hours: float) -> str:
    return (NOW + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _job(job: str = "sync-jci", **over) -> dict:
    return {
        "schema": 1,
        "job": job,
        "state": "ok",
        "started_at": _iso(-1.5),
        "ended_at": _iso(-1),
        "exit_code": 0,
        "signal": None,
        "last_ok_at": _iso(-1),
        "expected_by": _iso(23),
        "detail": "ok",
        **over,
    }


def _disk(**over) -> dict:
    return {
        "schema": 1,
        "job": "disk-check",
        "free_pct": 37.2,
        "free_bytes": 12345678901,
        "last_dump_bytes": 987654321,
        "level": "ok",
        "checked_at": _iso(-1),
        **over,
    }


def _write(folder: Path, data: dict) -> None:
    (folder / f"{data['job']}.json").write_text(json.dumps(data))


@pytest.fixture()
def folder(tmp_path: Path) -> Path:
    for job in EXPECTED_JOBS:
        _write(tmp_path, _disk() if job == "disk-check" else _job(job))
    return tmp_path


def _rows(folder: Path) -> dict[str, dict]:
    return {r["job"]: r for r in read_jobs(str(folder), NOW)}


def test_healthy_jobs(folder: Path) -> None:
    rows = read_jobs(str(folder), NOW)
    assert [r["job"] for r in rows] == ["backup", "data-jobs", "disk-check", "sync-jci", "sync-us"]
    assert {r["state"] for r in rows} == {"ok"}
    assert not any(r["missed"] for r in rows)
    assert rows[3] == {
        "job": "sync-jci",
        "state": "ok",
        "started_at": NOW - timedelta(hours=1.5),
        "ended_at": NOW - timedelta(hours=1),
        "last_ok_at": NOW - timedelta(hours=1),
        "missed": False,
    }
    assert rows[2]["ended_at"] == NOW - timedelta(hours=1)


@pytest.mark.parametrize("state", ["failed", "killed", "timeout", "skipped_low_disk"])
def test_bad_run_keeps_its_state_and_comes_first(folder: Path, state: str) -> None:
    _write(folder, _job("sync-us", state=state, last_ok_at=_iso(-25), detail=state))
    rows = read_jobs(str(folder), NOW)
    assert (rows[0]["job"], rows[0]["state"], rows[0]["missed"]) == ("sync-us", state, False)
    assert rows[0]["last_ok_at"] == NOW - timedelta(hours=25)


def test_missed_and_running(folder: Path) -> None:
    _write(folder, _job("backup", expected_by=_iso(-0.1)))
    running = {"state": "running", "ended_at": None, "exit_code": None}
    _write(folder, _job("sync-us", **running))
    _write(folder, _job("data-jobs", **running, last_ok_at=None, expected_by=_iso(-1)))
    rows = _rows(folder)
    assert (rows["backup"]["state"], rows["backup"]["missed"]) == ("ok", True)
    assert (rows["sync-us"]["state"], rows["sync-us"]["missed"]) == ("running", False)
    assert (rows["data-jobs"]["state"], rows["data-jobs"]["missed"]) == ("running", True)
    assert list(rows)[:2] == ["backup", "data-jobs"]


def test_low_disk_and_old_disk_check(folder: Path) -> None:
    for level in ("warn", "critical"):
        _write(folder, _disk(level=level))
        rows = read_jobs(str(folder), NOW)
        assert (rows[0]["job"], rows[0]["state"]) == ("disk-check", level)
    _write(folder, _disk(checked_at=_iso(-47)))
    assert _rows(folder)["disk-check"]["missed"] is False
    _write(folder, _disk(checked_at=_iso(-49)))
    assert _rows(folder)["disk-check"]["missed"] is True


def test_missing_files(folder: Path, tmp_path: Path) -> None:
    (folder / "sync-us.json").unlink()
    _write(folder, _job("restore-test"))  # optional: shown once it has a file
    _write(folder, _job("something-else"))  # not a known job: never shown
    rows = _rows(folder)
    assert rows["sync-us"]["state"] == "unknown"
    assert rows["restore-test"]["state"] == "ok"
    assert len(rows) == len(EXPECTED_JOBS) + 1
    gone = read_jobs(str(tmp_path / "gone"), NOW)
    assert [r["job"] for r in gone] == list(EXPECTED_JOBS)
    assert {r["state"] for r in gone} == {"unknown"}


UNKNOWN = {
    "job": "sync-jci",
    "state": "unknown",
    "started_at": None,
    "ended_at": None,
    "last_ok_at": None,
    "missed": False,
}


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"{",
        b"\xff\xfe\x00",
        b"null",
        b"[1]",
        b"[" * 10_000,
        b" " * MAX_FILE_BYTES + json.dumps(_job()).encode(),
        *(
            json.dumps(_job(**over)).encode()
            for over in (
                {"schema": 2},
                {"schema": True},
                {"schema": "1"},
                {"job": "backup"},
                {"state": "<script>alert(1)</script>"},
                {"state": "unknown"},
                {"state": None},
                {"state": ["ok"]},
                {"state": {"ok": 1}},
                {"ended_at": None},
                {"ended_at": 1766404800},
                {"ended_at": "yesterday"},
                {"ended_at": "2026-12-22T11:00:00"},
                {"ended_at": _iso(1)},
                {"started_at": "0001-01-01T00:00:00+14:00"},
                {"last_ok_at": _iso(24)},
                {"last_ok_at": []},
                {"expected_by": None},
                {"expected_by": "9999-12-31T23:59:59-14:00"},
                {"state": "running", "started_at": None},
            )
        ),
    ],
)
def test_bad_content_is_unknown(folder: Path, raw: bytes) -> None:
    (folder / "sync-jci.json").write_bytes(raw)
    rows = read_jobs(str(folder), NOW)
    assert rows[0] == UNKNOWN
    assert len(rows) == len(EXPECTED_JOBS)


@pytest.mark.parametrize("over", [{"level": "fine"}, {"level": None}, {"checked_at": None}])
def test_bad_disk_file_is_unknown(folder: Path, over: dict) -> None:
    _write(folder, _disk(**over))
    assert _rows(folder)["disk-check"]["state"] == "unknown"


@pytest.mark.parametrize("kind", ["symlink", "fifo", "folder"])
def test_only_regular_files_are_read(folder: Path, kind: str) -> None:
    path = folder / "sync-jci.json"
    target = folder / "elsewhere"
    path.rename(target)
    if kind == "symlink":
        path.symlink_to(target)
    elif kind == "fifo":
        os.mkfifo(path)
    else:
        path.mkdir()
    assert _rows(folder)["sync-jci"] == UNKNOWN


def test_check_in_the_report(
    migrated_url: str, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as db:
            assert "jobs" not in [c["id"] for c in run_data_checks(db, now=NOW)["checks"]]
            monkeypatch.setattr(settings, "JOB_STATUS_DIR", str(folder))
            healthy = run_data_checks(db, now=NOW)
            _write(folder, _job("backup", state="failed", exit_code=77, detail="secret text"))
            _write(folder, _disk(level="critical"))
            result = run_data_checks(db, now=NOW)
    finally:
        engine.dispose()
    assert healthy["status"] == "ok"
    assert healthy["checks"][-1]["status"] == "ok"
    body = DataHealthResponse.model_validate(result).model_dump(mode="json")
    assert body["status"] == "warn"
    assert all(c["jobs"] is None for c in body["checks"][:-1])
    check = body["checks"][-1]
    assert (check["id"], check["status"], check["count"]) == ("jobs", "warn", 2)
    assert (check["sample_tickers"], check["detail"]) == ([], None)
    assert [r["job"] for r in check["jobs"][:2]] == ["backup", "disk-check"]
    keys = {"job", "state", "started_at", "ended_at", "last_ok_at", "missed"}
    assert all(set(r) == keys for r in check["jobs"])
    for leaked in ("secret", "77", "12345678901", "37.2", str(folder)):
        assert leaked not in json.dumps(check)
