# StockHub API Contract (v1.36.1)

> **Source of Truth** - This document defines the API contract. Backend must implement these endpoints. Frontend must consume these endpoints.

**Base URL**: `http://localhost:8000/api/v1`

---

## Endpoints Overview

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/stats` | GET | Platform statistics for the hero section |
| `/screener` | GET | Generic stock screener (preset or custom filters) |
| `/indexes` | GET | List all indexes with optional filtering |
| `/indexes` | POST | Create a new index |
| `/indexes/{index_id}` | GET | Get a single index by ID |
| `/indexes/{index_id}` | PATCH | Update an index (partial update) |
| `/indexes/{index_id}` | DELETE | Delete an index (soft or hard delete) |
| `/tickers` | GET | List tickers with pagination, filters, and sorting |
| `/tickers/{symbol}` | GET | Ticker profile and latest key metrics |
| `/tickers/{symbol}/chart` | GET | Unified price + indicator historical data |
| `/tickers/{symbol}/actions` | GET | Stored dividends and splits, with a split-scale check (#192) |
| `/prices/{symbol}` | GET | Raw historical OHLCV data |
| `/prices/{symbol}/latest` | GET | Latest OHLCV snapshot |
| `/indicators/{ticker_symbol}` | GET | Indicator time series for a ticker |
| `/indicators/{ticker_symbol}/latest` | GET | Latest indicator set for a ticker |
| `/indicators/available-types` | GET | Available indicator metadata and defaults |
| `/charts/{ticker_symbol}/divergences` | GET | Divergence events for ticker overlays |
| `/screener/divergences` | GET | Market-level divergence screener |
| `/charts/{ticker_symbol}/triangles` | GET | Triangle events for ticker overlays |
| `/screener/triangles` | GET | Market-level triangle screener |
| `/detectors` | GET | Registered signal detectors, maturity labels, and measured track records |
| `/tickers/{symbol}/signals/history` | GET | Persisted historical signals, graded outcomes, and audit summaries for one ticker |
| `/signals/summary` | GET | Market-wide audit statistics for a detector and optional bucket filters |
| `/signals/compare` | GET | Two versions of one detector side by side, per horizon (#188) |
| `/signals/confluence` | GET | Per-ticker ranking over live pending signals by agreement count (ranking not validated) |
| `/signals/{event_id}/similar` | GET | Bucket audit statistics and recent similar historical signals for one event |
| `/watchlists` | GET | List watchlists with item counts |
| `/watchlists` | POST | Create a named watchlist |
| `/watchlists/{watchlist_id}` | GET | Watchlist rows: last close, change, liquidity, open signals, per-ticker track record |
| `/watchlists/{watchlist_id}` | PATCH | Rename a watchlist |
| `/watchlists/{watchlist_id}` | DELETE | Delete a watchlist and its items |
| `/watchlists/{watchlist_id}/items` | POST | Add a ticker to a watchlist |
| `/watchlists/{watchlist_id}/items/{symbol}` | DELETE | Remove a ticker from a watchlist |
| `/screener/fundamentals` | GET | Fundamentals screener: P/E, P/BV, dividend yield, ROE, market cap with liquidity and signal filters |
| `/screener/fundamentals/coverage` | GET | Per-field fundamentals coverage for active tickers |
| `/journal/trades` | GET | List journal trades with P&L, R and linked signal outcome |
| `/journal/trades` | POST | Log a trade |
| `/journal/trades/{trade_id}` | GET | One journal trade |
| `/journal/trades/{trade_id}` | PATCH | Edit, close or reopen a trade |
| `/journal/trades/{trade_id}` | DELETE | Delete a journal trade |
| `/journal/summary` | GET | Win rate, average R and signal agreement over closed trades |
| `/alerts/signals` | GET | New signal events for agents (bearer API key, scope `signals:read`) |
| `/sync/start` | POST | Trigger a background sync job |
| `/sync/progress` | GET | Poll sync progress |
| `/sync/stop` | POST | Stop active sync job |
| `/sync/migrate-macd` | POST | Migrate/backfill MACD mode datasets |
| `/sync/init-index` | POST | Create an index record for sync workflows |
| `/sync/discover/{index_code}` | POST | Discover/sync index constituents only |
| `/sync/status/{symbol}` | GET | Get per-ticker sync status |
| `/health/data` | GET | Data-health checks: stale bars, missing sessions, zero/null OHLC, history rewrites, missed syncs |
| `/market/regime` | GET | Daily market regime of an index (crisis, bear, bull_volatile, bull, neutral) |
| `/lab/audit` | POST | Strategy lab: audit stored signals of several detector rules as one portfolio (#153) |
| `/lab/shadow` | GET | Live detector leaderboard: rolling live expectancy and shadow paper portfolios (#154) |
| `/calendar/events` | GET | Earnings dates of a ticker and FOMC, BoJ and BI meeting dates (#282) |

Non-prefixed utility endpoints:
- `GET /health`
- `GET /`

---

## 1. Platform Statistics

### GET /stats

Returns aggregate data for the landing page hero section.

**Response:**
```json
{
  "version": "1.27.0",
  "total_tickers": 850,
  "total_indexes": 2,
  "last_global_sync": "2026-04-01T10:30:00+00:00",
  "indexes": [
    {
      "code": "JCI",
      "name": "Jakarta Composite Index",
      "yfinance_suffix": ".JK",
      "exchange": "IDX",
      "currency": "IDR",
      "timezone": "Asia/Jakarta",
      "asset_class": "equity",
      "ticker_count": 850,
      "last_sync": "2026-04-01T10:30:00+00:00"
    }
  ]
}
```

---

## 2. Screener

### GET /screener

Screens stocks using a preset or ad hoc filters.

**Query Parameters:**
| Name | Type | Default | Description |
|------|------|---------|-------------|
| preset | string | null | Preset name (`bullish_divergence`) |
| min_price | float | null | Minimum latest close |
| max_price | float | null | Maximum latest close |
| min_volume | int | null | Minimum latest volume |
| sector | string | null | Sector name contains filter |
| min_pe | float | null | Minimum P/E ratio |
| max_pe | float | null | Maximum P/E ratio |
| min_market_cap | float | null | Minimum market cap |
| max_market_cap | float | null | Maximum market cap |
| limit | int | 50 | Max rows (1-500) |

**Response (preset mode):**
```json
{
  "preset": "bullish_divergence",
  "results": []
}
```

**Response (custom filter mode):**
```json
{
  "total": 132,
  "results": [
    {
      "symbol": "BBCA",
      "name": "Bank Central Asia Tbk",
      "sector": "Financials",
      "latest_close": 9100,
      "latest_volume": 15234000
    }
  ]
}
```

---

## 3. Index Management

### GET /indexes

Lists indexes with optional active filter.

**Query Parameters:**
| Name | Type | Default | Description |
|------|------|---------|-------------|
| is_active | boolean | null | Filter by active state |

**Response:**
```json
{
  "total": 2,
  "data": [
    {
      "id": 1,
      "code": "JCI",
      "name": "Jakarta Composite Index",
      "yfinance_suffix": ".JK",
      "ticker_count": 850,
      "is_active": true,
      "last_synced_at": "2026-04-06T10:30:00+00:00",
      "created_at": "2026-01-01T00:00:00+00:00"
    }
  ]
}
```

### GET /indexes/{index_id}

Gets one index by numeric ID.

**Error (404):**
```json
{ "detail": "Index with id 999 not found" }
```

### POST /indexes

Creates a new index.

**Request Body:**
```json
{
  "code": "LQ45",
  "name": "LQ45 Index",
  "yfinance_suffix": ".JK",
  "exchange": "IDX",
  "asset_class": "equity"
}
```

`exchange` (default `IDX`) is one of `IDX`, `NYSE`, `NASDAQ`, `NYSEARCA`, `BATS`, `AMEX`, `US`, `SGX`, `KLSE`, `HKEX`, `TSE` (case-insensitive) and cannot be changed later. `currency` and `timezone` are optional and default from the exchange. `asset_class` (default `equity`) is one of `equity`, `etf`, `index`, `fx`, `crypto`, `rate`, `commodity`. Unknown values return `422`. Tickers the sync adds to the index inherit these four fields.

**Error (400 duplicate):**
```json
{ "detail": "Index with code 'LQ45' already exists" }
```

### PATCH /indexes/{index_id}

Partially updates index fields.

**Request Body Fields:**
- `code?: string`
- `name?: string`
- `yfinance_suffix?: string`
- `is_active?: boolean`
- `asset_class?: string`, `currency?: string` (3 letters), `timezone?: string` (#140; `exchange` is fixed at creation)

### DELETE /indexes/{index_id}

Deletes index.

**Query Parameters:**
| Name | Type | Default | Description |
|------|------|---------|-------------|
| hard_delete | boolean | false | Permanent delete (cascade) if true |

**Response (soft):**
```json
{
  "deleted": true,
  "hard_delete": false,
  "id": 1,
  "code": "JCI",
  "is_active": false,
  "message": "Index 'JCI' deactivated (soft delete). Use hard_delete=true to permanently remove."
}
```

**Response (hard):**
```json
{
  "deleted": true,
  "hard_delete": true,
  "id": 1,
  "code": "JCI",
  "message": "Index 'JCI' permanently deleted along with 850 associated tickers"
}
```

---

## 4. Ticker Endpoints

### GET /tickers

Lists tickers with filtering, sorting, and pagination.

**Query Parameters:**
| Name | Type | Default | Description |
|------|------|---------|-------------|
| offset | int | 0 | Number of rows to skip (canonical) |
| skip | int | null | Alias for `offset` |
| limit | int | 50 | Max rows (1-500) |
| search | string | null | Match symbol or name |
| index | string | null | Index code filter |
| sector | string | null | Sector contains filter |
| exchange | string | null | Exchange code(s), comma-separated, case-insensitive (e.g. `IDX,NASDAQ`); unknown code -> `400` (v1.9.0) |
| asset_class | string | null | Asset class(es), comma-separated (e.g. `equity,etf`); unknown value -> `400` (v1.9.0) |
| sort_by | string | `symbol` | `symbol` or `name` |
| sort_order | string | `asc` | `asc` or `desc` |

**Response:**
```json
{
  "total": 850,
  "data": [
    {
      "symbol": "BBCA",
      "name": "Bank Central Asia Tbk",
      "sector": "Financials",
      "industry": "Banks",
      "index": "JCI",
      "exchange": "IDX",
      "currency": "IDR",
      "asset_class": "equity",
      "timezone": "Asia/Jakarta",
      "canonical_id": "IDX:BBCA"
    }
  ]
}
```

`index` filters by membership (`index_tickers`, #140), so a ticker listed in several indexes shows up under each. The `index` field in each row is the ticker's home index.

### GET /tickers/{symbol}

Returns ticker profile and latest key metrics (if available).

**Response:**
```json
{
  "symbol": "BBCA",
  "name": "Bank Central Asia Tbk",
  "sector": "Financials",
  "industry": "Banks",
  "index": "JCI",
  "exchange": "IDX",
  "currency": "IDR",
  "asset_class": "equity",
  "timezone": "Asia/Jakarta",
  "canonical_id": "IDX:BBCA",
  "key_metrics": {
    "market_cap": 950000000000000,
    "pe_ratio": 25.5,
    "pbv": 4.2,
    "dividend_yield": 1.2,
    "eps": 356.0,
    "roe": 16.8,
    "observation_date": "2026-04-01"
  }
}
```

Notes:
- Ticker references (#140): every `{symbol}` / `{ticker_symbol}` path parameter in this API, and `symbol` in watchlist bodies, accepts the canonical `EXCHANGE:SYMBOL` (e.g. `IDX:BBCA`, `NASDAQ:AAPL`, case-insensitive) or a bare `SYMBOL`. A bare symbol listed on more than one exchange resolves to the active listing first, then the order of the `ACTIVE_EXCHANGES` setting, then the oldest row; clients that can meet such symbols should send `canonical_id`.
- `name`, `sector` and `industry` come from Yahoo Finance's quote summary, filled by the sync worker (`name` is Yahoo's long name, e.g. `PT Bank Central Asia Tbk`; `sector`/`industry` use Yahoo's classification, e.g. `Financial Services` / `Banks - Regional`, not IDX-IC). They stay `null` until a sync has run for the ticker; a later empty answer never clears them.
- `key_metrics` is the latest `key_metrics` row (one per ticker per sync day, `observation_date` in Asia/Jakarta). Units: `market_cap` in the quote currency (IDR), `pe_ratio` trailing, `pbv` and `eps` (trailing) as plain numbers, `dividend_yield` and `roe` in percent. Any field can be `null`; `key_metrics` is `null` when no row exists.

**Error (404):**
```json
{ "detail": "Ticker not found" }
```

### GET /tickers/{symbol}/actions

Stored corporate actions of a ticker (#192), oldest first, from `python -m app.actions sync` (Yahoo). This is the source for the chart Overlays layer (ex-dividend markers, #149).

```json
{
  "symbol": "BBCA",
  "currency": "IDR",
  "source": "yahoo",
  "actions": [
    {"ex_date": "2021-10-13", "action_type": "split", "value": 5.0, "history": "consistent"},
    {"ex_date": "2026-06-17", "action_type": "dividend", "value": 20.0, "history": null}
  ]
}
```

- `value`: the dividend per share in `currency`, or the split ratio as new shares per old share (5.0 = 1:5; 0.1 = 10:1 reverse).
- `history` applies to splits inside the stored price history; it is `null` for dividends and for splits outside it. `consistent` means the stored closes on each side of the ex-date are on one scale. The compared closes are the last traded bar before the ex-date and the first traded bar on or after it; zero-volume bars (suspension filler, or a placeholder bar on the ex-date) are skipped. `unadjusted` means the stored closes jump by about the split ratio, either between those two bars or between two neighbouring traded bars among the last 20 before the ex-date (#372: a sync after the split rewrites only its last few days, so the jump can sit before the ex-date; searched for ratios of 1.5x or more either way): the older bars were stored before Yahoo rescaled them, and signals graded across that jump are wrong until the ticker is re-synced (see AGENTS.md, regrade path). `unknown` means the ratio is too small (under 1.25x either way) to tell from a normal session.
- Prices stay Yahoo's adjusted series (splits and dividends). Yahoo has no as-traded series to store: its unadjusted `Close` is split-adjusted too. A raw series can be derived from the adjusted closes and these actions. Rights issues are a gap.

**Errors:** `404` unknown ticker.

### GET /tickers/{symbol}/chart

Returns unified chart data (prices + indicators by date).

**Query Parameters:**
| Name | Type | Default | Description |
|------|------|---------|-------------|
| range | string | `ALL` | `1M`, `3M`, `6M`, `1Y`, `5Y`, `ALL` |
| ma_periods | string | `10,15,20,50,100,200` | CSV periods parsed as integers |
| macd_ma_type | string | `sma` | MACD mode: `sma` or `ema` |

**Response:**
```json
{
  "symbol": "BBCA",
  "range": "ALL",
  "macd_ma_type": "sma",
  "data": [
    {
      "date": "2026-04-01",
      "price": {
        "open": 9050,
        "high": 9125,
        "low": 9000,
        "close": 9100,
        "volume": 15234000
      },
      "indicators": {
        "ma_20": 9025.5,
        "rsi_14": 58.42,
        "macd_modes": {
          "sma": {
            "value": 45.3,
            "signal": 42.1,
            "histogram": 3.2,
            "ma_type": "sma"
          },
          "ema": {
            "value": 44.8,
            "signal": 41.7,
            "histogram": 3.1,
            "ma_type": "ema"
          }
        },
        "macd": {
          "value": 45.3,
          "signal": 42.1,
          "histogram": 3.2,
          "ma_type": "sma"
        }
      }
    }
  ]
}
```

Notes:
- Unknown `range` values currently fall back to `ALL` behavior.
- Unknown `macd_ma_type` returns `400` with `detail`.
- Legacy `macd` rows are treated as EMA during fallback selection.
- `indicators.macd_modes` contains available SMA/EMA MACD payloads for client-side toggles.
- Missing chart data returns 404 with `detail`.

---

## 5. Price Endpoints

### GET /prices/{symbol}

Returns raw OHLCV history for a ticker.

**Query Parameters:**
| Name | Type | Default | Description |
|------|------|---------|-------------|
| start_date | date | null | Inclusive start date (`YYYY-MM-DD`) |
| end_date | date | null | Inclusive end date (`YYYY-MM-DD`) |

**Response:**
```json
{
  "ticker": {
    "symbol": "BBCA",
    "name": "Bank Central Asia Tbk"
  },
  "data": [
    {
      "date": "2026-04-01",
      "open": 9050,
      "high": 9125,
      "low": 9000,
      "close": 9100,
      "volume": 15234000,
      "adj_close": 9100
    }
  ],
  "count": 1
}
```

### GET /prices/{symbol}/latest

Returns most recent OHLCV row.

**Response:**
```json
{
  "ticker": {
    "symbol": "BBCA",
    "name": "Bank Central Asia Tbk"
  },
  "data": {
    "date": "2026-04-01",
    "open": 9050,
    "high": 9125,
    "low": 9000,
    "close": 9100,
    "volume": 15234000,
    "adj_close": 9100
  }
}
```

- `close` is always a number. `open`, `high`, `low` and `volume` can be `null` when the source row has no value for them (#85); clients must not assume a full OHLCV bar.

Possible errors:
- `404`: `Ticker {symbol} not found`
- `404`: `No price data available`

---

## 6. Indicator Endpoints

### GET /indicators/{ticker_symbol}

Returns indicator history for one ticker.

**Query Parameters:**
| Name | Type | Default | Description |
|------|------|---------|-------------|
| indicator_type | string | null | `sma`, `ema`, `macd`, `macd_sma`, `macd_ema`, `rsi`, `vwap` |
| window_period | int | null | Period filter (e.g., 14, 20) |
| limit | int | 100 | Max rows (<=500) |

**Response:**
```json
{
  "ticker": "BBCA",
  "indicators": [
    {
      "date": "2026-04-01",
      "indicator_type": "rsi",
      "window_period": 14,
      "value": 58.42,
      "extra_data": null
    }
  ]
}
```

### GET /indicators/{ticker_symbol}/latest

Returns all indicator rows for the latest available indicator date.

**Response (no indicator rows yet):**
```json
{
  "ticker": "BBCA",
  "date": null,
  "indicators": []
}
```

### GET /indicators/available-types

Returns static supported indicator metadata.

**Response:**
```json
{
  "indicator_types": [
    {
      "type": "sma",
      "name": "Simple Moving Average",
      "default_periods": [5, 10, 15, 20, 50, 100, 200]
    },
    {
      "type": "macd",
      "name": "MACD (Moving Average Convergence Divergence)",
      "default_periods": [9],
      "params": {"fast": 12, "slow": 26},
      "modes": ["sma", "ema"],
      "default_mode": "sma",
      "storage_types": ["macd_sma", "macd_ema"]
    }
  ]
}
```

Legacy behavior note:
- Indicator endpoints currently return `{ "error": "Ticker not found" }` for unknown symbols.

---

## 7. Divergence Endpoints

### GET /charts/{ticker_symbol}/divergences

Returns divergence events for chart overlays for a single ticker.

**Query Parameters:**
| Name | Type | Default | Description |
|------|------|---------|-------------|
| pivot_left_window | int | 5 | Left bars required for pivot (1-20) |
| confirmed_right_min | int | 2 | Confirmed min right bars (0-10) |
| confirmed_right_max | int | 4 | Confirmed max right bars (0-10) |
| aggressive_right_min | int | 0 | Aggressive min right bars (0-10) |
| aggressive_right_max | int | 1 | Aggressive max right bars (0-10) |
| include_invalidated | bool | false | Include invalidated aggressive/emerging events |

**Parameter Constraints:**
- `confirmed_right_min <= confirmed_right_max`
- `aggressive_right_min <= aggressive_right_max`
- `confirmed_right_min > aggressive_right_max` (no overlap)
- `confirmed_right_max < pivot_left_window` (keeps the confirmed bucket reachable below the historical threshold)

**Detection Notes:**
- `p1` and `p2` are emitted only when RSI(14) at those anchors forms swing lows using `pivot_left_window` and the available right-window confirmation.
- For aggressive events, right-window confirmation for RSI swing-low validation follows `aggressive_right_min/aggressive_right_max`; for confirmed events it follows `confirmed_right_min/confirmed_right_max`.
- RSI line-of-sight is enforced between `p1` and `p2`: intermediate RSI values must not dip below the straight line connecting RSI(`p1`) to RSI(`p2`) (tolerance = 0.25).
- **Three strategy tiers:**
  - `BULLISH_CONFIRMED`: strict RSI swing lows for both p1 and p2, full right-window confirmation.
  - `BULLISH_AGGRESSIVE`: fresh pivots (0-1 right bars), both anchors are strict RSI swing lows.
  - `BULLISH_EMERGING`: relaxed p1 rule (allows one RSI bar in left window to be slightly lower), detects forming divergences earlier.
- **Timestamps (no look-ahead):** `trough_timestamp` is the `p2` bar, while `confirmation_timestamp` and `signal_timestamp` are stamped at the confirming bar (`p2 + confirmation_degree`) so signals are never dated before the bars needed to confirm them.
- All three strategy types (confirmed, aggressive, emerging) are invalidated when the signal bar itself closes below the level (`close < invalidation_level`) or any later candle prints `low < invalidation_level`.
- For confirmed events, the invalidation level is `p1.low` (the first low; product decision 2026-12-08, #72). For aggressive and emerging events, it is `p2.close`.
- `/screener/divergences` and `/charts/{ticker_symbol}/divergences` exclude invalidated events by default; set `include_invalidated=true` for audit mode.

**Response:**
```json
{
  "symbol": "BBCA",
  "include_invalidated": false,
  "events": [
    {
      "strategy_type": "BULLISH_CONFIRMED",
      "type": "regular",
      "logic_type": "regular",
      "line_style": "dashed",
      "color_hex": "#22C55E",
      "grade": "oversold",
      "confirmation_degree": 3,
      "p1": {
        "timestamp": 1775166000,
        "low": 8800,
        "rsi_14": 28.5
      },
      "p2": {
        "timestamp": 1775433600,
        "low": 8650,
        "rsi_14": 35.2
      },
      "trough_timestamp": 1775433600,
      "confirmation_timestamp": 1775692800,
      "signal_timestamp": 1775692800,
      "invalidation_level": null,
      "is_invalidated": false,
      "action": "Confirmed divergence setup"
    },
    {
      "strategy_type": "BULLISH_EMERGING",
      "type": "regular",
      "logic_type": "regular",
      "line_style": "dotted",
      "color_hex": "#9333EA",
      "grade": "neutral",
      "confirmation_degree": 1,
      "p1": {
        "timestamp": 1775166000,
        "low": 8800,
        "rsi_14": 28.8
      },
      "p2": {
        "timestamp": 1775433600,
        "low": 8650,
        "rsi_14": 35.2
      },
      "trough_timestamp": 1775433600,
      "confirmation_timestamp": 1775520000,
      "signal_timestamp": 1775520000,
      "invalidation_level": 8650,
      "is_invalidated": false,
      "action": "Emerging divergence - RSI anchor forming."
    }
  ]
}
```

### GET /screener/divergences

Returns recent divergence signals across market.

**Query Parameters:**
| Name | Type | Default | Description |
|------|------|---------|-------------|
| days | int | 7 | Lookback window in days (1-30) |
| include_invalidated | bool | false | Include invalidated aggressive events (audit mode) |
| limit | int | 500 | Max rows (1-5000) |
| pivot_left_window | int | 5 | Left bars required for pivot (1-20) |
| confirmed_right_min | int | 2 | Confirmed min right bars (0-10) |
| confirmed_right_max | int | 4 | Confirmed max right bars (0-10) |
| aggressive_right_min | int | 0 | Aggressive min right bars (0-10) |
| aggressive_right_max | int | 1 | Aggressive max right bars (0-10) |
| min_traded_value | float | null | Optional minimum 20-day median daily traded value (`close * volume`, >= 0) |
| exchange | string | null | Exchange code(s), comma-separated, case-insensitive (e.g. `IDX,NASDAQ`); unknown code -> `400` (v1.13.0) |
| asset_class | string | null | Asset class(es), comma-separated, case-insensitive (e.g. `equity,etf`); unknown value -> `400` (v1.13.0) |

**Response:**
```json
{
  "lookback_days": 7,
  "include_invalidated": false,
  "min_traded_value": null,
  "count": 1,
  "results": [
    {
      "symbol": "BBCA",
      "name": "Bank Central Asia Tbk",
      "avg_traded_value_20d": 512000000000.0,
      "edge_status": "no_edge",
      "expectancy_pct": -0.42,
      "is_invalidated": false,
      "strategy_type": "BULLISH_AGGRESSIVE",
      "type": "regular",
      "logic_type": "regular",
      "line_style": "dotted",
      "color_hex": "#FFBF00",
      "grade": "neutral",
      "confirmation_degree": 1,
      "p1": {
        "timestamp": 1775166000,
        "low": 8800,
        "rsi_14": 28.5
      },
      "p2": {
        "timestamp": 1775433600,
        "low": 8650,
        "rsi_14": 35.2
      },
      "trough_timestamp": 1775433600,
      "confirmation_timestamp": 1775520000,
      "signal_timestamp": 1775520000,
      "invalidation_level": 8650,
      "action": "Potential Bottom - Monitor for Open Entry."
    }
  ]
}
```

`exchange`, `currency`, `asset_class` (v1.13.0, #148): the listing's market on every row; `symbol` alone can repeat across exchanges, and prices are in `currency`.

`edge_status` (v1.8.0, #186): the edge gate of the row's `strategy_type` for the current divergence version at 20 bars, from the ticker's home index scope only, `unproven` when it has no row (v1.27.3, #318; see section 12). Rows are never filtered by the backend.

`expectancy_pct` (v1.28.0, #324): net expectancy (%) of the same 20-bar home-scope stats row that sets `edge_status`, so the badge and its number always share one scope. `null` when there is no home-scope row. It is present even when `edge_status` is `unproven` because of `low_sample`.

---

## 8. Triangle Endpoints

### GET /charts/{ticker_symbol}/triangles

Returns triangle events for chart overlays for a single ticker.

**Query Parameters:**
| Name | Type | Default | Description |
|------|------|---------|-------------|
| lookback_bars | int | 60 | Historical bars used for detection (30-180) |
| pivot_left_window | int | 3 | Pivot-left bars (1-10) |
| pivot_right_window | int | 1 | Pivot-right bars (0-10) |
| breakout_relaxed | bool | false | If true, uses lower breakout buffer for higher breakout sensitivity |
| include_potential | bool | true | Include potential-state events |
| include_breakouts | bool | true | Include breakout-state events |
| triangle_types | string(csv) | `symmetrical,ascending,descending` | Triangle type filter |
| direction | string | `all` | `all`, `bullish`, `bearish` |
| min_confidence | int | 0 | Confidence cutoff (0-100) |

**Response:**
```json
{
  "symbol": "BBCA",
  "events": [
    {
      "triangle_type": "symmetrical",
      "state": "breakout",
      "breakout_direction": "bullish",
      "line_style": "solid",
      "color_hex": "#22C55E",
      "confidence_level": "high",
      "confidence_score": 82,
      "upper_touch_count": 3,
      "lower_touch_count": 2,
      "total_touch_count": 5,
      "breakout_close_count": 2,
      "volume_ratio": 1.74,
      "upper_line": {
        "start_timestamp": 1772409600,
        "start_price": 9050,
        "end_timestamp": 1775001600,
        "end_price": 8920
      },
      "lower_line": {
        "start_timestamp": 1772409600,
        "start_price": 8500,
        "end_timestamp": 1775001600,
        "end_price": 8850
      },
      "formation_start_timestamp": 1772409600,
      "apex_timestamp": 1776124800,
      "signal_timestamp": 1775251200,
      "invalidation_level": 8850,
      "action": "Bullish triangle breakout confirmed (2 closes)."
    }
  ]
}
```

Possible errors:
- `404`: `Ticker not found`
- `400`: Invalid query parameter values

### GET /screener/triangles

Returns recent triangle signals across market.

**Query Parameters:**
| Name | Type | Default | Description |
|------|------|---------|-------------|
| days | int | 7 | Lookback window in days (1-30) |
| limit | int | 500 | Max rows (1-5000) |
| index_code | string | null | Optional index scope |
| state | string | `all` | `all`, `potential`, `breakout` |
| direction | string | `all` | `all`, `bullish`, `bearish` |
| triangle_types | string(csv) | `symmetrical,ascending,descending` | Triangle type filter |
| min_confidence | int | 0 | Confidence cutoff (0-100) |
| lookback_bars | int | 60 | Historical bars used for detection (30-180) |
| pivot_left_window | int | 3 | Pivot-left bars (1-10) |
| pivot_right_window | int | 1 | Pivot-right bars (0-10) |
| breakout_relaxed | bool | false | If true, uses lower breakout buffer for higher breakout sensitivity |
| min_traded_value | float | null | Optional minimum 20-day median daily traded value (`close * volume`, >= 0) |
| exchange | string | null | Exchange code(s), comma-separated, case-insensitive (e.g. `IDX,NASDAQ`); unknown code -> `400` (v1.13.0) |
| asset_class | string | null | Asset class(es), comma-separated, case-insensitive (e.g. `equity,etf`); unknown value -> `400` (v1.13.0) |

**Response:**
```json
{
  "lookback_days": 7,
  "min_traded_value": null,
  "count": 2,
  "results": [
    {
      "symbol": "BBCA",
      "name": "Bank Central Asia Tbk",
      "avg_traded_value_20d": 512000000000.0,
      "edge_status": "unproven",
      "expectancy_pct": 0.35,
      "triangle_type": "symmetrical",
      "state": "breakout",
      "breakout_direction": "bullish",
      "line_style": "solid",
      "color_hex": "#22C55E",
      "confidence_level": "high",
      "confidence_score": 82,
      "upper_touch_count": 3,
      "lower_touch_count": 2,
      "total_touch_count": 5,
      "breakout_close_count": 2,
      "volume_ratio": 1.74,
      "upper_line": {
        "start_timestamp": 1772409600,
        "start_price": 9050,
        "end_timestamp": 1775001600,
        "end_price": 8920
      },
      "lower_line": {
        "start_timestamp": 1772409600,
        "start_price": 8500,
        "end_timestamp": 1775001600,
        "end_price": 8850
      },
      "formation_start_timestamp": 1772409600,
      "apex_timestamp": 1776124800,
      "signal_timestamp": 1775251200,
      "invalidation_level": 8850,
      "action": "Bullish triangle breakout confirmed (2 closes)."
    }
  ]
}
```

Detection notes:
- Supports `symmetrical`, `ascending`, and `descending` triangle classification.
- Event states: `potential` and `breakout`.
- Breakout confidence progression uses consecutive closes beyond breakout boundary:
  - 1 close: early breakout (medium baseline).
  - 2+ closes: confirmed breakout (high baseline).
- Volume acts only as a confidence bonus (`volume_ratio`), never as a hard breakout gate.
- Screener sorting: newest `signal_timestamp` first, then breakout before potential, then higher confidence first.
- `exchange`, `currency`, `asset_class` (v1.13.0, #148): the listing's market on every row; prices are in `currency`.
- `edge_status` (v1.8.0, #186): breakout rows take the edge gate of `BREAKOUT_BULLISH` / `BREAKOUT_BEARISH` for the current triangle version at 20 bars, from the ticker's home index scope only, `unproven` when it has no row (v1.27.3, #318; see section 12); `potential` rows are not graded signals and are always `unproven`. Rows are never filtered by the backend.
- `expectancy_pct` (v1.28.0, #324): net expectancy (%) of the same 20-bar home-scope stats row that sets `edge_status`; `null` without a home-scope row and on `potential` rows.

Possible errors:
- `404`: `Index not found` when `index_code` is unknown/inactive
- `400`: Invalid query parameter values

---

## 9. Sync Operations

### POST /sync/start

Creates a sync job for one index and starts the sync worker (`python -m app.sync run --sync-id <id>`) as a separate process. The sync never runs inside the API process.

**Query Parameters:**
| Name | Type | Required | Description |
|------|------|----------|-------------|
| index_code | string | Yes | Index code to sync |
| start_date | string | No | Optional `YYYY-MM-DD` |

**Response:**
```json
{
  "sync_id": "sync_20260410_103000_1a2b3c4d",
  "index_code": "JCI",
  "status": "in_progress",
  "message": "Sync started for JCI"
}
```

Errors:
| Status | When |
|--------|------|
| 400 | `start_date` is not `YYYY-MM-DD` (`{"detail": "start_date must be YYYY-MM-DD"}`) |
| 404 | Unknown `index_code` |
| 409 | A sync for this index is already active (checked after stale jobs are cleaned up) |
| 500 | The worker process could not be started (`{"detail": "Could not start sync worker"}`); the job is marked `failed` |

Notes:
- `sync_id` format: `sync_<UTC YYYYMMDD_HHMMSS>_<8 hex chars>`, unique per job.
- API returns `in_progress` immediately. The DB row is created as `pending` and the worker moves it on.
- One sync per index at a time (PostgreSQL advisory lock). A job whose worker is gone is marked `failed` on the next worker or API start; a fresh `pending` job gets a grace period (`SYNC_PENDING_GRACE_SECONDS`, default 300).
- Today's bar is stored only once it is final, judged on the listing's own clock (`tickers.timezone`, #141): IDX after `SYNC_BAR_FINAL_AFTER` (default 17:00 Asia/Jakarta); other exchanges after their `MARKET_BAR_FINAL_AFTER` local cutoff (daylight saving follows the IANA zone); `crypto` and `fx` listings, and markets without a cutoff, only after their local day has ended. Each run re-fetches the last `SYNC_REFETCH_DAYS` (default 7) days so source revisions are applied.
- A job is `failed` only if every ticker failed; otherwise it is `completed` and `progress.failed_tickers` counts the failures (details per ticker in `sync_status.error_message`).
- A ticker for which the source returns no bars at all on its first sync (no stored prices) or on a `--full` run counts as failed, with `sync_status.error_message` starting `NoPriceDataError:` (typically a long IDX suspension or a delisting). An empty answer on an incremental run is normal (holiday) and not a failure.
- After a ticker's prices and indicators are stored, the worker refreshes its `name`/`sector`/`industry` and today's `key_metrics` row (`SYNC_COMPANY_INFO`, default on; skipped when an incremental run brought no new or revised bar). This step is best effort and never fails the ticker.
- The scheduled daily sync runs the same worker from a systemd timer (`python -m app.sync run --index JCI`), not through this endpoint.
- Through the frontend proxy this endpoint is blocked (`405`) until the admin token exists.

### GET /sync/progress

Returns progress for one sync job, or an idle status when no `sync_id` is given and no sync job is active.

**Query Parameters:**
| Name | Type | Required | Description |
|------|------|----------|-------------|
| sync_id | string | No | If omitted, latest active job is used (returns `200 {"status": "idle"}` if none is active; `404` if an explicit `sync_id` is not found) |

**Response (active or explicit job):**
```json
{
  "sync_id": "sync_20260410_103000",
  "status": "in_progress",
  "progress": {
    "total_tickers": 850,
    "processed_tickers": 425,
    "percent_complete": 50,
    "current_ticker": "BBCA",
    "failed_tickers": 3,
    "estimated_remaining_seconds": 850
  }
}
```

**Response (idle, no `sync_id` and no active job):**
```json
{
  "status": "idle"
}
```

Status values:
- Idle: `idle` (no job fields)
- Active: `pending`, `in_progress`
- Terminal: `completed`, `failed`, `cancelled`
- Legacy DB state `running` is normalized to `in_progress` in API responses.

### POST /sync/stop

Stops an active sync job.

**Query Parameters:**
| Name | Type | Required | Description |
|------|------|----------|-------------|
| sync_id | string | No | If omitted, latest active job is used |

**Response:**
```json
{
  "sync_id": "sync_20260410_103000",
  "status": "cancelled",
  "message": "Sync stopped successfully"
}
```

### POST /sync/migrate-macd

Migrates legacy MACD storage and backfills selectable EMA/SMA datasets.

**Query Parameters:**
| Name | Type | Required | Description |
|------|------|----------|-------------|
| index_code | string | No | Optional index code scope |
| include_inactive | bool | No | Include inactive tickers (default `false`) |

**Response:**
```json
{
  "index_code": "JCI",
  "include_inactive": false,
  "tickers_processed": 850,
  "legacy_rows_migrated": 123456,
  "duplicate_legacy_rows_removed": 0,
  "macd_sma_added": 120000,
  "macd_ema_added": 118000,
  "message": "MACD mode migration completed"
}
```

### POST /sync/init-index

Creates an index record for sync operations.

**Query Parameters:**
| Name | Type | Required | Description |
|------|------|----------|-------------|
| code | string | Yes | Index code |
| name | string | Yes | Display name |
| yfinance_suffix | string | No | Yahoo Finance suffix |

### POST /sync/discover/{index_code}

Discovers and syncs ticker constituents for one index without price history sync.

### GET /sync/status/{symbol}

Returns per-ticker sync status summary.

**Response:**
```json
{
  "symbol": "BBCA",
  "name": "Bank Central Asia Tbk",
  "is_active": true,
  "last_sync_date": "2026-04-10",
  "last_sync_timestamp": "2026-04-10T10:30:00+00:00",
  "status": "completed"
}
```

---

## 10. Health and Root

### GET /health
Checks the database with `SELECT 1`.

`200 OK`:
```json
{ "status": "healthy" }
```

`503 Service Unavailable` when the database does not answer:
```json
{ "status": "unhealthy", "detail": "database unavailable" }
```

### GET /
`version` is the backend runtime version (`app.__version__`), read from `APP_VERSION` baked into the release image (`X.Y.Z` on `vX.Y.Z` release tags, `sha-<short>` on `master` edge images, and `0.0.0.dev0` in untagged local development).
```json
{
  "message": "StockHub API",
  "version": "1.4.2"
}
```

---

## 11. Error Responses

Standard error format:

```json
{ "detail": "Error message" }
```

Validation errors:

```json
{
  "detail": [
    {
      "loc": ["query", "range"],
      "msg": "invalid range value",
      "type": "value_error"
    }
  ]
}
```

Known legacy deviation:
- Indicator endpoints return `{ "error": "Ticker not found" }` for unknown symbols.

---

## 12. Signal History, Audit Stats & Detector Registry

Read-only endpoints over persisted `signal_events`, `signal_outcomes`, and `signal_bucket_stats` (see `SIGNAL_HISTORY.md` and `DB_DESIGN.md` v1.5.0).

Shared `AuditStats` shape:
```json
{
  "n": 42,
  "hits": 22,
  "misses": 14,
  "invalidated": 6,
  "pending": 2,
  "win_rate": 0.5238,
  "expectancy_pct": 0.85,
  "ci_low": -0.12,
  "ci_high": 1.84,
  "win_rate_ci_low": 0.38,
  "win_rate_ci_high": 0.67,
  "avg_mfe_pct": 4.2,
  "avg_mae_pct": -2.1,
  "invalidation_rate": 0.1429,
  "baseline_excess_pct": 0.41,
  "baseline_excess_ci_low": -0.22,
  "baseline_excess_ci_high": 1.05,
  "low_sample": false,
  "horizon": 20,
  "edge_status": "unproven"
}
```
`low_sample` is `true` when `n < 30`. `expectancy_pct` is mean `exit_return_pct` across resolved signals (invalidated signals are booked at the close of their invalidation bar, net of round-trip `fee_bps`).

**Baseline (#302, v1.26.1).** `baseline_excess_pct` is the mean over resolved signals of `exit_return_pct` minus that signal's own random-entry baseline. The baseline of a signal on day D is the **arithmetic mean** of the same ticker's H-bar simple close-to-close returns whose end bar is dated **before D**, over the last 504 such returns (about two trading years). It needs at least 60 past returns. Bearish signals negate it, and both legs are net of `fee_bps`. No bar on or after the signal date is used. It is a mean because the signal leg is a mean: random entries then score an excess near 0 for both longs and shorts (placebo test). Signals with too little history count in `n`, `expectancy_pct` and its CI, but not in `baseline_excess_pct` or its CI. Before v1.26.0 the baseline was the arithmetic mean over the ticker's full history, which included bars after the signal (look-ahead). v1.26.0 used a rolling median, which biased longs up and shorts down on right-skewed returns; v1.26.1 replaces it.

`edge_status` (#186, v1.8.0) is derived from the 95% cluster-bootstrap CI of `baseline_excess_pct` (`baseline_excess_ci_low` / `baseline_excess_ci_high`; clusters are `(symbol, ISO week)`, both legs net of `fee_bps`):
- `edge`: `baseline_excess_ci_low > 0`
- `no_edge`: `baseline_excess_ci_high < 0`
- `unproven`: the CI straddles 0, `low_sample` is `true`, or no CI is stored yet (stats rebuilt before v1.8.0 read as `unproven` until the next post-sync rebuild).

The backend never filters on `edge_status`; clients decide what to show.

**Scope of a ticker's label (#318, v1.27.3).** Wherever a label belongs to one ticker (screener rows, `GET /signals/confluence`, `GET /alerts/signals` and webhooks, the ticker signal history's similar-bucket stats), it comes only from the stats of the ticker's home index scope (its `index_code`, for example `JCI` or `US_ETF`). When that scope has no row, the label is `unproven`: the pooled `scope="ALL"` row is mostly another market's outcomes, so it never stands in for a home scope. `ALL` is read only for a listing without a home index. Catalog-level labels without a ticker (`GET /detectors`) stay on `ALL`, which means all markets pooled.

**Bootstrap seed (#319, v1.27.2).** Each stats row draws its bootstrap from its own generator, seeded from the rebuild seed plus its detector, version, bucket and horizon (not the scope). The same events give the same CIs on every rebuild and in every scope, and adding rows elsewhere never moves them.

**Per-market, per-direction calendar-block ratings (#351, #352, #353, v1.32.0).** Alongside the untouched legacy `edge_status` (kept for `#342`), `/detectors`, `/signals/confluence`, `/screener/divergences`, `/screener/triangles`, `/tickers/{symbol}/signals/history`, `/signals/{event_id}/similar`, and `/alerts/signals` expose the new calendar-block rating fields from `signal_market_ratings`:
- `rating_market` (`string | null`): market scope (`US_EQ` for all US stocks, `US_ETF` for US ETFs, `IDX`, `SGX`, `HKEX`, `TSE`, `KLSE`, etc.).
- `rating_market_label` (`string | null`): display label (e.g. `"US stocks"`, `"US ETFs"`, `"IDX"`).
- `market_edge_status` (`"edge" | "no_edge" | "unproven"`): calendar-block t-interval with Bartlett lag-1 neighbour term on excess return (`n >= 30`, `>= 24` months for `h <= 20` or `>= 12` quarters for `h = 60`). Never pools directions or markets.
- `profit_status` (`"profitable" | "losing" | "unproven"`): same calendar-block t-interval on absolute net return (`net_ci_low > 0` -> `profitable`, `net_ci_high < 0` -> `losing`).
- `actionable` (`bool`): `true` only on whole-strategy rows (`bucket_key == "all"`) when `horizon == 20` AND `market_edge_status == "edge"` AND `profit_status == "profitable"`. Detail rows (`bucket_key != "all"`) always store `actionable = false` (their other numbers are kept). UI positive badge text: `"Beats random and profitable"`.
- `info_only` (`bool`): `true` for 60-bar ratings (never sets `actionable`, a positive badge, or an alert).
- `market_sample_count` (`int | null`), `block_count` (`int | null`), `block_unit` (`"month" | "quarter" | null`), `market_avg_net_return_pct` (`float | null`), `net_ci_low` (`float | null`), `net_ci_high` (`float | null`), `market_avg_excess_return_pct` (`float | null`), `market_excess_ci_low` (`float | null`), `market_excess_ci_high` (`float | null`).
- `stock_avg_return_pct` (`float | null`): average move of the underlying stock itself after the signal (no sign flip for bearish signals, no costs).
- On `GET /tickers/{symbol}/signals/history` (`similar_summary`) and `GET /signals/{event_id}/similar`, all rating fields come from the whole-strategy row (`bucket_key == "all"`, same market, direction, and version), while the bucket's own legacy `signal_bucket_stats` numbers stay unchanged.
- On `GET /detectors`, each strategy also returns `market_ratings` (list of per-market, per-direction, per-horizon ratings so two-way detectors show bullish and bearish separately). On `GET /signals/confluence`, each ticker item also returns `rating_market`, `rating_market_label`, and `actionable`.

