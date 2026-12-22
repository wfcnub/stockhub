# StockHub

StockHub is a stock analysis platform with historical price data, technical indicators, sync orchestration, divergence screening, and triangle pattern screening. It currently supports Jakarta Composite Index (IDX) and is designed to be extended to additional indexes/exchanges.

## Tech Stack

- **Backend**: FastAPI (Python 3.14, managed with uv)
- **Frontend**: Next.js 16, React 19, TypeScript, Tailwind CSS 4 + shadcn/ui
- **Database**: PostgreSQL 18 (schema managed with Alembic)
- **Charts**: Lightweight Charts
- **Data Source**: Yahoo Finance (`yfinance`)

## Project Structure

```text
stockhub/
├── backend/                    # FastAPI backend
│   ├── app/
│   │   ├── main.py            # Entry point + router wiring
│   │   ├── config.py          # Settings
│   │   ├── models/            # SQLAlchemy models
│   │   ├── routers/           # API endpoints
│   │   ├── services/          # Business logic
│   │   ├── db/                # Database config
│   │   └── tools/             # Data source and ticker list fetchers
│   ├── indicators/            # Technical indicator library
│   ├── pyproject.toml
│   └── uv.lock
├── frontend/                  # Next.js frontend
│   ├── src/
│   │   ├── app/              # App Router pages
│   │   ├── components/        # React components
│   │   ├── lib/               # API client
│   │   └── types/             # TypeScript contract types
│   └── package.json
├── API_CONTRACT.md            # API contract (source of truth)
├── DB_DESIGN.md               # Database design (source of truth)
├── SIGNAL_HISTORY.md          # Signal history design (approved, M2)
├── AGENTS.md                  # Agent workflow and guardrails
├── start.sh                   # Quick start script (all services)
├── stop.sh                    # Stop local services
└── docker-compose.yml         # Local dev services
```

## Prerequisites

