# PostgreSQL Major Upgrade Plan (18 -> 19, CT 202 `stockhub`)

Status: **not scheduled** (`Refs #59`). StockHub stays on `postgres:18-alpine` (PostgreSQL 18 community EOL: November 2030) until the pre-conditions below are cleared. Major `postgres` updates in Dependabot (including PR #15) are ignored in `.github/dependabot.yml` so they cannot bump the image by accident.

---

## 1. Why PR #15 cannot be merged directly

`docker-compose.prod.yml` mounts `pgdata:/var/lib/postgresql`. Official PostgreSQL 18+ Docker images set `PGDATA=/var/lib/postgresql/<major>/docker`:

- PostgreSQL 18 stores its cluster under `/var/lib/postgresql/18/docker`.
- PostgreSQL 19 expects its cluster under `/var/lib/postgresql/19/docker`.

If `postgres:19-alpine` were merged directly into `master` and tagged:

1. `deploy/deploy.sh` would pull the updated `docker-compose.prod.yml` and start `postgres:19-alpine`.
2. Seeing no `/var/lib/postgresql/19/docker`, the entrypoint would run `initdb` on an **empty** database while leaving `/var/lib/postgresql/18/docker` untouched.
3. `deploy.sh` would run `alembic upgrade head` on that empty database, `GET /health` (`SELECT 1`) would return `200`, and production would come up empty with no rollback triggered.

---

## 2. Chosen approach: logical dump and restore

Live CT 202 baseline (observed read-only by Elymas on 2026-12-08 22:11 WIB):

| Item | Observed value |
|---|---|
| Shared rootfs (`/`, `/var/lib/docker`, `/var/backups/stockhub`) | `/dev/mapper/pve-vm--202--disk--0`: 30G total, 7.1G used, **21G free** (26%) |
| Docker volume `stockhub_pgdata` | **3.838 GB** (`du`: 3.6G); `pg_database_size`: **2,997 MB** (PostgreSQL 18.7) |
| Latest dump (`daily-2026-12-08.sql.gz`) | **350,348,011 bytes** (335M) |
| `stockhub-backup.service` runtime | **95 s** (00:30:19–00:31:54 WIB, 361M peak memory) |
| Active timers & pin | All 4 `stockhub-*` timers active; `/opt/stockhub/pin` absent |

**Recommendation:** Use logical `pg_dump` + `psql` restore rather than `pg_upgrade`:

- Avoids binary/extension/collation edge cases across major versions and Alpine/musl rebuilds.
- Reuses the exact `backup.sh` / `restore-test.sh` format already exercised in production.
- Keeps `/var/lib/postgresql/18/docker` intact inside `stockhub_pgdata` for fast rollback (~4 GB PG 19 cluster + ~0.35 GB dump fits comfortably in the 21G free).
- `pg_upgrade` is only justified later if database size grows enough that logical restore exceeds an acceptable maintenance window.

---

## 3. Pre-conditions (clear before scheduling)

1. **Fix and verify off-host backups (Elymas + Aditya):** As of 2026-12-08, `pve-offsite-backup.timer` (01:00 WIB) has failed (`rc=1`) since 2026-11-25 with `invalid_grant` on `gdrive:`, the host hook reads `/var/lib/lxc/202/rootfs/var/backups/stockhub` (empty from the host namespace; needs `pct pull` or mount), and `/etc/pve/jobs.cfg` is absent (no `vzdump` archives). Today the local dump on CT 202's single disk is the only copy. Do not upgrade until off-host Drive backups pass end-to-end (or an approved on-demand `vzdump 202 --mode snapshot` + off-host copy is taken beforehand).
2. **Measure PG 19 restore time with a zero-downtime dry run (Elymas):** `stockhub-restore-test.service` has never run (first scheduled 2027-01-01 04:00 WIB) and `/var/lib/stockhub/last-restore-test` does not exist yet. Run a timed dry run without overwriting production state files, plus one PG 18 default run to populate `/var/lib/stockhub/last-restore-test`:
   ```bash
   time STATE_DIR=/tmp/pg19-dryrun PG_IMAGE=postgres:19-alpine \
     /opt/stockhub/bin/restore-test.sh /var/backups/stockhub/daily-<YYYY-MM-DD>.sql.gz
   rm -rf /tmp/pg19-dryrun
   /opt/stockhub/bin/restore-test.sh
   ```
3. **Decide `codenv` local test PostgreSQL (`backend/scripts/local-pg.sh`):** Ubuntu 26.04 (`resolute`) default apt repos on `codenv` ship `postgresql-18` (18.6) and have no `postgresql-19` package (`apt-cache policy postgresql-19` unavailable). Before merging the PG 19 PR, decide whether Elymas adds the PGDG apt repo on `codenv` (with Aditya's approval) or `local-pg.sh` temporarily stays on 18 while CI tests 19.
4. **Prepare the repo PG 19 PR (Kanae + Muichiro; wait to tag until CT 202 is pinned):**
   - `docker-compose.prod.yml` and `docker-compose.yml` -> `postgres:19-alpine`
   - `.github/workflows/ci.yml` -> `services.postgres.image: postgres:19-alpine`
   - `deploy/restore-test.sh` -> `IMAGE="${PG_IMAGE:-postgres:19-alpine}"` (`deploy.sh` does not sync `deploy/*.sh`; Elymas copies the updated script to `/opt/stockhub/bin/restore-test.sh` during cutover)
   - `backend/scripts/local-pg.sh` -> `PG_MAJOR=19` (once `postgresql-19` packages are available on `codenv`)
   - Update version references for `scripts/check_docs.py`: `README.md`, `AGENTS.md`, `DB_DESIGN.md`, `deploy/README.md`, `backend/README.md` (and `Hosts/stockhub.md` via Elymas)
   - Keep the `postgres` major ignore in `.github/dependabot.yml` so future major bumps (20+) also require a plan
5. **Aditya approval** for the maintenance window, pre-upgrade PVE snapshot/`vzdump`, and CT 202 changes (executed by Elymas).

---

## 4. Ownership

- **Kanae:** Repo PR (`compose`, `ci.yml`, `deploy/restore-test.sh`, docs), CI green.
- **Muichiro:** PR review/merge and `vX.Y.Z` tag after CT 202 is pinned.
- **Elymas:** All CT 202 and PVE host actions (dry-run timing, pin, timers, snapshot/`vzdump`, dump/restore, unpin, post-soak cleanup) after Aditya approves.

---

## 5. Cutover procedure (outside 17:30–18:30 WIB sync and 00:30–02:00 WIB backup windows)

### Phase 1 — Pin and release (no downtime)
1. On CT 202, pin the running version and stop all four timers once no unit is active:
   ```bash
   # deployed-tag holds X.Y.Z (e.g. 1.4.2); deploy.sh expects vX.Y.Z in pin:
   printf 'v%s\n' "$(tr -d '[:space:]' < /opt/stockhub/deployed-tag)" > /opt/stockhub/pin
   sudo systemctl stop stockhub-deploy.timer stockhub-sync-jci.timer stockhub-backup.timer stockhub-restore-test.timer
   # Also stop any other enabled stockhub-sync-*.timer units (e.g. stockhub-sync-us.timer) once active.
   ```
2. Pre-pull `postgres:19-alpine` on CT 202 and verify `df -h /` has at least 10G free.
3. Muichiro merges the PG 19 PR, cuts `vX.Y.Z`, and confirms both GHCR images are published (`stockhub-deploy.timer` is stopped and `/opt/stockhub/pin` is set, so auto-deploy will not jump ahead).

### Phase 2 — Freeze writes, final dump, and PVE snapshot (downtime starts)
```bash
cd /opt/stockhub
COMPOSE="docker compose -f /opt/stockhub/docker-compose.prod.yml --env-file /opt/stockhub/.env --env-file /opt/stockhub/release.env"
$COMPOSE stop frontend backend
```
1. Take a dedicated pre-upgrade dump (outside `daily-*` rotation) and verify gzip integrity:
   ```bash
   DUMP="/var/backups/stockhub/pre-pg19-$(date +%F).sql.gz"
   $COMPOSE exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --clean --if-exists' \
     | gzip -9 > "$DUMP"
   gzip -t "$DUMP" && ls -lh "$DUMP"
   ```
2. Record baseline row counts (`indexes`, `tickers`, `prices`, `key_metrics`, `technical_indicators`, `sync_status`, `sync_jobs`) and `alembic_version`:
   ```bash
   $COMPOSE exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "
     SELECT version_num FROM alembic_version;
     SELECT '\''indexes'\'', count(*) FROM indexes UNION ALL
     SELECT '\''tickers'\'', count(*) FROM tickers UNION ALL
     SELECT '\''prices'\'', count(*) FROM prices UNION ALL
     SELECT '\''key_metrics'\'', count(*) FROM key_metrics UNION ALL
     SELECT '\''technical_indicators'\'', count(*) FROM technical_indicators UNION ALL
     SELECT '\''sync_status'\'', count(*) FROM sync_status UNION ALL
     SELECT '\''sync_jobs'\'', count(*) FROM sync_jobs;
   "'
   ```
3. Stop Postgres and take a PVE protection copy (Elymas on PVE host, with Aditya's approval):
   ```bash
   $COMPOSE stop db
   ```
   - `pct snapshot 202 pre-pg19-upgrade` (seconds on `local-lvm` thin pool, 34% of 347.9G used).
   - If off-host backup is not already verified, also run `vzdump 202 --mode snapshot --compress zstd` (~3–8 min to PVE `local`, ~86G free).

### Phase 3 — Start PostgreSQL 19 and restore
1. Save compose state, update `docker-compose.prod.yml` and `release.env` to the PG 19 tag `<X.Y.Z>`, and update `/opt/stockhub/bin/restore-test.sh`:
   ```bash
   cp -f docker-compose.prod.yml docker-compose.prod.yml.pre-pg19
   cp -f release.env release.env.pre-pg19
   curl -fsSL "https://raw.githubusercontent.com/wfcnub/stockhub/v<X.Y.Z>/docker-compose.prod.yml" -o docker-compose.prod.yml
   curl -fsSL "https://raw.githubusercontent.com/wfcnub/stockhub/v<X.Y.Z>/deploy/restore-test.sh" -o /opt/stockhub/bin/restore-test.sh
   chmod 750 /opt/stockhub/bin/restore-test.sh
   echo "STOCKHUB_TAG=<X.Y.Z>" > release.env
   ```
2. Pull the new app images and start `db` (initializes `/var/lib/postgresql/19/docker`; `/var/lib/postgresql/18/docker` stays untouched):
   ```bash
   $COMPOSE pull
   $COMPOSE up -d --wait db
   $COMPOSE exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "SELECT version();"'
   ```
3. Restore the dump (fail fast on any SQL error) and refresh planner statistics:
   ```bash
   gunzip -c "$DUMP" | $COMPOSE exec -T db sh -c \
     'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -q -o /dev/null'
   $COMPOSE exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "ANALYZE;"'
   ```
4. Re-run the row-count + `alembic_version` query from Phase 2 and confirm exact parity.

### Phase 4 — Bring up the app and verify (downtime ends)
1. Run migrations (no-op if no schema changes) and start `backend` and `frontend`:
   ```bash
   $COMPOSE run --rm --no-deps backend alembic upgrade head
   $COMPOSE up -d --remove-orphans
   ```
2. Check container health (`docker compose ... ps`), `GET /health` (`200`), `GET /` (`version` == `<X.Y.Z>`), and `https://stockhub.hollowsyde.dev`.
3. Record the release and re-arm automation:
   ```bash
   echo "<X.Y.Z>" > /opt/stockhub/deployed-tag
   rm -f /opt/stockhub/pin
   sudo systemctl start stockhub-deploy.timer stockhub-sync-jci.timer stockhub-backup.timer stockhub-restore-test.timer
   # Also start any other enabled stockhub-sync-*.timer units (e.g. stockhub-sync-us.timer) once active.
   ```
4. Run `/opt/stockhub/bin/backup.sh` and `/opt/stockhub/bin/restore-test.sh` once manually to confirm PG 19 backups and `/var/lib/stockhub/last-restore-test` (`result=OK`).

### Phase 5 — Post-soak cleanup (7+ days later, Elymas + Aditya approval)
- Delete the thin snapshot (`pct delsnapshot 202 pre-pg19-upgrade`) so it does not stay open indefinitely.
- Once verified healthy on PG 19 (and after confirming `/var/lib/postgresql/19/docker/PG_VERSION` exists), reclaim ~3.8G inside `stockhub_pgdata` by removing `/var/lib/postgresql/18`.
- Remove `/var/backups/stockhub/pre-pg19-<YYYY-MM-DD>.sql.gz` once off-host PG 19 backups are confirmed.

---

## 6. Rollback

- **Level 1 — Fast compose rollback (~1–2 min, before keeping new PG 19 writes):**
  ```bash
  cd /opt/stockhub
  COMPOSE="docker compose -f /opt/stockhub/docker-compose.prod.yml --env-file /opt/stockhub/.env --env-file /opt/stockhub/release.env"
  $COMPOSE stop frontend backend db
  cp -f docker-compose.prod.yml.pre-pg19 docker-compose.prod.yml
  cp -f release.env.pre-pg19 release.env
  # restore PG 18 restore-test.sh (from the previous tag or backup) and keep /opt/stockhub/pin set
  $COMPOSE up -d --wait
  ```
  PostgreSQL 18 immediately mounts the untouched `/var/lib/postgresql/18/docker` directory with no dump restore required. Remove `/var/lib/postgresql/19` inside the volume once stabilized.
- **Level 2 — PVE snapshot rollback (seconds):** If the guest or volume is damaged, Elymas stops CT 202, runs `pct rollback 202 pre-pg19-upgrade`, boots CT 202, and verifies containers and `/opt/stockhub/pin`.

---

## 7. Expected downtime

| Step | Duration | Basis |
|---|---|---|
| Stop app + final `pg_dump \| gzip -9` | ~1.5–2 min | **Measured:** `backup.sh` took 95 s for 2,997 MB DB / 335M dump (2026-12-08) |
| Stop `db` + `pct snapshot 202` | < 1 min | **Observed property:** LVM thin snapshot takes seconds (optional `vzdump` adds ~3–8 min) |
| Start PG 19 + `psql` restore + indexes + `ANALYZE` | ~5–15 min | **Unmeasured estimate** — replace with measured `restore-test.sh` dry-run time |
| Start app + healthchecks + smoke check | ~1–2 min | Estimate |
| **Total user-facing downtime** | **~10–20 min** | Book a **30-minute maintenance window**; refine after the PG 19 dry run |
