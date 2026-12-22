#!/usr/bin/env bash
# Offline/no-Docker verification for #145 systemd units, DST-safe calendars, Sunday restore-test,
# and deploy/sync.sh multi-region wave + heavy-job.lock serialization behavior.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEPLOY_DIR="$ROOT/deploy"

command -v systemd-analyze >/dev/null 2>&1 || { echo "ERROR: systemd-analyze is required" >&2; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "ERROR: python3 is required" >&2; exit 1; }

fail() {
  echo "ERROR: $*" >&2
  exit 1
}

echo "== check legacy single-instance sync units are removed"
[[ ! -e "$DEPLOY_DIR/stockhub-sync.service" ]] || fail "legacy deploy/stockhub-sync.service still exists"
[[ ! -e "$DEPLOY_DIR/stockhub-sync.timer" ]] || fail "legacy deploy/stockhub-sync.timer still exists"

echo "== check template service unit"
template_unit="$DEPLOY_DIR/stockhub-sync@.service"
[[ -f "$template_unit" ]] || fail "missing $template_unit"
for expected in \
  'Type=oneshot' \
  'User=stockhub' \
  'Group=stockhub' \
  'SupplementaryGroups=docker' \
  'EnvironmentFile=-/opt/stockhub/sync.d/%i.env' \
  'ExecStart=/opt/stockhub/bin/job-record run --heavy sync-%i -- /opt/stockhub/bin/sync.sh %i' \
  'ExecStopPost=/opt/stockhub/bin/job-record finish sync-%i' \
  'TimeoutStartSec=3h'
do
  grep -qxF "$expected" "$template_unit" || fail "$template_unit missing line: $expected"
done

echo "== check all timer calendars and regional unit wiring"
expected_regions="jci us jp hk sg my"
for region in $expected_regions; do
  timer="$DEPLOY_DIR/stockhub-sync-${region}.timer"
  [[ -f "$timer" ]] || fail "missing $timer"
  grep -qxF "Unit=stockhub-sync@${region}.service" "$timer" || fail "$timer missing Unit=stockhub-sync@${region}.service"
  grep -qxF 'Persistent=true' "$timer" || fail "$timer missing Persistent=true"
  on_cal="$(sed -n 's/^OnCalendar=//p' "$timer")"
  [[ -n "$on_cal" ]] || fail "$timer missing OnCalendar="
  [[ "$on_cal" == *"/"* ]] || fail "$timer OnCalendar must include an explicit IANA timezone: $on_cal"
  systemd-analyze calendar --iterations=3 "$on_cal" >/dev/null || fail "invalid OnCalendar in $timer: $on_cal"
done

