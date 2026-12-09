# Deployment (homelab `stockhub` guest)

Pull-based: nothing in GitHub can reach the homelab. A systemd timer on the guest checks for a new
release tag, pulls the matching images from GHCR, restarts the stack, health-checks it and rolls
back on failure. Public URL: `https://stockhub.hollowsyde.dev` through the Cloudflare tunnel with
Cloudflare Access in front. The tunnel points at `http://<guest>:3000` (the frontend; it proxies `/api`).

## Release flow
1. PRs run CI (`.github/workflows/ci.yml`, `security.yml`) against `master`.
2. A merge to `master` publishes `ghcr.io/wfcnub/stockhub-{backend,frontend}:sha-<short>` and `edge`. These are **not deployed**.
3. Tagging `vX.Y.Z` on `master` publishes `X.Y.Z`, `X.Y` after a Trivy scan. The timer deploys the highest `vX.Y.Z` tag. `.github/workflows/release.yml` bakes `APP_VERSION` (`X.Y.Z` on tags, `sha-<short>` on `master`) into the backend image and fails before pushing if the backend reports a different version.
4. Hold or roll back by hand: put a tag (for example `v1.2.0`) in `/opt/stockhub/pin`; remove the file to follow releases again.

## Layout on the guest (`/opt/stockhub`, owned by the `stockhub` user, mode 750)
| Path | What |
|---|---|
| `.env` | Real settings, mode 600, **not in git** (template: `deploy/.env.example`) |
| `bin/` | `deploy.sh`, `backup.sh`, `sync.sh`, `restore-test.sh`, `backfill-signals.sh` (copies of `deploy/*.sh`) |
| `docker-compose.prod.yml`, `release.env` | Fetched per release by `deploy.sh`; `*.prev` kept for rollback |
| `deployed-tag`, `pin` | State files |
| `/var/backups/stockhub` | Nightly dumps (7 daily + 4 weekly) |

## One-time setup (done by Elymas, after Aditya's approval)
- Docker Engine + Compose plugin, `git`, `curl`; user `stockhub` in group `docker` (root-equivalent, acceptable on this single-purpose guest).
- Copy `deploy/*.sh` to `/opt/stockhub/bin/`, `deploy/*.service` and `*.timer` to `/etc/systemd/system/`, create `/opt/stockhub/.env`.
- Create `/var/backups/stockhub` and `/var/lib/stockhub` (both stockhub:stockhub, 750).
- Enable `stockhub-backup.timer`, `stockhub-restore-test.timer` and `stockhub-sync.timer`. Enable `stockhub-deploy.timer` only after the first release tag's images exist.
- Units run as `stockhub:stockhub` with `docker` as a supplementary group, so dumps and state files stay `stockhub:stockhub`.
- Debian's default unit preset is "enable": add `/etc/systemd/system-preset/90-stockhub.preset` with `disable stockhub-*` so a later `systemctl preset-all` does not change which timers run.
- Guest Proxmox firewall: inbound 3000 from the cloudflared CT and codenv only; SSH from codenv and the PVE host only.

## Requirements this puts on the app
- Backend `GET /health` (root path) returning 200 only when the database answers: image healthcheck, deploy health gate and Elymas's monitor use it. **Without it the deploy rolls back.**
- `backend/uv.lock` is committed and the image installs from it (`uv sync --frozen --no-dev --no-install-project`).
- Schema: `deploy.sh` runs `alembic upgrade head` in a one-shot backend container before the stack restarts (idempotent; migrations live in `backend/migrations`, the image carries `alembic.ini` and `migrations/`).
- Daily sync: `sync.sh` creates the index row if missing, then runs `python -m app.sync run --index JCI` in a one-shot backend container (Mon-Fri 17:30 WIB, after the 17:00 WIB final-bar cutoff); after completion it also runs incremental signal scanning and pending-outcome grading (`--skip-signals` opts out). Historical signal backfills run separately via `backfill-signals.sh` (`python -m app.signals backfill|update|rebuild-stats`). `POST /api/v1/sync/start` still works for manual runs from inside the backend. Exit codes are in the table below.
- The API has **no authentication**. Access (edge) is the only gate, and Next must forward only GET/HEAD to `/api` until the admin token exists. The backend and database publish no ports.

