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

# A new password per run, never stored outside the temp dir (mode 600)
umask 077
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

step "sync.sh with a tiny run (--skip-ticker-list: no ticker source needed, no network)"
STOCKHUB_DIR="$WORK" SYNC_EXTRA_ARGS="--skip-ticker-list" bash "$ROOT/deploy/sync.sh"

step "stack up (backend and frontend healthchecks)"
compose up -d --wait

step "backend /health from inside the network"
compose exec -T backend python -c "import urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=5); print(r.status, r.read().decode()); raise SystemExit(0 if r.status == 200 else 1)"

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

step "backup.sh (custom format -Fc) and restore-test.sh (.dump)"
STOCKHUB_DIR="$WORK" BACKUP_DIR="$WORK/backups" bash "$ROOT/deploy/backup.sh"
dump_file="$(find "$WORK/backups" -maxdepth 1 -type f -name 'daily-*.dump' | head -n1 || true)"
[[ -n "$dump_file" && -s "$dump_file" ]] || { echo "missing custom dump in $WORK/backups" >&2; exit 1; }
BACKUP_DIR="$WORK/backups" STATE_DIR="$WORK/state" bash "$ROOT/deploy/restore-test.sh"
cat "$WORK/state/last-restore-test"
grep -qE 'result=OK tables=([89]|[1-9][0-9]+) ' "$WORK/state/last-restore-test"

step "restore-test.sh legacy .sql.gz compatibility"
compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --clean --if-exists' \
  | gzip -1 > "$WORK/backups/legacy-smoke.sql.gz"
BACKUP_DIR="$WORK/backups" STATE_DIR="$WORK/state" bash "$ROOT/deploy/restore-test.sh" "$WORK/backups/legacy-smoke.sql.gz"
cat "$WORK/state/last-restore-test"
grep -q 'file=legacy-smoke.sql.gz' "$WORK/state/last-restore-test"
grep -q 'result=OK' "$WORK/state/last-restore-test"

echo; echo "smoke test passed"