for timer in "$DEPLOY_DIR"/*.timer; do
  on_cal="$(sed -n 's/^OnCalendar=//p' "$timer")"
  if [[ -n "$on_cal" ]]; then
    systemd-analyze calendar --iterations=2 "$on_cal" >/dev/null || fail "invalid OnCalendar in $timer: $on_cal"
  elif [[ "$(basename "$timer")" == "stockhub-deploy.timer" ]]; then
    grep -q '^OnUnitActiveSec=' "$timer" || fail "$timer missing OnUnitActiveSec="
  else
    fail "$timer missing OnCalendar="
  fi
done

echo "== check US timer DST safety (America/New_York -> WIB)"
us_cal="$(sed -n 's/^OnCalendar=//p' "$DEPLOY_DIR/stockhub-sync-us.timer")"
python3 - "$us_cal" <<'PY'
import re
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

cal = sys.argv[1]
m = re.fullmatch(r"Mon\.\.Fri\s+(\d{2}):(\d{2})\s+([A-Za-z_]+/[A-Za-z_]+)", cal)
assert m, f"unexpected US OnCalendar format: {cal!r}"
hour, minute, tz_name = int(m.group(1)), int(m.group(2)), m.group(3)
assert tz_name == "America/New_York", f"expected America/New_York, got {tz_name}"

ny = ZoneInfo(tz_name)
utc = ZoneInfo("UTC")
wib = ZoneInfo("Asia/Jakarta")

winter = datetime(2027, 1, 15, hour, minute, tzinfo=ny)
summer = datetime(2027, 7, 15, hour, minute, tzinfo=ny)

assert winter.astimezone(utc).strftime("%H:%M") == "22:30", winter.astimezone(utc)
assert winter.astimezone(wib).strftime("%H:%M") == "05:30", winter.astimezone(wib)
assert summer.astimezone(utc).strftime("%H:%M") == "21:30", summer.astimezone(utc)
assert summer.astimezone(wib).strftime("%H:%M") == "04:30", summer.astimezone(wib)
print("US DST verified: EST=05:30 WIB (22:30 UTC), EDT=04:30 WIB (21:30 UTC)")
PY

echo "== check Sunday afternoon restore-test calendar"
restore_cal="$(sed -n 's/^OnCalendar=//p' "$DEPLOY_DIR/stockhub-restore-test.timer")"
[[ "$restore_cal" == *"Asia/Jakarta"* ]] || fail "restore-test OnCalendar missing Asia/Jakarta: $restore_cal"
cal_out="$(TZ=UTC systemd-analyze calendar --iterations=12 "$restore_cal")"
python3 - "$cal_out" <<'PY'
import re
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

matches = re.findall(r"(?:Next elapse|Iteration #\d+):\s+(Sun \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} UTC)", sys.argv[1])
assert len(matches) == 12, f"expected 12 Sunday UTC occurrences, got {len(matches)}:\n{sys.argv[1]}"
utc = ZoneInfo("UTC")
wib = ZoneInfo("Asia/Jakarta")
for stamp in matches:
    dt = datetime.strptime(stamp, "Sun %Y-%m-%d %H:%M:%S UTC").replace(tzinfo=utc)
    local = dt.astimezone(wib)
    assert local.weekday() == 6, local
    assert 1 <= local.day <= 7, f"expected first Sunday (1..7), got {local}"
    assert local.strftime("%H:%M:%S") == "14:00:00", local
print("restore-test verified: 12 first-Sunday occurrences at 14:00:00 WIB (07:00:00 UTC)")
PY

echo "== check daily data-jobs timer in winter and summer (#356)"
data_jobs_cal="$(sed -n 's/^OnCalendar=//p' "$DEPLOY_DIR/stockhub-data-jobs.timer")"
python3 - "$data_jobs_cal" <<'PY'
import re
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

cal = sys.argv[1]
m = re.fullmatch(r"\*-\*-\*\s+(\d{2}):(\d{2}):(\d{2})\s+([A-Za-z_]+/[A-Za-z_]+)", cal)
assert m, f"unexpected data-jobs OnCalendar format: {cal!r}"
hour, minute, second, tz_name = int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)
assert tz_name == "Asia/Jakarta", f"expected Asia/Jakarta, got {tz_name}"
assert (hour, minute, second) == (7, 15, 0), f"expected 07:15:00 WIB, got {hour:02d}:{minute:02d}:{second:02d}"

wib = ZoneInfo(tz_name)
utc = ZoneInfo("UTC")
lon = ZoneInfo("Europe/London")

for label, month, expected_lon, us_sync_wib in [
    ("winter", 1, "00:15", (5, 30)),
    ("summer", 7, "01:15", (4, 30)),
]:
    dt_wib = datetime(2027, month, 15, hour, minute, second, tzinfo=wib)
    dt_utc = dt_wib.astimezone(utc)
    dt_lon = dt_wib.astimezone(lon)
    assert dt_utc.strftime("%H:%M") == "00:15", (label, dt_utc)
    assert dt_lon.strftime("%H:%M") == expected_lon, (label, dt_lon)
    assert (hour, minute) > us_sync_wib, f"{label}: data-jobs not after US sync"
    assert (hour, minute) < (8, 15), f"{label}: data-jobs not before 08:15 WIB morning brief"

print("data-jobs timer verified: 07:15 WIB = 00:15 UTC (winter 00:15 GMT, summer 01:15 BST), before 08:15 WIB brief")
PY

echo "== test deploy/sync.sh with mock docker"
WORK="$(mktemp -d)"
cleanup() { rm -rf "$WORK"; }
trap cleanup EXIT

mkdir -p "$WORK/bin" "$WORK/opt/sync.d" "$WORK/state" "$WORK/rc"
: > "$WORK/opt/.env"
: > "$WORK/opt/release.env"
: > "$WORK/opt/docker-compose.prod.yml"
MOCK_LOG="$WORK/docker.log"

cat > "$WORK/bin/docker" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
[[ "$1" == "compose" ]] || exit 1
shift
while [[ $# -gt 0 ]]; do
  case "$1" in
    -f|--env-file) shift 2 ;;
    run) shift; break ;;
    *) shift ;;
  esac
done

region_tag="${MOCK_TAG:-run}"
sleep_s="${MOCK_SLEEP:-0}"
start_ns="$(date +%s%N)"

idx=""
mode="other"
args_str="$*"
for ((i=1; i<=$#; i++)); do
  arg="${!i}"
  if [[ "$arg" == "--index" && $i -lt $# ]]; then
    next=$((i + 1))
    idx="${!next}"
  fi
done
if [[ "$args_str" == *"python -m app.sync init-index"* ]]; then
  mode="init-index"
elif [[ "$args_str" == *"python -m app.sync run"* ]]; then
  mode="sync"
fi

if [[ "$sleep_s" != "0" ]]; then
  sleep "$sleep_s"
fi
end_ns="$(date +%s%N)"
printf '%s mode=%s index=%s start=%s end=%s args=%s\n' \
  "$region_tag" "$mode" "$idx" "$start_ns" "$end_ns" "$args_str" >> "$MOCK_LOG"

if [[ "$mode" == "init-index" && -n "$idx" && -f "$MOCK_RC_DIR/init-$idx" ]]; then
  exit "$(cat "$MOCK_RC_DIR/init-$idx")"
fi
if [[ "$mode" == "sync" && -n "$idx" && -f "$MOCK_RC_DIR/$idx" ]]; then
  exit "$(cat "$MOCK_RC_DIR/$idx")"
fi
exit 0
EOF
chmod +x "$WORK/bin/docker"

export PATH="$WORK/bin:$PATH"
export STOCKHUB_DIR="$WORK/opt"
export STOCKHUB_LOCK_FILE="$WORK/state/heavy-job.lock"
export MOCK_LOG
export MOCK_RC_DIR="$WORK/rc"

run_sync() {
  : > "$MOCK_LOG"
  bash "$DEPLOY_DIR/sync.sh" "$@"
}

# 1) Default invocation (no args) runs JCI with preset init-index bootstrap
run_sync
grep -q 'mode=init-index index=JCI .*python -m app.sync init-index --index JCI' "$MOCK_LOG" || fail "default sync missing JCI init-index"
grep -q 'mode=sync index=JCI .*python -m app.sync run --index JCI' "$MOCK_LOG" || fail "default sync missing JCI run"

# 2) Explicit jci region with extra args
SYNC_EXTRA_ARGS="--skip-ticker-list --workers 2" run_sync jci
grep -q 'python -m app.sync run --index JCI --skip-ticker-list --workers 2' "$MOCK_LOG" || fail "jci extra args not forwarded"

# 3) US wave runs SP500, NDX, US_ETF in order without ensure_index
run_sync us
! grep -q 'mode=init-index' "$MOCK_LOG" || fail "us wave should not auto-create Index rows by default"
us_ran="$(awk -F'index=' '/mode=sync/ {split($2, a, " "); print a[1]}' "$MOCK_LOG" | paste -sd ',')"
[[ "$us_ran" == "SP500,NDX,US_ETF" ]] || fail "unexpected US wave indexes: $us_ran"

# 3b) SYNC_ENSURE_INDEX=1 delegates to init-index presets and never syncs an unknown index (#373)
SYNC_ENSURE_INDEX=1 SYNC_INDEX_CODES="NDX" run_sync us
grep -q 'mode=init-index index=NDX .*python -m app.sync init-index --index NDX' "$MOCK_LOG" || fail "SYNC_ENSURE_INDEX=1 missing NDX init-index"
grep -q 'mode=sync index=NDX .*python -m app.sync run --index NDX' "$MOCK_LOG" || fail "SYNC_ENSURE_INDEX=1 missing NDX run"
! grep -q 'mode=other' "$MOCK_LOG" || fail "SYNC_ENSURE_INDEX=1 invoked unexpected command"

echo 1 > "$WORK/rc/init-NOPE"
set +e
SYNC_ENSURE_INDEX=1 SYNC_INDEX_CODES="NOPE" run_sync us >/dev/null 2>&1
rc_bad_init=$?
set -e
[[ "$rc_bad_init" -eq 1 ]] || fail "expected exit 1 when init-index rejects unknown index, got $rc_bad_init"
! grep -q 'mode=sync' "$MOCK_LOG" || fail "sync ran even though init-index failed"
rm -f "$WORK/rc/init-NOPE"

# 3c) A row that differs from its preset (init-index exit 2) skips only that index and fails the unit
echo 2 > "$WORK/rc/init-SP500"
set +e
SYNC_ENSURE_INDEX=1 SYNC_INDEX_CODES="SP500 NDX" run_sync us >/dev/null 2>&1
rc_mismatch=$?
set -e
[[ "$rc_mismatch" -eq 1 ]] || fail "expected exit 1 when an index differs from its preset, got $rc_mismatch"
! grep -q 'mode=sync index=SP500' "$MOCK_LOG" || fail "sync ran for an index that differs from its preset"
grep -q 'mode=sync index=NDX' "$MOCK_LOG" || fail "wave stopped after one index failed init-index"
rm -f "$WORK/rc/init-SP500"

# 4) sync.d/us.env override vs caller environment precedence
cat > "$WORK/opt/sync.d/us.env" <<'EOF'
SYNC_INDEX_CODES="SP500 QQQ"
SYNC_EXTRA_ARGS="--skip-ticker-list"
EOF
run_sync us
us_override="$(awk -F'index=' '/mode=sync/ {split($2, a, " "); print a[1]}' "$MOCK_LOG" | paste -sd ',')"
[[ "$us_override" == "SP500,QQQ" ]] || fail "us.env override failed: $us_override"
grep -q -- '--skip-ticker-list' "$MOCK_LOG" || fail "us.env SYNC_EXTRA_ARGS not applied"

SYNC_INDEX_CODES="NDX" run_sync us
us_caller="$(awk -F'index=' '/mode=sync/ {split($2, a, " "); print a[1]}' "$MOCK_LOG" | paste -sd ',')"
[[ "$us_caller" == "NDX" ]] || fail "caller env did not beat us.env: $us_caller"
rm -f "$WORK/opt/sync.d/us.env"

# 5) Exit codes: 2 (warning -> 0), 3 (busy -> 0), 1 (failure continues wave, exits 1)
echo 2 > "$WORK/rc/SP500"
echo 3 > "$WORK/rc/NDX"
out_warn="$(run_sync us 2>&1)" || fail "exit codes 2/3 should exit 0"
grep -q 'WARNING: sync finished for us/SP500' <<<"$out_warn" || fail "missing warning log for exit 2"
grep -q 'another sync for us/NDX is already running' <<<"$out_warn" || fail "missing skip log for exit 3"
rm -f "$WORK/rc/SP500" "$WORK/rc/NDX"

echo 1 > "$WORK/rc/SP500"
set +e
out_fail="$(run_sync us 2>&1)"
rc_fail=$?
set -e
[[ "$rc_fail" -eq 1 ]] || fail "expected exit 1 when an index fails, got $rc_fail"
grep -q 'mode=sync index=US_ETF' "$MOCK_LOG" || fail "wave did not continue to US_ETF after SP500 failure"
grep -q 'ERROR: sync wave failed for region=us failed=SP500:1' <<<"$out_fail" || fail "missing wave failure summary: $out_fail"
rm -f "$WORK/rc/SP500"

# 5b) Asia Wave 2 regions map to the #142/#348 large-cap index codes by default
for pair in jp:N225 hk:HSI sg:STI my:KLCI; do
  region="${pair%%:*}"
  expected_code="${pair##*:}"
  : > "$MOCK_LOG"
  run_sync "$region" >/dev/null
  grep -q "mode=sync index=${expected_code}" "$MOCK_LOG" || fail "region ${region} did not sync ${expected_code}: $(cat "$MOCK_LOG")"
done

# 6) Unknown region fails fast (exit 2) without calling docker
: > "$MOCK_LOG"
set +e
bash "$DEPLOY_DIR/sync.sh" mars >/dev/null 2>&1
rc_unknown=$?
set -e
[[ "$rc_unknown" -eq 2 ]] || fail "expected exit 2 for unknown region, got $rc_unknown"
[[ ! -s "$MOCK_LOG" ]] || fail "unknown region should not invoke docker"

# 7) Concurrent waves serialize via heavy-job.lock (non-overlapping [start, end])
: > "$MOCK_LOG"
MOCK_TAG=sg MOCK_SLEEP=0.4 bash "$DEPLOY_DIR/sync.sh" sg >/dev/null &
p1=$!
MOCK_TAG=jp MOCK_SLEEP=0.4 bash "$DEPLOY_DIR/sync.sh" jp >/dev/null &
p2=$!
wait "$p1" "$p2"
python3 - "$MOCK_LOG" <<'PY'
import re
import sys

spans = []
with open(sys.argv[1], encoding="utf-8") as fh:
    for line in fh:
        if "mode=sync" not in line:
            continue
        tag = line.split()[0]
        m = re.search(r"start=(\d+) end=(\d+)", line)
        assert m, line
        spans.append((int(m.group(1)), int(m.group(2)), tag))

assert len(spans) == 2, spans
spans.sort()
(s1, e1, t1), (s2, e2, t2) = spans
assert e1 <= s2, f"concurrent sync waves overlapped: {(s1, e1, t1)} vs {(s2, e2, t2)}"
print(f"flock serialization verified: {t1} finished before {t2} started")
PY

# 8) Lock contention timeout exits 1 with timeout message
(
  exec 8>"$STOCKHUB_LOCK_FILE"
  flock -x 8
  set +e
  lock_out="$(STOCKHUB_LOCK_TIMEOUT=1 bash "$DEPLOY_DIR/sync.sh" us 8>&- 2>&1)"
  lock_rc=$?
  set -e
  [[ "$lock_rc" -ne 0 ]] || fail "expected non-zero exit when heavy-job.lock is held"
  grep -q 'timed out waiting for' <<<"$lock_out" || fail "missing lock timeout message: $lock_out"
)

# 9) heavy-job.sh: a background child must not keep the lock after the job exits (#226)
bash "$DEPLOY_DIR/heavy-job.sh" bash -c 'sleep 30 & echo started' >/dev/null
sleep 0.2
flock -n -x "$STOCKHUB_LOCK_FILE" true || fail "heavy-job.sh leaked the lock to a background child"
pkill -f 'sleep 30' || true
# ... and it still serializes against a held lock and propagates the exit code
(
  exec 8>"$STOCKHUB_LOCK_FILE"
  flock -x 8
  set +e
  STOCKHUB_LOCK_TIMEOUT=1 bash "$DEPLOY_DIR/heavy-job.sh" true 8>&- >/dev/null 2>&1
  [[ $? -eq 1 ]] || fail "heavy-job.sh should exit 1 when the lock times out"
)
set +e
bash "$DEPLOY_DIR/heavy-job.sh" bash -c 'exit 7'
[[ $? -eq 7 ]] || fail "heavy-job.sh should pass through the command exit code"
set -e

# 10) data-jobs.sh: steps run in order under one lock, a failed step never skips the next (#143/#192)
DJ="$WORK/dj"
mkdir -p "$DJ/bin" "$DJ/opt"
printf 'POSTGRES_PASSWORD=x\n' > "$DJ/opt/.env"
: > "$DJ/opt/release.env"
: > "$DJ/opt/docker-compose.prod.yml"
cat > "$DJ/bin/docker" <<'MOCK'
#!/usr/bin/env bash
case "$1" in
  compose) echo cid123 ;;
  inspect)
    if [[ "$*" == *Config.Image* ]]; then echo img:1; else echo net1; fi
    ;;
  run)
    echo "$*" >> "$DJ_LOG"
    case "$*" in
      *"app.macro sync"*) exit "${DJ_RC_MACRO:-0}" ;;
      *"app.regime compute"*) exit "${DJ_RC_REGIME:-0}" ;;
      *"app.actions sync"*) exit "${DJ_RC_SYNC:-0}" ;;
      *"app.actions check"*) exit "${DJ_RC_CHECK:-0}" ;;
      *"app.calendar_events sync"*) exit "${DJ_RC_CAL:-0}" ;;
    esac
    ;;
esac
exit 0
MOCK
chmod +x "$DJ/bin/docker"
export DJ_LOG="$DJ/docker.log"
dj() { : > "$DJ_LOG"; PATH="$DJ/bin:$PATH" STOCKHUB_DIR="$DJ/opt" bash "$DEPLOY_DIR/data-jobs.sh"; }

dj >/dev/null
[[ "$(grep -c . "$DJ_LOG")" -eq 5 ]] || fail "data-jobs.sh should run 5 steps"
order="$(sed -n 's/.*python -m app\.\([a-z_]*\) \([a-z]*\).*/\1-\2/p' "$DJ_LOG" | paste -sd ' ')"
[[ "$order" == "macro-sync regime-compute actions-sync actions-check calendar_events-sync" ]] || fail "unexpected data-jobs order: $order"
grep -q -- '--read-only' "$DJ_LOG" || fail "data-jobs container must be read-only"
set +e
DJ_RC_MACRO=1 dj >/dev/null 2>&1
rc_failed=$?
[[ "$(grep -c . "$DJ_LOG")" -eq 5 ]] || fail "a failed macro step must not skip the later steps"
DJ_RC_REGIME=1 dj >/dev/null 2>&1
rc_regime=$?
[[ "$(grep -c . "$DJ_LOG")" -eq 5 ]] || fail "a failed regime step must not skip the actions steps"
DJ_RC_CAL=1 dj >/dev/null 2>&1
rc_cal=$?
[[ "$(grep -c . "$DJ_LOG")" -eq 5 ]] || fail "a failed calendar step must still run all steps"
DJ_RC_MACRO=2 dj >/dev/null 2>&1
rc_partial=$?
DATA_JOBS_STEPS="rm-everything" dj >/dev/null 2>&1
rc_bad=$?
set -e
[[ "$rc_failed" -eq 1 ]] || fail "data-jobs.sh should exit 1 when a step fails, got $rc_failed"
[[ "$rc_cal" -eq 1 ]] || fail "data-jobs.sh should exit 1 when calendar sync fails, got $rc_cal"
[[ "$rc_regime" -eq 1 ]] || fail "data-jobs.sh should exit 1 when regime compute fails, got $rc_regime"
[[ "$rc_partial" -eq 0 ]] || fail "exit 2 (some series failed) should only warn, got $rc_partial"
[[ "$rc_bad" -eq 2 ]] || fail "unknown step should exit 2, got $rc_bad"
(
  exec 8>"$STOCKHUB_LOCK_FILE"
  flock -x 8
  set +e
  out="$(DATA_JOBS_LOCK_TIMEOUT=1 dj 8>&- 2>&1)"
  rc=$?
  set -e
  [[ "$rc" -eq 1 ]] || fail "data-jobs.sh should exit 1 on lock timeout"
  grep -q 'timed out waiting for' <<<"$out" || fail "missing data-jobs lock timeout message"
)