## Container resources and Postgres tuning
Sized for the production guest at 4 vCPU, 4 GiB RAM + 2 GiB swap, and 100 GB disk (`docker-compose.prod.yml`):
- **`db`:** `2g` memory limit, `512mb` `/dev/shm`, `shared_buffers=1GB`, `effective_cache_size=2GB`, `work_mem=16MB`, `maintenance_work_mem=256MB`, `max_wal_size=2GB`, `checkpoint_completion_target=0.9`, `max_connections=50`.
- **`backend`:** `1g` memory limit; **`frontend`:** `512m` memory limit.
- **Shared heavy-job lock and guarded signal backfill:** `sync.sh`, `backup.sh`, `restore-test.sh`, and `backfill-signals.sh` all acquire `/var/lib/stockhub/heavy-job.lock` (`flock`) so heavy one-shot jobs stay sequential within the 4 GiB guest budget. `backfill-signals.sh` (manual one-shot unit `stockhub-backfill-signals.service` with `TimeoutStartSec=4h`, not on a timer) runs `python -m app.signals backfill|update|rebuild-stats` (~45 min single-threaded for JCI), capping the worker container at `768m` memory, `256` CPU shares, and in-container `ionice`/`nice 19`.

## Sync exit codes (`sync.sh`, `stockhub-sync.service`)
| Worker exit | Meaning | `sync.sh` does | Unit result |
|---|---|---|---|
| `0` | Completed, or cancelled through `/sync/stop` | logs `sync ok` | success |
| `1` | Failed | logs `ERROR`, exits 1 | **failed** (shows in `systemctl --failed`) |
| `2` | Completed, but some tickers failed (details in `sync_status` and `sync_jobs.error_message`) | logs a `WARNING`, exits 0 | success |
| `3` | Another sync for the index is already running (PostgreSQL advisory lock) | logs a skip, exits 0 | success |
| other | Infrastructure error (compose, image, database) | logs `ERROR`, exits 1 | **failed** |

## Who owns what
| Area | Owner |
|---|---|
| Workflows, Dockerfiles, compose files, `deploy/*.sh`, the unit and timer files, the dump scripts, dump files and their local retention on the guest | Kanae (DevOps agent): proposes and commits; Muichiro pushes and merges |
| Anything that changes a server: installing the `deploy/` files, enabling timers, packages, ports, firewall, Cloudflare tunnel, the Proxmox backup job, the Drive upload, Drive retention and pruning, restore drills and backup alerts | Elymas (homelab maintainer), with Aditya's approval |
| Release tags `vX.Y.Z` | Muichiro |

Kanae does not change servers. A deploy-side change that needs the guest is requested from Elymas.

## Schedule (WIB, Asia/Jakarta)
| Time | Job | Owner |
|---|---|---|
| every 10 min | `stockhub-deploy.timer`: look for a new release tag | Kanae (files), Elymas (enabled) |
| Mon-Fri 17:30 | `stockhub-sync.timer`: daily sync | Kanae |
| daily 00:30 | `stockhub-backup.timer`: `pg_dump` on the guest | Kanae |
| daily 01:00 | Proxmox backup and Google Drive pickup (hook on the host) | Elymas |
| 1st of month 04:00 | `stockhub-restore-test.timer` | Kanae |

