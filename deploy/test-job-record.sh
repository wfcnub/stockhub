#!/usr/bin/env bash
# No-Docker tests for deploy/bin/job-record (#360): status files, failed / killed / timed-out jobs,
# low disk, carried-over last_ok_at and expected_by, the schedule table against the timer files,
# and the unit wiring (ExecStart through the wrapper, ExecStopPost backstop).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEPLOY_DIR="$ROOT/deploy"
JR="$DEPLOY_DIR/bin/job-record"

command -v systemd-analyze >/dev/null 2>&1 || { echo "ERROR: systemd-analyze is required" >&2; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "ERROR: python3 is required" >&2; exit 1; }

fail() { echo "ERROR: $*" >&2; exit 1; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
export STOCKHUB_JOBS_DIR="$WORK/jobs"
export BACKUP_DIR="$WORK/backups"
mkdir -p "$BACKUP_DIR"

# field FILE KEY -> value of a key, through a real JSON parser (null prints as "null")
field() {
  python3 - "$1" "$2" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
v = d.get(sys.argv[2])
print("null" if v is None else v)
PY
}

echo "== job-record: ok run writes a valid file (and the running file first)"
JOB_RECORD_NOW=2026-12-23T10:40:00Z bash "$JR" run sync-jci -- true >/dev/null
f="$STOCKHUB_JOBS_DIR/sync-jci.json"
[[ "$(field "$f" state)" == ok ]] || fail "state not ok"
[[ "$(field "$f" exit_code)" == 0 ]] || fail "exit_code not 0"
[[ "$(field "$f" schema)" == 1 ]] || fail "schema not 1"
[[ "$(field "$f" last_ok_at)" == 2026-12-23T10:40:00Z ]] || fail "last_ok_at not set on ok"
# Wed 23 Dec run: next due Thu 24 Dec 17:30 WIB = 10:30Z, plus 3 h grace
[[ "$(field "$f" expected_by)" == 2026-12-24T13:30:00Z ]] || fail "expected_by wrong: $(field "$f" expected_by)"
[[ "$(stat -c %a "$f")" == 644 ]] || fail "status file must be 0644"
if compgen -G "$STOCKHUB_JOBS_DIR/.tmp.*" >/dev/null; then fail "temp file left behind"; fi

echo "== job-record: a run that is still going shows state=running and keeps the old due time"
bash "$JR" run sync-jci -- bash -c 'sleep 2' >/dev/null &
rpid=$!
sleep 0.7
[[ "$(field "$f" state)" == running ]] || fail "no running state while the job runs"
[[ "$(field "$f" ended_at)" == null ]] || fail "ended_at must be null while running"
[[ "$(field "$f" last_ok_at)" == 2026-12-23T10:40:00Z ]] || fail "last_ok_at lost while running"
wait "$rpid"

echo "== job-record: failing job keeps last_ok_at and expected_by (never clears missed), exit code is passed on"
JOB_RECORD_NOW=2026-12-24T10:50:00Z bash "$JR" run sync-jci -- true >/dev/null
ok_expected="$(field "$f" expected_by)"
rc=0; JOB_RECORD_NOW=2026-12-25T11:00:00Z bash "$JR" run sync-jci -- bash -c 'exit 7' >/dev/null || rc=$?
[[ "$rc" == 7 ]] || fail "wrapper changed the job exit code ($rc)"
[[ "$(field "$f" state)" == failed ]] || fail "state not failed"
[[ "$(field "$f" exit_code)" == 7 ]] || fail "exit_code not 7"
[[ "$(field "$f" last_ok_at)" == 2026-12-24T10:50:00Z ]] || fail "failed run cleared last_ok_at"
[[ "$(field "$f" expected_by)" == "$ok_expected" ]] || fail "failed run moved expected_by"

echo "== job-record: killed job (SIGTERM to the wrapper)"
bash "$JR" run sync-hk -- sleep 30 >/dev/null &
kpid=$!
sleep 0.7
kill -TERM "$kpid"
rc=0; wait "$kpid" || rc=$?
[[ "$rc" -gt 128 ]] || fail "killed run should exit above 128, got $rc"
k="$STOCKHUB_JOBS_DIR/sync-hk.json"
[[ "$(field "$k" state)" == killed ]] || fail "state not killed: $(field "$k" state)"
[[ "$(field "$k" signal)" == SIGTERM ]] || fail "signal not recorded"

echo "== job-record finish: timeout, SIGKILL of the wrapper, start that never ran, no overwrite of an ok run"
SERVICE_RESULT="timeout" bash "$JR" finish sync-hk >/dev/null
[[ "$(field "$k" state)" == timeout ]] || fail "ExecStopPost did not record timeout"
bash "$JR" run sync-sg -- sleep 30 >/dev/null &
spid=$!
sleep 0.7
orphan="$(pgrep -P "$spid" || true)" # the job itself; it outlives a SIGKILL of the wrapper
kill -KILL "$spid"; wait "$spid" 2>/dev/null || true
[[ -n "$orphan" ]] || fail "SIGKILL test setup: the job was not running"
kill "$orphan" 2>/dev/null || true # only our own child, never a pattern match
[[ "$(field "$STOCKHUB_JOBS_DIR/sync-sg.json" state)" == running ]] || fail "SIGKILL test setup: expected a stale running file"
SERVICE_RESULT=signal EXIT_CODE=killed EXIT_STATUS=KILL bash "$JR" finish sync-sg >/dev/null
[[ "$(field "$STOCKHUB_JOBS_DIR/sync-sg.json" state)" == killed ]] || fail "ExecStopPost did not record killed"
[[ "$(field "$STOCKHUB_JOBS_DIR/sync-sg.json" signal)" == SIGKILL ]] || fail "SIGKILL not recorded"
SERVICE_RESULT=exit-code EXIT_CODE=exited EXIT_STATUS=203 bash "$JR" finish sync-my >/dev/null
[[ "$(field "$STOCKHUB_JOBS_DIR/sync-my.json" state)" == failed ]] || fail "a start that never ran must be failed"
before="$(cat "$STOCKHUB_JOBS_DIR/sync-jci.json")"
JOB_RECORD_NOW=2026-12-26T10:40:00Z bash "$JR" run sync-jci -- true >/dev/null
SERVICE_RESULT=success EXIT_CODE=exited EXIT_STATUS=0 bash "$JR" finish sync-jci >/dev/null
[[ "$(field "$f" state)" == ok ]] || fail "finish overwrote a good ok run"
[[ "$before" != "$(cat "$f")" ]] || fail "test setup: second ok run did not change the file"

echo "== job-record: low disk skips a heavy job, exit 0, command not started, nothing deleted"
echo keep > "$BACKUP_DIR/daily-2026-12-22.dump"
rc=0; out="$(JOB_RECORD_DISK_FAKE="8.0 4000000000" bash "$JR" run --heavy data-jobs -- bash -c 'echo STARTED' 2>&1)" || rc=$?
[[ "$rc" == 0 ]] || fail "skipped_low_disk must exit 0, got $rc"
grep -q STARTED <<<"$out" && fail "heavy job ran on a critical disk"
d="$STOCKHUB_JOBS_DIR/data-jobs.json"
[[ "$(field "$d" state)" == skipped_low_disk ]] || fail "state not skipped_low_disk"
[[ "$(field "$d" detail)" == skipped_low_disk ]] || fail "detail not skipped_low_disk"
[[ -f "$BACKUP_DIR/daily-2026-12-22.dump" ]] || fail "a backup was deleted"
[[ "$(field "$STOCKHUB_JOBS_DIR/disk-check.json" level)" == critical ]] || fail "disk-check level not critical"
echo "== job-record: free space below 2x the last dump is critical, 15 % free is warn, 40 % is ok, backup still runs"
head -c 3000 /dev/zero > "$BACKUP_DIR/daily-2026-12-23.dump"
touch -d '1 minute ago' "$BACKUP_DIR/daily-2026-12-22.dump"
lvl="$(JOB_RECORD_DISK_FAKE="40.0 5000" bash "$JR" disk-check)"
[[ "$lvl" == critical ]] || fail "free < 2x last dump should be critical, got $lvl"
[[ "$(field "$STOCKHUB_JOBS_DIR/disk-check.json" last_dump_bytes)" == 3000 ]] || fail "last_dump_bytes wrong"
[[ "$(JOB_RECORD_DISK_FAKE="15.0 50000000000" bash "$JR" disk-check)" == warn ]] || fail "15 % should be warn"
[[ "$(JOB_RECORD_DISK_FAKE="40.0 50000000000" bash "$JR" disk-check)" == ok ]] || fail "40 % should be ok"
JOB_RECORD_DISK_FAKE="8.0 4000000000" bash "$JR" run backup -- true >/dev/null
[[ "$(field "$STOCKHUB_JOBS_DIR/backup.json" state)" == ok ]] || fail "the backup (not --heavy) must still run on low disk"

echo "== job-record: a status directory that cannot be written never stops the job or changes its result"
touch "$WORK/not-a-dir"
rc=0; out="$(STOCKHUB_JOBS_DIR="$WORK/not-a-dir/jobs" bash "$JR" run --heavy sync-jci -- bash -c 'echo STARTED; exit 3' 2>/dev/null)" || rc=$?
[[ "$rc" == 3 ]] || fail "recording failure changed the exit code ($rc)"
grep -q STARTED <<<"$out" || fail "recording failure stopped the job"

echo "== job-record: files hold no paths, host names or log lines"
python3 - "$STOCKHUB_JOBS_DIR" <<'PY'
import glob, json, re, sys
states = {"running", "ok", "failed", "killed", "timeout", "skipped_low_disk"}
for p in glob.glob(sys.argv[1] + "/*.json"):
    raw = open(p).read()
    d = json.loads(raw)
    assert "/" not in raw, f"slash in {p}"
    if d["job"] == "disk-check":
        assert d["level"] in {"ok", "warn", "critical"}
        continue
    assert d["state"] in states and d["detail"] == d["state"], p
    assert set(d) == {"schema", "job", "state", "started_at", "ended_at", "exit_code", "signal",
                      "last_ok_at", "expected_by", "detail"}, (p, sorted(d))
    for k in ("started_at", "ended_at", "last_ok_at", "expected_by"):
        assert d[k] is None or re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", d[k]), (p, k)
PY

echo "== job-record: expected_by for weekday-only, monthly and New York jobs"
fresh() { rm -rf "$STOCKHUB_JOBS_DIR"; }
fresh
# Friday 25 Dec 10:40Z -> next weekday run is Monday 28 Dec 17:30 WIB (10:30Z) + 3 h
JOB_RECORD_NOW=2026-12-25T10:40:00Z bash "$JR" run sync-jci -- true >/dev/null
[[ "$(field "$STOCKHUB_JOBS_DIR/sync-jci.json" expected_by)" == 2026-12-28T13:30:00Z ]] || fail "weekday-only skip of the weekend is wrong"
# Sunday 27 Dec run of the US job: next is Mon 28 Dec 17:30 New York (EST, 22:30Z) + 3 h
JOB_RECORD_NOW=2026-12-27T10:40:00Z bash "$JR" run sync-us -- true >/dev/null
[[ "$(field "$STOCKHUB_JOBS_DIR/sync-us.json" expected_by)" == 2026-12-29T01:30:00Z ]] || fail "New York time zone handling is wrong"
# US job in summer time (EDT): Mon 15 Jun 2026 run -> Tue 16 Jun 17:30 EDT = 21:30Z, +3 h
JOB_RECORD_NOW=2026-06-15T22:00:00Z bash "$JR" run sync-us -- true >/dev/null
[[ "$(field "$STOCKHUB_JOBS_DIR/sync-us.json" expected_by)" == 2026-06-17T00:30:00Z ]] || fail "New York summer time handling is wrong"
# Monthly restore test: first Sunday 14:00 WIB. Run on Sun 6 Dec 2026 -> next Sun 3 Jan 2027 07:00Z + 1.5 h
JOB_RECORD_NOW=2026-12-06T07:30:00Z bash "$JR" run restore-test -- true >/dev/null
[[ "$(field "$STOCKHUB_JOBS_DIR/restore-test.json" expected_by)" == 2027-01-03T08:30:00Z ]] || fail "monthly job expected_by is wrong"
# Deploy: every 10 minutes plus 20 minutes grace
JOB_RECORD_NOW=2026-12-23T10:00:00Z bash "$JR" run deploy -- true >/dev/null
[[ "$(field "$STOCKHUB_JOBS_DIR/deploy.json" expected_by)" == 2026-12-23T10:30:00Z ]] || fail "deploy expected_by is wrong"

echo "== schedule table matches the timer files (calendar, time zone, weekday and monthly jobs)"
python3 - "$DEPLOY_DIR" "$JR" <<'PY'
import re, subprocess, sys
from pathlib import Path

deploy, jr = Path(sys.argv[1]), sys.argv[2]
jobs = subprocess.run(["bash", jr, "jobs"], check=True, capture_output=True, text=True).stdout.split()
assert jobs, "empty schedule table"

def table(job):
    kind, sched, grace = subprocess.run(["bash", jr, "schedule", job], check=True,
                                        capture_output=True, text=True).stdout.strip().split("|")
    return kind, sched, int(grace)

def timer_for(job):
    return deploy / f"stockhub-{job}.timer"

def service_for(job):
    return deploy / ("stockhub-sync@.service" if job.startswith("sync-") else f"stockhub-{job}.service")

seen = set()
for job in jobs:
    kind, sched, grace = table(job)
    timer = timer_for(job)
    assert timer.exists(), f"{job}: no timer file {timer.name}"
    text = timer.read_text()
    if kind == "cal":
        m = re.search(r"^OnCalendar=(.+)$", text, re.M)
        assert m, f"{timer.name}: no OnCalendar"
        assert m.group(1).strip() == sched, f"{job}: table has {sched!r}, timer has {m.group(1)!r}"
        assert re.search(r"\s[A-Z][A-Za-z_]+/[A-Za-z_]+$", sched), f"{job}: no IANA time zone"
    else:
        m = re.search(r"^OnUnitActiveSec=(\d+)(min|s)$", text, re.M)
        assert m, f"{timer.name}: no OnUnitActiveSec"
        secs = int(m.group(1)) * (60 if m.group(2) == "min" else 1)
        assert secs == int(sched), f"{job}: table has every {sched}s, timer has {secs}s"
    # the grace must cover the service timeout
    svc = service_for(job).read_text()
    t = re.search(r"^TimeoutStartSec=(\d+)(min|h|s)?$", svc, re.M)
    if t:
        mult = {"h": 3600, "min": 60, "s": 1, None: 1}[t.group(2)]
        if job not in ("deploy",):
            assert grace >= int(t.group(1)) * mult * 0.5, f"{job}: grace {grace}s is far below TimeoutStartSec"
    seen.add(timer.name)

# every timer file on disk has a table row (a new market timer without a row fails here)
for timer in sorted(deploy.glob("stockhub-*.timer")):
    assert timer.name in seen, f"{timer.name} has no row in the job-record schedule table"
print("schedule table rows:", ", ".join(jobs))
PY

echo "== units call the wrapper and have the ExecStopPost backstop"
python3 - "$DEPLOY_DIR" <<'PY'
import re, sys
from pathlib import Path
d = Path(sys.argv[1])
expect = {
    "stockhub-sync@.service": ("run --heavy sync-%i -- /opt/stockhub/bin/sync.sh %i", "finish sync-%i"),
    "stockhub-data-jobs.service": ("run --heavy data-jobs -- /opt/stockhub/bin/data-jobs.sh", "finish data-jobs"),
    "stockhub-backup.service": ("run backup -- /opt/stockhub/bin/backup.sh", "finish backup"),
    "stockhub-restore-test.service": ("run --heavy restore-test -- /opt/stockhub/bin/restore-test.sh", "finish restore-test"),
    "stockhub-deploy.service": ("run deploy -- /opt/stockhub/bin/deploy.sh", "finish deploy"),
}
for name, (run, finish) in expect.items():
    t = (d / name).read_text()
    assert f"ExecStart=/opt/stockhub/bin/job-record {run}\n" in t, f"{name}: ExecStart"
    assert f"ExecStopPost=/opt/stockhub/bin/job-record {finish}\n" in t, f"{name}: ExecStopPost"
# the backup must never be skipped for low disk
assert "--heavy backup" not in (d / "stockhub-backup.service").read_text()
PY

echo "== compose mounts the status directory read-only into the backend only"
python3 - "$ROOT/docker-compose.prod.yml" <<'PY'
import re, sys
t = open(sys.argv[1]).read()
mounts = re.findall(r"^\s*-\s*\$\{STOCKHUB_JOBS_DIR:-/var/lib/stockhub/jobs\}:/var/lib/stockhub/jobs:ro\s*$", t, re.M)
assert len(mounts) == 1, f"expected one read-only jobs mount, found {len(mounts)}"
backend = t.split("  backend:")[1].split("\n  frontend:")[0]
assert "/var/lib/stockhub/jobs:ro" in backend, "mount must be on the backend service"
assert "JOB_STATUS_DIR: /var/lib/stockhub/jobs" in backend, "backend needs JOB_STATUS_DIR for the jobs check"
PY

echo "job-record tests passed"