echo "== #361: lock timeout invariants vs stockhub-deploy.service TimeoutStartSec"
python3 - "$DEPLOY_DIR" <<'PY'
import re
import sys
from pathlib import Path

deploy_dir = Path(sys.argv[1])
unit = (deploy_dir / "stockhub-deploy.service").read_text(encoding="utf-8")
m = re.search(r"^TimeoutStartSec=(\d+)(min|s|h)?$", unit, re.MULTILINE)
assert m, "missing TimeoutStartSec in stockhub-deploy.service"
val, suf = int(m.group(1)), m.group(2) or "s"
deploy_timeout_s = val * {"s": 1, "min": 60, "h": 3600}[suf]

scripts = {
    "heavy-job.sh": r'LOCK_TIMEOUT="\$\{STOCKHUB_LOCK_TIMEOUT:-(\d+)\}"',
    "sync.sh": r'LOCK_TIMEOUT="\$\{STOCKHUB_LOCK_TIMEOUT:-(\d+)\}"',
    "backup.sh": r'LOCK_TIMEOUT="\$\{STOCKHUB_LOCK_TIMEOUT:-(\d+)\}"',
    "restore-test.sh": r'LOCK_TIMEOUT="\$\{STOCKHUB_LOCK_TIMEOUT:-(\d+)\}"',
    "backfill-signals.sh": r'LOCK_TIMEOUT="\$\{BACKFILL_LOCK_TIMEOUT:-\$\{STOCKHUB_LOCK_TIMEOUT:-(\d+)\}\}"',
    "data-jobs.sh": r'LOCK_TIMEOUT="\$\{DATA_JOBS_LOCK_TIMEOUT:-\$\{STOCKHUB_LOCK_TIMEOUT:-(\d+)\}\}"',
}
shortest = None
for name, pat in scripts.items():
    body = (deploy_dir / name).read_text(encoding="utf-8")
    mm = re.search(pat, body)
    assert mm, f"{name} missing default LOCK_TIMEOUT"
    t = int(mm.group(1))
    assert t > deploy_timeout_s, f"{name} default LOCK_TIMEOUT ({t}s) <= deploy TimeoutStartSec ({deploy_timeout_s}s)"
    if shortest is None or t < shortest[1]:
        shortest = (name, t)
