# StockHub Agent Brief

This file briefs coding agents working in this repository.

## 1) Mission and Guardrails

- Implement features and fixes with optimal scope for the requirement and current repo context (minimal if possible).
- Prefer solutions that reduce long-term maintenance and operational risk at the current project scale.
- Ask focused clarifying questions when requirements, constraints, or success criteria are ambiguous.
- Avoid silent assumptions. If an assumption is needed to unblock progress, state it explicitly and keep it reversible.
- Keep backend, frontend, and docs aligned at all times.
- Treat these as source-of-truth docs:
  - `API_CONTRACT.md` for API behavior, request/response shapes, defaults, and errors.
  - `DB_DESIGN.md` for schema, relationships, constraints, and SQL DDL.
  - `AGENTS.md` for repo workflow, conventions, and agent operating rules.

## 2) Repo Map (Which Way Is Which)

- `backend/`: FastAPI app + SQLAlchemy models + sync/indicator services.
  - `backend/app/main.py`: app entrypoint, CORS, router wiring.
  - `backend/app/routers/`: HTTP endpoints (`stats`, `indexes`, `tickers`, `sync`, `divergences`, etc.).
  - `backend/app/models/`: DB models (`indexes`, `tickers`, `prices`, `key_metrics`, `technical_indicators`, `sync_status`, `sync_jobs`).
  - `backend/app/services/`: domain logic (sync pipeline, indicator calculations, divergence detection).
  - `backend/indicators/`: indicator implementations and registry.
- `frontend/`: Next.js 14 app (App Router) + TypeScript UI.
  - `frontend/src/app/`: route pages (`/`, `/tickers`, `/tickers/[symbol]`, `/screener`).
  - `frontend/src/components/`: feature components (landing, charts, screener, ticker).
  - `frontend/src/lib/api.ts`: frontend API client (must stay contract-aligned).
  - `frontend/src/app/globals.css`: Tailwind v4 (CSS-first, no `tailwind.config`) and the shadcn semantic tokens (`--background`, `--primary`, ...) for light (`:root`) and dark (`.dark`), plus hex data tokens (`--positive`, `--negative`, `--signal-*`, `--ma-*`, `--chart-*`).
  - `frontend/src/components/ui/`: shadcn/ui components (`components.json`); add new ones with `npx shadcn@latest add`.
  - `frontend/src/lib/chartTheme.ts`: chart colours read from those hex tokens. The brand green (`--primary`) is for controls only; up/down, signals and % changes use `--positive`/`--negative`/`--signal-*`.
  - `frontend/src/lib/` must stay tracked: Python ignore rules in `.gitignore` are anchored to `/backend/`; never add unanchored `lib/`, `build/`, `dist/` or `env/` rules.
  - `frontend/src/types/index.ts`: request/response types (must stay contract-aligned).
- Root scripts:
  - `start.sh`: one-command local startup (DB + backend + frontend).
  - `stop.sh`: stop local services.

## 3) Runtime and Commands

- Full stack local run:
  - `./start.sh`
  - `./stop.sh`
- Backend local (Python 3.14, managed by uv; dependencies in `backend/pyproject.toml` and `backend/uv.lock`):
  - `cd backend && uv sync`
  - `cd backend && uv run alembic upgrade head` (PostgreSQL 18 only; `DATABASE_URL` required)
  - Local test PostgreSQL (user-space, no root, gitignored `backend/.local-pg/`): `cd backend && scripts/local-pg.sh setup`, then `LOCAL_PG=1 uv run pytest`; remove it with `scripts/local-pg.sh destroy`. `TEST_DATABASE_URL` takes precedence; CI uses its own PostgreSQL 18 service.
  - `cd backend && uv run uvicorn app.main:app --reload --port 8000`
- Backend quality gates (CI runs the same):
  - `cd backend && uv run ruff check . && uv run ruff format --check .`
  - `cd backend && uv run pytest`
  - `cd backend && uv run mypy app indicators` (informational until the models move to `Mapped[]`)
  - Indicator golden tests (`tests/test_indicator_golden.py`) compare against committed TA-Lib vectors, a plain-Python reference and hand-computed cases. Regenerate the fixture only after a deliberate TA-Lib upgrade: `cd backend && uv run python -m tests.fixtures.generate_indicator_golden`. After an indicator fix is deployed, recompute stored values with `uv run python -m app.sync run --index JCI --full`.
  - Add or change dependencies with `uv add` / `uv add --dev`, never by hand-editing `uv.lock`.
  - Schema changes: edit the models, `uv run alembic revision --autogenerate -m "..."`, review it, update `DB_DESIGN.md`. PostgreSQL tests run when `TEST_DATABASE_URL` points at a PostgreSQL 18 server whose role has CREATEDB.
