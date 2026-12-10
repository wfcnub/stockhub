#!/usr/bin/env bash
# Daily data sync with the standalone worker CLI (python -m app.sync run --index <code>), run in a
# one-shot backend container on the compose network. The API stays untouched.
# Accepts an optional region argument (jci, us, jp, hk, sg, my; default jci / $SYNC_REGION) so
# stockhub-sync@.service can run per-market waves in native timezones while sharing heavy-job.lock.
# Exit codes of the worker: 0 ok or cancelled, 1 failed, 2 done but some tickers failed (warning),
# 3 another sync for the index is already running (skip).
set -euo pipefail

if [[ $# -gt 1 ]]; then
  echo "ERROR: usage: $(basename "$0") [region]" >&2
  exit 2
fi

DIR="${STOCKHUB_DIR:-/opt/stockhub}"
REGION="${1:-${SYNC_REGION:-jci}}"
REGION="${REGION,,}"
[[ "$REGION" =~ ^[a-z0-9_-]+$ ]] || { echo "ERROR: invalid sync region '$REGION'" >&2; exit 2; }

load_region_env() {
  local env_file="${SYNC_CONFIG_DIR:-$DIR/sync.d}/${REGION}.env"
  [[ -f "$env_file" ]] || return 0
  local line key val
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    [[ -z "${line//[[:space:]]/}" || "$line" =~ ^[[:space:]]*# ]] && continue
    [[ "$line" =~ ^[[:space:]]*([A-Z0-9_]+)=(.*)$ ]] || continue
    key="${BASH_REMATCH[1]}"
    val="${BASH_REMATCH[2]}"
    case "$key" in
      SYNC_INDEX_CODES|SYNC_INDEX_CODE|SYNC_INDEX_NAME|SYNC_YF_SUFFIX|SYNC_ENSURE_INDEX|SYNC_EXTRA_ARGS|STOCKHUB_LOCK_TIMEOUT)
        ;;
      *)
        echo "WARNING: ignoring unsupported key $key in $env_file" >&2
        continue
        ;;
    esac
    if [[ "$val" =~ ^\"(.*)\"[[:space:]]*$ ]]; then
      val="${BASH_REMATCH[1]}"
    elif [[ "$val" =~ ^\'(.*)\'[[:space:]]*$ ]]; then
      val="${BASH_REMATCH[1]}"
    else
      val="${val#"${val%%[![:space:]]*}"}"
      val="${val%"${val##*[![:space:]]}"}"
    fi
    if [[ -z "${!key+x}" ]]; then
      printf -v "$key" '%s' "$val"
    fi
  done < "$env_file"
}

load_region_env

INDEX_CODES=()
if [[ -n "${SYNC_INDEX_CODES:-}" ]]; then
  codes_raw="${SYNC_INDEX_CODES//,/ }"
  read -r -a INDEX_CODES <<< "$codes_raw"
elif [[ -n "${SYNC_INDEX_CODE:-}" ]]; then
  INDEX_CODES=("$SYNC_INDEX_CODE")
else
  case "$REGION" in
    jci) INDEX_CODES=("JCI") ;;
    us) INDEX_CODES=("SP500" "NDX" "US_ETF") ;;
    jp) INDEX_CODES=("NIKKEI") ;;
    hk) INDEX_CODES=("HKEX") ;;
    sg) INDEX_CODES=("SGX") ;;
    my) INDEX_CODES=("KLSE") ;;
    *)
      echo "ERROR: unknown sync region '$REGION' (expected jci, us, jp, hk, sg, my)" >&2
      exit 2
      ;;
  esac
fi

[[ ${#INDEX_CODES[@]} -gt 0 ]] || { echo "ERROR: no index codes resolved for region '$REGION'" >&2; exit 2; }
for i in "${!INDEX_CODES[@]}"; do
  code="${INDEX_CODES[$i]^^}"
  [[ "$code" =~ ^[A-Z0-9_-]+$ ]] || { echo "ERROR: invalid index code '$code'" >&2; exit 2; }
  INDEX_CODES[i]="$code"
done

LOCK_FILE="${STOCKHUB_LOCK_FILE:-/var/lib/stockhub/heavy-job.lock}"
LOCK_TIMEOUT="${STOCKHUB_LOCK_TIMEOUT:-7200}"
# Extra worker options, space separated (smoke test: --skip-ticker-list, so no network is needed)
read -r -a EXTRA_ARGS <<< "${SYNC_EXTRA_ARGS:-}"

mkdir -p "$(dirname "$LOCK_FILE")"
exec 9>"$LOCK_FILE"
flock -w "$LOCK_TIMEOUT" 9 || { echo "ERROR: timed out waiting for $LOCK_FILE" >&2; exit 1; }

compose() { docker compose -f "$DIR/docker-compose.prod.yml" --env-file "$DIR/.env" --env-file "$DIR/release.env" "$@"; }

ensure_index() {
  local code="$1"
  local name suffix
  if [[ "$code" == "JCI" ]]; then
    name="${SYNC_INDEX_NAME:-Jakarta Composite Index}"
    suffix="${SYNC_YF_SUFFIX:-.JK}"
  else
    name="${SYNC_INDEX_NAME:-$code}"
    suffix="${SYNC_YF_SUFFIX:-}"
  fi

  # The worker needs the index row to exist: create it once, idempotently (no error if present)
  compose run --rm --no-deps -T \
    -e INDEX_CODE="$code" -e INDEX_NAME="$name" -e YF_SUFFIX="$suffix" \
    backend python - <<'PY'
import os

from sqlalchemy import select

from app.db.database import SessionLocal
from app.models import Index

code = os.environ["INDEX_CODE"].upper()
with SessionLocal() as db:
    if db.scalar(select(Index).where(Index.code == code)) is None:
        db.add(Index(code=code, name=os.environ["INDEX_NAME"],
                     yfinance_suffix=os.environ["YF_SUFFIX"], is_active=True))
        db.commit()
        print(f"created index {code}")
    else:
        print(f"index {code} exists")
PY
}

failed_indexes=()
for code in "${INDEX_CODES[@]}"; do
  if [[ "$code" == "JCI" || "${SYNC_ENSURE_INDEX:-0}" == "1" ]]; then
    ensure_index "$code"
  fi

  set +e
  compose run --rm --no-deps -T backend python -m app.sync run --index "$code" ${EXTRA_ARGS[@]+"${EXTRA_ARGS[@]}"}
  rc=$?
  set -e

  case "$rc" in
    0) echo "sync ok ($REGION/$code)" ;;
    2) echo "WARNING: sync finished for $REGION/$code but some tickers failed (see sync_status and sync_jobs.error_message)" ;;
    3) echo "another sync for $REGION/$code is already running; skipping" ;;
    *)
      echo "ERROR: sync failed for $REGION/$code (exit $rc)" >&2
      failed_indexes+=("$code:$rc")
      ;;
  esac
done

if [[ ${#failed_indexes[@]} -gt 0 ]]; then
  echo "ERROR: sync wave failed for region=$REGION failed=${failed_indexes[*]}" >&2
  exit 1
fi

echo "sync wave ok: region=$REGION indexes=${INDEX_CODES[*]}"
