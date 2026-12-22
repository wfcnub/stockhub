# StockHub Database Design (v1.22.1)

> **Source of Truth** - This document defines the database schema. The engine is **PostgreSQL 18 only** (SQLite is no longer supported). The schema is created and changed **only through Alembic migrations** in `backend/migrations/` (`uv run alembic upgrade head`); the SQLAlchemy models in `backend/app/models/` must match the latest revision, which `alembic check` verifies in the tests.

---

## Overview

StockHub uses a relational schema optimized for financial time-series workloads. **Key Metrics** are modeled as a time-series table to track valuation changes over time (not just the latest snapshot). The v1.1.0 documentation pass confirms alignment with active ORM models, including per-ticker sync health in `sync_status`, full OHLCV history in `prices`, indicator overlays in `technical_indicators`, batch workflow progress in `sync_jobs`, and on-demand triangle pattern detection from existing `prices` data.

---

## Entity Relationship Diagram

```
┌─────────────────┐
│     indexes     │
├─────────────────┤
│ id (PK)         │
│ code            │
│ name            │
│ ticker_count    │
│ is_active       │
│ last_synced_at  │
│ created_at      │
└────────┬────────┘
         │
         │ 1
         │
    ┌────┴──────────────────────────┐
    │                               │
    │ *                             │ *
    ▼                               ▼
┌─────────────────┐         ┌───────────────────┐
│    tickers      │         │    sync_jobs      │
├─────────────────┤         ├───────────────────┤
│ id (PK)         │         │ id (PK)           │
│ symbol          │         │ sync_id           │
│ name            │         │ index_id (FK)     │
│ index_id (FK)   │◄────────│ status            │
│ sector          │         │ total_tickers     │
│ industry        │         │ processed_tickers │
│ is_active       │         │ current_ticker    │
│ created_at      │         │ started_at        │
└────────┬────────┘         │ completed_at      │
         │                  └───────────────────┘
         │ 1
         │
    ┌────┴─────────────────────┐
    │                          │
    │ *                        │ *
    ▼                          ▼
┌─────────────────┐  ┌─────────────────────┐
│    prices       │  │    key_metrics      │
├─────────────────┤  ├─────────────────────┤
│ id (PK)         │  │ id (PK)             │
│ ticker_id (FK)  │  │ ticker_id (FK)      │
│ date            │  │ observation_date    │
│ open            │  │ market_cap          │
│ high            │  │ pe_ratio            │
│ low             │  │ pbv                 │
│ close           │  │ dividend_yield      │
│ volume          │  │ eps                 │
│ adj_close       │  │ roe                 │
└─────────────────┘  │ fiscal_year         │
                     │ fiscal_quarter      │
                     │ last_updated        │
                     └─────────────────────┘

                     ┌──────────────────────────┐
                     │ technical_indicators     │
                     ├──────────────────────────┤
                     │ id (PK)                  │
                     │ ticker_id (FK)           │
                     │ date                      │
                     │ indicator_type            │
                     │ window_period             │
                     │ value                     │
                     │ extra_data                │
                     │ created_at                │
                     └──────────────────────────┘

FK = Foreign Key    PK = Primary Key
```

**Relationships:**
- `indexes` 1──* `tickers` (one index has many tickers)
- `indexes` 1──* `sync_jobs` (one index has many sync jobs)
- `tickers` 1──* `prices` (one ticker has many price records)
- `tickers` 1──* `key_metrics` (one ticker has many metric records)
- `tickers` 1──* `technical_indicators` (one ticker has many indicator records)
- `tickers` 1──1 `sync_status` (one ticker has one sync status row)

---

## Tables

