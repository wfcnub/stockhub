#!/usr/bin/env bash
# Daily data jobs after the price sync (#143 macro, #192 corporate actions):
#   macro-sync    python -m app.macro sync      (FRED + Yahoo series; exit 0 ok, 2 some failed, 1 all failed)
#   regime-compute python -m app.regime compute (market regimes from the fresh macro data; exit 1 on failure)
#   actions-sync  python -m app.actions sync    (Yahoo dividends and splits; same exit codes)
#   actions-check python -m app.actions check   (read-only: splits whose stored prices look unadjusted)
#   calendar-sync python -m app.calendar_events sync (#282 earnings, FOMC, BoJ, BI RDG; exit 0 ok, 2 some failed, 1 all failed; needs migration 0014)
# Steps run one after another in one heavy-job.lock hold, each in a memory-bounded one-shot backend
# container. A failed step never skips the next one. This script never rewrites stored prices:
# a price regrade needs Aditya's approval, a backup and a tested restore.
# Exit 0 when every step ended 0 or 2 (partial failures are logged as WARN), 1 otherwise.
set -euo pipefail
umask 027

DIR="${STOCKHUB_DIR:-/opt/stockhub}"
DATA_JOBS_MEMORY="${DATA_JOBS_MEMORY:-768m}"
DATA_JOBS_CPU_SHARES="${DATA_JOBS_CPU_SHARES:-256}"
DATA_JOBS_NICE="${DATA_JOBS_NICE:-19}"
DATA_JOBS_STEPS="${DATA_JOBS_STEPS:-macro-sync regime-compute actions-sync actions-check calendar-sync}"
LOCK_FILE="${STOCKHUB_LOCK_FILE:-/var/lib/stockhub/heavy-job.lock}"
LOCK_TIMEOUT="${DATA_JOBS_LOCK_TIMEOUT:-${STOCKHUB_LOCK_TIMEOUT:-7200}}"

for step in $DATA_JOBS_STEPS; do
  case "$step" in
    macro-sync | regime-compute | actions-sync | actions-check | calendar-sync) ;;
    *)
      echo "ERROR: unsupported step: $step (expected macro-sync, regime-compute, actions-sync, actions-check, calendar-sync)" >&2
      exit 2
      ;;
  esac
done

mkdir -p "$(dirname "$LOCK_FILE")"
exec 9>"$LOCK_FILE"
flock -w "$LOCK_TIMEOUT" 9 || { echo "ERROR: timed out waiting for $LOCK_FILE" >&2; exit 1; }

compose() { docker compose -f "$DIR/docker-compose.prod.yml" --env-file "$DIR/.env" --env-file "$DIR/release.env" "$@"; }

read_env_var() {
  local key="$1"
  local line
  line="$(grep -m1 -E "^${key}=" "$DIR/.env" || true)"
  printf '%s' "${line#*=}"
}

backend_cid="$(compose ps -q backend || true)"
if [[ -n "$backend_cid" ]]; then
  net="$(docker inspect --format '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' "$backend_cid" | awk '{print $1}')"
  backend_image="$(docker inspect --format '{{.Config.Image}}' "$backend_cid")"
else
  db_cid="$(compose ps -q db)"
  [[ -n "$db_cid" ]] || { echo "ERROR: neither backend nor db container is running" >&2; exit 1; }
  net="$(docker inspect --format '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' "$db_cid" | awk '{print $1}')"
  tag_line="$(grep -m1 -E '^STOCKHUB_TAG=' "$DIR/release.env" || true)"
  tag="${tag_line#*=}"
  [[ -n "$tag" ]] || { echo "ERROR: STOCKHUB_TAG missing in $DIR/release.env" >&2; exit 1; }
  backend_image="ghcr.io/wfcnub/stockhub-backend:${tag}"
fi
[[ -n "$net" && -n "$backend_image" ]] || { echo "ERROR: could not determine compose network/image" >&2; exit 1; }

pg_user="$(read_env_var POSTGRES_USER)"
pg_user="${pg_user:-stockhub}"
pg_db="$(read_env_var POSTGRES_DB)"
pg_db="${pg_db:-stockhub}"
pg_pass="$(read_env_var POSTGRES_PASSWORD)"
[[ -n "$pg_pass" ]] || { echo "ERROR: POSTGRES_PASSWORD missing in $DIR/.env" >&2; exit 1; }

run_env="$(mktemp)"
chmod 600 "$run_env"
cleanup() { rm -f "$run_env"; }
trap cleanup EXIT
{
  printf 'DATABASE_URL=postgresql://%s:%s@db:5432/%s\n' "$pg_user" "$pg_pass" "$pg_db"
  printf 'CORS_ORIGINS=[]\n'
} > "$run_env"

run_step() {
  local step="$1"
  local -a cli
  case "$step" in
    macro-sync) cli=(python -m app.macro sync) ;;
    regime-compute) cli=(python -m app.regime compute) ;;
    actions-sync) cli=(python -m app.actions sync) ;;
    actions-check) cli=(python -m app.actions check) ;;
    calendar-sync) cli=(python -m app.calendar_events sync) ;;
  esac
  # 9>&-: the container client must not inherit the heavy-job lock descriptor
  docker run --rm \
    --network "$net" \
    --memory "$DATA_JOBS_MEMORY" \
    --cpu-shares "$DATA_JOBS_CPU_SHARES" \
    --read-only \
    --tmpfs /tmp \
    --cap-drop ALL \
    --security-opt no-new-privileges:true \
    --env-file "$run_env" \
    -e "DATA_JOBS_NICE=$DATA_JOBS_NICE" \
    --entrypoint sh \
    "$backend_image" -ec 'exec nice -n "$DATA_JOBS_NICE" "$@"' _ "${cli[@]}" 9>&-
}

overall=0
for step in $DATA_JOBS_STEPS; do
  echo "data-jobs: $step start"
  rc=0
  run_step "$step" || rc=$?
  case "$rc" in
    0) echo "data-jobs: $step ok" ;;
    2) echo "data-jobs: WARN $step finished with some failures (exit 2)" ;;
    *)
      echo "data-jobs: ERROR $step failed (exit $rc)" >&2
      overall=1
      ;;
  esac
done
echo "data-jobs: done steps=[$DATA_JOBS_STEPS] status=$([[ $overall -eq 0 ]] && echo ok || echo failed)"
exit "$overall"
