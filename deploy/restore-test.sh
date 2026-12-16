#!/usr/bin/env bash
# Restore test: load a dump (.dump custom format or legacy .sql.gz) into a throwaway PostgreSQL container
# and check it, without touching the live database. Usage: restore-test.sh [dump] (default: newest daily dump)
# Result goes to journald and to $STATE_DIR/last-restore-test, one line:
#   date=YYYY-MM-DD file=<dump> result=OK|FAIL tables=N rows=N [signal_tables=...]
# The Proxmox host's nightly backup hook reads it with `pct pull` and fails when it is FAIL or over 35 days old.
set -euo pipefail
umask 027

OUT="${BACKUP_DIR:-/var/backups/stockhub}"
STATE_DIR="${STATE_DIR:-/var/lib/stockhub}"
IMAGE="${PG_IMAGE:-postgres:18-alpine}"   # keep the major in step with docker-compose.prod.yml
MEMORY="${RESTORE_MEMORY:-1g}"
SHM_SIZE="${RESTORE_SHM_SIZE:-256m}"
JOBS="${RESTORE_JOBS:-2}"
MIN_FREE_MB="${RESTORE_MIN_FREE_MB:-2048}"
DISK_MULTIPLIER="${RESTORE_DISK_MULTIPLIER:-12}"
REQUIRE_SIGNAL_TABLES="${REQUIRE_SIGNAL_TABLES:-0}"
LOCK_FILE="${STOCKHUB_LOCK_FILE:-/var/lib/stockhub/heavy-job.lock}"
LOCK_TIMEOUT="${STOCKHUB_LOCK_TIMEOUT:-7200}"
NAME="stockhub-restore-test-$$"

file="${1:-$(find "$OUT" -maxdepth 1 -type f \( -name 'daily-*.dump' -o -name 'daily-*.sql.gz' \) -printf '%T@ %p\n' 2>/dev/null | sort -rn | head -n1 | cut -d' ' -f2- || true)}"
mkdir -p "$STATE_DIR"

record() { # result, detail (single line of key=value pairs, read by the host's nightly hook)
  printf 'date=%s file=%s result=%s %s\n' "$(date +%F)" "$(basename "${file:-none}")" "$1" "$2" \
    > "$STATE_DIR/last-restore-test.tmp"
  mv -f "$STATE_DIR/last-restore-test.tmp" "$STATE_DIR/last-restore-test"
  echo "restore test $1: $2"
}
cleanup() { docker rm -fv "$NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT
fail() { record FAIL "tables=0 rows=0 error=\"${1// /_}\""; exit 1; }

[[ -n "$file" && -s "$file" ]] || fail "no dump found in $OUT"

mkdir -p "$(dirname "$LOCK_FILE")"
exec 9>"$LOCK_FILE"
flock -w "$LOCK_TIMEOUT" 9 || fail "timed out waiting for $LOCK_FILE"

case "$file" in
  *.dump) format="custom" ;;
  *.sql.gz) format="sql.gz" ;;
  *) fail "unsupported dump extension (expected .dump or .sql.gz)" ;;
esac

if [[ "$format" == "sql.gz" ]]; then
  gzip -t "$file" || fail "dump is not a valid gzip file"
fi

# Check free disk space on the Docker host filesystem before creating the scratch cluster
docker_root="$(docker info --format '{{.DockerRootDir}}' 2>/dev/null || echo /var/lib/docker)"
if ! avail_kb="$(df -Pk "$docker_root" 2>/dev/null | awk 'NR==2 {print $4}')" || [[ -z "$avail_kb" ]]; then
  avail_kb="$(df -Pk / | awk 'NR==2 {print $4}')"
fi
dump_bytes="$(stat -c '%s' "$file")"
dump_kb=$(( (dump_bytes + 1023) / 1024 ))
min_kb=$(( MIN_FREE_MB * 1024 ))
need_kb=$(( dump_kb * DISK_MULTIPLIER ))
if (( need_kb < min_kb )); then
  need_kb="$min_kb"