- Data sync (separate worker process; the API never runs syncs itself):
  - `cd backend && uv run python -m app.sync run --index JCI` (options: `--start-date`, `--workers`, `--skip-ticker-list`, `--full`)
  - `cd backend && uv run python -m app.sync recover` (mark jobs without a live worker as failed)
  - Exit codes: 0 completed or cancelled, 1 failed, 2 completed with some ticker failures, 3 another sync for the index is running.
  - Ticker list: scraped from idx.co.id; its bot protection blocks server IPs, so on failure the sync uses the bundled snapshot `backend/app/tools/ticker_list_fetchers/data/jci.txt` (adds/reactivates only, never deactivates). Refresh the snapshot from the IDX page in a browser when listings change.
- Frontend local:
  - `cd frontend && npm run dev`
- Frontend quality gates:
  - `cd frontend && npm run lint`
  - `cd frontend && npm run build`

## 4) API/DB Alignment Rules

- All public API routes are currently under `/api/v1`.
- If endpoint behavior changes (params, defaults, response fields, status mapping, errors), update:
  - router/service implementation,
  - `frontend/src/lib/api.ts`,
  - `frontend/src/types/index.ts`,
  - `API_CONTRACT.md`.
- If model/table/constraint/index changes, update:
  - SQLAlchemy models,
  - any impacted routers/services,
  - `DB_DESIGN.md` (table docs + SQL schema + changelog).

## 5) Change Checklist (Mandatory for Every Change)

At the end of every task, perform this checklist before finishing:

1. Clarification check:
  - Is any requirement ambiguous or under-specified?
  - If yes, ask necessary questions before implementation.
2. Impact scan check:
  - Check whether the change impacts backend routes/services/models, frontend API/types/pages, scripts, tests, and docs.
  - If yes, include all affected areas in the change.
3. Options and trade-off check:
  - If multiple valid approaches exist, present concise options with trade-offs and a recommendation.
4. Scale sanity check:
  - Assess whether the proposed approach is over-engineered for current scale.
  - If overkill, propose a leaner alternative and explain the trade-off.
5. API contract check:
   - Did API surface or behavior change?
   - If yes, update `API_CONTRACT.md` (and bump changelog entry).
6. DB design check:
   - Did schema/model/constraint/index semantics change?
   - If yes, update `DB_DESIGN.md` (and bump changelog entry).
7. Agent brief check:
  - Did workflow, architecture map, conventions, or guardrails change?
  - If yes, update `AGENTS.md`.
8. Frontend-backend sync check:
   - Ensure `frontend/src/lib/api.ts` and `frontend/src/types/index.ts` still match backend behavior.
9. Verification check:
   - Run the smallest relevant validation (lint/build/targeted run) and record what was verified.
   - If the change touches code covered by a formal-verification invariant (section 7), re-run the matching FV check or say why it was not run.

If a document does not require changes, explicitly state: "checked, no update required" in your final summary.

## 6) Practical Conventions

- Prefer clear, cohesive diffs sized for correctness and maintainability; minimal changes are preferred only when they are also optimal.
- Preserve legacy compatibility when contract requires it (example: legacy sync status values mapped to API contract values).
- Keep error responses in `{ "detail": ... }` shape.
- Keep defaults aligned with contract docs (pagination, range, MA periods, screener limits).
- For divergence features, preserve strategy metadata fields expected by frontend.
- Git flow: branch from `master`, open a pull request against `master`, and hand it to the engineering lead (Muichiro). The lead reviews and merges once all checks are green; engineers do not merge their own PRs. A merge to `master` publishes `edge` images; only a `vX.Y.Z` tag is deployed (see `deploy/README.md`).

## 7) Formal Verification (FV)

Status: pilot. Nothing below runs in CI yet. Only the Bend 2 sandbox is installed; the Python FV packages, Java/TLA+ and Lean wait for approval. Do not install them or add them to `pyproject.toml` without that approval.

Each system layer gets the method that fits it:

| Layer | Code | Method | State |
|---|---|---|---|
| 1. Quant logic | `backend/app/services/divergence_detector.py`, `triangle_detector.py` | `icontract` contracts, CrossHair (Z3), Hypothesis; Bend 2 proofs on a discrete model | Bend only |
| 2. Sync orchestration | `backend/app/sync/runner.py`, `backend/app/sync/market_time.py`, `backend/app/services/data_sync.py`, `backend/app/routers/sync.py` | TLA+ spec checked with TLC | not started |
| 3. API and DB contracts | `backend/app/routers/`, `backend/app/models/`, `API_CONTRACT.md`, `DB_DESIGN.md` | Schemathesis against the OpenAPI schema plus PostgreSQL invariant queries (Alloy optional) | not started |

Invariants to keep true (the specs the FV checks will encode):

- **No look-ahead:** a divergence signal is never stamped earlier than the bar that confirms its pivot (`p2 + right_count`), and results on a series prefix do not change when later bars are added.
- **Pivot buckets:** with a valid config (`agg_min <= agg_max < conf_min <= conf_max < pivot_left_window`) every bucket is reachable and each candidate lands in at most one; `p1_index < p2_index <= p1_index + MAX_LOOKBACK_BARS`.
- **Triangles:** `gap_start > gap_end > 0`, `0 < compression_ratio <= 0.8`, touch counts meet the minimums, `potential` and `breakout` fields are mutually consistent, and `_compute_confidence` returns an int in `[0, 100]` for any finite or non-finite input.
- **Sync:** at most one worker writes an index at a time; a ticker marked `completed` has indicators for every committed price, also after a crash and an incremental retry; recovery never fails a job whose worker holds the lock; `0 <= failed_tickers <= processed_tickers <= total_tickers`; no bar for today enters `prices` before market close (WIB).
- **API and DB:** no input produces an unhandled 5xx; hard deletes leave no orphan rows; natural keys stay unique (including `NULLS NOT DISTINCT` on `technical_indicators`); stored timestamps are timezone-aware UTC.

Bend 2 sandbox (dev host only, outside the repo): `/var/lib/openbot/OpenBot/Shared/stockhub-bend-sandbox/`. `kernel.bend` models `_classify_pivots` and the confirmation index; `LAWS.bend` states the laws; `PROOF.bend` proves them.

- Run: `cd /var/lib/openbot/OpenBot/Shared/stockhub-bend-sandbox && BEND_NO_TELEMETRY=1 ~/.bend/bin/bend PROOF.bend` (expect `ALL PROOFS CHECK`).
- When you change pivot classification, `DivergenceConfig` defaults or confirmation stamping, update `kernel.bend` to match and re-run the proofs. A law that now fails is a finding to report, not something to delete.

Known findings from the FV inspection, not yet fixed (fix them only in an assigned task):

- `divergence_detector.py`: trough, confirmation and signal timestamps are all `p2.date` (look-ahead); default `confirmed_right_max == pivot_left_window`, so `right_count == 5` never reaches `confirmed`; `_detect_emerging_divergence_events` uses a fixed right count of `5` for historical pivots.
- `triangle_detector.py`: at the default thresholds a slope of exactly `-0.02` counts as both flat and falling, so branch order picks the type.
- `data_sync.py`: prices commit before indicators, so a crash in between leaves indicators missing after an incremental retry.
- `app/sync/runner.py`: `recover_stale_jobs` can mark a job failed just after a new worker takes the lock.
- `routers/indexes.py`, `routers/sync.py`: no `max_length` matching the `String(n)` columns (long input gives a 500); `routers/sync.py` writes naive `datetime.now()`.

These findings are pinned by `pytest.mark.xfail(strict=True, reason="#<issue>")` tests in `backend/tests/test_divergence_detector.py` (#50, #51) and `test_triangle_detector.py` (#52). When you fix one, its test starts passing, strict mode fails the run, and you remove the marker in the same PR. Property tests (Hypothesis) live in `test_divergence_properties.py` and `test_triangle_properties.py`; the default profile is small and derandomized, `HYPOTHESIS_PROFILE=explore uv run pytest tests/test_*_properties.py` runs 1000 examples per test and is worth a run after any detector change. The tests call the detectors without a database (`db=None`, `points=` / replaced `_fetch_prices`).
- A triangle line fitted in `breakout_relaxed` mode can report `touch_count` 1 (below `min_touches`): pinned by `test_known_relaxed_lines_keep_the_minimum_touches`, no issue number yet.
- A confirmed regular divergence uses `p1.low` as its invalidation level, which is above `p2.low`, so the bars right after the signal normally invalidate it. This matches the API contract, so it is pinned as behaviour, not a bug; whether it is the intended rule is a product question.

## 8) Definition of Done

A change is done only when code + docs + contract alignment are complete, and the mandatory checklist above is satisfied.