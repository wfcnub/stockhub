#!/usr/bin/env bash
# Deploy smoke test: runs the production compose stack the way the guest does, on any Docker host
# (CI runner or a laptop). Builds both images, uses a throwaway .env, then checks migrations, the
# sync worker, the backend /health, the frontend page and the /api proxy. Nothing leaves the machine.
#
#   deploy/smoke.sh                 build the images, run everything, tear down
#   SMOKE_SKIP_BUILD=1 deploy/smoke.sh   use images already tagged ghcr.io/wfcnub/stockhub-*:smoke
#   SMOKE_KEEP=1 deploy/smoke.sh    leave the stack and temp dir up for debugging
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TAG=smoke
WORK="$(mktemp -d)"
FRONTEND_URL="http://127.0.0.1:3000"
# Also read by deploy/sync.sh, which calls compose without -p; beats the name: in the compose file
export COMPOSE_PROJECT_NAME=stockhub-smoke
export STOCKHUB_LOCK_FILE="$WORK/state/heavy-job.lock"
# Job status files (#360): the compose file mounts this directory read-only into the backend
export STOCKHUB_JOBS_DIR="$WORK/state/jobs"
SMOKE_CHECK_SIGNAL_API="${SMOKE_CHECK_SIGNAL_API:-1}"

# A new password per run, never stored outside the temp dir (mode 600)
umask 077
mkdir -p "$WORK/state" "$WORK/backups" "$WORK/lock-test-state"
mkdir -p "$STOCKHUB_JOBS_DIR"
chmod 755 "$STOCKHUB_JOBS_DIR"
{
  echo "POSTGRES_USER=stockhub"
  echo "POSTGRES_PASSWORD=$(openssl rand -hex 24)"
  echo "POSTGRES_DB=stockhub"
} > "$WORK/.env"
echo "STOCKHUB_TAG=$TAG" > "$WORK/release.env"
cp "$ROOT/docker-compose.prod.yml" "$WORK/docker-compose.prod.yml"

compose() { docker compose -f "$WORK/docker-compose.prod.yml" --env-file "$WORK/.env" --env-file "$WORK/release.env" "$@"; }

cleanup() {
  status=$?
  if [[ $status -ne 0 ]]; then
    echo "::group::smoke test failed: container state and logs"
    compose ps -a || true
    compose logs --no-color --tail 80 || true
    echo "::endgroup::"
  fi
  if [[ -z "${SMOKE_KEEP:-}" ]]; then
    compose down -v --remove-orphans >/dev/null 2>&1 || true
    rm -rf "$WORK"
  else
    echo "kept: $WORK (compose project stockhub-smoke)"
  fi
  exit "$status"
}
trap cleanup EXIT

step() { echo; echo "== $*"; }

if [[ -z "${SMOKE_SKIP_BUILD:-}" ]]; then
  step "build images"
  docker build --build-arg "APP_VERSION=$TAG" -t "ghcr.io/wfcnub/stockhub-backend:$TAG" "$ROOT/backend"
  docker build -t "ghcr.io/wfcnub/stockhub-frontend:$TAG" "$ROOT/frontend"
fi

step "database up"
compose up -d --wait db

step "database tuning parameters"
pg_settings="$(compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -At -f -' <<'SQL'
SELECT current_setting('shared_buffers'),
       current_setting('effective_cache_size'),
       current_setting('work_mem'),
       current_setting('maintenance_work_mem'),
       current_setting('max_wal_size'),
       current_setting('checkpoint_completion_target'),
       current_setting('max_connections');
SQL
)"
echo "pg settings: $pg_settings"
[[ "$pg_settings" == "1GB|2GB|16MB|256MB|2GB|0.9|50" ]] || { echo "unexpected postgres settings: $pg_settings" >&2; exit 1; }

step "alembic upgrade head (twice: the second run must be a no-op)"
compose run --rm --no-deps -T backend alembic upgrade head
compose run --rm --no-deps -T backend alembic upgrade head
compose run --rm --no-deps -T backend alembic current

