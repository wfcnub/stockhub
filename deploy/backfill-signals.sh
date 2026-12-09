#!/usr/bin/env bash
# Guarded one-shot signal history wrapper (#138) around `python -m app.signals` (#132).
# Supports `backfill` (~45 min single-threaded for JCI), `update`, and `rebuild-stats` inside a
# memory- and CPU-bounded one-shot backend container under nice/ionice, sharing
# /var/lib/stockhub/heavy-job.lock with sync.sh, backup.sh, and restore-test.sh.
set -euo pipefail
umask 027

DIR="${STOCKHUB_DIR:-/opt/stockhub}"
BACKFILL_MEMORY="${BACKFILL_MEMORY:-768m}"
BACKFILL_CPU_SHARES="${BACKFILL_CPU_SHARES:-256}"
BACKFILL_NICE="${BACKFILL_NICE:-19}"
BACKFILL_COMMAND="${BACKFILL_COMMAND:-backfill}"
BACKFILL_INDEX_CODE="${BACKFILL_INDEX_CODE:-JCI}"
BACKFILL_CHUNK_SIZE="${BACKFILL_CHUNK_SIZE:-25}"
LOCK_FILE="${STOCKHUB_LOCK_FILE:-/var/lib/stockhub/heavy-job.lock}"
LOCK_TIMEOUT="${BACKFILL_LOCK_TIMEOUT:-${STOCKHUB_LOCK_TIMEOUT:-7200}}"
read -r -a EXTRA_ARGS <<< "${BACKFILL_EXTRA_ARGS:-}"

case "$BACKFILL_COMMAND" in
  backfill|update|rebuild-stats) ;;
  *)
    echo "ERROR: unsupported BACKFILL_COMMAND: $BACKFILL_COMMAND (expected backfill, update, or rebuild-stats)" >&2
    exit 2
    ;;
esac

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

cli_args=(python -m app.signals "$BACKFILL_COMMAND")
if [[ "$BACKFILL_COMMAND" == "backfill" || "$BACKFILL_COMMAND" == "update" ]]; then
  if [[ -n "$BACKFILL_INDEX_CODE" ]]; then
    cli_args+=(--index "$BACKFILL_INDEX_CODE")
  fi
  if [[ -n "$BACKFILL_CHUNK_SIZE" ]]; then
    cli_args+=(--chunk-size "$BACKFILL_CHUNK_SIZE")
  fi
fi
if [[ ${#EXTRA_ARGS[@]} -gt 0 ]]; then
  cli_args+=("${EXTRA_ARGS[@]}")
fi
if [[ $# -gt 0 ]]; then
  cli_args+=("$@")
fi

docker run --rm \
  --network "$net" \
  --memory "$BACKFILL_MEMORY" \
  --cpu-shares "$BACKFILL_CPU_SHARES" \
  --read-only \
  --tmpfs /tmp \
  --cap-drop ALL \
  --security-opt no-new-privileges:true \
  --env-file "$run_env" \
  -e "BACKFILL_NICE=$BACKFILL_NICE" \
  --entrypoint sh \
  "$backend_image" -ec '
    if command -v ionice >/dev/null 2>&1 && ionice -c 3 true >/dev/null 2>&1; then
      exec ionice -c 3 nice -n "$BACKFILL_NICE" "$@"
    elif command -v ionice >/dev/null 2>&1 && ionice -c 2 -n 7 true >/dev/null 2>&1; then
      exec ionice -c 2 -n 7 nice -n "$BACKFILL_NICE" "$@"
    else
      exec nice -n "$BACKFILL_NICE" "$@"
    fi
  ' _ "${cli_args[@]}"

echo "signal backfill ok: command=$BACKFILL_COMMAND index=${BACKFILL_INDEX_CODE:-ALL}"
