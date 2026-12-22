# Deployment (homelab `stockhub` guest)

Pull-based: nothing in GitHub can reach the homelab. A systemd timer on the guest checks for a new
release tag, pulls the matching images from GHCR, restarts the stack, health-checks it and rolls
back on failure. Public URL: `https://stockhub.hollowsyde.dev` through the Cloudflare tunnel with
Cloudflare Access in front. The tunnel points at `http://<guest>:3000` (the frontend; it proxies `/api`).

## Release flow
1. PRs run CI (`.github/workflows/ci.yml`, `security.yml`) against `master`.
2. A merge to `master` publishes `ghcr.io/wfcnub/stockhub-{backend,frontend}:sha-<short>` and `edge`. These are **not deployed**.
3. Tagging `vX.Y.Z` on `master` publishes `X.Y.Z`, `X.Y` after a Trivy scan. The timer deploys the highest `vX.Y.Z` tag. `.github/workflows/release.yml` bakes `APP_VERSION` (`X.Y.Z` on tags, `sha-<short>` on `master`) into the backend image and fails before pushing if the backend reports a different version. Each release run installs the current OS security updates (build argument `OS_UPDATES`) instead of reusing a cached layer. If only one of the two images is published, do not deploy that tag: fix it and cut the next patch version.
4. Hold or roll back by hand: put a tag (for example `v1.2.0`) in `/opt/stockhub/pin`; remove the file to follow releases again.