step "signal tables exist after migrations"
missing_signal="$(compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -At -f -' <<'SQL'
SELECT coalesce(string_agg(t, ','), '')
FROM unnest(ARRAY['signal_events','signal_outcomes','signal_bucket_stats']) AS t
WHERE to_regclass('public.' || t) IS NULL;
SQL
)"
echo "missing signal tables: ${missing_signal:-none}"
[[ -z "$missing_signal" ]] || { echo "missing signal tables: $missing_signal" >&2; exit 1; }

step "timer units, DST calendars, and sync.sh multi-region/flock checks"
bash "$ROOT/deploy/test-timers.sh"
bash "$ROOT/deploy/test-job-record.sh"

step "sync.sh with a tiny run (--skip-ticker-list: no ticker source needed, no network)"
STOCKHUB_DIR="$WORK" SYNC_EXTRA_ARGS="--skip-ticker-list" bash "$ROOT/deploy/sync.sh" jci
jci_row="$(compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -At -f -' <<'SQL'
SELECT code, exchange, currency, timezone, yfinance_suffix, asset_class FROM indexes WHERE code = 'JCI';
SQL
)"
echo "JCI row: $jci_row"
[[ "$jci_row" == "JCI|IDX|IDR|Asia/Jakarta|.JK|equity" ]] || { echo "unexpected JCI index row: $jci_row" >&2; exit 1; }

step "sync.sh SYNC_ENSURE_INDEX=1 uses preset market defaults for non-JCI indexes (#373)"
STOCKHUB_DIR="$WORK" SYNC_ENSURE_INDEX=1 SYNC_EXTRA_ARGS="--skip-ticker-list" bash "$ROOT/deploy/sync.sh" sg
sti_row="$(compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -At -f -' <<'SQL'
SELECT code, exchange, currency, timezone, yfinance_suffix, asset_class FROM indexes WHERE code = 'STI';
SQL
)"
echo "STI row: $sti_row"
[[ "$sti_row" == "STI|SGX|SGD|Asia/Singapore|.SI|equity" ]] || { echo "unexpected STI index row (expected SGX preset, not IDX defaults): $sti_row" >&2; exit 1; }
set +e
STOCKHUB_DIR="$WORK" SYNC_ENSURE_INDEX=1 SYNC_INDEX_CODES="NOPE" SYNC_EXTRA_ARGS="--skip-ticker-list" bash "$ROOT/deploy/sync.sh" us
rc_nope=$?
set -e
[[ "$rc_nope" -ne 0 ]] || { echo "ERROR: sync.sh created an unknown index NOPE" >&2; exit 1; }
nope_count="$(compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -At -f -' <<'SQL'
SELECT count(*) FROM indexes WHERE code = 'NOPE';
SQL
)"
[[ "$nope_count" == "0" ]] || { echo "ERROR: unknown index NOPE row exists in DB ($nope_count)" >&2; exit 1; }

step "stack up (backend and frontend healthchecks)"
compose up -d --wait

step "backend /health from inside the network"
compose exec -T backend python -c "import urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=5); print(r.status, r.read().decode()); raise SystemExit(0 if r.status == 200 else 1)"

step "job status directory is visible to the backend and read-only (#360)"
bash "$ROOT/deploy/bin/job-record" run smoke-check -- true >/dev/null
compose exec -T backend python -c "import json, os; d = json.load(open('/var/lib/stockhub/jobs/smoke-check.json')); assert d['state'] == 'ok', d
try:
    open('/var/lib/stockhub/jobs/probe', 'w')
except OSError:
    raise SystemExit(0)
raise SystemExit('the backend can write to the job status directory')"

step "backend / reports the build version"
compose exec -T -e EXPECTED_TAG="$TAG" -e SKIP_BUILD="${SMOKE_SKIP_BUILD:-}" backend python -c "import json, os, urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8000/', timeout=5); body = json.loads(r.read().decode()); print(r.status, body); assert r.status == 200 and body.get('message') == 'StockHub API'; expected = os.environ['EXPECTED_TAG']; assert os.environ['SKIP_BUILD'] or body.get('version') == expected, f'expected {expected!r}, got {body!r}'"

