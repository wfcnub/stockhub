# StockHub Agent Brief

This file is the single source of truth for how agents work in this repository: rules, workflow, ownership, commands and team knowledge. Personal agent notes, memories and skills must not restate these rules; they point here. If a rule here is wrong, fix it here in a pull request.

## 0) Sources of Truth and Drift Guards

Every fact has one home. CI fails when a home and the code disagree, so drift is caught in the pull request that causes it.

| Fact | Home | Guard |
|---|---|---|
| Routes, params, shapes, errors | `API_CONTRACT.md` | `scripts/check_docs.py` (routes); Pydantic response models on every route and the committed `backend/openapi.json` (`backend/tests/test_openapi_snapshot.py` regenerates and diffs it); generated frontend types `frontend/src/types/api.gen.ts` (`npm run types:check`, first step of `npm run check`) |
| Tables, columns, constraints | `DB_DESIGN.md` | `scripts/check_docs.py` (tables and columns) |
| Signal history design (detector plugins, grading rules, planned tables and endpoints) | `SIGNAL_HISTORY.md` | review; each shipping PR moves its part into `API_CONTRACT.md` / `DB_DESIGN.md` |
| Stack versions (Next.js, React, Tailwind, Python, PostgreSQL, Node.js) | `frontend/package.json`, `backend/pyproject.toml`, compose files, `frontend/.nvmrc` | `scripts/check_docs.py` (any version named in README.md or AGENTS.md must match) |
| Contract and DB doc versions | title line of each doc and its changelog | `scripts/check_docs.py` (title equals newest changelog row; other docs link instead of restating) |
| Repo paths named in README.md and AGENTS.md | the tree | `scripts/check_docs.py` (backticked paths must exist) |
| "This change needs a doc change" | PR path rules | `scripts/check_docs.py --pr-base` plus `.github/pull_request_template.md` |
| Quality gates | `backend/scripts/check.sh`, `npm run check` in `frontend/` | CI calls the same scripts agents run |
| Quant and sync invariants | section 10, `fv/manifest.toml` | property tests (`backend/tests/test_*_properties.py`), FV proofs and the source-hash manifest (`scripts/check_fv_manifest.py`, CI job `fv`) |
| Known bugs | GitHub issues (`bug` label, current milestone) | `pytest.mark.xfail(strict=True, reason="#N")`: fixing the bug fails CI until the marker goes |

Run the docs check locally: `cd backend && uv run python ../scripts/check_docs.py` (add `--pr-base origin/master` and `PR_BODY="$(cat body.md)"` to test the PR rules).

## 1) Mission and Guardrails

- Implement features and fixes with optimal scope for the requirement and current repo context (minimal if possible).
- Prefer solutions that reduce long-term maintenance and operational risk at the current project scale.
- Ask focused clarifying questions when requirements, constraints, or success criteria are ambiguous.
- Avoid silent assumptions. If an assumption is needed to unblock progress, state it explicitly and keep it reversible.
- Keep backend, frontend, and docs aligned at all times (section 0).

## 2) Team and Ownership