Conventions (from the models' naming convention): `pk_<table>`, `uq_<table>_<cols>`, `fk_<table>_<col>_<ref>`, `ck_<table>_<name>`, `ix_<table>_<cols>`. Every timestamp is `TIMESTAMPTZ`. Float columns are `DOUBLE PRECISION`. All child rows are removed by `ON DELETE CASCADE` when their ticker or index is hard-deleted.

### 1. indexes
Stores market index metadata and global sync timestamps.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | SERIAL | PRIMARY KEY | Auto-generated ID |
| code | VARCHAR(20) | UNIQUE, NOT NULL | e.g., "JCI" |
| name | VARCHAR(255) | NOT NULL | Full index name |
| yfinance_suffix | VARCHAR(10) | NOT NULL, DEFAULT '' | Yahoo Finance suffix (e.g., ".JK" for IDX) |
| exchange | VARCHAR(16) | NOT NULL, DEFAULT 'IDX' | Listing exchange of the members (#140), e.g. `IDX`, `NASDAQ`, `NYSEARCA`, `SGX` |
| currency | VARCHAR(3) | NOT NULL, DEFAULT 'IDR' | ISO 4217 quote currency |
| timezone | VARCHAR(64) | NOT NULL, DEFAULT 'Asia/Jakarta' | IANA timezone of the exchange |
| asset_class | VARCHAR(16) | NOT NULL, DEFAULT 'equity' | `equity`, `etf`, `index`, `fx`, `crypto`, `rate` or `commodity` |
| ticker_count | INTEGER | NOT NULL, DEFAULT 0 | Number of tickers in index |
| is_active | BOOLEAN | NOT NULL, DEFAULT true | Soft delete flag |
| last_synced_at | TIMESTAMPTZ | NULL | Used for Hero section stats |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Record creation time |

---

### 2. tickers
Basic information for each listed company.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | SERIAL | PRIMARY KEY | Auto-generated ID |
| symbol | VARCHAR(20) | NOT NULL; UNIQUE with `exchange` (`uq_tickers_exchange_symbol`) | e.g., "BBCA" |
| exchange | VARCHAR(16) | NOT NULL, DEFAULT 'IDX' | Listing exchange (#140); `EXCHANGE:SYMBOL` is the canonical id, e.g. `IDX:BBCA` |
| currency | VARCHAR(3) | NOT NULL, DEFAULT 'IDR' | Quote currency of prices |
| timezone | VARCHAR(64) | NOT NULL, DEFAULT 'Asia/Jakarta' | IANA timezone of the listing |
| asset_class | VARCHAR(16) | NOT NULL, DEFAULT 'equity' | As on `indexes` |
| provider_symbol | VARCHAR(32) | NULL | Full data-source symbol when it differs from `symbol` + home index suffix (e.g. `BRK-B`) |
| name | VARCHAR(255) | NULL | Company name |
| index_id | INTEGER | NOT NULL, REFERENCES indexes(id) ON DELETE CASCADE | Home index (the index that first added it). Indexed (`ix_tickers_index_id`). Membership is in `index_tickers`. |
| sector | VARCHAR(100) | NULL | Business category |
| industry | VARCHAR(100) | NULL | Industry classification |
| is_active | BOOLEAN | NOT NULL, DEFAULT true | Soft delete flag |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Record creation time |
| signals_backfilled_at | TIMESTAMPTZ | NULL | Last full-history signal scan with every detector (#374, migration 0021). NULL = the next daily update scans the full history before any short scan. Cleared when a ticker returns to an index more than 10 days after its last bar. |

---

### 3. prices (Time-Series)
Historical OHLCV data with full price details.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | BIGSERIAL | PRIMARY KEY | 64-bit, because `ON CONFLICT` upserts consume sequence values |
| ticker_id | INTEGER | NOT NULL, REFERENCES tickers(id) ON DELETE CASCADE | Foreign key |
| date | DATE | NOT NULL | Trading day (indexed, `ix_prices_date`) |
| open | DOUBLE PRECISION | NULL | Opening price |
| high | DOUBLE PRECISION | NULL | Daily high |
| low | DOUBLE PRECISION | NULL | Daily low |
| close | DOUBLE PRECISION | NOT NULL | Closing price |
| volume | BIGINT | NULL | Units traded |
| adj_close | DOUBLE PRECISION | NULL | Adjusted closing price |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Record creation time |

**Natural key:** `uq_prices_ticker_id_date UNIQUE (ticker_id, date)`: one price record per ticker per day. It also serves `(ticker_id, date)` range lookups.

---

### 4. key_metrics (Time-Series)
Historical fundamental data for valuation tracking.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | BIGSERIAL | PRIMARY KEY | Auto-generated ID |
| ticker_id | INTEGER | NOT NULL, REFERENCES tickers(id) ON DELETE CASCADE | Foreign key |
| observation_date | DATE | NOT NULL | Date metric was recorded |
| market_cap | BIGINT | NULL | Valuation on that date |
| pe_ratio | DOUBLE PRECISION | NULL | Price-to-earnings ratio |
| pbv | DOUBLE PRECISION | NULL | Price-to-book value; NULL when Yahoo's book value is in another currency than the price, or above 1000 (#233) |
| dividend_yield | DOUBLE PRECISION | NULL | Dividend yield percentage |
| eps | DOUBLE PRECISION | NULL | Earnings per share |
| roe | DOUBLE PRECISION | NULL | Return on equity |
| fiscal_year | INTEGER | NULL | e.g., 2026 |
| fiscal_quarter | INTEGER | NULL | 1-4 |
| last_updated | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Record update time |

**Natural key:** `uq_key_metrics_ticker_id_observation_date UNIQUE (ticker_id, observation_date)`.

Written by the sync worker after a ticker's prices (`DataSyncService.update_company_info`): one row per ticker per sync day (`observation_date` = Asia/Jakarta date), upserted on the natural key, so a second run on the same day updates the row. Source: Yahoo Finance quote summary (`marketCap`, `trailingPE`, `priceToBook`, `dividendYield` (already percent), `trailingEps`, `returnOnEquity` × 100). `fiscal_year`/`fiscal_quarter` describe the latest reported quarter and are set only for calendar fiscal years. Non-finite values are stored as NULL. The same step sets `tickers.name`, `sector` and `industry` (never overwritten with NULL).

---

### 5. technical_indicators (Time-Series)
Stores technical indicator values used by chart overlays and momentum panels.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | BIGSERIAL | PRIMARY KEY | 64-bit, because `ON CONFLICT` upserts consume sequence values |
| ticker_id | INTEGER | NOT NULL, REFERENCES tickers(id) ON DELETE CASCADE | Foreign key |
| date | DATE | NOT NULL | Trading day |
| indicator_type | VARCHAR(30) | NOT NULL | e.g., sma, ema, rsi, macd_sma, macd_ema (legacy rows may use macd) |
| window_period | INTEGER | NULL | For windowed indicators (e.g., SMA 20, RSI 14); NULL for MACD |
| value | DOUBLE PRECISION | NOT NULL | Main indicator value |
| extra_data | VARCHAR(500) | NULL | JSON string for extra values (e.g., MACD signal/histogram/ma_type) |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Record creation time |

**Natural key:** `uq_technical_indicators_natural_key UNIQUE NULLS NOT DISTINCT (ticker_id, indicator_type, window_period, date)`. One value per indicator, window and day; `NULLS NOT DISTINCT` makes rows with a NULL `window_period` (MACD) unique too. It replaces the old `ix_ticker_indicator_date` index and lets the sync use `INSERT ... ON CONFLICT` instead of per-row lookups.

**MACD storage conventions:**
- `macd_sma`: MACD values computed with SMA-based lines/signals.
- `macd_ema`: MACD values computed with EMA-based lines/signals.
- Legacy `macd` rows are treated as EMA until migrated.

---

### 6. sync_status
Tracks last per-ticker synchronization health/state.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | SERIAL | PRIMARY KEY | Auto-generated ID |
| ticker_id | INTEGER | UNIQUE, NOT NULL, REFERENCES tickers(id) ON DELETE CASCADE | One row per ticker |
| last_sync_date | DATE | NULL | Last date of price data synced |
| last_sync_timestamp | TIMESTAMPTZ | NULL | Last sync attempt timestamp |
| status | VARCHAR(20) | NOT NULL, DEFAULT 'pending', CHECK | `pending`, `syncing`, `completed`, `error` (`ck_sync_status_status_valid`) |
| error_message | VARCHAR(500) | NULL | Last sync error message |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Record creation time |
| updated_at | TIMESTAMPTZ | NULL | Last update timestamp |

---

### 7. sync_jobs
Tracks batch operations for the landing page progress UI.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | SERIAL | PRIMARY KEY | Auto-generated ID |
| sync_id | VARCHAR(100) | UNIQUE, NOT NULL | Unique job identifier |
| index_id | INTEGER | NOT NULL, REFERENCES indexes(id) ON DELETE CASCADE | Indexed (`ix_sync_jobs_index_id`) |
| status | VARCHAR(20) | NOT NULL, DEFAULT 'pending', CHECK | pending, in_progress, running (legacy), completed, failed, cancelled (`ck_sync_jobs_status_valid`; indexed, `ix_sync_jobs_status`) |
| total_tickers | INTEGER | NOT NULL, DEFAULT 0 | Total tickers in batch |
| processed_tickers | INTEGER | NOT NULL, DEFAULT 0 | Count for progress bar |
| failed_tickers | INTEGER | NOT NULL, DEFAULT 0 | Tickers that failed in this job (rev 0002); per-ticker details in `sync_status.error_message` |
| current_ticker | VARCHAR(20) | NULL | Currently processing ticker |
| started_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Job start time |
| completed_at | TIMESTAMPTZ | NULL | Job completion time |
| error_message | VARCHAR(500) | NULL | Error details if job fails/stops |

**Status compatibility note:** runtime rows may still contain legacy `running`; API responses normalize that value to `in_progress`.

---

### 8. signal_events
Immutable historical signals emitted by registered detector plugins (`app/detectors/`).

| Column | Type | Constraints |
|--------|------|-------------|
| id | BIGSERIAL | PK |
| ticker_id | INTEGER | NOT NULL, FK -> tickers.id ON DELETE CASCADE |
| detector_id | VARCHAR(64) | NOT NULL |
| detector_version | VARCHAR(32) | NOT NULL |
| params_hash | VARCHAR(32) | NOT NULL |
| dedup_key | VARCHAR(160) | NOT NULL |
| signal_date | DATE | NOT NULL |
| direction | VARCHAR(16) | NOT NULL, CHECK IN ('bullish', 'bearish') |
| sub_type | VARCHAR(64) | NOT NULL |
| entry_price | DOUBLE PRECISION | NOT NULL |
| invalidation_level | DOUBLE PRECISION | NULL |
| target_level | DOUBLE PRECISION | NULL |
| geometry | JSONB | NOT NULL, DEFAULT '{}' |
| context | JSONB | NOT NULL, DEFAULT '{}' |
| bucket | JSONB | NOT NULL, DEFAULT '{}' |
| liquidity_tier | VARCHAR(16) | NULL; `low`/`mid`/`high`/`unknown`, frozen at fire time (#189); NULL = not tiered yet |
| mcap_tier | VARCHAR(16) | NULL; `low`/`mid`/`high`/`unknown`, frozen at fire time (#189); NULL = not tiered yet |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |

Unique natural key: `uq_signal_events_natural_key (ticker_id, detector_id, detector_version, params_hash, dedup_key)`.
Indexes: `ix_signal_events_ticker_detector_date (ticker_id, detector_id, signal_date)` and `ix_signal_events_detector_date (detector_id, signal_date)`.

### 9. signal_outcomes
Forward outcome grades per `(event_id, horizon_bars)` over trading-bar horizons `5, 10, 20, 60`. Only `pending` rows are updated; resolved rows (`hit`, `miss`, `invalidated`) are final.

| Column | Type | Constraints |
|--------|------|-------------|
| event_id | BIGINT | PK, FK -> signal_events.id ON DELETE CASCADE |
| horizon_bars | INTEGER | PK |
| status | VARCHAR(16) | NOT NULL, CHECK IN ('pending', 'hit', 'miss', 'invalidated') |
| raw_return_pct | DOUBLE PRECISION | NULL |
| net_return_pct | DOUBLE PRECISION | NULL (bar-H net return research field) |
| exit_return_pct | DOUBLE PRECISION | NULL (bar-H net return for hit/miss; invalidation-bar close net return for invalidated) |
| exit_bar | INTEGER | NULL |
| fee_bps | DOUBLE PRECISION | NOT NULL (round-trip cost used to grade) |
| fee_profile | VARCHAR(32) | NULL (#140: cost profile name, e.g. `idx`, `id_retail`, `us_zero_commission`, `placeholder`; NULL on rows graded before 0008) |
| mfe_pct | DOUBLE PRECISION | NULL |
| mae_pct | DOUBLE PRECISION | NULL |
| bars_to_invalidation | INTEGER | NULL |
| target_hit | BOOLEAN | NULL |
| bars_to_target | INTEGER | NULL |
| resolved_at | TIMESTAMPTZ | NULL |

Index: `ix_signal_outcomes_status_horizon (status, horizon_bars)`.

### 10. signal_bucket_stats
Pre-aggregated market/index-wide audit statistics per `(detector_id, detector_version, bucket_hash, horizon_bars, scope)`, rebuilt after each grading run. The daily signal step rebuilds only scope `ALL` and the home index scopes of the tickers that synced, and in `signal_market_ratings` only their rating markets (#363), so `computed_at` differs between markets. Readers take a ticker's label from its home index scope and fall back to `ALL` only when that scope has no row (#318).

| Column | Type | Constraints |
|--------|------|-------------|
| detector_id | VARCHAR(64) | PK |
| detector_version | VARCHAR(32) | PK |
| bucket_hash | VARCHAR(32) | PK |
| horizon_bars | INTEGER | PK |
| scope | VARCHAR(32) | PK |
| bucket | JSONB | NOT NULL, DEFAULT '{}' |
| n | INTEGER | NOT NULL, DEFAULT 0 |
| hits | INTEGER | NOT NULL, DEFAULT 0 |
| misses | INTEGER | NOT NULL, DEFAULT 0 |
| invalidated | INTEGER | NOT NULL, DEFAULT 0 |
| pending | INTEGER | NOT NULL, DEFAULT 0 |
| win_rate | DOUBLE PRECISION | NULL |
| expectancy_pct | DOUBLE PRECISION | NULL |
| ci_low | DOUBLE PRECISION | NULL |
| ci_high | DOUBLE PRECISION | NULL |
| win_rate_ci_low | DOUBLE PRECISION | NULL |
| win_rate_ci_high | DOUBLE PRECISION | NULL |
| avg_mfe_pct | DOUBLE PRECISION | NULL |
| avg_mae_pct | DOUBLE PRECISION | NULL |
| invalidation_rate | DOUBLE PRECISION | NULL |
| baseline_excess_pct | DOUBLE PRECISION | NULL (mean of exit return minus each signal's past-only baseline: mean H-bar return of the ticker over the last 504 returns ending before the signal date, at least 60; #302) |
| baseline_excess_ci_low | DOUBLE PRECISION | NULL (95% cluster-bootstrap CI of `baseline_excess_pct`, #186) |
| baseline_excess_ci_high | DOUBLE PRECISION | NULL |
| low_sample | BOOLEAN | NOT NULL, DEFAULT true |
| computed_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |
| inactive_ticker_count | INTEGER | NULL until rebuilt (#355, migration 0019): inactive tickers with a resolved signal in the row |

### 11. watchlists
Named watchlists (#190). Single-user for now: no owner column.

| Column | Type | Constraints |
|--------|------|-------------|
| id | SERIAL | PK |
| name | VARCHAR(80) | NOT NULL, UNIQUE (`uq_watchlists_name`), CHECK `length(btrim(name)) > 0` |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |
| updated_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |

The API also rejects names that differ only by case.

### 12. watchlist_items
One ticker on one watchlist.

| Column | Type | Constraints |
|--------|------|-------------|
| id | BIGSERIAL | PK |
| watchlist_id | INTEGER | NOT NULL, FK `watchlists.id` ON DELETE CASCADE |
| ticker_id | INTEGER | NOT NULL, FK `tickers.id` ON DELETE CASCADE, indexed (`ix_watchlist_items_ticker_id`) |
| note | VARCHAR(500) | NULL |
| added_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |

`uq_watchlist_items_watchlist_ticker UNIQUE (watchlist_id, ticker_id)` also serves lookups by watchlist.

### 13. journal_trades
Manually logged real trades (#191). No broker link. `symbol` is stored on the row so a trade survives a ticker or index hard delete; `ticker_id` and `signal_event_id` are then set to NULL.

| Column | Type | Constraints |
|--------|------|-------------|
| id | BIGSERIAL | PK |
| symbol | VARCHAR(20) | NOT NULL |
| ticker_id | INTEGER | NULL, FK `tickers.id` ON DELETE SET NULL, indexed |
| side | VARCHAR(8) | NOT NULL, `long` or `short` |
| entry_date | DATE | NOT NULL |
| entry_price | DOUBLE PRECISION | NOT NULL, > 0 |
| quantity | DOUBLE PRECISION | NOT NULL, > 0 (shares) |
| entry_fees | DOUBLE PRECISION | NOT NULL, DEFAULT 0, >= 0 |
| exit_date | DATE | NULL, set together with `exit_price`, >= `entry_date` |
| exit_price | DOUBLE PRECISION | NULL, > 0 |
| exit_fees | DOUBLE PRECISION | NOT NULL, DEFAULT 0, >= 0 |
| stop_price | DOUBLE PRECISION | NULL, > 0 |
| target_price | DOUBLE PRECISION | NULL, > 0 |
| signal_event_id | BIGINT | NULL, FK `signal_events.id` ON DELETE SET NULL, indexed |
| thesis | VARCHAR(2000) | NULL |
| exit_note | VARCHAR(2000) | NULL |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |
| updated_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |

P&L, R-multiple and the signal comparison are computed on read, not stored.

### 14. api_keys
Bearer keys for the signal alert API (#155). Only a hash is stored.

| Column | Type | Constraints |
|--------|------|-------------|
| id | SERIAL | PK |
| name | VARCHAR(80) | NOT NULL, UNIQUE (`uq_api_keys_name`) |
| key_prefix | VARCHAR(16) | NOT NULL, UNIQUE (`uq_api_keys_key_prefix`): first 12 characters, lookup only |
| key_hash | VARCHAR(64) | NOT NULL: SHA-256 hex of the full key |
| scopes | JSONB | NOT NULL, DEFAULT `["signals:read"]` |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |
| revoked_at | TIMESTAMPTZ | NULL |
| last_used_at | TIMESTAMPTZ | NULL: updated at most once a minute |

### 15. webhook_subscriptions
Outbound signal webhook targets (#155).

| Column | Type | Constraints |
|--------|------|-------------|
| id | SERIAL | PK |
| name | VARCHAR(80) | NOT NULL, UNIQUE (`uq_webhook_subscriptions_name`) |
| url | VARCHAR(500) | NOT NULL, https only |
| secret_ref | VARCHAR(64) | NOT NULL: NAME of an env var matching `STOCKHUB_WEBHOOK_[A-Z0-9_]{1,46}`; the secret is never stored |
| filters | JSONB | NOT NULL, DEFAULT `{}`: `index_codes`, `detector_ids`, `edge_statuses`, `include_experimental` |
| active | BOOLEAN | NOT NULL, DEFAULT true |
| cursor_event_id | BIGINT | NOT NULL, DEFAULT 0: highest `signal_events.id` already considered |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |

### 16. webhook_deliveries
One row per subscription and signal event.

| Column | Type | Constraints |
|--------|------|-------------|
| id | BIGSERIAL | PK |
| subscription_id | INTEGER | NOT NULL, FK `webhook_subscriptions.id` ON DELETE CASCADE |
| event_id | BIGINT | NOT NULL, FK `signal_events.id` ON DELETE CASCADE |
| status | VARCHAR(16) | NOT NULL, DEFAULT `pending` (`pending`, `delivered`, `failed`) |
| attempts | INTEGER | NOT NULL, DEFAULT 0 |
| next_retry_at | TIMESTAMPTZ | NULL |
| last_status_code | INTEGER | NULL |
| last_error | VARCHAR(200) | NULL: error class or short reason, never a secret or URL |
| delivered_at | TIMESTAMPTZ | NULL |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |

`uq_webhook_deliveries_sub_event UNIQUE (subscription_id, event_id)`; index `ix_webhook_deliveries_status_next_retry_at (status, next_retry_at)`.

### 17. macro_series
Macro and cross-asset series (#143). Definitions live in `backend/app/macro/series.py`; the macro sync upserts them here. `is_active = false` skips a series in a full run.

| Column | Type | Constraints |
|--------|------|-------------|
| id | SERIAL | PK |
| code | VARCHAR(32) | NOT NULL, UNIQUE (`uq_macro_series_code`), e.g. `USDIDR` |
| name | VARCHAR(120) | NOT NULL |
| source | VARCHAR(16) | NOT NULL, `yahoo` or `fred` (`ck_macro_series_source_valid`) |
| source_symbol | VARCHAR(40) | NOT NULL, e.g. `IDR=X`, `DGS10` |
| unit | VARCHAR(24) | NOT NULL |
| frequency | VARCHAR(16) | NOT NULL, DEFAULT `daily`; `daily` or `monthly` (`ck_macro_series_frequency_valid`) |
| is_active | BOOLEAN | NOT NULL, DEFAULT true |
| last_synced_at | TIMESTAMPTZ | NULL: last successful run |
| last_error | VARCHAR(200) | NULL: error of the last failed run |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |

### 18. macro_observations
One value per series and date: the daily close (Yahoo) or the published observation (FRED; monthly series are dated the first of the month). Upserted; a run re-reads `MACRO_REFETCH_DAYS` (100 days for monthly series) before the newest row so revisions land.

| Column | Type | Constraints |
|--------|------|-------------|
| series_id | INTEGER | PK, FK `macro_series.id` ON DELETE CASCADE |
| date | DATE | PK |
| value | DOUBLE PRECISION | NOT NULL |
| fetched_at | TIMESTAMPTZ | NOT NULL, DEFAULT now(); updated when the value changes |

---

### 19. price_revisions
Data-health log (#193): one row per stored close that the data source later changed. The sync writes it in `DataSyncService._upsert_prices`, just before the upsert overwrites the close, in the same transaction. The `history_rewrites` check of `GET /health/data` reads it; `python -m app.health check` deletes rows older than `DATA_HEALTH_RETENTION_DAYS` (default 180). New bars and unchanged closes are not logged.

| Column | Type | Constraints |
|--------|------|-------------|
| id | BIGSERIAL | PK |
| ticker_id | INTEGER | NOT NULL, FK `tickers.id` ON DELETE CASCADE |
| date | DATE | NOT NULL: the bar's date |
| old_close | DOUBLE PRECISION | NOT NULL: the close stored before |
| new_close | DOUBLE PRECISION | NOT NULL: the close the source sent |
| detected_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |
| sync_id | VARCHAR(100) | NULL: `sync_jobs.sync_id` of the run that saw it (no FK; NULL outside a sync job) |

Indexes `ix_price_revisions_detected_at (detected_at)` and `ix_price_revisions_ticker_id_date (ticker_id, date)`.
### 20. corporate_actions
Cash dividends and stock splits per ticker from Yahoo (#192), written by `python -m app.actions sync`. `value` is the dividend per share in the quote currency, or new shares per old share for a split (5.0 for 1:5, 0.1 for a 10:1 reverse split). Yahoo has no rights issues, so they are a known gap unless Yahoo books one as a split. A changed value replaces the stored one; nothing is deleted.

| Column | Type | Constraints |
|--------|------|-------------|
| id | BIGINT | PK |
| ticker_id | INTEGER | NOT NULL, FK -> tickers.id ON DELETE CASCADE |
| ex_date | DATE | NOT NULL |
| action_type | VARCHAR(16) | NOT NULL, `dividend` \| `split` |
| value | DOUBLE PRECISION | NOT NULL, > 0 |
| source | VARCHAR(16) | NOT NULL, DEFAULT `yahoo` |
| detected_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |

Unique `(ticker_id, ex_date, action_type)`; index `ix_corporate_actions_ticker_id_ex_date`.

---

### 21. market_regimes
Daily market regime per index (#144), written by `python -m app.regime compute` from the index level macro series (`JCI` -> `JKSE`, `SP500` -> `SPX`, `NDX` -> `NDX100`) and member closes in `prices` (breadth). Rules and hysteresis: API_CONTRACT section 19. A parameter change ships as a new `regime_version`, so older tags stay reproducible. Read by `GET /market/regime`.

| Column | Type | Constraints |
|--------|------|-------------|
| id | SERIAL | PK |
| index_id | INTEGER | NOT NULL, FK `indexes.id` ON DELETE CASCADE |
| date | DATE | NOT NULL |
| regime_version | VARCHAR(16) | NOT NULL; UNIQUE (index_id, date, regime_version) |
| raw_state | VARCHAR(16) | NULL before SMA200 exists; CHECK one of crisis, bear, bull_volatile, bull, neutral |
| state | VARCHAR(16) | NULL before the first raw state; confirmed state after 3-day hysteresis, same CHECK |
| close | DOUBLE PRECISION | NOT NULL: index level |
| sma200 | DOUBLE PRECISION | NULL during warm-up |
| sma50_slope | DOUBLE PRECISION | NULL: SMA50 minus SMA50 20 sessions earlier |
| vol_pct | DOUBLE PRECISION | NULL: percentile (0-100) of 20-day realized vol in the trailing 252 values |
| breadth | DOUBLE PRECISION | NULL when fewer than 20 members have a 50-day mean: share (0-1) above it |
| computed_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |

---

### 22. calendar_events
Earnings dates per ticker and central-bank meeting dates (#282), written by `python -m app.calendar_events sync`. `kind` is `earnings` (needs `ticker_id`), `fomc`, `boj` or `bi_rdg` (no ticker). `event_date` is the earnings date in the exchange time zone, or the decision day of a meeting (`starts_on` = first day). `status` is `reported` once Yahoo has the reported EPS. Dates are never edited: when a source moves a date that has not passed, the old row gets `superseded_at` and the new date is a new row with its own `first_seen_at`; past and reported rows are never superseded. Read by `GET /calendar/events` (`as_of` replays the calendar, so there is no look-ahead).

| Column | Type | Constraints |
|--------|------|-------------|
| id | BIGINT | PK |
| kind | VARCHAR(16) | NOT NULL, `earnings` \| `fomc` \| `boj` \| `bi_rdg` |
| ticker_id | INTEGER | NULL, FK -> tickers.id ON DELETE CASCADE; set exactly for `earnings` |
| event_date | DATE | NOT NULL |
| starts_on | DATE | NULL: first day of a multi-day meeting |
| status | VARCHAR(16) | NOT NULL, DEFAULT `scheduled`, `scheduled` \| `reported` |
| source | VARCHAR(16) | NOT NULL: `yahoo`, `fed`, `boj` or `bi` |
| source_url | VARCHAR(255) | NULL |
| first_seen_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |
| last_seen_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |
| superseded_at | TIMESTAMPTZ | NULL: when the source moved this date |

Unique `(kind, ticker_id, event_date)` where `ticker_id IS NOT NULL` and unique `(kind, event_date)` where `ticker_id IS NULL`; indexes `ix_calendar_events_event_date` and `ix_calendar_events_ticker_id_event_date`.

---

### 13. index_tickers
Index membership (#140). One listing can belong to several indexes (e.g. JCI and LQ45, or S&P 500 and Nasdaq-100). Every ticker has a row for its home index; the sync adds and deactivates rows per index. `tickers.is_active` is false only when no active membership is left.

| Column | Type | Constraints |
|--------|------|-------------|
| index_id | INTEGER | PK, FK -> indexes.id ON DELETE CASCADE |
| ticker_id | INTEGER | PK, FK -> tickers.id ON DELETE CASCADE, indexed (`ix_index_tickers_ticker_id`) |
| is_active | BOOLEAN | NOT NULL, DEFAULT true |
| added_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |

### 23. score_shadow_days
Hidden forward shadow of `score_v2` (#342, pre-registration on #221): one row per logged JCI session, written after the daily JCI sync and signal scan, only on the session's own date (Jakarta). A missed day stays missed. Holds the health counts that may be read before the evaluation: `candidates` (tickers with a live bullish signal), `eligible_rows` (passed the gate), `distinct_scores`, `edge_strategies` (pooled edge status `edge` with at least 1 bullish graded signal behind it; the keys are in `edge_strategy_keys`). Write-once: a trigger rejects UPDATE and DELETE. Not read by any API route.

### 24. score_shadow_rows
One row per ticker and logged session: `score` (null when the row fails the gate), the three terms, the gate inputs (`has_viable_signal`, `liquidity_tier`, `median_traded_value_20d`) and `signals` (detector versions and the `edge_status` live that day). `ticker_id` has no foreign key, so ticker changes never touch the log. Write-once like the day table. Do not read scores against returns before the evaluation.

### 25. price_correction_status
Persisted evaluation status for versioned price corrections (#350, migration 0016): one row per correction ID (`applied`, `obsolete`, or `uncovered`), updated whenever a sync fetches a window that spans the correction. Entries marked `obsolete` (upstream fixed the defect) surface in data-health (`obsolete_corrections`) so they can be retired.

### 26. signal_market_ratings
Separate per-market, per-direction calendar-block signal ratings (#351, #352, #353, migration 0017). Filled in the same streaming pass as `signal_bucket_stats` (no second scan); `signal_bucket_stats` and legacy `edge_status` stay untouched so the `#342` shadow logger keeps reading the frozen legacy table. Natural PK: `(detector_id, detector_version, strategy_id, direction, bucket_key, horizon_bars, rating_market)`. `rating_market` pools US stocks into `US_EQ` (each listing counted once), keeps `US_ETF` separate, and keeps every other exchange (`IDX`, `SGX`, `HKEX`, `TSE`, `KLSE`, ...) on its own. Confidence ranges use a cluster-robust Student's *t* interval over calendar blocks (`month` for `h <= 20`, min 24 blocks; `quarter` for `h = 60`, min 12 blocks; `sample_count >= 30`) with a Bartlett lag-1 neighbour term (`max(v0 + v1, v0)`, no neighbour term across calendar gaps), applied to both excess return (`edge_status`) and absolute net return (`profit_status`). `actionable` is `true` only for 20-bar `edge` + `profitable`; 60-bar ratings are information-only. Also stores `stock_avg_return_pct` (un-flipped underlying stock move without costs) and `week_excess_ci_low` / `week_excess_ci_high` (secondary `(symbol, ISO week)` bootstrap comparison on strategy rollups).

### 27. price_rescales
Dividend price rewrites (#372, migration 0018): one row per dividend factor applied to one ticker, written in the same transaction as the prices. Unique `(ticker_id, ex_date)` while `undone_at` is null (`uq_price_rescales_active`), so a dividend is applied at most once. Bars dated before `step_date` had open, high, low, close and adjusted close multiplied by `factor` (volume unchanged). `snapshot` keeps the prior values of those bars, of the signal levels and of the regraded outcomes; `python -m app.rescale undo <id>` restores them. `python -m app.health check` sets `snapshot` to `{}` once `applied_at` is older than `DIVIDEND_SNAPSHOT_RETENTION_DAYS` (default 90, #380): the row stays, so its dividend is still applied at most once, but `undo` then refuses it and changes nothing.

| Column | Type | Constraints |
|--------|------|-------------|
| id | BIGINT | PK |
| ticker_id | INTEGER | NOT NULL, FK -> tickers.id ON DELETE CASCADE |
| ex_date | DATE | NOT NULL |
| dividend | DOUBLE PRECISION | NOT NULL, per share |
| factor | DOUBLE PRECISION | NOT NULL, `1 - dividend / last raw close before ex_date` |
| step_date | DATE | NOT NULL |
| first_date, last_date | DATE | NULL: first and last bar changed |
| row_count, signal_count, outcome_count | INTEGER | NOT NULL |
| source | VARCHAR(16) | NOT NULL, `sync` or `repair` |
| applied_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |
| undone_at | TIMESTAMPTZ | NULL |
| snapshot | JSONB | NOT NULL |

### 28. price_rescale_reports
Rewrites that were needed but not done (#372): `disagree` (price ratio and dividend formula differ), `no_dividend`, `split`, `over_limit`. Primary key `(ticker_id, ex_date)`; `reason`, `detail`, `detected_at`. Rows go away when the ticker is rewritten or the repair command finds it clean. Shown by the `dividend_rewrites` data-health check.

### 29. index_membership_periods
When each ticker was in each index (#355, migration 0019). One row per period, so a stock that leaves and returns keeps both. Written only by the `index_tickers_membership_history` trigger on `index_tickers` (opens a period when a membership becomes active, closes it when it becomes inactive). The migration opened one period per existing membership from `added_at`; memberships that were already inactive got an estimated removal date (the migration time).

| Column | Type | Constraints |
|--------|------|-------------|
| id | BIGINT | PK |
| index_id | INTEGER | NOT NULL, FK -> indexes.id ON DELETE CASCADE |
| ticker_id | INTEGER | NOT NULL, FK -> tickers.id ON DELETE CASCADE |
| joined_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |
| removed_at | TIMESTAMPTZ | NULL while the ticker is a member |
| removed_at_estimated | BOOLEAN | NOT NULL, DEFAULT false |

Indexes: `ix_index_membership_periods_ticker (ticker_id, index_id)`; unique `uq_index_membership_periods_open (index_id, ticker_id)` where `removed_at` is null.

### 30. signal_provisional_closes
Open signals on stocks that stopped trading, closed at the last traded close (#355, migration 0019). Recomputed by every stats rebuild, so a row goes away when trading resumes. Read only by the `signal_market_ratings` pass; `signal_outcomes` is never changed by it. Primary key `(event_id, horizon_bars)`, foreign key to `signal_outcomes` ON DELETE CASCADE.

| Column | Type | Constraints |
|--------|------|-------------|
| event_id | BIGINT | PK |
| horizon_bars | INTEGER | PK |
| status | VARCHAR(16) | NOT NULL, `hit` or `miss` |
| close_date | DATE | NOT NULL, last bar with volume |
| close_price | DOUBLE PRECISION | NOT NULL |
| raw_return_pct | DOUBLE PRECISION | NOT NULL, signed by direction |
| exit_return_pct | DOUBLE PRECISION | NOT NULL, raw minus fee |
| computed_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |

`signal_market_ratings` also gets `inactive_ticker_count` and `provisional_close_count` (INTEGER, NULL until rebuilt).

### 31. signal_late_date_fixes
Log of late signal dates corrected by `python -m app.signals fix-late-dates --write` (#381, migration 0020). One row per changed event, written in the same transaction as the change. `restore-late-dates` puts the old values back from it and sets `restored_at`. `run_id` numbers one write.

| Column | Type | Constraints |
|--------|------|-------------|
| id | BIGINT | PK |
| run_id | INTEGER | NOT NULL, the same for every row of one write |
| event_id | BIGINT | NOT NULL, FK -> signal_events.id ON DELETE CASCADE |
| symbol | VARCHAR(32) | NOT NULL |
| market | VARCHAR(32) | NOT NULL |
| detector_id | VARCHAR(64) | NOT NULL |
| old_date | DATE | NOT NULL, the late date before the write |
| new_date | DATE | NOT NULL |
| fixed_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() |
| restored_at | TIMESTAMPTZ | NULL until restored |
| snapshot | JSONB | NOT NULL, the event's dependent fields and its outcome rows before the write; floats are stored as text, because JSONB has no negative zero |

Indexes: `ix_signal_late_date_fixes_run (run_id)`, `ix_signal_late_date_fixes_event (event_id)`.

## Migrations

- Tool: Alembic, configured in `backend/alembic.ini` and `backend/migrations/env.py`. The URL comes from `DATABASE_URL`, which must be PostgreSQL.
- `0001_baseline` creates the schema below on an empty database. There is no upgrade path from pre-1.2.0 databases: StockHub starts fresh, and data is re-synced.
- Apply: `cd backend && uv run alembic upgrade head`. Deployments run this before the API starts.
- Change the schema: edit the models, `uv run alembic revision --autogenerate -m "..."`, review the generated file, and update this document. Revisions must be reversible (`downgrade`), and backward-compatible with the previous release, because a deploy rollback restores images, not the schema.
- Tests (`backend/tests/test_migrations.py`, PostgreSQL via `TEST_DATABASE_URL`) run upgrade → downgrade → upgrade, check that `alembic check` finds no difference between the models and the migrations, and check the constraints.

---

## Performance Strategy

* **Partitioning**: For `prices`, `key_metrics`, and `technical_indicators`, consider partitioning by date as the dataset grows.
* **Indexing**:
    * `uq_prices_ticker_id_date`, `uq_key_metrics_ticker_id_observation_date`, `uq_technical_indicators_natural_key`: the natural keys also serve per-ticker range lookups (they replace the former `idx_prices_ticker_date`, `idx_metrics_ticker_date` and `ix_ticker_indicator_date`).
    * `ix_prices_date`: cross-ticker queries by date (screeners, latest bar).
    * `ix_sync_jobs_status`, `ix_sync_jobs_index_id`, `ix_tickers_index_id`: job queue and foreign-key lookups and cascades.

---

## SQL Schema

Generated from Alembic revisions `0001_baseline` and `0002_sync_jobs_failed_tickers`, with later revisions marked inline (`uv run alembic upgrade head --sql`, without the `alembic_version` table).

```sql
CREATE TABLE indexes (
    id SERIAL NOT NULL,
    code VARCHAR(20) NOT NULL,
    name VARCHAR(255) NOT NULL,
    yfinance_suffix VARCHAR(10) DEFAULT '' NOT NULL,
    exchange VARCHAR(16) DEFAULT 'IDX' NOT NULL,  -- added in 0008
    currency VARCHAR(3) DEFAULT 'IDR' NOT NULL,  -- added in 0008
    timezone VARCHAR(64) DEFAULT 'Asia/Jakarta' NOT NULL,  -- added in 0008
    asset_class VARCHAR(16) DEFAULT 'equity' NOT NULL,  -- added in 0008
    ticker_count INTEGER DEFAULT 0 NOT NULL,
    is_active BOOLEAN DEFAULT true NOT NULL,
    last_synced_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_indexes PRIMARY KEY (id),
    CONSTRAINT uq_indexes_code UNIQUE (code)
);

CREATE TABLE tickers (
    id SERIAL NOT NULL,
    symbol VARCHAR(20) NOT NULL,
    exchange VARCHAR(16) DEFAULT 'IDX' NOT NULL,  -- added in 0008
    currency VARCHAR(3) DEFAULT 'IDR' NOT NULL,  -- added in 0008
    timezone VARCHAR(64) DEFAULT 'Asia/Jakarta' NOT NULL,  -- added in 0008
    asset_class VARCHAR(16) DEFAULT 'equity' NOT NULL,  -- added in 0008
    provider_symbol VARCHAR(32),  -- added in 0008
    name VARCHAR(255),
    index_id INTEGER NOT NULL,
    sector VARCHAR(100),
    industry VARCHAR(100),
    is_active BOOLEAN DEFAULT true NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    signals_backfilled_at TIMESTAMP WITH TIME ZONE,  -- added in 0021
    CONSTRAINT pk_tickers PRIMARY KEY (id),
    CONSTRAINT fk_tickers_index_id_indexes FOREIGN KEY(index_id) REFERENCES indexes (id) ON DELETE CASCADE,
    CONSTRAINT uq_tickers_exchange_symbol UNIQUE (exchange, symbol)  -- 0008; was uq_tickers_symbol UNIQUE (symbol)
);

CREATE TABLE index_tickers (  -- added in 0008
    index_id INTEGER NOT NULL,
    ticker_id INTEGER NOT NULL,
    is_active BOOLEAN DEFAULT true NOT NULL,
    added_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_index_tickers PRIMARY KEY (index_id, ticker_id),
    CONSTRAINT fk_index_tickers_index_id_indexes FOREIGN KEY(index_id) REFERENCES indexes (id) ON DELETE CASCADE,
    CONSTRAINT fk_index_tickers_ticker_id_tickers FOREIGN KEY(ticker_id) REFERENCES tickers (id) ON DELETE CASCADE
);

CREATE INDEX ix_index_tickers_ticker_id ON index_tickers (ticker_id);

CREATE INDEX ix_tickers_index_id ON tickers (index_id);

CREATE TABLE sync_jobs (
    id SERIAL NOT NULL,
    sync_id VARCHAR(100) NOT NULL,
    index_id INTEGER NOT NULL,
    status VARCHAR(20) DEFAULT 'pending' NOT NULL,
    total_tickers INTEGER DEFAULT 0 NOT NULL,
    processed_tickers INTEGER DEFAULT 0 NOT NULL,
    failed_tickers INTEGER DEFAULT 0 NOT NULL,  -- added in 0002
    current_ticker VARCHAR(20),
    started_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    completed_at TIMESTAMP WITH TIME ZONE,
    error_message VARCHAR(500),
    CONSTRAINT pk_sync_jobs PRIMARY KEY (id),
    CONSTRAINT ck_sync_jobs_status_valid CHECK (status IN ('pending', 'in_progress', 'running', 'completed', 'failed', 'cancelled')),
    CONSTRAINT fk_sync_jobs_index_id_indexes FOREIGN KEY(index_id) REFERENCES indexes (id) ON DELETE CASCADE,
    CONSTRAINT uq_sync_jobs_sync_id UNIQUE (sync_id)
);

CREATE INDEX ix_sync_jobs_index_id ON sync_jobs (index_id);

CREATE INDEX ix_sync_jobs_status ON sync_jobs (status);

CREATE TABLE prices (
    id BIGSERIAL NOT NULL,
    ticker_id INTEGER NOT NULL,
    date DATE NOT NULL,
    open DOUBLE PRECISION,
    high DOUBLE PRECISION,
    low DOUBLE PRECISION,
    close DOUBLE PRECISION NOT NULL,
    volume BIGINT,
    adj_close DOUBLE PRECISION,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_prices PRIMARY KEY (id),
    CONSTRAINT fk_prices_ticker_id_tickers FOREIGN KEY(ticker_id) REFERENCES tickers (id) ON DELETE CASCADE,
    CONSTRAINT uq_prices_ticker_id_date UNIQUE (ticker_id, date)
);

CREATE INDEX ix_prices_date ON prices (date);

CREATE TABLE key_metrics (
    id BIGSERIAL NOT NULL,
    ticker_id INTEGER NOT NULL,
    observation_date DATE NOT NULL,
    market_cap BIGINT,
    pe_ratio DOUBLE PRECISION,
    pbv DOUBLE PRECISION,
    dividend_yield DOUBLE PRECISION,
    eps DOUBLE PRECISION,
    roe DOUBLE PRECISION,
    fiscal_year INTEGER,
    fiscal_quarter INTEGER,
    last_updated TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_key_metrics PRIMARY KEY (id),
    CONSTRAINT fk_key_metrics_ticker_id_tickers FOREIGN KEY(ticker_id) REFERENCES tickers (id) ON DELETE CASCADE,
    CONSTRAINT uq_key_metrics_ticker_id_observation_date UNIQUE (ticker_id, observation_date)
);

CREATE TABLE sync_status (
    id SERIAL NOT NULL,
    ticker_id INTEGER NOT NULL,
    last_sync_date DATE,
    last_sync_timestamp TIMESTAMP WITH TIME ZONE,
    status VARCHAR(20) DEFAULT 'pending' NOT NULL,
    error_message VARCHAR(500),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_sync_status PRIMARY KEY (id),
    CONSTRAINT ck_sync_status_status_valid CHECK (status IN ('pending', 'syncing', 'completed', 'error')),
    CONSTRAINT fk_sync_status_ticker_id_tickers FOREIGN KEY(ticker_id) REFERENCES tickers (id) ON DELETE CASCADE,
    CONSTRAINT uq_sync_status_ticker_id UNIQUE (ticker_id)
);

CREATE TABLE technical_indicators (
    id BIGSERIAL NOT NULL,
    ticker_id INTEGER NOT NULL,
    date DATE NOT NULL,
    indicator_type VARCHAR(30) NOT NULL,
    window_period INTEGER,
    value DOUBLE PRECISION NOT NULL,
    extra_data VARCHAR(500),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_technical_indicators PRIMARY KEY (id),
    CONSTRAINT fk_technical_indicators_ticker_id_tickers FOREIGN KEY(ticker_id) REFERENCES tickers (id) ON DELETE CASCADE,
    CONSTRAINT uq_technical_indicators_natural_key UNIQUE NULLS NOT DISTINCT (ticker_id, indicator_type, window_period, date)
);

CREATE TABLE signal_events (
    id BIGSERIAL NOT NULL,
    ticker_id INTEGER NOT NULL,
    detector_id VARCHAR(64) NOT NULL,
    detector_version VARCHAR(32) NOT NULL,
    params_hash VARCHAR(32) NOT NULL,
    dedup_key VARCHAR(160) NOT NULL,
    signal_date DATE NOT NULL,
    direction VARCHAR(16) NOT NULL,
    sub_type VARCHAR(64) NOT NULL,
    entry_price DOUBLE PRECISION NOT NULL,
    invalidation_level DOUBLE PRECISION,
    target_level DOUBLE PRECISION,
    geometry JSONB DEFAULT '{}'::jsonb NOT NULL,
    context JSONB DEFAULT '{}'::jsonb NOT NULL,
    bucket JSONB DEFAULT '{}'::jsonb NOT NULL,
    liquidity_tier VARCHAR(16),
    mcap_tier VARCHAR(16),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_signal_events PRIMARY KEY (id),
    CONSTRAINT ck_signal_events_liquidity_tier_valid CHECK (liquidity_tier IS NULL OR liquidity_tier IN ('low', 'mid', 'high', 'unknown')),
    CONSTRAINT ck_signal_events_mcap_tier_valid CHECK (mcap_tier IS NULL OR mcap_tier IN ('low', 'mid', 'high', 'unknown')),
    CONSTRAINT ck_signal_events_direction_valid CHECK (direction IN ('bullish', 'bearish')),
    CONSTRAINT fk_signal_events_ticker_id_tickers FOREIGN KEY(ticker_id) REFERENCES tickers (id) ON DELETE CASCADE,
    CONSTRAINT uq_signal_events_natural_key UNIQUE (ticker_id, detector_id, detector_version, params_hash, dedup_key)
);

CREATE TABLE signal_outcomes (
    event_id BIGINT NOT NULL,
    horizon_bars INTEGER NOT NULL,
    status VARCHAR(16) NOT NULL,
    raw_return_pct DOUBLE PRECISION,
    net_return_pct DOUBLE PRECISION,
    exit_return_pct DOUBLE PRECISION,
    exit_bar INTEGER,
    fee_bps DOUBLE PRECISION NOT NULL,
    fee_profile VARCHAR(32),  -- added in 0008
    mfe_pct DOUBLE PRECISION,
    mae_pct DOUBLE PRECISION,
    bars_to_invalidation INTEGER,
    target_hit BOOLEAN,
    bars_to_target INTEGER,
    resolved_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_signal_outcomes PRIMARY KEY (event_id, horizon_bars),
    CONSTRAINT ck_signal_outcomes_status_valid CHECK (status IN ('pending', 'hit', 'miss', 'invalidated')),
    CONSTRAINT fk_signal_outcomes_event_id_signal_events FOREIGN KEY(event_id) REFERENCES signal_events (id) ON DELETE CASCADE
);

CREATE TABLE signal_bucket_stats (
    detector_id VARCHAR(64) NOT NULL,
    detector_version VARCHAR(32) NOT NULL,
    bucket_hash VARCHAR(32) NOT NULL,
    horizon_bars INTEGER NOT NULL,
    scope VARCHAR(32) NOT NULL,
    bucket JSONB DEFAULT '{}'::jsonb NOT NULL,
    n INTEGER DEFAULT 0 NOT NULL,
    hits INTEGER DEFAULT 0 NOT NULL,
    misses INTEGER DEFAULT 0 NOT NULL,
    invalidated INTEGER DEFAULT 0 NOT NULL,
    pending INTEGER DEFAULT 0 NOT NULL,
    win_rate DOUBLE PRECISION,
    expectancy_pct DOUBLE PRECISION,
    ci_low DOUBLE PRECISION,
    ci_high DOUBLE PRECISION,
    win_rate_ci_low DOUBLE PRECISION,
    win_rate_ci_high DOUBLE PRECISION,
    avg_mfe_pct DOUBLE PRECISION,
    avg_mae_pct DOUBLE PRECISION,
    invalidation_rate DOUBLE PRECISION,
    baseline_excess_pct DOUBLE PRECISION,
    baseline_excess_ci_low DOUBLE PRECISION,
    baseline_excess_ci_high DOUBLE PRECISION,
    low_sample BOOLEAN DEFAULT true NOT NULL,
    computed_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    inactive_ticker_count INTEGER,  -- 0019
    CONSTRAINT pk_signal_bucket_stats PRIMARY KEY (detector_id, detector_version, bucket_hash, horizon_bars, scope)
);

CREATE TABLE watchlists (
    id SERIAL NOT NULL,
    name VARCHAR(80) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_watchlists PRIMARY KEY (id),
    CONSTRAINT uq_watchlists_name UNIQUE (name),
    CONSTRAINT ck_watchlists_name_not_blank CHECK (length(btrim(name)) > 0)
);

CREATE TABLE watchlist_items (
    id BIGSERIAL NOT NULL,
    watchlist_id INTEGER NOT NULL,
    ticker_id INTEGER NOT NULL,
    note VARCHAR(500),
    added_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_watchlist_items PRIMARY KEY (id),
    CONSTRAINT uq_watchlist_items_watchlist_ticker UNIQUE (watchlist_id, ticker_id),
    CONSTRAINT fk_watchlist_items_watchlist_id_watchlists FOREIGN KEY(watchlist_id) REFERENCES watchlists (id) ON DELETE CASCADE,
    CONSTRAINT fk_watchlist_items_ticker_id_tickers FOREIGN KEY(ticker_id) REFERENCES tickers (id) ON DELETE CASCADE
);
CREATE INDEX ix_watchlist_items_ticker_id ON watchlist_items (ticker_id);

CREATE TABLE journal_trades (
    id BIGSERIAL NOT NULL,
    symbol VARCHAR(20) NOT NULL,
    ticker_id INTEGER,
    side VARCHAR(8) NOT NULL,
    entry_date DATE NOT NULL,
    entry_price DOUBLE PRECISION NOT NULL,
    quantity DOUBLE PRECISION NOT NULL,
    entry_fees DOUBLE PRECISION DEFAULT 0 NOT NULL,
    exit_date DATE,
    exit_price DOUBLE PRECISION,
    exit_fees DOUBLE PRECISION DEFAULT 0 NOT NULL,
    stop_price DOUBLE PRECISION,
    target_price DOUBLE PRECISION,
    signal_event_id BIGINT,
    thesis VARCHAR(2000),
    exit_note VARCHAR(2000),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_journal_trades PRIMARY KEY (id),
    CONSTRAINT ck_journal_trades_side_valid CHECK (side IN ('long', 'short')),
    CONSTRAINT ck_journal_trades_entry_positive CHECK (entry_price > 0 AND quantity > 0),
    CONSTRAINT ck_journal_trades_fees_non_negative CHECK (entry_fees >= 0 AND exit_fees >= 0),
    CONSTRAINT ck_journal_trades_exit_complete CHECK ((exit_date IS NULL) = (exit_price IS NULL)),
    CONSTRAINT ck_journal_trades_exit_price_positive CHECK (exit_price IS NULL OR exit_price > 0),
    CONSTRAINT ck_journal_trades_exit_after_entry CHECK (exit_date IS NULL OR exit_date >= entry_date),
    CONSTRAINT ck_journal_trades_levels_positive CHECK ((stop_price IS NULL OR stop_price > 0) AND (target_price IS NULL OR target_price > 0)),
    CONSTRAINT fk_journal_trades_ticker_id_tickers FOREIGN KEY(ticker_id) REFERENCES tickers (id) ON DELETE SET NULL,
    CONSTRAINT fk_journal_trades_signal_event_id_signal_events FOREIGN KEY(signal_event_id) REFERENCES signal_events (id) ON DELETE SET NULL
);
CREATE INDEX ix_journal_trades_ticker_id ON journal_trades (ticker_id);
CREATE INDEX ix_journal_trades_signal_event_id ON journal_trades (signal_event_id);
CREATE TABLE api_keys (
    id SERIAL NOT NULL,
    name VARCHAR(80) NOT NULL,
    key_prefix VARCHAR(16) NOT NULL,
    key_hash VARCHAR(64) NOT NULL,
    scopes JSONB DEFAULT '["signals:read"]'::jsonb NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    revoked_at TIMESTAMP WITH TIME ZONE,
    last_used_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_api_keys PRIMARY KEY (id),
    CONSTRAINT uq_api_keys_name UNIQUE (name),
    CONSTRAINT uq_api_keys_key_prefix UNIQUE (key_prefix)
);

CREATE TABLE webhook_subscriptions (
    id SERIAL NOT NULL,
    name VARCHAR(80) NOT NULL,
    url VARCHAR(500) NOT NULL,
    secret_ref VARCHAR(64) NOT NULL,
    filters JSONB DEFAULT '{}'::jsonb NOT NULL,
    active BOOLEAN DEFAULT true NOT NULL,
    cursor_event_id BIGINT DEFAULT 0 NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_webhook_subscriptions PRIMARY KEY (id),
    CONSTRAINT uq_webhook_subscriptions_name UNIQUE (name)
);

CREATE TABLE webhook_deliveries (
    id BIGSERIAL NOT NULL,
    subscription_id INTEGER NOT NULL,
    event_id BIGINT NOT NULL,
    status VARCHAR(16) DEFAULT 'pending' NOT NULL,
    attempts INTEGER DEFAULT 0 NOT NULL,
    next_retry_at TIMESTAMP WITH TIME ZONE,
    last_status_code INTEGER,
    last_error VARCHAR(200),
    delivered_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_webhook_deliveries PRIMARY KEY (id),
    CONSTRAINT uq_webhook_deliveries_sub_event UNIQUE (subscription_id, event_id),
    CONSTRAINT fk_webhook_deliveries_subscription_id_webhook_subscriptions FOREIGN KEY(subscription_id) REFERENCES webhook_subscriptions (id) ON DELETE CASCADE,
    CONSTRAINT fk_webhook_deliveries_event_id_signal_events FOREIGN KEY(event_id) REFERENCES signal_events (id) ON DELETE CASCADE
);
CREATE INDEX ix_webhook_deliveries_status_next_retry_at ON webhook_deliveries (status, next_retry_at);

CREATE TABLE macro_series (
    id SERIAL NOT NULL,
    code VARCHAR(32) NOT NULL,
    name VARCHAR(120) NOT NULL,
    source VARCHAR(16) NOT NULL,
    source_symbol VARCHAR(40) NOT NULL,
    unit VARCHAR(24) NOT NULL,
    frequency VARCHAR(16) DEFAULT 'daily' NOT NULL,
    is_active BOOLEAN DEFAULT true NOT NULL,
    last_synced_at TIMESTAMP WITH TIME ZONE,
    last_error VARCHAR(200),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_macro_series PRIMARY KEY (id),
    CONSTRAINT uq_macro_series_code UNIQUE (code),
    CONSTRAINT ck_macro_series_source_valid CHECK (source IN ('yahoo', 'fred')),
    CONSTRAINT ck_macro_series_frequency_valid CHECK (frequency IN ('daily', 'monthly'))
);

CREATE TABLE macro_observations (
    series_id INTEGER NOT NULL,
    date DATE NOT NULL,
    value DOUBLE PRECISION NOT NULL,
    fetched_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_macro_observations PRIMARY KEY (series_id, date),
    CONSTRAINT fk_macro_observations_series_id_macro_series FOREIGN KEY(series_id) REFERENCES macro_series (id) ON DELETE CASCADE
);

CREATE TABLE corporate_actions (
    id BIGSERIAL NOT NULL,
    ticker_id INTEGER NOT NULL,
    ex_date DATE NOT NULL,
    action_type VARCHAR(16) NOT NULL,
    value DOUBLE PRECISION NOT NULL,
    source VARCHAR(16) DEFAULT 'yahoo' NOT NULL,
    detected_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_corporate_actions PRIMARY KEY (id),
    CONSTRAINT uq_corporate_actions_ticker_id_ex_date_action_type UNIQUE (ticker_id, ex_date, action_type),
    CONSTRAINT ck_corporate_actions_action_type_valid CHECK (action_type IN ('dividend', 'split')),
    CONSTRAINT ck_corporate_actions_value_positive CHECK (value > 0),
    CONSTRAINT fk_corporate_actions_ticker_id_tickers FOREIGN KEY(ticker_id) REFERENCES tickers (id) ON DELETE CASCADE
);
CREATE INDEX ix_corporate_actions_ticker_id_ex_date ON corporate_actions (ticker_id, ex_date);
CREATE TABLE price_revisions (
    id BIGSERIAL NOT NULL,
    ticker_id INTEGER NOT NULL,
    date DATE NOT NULL,
    old_close DOUBLE PRECISION NOT NULL,
    new_close DOUBLE PRECISION NOT NULL,
    detected_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    sync_id VARCHAR(100),
    CONSTRAINT pk_price_revisions PRIMARY KEY (id),
    CONSTRAINT fk_price_revisions_ticker_id_tickers FOREIGN KEY(ticker_id) REFERENCES tickers (id) ON DELETE CASCADE
);
CREATE INDEX ix_price_revisions_detected_at ON price_revisions (detected_at);
CREATE INDEX ix_price_revisions_ticker_id_date ON price_revisions (ticker_id, date);

CREATE TABLE market_regimes (
    id SERIAL NOT NULL,
    index_id INTEGER NOT NULL,
    date DATE NOT NULL,
    regime_version VARCHAR(16) NOT NULL,
    raw_state VARCHAR(16),
    state VARCHAR(16),
    close DOUBLE PRECISION NOT NULL,
    sma200 DOUBLE PRECISION,
    sma50_slope DOUBLE PRECISION,
    vol_pct DOUBLE PRECISION,
    breadth DOUBLE PRECISION,
    computed_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_market_regimes PRIMARY KEY (id),
    CONSTRAINT uq_market_regimes_index_id_date_regime_version UNIQUE (index_id, date, regime_version),
    CONSTRAINT ck_market_regimes_raw_state_valid CHECK (raw_state IS NULL OR raw_state IN ('crisis', 'bear', 'bull_volatile', 'bull', 'neutral')),
    CONSTRAINT ck_market_regimes_state_valid CHECK (state IS NULL OR state IN ('crisis', 'bear', 'bull_volatile', 'bull', 'neutral')),
    CONSTRAINT fk_market_regimes_index_id_indexes FOREIGN KEY(index_id) REFERENCES indexes (id) ON DELETE CASCADE
);

CREATE TABLE calendar_events (
    id BIGSERIAL NOT NULL,
    kind VARCHAR(16) NOT NULL,
    ticker_id INTEGER,
    event_date DATE NOT NULL,
    starts_on DATE,
    status VARCHAR(16) DEFAULT 'scheduled' NOT NULL,
    source VARCHAR(16) NOT NULL,
    source_url VARCHAR(255),
    first_seen_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    last_seen_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    superseded_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_calendar_events PRIMARY KEY (id),
    CONSTRAINT ck_calendar_events_kind_valid CHECK (kind IN ('earnings', 'fomc', 'boj', 'bi_rdg')),
    CONSTRAINT ck_calendar_events_status_valid CHECK (status IN ('scheduled', 'reported')),
    CONSTRAINT ck_calendar_events_ticker_only_for_earnings CHECK ((kind = 'earnings') = (ticker_id IS NOT NULL)),
    CONSTRAINT fk_calendar_events_ticker_id_tickers FOREIGN KEY(ticker_id) REFERENCES tickers (id) ON DELETE CASCADE
);
CREATE UNIQUE INDEX uq_calendar_events_kind_ticker_id_event_date ON calendar_events (kind, ticker_id, event_date) WHERE ticker_id IS NOT NULL;
CREATE UNIQUE INDEX uq_calendar_events_kind_event_date ON calendar_events (kind, event_date) WHERE ticker_id IS NULL;
CREATE INDEX ix_calendar_events_event_date ON calendar_events (event_date);
CREATE INDEX ix_calendar_events_ticker_id_event_date ON calendar_events (ticker_id, event_date);

-- Hidden score_v2 forward shadow (#342, migration 0015). Write-once.
CREATE TABLE score_shadow_days (
    index_code VARCHAR(16) NOT NULL,
    log_date DATE NOT NULL,
    logged_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    candidates INTEGER NOT NULL,
    eligible_rows INTEGER NOT NULL,
    distinct_scores INTEGER NOT NULL,
    edge_strategies INTEGER NOT NULL,
    edge_strategy_keys JSONB NOT NULL,
    CONSTRAINT pk_score_shadow_days PRIMARY KEY (index_code, log_date)
);

-- Versioned price corrections evaluation status (#350, migration 0016).
CREATE TABLE price_correction_status (
    correction_id VARCHAR(64) NOT NULL,
    status VARCHAR(16) NOT NULL,
    checked_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    detail VARCHAR(300),
    CONSTRAINT pk_price_correction_status PRIMARY KEY (correction_id),
    CONSTRAINT ck_price_correction_status_status_valid CHECK (status IN ('applied', 'obsolete', 'uncovered'))
);

-- Dividend price rewrite log and reports (#372, migration 0018).
CREATE TABLE price_rescales (
    id BIGSERIAL NOT NULL,
    ticker_id INTEGER NOT NULL,
    ex_date DATE NOT NULL,
    dividend DOUBLE PRECISION NOT NULL,
    factor DOUBLE PRECISION NOT NULL,
    step_date DATE NOT NULL,
    first_date DATE,
    last_date DATE,
    row_count INTEGER NOT NULL,
    signal_count INTEGER NOT NULL,
    outcome_count INTEGER NOT NULL,
    source VARCHAR(16) NOT NULL,
    applied_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    undone_at TIMESTAMP WITH TIME ZONE,
    snapshot JSONB NOT NULL,
    CONSTRAINT pk_price_rescales PRIMARY KEY (id),
    CONSTRAINT ck_price_rescales_source_valid CHECK (source IN ('sync', 'repair')),
    CONSTRAINT fk_price_rescales_ticker_id_tickers FOREIGN KEY(ticker_id) REFERENCES tickers (id) ON DELETE CASCADE
);
CREATE UNIQUE INDEX uq_price_rescales_active ON price_rescales (ticker_id, ex_date) WHERE undone_at IS NULL;

CREATE TABLE price_rescale_reports (
    ticker_id INTEGER NOT NULL,
    ex_date DATE NOT NULL,
    reason VARCHAR(16) NOT NULL,
    detail VARCHAR(300),
    detected_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_price_rescale_reports PRIMARY KEY (ticker_id, ex_date),
    CONSTRAINT ck_price_rescale_reports_reason_valid CHECK (reason IN ('disagree', 'no_dividend', 'split', 'over_limit')),
    CONSTRAINT fk_price_rescale_reports_ticker_id_tickers FOREIGN KEY(ticker_id) REFERENCES tickers (id) ON DELETE CASCADE
);

-- Separate per-market, per-direction calendar-block signal ratings (#351, #352, #353, migration 0017).
CREATE TABLE signal_market_ratings (
    detector_id VARCHAR(64) NOT NULL,
    detector_version VARCHAR(32) NOT NULL,
    strategy_id VARCHAR(128) NOT NULL,
    direction VARCHAR(16) NOT NULL,
    bucket_key VARCHAR(32) NOT NULL,
    horizon_bars INTEGER NOT NULL,
    rating_market VARCHAR(32) NOT NULL,
    bucket JSONB DEFAULT '{}'::jsonb NOT NULL,
    sample_count INTEGER DEFAULT 0 NOT NULL,
    block_count INTEGER DEFAULT 0 NOT NULL,
    block_unit VARCHAR(16) NOT NULL,
    avg_excess_return_pct DOUBLE PRECISION,
    excess_ci_low DOUBLE PRECISION,
    excess_ci_high DOUBLE PRECISION,
    avg_net_return_pct DOUBLE PRECISION,
    net_ci_low DOUBLE PRECISION,
    net_ci_high DOUBLE PRECISION,
    stock_avg_return_pct DOUBLE PRECISION,
    week_excess_ci_low DOUBLE PRECISION,
    week_excess_ci_high DOUBLE PRECISION,
    edge_status VARCHAR(16) DEFAULT 'unproven' NOT NULL,
    profit_status VARCHAR(16) DEFAULT 'unproven' NOT NULL,
    actionable BOOLEAN DEFAULT false NOT NULL,
    computed_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    inactive_ticker_count INTEGER,  -- 0019
    provisional_close_count INTEGER,  -- 0019
    CONSTRAINT pk_signal_market_ratings PRIMARY KEY (detector_id, detector_version, strategy_id, direction, bucket_key, horizon_bars, rating_market),
    CONSTRAINT ck_signal_market_ratings_direction_valid CHECK (direction IN ('bullish', 'bearish')),
    CONSTRAINT ck_signal_market_ratings_block_unit_valid CHECK (block_unit IN ('month', 'quarter')),
    CONSTRAINT ck_signal_market_ratings_edge_status_valid CHECK (edge_status IN ('edge', 'no_edge', 'unproven')),
    CONSTRAINT ck_signal_market_ratings_profit_status_valid CHECK (profit_status IN ('profitable', 'losing', 'unproven'))
);
CREATE INDEX ix_signal_market_ratings_lookup ON signal_market_ratings (detector_id, detector_version, bucket_key, horizon_bars, rating_market);

CREATE TABLE score_shadow_rows (
    index_code VARCHAR(16) NOT NULL,
    log_date DATE NOT NULL,
    ticker_id INTEGER NOT NULL,
    symbol VARCHAR(20) NOT NULL,
    score DOUBLE PRECISION,
    agreement DOUBLE PRECISION NOT NULL,
    freshness DOUBLE PRECISION NOT NULL,
    edge DOUBLE PRECISION NOT NULL,
    has_viable_signal BOOLEAN NOT NULL,
    liquidity_tier VARCHAR(8) NOT NULL,
    median_traded_value_20d DOUBLE PRECISION,
    signals JSONB NOT NULL,
    CONSTRAINT pk_score_shadow_rows PRIMARY KEY (index_code, log_date, ticker_id),
    CONSTRAINT fk_score_shadow_rows_index_code_score_shadow_days FOREIGN KEY(index_code, log_date) REFERENCES score_shadow_days (index_code, log_date)
);

CREATE FUNCTION score_shadow_write_once() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'score_v2 shadow log is write-once (#342)'; END $$;
CREATE TRIGGER score_shadow_days_write_once BEFORE UPDATE OR DELETE ON score_shadow_days FOR EACH ROW EXECUTE FUNCTION score_shadow_write_once();
CREATE TRIGGER score_shadow_rows_write_once BEFORE UPDATE OR DELETE ON score_shadow_rows FOR EACH ROW EXECUTE FUNCTION score_shadow_write_once();

-- Membership history and provisional closes (#355, migration 0019).
CREATE TABLE index_membership_periods (
    id BIGSERIAL NOT NULL,
    index_id INTEGER NOT NULL,
    ticker_id INTEGER NOT NULL,
    joined_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    removed_at TIMESTAMP WITH TIME ZONE,
    removed_at_estimated BOOLEAN DEFAULT false NOT NULL,
    CONSTRAINT pk_index_membership_periods PRIMARY KEY (id),
    CONSTRAINT fk_index_membership_periods_index_id_indexes FOREIGN KEY(index_id) REFERENCES indexes (id) ON DELETE CASCADE,
    CONSTRAINT fk_index_membership_periods_ticker_id_tickers FOREIGN KEY(ticker_id) REFERENCES tickers (id) ON DELETE CASCADE
);
CREATE INDEX ix_index_membership_periods_ticker ON index_membership_periods (ticker_id, index_id);
CREATE UNIQUE INDEX uq_index_membership_periods_open ON index_membership_periods (index_id, ticker_id) WHERE removed_at IS NULL;
-- Trigger index_tickers_membership_history (function record_index_membership) keeps it current.

CREATE TABLE signal_provisional_closes (
    event_id BIGINT NOT NULL,
    horizon_bars INTEGER NOT NULL,
    status VARCHAR(16) NOT NULL,
    close_date DATE NOT NULL,
    close_price DOUBLE PRECISION NOT NULL,
    raw_return_pct DOUBLE PRECISION NOT NULL,
    exit_return_pct DOUBLE PRECISION NOT NULL,
    computed_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_signal_provisional_closes PRIMARY KEY (event_id, horizon_bars),
    CONSTRAINT ck_signal_provisional_closes_status_valid CHECK (status IN ('hit', 'miss')),
    CONSTRAINT fk_signal_provisional_closes_event_id_signal_outcomes FOREIGN KEY(event_id, horizon_bars) REFERENCES signal_outcomes (event_id, horizon_bars) ON DELETE CASCADE
);

-- Log of corrected late signal dates (#381, migration 0020).
CREATE TABLE signal_late_date_fixes (
    id BIGSERIAL NOT NULL,
    run_id INTEGER NOT NULL,
    event_id BIGINT NOT NULL,
    symbol VARCHAR(32) NOT NULL,
    market VARCHAR(32) NOT NULL,
    detector_id VARCHAR(64) NOT NULL,
    old_date DATE NOT NULL,
    new_date DATE NOT NULL,
    fixed_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    restored_at TIMESTAMP WITH TIME ZONE,
    snapshot JSONB NOT NULL,
    CONSTRAINT pk_signal_late_date_fixes PRIMARY KEY (id),
    CONSTRAINT fk_signal_late_date_fixes_event_id_signal_events FOREIGN KEY(event_id) REFERENCES signal_events (id) ON DELETE CASCADE
);
CREATE INDEX ix_signal_late_date_fixes_run ON signal_late_date_fixes (run_id);
CREATE INDEX ix_signal_late_date_fixes_event ON signal_late_date_fixes (event_id);

```

---

## Changelog

| Version | Date | Changes |
|---------|------|---------|
| 1.22.1 | 2026-12-22 | No schema change (#380): `price_rescales.snapshot` is emptied to `{}` after `DIVIDEND_SNAPSHOT_RETENTION_DAYS` (default 90); the log row stays. |
| 1.22.0 | 2026-12-22 | Revision `0021` (#374), expand-only: nullable `tickers.signals_backfilled_at`, set for tickers that already have an event stored more than 30 days after its own date. No signal or price row is changed or deleted. Chained onto `0020`. |
| 1.21.0 | 2026-12-22 | Revision `0020` (#381), expand-only: new `signal_late_date_fixes`, the log that `restore-late-dates` reads. No stored row is changed or deleted. Chained onto `0019`. |
| 1.20.0 | 2026-12-18 | Revision `0019` (#355), expand-only: new `index_membership_periods` (filled by a trigger on `index_tickers`, backfilled from current memberships) and `signal_provisional_closes`; nullable `inactive_ticker_count` on `signal_bucket_stats` and `signal_market_ratings`, `provisional_close_count` on `signal_market_ratings`. No stored row is changed or deleted. |
| 1.19.0 | 2026-12-17 | Revision `0018` (#372), expand-only: new `price_rescales` (dividend rewrite log with undo snapshot) and `price_rescale_reports`. No stored price changes until `DIVIDEND_REWRITE_ENABLED` is set or `python -m app.rescale repair --write` is run. Chained onto `0017`. |
| 1.18.0 | 2026-12-16 | Revision `0017` (#351, #352, #353), expand-only: new `signal_market_ratings` table keyed by `(detector_id, detector_version, strategy_id, direction, bucket_key, horizon_bars, rating_market)`. Filled in the same pass as `signal_bucket_stats`; `signal_bucket_stats` stays untouched for `#342`. Chained onto `0016`. |
| 1.17.0 | 2026-12-14 | Revision `0015` (hidden `score_v2` forward shadow, #342), expand-only: new write-once tables `score_shadow_days` and `score_shadow_rows`, filled after the daily JCI sync. Nothing is backfilled; no API route reads them. Chained onto `0014`. |
| 1.16.2 | 2026-12-12 | No schema change, no migration. `signal_bucket_stats` bootstrap CIs use one generator per row, seeded from the rebuild seed plus `(detector_id, detector_version, bucket_hash, horizon_bars)` (#319), instead of one generator shared by all rows in key order. Identical events now give identical CIs in every scope and run. Rows refresh at the next `rebuild_bucket_stats`. |
| 1.16.1 | 2026-12-12 | No schema change, no migration. `signal_bucket_stats.baseline_excess_*` use a past-only rolling **mean** baseline instead of the v1.16.0 median (#302 reopen): the arithmetic mean of the ticker's H-bar simple returns ending before the signal date, last 504, at least 60. Rows refresh at the next `rebuild_bucket_stats`. |
| 1.16.0 | 2026-12-12 | No schema change, no migration. `signal_bucket_stats.baseline_excess_pct` / `_ci_low` / `_ci_high` are now computed against a past-only baseline (#302): the median of the ticker's H-bar returns ending before each signal date, over the last 504 returns, with at least 60 required. Before, it was the full-history arithmetic mean, which used look-ahead. The median of log returns equals the log of the median simple return, so the two choices agree. Rows refresh at the next `rebuild_bucket_stats`. |
| 1.15.0 | 2026-12-11 | Revision `0014` (calendar events, #282), expand-only: new `calendar_events` table (earnings and central-bank meeting dates, append-only with `superseded_at`). Chained onto `0013`. |
| 1.14.0 | 2026-12-10 | Revision `0013` (market regime, #144), expand-only: new `market_regimes` table. Chained onto `0012` (#192, DB 1.13.0), which merged first. |
| 1.13.0 | 2026-12-10 | Revision `0012` (corporate actions, #192), expand-only: new `corporate_actions` table. No stored price is rewritten. Chained onto `0010` (head after #193). |
| 1.12.0 | 2026-12-10 | Revision `0010` (data health, #193), expand-only: new `price_revisions` table, written by the sync before a stored close is overwritten and pruned after `DATA_HEALTH_RETENTION_DAYS`. No existing table changes. Chained onto `0011` (#143, DB 1.11.0), which merged first; the head is now `0010`. |
| 1.11.0 | 2026-12-10 | Revision `0011` (macro series, #143), expand-only: new `macro_series` and `macro_observations`. Chained onto `0009` (#189); `0010` stays reserved for #193 (price_revisions). |
| 1.10.0 | 2026-12-10 | Revision `0009` (expand-only, #189): nullable `signal_events.liquidity_tier` and `mcap_tier` with check constraints (`low`/`mid`/`high`/`unknown`). Filled once per event by every signal backfill/update run or `python -m app.signals assign-tiers`, from data dated on or before `signal_date`; never rewritten. Not part of `bucket`/`bucket_hash`. |
| 1.9.0 | 2026-12-10 | Revision `0008` (multi-market, #140), expand-only: `indexes` and `tickers` get `exchange`, `currency`, `timezone`, `asset_class` (backfilled from the home index; existing rows become `IDX`/`IDR`/`Asia/Jakarta`/`equity`); `tickers.provider_symbol`; `uq_tickers_symbol` replaced by `uq_tickers_exchange_symbol (exchange, symbol)`; new `index_tickers` membership table backfilled from `tickers.index_id`; `signal_outcomes.fee_profile`. No data is deleted or rewritten; the downgrade fails if two tickers share a symbol across exchanges. |
| 1.8.0 | 2026-12-10 | Revision `0007` (expand-only): nullable `signal_bucket_stats.baseline_excess_ci_low` / `baseline_excess_ci_high`, the 95% `(symbol, ISO week)` cluster-bootstrap CI of `baseline_excess_pct`, used for the API `edge_status` gate (#186). Filled by the next `rebuild_bucket_stats` (post-sync or `python -m app.signals`); rows from before read as `unproven`. |
| 1.7.0 | 2026-12-10 | Revision `0006`: added `api_keys`, `webhook_subscriptions` and `webhook_deliveries` tables (#155). Expand-only. |
| 1.6.0 | 2026-12-10 | Revision `0005`: added `journal_trades` (#191). Expand-only. |
| 1.5.0 | 2026-12-10 | Revision `0004`: added `watchlists` and `watchlist_items` tables (#190). Expand-only. |
| 1.4.0 | 2026-12-09 | Revision `0003`: added `signal_events`, `signal_outcomes`, and `signal_bucket_stats` tables for persisted historical signal detection, outcome grading, and market-wide bucket statistics (#132). |
| 1.3.1 | 2026-12-07 | No schema change. `key_metrics` and `tickers.name`/`sector`/`industry` are now filled by the sync worker (see the `key_metrics` section). `sync_status.status = 'error'` with `error_message` `NoPriceDataError: ...` marks a ticker the source has no data for on a first or full sync. |
| 1.3.0 | 2026-11-15 | Revision `0002`: `sync_jobs.failed_tickers INTEGER NOT NULL DEFAULT 0`. Sync upserts use `ON CONFLICT` on `uq_prices_ticker_id_date` and `uq_technical_indicators_natural_key` and skip unchanged rows. |
| 1.2.0 | 2026-11-15 | PostgreSQL 18 only, and the schema is managed by Alembic (`0001_baseline`), replacing `init_db.py` and SQLite support. Natural key `uq_technical_indicators_natural_key UNIQUE NULLS NOT DISTINCT (ticker_id, indicator_type, window_period, date)` replaces `ix_ticker_indicator_date`. `prices.id` and `technical_indicators.id` are BIGSERIAL. `ON DELETE CASCADE` on all ticker and index foreign keys (index hard delete now cascades as the API documents). NOT NULL with server defaults on flags, counters, statuses and creation timestamps. CHECK constraints on `sync_status.status` and `sync_jobs.status`. All timestamps are TIMESTAMPTZ. Constraint names follow the `pk_/uq_/fk_/ck_/ix_` convention. Redundant indexes are dropped and `ix_prices_date` is added. No upgrade path from older databases (fresh start). |
| 1.1.0 | 2026-04-28 | Triangle pattern feature complete: on-demand detection for symmetrical, ascending, and descending triangles with potential and breakout states via `/charts/{ticker_symbol}/triangles` and `/screener/triangles` APIs. No schema changes; detection runs on-demand from existing `prices` data. |
| 1.0.1 | 2026-04-14 | Documented MACD mode-aware storage conventions in `technical_indicators` using `indicator_type` values `macd_sma` and `macd_ema`, plus legacy `macd` compatibility during migration/backfill. |
| 1.0.0 | 2026-04-10 | First stable schema release docs. Confirmed ORM alignment for all active tables/constraints, clarified sync job status compatibility (`running` legacy mapped to `in_progress` at API layer), and corrected `technical_indicators.ticker_id` as NOT NULL in table docs. |
| 0.2.3 | 2026-04-10 | Aligned schema docs to active models: added `sync_status` table, updated `prices`/`technical_indicators` IDs to integer auto-increment, adjusted nullable fields and float types, documented `key_metrics` unique constraint (`ticker_id`, `observation_date`), and expanded `sync_jobs` statuses plus `error_message`. |
| 0.2.2 | 2026-04-07 | Added `technical_indicators` table to schema docs (columns, relationships, SQL DDL, and performance indexes) |
| 0.2.1 | 2026-04-06 | Added `yfinance_suffix` column to indexes table for exchange-specific suffix support |
| 0.2.0 | 2026-04-02 | Added full OHLCV to prices; added industry/is_active/created_at to tickers; added ticker_count/is_active/created_at to indexes; added pbv/dividend_yield/roe/fiscal_quarter/last_updated to key_metrics; added id/index_id/current_ticker/timestamps to sync_jobs; added idx_sync_jobs_status |
| 0.1.1 | 2026-04-02 | Converted key_metrics to time-series; simplified schema |
| 0.1.0 | 2026-04-01 | Initial database design |