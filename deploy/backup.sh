#!/usr/bin/env bash
# Nightly local pg_dump of the StockHub database in custom format (-Fc): 7 daily + 4 weekly + 3 monthly copies.
# Writes directly to a bind-mounted seekable file (-f) so TOC data offsets are present for parallel pg_restore -j.
# Uses zstd:3 when supported by the database image (PostgreSQL 18+), otherwise gzip:3.
# The off-host copy is made from the Proxmox host (Elymas): `pct pull` plus rclone to Google Drive after
# the 01:00 WIB vzdump job, so no Drive token lives on this guest. Dumps hold all data (no secrets):
# dir is stockhub:stockhub mode 750, files 640.
set -euo pipefail
umask 027

DIR="${STOCKHUB_DIR:-/opt/stockhub}"
OUT="${BACKUP_DIR:-/var/backups/stockhub}"
BACKUP_MEMORY="${BACKUP_MEMORY:-512m}"
LOCK_FILE="${STOCKHUB_LOCK_FILE:-/var/lib/stockhub/heavy-job.lock}"
LOCK_TIMEOUT="${STOCKHUB_LOCK_TIMEOUT:-7200}"
mkdir -p "$OUT" "$(dirname "$LOCK_FILE")"
OUT="$(cd "$OUT" && pwd)"

exec 9>"$LOCK_FILE"
flock -w "$LOCK_TIMEOUT" 9 || { echo "ERROR: timed out waiting for $LOCK_FILE" >&2; exit 1; }

compose() { docker compose -f "$DIR/docker-compose.prod.yml" --env-file "$DIR/.env" --env-file "$DIR/release.env" "$@"; }

db_cid="$(compose ps -q db)"
[[ -n "$db_cid" ]] || { echo "ERROR: db container is not running" >&2; exit 1; }
db_net="$(docker inspect --format '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' "$db_cid" | awk '{print $1}')"
db_image="$(docker inspect --format '{{.Config.Image}}' "$db_cid")"
[[ -n "$db_net" && -n "$db_image" ]] || { echo "ERROR: could not inspect db container" >&2; exit 1; }

day="$(date +%F)"
tmp_name=".daily-$day.dump.tmp"
tmp="$OUT/$tmp_name"
target="$OUT/daily-$day.dump"
pg_env="$(mktemp)"
chmod 600 "$pg_env"
cleanup() { rm -f "$tmp" "$pg_env"; }
trap cleanup EXIT
: > "$tmp"

# Pass only Postgres settings into the one-shot client container (never unrelated keys from .env).
grep -E '^(POSTGRES_USER|POSTGRES_DB|POSTGRES_PASSWORD)=' "$DIR/.env" > "$pg_env" || true
grep -q '^POSTGRES_PASSWORD=' "$pg_env" || { echo "ERROR: POSTGRES_PASSWORD missing in $DIR/.env" >&2; exit 1; }

# Run pg_dump in a bounded one-shot client container so it writes a seekable file with TOC offsets.
docker run --rm \
  --network "$db_net" \
  --memory "$BACKUP_MEMORY" \
  --cap-drop ALL \
  --cap-add CHOWN \
  --cap-add DAC_OVERRIDE \
  --cap-add FOWNER \
  --security-opt no-new-privileges:true \
  --env-file "$pg_env" \
  -e "TMP_NAME=$tmp_name" \
  -e "BACKUP_COMPRESS=${BACKUP_COMPRESS:-}" \
  -e "TARGET_UID=$(id -u)" \
  -e "TARGET_GID=$(id -g)" \
  -v "$OUT:/backups" \
  --entrypoint sh \
  "$db_image" -ec '
    umask 027
    export PGPASSWORD="${POSTGRES_PASSWORD:?POSTGRES_PASSWORD is not set}"
    if [ -n "${BACKUP_COMPRESS:-}" ]; then
      compress="$BACKUP_COMPRESS"
    elif pg_config --configure 2>/dev/null | grep -q -- "--with-zstd"; then
      compress="zstd:3"
    else
      compress="gzip:3"
    fi
    pg_dump -h db -U "${POSTGRES_USER:-stockhub}" -d "${POSTGRES_DB:-stockhub}" \
      --format=custom --compress="$compress" --no-owner -f "/backups/$TMP_NAME"
    pg_restore --list "/backups/$TMP_NAME" >/dev/null
    chown "$TARGET_UID:$TARGET_GID" "/backups/$TMP_NAME"
    chmod 0640 "/backups/$TMP_NAME"
    printf "backup format=custom compress=%s\n" "$compress"
  '

[[ -s "$tmp" ]] || { echo "empty dump" >&2; exit 1; }
mv -f "$tmp" "$target"
rm -f "$pg_env"
trap - EXIT

# Sunday copy kept for 4 weeks
if [[ "$(date +%u)" == "7" ]]; then cp -f "$target" "$OUT/weekly-$day.dump"; fi
# First of the month copy kept for about 3 months
if [[ "$(date +%d)" == "01" ]]; then cp -f "$target" "$OUT/monthly-$(date +%Y-%m).dump"; fi

# Prune both custom dumps and legacy .sql.gz files during transition
find "$OUT" -maxdepth 1 -type f \( -name 'daily-*.dump' -o -name 'daily-*.sql.gz' \) -mtime +7 -delete
find "$OUT" -maxdepth 1 -type f \( -name 'weekly-*.dump' -o -name 'weekly-*.sql.gz' \) -mtime +28 -delete
find "$OUT" -maxdepth 1 -type f \( -name 'monthly-*.dump' -o -name 'monthly-*.sql.gz' \) -mtime +95 -delete
echo "backup ok: $target ($(du -h "$target" | cut -f1))"