step "frontend /"
code="$(curl -sS -o /dev/null -w '%{http_code}' --retry 5 --retry-connrefused --retry-delay 2 "$FRONTEND_URL/")"
echo "GET / -> $code"
[[ "$code" == "200" ]]

step "frontend /api proxy reaches the backend (GET /api/v1/indexes lists the JCI row sync.sh created)"
body="$(curl -sS --fail "$FRONTEND_URL/api/v1/indexes")"
echo "$body" | head -c 400; echo
grep -q '"JCI"' <<<"$body"

step "frontend /api must stay read-only (POST is refused)"
code="$(curl -sS -o /dev/null -w '%{http_code}' -X POST "$FRONTEND_URL/api/v1/sync/start")"
echo "POST /api/v1/sync/start -> $code"
[[ "$code" =~ ^(403|404|405)$ ]]

step "backfill-signals.sh (guarded one-shot backfill and rebuild-stats)"
STOCKHUB_DIR="$WORK" bash "$ROOT/deploy/backfill-signals.sh"
STOCKHUB_DIR="$WORK" BACKFILL_COMMAND=rebuild-stats bash "$ROOT/deploy/backfill-signals.sh"

step "data-jobs.sh (read-only actions-check step against the smoke database)"
STOCKHUB_DIR="$WORK" DATA_JOBS_STEPS="actions-check" bash "$ROOT/deploy/data-jobs.sh"

# Signal API routes (#133; enabled by default now that #133 is in master)
if [[ "$SMOKE_CHECK_SIGNAL_API" == "1" ]]; then
  step "read-only signal endpoints (/detectors and /signals/summary)"
  detectors_body="$(curl -sS --fail "$FRONTEND_URL/api/v1/detectors")"
  grep -q '"divergence"' <<<"$detectors_body"
  grep -q '"triangle"' <<<"$detectors_body"
  summary_body="$(curl -sS --fail "$FRONTEND_URL/api/v1/signals/summary?detector_id=divergence")"
  grep -q '"divergence"' <<<"$summary_body"
fi

step "backup.sh (custom format -Fc) and restore-test.sh (.dump)"
STOCKHUB_DIR="$WORK" BACKUP_DIR="$WORK/backups" bash "$ROOT/deploy/backup.sh"
dump_file="$(find "$WORK/backups" -maxdepth 1 -type f -name 'daily-*.dump' | head -n1 || true)"
[[ -n "$dump_file" && -s "$dump_file" ]] || { echo "missing custom dump in $WORK/backups" >&2; exit 1; }
docker volume ls -q | sort > "$WORK/vols-before"
REQUIRE_SIGNAL_TABLES=1 BACKUP_DIR="$WORK/backups" STATE_DIR="$WORK/state" bash "$ROOT/deploy/restore-test.sh"
cat "$WORK/state/last-restore-test"
grep -qE 'result=OK tables=(1[1-9]|[2-9][0-9]+|[1-9][0-9]{2,}) ' "$WORK/state/last-restore-test"
grep -q 'signal_tables=3 ' "$WORK/state/last-restore-test"
leaked_dump_vols="$(comm -13 "$WORK/vols-before" <(docker volume ls -q | sort))"
[[ -z "$leaked_dump_vols" ]] || { echo "ERROR: restore-test.sh (.dump) leaked Docker volume(s): $leaked_dump_vols" >&2; exit 1; }

step "restore-test.sh legacy .sql.gz compatibility"
compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --clean --if-exists' \
  | gzip -1 > "$WORK/backups/legacy-smoke.sql.gz"
REQUIRE_SIGNAL_TABLES=1 BACKUP_DIR="$WORK/backups" STATE_DIR="$WORK/state" bash "$ROOT/deploy/restore-test.sh" "$WORK/backups/legacy-smoke.sql.gz"
cat "$WORK/state/last-restore-test"
grep -q 'file=legacy-smoke.sql.gz' "$WORK/state/last-restore-test"
grep -qE 'result=OK tables=(1[1-9]|[2-9][0-9]+|[1-9][0-9]{2,}) ' "$WORK/state/last-restore-test"
grep -q 'signal_tables=3 ' "$WORK/state/last-restore-test"
leaked_legacy_vols="$(comm -13 "$WORK/vols-before" <(docker volume ls -q | sort))"
[[ -z "$leaked_legacy_vols" ]] || { echo "ERROR: restore-test.sh (.sql.gz) leaked Docker volume(s): $leaked_legacy_vols" >&2; exit 1; }