## Backups
- `backup.sh` (00:30 WIB) writes `pg_dump` custom-format (`-Fc`) archives to `/var/backups/stockhub` using `zstd:3` when supported by the `postgres` image (PostgreSQL 18+), else `gzip:3`: `daily-YYYY-MM-DD.dump` (7 kept), `weekly-YYYY-MM-DD.dump` (Sundays, 4 kept), `monthly-YYYY-MM.dump` (1st, about 3 months). It writes directly to a bind-mounted seekable file (`-f`) so TOC data offsets exist for parallel `pg_restore`, passes only `POSTGRES_USER`/`POSTGRES_DB`/`POSTGRES_PASSWORD` (not unrelated keys from `.env`, such as future `FRED_API_KEY` entries in `deploy/.env.example`) into its one-shot client container, and prunes both `.dump` and legacy `.sql.gz` files during transition. In-progress files are hidden `.daily-*.tmp`.
- The directory is `stockhub:stockhub`, mode 750, files 640. The dumps hold all data but no secrets.
- **Off-host copy (Aditya's Google Drive):** done from the Proxmox host, not from this guest, so no Drive token lives on the internet-facing guest. A hook at the end of Elymas's nightly vzdump job (01:00 WIB) runs `pct pull` for the finished `daily-*`, `weekly-*` and `monthly-*` files (`*.dump` and legacy `*.sql.gz`, older than 1 minute, hidden `.tmp` files ignored) and `rclone copy`s them to an encrypted crypt remote with the `drive.file` scope. Drive retention is pruned by the hook: daily 14 days, weekly 90 days, monthly 400 days. The Drive token and crypt config stay root-only on the host; the crypt password is kept in the OpenBot Vault and an offline copy with Aditya (without it the backups are unrecoverable). The dump therefore has to finish well before 01:00 WIB; a late dump is simply picked up the next night.
- **Restore test:** `restore-test.sh` (monthly, 1st at 04:00 WIB, `stockhub-restore-test.timer`, `TimeoutStartSec=60min`) checks free disk on the Docker host (`>= max(2048 MB, 12x dump size)`), then restores the newest `daily-*.dump` or `daily-*.sql.gz` into a throwaway `postgres:18-alpine` container (`1g` memory, `256m` shm, no network, random password) using `pg_restore -j 2 --exit-on-error` for `.dump` (or `gunzip -c | psql` for legacy `.sql.gz`). It verifies the 8 core tables, row counts, and the 3 signal tables (`signal_events`, `signal_outcomes`, `signal_bucket_stats` when present, or always when `REQUIRE_SIGNAL_TABLES=1`). Result: journald and a one-line `/var/lib/stockhub/last-restore-test` (`date=YYYY-MM-DD file=... result=OK|FAIL tables=N rows=N [signal_tables=...]`); the host's nightly hook reads it with `pct pull` and fails (so the health check warns) when it says FAIL or is older than 35 days. `restore-test.sh <file>` tests any dump, which is how Elymas runs the Drive drill (download through crypt on the host, push to the guest as a 640 file, test, delete) after the first real backup and then quarterly.
- **Restore into the live database** (an emergency; ask Elymas to be on hand).
  1. Pick the dump in `/var/backups/stockhub` (or get one from Drive through Elymas) and test it first: `bin/restore-test.sh <file>` must print `restore test OK`.
  2. Stop the API so nothing writes: `docker compose -f docker-compose.prod.yml --env-file .env --env-file release.env stop backend frontend`.
  3. Load it (for `.dump` custom archives, restore into a clean or recreated database with `--clean --if-exists --no-owner -j 2`):
     `docker compose -f docker-compose.prod.yml --env-file .env --env-file release.env cp <file> db:/tmp/restore.dump && docker compose -f docker-compose.prod.yml --env-file .env --env-file release.env exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --exit-on-error -j 2 /tmp/restore.dump && rm -f /tmp/restore.dump'`
     (For legacy `.sql.gz` dumps made with `--clean --if-exists`: `gunzip -c <file> | docker compose -f docker-compose.prod.yml --env-file .env --env-file release.env exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1'`.)
  4. Start the API and frontend again with `... start backend frontend` (same compose prefix as step 2), then check `/health` and the site. `deploy.sh` is not the way back: it exits early when the tag is already deployed. If the restored dump is older than the schema, run `... run --rm --no-deps backend alembic upgrade head` first.
  A major PostgreSQL upgrade uses dump and restore into a new `/var/lib/postgresql/<major>/docker` cluster inside the volume, never a data cluster mounted on a different major. See `deploy/POSTGRES_UPGRADE.md` for the CT 202 cutover runbook, pre-conditions, rollback, and downtime budget.

## Not tested yet
The images, compose files and scripts have not run on a real Docker host from codenv (it has no Docker). The deploy smoke job in CI (issue #47) is the first automatic test; the first deploy on the guest is the first real one.