print(f"lock timeouts verified: shortest={shortest[0]} ({shortest[1]}s) > deploy TimeoutStartSec ({deploy_timeout_s}s)")
PY

echo "== #361: deploy.sh lock coordination (defer, job waits, killed deploy)"
DWORK="$WORK/deploy-lock-test"
mkdir -p "$DWORK/bin" "$DWORK/opt"
: > "$DWORK/opt/.env"
printf 'STOCKHUB_TAG=1.0.0\n' > "$DWORK/opt/release.env"
printf 'services: {}\n' > "$DWORK/opt/docker-compose.prod.yml"
printf '1.0.0\n' > "$DWORK/opt/deployed-tag"
printf 'v1.0.1\n' > "$DWORK/opt/pin"
DLOG="$DWORK/docker.log"
: > "$DLOG"

cat > "$DWORK/bin/docker" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
start_ns="$(date +%s%N)"
# Verify child processes never inherit .deploy.lock or heavy-job.lock descriptors
if [[ -d /proc/$$/fd ]]; then
  for fd in /proc/$$/fd/*; do
    target="$(readlink "$fd" 2>/dev/null || true)"
    case "$target" in
      *.deploy.lock|*heavy-job.lock)
        echo "ERROR: child docker inherited lock fd $fd -> $target" >&2
        exit 99
        ;;
    esac
  done
fi
if [[ "${1:-}" == "compose" ]]; then
  shift
  while [[ $# -gt 0 ]]; do
    case "$1" in
      -f|--env-file) shift 2 ;;
      *) break ;;
    esac
  done
  cmd="${1:-}"
  if [[ "$cmd" == "ps" ]]; then
    echo "mock-cid"
    exit 0
  fi
  if [[ "$cmd" == "up" && -n "${MOCK_DEPLOY_SLEEP:-}" ]]; then
    sleep "$MOCK_DEPLOY_SLEEP"
  fi
  end_ns="$(date +%s%N)"
  printf 'deploy_compose cmd=%s start=%s end=%s\n' "$cmd" "$start_ns" "$end_ns" >> "$DLOG"
  exit 0
elif [[ "${1:-}" == "inspect" ]]; then
  echo "healthy"
  exit 0
elif [[ "${1:-}" == "image" ]]; then
  exit 0
fi
exit 0
EOF
chmod +x "$DWORK/bin/docker"

# (a) Deploy during a held heavy-job.lock defers cleanly (exit 0) without restarting anything
(
  exec 8>"$STOCKHUB_LOCK_FILE"
  flock -x 8
  defer_out="$(PATH="$DWORK/bin:$PATH" DLOG="$DLOG" STOCKHUB_DIR="$DWORK/opt" DEPLOY_HEAVY_LOCK_TIMEOUT=1 DEPLOY_SKIP_REGISTRY=1 bash "$DEPLOY_DIR/deploy.sh" 8>&- 2>&1)"
  grep -q 'deferring deploy of 1.0.1' <<<"$defer_out" || fail "deploy.sh did not defer: $defer_out"
)
[[ ! -s "$DLOG" ]] || fail "deploy.sh invoked docker compose while heavy-job.lock was held: $(cat "$DLOG")"
[[ "$(cat "$DWORK/opt/deployed-tag")" == "1.0.0" ]] || fail "deployed-tag changed while deferred"

# (b) A heavy job started during a deploy waits behind the deploy and runs immediately afterwards
: > "$DLOG"
PATH="$DWORK/bin:$PATH" DLOG="$DLOG" MOCK_DEPLOY_SLEEP=0.4 STOCKHUB_DIR="$DWORK/opt" DEPLOY_HEAVY_LOCK_TIMEOUT=5 DEPLOY_SKIP_REGISTRY=1 bash "$DEPLOY_DIR/deploy.sh" >/dev/null &
dpid=$!
sleep 0.15
JOB_LOG="$DWORK/job.log"
STOCKHUB_LOCK_TIMEOUT=10 bash "$DEPLOY_DIR/heavy-job.sh" bash -c 'printf "job start=%s\n" "$(date +%s%N)"' > "$JOB_LOG" &
jpid=$!
wait "$dpid" "$jpid"
[[ "$(cat "$DWORK/opt/deployed-tag")" == "1.0.1" ]] || fail "deploy did not complete"
python3 - "$DLOG" "$JOB_LOG" <<'PY'
import re
import sys

with open(sys.argv[1], encoding="utf-8") as fh:
    deploy_ends = [int(m.group(1)) for line in fh for m in [re.search(r"end=(\d+)", line)] if m]
with open(sys.argv[2], encoding="utf-8") as fh:
    job_start = int(re.search(r"start=(\d+)", fh.read()).group(1))
assert deploy_ends and job_start >= max(deploy_ends), f"job ran before deploy finished: job={job_start} deploy_max={max(deploy_ends)}"
print("deploy -> heavy-job serialization verified (no leaked lock fds)")
PY

# (c) Killing a deploy (SIGKILL on process group, as systemd KillMode=control-group does) leaves both locks free
printf 'v1.0.2\n' > "$DWORK/opt/pin"
setsid env PATH="$DWORK/bin:$PATH" DLOG="$DLOG" MOCK_DEPLOY_SLEEP=5 STOCKHUB_DIR="$DWORK/opt" DEPLOY_HEAVY_LOCK_TIMEOUT=5 DEPLOY_SKIP_REGISTRY=1 bash "$DEPLOY_DIR/deploy.sh" >/dev/null 2>&1 &
kpid=$!
sleep 0.2
kill -9 -- -"$kpid" 2>/dev/null || kill -9 "$kpid" 2>/dev/null || true
wait "$kpid" 2>/dev/null || true
flock -n "$DWORK/opt/.deploy.lock" true || fail ".deploy.lock remained held after SIGKILL"
STOCKHUB_LOCK_TIMEOUT=2 bash "$DEPLOY_DIR/heavy-job.sh" true || fail "heavy-job.lock remained held after SIGKILL"
echo "SIGKILL lock release verified"

# (d) The registry path pulls every compose image (the database too) before it asks for heavy-job.lock,
# and a relative script path works.
cat > "$DWORK/bin/curl" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
while [[ $# -gt 0 ]]; do
  if [[ "$1" == "-o" ]]; then printf 'services: {new: {}}\n' > "$2"; exit 0; fi
  shift
done
exit 1
EOF
chmod +x "$DWORK/bin/curl"
printf 'v1.0.3\n' > "$DWORK/opt/pin"
run_relative() {
  (cd "$DEPLOY_DIR" && PATH="$DWORK/bin:$PATH" DLOG="$DLOG" STOCKHUB_DIR="$DWORK/opt" DEPLOY_HEAVY_LOCK_TIMEOUT=1 ./deploy.sh 2>&1)
}
: > "$DLOG"
(
  exec 8>"$STOCKHUB_LOCK_FILE"
  flock -x 8
  pull_out="$(run_relative 8>&-)"
  grep -q 'deferring deploy of 1.0.3' <<<"$pull_out" || fail "deploy.sh did not defer after the pull: $pull_out"
)
[[ "$(sed -E 's/.*cmd=([^ ]*).*/\1/' "$DLOG")" == "pull" ]] || fail "expected only a compose pull before the lock: $(cat "$DLOG")"
run_relative >/dev/null || fail "deploy.sh failed when started with a relative path"
[[ "$(cat "$DWORK/opt/deployed-tag")" == "1.0.3" ]] || fail "deploy with a relative path did not complete"
grep -q 'new' "$DWORK/opt/docker-compose.prod.yml" || fail "the new compose file was not installed"
echo "compose pull before the lock and relative path verified"