step "shared heavy-job flock contention check (sync, backfill, backup, restore-test)"
(
  exec 8>"$STOCKHUB_LOCK_FILE"
  flock -x 8
  check_locked() {
    local label="$1"
    shift
    local out rc
    set +e
    out="$("$@" 8>&- 2>&1)"
    rc=$?
    set -e
    if [[ $rc -eq 0 ]]; then
      echo "ERROR: $label ran while heavy-job.lock was held" >&2
      return 1
    fi
    if ! grep -qE 'timed[ _]out[ _]waiting[ _]for' <<<"$out"; then
      echo "ERROR: $label failed without a lock timeout message: $out" >&2
      return 1
    fi
    echo "lock held blocked $label (exit $rc)"
  }
  check_locked "sync.sh jci" env STOCKHUB_DIR="$WORK" STOCKHUB_LOCK_TIMEOUT=1 SYNC_EXTRA_ARGS="--skip-ticker-list" bash "$ROOT/deploy/sync.sh" jci
  check_locked "sync.sh us" env STOCKHUB_DIR="$WORK" STOCKHUB_LOCK_TIMEOUT=1 SYNC_EXTRA_ARGS="--skip-ticker-list" bash "$ROOT/deploy/sync.sh" us
  check_locked "backfill-signals.sh" env STOCKHUB_DIR="$WORK" STOCKHUB_LOCK_TIMEOUT=1 bash "$ROOT/deploy/backfill-signals.sh"
  check_locked "data-jobs.sh" env STOCKHUB_DIR="$WORK" STOCKHUB_LOCK_TIMEOUT=1 DATA_JOBS_STEPS="actions-check" bash "$ROOT/deploy/data-jobs.sh"
  check_locked "backup.sh" env STOCKHUB_DIR="$WORK" BACKUP_DIR="$WORK/backups" STOCKHUB_LOCK_TIMEOUT=1 bash "$ROOT/deploy/backup.sh"
  check_locked "restore-test.sh" env BACKUP_DIR="$WORK/backups" STATE_DIR="$WORK/lock-test-state" STOCKHUB_LOCK_TIMEOUT=1 bash "$ROOT/deploy/restore-test.sh"

  # #361: deploy.sh defers cleanly (exit 0) when heavy-job.lock is held and restarts no containers
  printf '0.0.0\n' > "$WORK/deployed-tag"
  printf 'v0.0.1\n' > "$WORK/pin"
  before_state=""
  for svc in db backend frontend; do
    cid="$(compose ps -q "$svc")"
    before_state+="${svc}:${cid}:$(docker inspect --format '{{.State.StartedAt}}' "$cid") "
  done
  deploy_out="$(STOCKHUB_DIR="$WORK" STOCKHUB_LOCK_FILE="$STOCKHUB_LOCK_FILE" DEPLOY_HEAVY_LOCK_TIMEOUT=1 DEPLOY_SKIP_REGISTRY=1 bash "$ROOT/deploy/deploy.sh" 8>&- 2>&1)"
  grep -q 'deferring deploy of 0.0.1' <<<"$deploy_out" || { echo "ERROR: deploy.sh did not defer under held lock: $deploy_out" >&2; exit 1; }
  [[ "$(cat "$WORK/deployed-tag")" == "0.0.0" ]] || { echo "ERROR: deploy.sh changed deployed-tag while locked" >&2; exit 1; }
  after_state=""
  for svc in db backend frontend; do
    cid="$(compose ps -q "$svc")"
    after_state+="${svc}:${cid}:$(docker inspect --format '{{.State.StartedAt}}' "$cid") "
  done
  [[ "$before_state" == "$after_state" ]] || { echo "ERROR: deploy.sh restarted containers while locked" >&2; exit 1; }
  echo "lock held deferred deploy.sh cleanly (containers unchanged)"
)

echo; echo "smoke test passed"