fi
if (( avail_kb < need_kb )); then
  fail "insufficient free disk (avail ${avail_kb}KB < need ${need_kb}KB)"
fi

# Throwaway server: no network, random password that is never stored, removed on exit
run_args=(
  docker run -d --name "$NAME" --network none
  --memory "$MEMORY" --shm-size "$SHM_SIZE"
  -e "POSTGRES_PASSWORD=$(openssl rand -hex 16)"
  -e POSTGRES_DB=restore_test
)
if [[ "$format" == "custom" ]]; then
  file_abs="$(cd "$(dirname "$file")" && pwd)/$(basename "$file")"
  run_args+=(-v "$file_abs:/backup/input:ro")
fi

"${run_args[@]}" "$IMAGE" \
  postgres -c shared_buffers=128MB -c maintenance_work_mem=128MB -c synchronous_commit=off -c max_wal_size=2GB >/dev/null \
  || fail "could not start the scratch container"

for _ in $(seq 1 60); do
  docker exec "$NAME" pg_isready -U postgres -d restore_test >/dev/null 2>&1 && break
  sleep 2
done
docker exec "$NAME" pg_isready -U postgres -d restore_test >/dev/null 2>&1 || fail "scratch server did not start"

if [[ "$format" == "custom" ]]; then
  docker exec "$NAME" pg_restore --list /backup/input >/dev/null \
    || fail "dump is not a valid custom archive"
  docker exec "$NAME" pg_restore -U postgres -d restore_test --no-owner --exit-on-error -j "$JOBS" /backup/input \
    || fail "restore reported errors"
else
  # Legacy plain-SQL gzipped dumps were made with --no-owner, so they restore as the scratch superuser
  gunzip -c "$file" | docker exec -i "$NAME" psql -U postgres -d restore_test -v ON_ERROR_STOP=1 -q -o /dev/null \
    || fail "restore reported errors"
fi

tables="$(docker exec "$NAME" psql -U postgres -d restore_test -Atc \
  "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'")"
[[ "${tables:-0}" -gt 0 ]] || fail "restored database has no tables"
rows="$(docker exec "$NAME" psql -U postgres -d restore_test -Atc \
  "SELECT coalesce(sum((xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %I.%I', schemaname, relname), false, true, '')))[1]::text::bigint), 0)
   FROM pg_stat_user_tables")"

missing_core="$(docker exec "$NAME" psql -U postgres -d restore_test -Atc "
  SELECT string_agg(t, ',')
  FROM unnest(ARRAY[
    'alembic_version','indexes','tickers','prices',
    'technical_indicators','key_metrics','sync_status','sync_jobs'
  ]) AS t
  WHERE to_regclass('public.' || t) IS NULL
")"
[[ -z "$missing_core" ]] || fail "missing core tables: ${missing_core}"

signal_present="$(docker exec "$NAME" psql -U postgres -d restore_test -Atc "
  SELECT count(*)
  FROM unnest(ARRAY['signal_events','signal_outcomes','signal_bucket_stats']) AS t
  WHERE to_regclass('public.' || t) IS NOT NULL
")"
signal_detail="signal_tables=${signal_present}"
if [[ "$signal_present" -eq 3 ]]; then
  signal_counts="$(docker exec "$NAME" psql -U postgres -d restore_test -Atc "
    SELECT format('signal_events=%s signal_outcomes=%s signal_bucket_stats=%s',
      (SELECT count(*) FROM public.signal_events),
      (SELECT count(*) FROM public.signal_outcomes),
      (SELECT count(*) FROM public.signal_bucket_stats))
  ")"
  signal_detail="signal_tables=3 ${signal_counts}"
elif [[ "$signal_present" -gt 0 ]]; then
  fail "incomplete signal tables (${signal_present}/3)"
elif [[ "$REQUIRE_SIGNAL_TABLES" == "1" ]]; then
  fail "signal tables missing (REQUIRE_SIGNAL_TABLES=1)"
fi

record OK "tables=${tables} rows=${rows} ${signal_detail}"