## Layout on the guest (`/opt/stockhub`, owned by the `stockhub` user, mode 750)
| Path | What |
|---|---|
| `.env` | Real settings, mode 600, **not in git** (template: `deploy/.env.example`) |
| `bin/` | `deploy.sh`, `backup.sh`, `sync.sh`, `restore-test.sh`, `backfill-signals.sh`, `data-jobs.sh`, `heavy-job.sh`, `host-units.sh` (copies of `deploy/*.sh`) |
| `alerts.env` | Optional webhook signing secrets for signal alerts (#155), mode 600, **not in git**; loaded by the backend container only. See `docs/ALERTS_API.md` |
| `sync.d/` | Optional per-region sync overrides (`<region>.env`, e.g. `us.env`, mode 640, no secrets) |
| `docker-compose.prod.yml`, `release.env` | Fetched per release by `deploy.sh`; `*.prev` kept for rollback |
| `deployed-tag`, `pin` | State files |
| `/var/backups/stockhub` | Nightly dumps (7 daily + 4 weekly) |

## One-time setup (done by Elymas, after Aditya's approval)
- Docker Engine + Compose plugin, `git`, `curl`; user `stockhub` in group `docker` (root-equivalent, acceptable on this single-purpose guest).
- Install or update host scripts and systemd units from the **deployed tag** (never `master`) with one repeatable command (#361): `sudo /opt/stockhub/bin/host-units.sh install` (add `--region jp|hk|sg|my` only when onboarding that Asian market in #142). Verify with the read-only drift check: `/opt/stockhub/bin/host-units.sh check`. Create `/opt/stockhub/.env`, and optionally `/opt/stockhub/sync.d/<region>.env` from `deploy/sync.d/us.env.example`.
- Create `/var/backups/stockhub` and `/var/lib/stockhub` (both stockhub:stockhub, 750).
- Enable `stockhub-backup.timer`, `stockhub-restore-test.timer`, and `stockhub-sync-jci.timer`. Enable `stockhub-deploy.timer` only after the first release tag's images exist. Keep `stockhub-sync-us.timer` (Wave 1: `SP500`, `NDX`, `US_ETF`) and the Asia timers (`stockhub-sync-jp.timer`, `stockhub-sync-hk.timer`, `stockhub-sync-sg.timer`, `stockhub-sync-my.timer`) disabled until each market wave (#142) lands in production.
- **Cutover from legacy `stockhub-sync.{service,timer}` on CT 202 (Elymas, after Aditya's approval):** `systemctl disable --now stockhub-sync.timer`, remove `/etc/systemd/system/stockhub-sync.{service,timer}`, install the updated `deploy/sync.sh` plus `stockhub-sync@.service`, `stockhub-sync-*.timer`, and `stockhub-restore-test.timer`, run `systemctl daemon-reload`, and `systemctl enable --now stockhub-sync-jci.timer`.
- Units run as `stockhub:stockhub` with `docker` as a supplementary group, so dumps and state files stay `stockhub:stockhub`.
- Debian's default unit preset is "enable": add `/etc/systemd/system-preset/90-stockhub.preset` with `disable stockhub-*` so a later `systemctl preset-all` does not change which timers run.
- Guest Proxmox firewall: inbound 3000 from the cloudflared CT and codenv only; SSH from codenv and the PVE host only.

## Requirements this puts on the app
- Backend `GET /health` (root path) returning 200 only when the database answers: image healthcheck, deploy health gate and Elymas's monitor use it. **Without it the deploy rolls back.**
- `backend/uv.lock` is committed and the image installs from it (`uv sync --frozen --no-dev --no-install-project`).
- Schema: `deploy.sh` runs `alembic upgrade head` in a one-shot backend container before the stack restarts (idempotent; migrations live in `backend/migrations`, the image carries `alembic.ini` and `migrations/`).
- Daily sync: `sync.sh [region]` (default `jci`; driven by `stockhub-sync@.service` and per-region timers, with optional overrides in `/opt/stockhub/sync.d/<region>.env`) runs one regional wave sequentially under `heavy-job.lock`. For `JCI` (or when `SYNC_ENSURE_INDEX=1`), it calls `python -m app.sync init-index --index <code>` so missing index rows use preset market defaults (never Indonesian defaults); an unknown code, or an existing row that differs from its preset, skips that index and fails the unit after the other indexes ran; otherwise it uses indexes seeded by migrations/CLI, then runs `python -m app.sync run --index <code>` in a one-shot backend container (after completion it also runs incremental signal scanning and pending-outcome grading unless `--skip-signals` is passed). Historical signal backfills run separately via `backfill-signals.sh` (`python -m app.signals backfill|update|rebuild-stats`). `POST /api/v1/sync/start` still works for manual runs from inside the backend. Exit codes are in the table below.
- The API has **no authentication**. Access (edge) is the only gate, and Next forwards only GET/HEAD to `/api`, plus same-origin JSON writes on the watchlist and trade-journal allow-list (API_CONTRACT.md, "Frontend proxy rules"), until the admin token exists. The backend and database publish no ports.

## Container resources and Postgres tuning
Sized for the production guest at 4 vCPU, 4 GiB RAM + 2 GiB swap, and 100 GB disk (`docker-compose.prod.yml`):
- **`db`:** `2g` memory limit, `512mb` `/dev/shm`, `shared_buffers=1GB`, `effective_cache_size=2GB`, `work_mem=16MB`, `maintenance_work_mem=256MB`, `max_wal_size=2GB`, `checkpoint_completion_target=0.9`, `max_connections=50`.
- **`backend`:** `1g` memory limit; **`frontend`:** `512m` memory limit.
- **Ad-hoc heavy jobs (#226):** never hand-roll `exec 9>heavy-job.lock; flock 9`, because every child, including a background memory sampler, inherits fd 9 and can keep the lock for hours (this blocked the 17:30 WIB sync on 2026-12-10). Run one-off heavy commands as `deploy/heavy-job.sh <command...>` (`flock -o`: the lock is closed for the command and its children). If you must background something inside a locked shell, start it with `9>&-`. After a long job, `lsof /var/lib/stockhub/heavy-job.lock` must be empty.
- **Daily data jobs (#143 macro series, #144 market regime, #192 corporate actions):** `data-jobs.sh` (`stockhub-data-jobs.service`, fired daily 07:15 WIB by `stockhub-data-jobs.timer`) runs the steps `macro-sync`, `regime-compute`, `actions-sync`, `actions-check`, `calendar-sync` (#282, `python -m app.calendar_events sync`; needs migration 0014, so install this script only with a release that has it) in one `heavy-job.lock` hold, each in a one-shot backend container (768m, read-only, `nice`). A failed step never skips the next one; the script exits 1 only when a step exits other than 0 or 2. `DATA_JOBS_STEPS` selects steps (default all five). The first run on a new host needs a one-time macro backfill: `deploy/heavy-job.sh` plus `python -m app.macro sync --start 2015-01-01`. A split that `actions check` reports as unadjusted is never fixed by the timer: a price regrade needs Aditya's approval, a backup and a tested restore.
- **Shared heavy-job lock, deploy coordination (#361), and guarded signal backfill:** `deploy.sh` pulls images first, then takes `.deploy.lock` followed by `/var/lib/stockhub/heavy-job.lock` via `flock -o` (closing lock descriptors for child processes) before migrating or restarting containers; if `heavy-job.lock` is busy it exits `0` and retries on the next 10-minute tick. No heavy job takes `.deploy.lock`, so the two locks cannot deadlock, and every heavy job's default wait (`heavy-job.sh`: 1200s; `sync.sh`, `backup.sh`, `restore-test.sh`, `data-jobs.sh`, `backfill-signals.sh`: 7200s) exceeds `stockhub-deploy.service`'s 15-minute `TimeoutStartSec` so waiting jobs run afterwards. `backfill-signals.sh` (manual one-shot unit `stockhub-backfill-signals.service` with `TimeoutStartSec=4h`, not on a timer) runs `python -m app.signals backfill|update|rebuild-stats` (~45 min single-threaded for JCI), capping the worker container at `768m` memory, `256` CPU shares, and in-container `ionice`/`nice 19`.

## Sync exit codes (`sync.sh`, `stockhub-sync@.service`)
| Worker exit | Meaning | `sync.sh` does | Wave / Unit result |
|---|---|---|---|
| `0` | Completed, or cancelled through `/sync/stop` | logs `sync ok` | index ok; wave continues |
| `1` | Failed | logs `ERROR`, records failed index | wave finishes remaining indexes, then exits `1` (**failed**) |
| `2` | Completed, but some tickers failed (details in `sync_status` and `sync_jobs.error_message`) | logs a `WARNING` | index ok (non-fatal); wave continues |
| `3` | Another sync for the index is already running (PostgreSQL advisory lock) | logs a skip | index skipped; wave continues |
| other | Infrastructure error (compose, image, database) | logs `ERROR`, records failed index | wave finishes remaining indexes, then exits `1` (**failed**) |

## Who owns what
| Area | Owner |
|---|---|
| Workflows, Dockerfiles, compose files, `deploy/*.sh`, the unit and timer files, the dump scripts, dump files and their local retention on the guest | Kanae (DevOps agent): proposes and commits; Muichiro pushes and merges |
| Anything that changes a server: installing the `deploy/` files, enabling timers, packages, ports, firewall, Cloudflare tunnel, the Proxmox backup job, the Drive upload, Drive retention and pruning, restore drills and backup alerts | Elymas (homelab maintainer), with Aditya's approval |
| Release tags `vX.Y.Z` | Muichiro |

Kanae does not change servers. A deploy-side change that needs the guest is requested from Elymas.

## Schedule (native market IANA timezones, with WIB equivalents)
All sync timers run `Mon..Fri` with `Persistent=true`, use explicit IANA timezones (DST-safe via systemd), and share `/var/lib/stockhub/heavy-job.lock`:

| Native schedule | WIB equivalent | Job | Status / Owner |
|---|---|---|---|
| every 10 min | every 10 min | `stockhub-deploy.timer`: look for a new release tag | Enabled (`Kanae` files, `Elymas` host) |
| Mon-Fri `16:30 Asia/Tokyo` | `14:30 WIB` | `stockhub-sync-jp.timer` (`N225`) | Disabled until Asia wave (#142) |
| Mon-Fri `17:30 Asia/Hong_Kong` | `16:30 WIB` | `stockhub-sync-hk.timer` (`HSI`) | Disabled until Asia wave (#142) |
| Mon-Fri `18:00 Asia/Singapore` | `17:00 WIB` | `stockhub-sync-sg.timer` (`STI`) | Disabled until Asia wave (#142) |
| Mon-Fri `18:15 Asia/Kuala_Lumpur` | `17:15 WIB` | `stockhub-sync-my.timer` (`KLCI`) | Disabled until Asia wave (#142) |
| Mon-Fri `17:30 Asia/Jakarta` | `17:30 WIB` | `stockhub-sync-jci.timer` (`JCI`) | **Enabled** (`Kanae` files, `Elymas` host) |
| daily `07:15 Asia/Jakarta` | `07:15 WIB` | `stockhub-data-jobs.timer`: `data-jobs.sh` runs `python -m app.macro sync`, `python -m app.regime compute`, `python -m app.actions sync`, then the read-only `python -m app.actions check` (#143, #192), one after another under `heavy-job.lock`; exit 2 (some series or tickers failed) only warns, the check never rewrites prices | Files by `Kanae`; **enable on the host only after the release with migrations 0011/0012 is deployed** (`Elymas`) |
| daily `00:30 Asia/Jakarta` | `00:30 WIB` | `stockhub-backup.timer`: `pg_dump` on the guest | **Enabled** (`Kanae`) |
| daily `01:00 Asia/Jakarta` | `01:00 WIB` | Proxmox backup and Google Drive pickup (hook on the host) | **Enabled** (`Elymas`) |
| Mon-Fri `17:30 America/New_York` | `04:30 WIB` (EDT) / `05:30 WIB` (EST) | `stockhub-sync-us.timer` (`SP500`, `NDX`, `US_ETF`) | Disabled until Wave 1 (#142); clear of 00:30-01:00 backups and 08:15 briefs |
| 1st Sunday `14:00 Asia/Jakarta` | `14:00 WIB` (`07:00 UTC`) | `stockhub-restore-test.timer` (`Sun *-*-01..07 14:00:00`) | **Enabled** (`Kanae` files, `Elymas` host); avoids 04:30/05:30 US sync and 00:30-01:00 backups |

## Backups
- `backup.sh` (00:30 WIB) writes `pg_dump` custom-format (`-Fc`) archives to `/var/backups/stockhub` using `zstd:3` when supported by the `postgres` image (PostgreSQL 18+), else `gzip:3`: `daily-YYYY-MM-DD.dump` (7 kept), `weekly-YYYY-MM-DD.dump` (Sundays, 4 kept), `monthly-YYYY-MM.dump` (1st, about 3 months). It writes directly to a bind-mounted seekable file (`-f`) so TOC data offsets exist for parallel `pg_restore`, passes only `POSTGRES_USER`/`POSTGRES_DB`/`POSTGRES_PASSWORD` (not unrelated keys from `.env`, such as future `FRED_API_KEY` entries in `deploy/.env.example`) into its one-shot client container, and prunes both `.dump` and legacy `.sql.gz` files during transition. In-progress files are hidden `.daily-*.tmp`.
- The directory is `stockhub:stockhub`, mode 750, files 640. The dumps hold all data but no secrets.
- **Off-host copy (Aditya's Google Drive):** done from the Proxmox host, not from this guest, so no Drive token lives on the internet-facing guest. A hook at the end of Elymas's nightly vzdump job (01:00 WIB) runs `pct pull` for the finished `daily-*`, `weekly-*` and `monthly-*` files (`*.dump` and legacy `*.sql.gz`, older than 1 minute, hidden `.tmp` files ignored) and `rclone copy`s them to an encrypted crypt remote with the `drive.file` scope. Drive retention is pruned by the hook: daily 14 days, weekly 90 days, monthly 400 days. The Drive token and crypt config stay root-only on the host; the crypt password is kept in the OpenBot Vault and an offline copy with Aditya (without it the backups are unrecoverable). The dump therefore has to finish well before 01:00 WIB; a late dump is simply picked up the next night.
- **Restore test:** `restore-test.sh` (1st Sunday of each month at 14:00 WIB / 07:00 UTC, `stockhub-restore-test.timer` `Sun *-*-01..07 14:00:00 Asia/Jakarta`, `TimeoutStartSec=60min`) checks free disk on the Docker host (`>= max(2048 MB, 12x dump size)`), then restores the newest `daily-*.dump` or `daily-*.sql.gz` into a throwaway `postgres:18-alpine` container (`1g` memory, `256m` shm, no network, random password) using `pg_restore -j 2 --exit-on-error` for `.dump` (or `gunzip -c | psql` for legacy `.sql.gz`). It verifies the 8 core tables, row counts, and the 3 signal tables (`signal_events`, `signal_outcomes`, `signal_bucket_stats` when present, or always when `REQUIRE_SIGNAL_TABLES=1`). Result: journald and a one-line `/var/lib/stockhub/last-restore-test` (`date=YYYY-MM-DD file=... result=OK|FAIL tables=N rows=N [signal_tables=...]`); `pve-offsite-backup.sh` copies this file to `gdrive-crypt:stockhub-health/stockhub-last-restore-test.txt`. Consecutive first Sundays can be up to 35 days apart (e.g. Jan 1 to Feb 5), so any future automated staleness check on `last-restore-test` should warn at `> 36` days (or `> 37` days) using the in-file `date=YYYY-MM-DD` field rather than 35 days. `restore-test.sh <file>` tests any dump, which is how Elymas runs the Drive drill (download through crypt on the host, push to the guest as a 640 file, test, delete) after the first real backup and then quarterly.
- **Restore into the live database** (an emergency; ask Elymas to be on hand).
  1. Pick the dump in `/var/backups/stockhub` (or get one from Drive through Elymas) and test it first: `bin/restore-test.sh <file>` must print `restore test OK`.
  2. Stop the API so nothing writes: `docker compose -f docker-compose.prod.yml --env-file .env --env-file release.env stop backend frontend`.
  3. Load it (for `.dump` custom archives, restore into a clean or recreated database with `--clean --if-exists --no-owner -j 2`):
     `docker compose -f docker-compose.prod.yml --env-file .env --env-file release.env cp <file> db:/tmp/restore.dump && docker compose -f docker-compose.prod.yml --env-file .env --env-file release.env exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --exit-on-error -j 2 /tmp/restore.dump && rm -f /tmp/restore.dump'`
     (For legacy `.sql.gz` dumps made with `--clean --if-exists`: `gunzip -c <file> | docker compose -f docker-compose.prod.yml --env-file .env --env-file release.env exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1'`.)
  4. Start the API and frontend again with `... start backend frontend` (same compose prefix as step 2), then check `/health` and the site. `deploy.sh` is not the way back: it exits early when the tag is already deployed. If the restored dump is older than the schema, run `... run --rm --no-deps backend alembic upgrade head` first.
  A major PostgreSQL upgrade uses dump and restore into a new `/var/lib/postgresql/<major>/docker` cluster inside the volume, never a data cluster mounted on a different major. See `deploy/POSTGRES_UPGRADE.md` for the CT 202 cutover runbook, pre-conditions, rollback, and downtime budget.

## Job status files (#360)
`deploy/bin/job-record` wraps every scheduled job (`stockhub-sync@.service`, `stockhub-data-jobs.service`, `stockhub-backup.service`, `stockhub-restore-test.service`, `stockhub-deploy.service`) and writes one small JSON file per job to `/var/lib/stockhub/jobs/<job>.json`. The backend container mounts that directory read-only (`docker-compose.prod.yml`), and the health page reads it. Nothing is sent out: no alert, no webhook (#218).
- **Fields:** `schema` (1), `job`, `state` (`running`, `ok`, `failed`, `killed`, `timeout`, `skipped_low_disk`), `started_at`, `ended_at`, `exit_code`, `signal`, `last_ok_at`, `expected_by`, `detail` (always the same word as `state`). Times are UTC. No paths, host names, log lines or secrets are ever written.
- **`missed`** is `now > expected_by`. Only a run with state `ok` moves `expected_by` to the next scheduled time plus the job's grace (its `TimeoutStartSec`); failed, killed, timed out and skipped runs keep the old value and `last_ok_at`, so they never clear a missed warning. The schedule comes from a table in `job-record` that `deploy/test-job-record.sh` compares with the `OnCalendar=` lines (and time zones) of the timer files, including the weekday-only sync timers and the monthly restore test.
- **Writing:** a temp file in the same directory, then a rename, so a reader sees the old or the new file. The wrapper writes `running` at the start and the result at the end (it also records a SIGTERM as `killed`). `ExecStopPost=` calls `job-record finish`, which uses systemd's `SERVICE_RESULT` to record what the wrapper cannot: a `timeout`, a SIGKILL of the wrapper, or a start that never ran. The wrapper never changes the job's exit code, and a failure while recording never fails the job.
- **Disk check (`disk-check.json`):** one shared function, run at the start of every wrapped job. `level` is `warn` below 20 % free, `critical` below 10 % free or below 2x the newest `daily-*.dump`. A `critical` disk makes the heavy jobs (`--heavy`: syncs, data jobs, restore test) record `skipped_low_disk` and exit 0 without running. The backup is not `--heavy`: it always runs. **Nothing is ever deleted to make room, backups included.** Expected disk use of the backup directory: 14 to 17 dumps (7 daily, 4 weekly, 3 monthly, plus the ones at the edge of each limit). One dump was 805 MB on 22 Dec 2026 with JCI, S&P 500, NDX and the US ETFs. The four Asian markets add about 370 tickers (a quarter more), so expect about 1 GB per dump and 14 to 17 GB in total; this is an estimate until they are loaded.
- **Install order (server side, Elymas):** the directory `/var/lib/stockhub/jobs` (`stockhub:stockhub`, mode 755) must exist before the release that mounts it; `deploy.sh` and `job-record` create it, but never create it by letting Docker do it (that makes it root-owned).

## Not tested yet
`deploy/test-job-record.sh` tests the job status wrapper (failed, killed, timed-out and low-disk jobs, and the schedule table against the timer files). `deploy/test-timers.sh` verifies timer calendars (`systemd-analyze calendar`), `America/New_York` DST transitions, Sunday `14:00 WIB` restore-test occurrences, and `deploy/sync.sh` regional waves/locking using a mock `docker` executable on `codenv` (which has no Docker). Real Docker image builds, Compose config validation, and full `deploy/smoke.sh` runs execute in GitHub CI (`deploy-smoke`) and on the guest.
