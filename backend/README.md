# StockHub backend

FastAPI + SQLAlchemy 2.1 service. Python 3.14, managed with [uv](https://docs.astral.sh/uv/).

## Setup

```bash
cd backend
uv sync                      # creates .venv from uv.lock (installs Python 3.14 if missing)
uv run uvicorn app.main:app --reload --port 8000
```

Dependencies live in `pyproject.toml`; `uv.lock` pins exact versions and is committed.
There is no `requirements.txt`. If a tool needs one, generate it from the lock:

```bash
uv export --frozen --no-dev --no-hashes -o requirements.txt
```

Add or change a dependency with `uv add <pkg>` (or `uv add --dev <pkg>`), then commit both files.

## Database

`DATABASE_URL` comes from the environment or `backend/.env`. PostgreSQL URLs written as
`postgresql://…` or `postgres://…` are normalised to `postgresql+psycopg://…` (psycopg 3),
so the driver is always explicit.

## Quality gates

```bash
scripts/check.sh             # the whole gate (what CI runs): ruff, format, mypy, pytest + PostgreSQL
scripts/check.sh lint        # ruff, format, mypy only
scripts/check.sh test        # pytest only (starts the local PostgreSQL if TEST_DATABASE_URL is unset)
uv run ruff check .          # lint
uv run ruff format --check . # formatting
uv run pytest                # tests
uv run mypy app indicators   # type check (blocking in scripts/check.sh and CI)
```

From the repo root, `pre-commit install` (or `uv run --directory backend pre-commit install`)
runs ruff on staged backend files; mypy is a manual hook: `pre-commit run mypy --hook-stage manual --all-files`.

## Local test PostgreSQL (optional)

The PostgreSQL integration tests skip unless a server is available. CI's PostgreSQL 18 service
is the real gate; for local runs, `scripts/local-pg.sh` sets up a user-space PostgreSQL 18 with
no root and no system install. It downloads Ubuntu's `postgresql-18`, `postgresql-client-18`,
`libpq5` and `liburing2` with `apt-get download` and unpacks them with `dpkg -x` into the
gitignored `backend/.local-pg/` (about 72 MB).

```bash
scripts/local-pg.sh setup          # once: download, initdb (scram), role stockhub_test (CREATEDB)
LOCAL_PG=1 uv run pytest           # starts it for the session, stops it afterwards
scripts/local-pg.sh destroy        # delete everything
```

- Other commands: `start`, `stop`, `status`, and `url`. `url` prints the connection URL,
  which includes the password, e.g. `export TEST_DATABASE_URL=$(scripts/local-pg.sh url)`.
- It listens on 127.0.0.1:55432 (`LOCAL_PG_PORT`) and on a socket inside the folder.
  `LOCAL_PG_DIR` moves the folder.
- Passwords are random and kept only in mode-600 files in the folder.
- Safety: the script only touches a folder it created. `setup` writes `.stockhub-local-pg`
  into it and adopts only a missing or empty folder. Every other command refuses a folder
  without that marker. `/`, `$HOME`, `backend/` and the repo root are always refused.
- `TEST_DATABASE_URL` wins over `LOCAL_PG=1`. If the server was already running, pytest
  leaves it running.
- Each test creates and drops its own scratch database, as in CI.

## API schema

Every route has a Pydantic response model in `app/schemas/`. `openapi.json` is generated from the app and committed; the frontend types (`frontend/src/types/api.gen.ts`, `npm run types:check`) and Schemathesis (`tests/test_schemathesis_api.py`) read it. After a route or model change, run `uv run python scripts/export_openapi.py` and commit the result; `tests/test_openapi_snapshot.py` fails when it is stale.

## Detector tests

`tests/test_divergence_*.py` and `tests/test_triangle_*.py` need no database. Golden tests use
hand-built series (layout in `tests/detector_helpers.py`); Hypothesis property tests check the
invariants in AGENTS.md section 10. Known bugs are strict xfails named after their issue (#50,
#51, #52): fixing one makes its test pass, which fails the run until the marker is removed.
`HYPOTHESIS_PROFILE=explore` runs 1000 random examples per property (about 40 s) instead of 40
derandomized ones. A failing property prints the shrunk counterexample; paste it into a golden
test before fixing the bug.

## Settings

`CORS_ORIGINS` accepts either a comma-separated list (`http://a,http://b`) or a JSON list.
Unknown keys in `.env` (for example `ACTIVE_EXCHANGES`, written by `start.sh`) are ignored.

yfinance calls (`download_stock_data`, `fetch_company_info`) share one HTTP session per process, created on first use. Company info is retried once after a short pause when Yahoo returns no name.

Sync-related:

- `SYNC_COMPANY_INFO` (default `true`): after a ticker's prices, refresh its name, sector,
  industry and today's `key_metrics` row from Yahoo Finance. One extra request per ticker with
  new bars; a failure is logged and never fails the ticker.
- `YFINANCE_CACHE_DIR` (default `/tmp/yfinance`): where yfinance keeps its timezone and cookie
  caches. Its own default (`~/.cache`, i.e. `/app/.cache` in the image) is read-only for the
  runtime user 10001; `/tmp` is a tmpfs in `docker-compose.prod.yml`, so the cache is per run.
- A ticker the source has no data for on its first sync or a `--full` run fails with
  `NoPriceDataError` in `sync_status.error_message` and counts in `failed_tickers` (exit code 2).

## Indicators

`indicators/` follows the canonical definitions and is checked three ways in
`tests/test_indicator_golden.py`: against TA-Lib 0.8.3 outputs committed in
`tests/fixtures/indicator_golden.json`, against an independent plain-Python reference
(`tests/reference/indicators_stdlib.py`) and against hand-computed vectors.

- EMA: k = 2/(n+1), seeded with the SMA of the first n closes (first value at bar n-1).
- RSI: Wilder smoothing; averages seeded with the mean of the first n changes, first value at
  bar n. A window with no gains and no losses gives 50 (TA-Lib's convention).
- MACD EMA mode: textbook EMA(fast) - EMA(slow), each seeded independently. TA-Lib seeds the
  fast EMA at bar slow-1 instead; the two agree to ~1e-12 after about 200 bars.
- MACD default mode (SMA) and VWAP are unchanged pending a product decision; the VWAP test
  is marked xfail.

Regenerate the fixture after a deliberate TA-Lib upgrade:
`uv run python -m tests.fixtures.generate_indicator_golden`.

**Stored values:** the EMA/RSI/MACD-EMA fixes change already stored indicator rows. Data
starts fresh, so after deploying run one full recompute:
`uv run python -m app.sync run --index JCI --full`.