**Stocks that left the market (#355, v1.35.0).** A ticker that leaves its index keeps its prices, signals and outcomes, and its graded signals stay in every track record. Open signals on a stock that stopped trading (rule in `SIGNAL_HISTORY.md`) are closed provisionally at the last traded close. Only the `signal_market_ratings` fields count those closes; the legacy `signal_bucket_stats` numbers and event outcomes still show them as `pending`.
- `inactive_ticker_count` (`int | null`): distinct inactive tickers with a resolved signal in this track record. Present on every `AuditStats` (legacy numbers) and on each `market_ratings` item (its own numbers, provisional closes included).
- `provisional_close_count` (`int | null`, `market_ratings` items): provisionally closed signals included in `sample_count`.
- `market_inactive_ticker_count`, `market_provisional_close_count` (`int | null`): the same two, wherever the other `market_*` fields appear.
- `null` means unknown: no stats row, or stats not rebuilt since v1.35.0. `0` means no inactive ticker is in the record (current listings only).

### GET /detectors

Returns all registered signal detector plugins with per-detector and per-strategy `maturity` (`stable` | `experimental`) and their latest measured `track_record` sourced from `signal_bucket_stats` (`scope="ALL"`). No numbers are hardcoded; `track_record` is `null` before backfill.

- Divergence strategies `BULLISH_AGGRESSIVE` and `BULLISH_EMERGING` are marked `experimental`; `BULLISH_CONFIRMED` and triangle `BREAKOUT_BULLISH` / `BREAKOUT_BEARISH` are `stable`.
- `edge_status` on each detector (current `version`, `bucket_hash="all"`) and each strategy is the status at the detector's `default_horizon` (20 bars), `scope="ALL"`; it is `unproven` when no stats exist. Every `AuditStats` inside `track_record.horizons` also carries its own `edge_status` for that horizon.
- Each strategy also exposes its decay clock (`edge_window_bars`: `int | null`, `half_edge_bars`: `float | null`) computed via `decay_clock` over the same pooled `scope="ALL"` horizon stats returned in `track_record` (ignoring `low_sample` horizons; both are `null` when every horizon has `baseline_excess_pct <= 0` or no stats exist).

**Response:**
```json
{
  "detectors": [
    {
      "id": "divergence",
      "name": "Bullish RSI divergence",
      "version": "1.0.0",
      "description": "Detects bullish regular and hidden RSI(14) divergences stamped at the confirming bar (invalidation at p1.low per #72).",
      "maturity": "stable",
      "directions": ["bullish"],
      "sub_types": ["regular", "hidden"],
      "horizons": [5, 10, 20, 60],
      "default_horizon": 20,
      "bucket_keys": ["sub_type", "grade"],
      "overlay_kind": "lines",
      "default_params": {},
      "edge_status": "no_edge",
      "track_record": {
        "source": "signal_bucket_stats",
        "detector_version": "1.0.0",
        "evaluated_at": "2026-12-09T10:00:00+00:00",
        "horizons": { "20": "<AuditStats>" }
      },
      "strategies": [
        { "id": "BULLISH_CONFIRMED", "maturity": "stable", "edge_status": "unproven", "edge_window_bars": null, "half_edge_bars": null, "track_record": null },
        { "id": "BULLISH_AGGRESSIVE", "maturity": "experimental", "edge_status": "unproven", "edge_window_bars": null, "half_edge_bars": null, "track_record": null },
        { "id": "BULLISH_EMERGING", "maturity": "experimental", "edge_status": "unproven", "edge_window_bars": null, "half_edge_bars": null, "track_record": null }
      ]
    }
  ]
}
```

### GET /tickers/{symbol}/signals/history

Returns persisted historical signal events, per-horizon graded outcomes, and ticker/view/similar audit summaries for one ticker (current detector version).

**Query Parameters:**
| Name | Type | Default | Description |
|------|------|---------|-------------|
| detector_id | string | null | Optional CSV of registered detector IDs (default: all) |
| start_date | date | null | View range start (`YYYY-MM-DD`) |
| end_date | date | null | View range end (`YYYY-MM-DD`) |
| horizon | int | 20 | Primary grading horizon (`5`, `10`, `20`, `60`) |
| include_pending | bool | true | Include events whose outcome at `horizon` is `pending` |

**Errors:** `404` unknown ticker or detector; `400` invalid `horizon` or `start_date > end_date`.

**Response:**
```json
{
  "symbol": "BBNI",
  "horizon": 20,
  "events": [
    {
      "id": 123,
      "detector_id": "triangle",
      "detector_version": "1.0.0",
      "signal_date": "2026-03-02",
      "direction": "bullish",
      "sub_type": "symmetrical",
      "entry_price": 4410.0,
      "invalidation_level": 4300.0,
      "target_level": 4700.0,
      "bucket": { "direction": "bullish", "confidence_tier": "high", "volume_tier": "high" },
      "geometry": {},
      "context": {},
      "maturity": "stable",
      "outcomes": {
        "20": {
          "status": "hit",
          "raw_return_pct": 4.4,
          "net_return_pct": 4.0,
          "exit_return_pct": 4.0,
          "exit_bar": 20,
          "fee_bps": 40.0,
          "mfe_pct": 5.2,
          "mae_pct": -0.3,
          "bars_to_invalidation": null,
          "target_hit": true,
          "bars_to_target": 12
        }
      }
    }
  ],
  "ticker_summary": { "triangle": "<AuditStats>" },
  "view_summary": { "triangle": "<AuditStats>" },
  "similar_summary": { "triangle": "<AuditStats + matched_keys>" }
}
```

### GET /signals/summary

Returns market-wide `AuditStats` for a detector and optional bucket filters (from `signal_bucket_stats` for full/no bucket filters, or aggregated on demand for partial bucket filters). `stats.edge_status` is the per-bucket edge gate at the requested `horizon` (default 20).

**Query Parameters:**
| Name | Type | Default | Description |
|------|------|---------|-------------|
| detector_id | string | required | Registered detector ID |
| horizon | int | 20 | Grading horizon (`5`, `10`, `20`, `60`) |
| index_code | string | null | Optional index scope (e.g. `JCI`); omit for `ALL` |
| sub_type | string | null | Bucket filter (divergence) |
| grade | string | null | Bucket filter (divergence) |
| direction | string | null | Bucket filter (triangle) |
| confidence_tier | string | null | Bucket filter (triangle) |
| volume_tier | string | null | Bucket filter (triangle) |
| bucket_filter | string | null | Generic CSV `key=value` bucket filters |
| liquidity_tier | `low` \| `mid` \| `high` \| `unknown` | null | Fire-time liquidity tier (#189): tercile of the ticker's 20-bar median `close x volume` among its home exchange's tickers on `signal_date`; `unknown` with fewer than 20 bars or fewer than 10 peers |
| mcap_tier | `low` \| `mid` \| `high` \| `unknown` | null | Fire-time market-cap tier (#189): tercile of the latest `key_metrics.market_cap` observed on or before `signal_date` (at most 120 days old) among the exchange's tickers that traded that day; `unknown` when none was observed |

Tier filters are not bucket keys (bucket hashes and `signal_bucket_stats` are unchanged), so any request with a tier filter is aggregated on demand. The response echoes them in `tiers` (e.g. `{"liquidity_tier": "low"}`; `{}` without tier filters).

**Errors:** `404` unknown `detector_id` or `index_code`; `400` invalid `horizon` or unknown bucket key; `422` invalid tier value.

### GET /signals/compare

Compares two versions of one detector per grading horizon (#188), using the all-bucket rows of `signal_bucket_stats`. First use: divergence `1.0.0` vs `1.1.0` (#187).

**Query Parameters:**
| Name | Type | Default | Description |
|------|------|---------|-------------|
| detector_id | string | required | Registered detector ID |
| version_a | string | detector's default version | Baseline version |
| version_b | string | newest other version | Candidate version |
| index_code | string | null | Optional index scope (e.g. `JCI`); omit for `ALL` |

```json
{
  "detector_id": "divergence",
  "scope": "ALL",
  "version_a": "1.0.0",
  "version_b": "1.1.0",
  "default_version": "1.0.0",
  "versions": ["1.0.0", "1.1.0"],
  "horizons": [
    {"horizon": 20, "a": {"n": 500, "win_rate": 0.52, "baseline_excess_pct": 0.4, "...": "AuditStats"},
     "b": {"n": 480, "win_rate": 0.55, "baseline_excess_pct": 1.0, "...": "AuditStats"},
     "baseline_excess_diff_pct": 0.6, "win_rate_diff": 0.03}
  ],
  "computed_at": "2026-12-10T00:00:00+00:00"
}
```

- `a` and `b` are the full `AuditStats` (n, win rate with CI, expectancy with CI, baseline excess with its bootstrap CI, invalidation rate, MFE/MAE, `low_sample`, `edge_status`). A version without stats at a horizon gets the empty stats (`n` 0, nulls).
- `horizons` always lists 5, 10, 20 and 60 (plus any other stored horizon), ascending.
- `baseline_excess_diff_pct` and `win_rate_diff` are `b - a`, or null when either side is null. A difference is not a significance test: compare the two CIs, and treat `low_sample` rows as unproven.
- `versions` lists the registered versions plus any version with stored stats, in version order.

**Errors:** `404` unknown `detector_id`, version or `index_code`; `400` `version_a` equals `version_b`, or the detector has only one version.

### GET /signals/confluence

Ranks tickers by the confluence of their **live pending** signals at the 20-bar default horizon (#151). It is a ranking aid, not a recommendation; the UI must say so. Read-only, no schema change.

**Ranking not validated (#340).** The composite score failed its pre-registered holdout (#221), so the API serves no score: `score` is always `null`. Rows are ranked by `agreement_count`, then freshness. `agreement_count` = distinct detectors with a pending signal in `direction` minus distinct detectors with one in the opposite direction, floor 0; signals in a `no_edge` bucket do not count.

The five components are still returned, each in `[0, 1]`, using data up to the latest session only:

| Component | Default weight | Definition |
|---|---|---|
| `edge` | 0.40 | Best `baseline_excess_ci_low` among the ticker's pending signals whose strategy bucket is `edge` (20-bar, home index scope only, v1.27.3), as a percentile rank against every pending `edge` signal in the same direction. `unproven` and `no_edge` score 0 and stay visible in `signals[].edge_status`. |
| `agreement` | 0.20 | (distinct detectors with a pending signal in `direction` - distinct detectors with one in the opposite direction) / detectors able to fire in `direction`, clamped to `[0, 1]`. Signals in a `no_edge` bucket do not count. |
| `freshness` | 0.20 | Freshest signal's `max(0, 1 - age_bars / edge_window_bars)`; 0 when the strategy has no decay window. |
| `liquidity` | 0.10 | Percentile of the 20-day median `close x volume` within the ticker's index, saturated at the median: `min(1, pct / 0.5)`. Missing scores 0. |
| `fundamentals` | 0.10 | Mean of the within-sector percentiles (index-wide when the sector has fewer than 5 peers) of ROE (higher is better) and P/BV (lower is better) from the latest `key_metrics` row not older than 14 days than the newest. P/BV <= 0 (negative equity) or > 100 (bad data) is missing, never "cheap". A missing sub-metric scores 0.5 (neutral) and is listed in `missing`, so a missing P/BV never lifts the component (#233). |

Weights come from `CONFLUENCE_WEIGHT_EDGE`, `_AGREEMENT`, `_FRESHNESS`, `_LIQUIDITY`, `_FUNDAMENTALS` (normalised by their sum) and are echoed in `weights`.

**Decay clock.** For each detector version and strategy, E(h) is the market-wide `baseline_excess_pct` at h in {5, 10, 20, 60} (low-sample rows ignored). `edge_window_bars` is the h with the highest E(h); `null` when every E(h) <= 0 or no data. `half_edge_bars` linearly interpolates (from E(0) = 0) where E first reaches half the peak; for reading only.

**Live signals only.** A pending signal is dropped when `age_bars` (sessions after `signal_date`) exceeds 20, or when the latest close is already through its `invalidation_level` (below for bullish, above for bearish). Repeats of the same detector + strategy + direction on one ticker keep only the newest. Experimental detectors and strategies are excluded unless `include_experimental=true` or `actionable_only=true`.

**Market-wide moves (#354).** Many signals on one date are often one event, not many separate ones. Every `signals[]` entry here and every item of `GET /alerts/signals` (and webhooks) carries:

| Field | Type | Meaning |
|------|------|---------|
| `same_day_count` | int | Active tickers of the same market with a signal from the same detector and version, in the same direction, on the same `signal_date`. A ticker counts once. |
| `same_day_share` | float | `same_day_count` over all active tickers of that market, `0` to `1`, 4 decimals. |
| `market_wide` | bool | `same_day_share >= 0.05` **and** `same_day_count >= 10`. Small markets therefore rarely qualify. |

The market is `rating_market`: all US stocks together (whatever index lists them), US ETFs separate, every other exchange on its own. It is information only and changes no rating, filter or order. It is counted at request time from all stored signals of that date, including ones no longer live, so it need not equal the number of rows on screen, and `index_code` does not narrow it. The universe is today's active tickers, also for an older `signal_date`. While a market is still being scanned after a sync, the newest date can count low, and a webhook carries the count at delivery time.

Each confluence item also has `market_wide_move`: `null`, or `{detector_id, direction, signal_date, same_day_count, same_day_share}` of its market-wide signal in the requested `direction` with the highest `same_day_count` (ties: newest date). Rows with the same `rating_market`, `detector_id`, `direction` and `signal_date` belong to one move.

**Query Parameters:**
| Name | Type | Default | Description |
|------|------|---------|-------------|
| direction | string | `bullish` | `bullish` or `bearish`; rows need at least one live signal in this direction |
| index_code | string | null | Optional index scope (e.g. `JCI`); omit for `ALL` |
| min_traded_value | float | null | Drop tickers whose 20-day median `close x volume` is below this |
| include_experimental | bool | false | Include experimental detectors and strategies |
| actionable_only | bool | false | Keep only tickers with an actionable (20-bar `edge` + `profitable`) signal in `direction`; bypasses the maturity filter and computes `total` and pagination after filtering (#351) |
| limit | int | 50 | 1-200 |
| offset | int | 0 | Rows to skip |

**Response 200:**
```json
{
  "as_of": "2026-12-10",
  "direction": "bullish",
  "horizon_bars": 20,
  "weights": {"edge": 0.4, "agreement": 0.2, "freshness": 0.2, "liquidity": 0.1, "fundamentals": 0.1},
  "total": 37,
  "limit": 50,
  "offset": 0,
  "items": [
    {
      "symbol": "BBCA",
      "index_code": "JCI",
      "sector": "Financial Services",
      "score": null,
      "score_reason": "ranking not validated",
      "agreement_count": 1,
      "market_wide_move": {"detector_id": "divergence", "direction": "bullish", "signal_date": "2026-12-08", "same_day_count": 57, "same_day_share": 0.0611},
      "components": {"edge": 1.0, "agreement": 0.5, "freshness": 0.9, "liquidity": 1.0, "fundamentals": 0.62},
      "median_traded_value_20d": 1250000000000.0,
      "signals": [
        {
          "event_id": 12345,
          "detector_id": "divergence",
          "detector_version": "1.0.0",
          "strategy_id": "BULLISH_CONFIRMED",
          "direction": "bullish",
          "sub_type": "regular",
          "signal_date": "2026-12-08",
          "age_bars": 2,
          "edge_status": "edge",
          "expectancy_pct": 1.84,
          "edge_window_bars": 20,
          "half_edge_bars": 7.5,
          "same_day_count": 57,
          "same_day_share": 0.0611,
          "market_wide": true
        }
      ],
      "missing": [],
      "low_sample": false
    }
  ]
}
```
`signals` lists same-direction signals first, then opposite-direction ones (which only lower `agreement`). `missing` names inputs that were unavailable (`liquidity`, `roe`, `pbv`). `low_sample` is true when every same-direction signal's bucket is low-sample or has no stats. `score` is `null` on every row. `score_reason` is `"no proven signal"` when a ticker has only `no_edge` signals (or no signals) in the requested `direction`, else `"ranking not validated"`; all five `components` remain in the breakdown. Items are sorted by `agreement_count` descending, then `components.freshness` descending, then `symbol`, with `"no proven signal"` rows last; `total` counts rows after `min_traded_value`.

**Errors:** `404` unknown `index_code`; `422` invalid `direction` or out-of-range parameters.

### GET /signals/{event_id}/similar

Returns the event's similarity-bucket `AuditStats` and recent historical examples from the same bucket (excluding `event_id`).

**Query Parameters:**
| Name | Type | Default | Description |
|------|------|---------|-------------|
| horizon | int | 20 | Grading horizon (`5`, `10`, `20`, `60`) |
| index_code | string | null | Optional index scope (e.g. `JCI`); omit for `ALL` |
| limit | int | 10 | Max `recent_examples` rows (`1`-`50`) |

**Errors:** `404` unknown `event_id` or `index_code`; `400` invalid `horizon`.

**Response:**
```json
{
  "event_id": 123,
  "detector_id": "triangle",
  "detector_version": "1.0.0",
  "horizon": 20,
  "scope": "ALL",
  "matched_keys": { "direction": "bullish", "confidence_tier": "high", "volume_tier": "high" },
  "stats": "<AuditStats>",
  "recent_examples": [
    {
      "event_id": 99,
      "symbol": "BBCA",
      "signal_date": "2026-02-15",
      "entry_price": 9100.0,
      "net_return_pct": 3.4,
      "exit_return_pct": 3.4,
      "status": "hit"
    }
  ]
}
```

---

## 13. Watchlists

Named lists of tickers (#190). Single-user for now: there is no owner and no auth model change. Names are trimmed, inner whitespace collapsed, 1-80 characters, unique case-insensitively. Limits: 50 watchlists, 200 tickers per watchlist (`409` when exceeded). Malformed JSON bodies return `400`, invalid fields `422`.

### GET /watchlists

```json
{"watchlists": [{"id": 1, "name": "Banks", "item_count": 3, "created_at": "2026-12-10T08:00:00Z", "updated_at": "2026-12-10T08:05:00Z"}]}
```

Ordered by `created_at`, then `id`.

### POST /watchlists

Body `{"name": "Banks"}`. Returns `201` with the summary object above. `409` if the name exists (case-insensitive) or the 50-list limit is reached.

### PATCH /watchlists/{watchlist_id}

Body `{"name": "Big banks"}`. Returns `200` with the summary. `404` unknown list, `409` name taken.

### DELETE /watchlists/{watchlist_id}

`204`, no body. Deletes the list and its items only; tickers and signals are untouched. `404` unknown list.

### POST /watchlists/{watchlist_id}/items

Body `{"symbol": "BBCA", "note": "optional, up to 500 chars"}`. The symbol is upper-cased. Returns `201` with the list summary (new `item_count`). `404` unknown list or ticker, `409` already on the list or the 200-ticker limit is reached.

### DELETE /watchlists/{watchlist_id}/items/{symbol}

`204`, no body. `404` if the list does not exist or the ticker is not on it.

### GET /watchlists/{watchlist_id}

```json
{
  "id": 1, "name": "Banks", "created_at": "...", "updated_at": "...",
  "items": [{
    "symbol": "BBCA", "name": "Bank Central Asia Tbk", "sector": "Financial Services",
    "note": null, "added_at": "2026-12-10T08:05:00Z",
    "last_date": "2026-12-09", "last_close": 9875.0, "prev_close": 9800.0, "change_pct": 0.77,
    "avg_traded_value_20d": 1.2e12,
    "active_signals": [{"event_id": 123, "detector_id": "triangle", "detector_version": "1.0.0", "direction": "bullish", "sub_type": "symmetrical", "signal_date": "2026-12-02", "entry_price": 9700.0, "invalidation_level": 9500.0, "target_level": 10400.0}],
    "track_record": [{"detector_id": "triangle", "horizon": 20, "n": 7, "hits": 3, "win_rate": 0.43, "avg_net_return_pct": 0.9, "low_sample": true}]
  }]
}
```

- Items are ordered by `added_at`.
- `last_close` / `prev_close` are the two most recent stored closes; `change_pct` is `null` without a previous close (or when it is 0). All price fields are `null` for a ticker with no prices.
- `avg_traded_value_20d`: 20-day median `close * volume`, the same definition as the screener rows.
- `active_signals`: persisted signal events whose default-horizon (20 bars) outcome is still `pending`, newest first, at most 5 per ticker.
- `track_record`: this ticker's own resolved outcomes (`hit`, `miss`, `invalidated`) at the default horizon, per detector, net of fees. `low_sample` is `true` when `n < 30`, which is almost always the case for a single ticker; read it as anecdotal, not as an edge.
- `404` unknown list.

---

## 14. Fundamentals screener

Latest company fundamentals per active ticker (#194), from the company-info sync (Yahoo quote summary, one `key_metrics` row per ticker per sync day). Units: `pe_ratio` and `pbv` are ratios, `dividend_yield` and `roe` are percent, `eps` is per share, and `market_cap` is in the quote currency. Yahoo leaves fields empty for many IDX names, so every row says which fields are missing and how old they are.

### GET /screener/fundamentals

Query parameters (all optional):

| Parameter | Meaning |
|-----------|---------|
| `index_code` | Only this index (`404` if unknown). Default: all active indexes |
| `sector` | Exact sector, case-insensitive |
| `min_pe`, `max_pe`, `min_pbv`, `max_pbv`, `min_dividend_yield`, `max_dividend_yield`, `min_roe`, `max_roe`, `min_market_cap`, `max_market_cap` | Inclusive ranges. A range drops rows where that field is missing. `400` when min > max |
| `min_traded_value` | Minimum 20-day median `close * volume` (same definition as the other screeners) |
| `has_active_signal` | `true`: only tickers with a signal still `pending` at the default 20-bar horizon; `false`: only tickers without |
| `signal_detector` | Count only this detector's signals (`404` if unknown) |
| `exchange`, `asset_class` | Comma-separated, case-insensitive market filters, as on `GET /tickers`; unknown code -> `400` (v1.13.0) |
| `exclude_stale` | Drop rows whose metrics are stale (default `false`) |
| `sort` | `market_cap` (default), `symbol`, `pe_ratio`, `pbv`, `dividend_yield`, `roe`, `eps`, `avg_traded_value_20d`, `as_of`. Missing values always sort last |
| `order` | `desc` (default) or `asc` |
| `limit`, `offset` | 1-500 (default 50), offset default 0 |

```json
{
  "total": 1, "newest_as_of": "2026-12-09", "stale_after_days": 14,
  "results": [{
    "symbol": "TLKM", "name": "Telkom Indonesia", "sector": "Communication Services", "index_code": "JCI",
    "exchange": "IDX", "currency": "IDR", "asset_class": "equity",
    "as_of": "2026-12-09", "stale": false,
    "pe_ratio": 12.0, "pbv": 2.0, "dividend_yield": 6.5, "roe": null, "eps": 230.0, "market_cap": 300000000000000,
    "missing": ["roe"],
    "last_date": "2026-12-09", "last_close": 3000.0, "avg_traded_value_20d": 30000.0,
    "active_signals": 1
  }]
}
```

- `as_of` is the date of the ticker's latest metrics row; values come only from that row. A field Yahoo dropped that day is `null` and listed in `missing`.
- `stale` is true when `as_of` is missing or more than `stale_after_days` (14) days older than `newest_as_of`, the newest `as_of` in the result scope.
- Active tickers of active indexes only.
- `exchange`, `currency`, `asset_class` (v1.13.0, #148): the listing's market; `market_cap`, `last_close` and `eps` are in `currency`.

### GET /screener/fundamentals/coverage

Query: `index_code`, `exchange`, `asset_class` (all optional; same meaning as above). How many active tickers have each field in their latest row; the source for the per-index coverage report.

```json
{
  "index_code": "JCI", "active_tickers": 943, "with_metrics": 900, "stale": 60,
  "newest_as_of": "2026-12-09", "oldest_as_of": "2026-10-30", "stale_after_days": 14,
  "fields": [{"field": "pe_ratio", "available": 610, "coverage_pct": 64.7}]
}
```

(Example numbers, not measured.) `fields` lists `pe_ratio`, `pbv`, `dividend_yield`, `roe`, `eps`, `market_cap` in that order; `coverage_pct` is `null` when there are no active tickers.
## 15. Trade journal

Manual bookkeeping of real trades (#191). There is no broker connection and no order execution: every entry is typed in by the user. Single-user, like watchlists. Prices are in the ticker's quote currency; `quantity` is shares (not lots). Fees are absolute amounts in the same currency. Malformed JSON bodies return `400`, invalid fields `422`.

### Trade row

```json
{
  "id": 7, "symbol": "BBCA", "side": "long", "status": "closed",
  "entry_date": "2026-03-03", "entry_price": 1000.0, "quantity": 100.0, "entry_fees": 150.0,
  "exit_date": "2026-03-20", "exit_price": 1100.0, "exit_fees": 250.0,
  "stop_price": 950.0, "target_price": 1200.0,
  "thesis": "Bullish divergence at support", "exit_note": null,
  "gross_pnl": 10000.0, "net_pnl": 9600.0, "net_return_pct": 9.6,
  "initial_risk": 5000.0, "r_multiple": 1.92, "holding_days": 17,
  "signal_event_id": 123,
  "signal": {
    "event_id": 123, "detector_id": "divergence", "detector_version": "1.0.0",
    "direction": "bullish", "sub_type": "regular", "signal_date": "2026-03-02", "entry_price": 1000.0,
    "side_matches": true, "horizon": 20, "outcome_status": "hit", "outcome_net_return_pct": 5.0,
    "agrees": true
  },
  "created_at": "...", "updated_at": "..."
}
```

- `status` is `closed` when `exit_date` and `exit_price` are set, else `open`. The P&L fields and `holding_days` are `null` for open trades.
- `gross_pnl = (exit_price - entry_price) * quantity`, sign-flipped for `short`. `net_pnl = gross_pnl - entry_fees - exit_fees`. `net_return_pct = net_pnl / (entry_price * quantity) * 100`.
- `initial_risk = |entry_price - stop_price| * quantity` when the stop is on the losing side of entry (below for long, above for short), else `null`. `r_multiple = net_pnl / initial_risk`.
- `signal` is the linked signal event and its outcome at the default horizon (20 bars). `side_matches` is true for long + bullish or short + bearish. `agrees` is set only for a closed trade whose signal outcome is resolved: true when the trade made money and the signal hit, or lost money and the signal did not. `signal` is `null` when no event is linked or the event was deleted.

### GET /journal/trades

Query: `symbol` (optional), `status` (`open` or `closed`, optional), `limit` (1-500, default 100), `offset` (default 0). Returns `{"total": 4, "trades": [row, ...]}`, newest `entry_date` first.

### POST /journal/trades

Body: `symbol`, `side` (`long` default, or `short`), `entry_date`, `entry_price`, `quantity`, and optionally `entry_fees` (default 0), `exit_date` + `exit_price` (together), `exit_fees` (default 0), `stop_price`, `target_price`, `signal_event_id`, `thesis`, `exit_note` (each up to 2000 characters). Prices and quantity must be positive, `exit_date` not before `entry_date`. Returns `201` with the row. `404` unknown symbol or signal event, `400` when the signal belongs to another ticker, `409` when the journal already holds 10,000 trades.

### GET /journal/trades/{trade_id}

The row, or `404`.

### PATCH /journal/trades/{trade_id}

Partial update: omitted fields stay, an explicit `null` clears an optional field. Close a trade by sending `exit_date` and `exit_price`; reopen it by clearing both. The symbol cannot change. Returns `200` with the row. `400` when the merged trade breaks a rule above, a required field is set to `null`, or the signal belongs to another ticker; `404` unknown trade or signal event.

### DELETE /journal/trades/{trade_id}

`204`, or `404`.

### GET /journal/summary

```json
{
  "open_trades": 1, "closed_trades": 3, "wins": 1, "losses": 1, "win_rate": 0.33,
  "avg_r": -0.03, "r_trades": 3, "avg_net_return_pct": -0.1, "total_net_pnl": -300.0,
  "linked_closed_trades": 2, "signal_agreement_rate": 1.0, "low_sample": true,
  "by_detector": [{"detector_id": "divergence", "closed_trades": 1, "wins": 1, "win_rate": 1.0, "avg_r": 1.97}]
}
```

Over closed trades only. `wins` have `net_pnl > 0`, `losses` `net_pnl < 0`; break-even trades count in neither but stay in `win_rate`'s denominator. `avg_r` averages trades that have an `r_multiple`. `total_net_pnl` adds amounts in each trade's quote currency, so it is meaningful only while all trades share one currency; prefer `avg_r` and `avg_net_return_pct`. `signal_agreement_rate` is the share of `agrees = true` among linked trades where it is set. `by_detector` groups linked closed trades by the signal's detector. `low_sample` is true under 30 closed trades.

---

## 16. Signal alerts

Authenticated agent feed of new signal events (#155). Webhook delivery and signing: [docs/ALERTS_API.md](docs/ALERTS_API.md).

### GET /alerts/signals

Authenticated (bearer API key with scope `signals:read`), read-only, for agents. Full guide: [docs/ALERTS_API.md](docs/ALERTS_API.md).

Query: `since` (cursor, default `0`), `index_code`, `detector_id`, `edge_status` (`edge|no_edge|unproven`), `include_experimental` (default `false`), `include_backfill` (default `false`), `actionable_only` (default `false`, only return 20-bar `edge` + `profitable` signals; does not apply the default hiding of pooled `no_edge`, while an explicit `edge_status` filter still applies, #351), `limit` (1 to 200, default 50).

```json
{
  "items": [{
    "event_id": 91, "symbol": "BBCA", "index_code": "JCI", "detector_id": "divergence", "detector_version": "1.0.0",
    "signal_date": "2026-12-10", "direction": "bullish", "sub_type": "BULLISH_REGULAR",
    "entry_price": 9800.0, "invalidation_level": 9500.0, "target_level": 10400.0,
    "edge_status": "unproven",
    "audit": {"horizon_bars": 20, "n": 12, "win_rate": 0.5, "expectancy_pct": 0.4, "baseline_excess_pct": 0.1, "low_sample": true},
    "same_day_count": 3, "same_day_share": 0.0032, "market_wide": false
  }],
  "next_cursor": 91
}
```

- `same_day_count`, `same_day_share`, `market_wide`: see "Market-wide moves" under `GET /signals/confluence` (#354).
- Only fresh signals (`signal_date` at most one session behind the index's latest session) unless `include_backfill=true`.
- `no_edge` signals are excluded unless `include_experimental=true`, `edge_status=no_edge`, or `actionable_only=true` (when `actionable_only=true`, the default hiding of pooled `no_edge` does not apply, though an explicit `edge_status` / `edge_statuses` filter still applies; with `actionable_only=false`, behavior is unchanged). `edge_status` comes from the strategy's 20-bar stats in the ticker's home index scope only (v1.27.3) and is `unproven` until they have baseline-excess CIs.
- `next_cursor` is the highest id examined (also when everything was filtered out), `null` when nothing newer exists.
- `401` missing/invalid/revoked key, `403` missing scope, `429` rate limit (60 requests per minute per key, `Retry-After` header).

## 17. Macro series and FX rates

Read-only daily macro and cross-asset series (#143), filled by `python -m app.macro sync` (Yahoo where reliable, FRED where it is the reference). Codes: `USDIDR`, `USDSGD`, `USDHKD`, `USDMYR`, `USDJPY` (Yahoo FX, units per 1 USD), `DXY`, `GOLD` (`GC=F`), `BRENT` (`BZ=F`), `BTC`, `ETH`, `VIX`, the index levels `JKSE` (`^JKSE`), `SPX` (`^GSPC`) and `NDX100` (`^NDX`) used by the market regime (section 19), `US10Y` (FRED `DGS10`), and the IMF monthly averages `COAL_M`, `CPO_M`, `NICKEL_M` (FRED). Gaps: no free daily source for Newcastle coal, Malaysian CPO, LME nickel or the Indonesia 10-year yield; see `backend/app/macro/series.py`.

### GET /macro/series

```json
{"total": 1, "data": [{
  "code": "USDIDR", "name": "USD/IDR exchange rate", "source": "yahoo", "source_symbol": "IDR=X",
  "unit": "IDR", "frequency": "daily", "is_active": true,
  "latest_date": "2026-12-09", "latest_value": 18379.0, "observation_count": 2900,
  "last_synced_at": "2026-12-10T10:00:00+00:00", "last_error": null
}]}
```

Empty until the first macro sync. `last_error` is the error of the last failed run (cleared by a successful one).

### GET /macro/series/{code}

Query: `start_date`, `end_date` (YYYY-MM-DD, inclusive). `code` is case-insensitive. `404` for an unknown or not yet synced series.

```json
{"series": {"code": "US10Y", "...": "same as a list row"}, "data": [{"date": "2026-12-08", "value": 5.0}], "count": 1}
```

### GET /fx/rates

Query: `base` (default `USD`), `quotes` (comma-separated, default every other supported currency; `quote` is an alias and is merged with it), `date` (YYYY-MM-DD; default the newest stored rates). Supported: `USD`, `IDR`, `SGD`, `HKD`, `MYR`, `JPY`; case-insensitive.

```json
{"base": "IDR", "date": "2026-12-09", "as_of": "2026-12-09", "source": "yahoo",
 "rates": {"USD": 0.0000544, "SGD": 0.0000704}, "dates": {"USD": "2026-12-09", "SGD": "2026-12-09"}}
```

- `rates[Q]` is how many units of Q one unit of `base` buys (convert a base-currency amount by multiplying). Cross rates go through USD: `per_usd[Q] / per_usd[base]`.
- `date` is the requested date, else the newest observation used. Each leg is the newest daily close on or before `date`; `dates[Q]` is the older of its two legs, `as_of` the oldest of all. A quote equal to the base is `1.0`. USD to USD needs no leg, so its `dates` entry is the newest observation used by the other quotes, or, when it is the only quote, the newest stored FX observation on or before `date` (also `date` and `as_of` then). `date` is null only without any stored FX data.
- `400` unknown currency or empty `quotes`; `404` when a needed currency has no stored rate (on or before `date`).

---

## 18. Data health

### GET /health/data

Post-sync data checks (#193; `sync_missed` from #226). Read-only and computed on request over the active tickers of one index, or of every active index.

Query: `index` (optional, case-insensitive index code; `404` `Index not found` if unknown). Omit it for all active indexes.

```json
{
  "generated_at": "2026-12-10T12:30:00Z",
  "last_run_at": "2026-12-10T11:00:00Z",
  "index": "JCI",
  "status": "warn",
  "checks": [
    {"id": "stale_bars", "status": "warn", "count": 1, "threshold": {"warn": 1, "fail": 20},
     "sample_tickers": ["STAL"], "detail": "1 tickers behind their market's newest bar (IDX 2026-12-10)."},
    {"id": "missing_sessions", "status": "ok", "count": 0, "threshold": {"warn": 1, "fail": 10},
     "sample_tickers": [], "detail": null},
    {"id": "zero_null_ohlc", "status": "ok", "count": 0, "threshold": {"warn": 1, "fail": 5},
     "sample_tickers": [], "detail": null},
    {"id": "history_rewrites", "status": "ok", "count": 0, "threshold": {"warn": 1, "fail": 10},
     "sample_tickers": [], "detail": null},
    {"id": "price_spikes", "status": "ok", "count": 0, "threshold": {"warn": 1, "fail": 5},
     "sample_tickers": [], "detail": null},
    {"id": "sync_missed", "status": "warn", "count": 1, "threshold": {"warn": 1, "fail": 2},
     "sample_tickers": ["JCI"], "detail": "Trading days missed: JCI 1 (last 2026-12-09T10:37:00+00:00)."},
    {"id": "jobs", "status": "warn", "count": 1, "threshold": {"warn": 1, "fail": 999},
     "sample_tickers": [], "detail": null,
     "jobs": [
       {"job": "backup", "state": "failed", "started_at": "2026-12-09T17:30:00Z", "ended_at": "2026-12-09T17:31:12Z",
        "last_ok_at": "2026-12-08T17:34:40Z", "missed": false},
       {"job": "disk-check", "state": "ok", "started_at": null, "ended_at": "2026-12-10T10:30:01Z",
        "last_ok_at": null, "missed": false}
     ]}
  ]
}
```

| Check | Counts | Rule |
|-------|--------|------|
| `stale_bars` | tickers | Newest bar older than the newest bar of the same market (exchange + asset class) in scope, or no bar at all. A ticker whose last 20 stored bars all have zero volume (suspended-like) is not counted; `detail` names how many were skipped |
| `missing_sessions` | tickers | A session of its market missing between the ticker's first and last bar in the lookback window |
| `zero_null_ohlc` | tickers | A bar in the window with a null or non-positive open/high/low/close, or high < low |
| `history_rewrites` | tickers | A stored close changed by more than `DATA_HEALTH_REWRITE_PCT` (default 1%) within the window (from `price_revisions`) |
| `price_spikes` | tickers | A bar in the window whose close moved more than 40% in one day and the next bar gave at least half of that move back (log terms): a bad print or placeholder bar (#247, like TMAS 2023-05-23 in #249). An unadjusted split does not reverse and is left to `python -m app.actions check`. The newest bar has no next bar yet and is judged on the next run. `detail` names the largest move |
| `sync_missed` | trading days | The most trading days one active index missed: days whose bar cutoff plus `DATA_HEALTH_SYNC_GRACE_MINUTES` (default 60) passed with no `completed` sync job finishing after that cutoff. Samples are index codes; an index that never synced is listed with a `warn`. Capped at 10 days |
| `late_macro_series` | daily series | Seeded daily macro series (`frequency='daily'`) more than 1 expected session behind (`warn` at 1; #356). Index levels and US-clocked series count the days on which that market traded (from stored prices), so exchange holidays are not late; the others count weekdays, crypto every day. Samples are series codes |
| `obsolete_corrections` | corrections | Versioned price corrections (#350) whose upstream defect was absent on the latest spanning sync, so the entry can be retired (`warn` at 1) |
| `dividend_rewrites` | tickers | A dividend price step that was reported instead of rewritten (#372): the price ratio and the dividend formula disagree, a shift without a dividend, a split, or more tickers of one market than `DIVIDEND_REWRITE_MAX_TICKERS_<MARKET>` in one run (#381). `warn` at 1. `detail` names the reason and date per ticker. Empty while `DIVIDEND_REWRITE_ENABLED` is off and no repair was run |
| `jobs` | jobs | Scheduled server jobs that need attention (#360): the last run ended `failed`, `killed`, `timeout` or `skipped_low_disk`, the status is `unknown`, a good run is overdue (`missed`), or the free disk space is `warn` or `critical`. `warn` at 1, never `fail`. The rows are in `jobs`; the result is the same for every `index` |

- `status` is `fail` when `count >= threshold.fail`, `warn` when `count >= threshold.warn`, else `ok`. The top-level `status` is the worst one. Clients should show an unknown check `id` as it is.
- `sample_tickers` holds at most 10 entries, the worst first. `detail` is a human-readable summary or `null`.
- `jobs` is `null` on every check except `jobs` (the example leaves the `null`s out). There it holds `{job, state, started_at, ended_at, last_ok_at, missed}` per job, rows that need attention first, then by name. All times can be `null`. `state` is `running`, `ok`, `failed`, `killed`, `timeout`, `skipped_low_disk` or `unknown`; for `disk-check` it is `ok`, `warn`, `critical` or `unknown`, `ended_at` is the time of the check, and `missed` means that check is more than 48 hours old.
- The job results come from status files that `deploy/bin/job-record` writes into `JOB_STATUS_DIR`. While that setting is empty the check is left out. Once it is set, `sync-jci`, `sync-us`, `backup`, `data-jobs` and `disk-check` always have a row, `unknown` without a readable file; `sync-hk`, `sync-jp`, `sync-my`, `sync-sg`, `restore-test` and `deploy` appear once they have a file. A file with any bad value is `unknown`. Exit codes, disk sizes and paths are never returned.
- `last_run_at` is the latest finished (`completed`, `failed` or `cancelled`) sync job in scope; `null` before the first.
- The lookback window is `DATA_HEALTH_LOOKBACK_DAYS` (default 30). A market's sessions are the days on which at least half of its listings in scope have a bar, so exchange holidays are never gaps. `sync_missed` skips weekends (except for `crypto`/`fx`, which trade every day) and the dates in `MARKET_HOLIDAYS`.
- CLI: `python -m app.health check|latest [--index JCI] [--format json|kv] [--strict]`. `check` first prunes `price_revisions` older than `DATA_HEALTH_RETENTION_DAYS` (`pruned_revisions`) and clears the undo data of dividend rewrites older than `DIVIDEND_SNAPSHOT_RETENTION_DAYS` (`cleared_rewrite_snapshots`, #380); `latest` is read-only. `--format kv` prints one log line. With `--strict` the exit code is 1 on `fail` and 2 on `warn`; 3 means the index is unknown.

---

## 19. Market regime

### GET /market/regime

Daily market regime of one index (#144), stored by `python -m app.regime compute` from the index level macro series (`JCI` -> `JKSE`, `SP500` -> `SPX`, `NDX` -> `NDX100`). Read-only.

Query: `index_code` (default `JCI`, case-insensitive; `404` if unknown or without a regime series; `SP500` and `NDX` answer `404` "index ... is not onboarded yet" until their index rows exist), `version` (default the current `regime_version`; `400` if unknown), `start`, `end` (inclusive ISO dates; `400` if `start > end`). Without `start` the history covers the 365 calendar days up to `end`, or up to the latest stored day when `end` is not given (about 250 trading days); pass `start` (for example `2015-01-01`) for the full history, which is about 400 KB. `latest` is the last day of the returned window.

```json
{
  "index_code": "JCI",
  "regime_version": "1.0.0",
  "validated": false,
  "latest": {"date": "2026-12-09", "state": "bull", "raw_state": "bull", "close": 7350.12,
             "sma200": 7101.4, "sma50_slope": 41.2, "vol_pct": 38.5, "breadth": 0.56},
  "history": [{"date": "2026-12-08", "state": "bull", "raw_state": "neutral", "...": "..."}]
}
```

- Rules, in order, on day t with data up to t only: `crisis` (20-day realized vol percentile vs the trailing 252 days `vol_pct >= 90` and close below SMA200), `bear` (close below SMA200 and the 20-day change of SMA50 `< 0`), `bull_volatile` (close above SMA200 and `vol_pct >= 75`), `bull` (close above SMA200, SMA50 rising and `breadth >= 0.5`), else `neutral`.
- `raw_state` is the day's rule result; `state` flips only after 3 equal raw states in a row (hysteresis). Days before SMA200 exists are left out.
- `breadth` is the share of the index's active members closing above their own 50-day mean, `null` when fewer than 20 members have one (then `bull` uses trend and slope only). Today's members are used for all dates (survivorship bias).
- `validated` is `false` until the quant sign-off of the version (#144); until then the regime is a display badge only and not a signal bucket key.
- CLI: `python -m app.regime compute [--index JCI] [--version 1.0.0]` and `python -m app.regime validate [--index JCI] [--since 2015-01-01]`. The report (JSON) splits tagged days into `with_breadth` and `without_breadth` (state distribution and flips per year each; before breadth exists `bull` means trend and slope only, so the gates 5-60% per state and under 12 flips a year apply to `with_breadth` only), prints `series_max_gap_days`, and under `outcomes` lists per detector strategy and regime the 20-bar baseline excess in two halves (up to 2023-12-31, and from 2024-01-01) with episode-bootstrap intervals (whole confirmed-regime episodes are resampled, because signals on one date share the state), the episode count per cell, and the pre-registered verdict (interval excludes 0 with the same sign in both halves, at least 30 signals and 3 episodes per half, Bonferroni-corrected over the cells; otherwise `badge_only`). Exit 1 when a distribution or flip gate fails.

## 20. Strategy lab

### POST /lab/audit

Historical audit of a strategy made of stored, graded signals (#153). Read-only: `POST` only because the strategy is a JSON body; nothing is stored. Signals that match **any** rule form one candidate list (an event matched by two rules counts once, for the first rule).

```json
{
  "rules": [
    {"detector_id": "pocket_pivot", "bucket": {"volume_tier": ["high"]}},
    {"detector_id": "mean_reversion", "version": null, "sub_types": ["oversold"], "direction": "bullish",
     "bucket": {"trend": ["with_trend"]}}
  ],
  "index_code": "JCI",
  "liquidity_tiers": ["mid", "high"],
  "mcap_tiers": null,
  "start": "2021-01-01",
  "end": null,
  "horizon": 20,
  "exit": "invalidation",
  "max_positions": 10,
  "one_per_ticker": true,
  "seed": 0,
  "split": false
}
```

- `rules`: 1-8. `version` defaults to the registry default; `bucket` maps a detector bucket key to the allowed values (any of). `400` for a bucket key the detector does not have or a horizon it does not grade; `404` for an unknown detector or index. `start`/`end` filter the signal date (inclusive, `400` if `start > end`). `400` when more than 50,000 signals match.
- `exit`: `invalidation` uses `exit_return_pct` and exits at the invalidation bar when hit, else bar H; `horizon` uses `net_return_pct` and always exits at bar H, also for invalidated signals (no look-ahead: the slot stays busy until the return is known). Both are net of the grading fee. Signals not yet resolved for the chosen exit (ungraded, an invalidated signal whose bar H has not printed yet under `horizon`, or no stored bar on the exit date) are counted in `pending` and left out.
- Portfolio: entry at the signal-bar close, exit on the stored trading date `exit_bar` bars later (`exit_bar` = H under `exit=horizon`). Capital (start 100) is split into `max_positions` equal slots: each trade takes `equity / max_positions` (open trades at cost) and pays back `slot * (1 + return / 100)`, never below 0. Trades are taken in date order; same-day ties go by a ranking known at fire time: `liquidity_tier` (high, mid, low, then unknown), then a hash of `seed` (default 0, 0 to 2147483647) and the event id, so no ticker is always preferred and a seed reproduces a run. Exits on a date free their slot before that date's entries. A trade is skipped when every slot is busy (`skipped_capacity`) or when `one_per_ticker` and that ticker is already held (`skipped_same_ticker`). `rules[].skipped_capacity` splits the capacity skips by rule, so a UI can warn when many signals of a rule were not taken. `capped_trades` counts taken trades whose loss passed 100% of the slot (shorts) and were paid back 0.
- Equity is **realised**: it moves only on exit dates, so `max_drawdown_pct` is a floor of the mark-to-market drawdown. Bearish signals are simulated as shorts (most IDX names cannot be shorted by retail accounts; filter them out with `direction`).
- `benchmark`: buy-and-hold of the index from `first_entry` to `last_exit` (start 100; level = last index close on or before each date), with `equity` on the portfolio's equity dates. The index is `index_code`, else the index with most taken trades; `null` when that index has no level series (JCI uses `JKSE`, SP500 `SPX`, NDX `NDX100`), when no level exists on the first entry, or when any taken trade is a rates, credit or commodity ETF (TLT, IEF, HYG, GLD, SLV, USO; v1.27.1, #142). `portfolio.excess_total_return_pct` = portfolio minus benchmark total return, `null` without a benchmark.
- `all_signals` is the per-trade summary of every resolved matched signal; `taken` of the trades the portfolio took. `cagr_pct` is `null` for spans under 90 days.

```json
{
  "horizon": 20, "exit": "invalidation", "matched": 412, "pending": 9,
  "all_signals": {"n": 403, "win_rate": 0.52, "avg_return_pct": 0.61, "median_return_pct": 0.3,
                  "profit_factor": 1.21, "avg_hold_bars": 15.2},
  "taken": {"n": 288, "...": "..."},
  "portfolio": {"start_equity": 100.0, "final_equity": 131.2, "total_return_pct": 31.2, "cagr_pct": 5.6,
                "max_drawdown_pct": -11.4, "first_entry": "2021-01-12", "last_exit": "2026-11-30",
                "excess_total_return_pct": -12.5, "skipped_capacity": 101, "skipped_same_ticker": 14,
                "capped_trades": 0},
  "benchmark": {"index_code": "JCI", "series": "JKSE", "start": "2021-01-12", "end": "2026-11-30",
                "total_return_pct": 43.7, "cagr_pct": 6.4, "equity": [{"date": "2021-02-09", "equity": 101.2}]},
  "seed": 0,
  "rules": [{"rule_index": 0, "detector_id": "pocket_pivot", "detector_version": "1.0.0", "matched": 250,
             "skipped_capacity": 70, "taken": {"n": 170, "...": "..."}}],
  "equity": [{"date": "2021-02-09", "equity": 100.4, "drawdown_pct": 0.0}],
  "monthly": [{"year": 2021, "month": 1, "return_pct": 0.0, "trades": 0}],
  "trades": [{"event_id": 1, "symbol": "BBCA", "rule_index": 0, "detector_id": "pocket_pivot",
              "sub_type": "pocket_pivot", "direction": "bullish", "entry_date": "2021-01-12",
              "exit_date": "2021-02-09", "exit_bar": 20, "return_pct": 0.4}],
  "trades_truncated": false
}
```

- `split` (default `false`, #284): when `true`, the response also carries `split: {dev_end: "2023-12-31", test_start: "2024-01-01", dev, test}`, where `dev` is the same audit limited to signals dated up to 2023-12-31 and `test` the same audit from 2024-01-01 on (the dev/test split of the walk-forward audit, #187). Each half has the full response shape without a nested `split` and runs its own portfolio, so each starts at 100 and its benchmark covers its own dates. `start`/`end` still apply (`dev` is `null` when `start` is after 2023-12-31, `test` is `null` when `end` is before 2024-01-01). The top level is still the whole window. `split` is `null` when not requested. Use it to check that a rule set tuned on the dev half holds on the test half; a result that only works in-sample is a fit, not an edge.
- `monthly` lists every month from the first entry to the last exit (`return_pct` from month-end realised equity; `trades` = exits in the month). `trades` holds the last 2,000 taken trades (`trades_truncated` when more).
- Example numbers above are illustrative only.

### GET /lab/shadow

Live detector leaderboard with a shadow paper portfolio per detector (#154). Read-only, computed on request from stored signals, outcomes and prices.

Query: `horizon` (default each detector's default horizon; a detector that does not grade it shows no live signals), `index_code` (`404` if unknown), `window_days` (default 90, 7-730), `min_trades` (default 30, the `low_sample` cut used elsewhere), `max_positions` (default 10, slots of the paper portfolio as in `POST /lab/audit`), `as_of` (ISO date `YYYY-MM-DD`, end of the rolling window, default today; `400` if it is not a real date).

- **Live** signal: stored within 5 calendar days (`live_lag_days`) of its signal date, i.e. found by the daily scan; signals a later backfill stored are left out. Default detector versions only.
- Each live signal is re-priced from when it was **seen**: entry at the **open** of the first stored bar after the local date (ticker timezone) of `created_at` (the scan runs after the close, so the next open is the first executable fill; the close when the open is missing), exit at the close of the graded exit bar (invalidation bar or bar H), less the grading fee. Both prices are read from the same stored bar series, so a later split adjustment of the history does not change the return. A signal resolved on or before that entry bar gives no trade and is counted in `resolved_before_entry`. `avg_lag_bars` is the mean number of bars from the signal bar to that entry.
- `window_expectancy_pct`: mean re-priced return of live trades whose exit date is in `(as_of - window_days, as_of]`; `window_graded_expectancy_pct` is the same trades at the graded (signal-close) entry, for comparison.
- `window_index_return_pct`: mean return of the ticker's home index over the same holding periods (last index close before the entry date to the index close on the exit date, from the macro level series `JKSE`/`SPX`/`NDX100`); `window_excess_pct`: mean of trade return minus the direction-signed index return; `window_index_trades` = trades with an index level (both `null` when 0). Trades in a rates, credit or commodity ETF never get an index return (v1.27.1, #142).
- `status`: `below_zero` when `window_expectancy_pct < 0` with at least `min_trades` trades, `above_zero` when it is 0 or more, `low_sample` under `min_trades`, `no_live_data` without trades in the window. These describe the sign of the mean, not a significance test.
- `paper`: all live trades since the first one (not windowed), realised equity as in `POST /lab/audit`.
- Rows are sorted by `window_expectancy_pct`, highest first, then detectors without one.

```json
{
  "as_of": "2026-12-11", "window_days": 90, "min_trades": 30, "live_lag_days": 5, "index_code": null,
  "detectors": [
    {"detector_id": "pocket_pivot", "detector_version": "1.0.0", "live_signals": 42, "pending": 9,
     "resolved_before_entry": 2, "window_trades": 31, "window_expectancy_pct": 0.84,
     "window_graded_expectancy_pct": 1.02, "window_index_return_pct": 0.61, "window_excess_pct": 0.23,
     "window_index_trades": 31, "window_win_rate": 0.55, "avg_lag_bars": 1.0, "status": "above_zero",
     "paper": {"trades": 28, "final_equity": 102.3, "total_return_pct": 2.3, "max_drawdown_pct": -1.9,
               "first_entry": "2026-12-12",
               "equity": [{"date": "2026-12-20", "equity": 100.1, "drawdown_pct": 0.0}]}}
  ]
}
```

Example numbers are illustrative only.

---

## 21. Calendar events

### GET /calendar/events

Earnings dates per ticker and central-bank meeting dates, for chart markers (#282). Read-only; the data is filled by `python -m app.calendar_events sync` (daily data-jobs timer).

**Query Parameters:**
| Name | Type | Default | Description |
|------|------|---------|-------------|
| symbol | string | null | Add this ticker's earnings dates (`404` for an unknown ticker). Without it only central-bank events are returned |
| from | date | null | First event date, inclusive |
| to | date | null | Last event date, inclusive (`400` if `from > to`) |
| kinds | string | all | Comma-separated: `earnings`, `fomc`, `boj`, `bi_rdg` (`400` for an unknown kind) |
| as_of | datetime | null | Replay the calendar as known at this instant (ISO 8601; no zone means UTC). Default: the current calendar |
| limit | int | 500 | 1-2000 rows, oldest first |

**Response:**
```json
{
  "total": 2,
  "data": [
    {"kind": "bi_rdg", "symbol": null, "event_date": "2026-12-16", "starts_on": "2026-12-15",
     "status": "scheduled", "source": "bi", "source_url": "https://www.bi.go.id/en/",
     "first_seen_at": "2026-12-11T03:00:00+00:00", "superseded_at": null},
    {"kind": "earnings", "symbol": "BBCA", "event_date": "2027-01-26", "starts_on": null,
     "status": "scheduled", "source": "yahoo", "source_url": null,
     "first_seen_at": "2026-12-11T03:00:00+00:00", "superseded_at": null}
  ]
}
```

- `event_date` is the earnings date in the ticker's exchange time zone, or the **decision day** (last day) of a meeting; `starts_on` is the first day of a two-day meeting. `status`: `reported` when Yahoo has the reported EPS for that date, else `scheduled` (a company-confirmed date or Yahoo's estimate; Yahoo does not say which).
- **No look-ahead.** A stored date is never edited. When a source moves a date that has not passed yet, the old row gets `superseded_at` and the new date is added with its own `first_seen_at`. Past dates and `reported` rows are never retired. The default response omits superseded rows; with `as_of`, a row is returned when `first_seen_at <= as_of` and it was not superseded by then. Dates first stored by a later sync have a `first_seen_at` of that sync, so `as_of` before the first sync returns nothing: what the source said earlier cannot be rebuilt.
- Sources: Fed (FOMC, public domain, https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm, 2021 on), Bank of Japan (monetary policy meetings, copying allowed with credit to the Bank of Japan and not for commercial use, https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm, the years that page lists, currently 2026-2027), Bank Indonesia (RDG monthly meetings, from BI's yearly announcement; bi.go.id is not reachable from the server, so the list is kept in code and covers 2026 until BI publishes the next year), Yahoo (earnings dates via yfinance; Yahoo's terms allow personal use only, the same limit as the price data). Coverage is what the sources list: Yahoo returns the last 16 earnings dates and the next one.

---

## Implementation Notes for Backend

### Route Prefix
All public API routes are under `/api/v1`, except utility routes `/` and `/health`.

### CORS
Allow origins from `http://localhost:3000` for local development.

### Key Metrics Snapshot
`GET /tickers/{symbol}` should return the latest key metrics record by `observation_date`.

### Chart Aggregation
`GET /tickers/{symbol}/chart` merges rows from `prices` and `technical_indicators` by date.

### Sync Status Compatibility
Keep API status contract stable: normalize legacy DB status `running` to `in_progress`.

---

## Implementation Notes for Frontend

### Environment Variable
- Local development: `NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1`. The browser calls the backend directly, and every endpoint is available.
- Container and production: `NEXT_PUBLIC_API_URL=/api/v1` (set at build time). The browser calls the Next.js server, which proxies to `BACKEND_INTERNAL_URL` (runtime, e.g. `http://backend:8000`; optional `BACKEND_PROXY_TIMEOUT_MS`, default 60000). The backend itself is not published.

### Frontend proxy rules (`frontend/src/app/api/[...path]/route.ts`)
- `GET` and `HEAD` on `/api/v1/*` are forwarded.
- Writes are forwarded only for user data, on an anchored method + path allow-list: `POST /watchlists`, `PATCH`/`DELETE /watchlists/{id}`, `POST /watchlists/{id}/items`, `DELETE /watchlists/{id}/items/{symbol}`, `POST /journal/trades`, `PATCH`/`DELETE /journal/trades/{id}`, and the read-only `POST /lab/audit`. A forwarded write must:
  - come from the same origin: `Origin` (or `Referer` when `Origin` is missing) must match the request host (`Host`, or `X-Forwarded-Host` behind the tunnel), else `403`;
  - carry an `application/json` body for `POST`/`PATCH` (`DELETE` has none), else `415`;
  - be at most 16 KB, measured on the bytes read rather than `Content-Length`, else `413`.
  Upstream redirects are not followed for writes.
- Every other write, and `PUT`/`OPTIONS`, returns `405` with `{ "detail": ... }` and `Allow: GET, HEAD` until the backend has an admin token. So `POST /sync/start`, `POST /sync/stop`, `POST /indexes`, `PATCH /indexes/{id}`, `DELETE /indexes/{id}` and the `/sync/*` admin routes are unavailable through the proxy, and the UI shows them as disabled (`NEXT_PUBLIC_ADMIN_ACTIONS` overrides this).
- Paths outside `/api/v1` (`/docs`, `/openapi.json`, `/health`) and `.`/`..` segments return `404`.
- If the backend is unreachable the proxy returns `502 { "detail": "Backend unavailable" }`; on timeout it returns `504`.
- Only allow-listed headers are forwarded. Request: `accept`, `accept-language`, `if-none-match`, `if-modified-since`. Cookies, `Authorization` and the Cloudflare Access JWT never reach the backend. Response: `content-type`, `cache-control`, `etag`, `last-modified`, `expires`, `content-language`.

### Key Integrations
- Hero: `GET /stats`
- Sync controls: `POST /sync/start`, `GET /sync/progress`, `POST /sync/stop`
- Ticker list: `GET /tickers`
- Ticker details + chart: `GET /tickers/{symbol}`, `GET /tickers/{symbol}/chart`
- Divergences: `GET /charts/{ticker_symbol}/divergences`, `GET /screener/divergences`
- Triangles: `GET /charts/{ticker_symbol}/triangles`, `GET /screener/triangles`

---

## Changelog

| Version | Date | Changes |
|---------|------|---------|
| 1.36.1 | 2026-12-23 | No shape change (#72): `/charts/{ticker_symbol}/divergences` and `/screener/divergences` now also mark an event invalidated when its signal bar closes below `invalidation_level`. Before, only later candles counted, so a new signal could be listed as valid below its own level. The levels, stored signals and ratings are unchanged. |
| 1.36.0 | 2026-12-22 | Additive (#360): `GET /health/data` gets the check `jobs` (results of the scheduled server jobs) and every check gets the field `jobs`, `null` on the other checks. The check is left out while `JOB_STATUS_DIR` is not set. |
| 1.35.3 | 2026-12-22 | CLI only (#380): `python -m app.health check` also prints `cleared_rewrite_snapshots`. No endpoint changes. |
| 1.35.2 | 2026-12-22 | No shape change (#381): the `dividend_rewrites` data-health check now reports tickers held by a limit per market, not per run over all markets. |
| 1.35.1 | 2026-12-22 | Corporate actions `history` and `python -m app.actions check` (#372): a jump by the split ratio in the last 20 traded bars before the ex-date now also reads as `unadjusted` (PRDA, split 2026-12-18, jump at 2026-12-10). Same fields. |
| 1.35.0 | 2026-12-18 | Additive (#355): `inactive_ticker_count` on audit stats and market rating items, `provisional_close_count` on market rating items, and `market_inactive_ticker_count` / `market_provisional_close_count` beside the other `market_*` fields. Open signals on stocks that stopped trading now count in the market ratings. |
| 1.34.0 | 2026-12-18 | Additive (#354): `same_day_count`, `same_day_share` and `market_wide` on `signals[]` of `GET /signals/confluence`, on `GET /alerts/signals` items and in webhook payloads; `market_wide_move` on confluence items. Information only: no rating or order changes. |
| 1.33.0 | 2026-12-17 | `GET /health/data`, additive (#372): new `dividend_rewrites` check, listed last. Clients already show unknown check ids as they are. |
| 1.32.0 | 2026-12-16 | Additive (#351, #352, #353): new per-market, per-direction calendar-block ratings from `signal_market_ratings` exposed alongside legacy `edge_status` on `GET /detectors` (`strategies[].market_ratings`), `GET /signals/confluence`, `GET /screener/divergences`, `GET /screener/triangles`, `GET /tickers/{symbol}/signals/history`, `GET /signals/{event_id}/similar`, and `GET /alerts/signals` (`rating_market`, `rating_market_label`, `market_edge_status`, `profit_status`, `actionable`, `info_only`, `market_sample_count`, `block_count`, `block_unit`, `market_avg_net_return_pct`, `net_ci_low`, `net_ci_high`, `market_avg_excess_return_pct`, `market_excess_ci_low`, `market_excess_ci_high`, `stock_avg_return_pct`). Detail rows (`bucket_key != "all"`) always store `actionable=false`; `similar_summary` and `GET /signals/{event_id}/similar` read rating fields from the whole-strategy row only. New `actionable_only` filter on `GET /signals/confluence`, `GET /alerts/signals`, and webhook subscriptions (`--actionable-only`); existing subscriptions unchanged. |
| 1.31.0 | 2026-12-14 | `GET /signals/confluence` (#340), **breaking**: the score failed its holdout (#221), so `items[].score` is `null` on every row and `items[].score_reason` is `"ranking not validated"` (still `"no proven signal"` where it was). New `items[].agreement_count`. Rows sort by `agreement_count` desc, `components.freshness` desc, `symbol`, with `"no proven signal"` rows last. The `min_score` query parameter is removed (ignored if sent). |
| 1.30.0 | 2026-12-14 | `GET /signals/confluence` (#331), **breaking for `score` nullability**: `items[].score` is now `float \| null` and `items[].score_reason` (`string \| null`, additive) is `"no proven signal"` when a ticker has only `no_edge` signals (or no signals) in `direction` (`unproven` keeps a numeric score; all five `components` remain). Null-scored rows sort last (by `symbol`) and are excluded by the new optional `min_score` query parameter. |
| 1.29.0 | 2026-12-14 | Additive (#221): `GET /detectors` strategies gain `edge_window_bars` and `half_edge_bars` computed via `decay_clock` over the same pooled `scope="ALL"` horizon stats already returned in `track_record` (`null` when every non-`low_sample` horizon has `baseline_excess_pct <= 0` or no stats exist). |
| 1.28.0 | 2026-12-12 | Additive (#324): every row of `GET /screener/divergences` and `GET /screener/triangles` adds `expectancy_pct`, the net expectancy of the same 20-bar home-index stats row that sets its `edge_status` (`null` without one), so the badge and its "avg" come from one scope. The confluence `signals[].expectancy_pct` description now says home index, as it has been since v1.27.3. |
| 1.27.3 | 2026-12-12 | Stricter home scope (#318, quant review of #320): a ticker whose home index scope has no stats row is now `unproven` in screener rows, confluence and alerts, and gets empty similar-bucket stats in the ticker signal history, instead of borrowing the pooled `ALL` row. `ALL` is read only for a listing without a home index. The on-the-fly bootstraps in the ticker signal history and partial-bucket summaries use the per-group seed of v1.27.2. No field changes. |
| 1.27.2 | 2026-12-12 | Edge labels per home index (#318) with a per-row bootstrap seed (#319). Screener rows, confluence signals and alerts take `edge_status` (and the confluence CI low, expectancy and decay clock) from the ticker's home index scope, falling back to `scope="ALL"` only when that scope has no row; the ticker signal history already did. Each `signal_bucket_stats` row now bootstraps from its own seed (detector, version, bucket, horizon), so identical events give identical CIs across runs and scopes. CI values change at the next stats rebuild; no field changes. |
| 1.27.1 | 2026-12-12 | US ETFs holding rates, credit or commodities (TLT, IEF, HYG, GLD, SLV, USO; `ETF_UNDERLYING` in `app/markets.py`) are measured against no equity index (#142, Mirabel's review of #316): `rs_breakout` gets no index close for them so it emits no signal; `POST /lab/audit` returns `benchmark: null` (and `null` excess) when any taken trade is one of them; `GET /lab/shadow` gives their trades no index return. Equity ETFs keep the S&P 500. No field changes. |
| 1.27.0 | 2026-12-12 | `GET /health/data`, additive (#247): new `price_spikes` check (one-day close move over 40% that the next bar reverses by at least half; warn 1, fail 5), listed after `history_rewrites`. Clients already show unknown check ids as they are. |
| 1.26.1 | 2026-12-12 | Edge gate baseline is a past-only rolling **mean** (#302 reopen): the arithmetic mean of the ticker's H-bar simple returns ending before the signal date, same 504-return window, at least 60, same strictly-before-D lookup. The v1.26.0 median sat below the mean on right-skewed IDX returns, so longs got a free excess and shorts a penalty. `baseline_excess_pct`, its CI and `edge_status` change at the next stats rebuild; no field changes. |
| 1.26.0 | 2026-12-12 | Edge gate baseline without look-ahead (#302). `baseline_excess_pct` and its CI (so `edge_status`) now measure each signal against the median of that ticker's H-bar returns that end before the signal date, over the last 504 returns with at least 60 required. Before, the baseline was the full-history arithmetic mean. Values change at the next stats rebuild; no field is renamed or removed. `GET /signals/confluence`: new `signals[].expectancy_pct`, the absolute net expectancy of the strategy bucket at the default horizon, shown next to `edge_status`. Additive. |
| 1.25.0 | 2026-12-11 | `GET /calendar/events` (#282): earnings dates per ticker and FOMC, BoJ and BI meeting dates, with `as_of` replay so past calendars have no look-ahead. Additive. Written after 1.24.0 (#284). |
| 1.24.0 | 2026-12-11 | `POST /lab/audit` (#284): optional `split` returns the audit of the dev half (to 2023-12-31) and the test half (from 2024-01-01) next to the whole-window result; new response field `split` (`null` unless requested). Additive. |
| 1.23.0 | 2026-12-11 | `GET /lab/shadow` (#273), **breaking for status values**: `status` `positive`/`negative` renamed `above_zero`/`below_zero`; `min_trades` default 10 -> 30; live entry at the T+1 open instead of the close; new `resolved_before_entry`, `window_index_return_pct`, `window_excess_pct`, `window_index_trades`; the paper portfolio uses the #272 tie-break. |
| 1.22.0 | 2026-12-11 | `POST /lab/audit` (#272): index buy-and-hold `benchmark` over the same dates and `portfolio.excess_total_return_pct`; same-day ties ranked by `liquidity_tier`, then a seeded hash of the event id (new optional `seed`, echoed), instead of by symbol; `rules[].skipped_capacity`; `portfolio.capped_trades`. Additive. |
| 1.21.2 | 2026-12-11 | `GET /lab/shadow` fix (#270): the live exit price is the stored close of the graded exit bar instead of one rebuilt from the signal's stored `entry_price`, so a split-adjusted price history no longer mixes units. No shape change. |
| 1.21.1 | 2026-12-11 | `POST /lab/audit` fix (#269): with `exit=horizon` every trade exits at bar H, including invalidated signals (they used to free their slot at the invalidation bar while booking the bar-H return: look-ahead). Invalidated signals without a bar-H return yet count as `pending`. No shape change. |
| 1.21.0 | 2026-12-11 | New `GET /lab/shadow` (#154): live detector leaderboard. Rolling live expectancy per detector from signals the daily scan stored (re-priced from the first bar after they were seen), `negative` flag below 0, and a shadow paper portfolio per detector. Read-only. |
| 1.20.0 | 2026-12-11 | New `POST /lab/audit` (#153): strategy lab. Combines detector rules (bucket, sub-type, direction filters) plus index, tier and date filters over stored graded signals and returns per-trade stats, a slot-based realised equity curve with drawdown, a monthly return table and the taken trades. Read-only. |
| 1.19.2 | 2026-12-11 | `GET /fx/rates` (#256): the USD to USD identity rate is dated (newest observation used, or the newest stored FX observation when it is the only quote) instead of a null `date`/`as_of` and no `dates` entry. Same fields. |
| 1.19.1 | 2026-12-11 | Corporate actions `history` and `python -m app.actions check` (#249): zero-volume bars are skipped when comparing closes around a split ex-date. A flat placeholder bar on the ex-date (TMAS 2023-05-23) no longer reads as `unadjusted`. Same fields. |
| 1.19.0 | 2026-12-11 | `GET /market/regime` (#255): without `start` the history is now the last 365 calendar days (up to `end` or the latest stored day) instead of the full history since 2015 (about 411 KB); pass `start` for more. `SP500`/`NDX` before onboarding answer `404` with "not onboarded yet" instead of "unknown index". Same fields. |
| 1.18.2 | 2026-12-11 | `GET /fx/rates` (#247): `quote` is accepted as an alias of `quotes` (it was silently ignored, so all pairs came back), and `date` without a requested date is now the newest observation used instead of `null`. Same fields. |
| 1.18.1 | 2026-12-10 | Data health `stale_bars`: tickers with zero volume on their last 20 bars (suspended-like) are no longer counted, only named in `detail`. On prod, 74 of the 87 IDX tickers behind on 2026-12-10 were such names, whose flat filler bars the source posts a day late. Response shape unchanged. |
| 1.18.0 | 2026-12-10 | Market regime (#144), additive: `GET /market/regime` (section 19); macro series gain the index levels `JKSE`, `SPX`, `NDX100`. |
| 1.17.0 | 2026-12-10 | Added `GET /tickers/{symbol}/actions` (#192): stored dividends and splits, with a per-split `history` check of the stored price scale. Additive only. |
| 1.16.0 | 2026-12-10 | Added `GET /signals/compare` (#188): two versions of a detector side by side per horizon, with `b - a` diffs of baseline excess and win rate. Additive only. |
| 1.15.0 | 2026-12-10 | Confluence `fundamentals` (#233): a missing ROE or P/BV now scores 0.5 instead of being dropped from the mean, so the scores of rows with `missing:["pbv"]` or `["roe"]` move toward the middle. `key_metrics.pbv` is no longer stored when Yahoo's book value is in another currency than the price (USD-reporting IDX names) or when it is above 1000. |
| 1.14.0 | 2026-12-10 | Data health (#193, #226), additive: `GET /health/data?index=` with the `stale_bars`, `missing_sessions`, `zero_null_ohlc`, `history_rewrites` and `sync_missed` checks (section 18). |
| 1.13.0 | 2026-12-10 | Screener market filters (#148), additive: `GET /screener/fundamentals`, `GET /screener/fundamentals/coverage`, `GET /screener/divergences` and `GET /screener/triangles` accept `exchange` and `asset_class` (comma-separated, case-insensitive, unknown -> `400`, same as `GET /tickers`). Rows of the three screeners gain `exchange`, `currency`, `asset_class`. |
| 1.12.0 | 2026-12-10 | Macro series and FX rates (#143), additive: `GET /macro/series`, `GET /macro/series/{code}`, `GET /fx/rates` (USD, IDR, SGD, HKD, MYR, JPY cross rates from daily Yahoo closes, for the currency toggle of #148). |
| 1.11.0 | 2026-12-10 | `GET /signals/summary` (#189): optional `liquidity_tier` and `mcap_tier` filters (terciles frozen on each event at fire time, point-in-time) and a `tiers` field echoing them. Additive; bucket hashes unchanged. |
| 1.10.1 | 2026-12-10 | Market time (#141), no shape change: bar finality uses the listing's IANA timezone and market cutoff (DST-safe), `crypto`/`fx` bars are final only after their local day ends, and price rows now return `0` (not `null`) for a stored zero volume or price field. |
| 1.10.0 | 2026-12-10 | Added `GET /signals/confluence` (#151): per-ticker confluence score (edge, agreement, freshness, liquidity, fundamentals) over live pending signals, with a per-strategy decay clock (`edge_window_bars`, `half_edge_bars`). Additive only. |
| 1.9.0 | 2026-12-10 | Multi-market schema (#140). Additive: ticker list/detail rows gain `exchange`, `currency`, `asset_class`, `timezone`, `canonical_id`; index responses gain `exchange`, `currency`, `timezone`, `asset_class`; `POST /indexes` accepts them (`PATCH` all but `exchange`), `POST /sync/init-index` accepts `exchange`. Ticker path parameters accept `EXCHANGE:SYMBOL`. `GET /tickers?index=` filters by index membership; new `exchange` and `asset_class` list filters. Signal outcomes are graded with a per-market cost profile (IDX 40 bps unchanged). |
| 1.8.0 | 2026-12-10 | Edge gate (#186), additive only: `AuditStats` gains `baseline_excess_ci_low`, `baseline_excess_ci_high` (95% cluster-bootstrap CI of `baseline_excess_pct`) and `edge_status` (`edge` \| `no_edge` \| `unproven`). `GET /detectors` adds `edge_status` per detector version and per strategy (20-bar default horizon). Every row of `GET /screener/divergences` and `GET /screener/triangles` adds `edge_status` from its strategy's 20-bar `scope="ALL"` stats (triangles in `potential` state are `unproven`). The backend does not filter rows. |
| 1.7.0 | 2026-12-10 | Added the authenticated agent endpoint `GET /alerts/signals` (#155). Additive only; webhook payloads are documented in docs/ALERTS_API.md. |
| 1.6.1 | 2026-12-10 | Frontend proxy forwards watchlist and trade-journal writes on an anchored allow-list, with same-origin (`403`), JSON-only (`415`) and 16 KB body (`413`) checks (#190, #191). No backend change. |
| 1.6.0 | 2026-12-10 | Added the trade journal (#191): `GET/POST /journal/trades`, `GET/PATCH/DELETE /journal/trades/{trade_id}`, `GET /journal/summary`. Additive only. |
| 1.5.0 | 2026-12-10 | Added the fundamentals screener (#194): `GET /screener/fundamentals` and `GET /screener/fundamentals/coverage`. Additive only; `GET /screener` is unchanged. |
| 1.4.0 | 2026-12-10 | Added watchlist endpoints (#190): `GET/POST /watchlists`, `GET/PATCH/DELETE /watchlists/{watchlist_id}`, `POST /watchlists/{watchlist_id}/items`, `DELETE /watchlists/{watchlist_id}/items/{symbol}`. Additive only. |
| 1.3.1 | 2026-12-09 | Added `avg_traded_value_20d` (20-day median `close * volume`) to each row of `GET /screener/divergences` and `GET /screener/triangles`, and echoed the applied `min_traded_value` in both screener responses (#174). |
| 1.3.0 | 2026-12-09 | Added read-only signal history and detector registry endpoints (#133): `GET /detectors` (with per-detector/per-strategy `maturity` and measured `track_record` from `signal_bucket_stats`; divergence `BULLISH_AGGRESSIVE` and `BULLISH_EMERGING` marked `experimental`), `GET /tickers/{symbol}/signals/history`, `GET /signals/summary`, and `GET /signals/{event_id}/similar`. |
| 1.2.10 | 2026-12-09 | `GET /sync/progress` now returns `200 {"status": "idle"}` (no job fields) when `sync_id` is omitted and no sync job is active, instead of `404` (#126). Explicit unknown `sync_id` still returns `404`. |
| 1.2.9 | 2026-12-09 | Added optional `min_traded_value` query parameter (20-day median `close * volume`) to `GET /screener/divergences` and `GET /screener/triangles` (#128). |
| 1.2.8 | 2026-12-09 | Input length validation (#54): `POST /indexes`, `PATCH /indexes/{index_id}`, and `POST /sync/init-index` now enforce `max_length` matching the DB columns (`code` <= 20, `name` <= 255, `yfinance_suffix` <= 10) and return `422` instead of `500` on over-length strings; `routers/sync.py` writes aware UTC `completed_at` timestamps. |
| 1.2.7 | 2026-12-08 | No shape or behaviour change. Product decision (#72): confirmed divergences stay invalidated on the first low (`p1.low`), not `p2.low`; this closes the open question noted in 1.2.2. |
| 1.2.6 | 2026-12-08 | Documentation catch-up for #85 (shipped in PR #96): `GET /prices/{symbol}/latest` `data.open`, `data.high`, `data.low` and `data.volume` are nullable (the OpenAPI schema already says so); `close` stays required. |
| 1.2.5 | 2026-12-08 | `GET /` `version` (and OpenAPI `info.version`) now follows the `APP_VERSION` build-time env var baked into release images (`X.Y.Z` on release tags, `sha-<short>` on `master` edge builds, `0.0.0.dev0` locally) instead of staying pinned at `1.1.0` (#58). No response shape change. |
| 1.2.4 | 2026-12-08 | Divergence buckets fix (#51): default `confirmed_right_max` lowered from `5` to `4` (below `pivot_left_window=5`), added `confirmed_right_max < pivot_left_window` validation (400 on violation), and emerging events for historical pivots now report their real right count instead of a fixed `5`. |
| 1.2.3 | 2026-12-08 | Divergence look-ahead fix (#50): `confirmation_timestamp` and `signal_timestamp` are now stamped at the confirming bar (`p2 + confirmation_degree`) while `trough_timestamp` stays at `p2.date`. No schema or field shape changes. |
| 1.2.2 | 2026-12-07 | No shape or behaviour change. Documentation fix: divergence events are invalidated by a later candle with `low < invalidation_level` (strict), as the code and section 7 already say; the `low <= invalidation_level` wording in rows 1.0.4 and 1.1.0 is superseded. Whether `p1.low` is the right level for confirmed events is an open product question (#72). |
| 1.2.1 | 2026-12-07 | No shape changes. The sync now fills ticker `name`/`sector`/`industry` and a daily `key_metrics` row from Yahoo Finance (units documented under `GET /tickers/{symbol}`). A ticker with no source data on a first or full sync now counts in `failed_tickers` (`NoPriceDataError`). |
| 1.2.0 | 2026-11-15 | Sync runs in a separate worker process (`python -m app.sync`), never in the API. `POST /sync/start` now returns `409` when a sync for the index is active, `400` for a bad `start_date` and `500` if the worker can't start; `sync_id` gains a random suffix. `GET /sync/progress` adds `progress.failed_tickers`. Today's bar is stored only after the IDX close (configurable). |
| 1.1.1 | 2026-11-15 | `GET /health` now checks the database and returns `503` with `{status: unhealthy}` when it is unavailable. `GET /` reports the backend package version (`1.1.0`). Fixed route order so `GET /indicators/available-types` is no longer shadowed by `/indicators/{ticker_symbol}`. No request or response shape changes otherwise. |
| 1.1.0 | 2026-04-28 | Stable triangle feature release: Full documentation of `/charts/{ticker_symbol}/triangles` and `/screener/triangles` endpoints with triangle-type (symmetrical, ascending, descending), state (potential, breakout), direction (bullish, bearish), confidence progression (1-2+ closes), volume ratio, and all supporting query parameters. Triangle detection is on-demand from existing `prices` data (no schema changes). Frontend integration complete with ticker chart overlays and screener mode switching. Also aligned invalidation logic across screener and chart divergence endpoints: backend now uses `low <= invalidation_level` (was `close`), emerging events are now checked for invalidation alongside aggressive, chart endpoint (`/charts/{ticker_symbol}/divergences`) now supports `include_invalidated` param and returns `is_invalidated` per row and `include_invalidated` in response envelope to match screener behavior. Frontend TickerChart now uses server-provided `is_invalidated` instead of client-side duplicate logic. |
| 1.0.7 | 2026-04-18 | Added optional `breakout_relaxed` query param to triangle endpoints (`/charts/{ticker_symbol}/triangles`, `/screener/triangles`) to use lower breakout buffer and increase breakout sensitivity. Also fixed triangle formation validation window so boundary fitting excludes most recent bars; this enables valid breakout detection instead of suppressing breakout states. |
| 1.0.6 | 2026-04-18 | Added triangle credibility metrics to triangle event payloads: `upper_touch_count`, `lower_touch_count`, and `total_touch_count` for both ticker and screener triangle endpoints. |
| 1.0.5 | 2026-04-17 | Added triangle pattern APIs: `GET /charts/{ticker_symbol}/triangles` and `GET /screener/triangles` with triangle-type/state/direction filters, confidence scoring, breakout close count progression, and volume-ratio confidence bonus semantics. Documented index filter behavior (`404` on unknown `index_code`). |
| 1.0.4 | 2026-04-15 | Tightened aggressive invalidation rule: events are now invalidated when any later candle prints `low <= invalidation_level` (equal lows now invalidate). |
| 1.0.3 | 2026-04-15 | Added screener audit mode via `include_invalidated` query param on `/screener/divergences`; response now includes `include_invalidated` and per-row `is_invalidated` to support invalidated aggressive signal review. |
| 1.0.2 | 2026-04-14 | Added `indicators.macd_modes` (SMA/EMA payload map) to `/tickers/{symbol}/chart` so clients can switch MACD mode locally without refetching; `indicators.macd` remains the selected/fallback MACD payload. |
| 1.0.1 | 2026-04-14 | Added selectable MACD mode support with chart query param `macd_ma_type` (default `sma`), documented `macd.ma_type` response field, expanded indicator type docs (`macd_sma`, `macd_ema`), and added `/sync/migrate-macd` for legacy MACD migration/backfill workflows. |
| 1.0.0 | 2026-04-10 | First stable contract release. Consolidated all implemented endpoints in docs (`/prices/*`, `/indicators/*`, sync operational routes), aligned ticker details with `industry`, documented screener dual response modes, and formalized sync status normalization (`running` -> `in_progress`). |
| 0.2.6 | 2026-04-10 | Added configurable divergence detection parameters: `pivot_left_window`, `confirmed_right_min`, `confirmed_right_max`, `aggressive_right_min`, `aggressive_right_max` to `/charts/{ticker_symbol}/divergences` and `/screener/divergences`. Added `confirmation_degree` field to divergence event responses. Events now return full structure with `p1`, `p2`, `color_hex`, `line_style`, and `action` fields. |
| 0.2.5 | 2026-04-10 | Aligned docs to implementation: `/sync/start` query params, ticker pagination defaults (`offset`/`skip`, `limit=50`, sorting), ticker error format (`detail`), chart defaults (`range=ALL`, expanded MA defaults), root version (`0.2.0`), and documented divergence endpoints (`/charts/{ticker_symbol}/divergences`, `/screener/divergences`). Standardized examples to `JCI`. |
| 0.2.4 | 2026-04-06 | Added `yfinance_suffix` field to indexes. Added `code` field to `PATCH /indexes/{index_id}` to allow updating index code. Updated all index responses to include `yfinance_suffix`. |
| 0.2.3 | 2026-04-06 | Removed duplicate `GET /indexes` from stats router (now only available under indexes router). Index management is consolidated in the `/indexes` endpoints. |
| 0.2.2 | 2026-04-06 | Implemented full Index CRUD API: `GET /indexes`, `GET /indexes/{index_id}`, `POST /indexes`, `PATCH /indexes/{index_id}`, `DELETE /indexes/{index_id}` with soft/hard delete support. Updated response format to include `ticker_count`, `last_synced_at`, `created_at`. Removed assumption notes as endpoints are now implemented. |
| 0.2.1 | 2026-04-06 | Documented frontend assumption for `POST /indexes` and `DELETE /indexes/{index_code}`; assumed response envelope matches `GET /indexes`. |
| 0.2.0 | 2026-04-02 | Added `/indexes` and `/screener` endpoints, added `industry` field to tickers, expanded key_metrics (pbv, dividend_yield, roe), added `sync_id` and `estimated_remaining_seconds` to sync progress, renamed `ma` to `ma_periods`, added `range` to chart response. |
| 0.1.1 | 2026-04-02 | Simplified sync endpoints, nested price/indicators in chart, streamlined ticker details. |
| 0.1.0 | 2026-04-01 | Initial contract. |