| Area | Owner | Scope |
|---|---|---|
| Lead, git, docs alignment | Muichiro | plans work as issues, reviews and merges every PR, owns branches, tags and releases, keeps `API_CONTRACT.md`, `DB_DESIGN.md` and this file aligned |
| Backend and quant | Shinobu | `backend/` (FastAPI, sync, indicators, detectors, migrations, tests), backend FV models |
| Frontend | Mitsuri | `frontend/` (pages, charts, screener, API client and types, frontend tests) |
| CI/CD and deploy | Kanae | `.github/`, Dockerfiles, compose files, `deploy/` |
| Homelab servers | Elymas | CT 202 (`stockhub`, https://stockhub.hollowsyde.dev) and the codenv host; every server, network or install change goes through Elymas |
| Product decisions | Aditya | priorities, open quant decisions, approvals for new tooling and access |

## 3) Repo Map

- `backend/`: FastAPI app, SQLAlchemy models, sync and indicator services.
  - `backend/app/main.py`: app entrypoint, CORS, router wiring.
  - `backend/app/routers/`: HTTP endpoints (`stats`, `indexes`, `tickers`, `prices`, `indicators`, `sync`, `divergences`, `triangles`).
  - `backend/app/schemas/`: Pydantic response models of every route (`common`, `market`, `signals`, `sync`). `backend/openapi.json` is generated from them.
  - `backend/app/models/`: DB models (tables listed in `DB_DESIGN.md`).
  - `backend/app/services/`: domain logic (sync pipeline, divergence and triangle detection).
  - `backend/app/evaluation/`: read-only signal evaluation module and CLI (forward returns, hit rates, bootstrap CIs vs the past-only random-date baseline shared with the edge gate in `app/evaluation/baseline.py`, invalidation impact).
  - `backend/app/sync/`: the sync worker CLI and its runner.
  - `backend/indicators/`: indicator implementations and registry.
  - `backend/tests/`: pytest suite (indicators golden tests, sync, migrations, config).
- `frontend/`: Next.js 16 app (App Router), React 19, TypeScript, Tailwind CSS 4 and shadcn/ui.
  - `frontend/src/app/`: route pages (`/`, `/tickers`, `/tickers/[symbol]`, `/screener`) and the API proxy.
  - `frontend/src/components/`: feature components; `frontend/src/components/ui/` holds shadcn/ui components (`frontend/components.json`; add with `npx shadcn@latest add`).
  - `frontend/src/lib/api.ts`: API client (contract-aligned). `frontend/src/types/index.ts`: request and response types (contract-aligned).
  - `frontend/src/app/globals.css`: Tailwind 4 (CSS-first, no Tailwind config file), shadcn semantic tokens for light (`:root`) and dark (`.dark`), and hex data tokens (`--positive`, `--negative`, `--signal-*`, `--ma-*`, `--chart-*`).
  - `frontend/src/lib/chartTheme.ts`: chart colours read from the hex tokens.
  - Pure UI logic lives in `frontend/src/lib/` with unit tests, not in components: `chartOverlays.ts` (signal colours, overlay geometry, which divergences show), `chartCursor.ts` (crosshair readout), `screenerLogic.ts` (URL state, filters, request parameters, paging, counts), `format.ts` (number and date formats). New logic of that kind goes there first.
- `deploy/`: systemd units and scripts for the homelab guest (see `deploy/README.md`; `deploy/POSTGRES_UPGRADE.md` holds the major PostgreSQL upgrade runbook, and major `postgres` bumps are ignored in `.github/dependabot.yml` until scheduled), including `deploy/stockhub-sync@.service`, per-region DST-safe timers (`deploy/stockhub-sync-jci.timer`, `deploy/stockhub-sync-us.timer`, `deploy/stockhub-sync-jp.timer`, `deploy/stockhub-sync-hk.timer`, `deploy/stockhub-sync-sg.timer`, `deploy/stockhub-sync-my.timer`), `deploy/sync.d/us.env.example`, and first-Sunday `deploy/stockhub-restore-test.timer`; `deploy/test-timers.sh` tests timers and `deploy/sync.sh` waves/locking without Docker, while `deploy/smoke.sh` runs the prod compose stack with a throwaway `.env` (CI job `deploy-smoke`).
- `.github/workflows/`: `ci.yml` (lint, tests, builds), `security.yml` (scans), `release.yml` (GHCR images on `master` and tags), `scale-benchmark.yml` (nightly/manual scale benchmark outside `ci-ok`).
- `scripts/check_docs.py`: docs drift check (section 0). `scripts/scale_benchmark.py`: synthetic scale benchmark script.
- Root: `start.sh` / `stop.sh` (one-command local stack), `docker-compose.yml` (dev), `docker-compose.prod.yml` (guest).

## 4) Workflow (every change)

1. **Issue first.** Work starts from a GitHub issue with an `owner:<name>` label and a milestone (current: M2, then M3, M4); the lead sets both and the assignment message repeats them. The lead creates and assigns issues. Something found along the way becomes a new issue, not a silent extra in the current PR.
2. **Milestone order.** Milestones run in order: M0 SDLC guardrails and M1 bugs and improvements (both closed), then M2 safety and historical signals, M3 global multi-market, M4 quant decision tools. Do not fix a known bug inside an unrelated PR: pin it with a strict xfail test linked to its issue (section 9).
3. **Fresh worktree.** Never edit the main checkout at `/srv/stockhub`. Start every branch from fresh `origin/master`:
   `git -C /srv/stockhub fetch && git -C /srv/stockhub worktree add /srv/stockhub/.worktrees/<branch> -b <branch> origin/master`.
   Read code from `origin/master` or your worktree, never from an old checkout. Branch names: `feat/`, `fix/`, `docs/`, `ci/`, `chore/`, `test/`, `refactor/`.
4. **Implement** with the change checklist (section 7) in mind.
5. **Gates.** Run the gate script of every area you touched (section 5) and the docs check. CI runs the same commands.
6. **Pull request** against `master`, one issue per PR, body from `.github/pull_request_template.md` with `Closes #N`. Tick a "no change" box only when it is true; the docs check enforces the rest. Dependabot PRs skip the box rules (they have no template body) but still get a lead review.
7. **Hand-off.** Send the PR number to the lead. Engineers never merge. Kanae cannot push yet: commit on the branch in the worktree and send the branch name; the lead pushes it.
8. **Review and merge** (lead). Required checks are `ci-ok` (aggregates every CI job; add new CI jobs to its `needs`) plus the Security workflow's "Secret scan (gitleaks)" and "Vulnerability and misconfiguration scan (trivy)". Every check green, a formal GitHub review listing what was checked, merge commit (`gh pr merge --merge`), never a direct push or force-push to `master`.
9. **Cleanup** (lead). Delete the head branch and remove its worktree right after the merge, unless an open PR is based on it (retarget stacked PRs first). Fast-forward the main checkout.
10. **Release.** A merge to `master` publishes `edge` images; only a `vX.Y.Z` tag on `master` is deployed (see `deploy/README.md`). The lead cuts tags once `master` CI and the release workflow are green. `stockhub-deploy.timer` deploys any newer tag on the guest within minutes, so before pushing a tag that carries a migration or needs ordered deploy steps, the lead messages DevOps first so Elymas can pause `stockhub-deploy.timer` (resume it after the ordered steps). `.github/workflows/release.yml` injects `APP_VERSION` (`X.Y.Z` on `vX.Y.Z` tags, `sha-<short>` on `master`) into the backend image and fails before pushing if the built backend reports a different version.

## 5) Runtime and Commands

- Full stack local run: `./start.sh`, `./stop.sh`.
- Backend (Python 3.14, uv; dependencies in `backend/pyproject.toml` and `backend/uv.lock`):
  - `cd backend && uv sync`
  - `cd backend && uv run alembic upgrade head` (PostgreSQL 18 only; `DATABASE_URL` required)
  - Local test PostgreSQL (user-space, no root, gitignored `backend/.local-pg/`): `cd backend && scripts/local-pg.sh setup`, then `LOCAL_PG=1 uv run pytest`; remove it with `scripts/local-pg.sh destroy`. `TEST_DATABASE_URL` takes precedence; CI uses its own PostgreSQL 18 service.
  - `cd backend && uv run uvicorn app.main:app --reload --port 8000`
- Backend gate (CI runs the same script): `cd backend && scripts/check.sh` runs `uv sync --frozen`, ruff check, ruff format --check, mypy and pytest. It uses `TEST_DATABASE_URL` if set, otherwise the local test PostgreSQL (set up on first use). Database tests that cannot run fail the gate instead of skipping (`REQUIRE_PG=1`; `CHECK_ALLOW_PG_SKIP=1` lifts it for a quick local run). `scripts/check.sh lint` and `scripts/check.sh test` run one half. mypy is clean and blocking (`MYPY_BLOCKING=0` only prints its errors, for a quick local run). Run it before every backend PR and quote its last line (`GATE OK`) in the PR.
  - OpenAPI snapshot: after any route, parameter or response-model change run `cd backend && uv run python scripts/export_openapi.py` and commit `backend/openapi.json` (`--check` only compares). Every route needs a `response_model`; routes whose handler leaves keys out also set `response_model_exclude_unset=True` so the JSON stays as the handler built it.
  - Single tools while iterating: `uv run ruff check .`, `uv run pytest tests/test_x.py`, `uv run mypy app indicators`.
  - Indicator golden tests (`backend/tests/test_indicator_golden.py`) compare against committed TA-Lib vectors, a plain-Python reference and hand-computed cases. Regenerate the fixture only after a deliberate TA-Lib upgrade: `cd backend && uv run python -m tests.fixtures.generate_indicator_golden`. After an indicator fix is deployed, recompute stored values with `uv run python -m app.sync run --index JCI --full`.
  - Add or change dependencies with `uv add` / `uv add --dev`, never by hand-editing `uv.lock`.
  - Schema changes: edit the models, `uv run alembic revision --autogenerate -m "..."`, review it, update `DB_DESIGN.md`.
- Signal evaluation (read-only CLI; never writes to the DB; reports ticker- and week-cluster bootstrap 95% CIs, per-ticker horizon-deduplicated results, and survivorship check when `--include-inactive` is passed):
  - `cd backend && uv run python -m app.evaluation --index JCI --horizons 5,10,20 --seed 42` (options: `--symbols`, `--include-inactive`, `--cost-bps`, `--bootstrap`, `--format markdown|json`, `--output <path>`)
  - Offline/synthetic run (no DB required): `cd backend && uv run python -m app.evaluation --synthetic --seed 42`
- Data sync (separate worker process; the API never runs syncs itself):
  - `cd backend && uv run python -m app.sync run --index JCI` (options: `--start-date`, `--workers`, `--skip-ticker-list`, `--full`)
  - `cd backend && uv run python -m app.sync recover` (mark jobs without a live worker as failed)
  - Exit codes: 0 completed or cancelled, 1 failed, 2 completed with some ticker failures, 3 another sync for the index is running.
  - Ticker list: scraped from idx.co.id; its bot protection blocks server IPs, so on failure the sync uses the bundled snapshot `backend/app/tools/ticker_list_fetchers/data/jci.txt` (adds or reactivates only, never deactivates unknown listings, except symbols explicitly listed in `backend/app/tools/ticker_list_fetchers/data/jci_suspended.txt` which are excluded and deactivated so long-suspended/delisted tickers do not fail every daily run). Refresh the snapshot from the IDX page in a browser when listings change.
- Frontend (Node.js 24 from `frontend/.nvmrc`):
  - `cd frontend && npm ci && npm run dev`
  - Gate (CI runs the same command): `cd frontend && npm run check` runs the API types drift check (`types:check`), lint (0 warnings), typecheck, tests and the production build, in that order, and stops at the first failure. Run it before every frontend PR; set `NEXT_PUBLIC_API_URL=/api/v1` if you want the build to match CI. Tests ignore the shell's `NEXT_PUBLIC_*` and backend proxy variables (`frontend/vitest.config.mts`).
  - The single steps are `npm run lint`, `npm run typecheck`, `npm test` and `npm run build`; use them only to iterate. `npm run format:check` is separate and not part of the gate.
  - Browser tests (Playwright smoke over `/`, `/tickers`, `/tickers/[symbol]`, `/screener` in light and dark at 1440 and 390 wide, plus axe checks; CI job "Frontend (Playwright smoke and axe)") run against a production build and a mock API (`frontend/e2e/mock-api/server.mjs`, synthetic data): `cd frontend && npx playwright install chromium && npm run e2e:build && npm run e2e`. Chromium is not installed on the codenv host; there CI is the only place they run. Details: `frontend/e2e/README.md`.
  - Before/after screenshots for a UI PR: `npm run e2e:serve` and `npm run screenshots -- --out <dir>` (same pages, themes and widths every time); `frontend/e2e/README.md` shows how to serve the base branch for the "before" set. Do not rebuild this rig by hand.
  - API types: `src/types/api.gen.ts` is generated from `backend/openapi.json` (`openapi-typescript`). After a backend API change run `cd backend && uv run python scripts/export_openapi.py`, then `cd frontend && npm run types:gen`, and commit both. `npm run types:check` fails when the committed file differs from the schema; it is the first step of `npm run check`, so the frontend CI job runs it. `src/types/index.ts` aliases the generated response types under the names components import (query-parameter types and option lists stay hand-written); `src/lib/api.ts` uses them. Chart rows carry dynamic `ma_<period>` keys (index signature), and the indicator routes answer 200 with data or `{ error }` (`IndicatorsResult`).
- Docs: `cd backend && uv run python ../scripts/check_docs.py`.
- Shell scripts: `shellcheck -x --severity=warning deploy/*.sh start.sh stop.sh backend/scripts/*.sh` (CI job `shellcheck`; not installed on codenv).
- Deploy smoke (needs Docker, so it runs in CI on the runner; also usable on any Docker host): `deploy/smoke.sh` (plus standalone no-Docker `deploy/test-timers.sh`, which checks `deploy/*.timer` via `systemd-analyze calendar`, US `America/New_York` DST safety, first-Sunday `14:00 WIB` restore-test dates, and `deploy/sync.sh` regional waves and `flock` serialization via mock Docker). `deploy/smoke.sh` runs `deploy/test-timers.sh`, builds both images, and checks migrations (including `signal_events`, `signal_outcomes`, and `signal_bucket_stats`), `deploy/sync.sh` (`jci`, tiny run via `SYNC_EXTRA_ARGS=--skip-ticker-list`), `/health`, `GET /` version, the frontend, the `/api` proxy, read-only signal API endpoints (`/api/v1/detectors` and `/api/v1/signals/summary`), `deploy/data-jobs.sh` / `deploy/stockhub-data-jobs.timer` (daily `app.macro sync`, `app.regime compute`, `app.actions sync`, read-only `app.actions check`, `app.calendar_events sync`; smoke runs only the `actions-check` step), `deploy/backfill-signals.sh` / `deploy/stockhub-backfill-signals.service` (`python -m app.signals backfill|rebuild-stats` under `nice`/`ionice` and memory/CPU caps), shared `heavy-job.lock` contention across `deploy/sync.sh` (`jci` and `us`), `deploy/backfill-signals.sh`, `deploy/backup.sh`, and `deploy/restore-test.sh`, `deploy/backup.sh` (`-Fc`), and `deploy/restore-test.sh` (`.dump` and legacy `.sql.gz` with `REQUIRE_SIGNAL_TABLES=1`).
- Scale benchmark (nightly and manual workflow `.github/workflows/scale-benchmark.yml`, outside `ci-ok`): `cd backend && uv run python ../scripts/scale_benchmark.py` (pass `--skip-db` for an in-memory detector scan check without PostgreSQL).
- Required checks: branch protection lists only `ci-ok` (job in `.github/workflows/ci.yml`, passes when every job in its `needs` list succeeded) plus the Security workflow jobs. A new required CI job must be added to `ci-ok`'s `needs` in the same PR.

## 6) API and DB Alignment Rules

- All public API routes are under `/api/v1` (plus `/health` and `/`).
- If endpoint behavior changes (params, defaults, response fields, status mapping, errors), update in the same PR: router or service, the response model in `backend/app/schemas/`, `backend/openapi.json`, `frontend/src/lib/api.ts`, `frontend/src/types/index.ts`, `API_CONTRACT.md` (with a changelog row and title version bump).
- If a model, table, constraint or index changes, update in the same PR: the SQLAlchemy models, an Alembic migration, impacted routers and services, `DB_DESIGN.md` (table docs, SQL schema, changelog row and title version bump).
- README.md and other docs link to these files instead of copying route or table lists.

## 7) Change Checklist (every PR; the PR template mirrors it)

1. Clarification: ambiguous requirement? Ask before implementing.
2. Impact scan: backend routes/services/models, frontend API/types/pages, scripts, tests, CI, deploy, docs.
3. Options and scale: several valid approaches? Give a recommendation; avoid over-engineering for current scale.
4. API contract changed? Update `API_CONTRACT.md` (changelog row).
5. DB design changed? Update `DB_DESIGN.md` (changelog row).
6. Workflow, architecture map, commands or conventions changed? Update this file.
7. Frontend-backend sync: `frontend/src/lib/api.ts` and `frontend/src/types/index.ts` still match.
8. Tests: new behavior has tests; a known bug you touched is pinned or fixed per its issue.
9. FV: code covered by an FV model (section 10) changed? Update the model and re-run it, or say why not.
10. Verification: gates and the docs check pass; record what you ran in the PR.

If a document needs no change, tick its "no change" box in the PR template.

## 8) Practical Conventions

- Prefer clear, cohesive diffs sized for correctness and maintainability; minimal changes are preferred only when they are also optimal.
- Preserve legacy compatibility when the contract requires it (example: legacy sync status values mapped to API contract values).
- Keep error responses in `{ "detail": ... }` shape.
- Keep defaults aligned with contract docs (pagination, range, MA periods, screener limits).
- For divergence features, preserve strategy metadata fields expected by the frontend.
- `frontend/src/lib/` must stay tracked: Python ignore rules in `.gitignore` are anchored to `/backend/`; never add unanchored `lib/`, `build/`, `dist/` or `env/` rules.

### Frontend conventions

- Colours: the brand green (`--primary`) is for controls only. Data uses `--positive`/`--negative` (up/down, % change), `--signal-confirmed`, `--signal-aggressive`, `--signal-pending` and `--ma-*`; no violet in signal colours. Chart-facing tokens are hex only, because `frontend/src/lib/chartTheme.ts` parses them and adds alpha with `withAlpha()`.
- Numbers and dates: one `id-ID` number format (11.573,05), IDR market cap, and one `en-GB` date format (`02 Mar 2026` / `02 Mar 2026, 10:30`), all from `frontend/src/lib/format.ts`. Exception (#303): the Lab and detector Versions pages write their statistics in `en` (`20,556` / `44.9%`) through the `signalAudit.ts` helpers (`formatStatCount`, `formatRatePct`, `formatSignedPct`). Never call `toLocaleString`, `toLocaleDateString` or `toFixed` in components.
- Tailwind 4 is CSS-first: configuration lives in `frontend/src/app/globals.css` (`@theme inline`, `@custom-variant dark`); the PostCSS plugin is `@tailwindcss/postcss`; there is no Tailwind config file.
- shadcn/ui: components live in `frontend/src/components/ui/`, added with `npx shadcn@latest add`. `shadcn` and `tw-animate-css` are devDependencies (only `globals.css` imports them, at build time). `cn` comes from `frontend/src/lib/utils.ts`.
- After regenerating `frontend/src/hooks/use-mobile.ts`, restore its `useSyncExternalStore` version: the generated one calls setState in an effect, which the react-hooks lint rules reject under `--max-warnings 0`.
- Tests (vitest): jsdom lacks `matchMedia` and `ResizeObserver`; the stubs live in `frontend/vitest.setup.ts`. Components with a Tooltip need a `TooltipProvider` in tests. Radix Tabs activate on pointer down, so use `userEvent`, not `fireEvent.click`. Tests and scripts must not depend on the shell environment (`frontend/vitest.config.mts` blanks the API env vars).
- Lightweight Charts: a chart-level `localization.priceFormatter` overrides every scale, including volume. Set `priceFormat` per series with `CHART_PRICE_FORMAT`, `CHART_DECIMAL_FORMAT` or `CHART_VOLUME_FORMAT` from `frontend/src/lib/format.ts`. Do not set `localization.locale`; it also translates the date axis.
- The Next.js API proxy forwards only `GET` and `HEAD`; admin actions are disabled in the UI unless `NEXT_PUBLIC_ADMIN_ACTIONS` is set (see `API_CONTRACT.md`).
- TypeScript is pinned to 5.x (`.github/dependabot.yml` ignores major updates) because `openapi-typescript@7.13.0` requires `typescript: ^5.x` as a peer dependency and `npm ci` fails with TypeScript 7.

### Backend and data conventions

- yfinance 1.8: only `yf.set_tz_cache_location` is public for cache placement, and it sets the tz, cookie and ISIN caches; they go to `YFINANCE_CACHE_DIR` (default `/tmp/yfinance`).
- yfinance keeps one process-wide session, cookie and crumb (`YfData`). Never create a session per call: concurrent workers swap it and Yahoo answers `HTTP Error 401: Invalid Crumb` with an empty info dict (#73). `app/tools/yfinance.py` uses one lazily created shared session; company info is retried once after a pause, and symbols known to have no info are not retried again.
- Yahoo returns an empty frame, not an exception, for delisted, dropped or suspended IDX symbols (it only logs "possibly delisted"); the sync counts those as failed (`NoPriceDataError`).
- IDX symbols always need the `.JK` suffix: bare codes such as `META`, `POOL` and `TECH` are other companies on foreign markets.
- Ticker `name`, `sector` and `industry` follow Yahoo Finance's classification, not IDX-IC.
- Today's bar is stored only after the listing's close on its own IANA clock (#141): IDX `SYNC_BAR_FINAL_AFTER` (default 17:00 WIB), other markets `MARKET_BAR_FINAL_AFTER` (JSON override); `crypto`/`fx` wait for the local day to end. The 17:00 IDX figure and the non-IDX default cutoffs are assumptions, not yet checked against official exchange sources.
- Dividend rewrite (#372): off until `DIVIDEND_REWRITE_ENABLED=true` **and** the market is in `DIVIDEND_REWRITE_MARKETS` (comma-separated: `IDX`, `US`, `SGX`, `HKEX`, `KLSE`, `TSE`; default empty; US ETFs count as `US`). Then the sync scales a ticker's older bars and signal levels by a new dividend's factor, or reports it. More tickers of one market than `DIVIDEND_REWRITE_MAX_TICKERS_<MARKET>` in one sync job hold that market only: nothing of it is rescaled, all are reported (#381). Default 50 for IDX and US; the others have no limit yet, and listing one without a limit refuses to start. US signals scanned on the ex-date, before Yahoo rescales, are found from `price_rescales` and `created_at` and scaled in the same run, never deleted; `python -m app.rescale early-signals [--index X]` counts them by market and detector (read-only). `python -m app.rescale repair [--index X] [--symbols A,B] [--compare-signals] [--workers N]` is a dry run over the whole history; `--write` stores it (refused above 50 tickers unless `--max-tickers` is given), then run `python -m app.signals rebuild-stats` once afterwards. `python -m app.rescale log --index X` lists what was applied; `python -m app.rescale undo <id>` reverses one row, newest first per ticker, for `DIVIDEND_SNAPSHOT_RETENTION_DAYS` (default 90) after it was applied: then `python -m app.health check` clears the saved values, keeps the log row and `log` shows `can_undo` no (#380). Any production write needs Aditya's approval, a fresh backup and a tested restore first.
- Late signal dates (#371): `python -m app.signals fix-late-dates [--index X] [--symbols A,B] [--workers N] [--out-csv F] [--approved F]` lists stored `divergence` and `triangle` events dated later than a full-history scan gives them; dry run unless `--write`. A write needs `--approved F`, the approved list as a CSV with an `id` column (#381): only ids in that file **and** late in the current scan are written; other late ids are printed and left alone. A write moves the date and the fields that follow from it, regrades the outcomes, keeps `id`, `created_at` and `dedup_key`, sends no alert and rebuilds bucket stats. IDX rows are written only by a run not narrowed by symbols or a non-JCI index, once all of them have more than 20 later bars. Every changed row is logged in `signal_late_date_fixes` in the same transaction. `python -m app.signals restore-late-dates [--run N] [--write]` (#381) puts dates, dependent fields and outcomes of one write back (the newest by default), dry run unless `--write`; a row whose date changed since, or whose ticker had a dividend rewrite applied or undone since, is skipped and reported (exit 2). Restore late dates before undoing an older dividend rewrite of the same ticker. Any production write needs Aditya's approval, a fresh backup and a tested restore first. Fixed order: the #372 repair (`--max-tickers` set to the count recalculated that day), then recalculate the late list, then write.
- New stocks in an index (#374): the daily signal update first scans the full history of an active ticker whose `tickers.signals_backfilled_at` is NULL, so its signals get their real dates, then marks it done; a ticker with too few bars for every detector (80 today) is scanned in full each day until it has them. At most `SIGNAL_BACKFILL_MAX_TICKERS` (default 50) per run; the rest gets no scan until a later run, only grading. Old signals found this way send no webhook alerts (freshness filter). A whole market is still loaded with `--skip-signals` followed by `python -m app.signals backfill`, which sets the same mark when run without `--detectors`.
- Corporate actions (#192): `python -m app.actions sync [--index X] [--symbols A,B]` stores Yahoo dividends and splits in `corporate_actions`; `python -m app.actions check` exits 2 when a stored split's bars jump by its ratio (`unadjusted`: bars fetched before the split, never rescaled; zero-volume bars are skipped, so a flat placeholder bar on the ex-date, like TMAS 2023-05-23 in #249, does not count). It also searches the last 20 traded bars before the ex-date for a lasting jump within about 15% of a ratio of at least 1.5, because the sync after a split rewrites only its last 7 days (PRDA 2026-12-10, #372), and prints it as `step=`; smaller ratios are checked at the ex-date only. Regrade path, only with Aditya's approval: back up `prices`, `technical_indicators` and `signal_*` rows of the ticker and test the restore, then reload the ticker's full price history (neither a normal sync nor `sync run --full` does this for a ticker that has bars: both fetch only the last 7 days), then `python -m app.signals backfill --symbols X` and `rebuild-stats`. Never automatic.
- US onboarding (#142): index codes `SP500` and `NDX` read Wikipedia's constituents table (bundled snapshot fallback in `ticker_list_fetchers/data/`); `US_ETF` is the curated `data/us_etf.txt` (the ~20 ETF pilot). Create the rows with `python -m app.sync init-index --index SP500|NDX|US_ETF|JCI` (presets in `app/sync/index_presets.py`: exchange `US`, asset_class `etf` for `US_ETF`; an existing row is never changed, a mismatch exits 2). Exchange `US` falls back to the S&P 500 level (`SPX`) for relative strength, the lab benchmark and the regime badge, like `NYSEARCA`. Exception: US ETFs listed in `ETF_UNDERLYING` (`app/markets.py`: TLT, IEF, HYG rates/credit; GLD, SLV, USO commodity) get no equity benchmark at all: `rs_breakout` skips them, the lab audit has no benchmark when it holds one, the live leaderboard gives them no index return (Mirabel, #316). USO holds rolling oil futures, so roll costs make it lag spot crude. Symbols stay in exchange form (`BRK.B`); the sync asks Yahoo for `BRK-B`. Yahoo pacing: `YFINANCE_RATE_LIMIT_DELAY` (seconds between request starts, jittered, shared by all threads), `YFINANCE_MAX_RETRIES` / `YFINANCE_BACKOFF_SECONDS` (429 backoff, exponential), `YFINANCE_BATCH_SIZE` (symbols per `yf.download`, 1 = off; misses fall back to single downloads), `SYNC_COMPANY_INFO_MAX_AGE_DAYS` (skip the info request while key_metrics is younger; 0 = every changed run). Code defaults keep the old behaviour; deploy env sets the US values.
- Macro series (#143): `python -m app.macro sync|list` fills `macro_series` / `macro_observations` from the registry in `app/macro/series.py` (Yahoo, FRED CSV without a key). `GET /fx/rates` derives cross rates from the `USDxxx` series. Settings `MACRO_DEFAULT_START_DATE` (2015-01-01), `MACRO_REFETCH_DAYS` (10). Futures/VIX cutoff 17:15 New York is an assumption. Yahoo blanks the newest daily close overnight (NaN, or the row is dropped with `auto_adjust`). The sync then fills the newest **final** day of the series, also when today's moving bar is already there (Tokyo and the UTC day open before the 07:15 WIB run), and logs a warning. Series with a session close (`final_after` set): `history_metadata.regularMarketPrice` when `regularMarketTime` falls on that date before the cutoff, else the last hourly close before the cutoff. FX (weekdays) and crypto (every day, `trades_weekends`): the last hourly close, only when the day's 23:xx hour is present; thin currencies (IDR, MYR) and Fridays often lack it and then wait for the next run. A filled value is an estimate that the next run replaces with Yahoo's daily close (usually within 0.5%, gold and Brent about 1% to 1.5% because they settle earlier in the day). With no quote the day is skipped, and older blank bars are always skipped with a warning (#254, #356).
- Data health (#193, #226): `GET /health/data?index=` and `python -m app.health check|latest [--index X] [--format kv] [--strict]` (exit 1 fail, 2 warn, 3 unknown index). Every stored close that a sync changes is logged to `price_revisions`; `check` prunes rows older than `DATA_HEALTH_RETENTION_DAYS`. Settings: `DATA_HEALTH_LOOKBACK_DAYS`, `DATA_HEALTH_REWRITE_PCT`, `DATA_HEALTH_SYNC_GRACE_MINUTES`, `MARKET_HOLIDAYS` (JSON, market code to dates; used only by `sync_missed`). Thresholds are first guesses until a week of real JCI runs.
- Strategy lab (#153): `POST /api/v1/lab/audit` in `backend/app/routers/lab.py`; the pure slot simulation (realised equity, drawdown, monthly table) is `backend/app/lab/engine.py` and the queries `backend/app/lab/service.py`. It only reads `signal_events`, `signal_outcomes` and `daily_prices`; nothing is stored. Exit dates are the stored trading date `exit_bar` bars after the signal (bar H under `exit=horizon`). Same-day ties are ranked by liquidity tier, then a seeded hash of the event id (never by symbol); the benchmark is the index buy-and-hold over the same dates from the macro level series. `GET /api/v1/lab/shadow` (#154, `backend/app/lab/shadow.py`) is the live leaderboard: live = stored within 5 days of the signal date, re-priced from the open of the first bar after `created_at` to the exit-bar close of the same series; `below_zero` flags a detector whose rolling 90-day live expectancy is below 0 over at least 30 live trades (descriptive, not a significance test), with the home-index return and excess over the same holding periods.
- Price corrections (#350): known Yahoo defects live in `PRICE_CORRECTIONS` (`app/sync/price_corrections.py`: drop a bar, or rescale bars before a date) and are applied to fetched bars before every price write. A rescale runs only when the split step is present; an unclear step leaves the old bars unwritten (`uncovered`), and a defect that upstream fixed shows as `obsolete_corrections` in data health: remove the entry then. New entries need evidence on an issue and the lead's review; stored rows are repaired separately.
- Market regime (#144): `python -m app.regime compute` (after `python -m app.macro sync`, which now also fetches the index levels `JKSE`, `SPX`, `NDX100`) stores daily states in `market_regimes` (without `--index` it skips indexes not yet in `indexes`, e.g. US before onboarding, with a warning, and exits 1 only when one fails or none computed); `python -m app.regime validate --index JCI` prints the sign-off report (breadth-covered period only for the gates; episode-bootstrap outcome cells with Mirabel's pre-registered rule, #243). Until Mirabel signs off a `regime_version` (add it to `VALIDATED_VERSIONS` in `app/routers/regime.py`), the regime is a badge only: no bucket key, no freeze on `signal_events`, no screener filter. Thresholds change only through a new entry in `REGIME_PARAMS`.
- Detector plugins (#150): `backend/app/detectors/volatility_squeeze.py` (`volatility_squeeze` 1.0.0, experimental: Bollinger Bands inside the Keltner Channel for at least 6 bars, signal on the release bar, direction from close vs the midline, invalidation at the far side of the squeeze range, no target). `backend/app/detectors/pocket_pivot.py` (`pocket_pivot` 1.0.0, experimental, bullish: up close in the upper half of the range on volume above every down-day volume of the prior 10 bars, close above SMA50 and 0-5% above SMA10; invalidation a close below min(bar low, SMA10), no target; buckets `volume_tier` (>= 1.5x strong) and `extension_tier` (<= 2% tight)). `backend/app/detectors/mean_reversion.py` (`mean_reversion` 1.0.0, experimental: first close with z-score <= -2 (bullish `oversold`) or >= +2 (bearish `overbought`) vs its 20-bar mean and population std; target the 20-bar mean, invalidation 2 Wilder ATR(14) beyond the entry; buckets `direction`, `trend` vs SMA200 (`with_trend` = a dip above it or a spike below it), `depth` (|z| >= 3 extreme); `lookback_bars` 260 so the incremental scan sees the SMA200). `backend/app/detectors/bearish_divergence.py` (`bearish_divergence` 1.0.0, experimental: two swing highs (5 bars each side, 5-60 bars apart, line of sight) where RSI(14) disagrees by at least 2 points, `regular` = higher price high with lower RSI high, `hidden` = lower price high with higher RSI high; stamped at the bar confirming the second high, invalidation a close above it, no target; buckets `sub_type` and `rsi_zone` of the first high). `backend/app/detectors/rs_breakout.py` (`rs_breakout` 1.0.0, experimental, bullish: the close / home-index close line (input `index_close`, which the loader fills from the macro series in `INDEX_LEVEL_SERIES`, JCI→JKSE, SP500→SPX, NDX→NDX100; bars without an index close that day have no RS and are skipped) closes above its prior 60-bar high after a base of at least 10 bars; `leading` when price is below its own 60-bar closing high, `confirmed` when price breaks out too; invalidation the lowest low of the last 20 bars, no target; buckets `sub_type` and `trend` vs SMA50; the JKSE level arrives with the 07:15 WIB macro sync, so live signals appear one scan late but are stamped on their own date). `backend/app/detectors/mtf_confluence.py` (`mtf_confluence` 1.0.0, experimental: the daily close crosses its 20-day SMA in the direction of the weekly trend, where the weekly trend uses completed ISO weeks only (last weekly close vs a rising or falling 10-week SMA); `bullish_resume` and `bearish_resume`; invalidation the 10-bar low or high, no target; buckets `sub_type`, `weekly_strength` (strong at 5% or more past the weekly SMA) and `pullback` (short at 3 bars or fewer on the wrong side of the daily SMA). A new detector only implements the plugin (`scan` pure and causal, a stable `dedup_key` that does not depend on the scan window) and is imported in `app/detectors/__init__.py`; history and grading come from `python -m app.signals backfill`. One PR per detector.
- `python -m app.sync run` does not create the index row; create it first through `python -m app.sync init-index`, `POST /indexes` or `POST /sync/init-index`. `deploy/sync.sh` runs `init-index` itself for `JCI`, and for other codes with `SYNC_ENSURE_INDEX=1`; an unknown code or a row that differs from its preset skips that index and fails the unit after the rest of the wave (#373).

### Environment facts (codenv dev host)

- No Docker, shellcheck, jq, Java or Chrome on codenv; actionlint, hadolint, gitleaks, uv and Node.js are installed. Anything that needs the missing tools runs in CI on GitHub runners (they have Docker, shellcheck and jq); shellcheck can also be fetched to `/tmp` for a local run. Installing tools on codenv or CT 202 goes through Elymas.
- Compose: `COMPOSE_PROJECT_NAME` overrides the `name:` in a compose file (`deploy/smoke.sh` uses this to stay apart from the real stack).
- The lead's GitHub token can create, edit, label, close and set milestones on issues (since 2026-12-09). The agents' tokens cannot read Dependabot alerts or change repository settings; Aditya does those in the GitHub UI.
- The Bash tool's working directory resets after each call: use absolute paths or `git -C`.

## 9) Testing Strategy

- Every bug fix and every new behavior comes with a test in the same PR.
- Known bugs are pinned, not ignored: a test that asserts the correct behavior, marked `pytest.mark.xfail(strict=True, reason="#<issue>")` (frontend: `it.fails` with the issue number). When the bug is fixed the test passes, strict xfail fails CI, and the marker must be removed in the fixing PR.
- Quant code (`divergence_detector.py`, `triangle_detector.py`, indicators) needs golden tests on hand-made series and property tests (Hypothesis) for the invariants in section 10.
- Layers: unit and property tests (backend pytest, frontend vitest); API contract tests (Schemathesis, `backend/tests/test_schemathesis_api.py`: every operation against a seeded PostgreSQL, no 5xx and responses match the schema; findings that are not fixed yet are listed in its `KNOWN_FAILURES` with their issue and run as strict xfail, so remove an entry in the PR that fixes it); browser smoke and accessibility tests (Playwright and axe, CI job "Frontend (Playwright smoke and axe)"); deploy smoke test (`deploy/smoke.sh`, CI job `deploy-smoke`).

## 10) Formal Verification (FV)

Status: in the repo and CI (`fv/`, CI job `fv`, which installs Bend, Java 21 and the pinned `tla2tools.jar`; the smoke model `fv/tla/smoke/` proves TLC works, see `fv/README.md`; Java is not on codenv); the sync lock and recovery model `fv/tla/sync/` (#38) passes cleanly on the fixed protocol (#53 fixed). Approved by Aditya (2026-12-07): Hypothesis, Schemathesis, CrossHair and icontract as dev dependencies; Bend 2 and TLA+/TLC in CI. Lean and installs on the codenv host still need approval (and Elymas).

| Layer | Code | Method | State |
|---|---|---|---|
| 1. Quant logic | `backend/app/services/divergence_detector.py`, `backend/app/services/triangle_detector.py` | Hypothesis properties; Bend 2 proofs on a discrete model; CrossHair optional | Hypothesis in `backend/tests/`; Bend model in `fv/bend/`, run in CI |
| 2. Sync orchestration | `backend/app/sync/runner.py`, `backend/app/sync/market_time.py`, `backend/app/services/data_sync.py`, `backend/app/routers/sync.py` | TLA+ spec checked with TLC (`fv/tla/sync/`, run by CI job `fv`) | done; all invariants pass (`fixed.cfg`) |
| 3. API and DB contracts | `backend/app/routers/`, `backend/app/models/`, `API_CONTRACT.md`, `DB_DESIGN.md` | Schemathesis against the OpenAPI schema; docs drift check; PostgreSQL invariant queries | docs check, OpenAPI snapshot and Schemathesis run done |

Invariants to keep true (the specs the FV checks encode):

- **No look-ahead:** a divergence signal is never stamped earlier than the bar that confirms its pivot (`p2 + right_count`), and results on a series prefix do not change when later bars are added.
- **Pivot buckets:** with a valid config (`agg_min <= agg_max < conf_min <= conf_max < pivot_left_window`) every bucket is reachable and each candidate lands in at most one; `p1_index < p2_index <= p1_index + MAX_LOOKBACK_BARS`.
- **Triangles:** `gap_start > gap_end > 0`, `0 < compression_ratio <= 0.8`, touch counts meet the minimums, `potential` and `breakout` fields are mutually consistent, and `_compute_confidence` returns an int in `[0, 100]` for any finite or non-finite input.
- **Sync:** at most one worker writes an index at a time; a ticker marked `completed` has indicators for every committed price, also after a crash and an incremental retry; recovery never fails a job whose worker holds the lock; `0 <= failed_tickers <= processed_tickers <= total_tickers`; no bar for today enters `prices` before market close (WIB).
- **API and DB:** no input produces an unhandled 5xx; hard deletes leave no orphan rows; natural keys stay unique (including `NULLS NOT DISTINCT` on `technical_indicators`); stored timestamps are timezone-aware UTC.

Model drift rule: `fv/manifest.toml` lists each model, the source symbols it models and a hash of their code (AST, so formatting and comments do not count). CI fails when covered code changes without the manifest. When you change covered code, update the model, re-run it and refresh the hash in the same PR (steps in `fv/README.md`). A law that now fails is a finding to report as an issue, never something to delete.

Run every model: `cd backend && uv run python ../scripts/check_fv_manifest.py --run` (Bend on codenv is `~/.bend/bin/bend`; put it on `PATH`). The old shared sandbox copy is retired; `fv/bend/` is the only copy.

Known findings (`bug` label, current milestone; fix only in the assigned issue, pin with strict xfail until then): none currently open.

Pin any new finding with `pytest.mark.xfail(strict=True, reason="#<issue>")` (or `KNOWN_FAILURES` in `backend/tests/test_schemathesis_api.py`): when the fix lands, its test starts passing, strict mode fails the run, and you remove the marker in the same PR. Property tests (Hypothesis) live in `test_divergence_properties.py` and `test_triangle_properties.py`; the default profile is small and derandomized, `HYPOTHESIS_PROFILE=explore uv run pytest tests/test_*_properties.py` runs 1000 examples per test and is worth a run after any detector change. The tests call the detectors without a database (`db=None`, `points=` / replaced `_fetch_prices`).
- A confirmed regular divergence uses `p1.low` (the first low) as its invalidation level, which is above `p2.low`, so the bars right after the signal normally invalidate it. This is the intended rule (Aditya, 2026-12-08, #72); the tests pin it.

## 11) Agent Knowledge Hygiene

- **Repo first.** Project facts, conventions, commands and quirks go into this file (or `API_CONTRACT.md`, `DB_DESIGN.md`, `deploy/README.md`) through a PR. If you had to rediscover something, add it here.
- **Skills are thin.** An agent skill for this repo calls the repo's gate scripts, docs check and other scripts and links to sections here. It never copies command lists, versions or rules, so it cannot go stale.
- **Notes are temporary.** Personal notes and memories hold only in-flight task state and personal preferences. Delete them when the task merges.
- **Retro.** The lead runs a weekly drift audit (docs check on `master`, open findings, stale branches and worktrees, Dependabot backlog, stale agent notes) and opens issues for what it finds.

## 12) Definition of Done

A change is done when it is merged to `master` with every CI check green, code, tests and docs are aligned (the docs check passes), the PR template is complete, and its issue is closed. Deployed means a `vX.Y.Z` tag is live on the guest.