echo "== #361: host-units.sh install and read-only drift check"
HWORK="$WORK/host-units-test"
HBIN="$HWORK/bin"
HSYS="$HWORK/systemd"
bash "$DEPLOY_DIR/host-units.sh" install --source-dir "$DEPLOY_DIR" --bin-dir "$HBIN" --systemd-dir "$HSYS" --no-reload >/dev/null
[[ ! -e "$HSYS/stockhub-sync-sg.timer" ]] || fail "Asian timer was installed without --region"
bash "$DEPLOY_DIR/host-units.sh" check --source-dir "$DEPLOY_DIR" --bin-dir "$HBIN" --systemd-dir "$HSYS" >/dev/null
bash "$DEPLOY_DIR/host-units.sh" install --source-dir "$DEPLOY_DIR" --bin-dir "$HBIN" --systemd-dir "$HSYS" --region sg --no-reload >/dev/null
[[ -f "$HSYS/stockhub-sync-sg.timer" ]] || fail "opt-in --region sg did not install timer"
bash "$DEPLOY_DIR/host-units.sh" check --source-dir "$DEPLOY_DIR" --bin-dir "$HBIN" --systemd-dir "$HSYS" >/dev/null
echo "# drift" >> "$HBIN/deploy.sh"
if bash "$DEPLOY_DIR/host-units.sh" check --source-dir "$DEPLOY_DIR" --bin-dir "$HBIN" --systemd-dir "$HSYS" >/dev/null; then
  fail "host-units.sh check missed script drift"
fi
bash "$DEPLOY_DIR/host-units.sh" install --source-dir "$DEPLOY_DIR" --bin-dir "$HBIN" --systemd-dir "$HSYS" --no-reload >/dev/null
: > "$HSYS/stockhub-sync.timer"
if bash "$DEPLOY_DIR/host-units.sh" check --source-dir "$DEPLOY_DIR" --bin-dir "$HBIN" --systemd-dir "$HSYS" >/dev/null; then
  fail "host-units.sh check missed legacy stockhub-sync.timer"
fi
echo "host-units.sh install and drift check verified"

echo "timer and sync wave tests passed"