- **uv** - [Install uv](https://docs.astral.sh/uv/getting-started/installation/) (it installs Python 3.14 if needed)
- **Node.js 24** (see `frontend/.nvmrc`) - [Download Node.js](https://nodejs.org/)
- **Docker** (optional, PostgreSQL local dev) - [Download Docker](https://www.docker.com/)

## Quick Start

### Option 1: Startup Script (Recommended)

```bash
# Start all services (database, backend, frontend)
./start.sh

# Stop all services
./stop.sh
```

The script will:

1. Create environment files if missing.
2. Start PostgreSQL 18 (Docker) and apply the migrations.
3. Install Python and Node.js dependencies.
4. Start backend on `http://localhost:8000`.
5. Start frontend on `http://localhost:3000`.

### Option 2: Manual Setup

#### 1. Database (PostgreSQL 18)

```bash
docker compose up -d db
```

Any PostgreSQL 18 server works; set `DATABASE_URL` accordingly. SQLite is not supported.

#### 2. Backend

```bash
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000
```

#### 3. Frontend

```bash
cd frontend
npm install
npm run dev
```

Access the app at `http://localhost:3000`.

## API Endpoints

All routes are under `/api/v1` (plus `/health` and `/`). The full list, request/response shapes and errors live only in [API_CONTRACT.md](./API_CONTRACT.md); CI checks that it matches the app's routes.

## Frontend Pages

### Home (`/`)

- Hero statistics (`GET /stats`)
- Sync controls and progress polling (`POST /sync/start`, `GET /sync/progress`, `POST /sync/stop`)
- Feature navigation cards

### Tickers (`/tickers`)

- Searchable, sortable, paginated ticker list
- Filters by index and sector

### Ticker Details (`/tickers/{symbol}`)

- Latest key metrics (P/E, PBV, market cap, dividend yield, EPS, ROE)
- Price chart with MA overlays
- RSI and MACD panels
- Divergence overlays and parameterized detection controls
- Triangle pattern overlays (potential + breakout states)
- Market regime badge (#149): the state of the ticker's broad index (JCI for IDX, SP500 for US listings, or its home index when that is JCI, SP500 or NDX) and since when it holds, from `GET /market/regime`. Display only while the regime model is not validated; hidden when the index has no regime yet
- Chart events (Overlays, "Dividends and splits", `?events=1`): D markers on ex-dividend dates and S markers on splits from `GET /tickers/{symbol}/actions`; an ex-date on a non-trading day sits on the next bar, and hovering the bar shows the amount or ratio.
- Earnings and central bank meetings (Overlays, `?cal=1`, #283): E markers below the bar on the ticker's earnings dates and F, J and B markers on FOMC, Bank of Japan and Bank Indonesia decision days, from `GET /calendar/events`; display only. Hovering the bar names the event, a line under the chart lists the next earnings date and the next meeting, and a note credits the sources (Source: Bank of Japan, as its terms ask)
- "Add to watchlist" popover

### Screener (`/screener`)

- Mode switch: divergence screener, triangle screener or fundamentals screener
- Configurable detection windows and filters per mode
- Edge gate label (#302): a strategy that passes the gate is labelled "Beats random entry" (the 95% CI of its excess
  over a random entry on the same tickers is above zero), with its absolute expectancy next to it (`avg +0.84%`) on
  the screener, the chart's signal panel, the Lab and the Versions page
- Edge scope (#323): a row's label comes only from the ticker's home index (`unproven` when it has no stats); the
  pooled detector and strategy labels never stand in for it. Detector-level labels and track records read all markets
  pooled (IDX and US ETFs) and say "all markets"; the chart's signal panel tags each summary "This ticker", the home
  index (`JCI only`) or "All markets"
- "Add to watchlist" in each expanded row
- Phone layout (#362), below 768 px: every filter sits behind one "Filters" button that counts the active ones, and
  results are cards (symbol, last close, signal, age, rating, average net return) with the rest behind "Details".
  Divergence and triangle rows carry no price, so each card on screen reads `GET /prices/{symbol}/latest`
- Market bar (#148): Exchange and Asset class filters for every tab, sent to the server as `exchange` and
  `asset_class` and kept in the URL. Rows outside IDX show their exchange, link to `/tickers/EXCHANGE:SYMBOL`, and
  show prices and amounts in their own currency (`US$ 12,40 B`); rupiah amounts stay bare.
  Min traded value is typed in the selected exchange's currency (USD presets 1M/10M/50M on NASDAQ); with
  any exchange it stays IDR and applies in each listing's own currency. Changing currency clears it.
- Amounts in (#148): Native, USD or IDR. Traded value and market cap are converted with `GET /fx/rates`
  (marked ≈, native amount in the tooltip); prices stay native. The choice is kept per browser.
- Fundamentals tab (`/screener?mode=fundamentals`): filter active tickers by index, sector, P/E, P/BV, dividend
  yield, ROE, market cap (`10T`, `500B`), 20-day traded value and active signals, then sort on the server by any
  metric. Missing Yahoo values show as a dash, data older than the stale window is flagged, and a coverage card shows
  how many tickers have each metric. Filters, sort and page live in the URL under the API's own parameter names.

### Confluence (`/confluence`)

- Tickers in the order of `GET /signals/confluence` (agreement count, then freshness; no score, the ranking is not
  validated), with the five components (edge, agreement, freshness, liquidity,
  fundamentals), the 20-day median traded value and each live signal with its edge status, age and edge window
- Labelled as a ranking aid, not a trade recommendation; says plainly when no strategy has proven edge yet, so edge
  scores 0, and shows missing inputs and low-sample rows
- Direction, index, minimum 20-day median traded value, experimental signals and page live in the URL under the API's
  own parameter names; no orders and no broker connection

### Detector versions (`/detectors/compare`)

- Two versions of one detector side by side from `GET /signals/compare`, one card per horizon (+5, +10, +20, +60
  trading days): resolved signals, win rate, expectancy and excess over a random entry with their 95% CIs,
  invalidation rate, average best and worst move, edge status and the B − A difference
- Calls a winner only when both sides have at least 30 resolved signals and the bootstrap CIs of the excess do not
  overlap; low samples are flagged and muted
- Detector, versions and scope (all markets or one index) live in the URL (`?detector=&a=&b=&index=`); a detector with
  one version says there is nothing to compare

### Live leaderboard (`/detectors/live`)

- Every detector's live track record from `GET /lab/shadow`: only signals the daily scan stored within 5 days of their
  date count, entered at the open of the first bar after they were seen (T+1 open)
- Per detector: live trades in the rolling window (open ones, and signals that resolved before entry, too), live
  expectancy next to the graded expectancy of the same trades, the lag cost between them, the home index return over
  the same holding periods and the excess over it, win rate, detection lag, and a shadow paper portfolio
  (return, max drawdown, equity sparkline)
- Detection lag (#304): the share of live signals already resolved before the live entry
  (`resolved_before_entry / live_signals`) and the average bars from the signal to the entry (`avg_lag_bars`); a
  detector with at least 10 live signals and half or more gone before entry is flagged "Mostly too late" in its row and
  in a note above the table
- Status badges in neutral wording: below zero (live), above zero (live), low sample (under 30 trades by default), no
  live data. They give the sign of the mean, not a significance test: paper, in-sample results and not a validated
  edge; detectors below zero are also listed in a note above the table
- Scope (all markets or one index) and the window (30, 90, 180 or 365 days) live in the URL (`?index=&window=`).
  Paper only: no orders and no broker connection

### Watchlists (`/watchlists`)

- Named lists of tickers (`GET/POST /watchlists`, `GET/PATCH/DELETE /watchlists/{id}`, `POST/DELETE /watchlists/{id}/items`)
- Each row: last price and change, 20-day liquidity, open signals (linked to the chart) and the +20d track record
- The selected list is in the URL (`?list=<id>`); `NEXT_PUBLIC_WATCHLIST_WRITES=disabled` makes the page read-only

### Trade journal (`/journal`)

- Manual bookkeeping of trades placed with your broker: StockHub has no broker connection and places no orders
- Log, close, edit and delete trades; P&L, R multiple and holding days per trade, with the backend's formulas
- Summary (win rate, average R, average net return, signal agreement) and a breakdown by detector
- "Log as paper trade" on a pinned signal in a ticker's signal history, or on an expanded screener row, opens a paper-trade form: symbol, side, invalidation stop, target, linked signal, and a thesis with the detector, signal date and horizon. The entry is the next open after the signal (blank until that bar is stored). Paper only: nothing goes to a broker and no order is placed
- `NEXT_PUBLIC_JOURNAL_WRITES=disabled` (build time) hides the write actions and keeps the journal read-only

### Strategy lab (`/lab`)

- Combine up to 8 detector rules (detector, sub-types, direction) and replay their past signals as a capped portfolio (`POST /lab/audit`, read-only)
- Universe (JCI by default), dates, horizon, exit (invalidation or horizon), max positions, one per ticker, liquidity tiers and the seed of the same-day tie-break
- Results: total return next to the index buy and hold over the same dates and the excess over it (labelled "vs long index" when a rule can short), CAGR, realised drawdown (understates intra-trade), realised equity curve with the index line, per-rule stats (including signals skipped for full slots) with each rule's edge status from the signal stats, monthly returns and the latest trades; a note when short losses were capped at the slot
- Dev/test split toggle (#289): also runs signals up to 2023-12-31 ("dev (in-sample)") and from 2024-01-01 ("test (held out)") as separate portfolios, shown side by side with total return, index buy and hold, excess, win rate and trades; a half the dates leave out says so
- Every result says "Historical, in-sample, not validated" and that entries are at the signal-day close; a note appears when over 20% of signals were skipped for full slots
- Defaults (#303): a fresh Lab is a long-only IDX audit (the first detector with bullish signals, "Bullish only", JCI universe); the note by the Rules heading follows the direction setting ("a signal from any rule is a buy", "... is a short sale", or both), and Lab and Versions statistics share one number format, en (`20,556` / `44.9%`)

## Technical Indicators

Pre-calculated during sync:

- **Moving Averages**: SMA and EMA (5, 10, 15, 20, 50, 100, 200)
- **MACD**: Standard (12, 26, 9)
- **RSI**: Standard (14)
- **VWAP**: Daily

### Adding New Indicators

1. Add a new indicator implementation in `backend/indicators/`.
2. Extend `BaseIndicator`.
3. Register with `@register_indicator`.

```python
@register_indicator
class MyIndicator(BaseIndicator):
    name = "my_indicator"
    required_columns = ["close"]

    def get_required_history_days(self) -> int:
        return 30

    def calculate(self, df: pd.DataFrame) -> List[IndicatorResult]:
        ...
```

## Environment Variables

Environment files can be generated by `start.sh` or created manually.

**Backend (`backend/.env`)**

```env
# PostgreSQL 18 (required). Use the password from your gitignored .env.
DATABASE_URL=postgresql+psycopg://stockhub:<password>@localhost:5432/stockhub

CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
ACTIVE_EXCHANGES=IDX
```

**Frontend (`frontend/.env.local`)**

```env
NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
```

## Database Schema

Tables, columns, constraints and the SQL schema live only in [DB_DESIGN.md](./DB_DESIGN.md); CI checks that it matches the SQLAlchemy models.

## Extending to Other Markets

To add another index/exchange:

1. Implement a ticker-list fetcher in `backend/app/tools/ticker_list_fetchers/`.
2. Register it in `backend/app/tools/ticker_list_fetchers/factory.py`.
3. Create/update index metadata with the proper `yfinance_suffix`.
4. Run `/api/v1/sync/discover/{index_code}` and `/api/v1/sync/start`.

## License

MIT
