# Signal History Design (v0.3, planned)

> **Status: approved design, not yet implemented** (milestone M2; issues #131, #132, #133, #135, #136, #138).
> When an endpoint or table ships, its PR moves that part into `API_CONTRACT.md` / `DB_DESIGN.md` (those files describe only what exists) and marks it shipped here.

Goal: every detector StockHub runs (divergence, triangle, and any future one) automatically gets
1. detection of every historical occurrence across a ticker's full history,
2. grading of whether price went as expected,
3. chart layers, an inspector and win rates per ticker, per view range and across similar setups,

with no one-off plumbing per detector.

Approved by Aditya on 2026-12-09 (Revised Joint Plan v2). Quant rules signed off by Mirabel on the same day.

---

## 1. Detector plugins (`backend/app/detectors/`, #131)

- A `SignalDetector` protocol and a registry (`@register_detector`).
- Each plugin declares:
  - identity: `id`, `name`, `version` (semver), `description`;
  - parameters: `default_params`, `params_hash`;
  - data needs: `required_inputs` (e.g. `ohlcv`, `rsi_14`), `min_bars`, `lookback_bars` (the trailing window an incremental rescan needs);
  - classification: `sub_types`;
  - grading config: `default_horizon`, invalidation rule, optional target rule, `dedup_cooldown_bars`;
  - `bucket_keys`, up to 3 categorical keys.
- `scan(bars, params=None, *, start_idx=0) -> list[DetectedSignal]`:
  - It is pure and causal: bar `i` sees only `bars[:i+1]`.
  - It makes no DB calls.
- `DetectedSignal` fields:
  - `detector_id`, `detector_version`, `params_hash`;
  - `dedup_key`, which stays stable across rescans;
  - `sub_type`, `direction` (`bullish` | `bearish`);
  - `signal_date`: the confirming bar, never the pivot. It does not repaint.
  - `entry_price`: the close of the signal bar, unadjusted as stored at grading time;
  - `invalidation_level`, optional `target_level`;
  - `geometry`: pivots, lines, zones for the chart;
  - `context`: e.g. `volume_ratio`, `confidence_score`, liquidity tier;
  - `bucket`: values of the detector's `bucket_keys`.
- The divergence and triangle adapters are thin wrappers around the existing services. FV-covered functions stay unchanged. Divergence uses `p1.low` as `invalidation_level` (decision #72).

### Detector versions (#187)

- The registry holds several versions per detector id. The first registered version is the default; another is added with `register_detector(..., default=False)`.
- Endpoints, screeners and the post-sync update use the default version only. `get_detector(id, version)` and the CLI spec `id@version` (e.g. `--detectors divergence@1.1.0`) reach the others.
- Events, outcomes and bucket stats are keyed by `detector_version`, so versions are stored side by side and never overwrite each other.
- `divergence` 1.1.0 (experimental, not default): the same patterns as 1.0.0, invalidation at `entry - k x ATR(14)` (Wilder, k = 1.5), and optional point-in-time filters `close > SMA200` and a 20-bar median traded value floor. The old `p1.low` level stays in `context.p1_low_invalidation`.
- Switching the default needs Mirabel's sign-off on the pre-registered walk-forward (`python -m app.signals walkforward --index JCI`, plan on #187): dev ≤ 2023-12-31 with a 60-bar purge, test ≥ 2024-01-01 touched once, cluster-bootstrap CI of excess over random entry, net of fees.

## 2. Grading rules (shared; Mirabel's sign-off)

| Item | Rule |
|---|---|
| Horizons | 5, 10, 20 (default), 60 trading bars after `signal_date` |
| Fee | Round-trip `fee_bps` from the ticker's cost profile (#140, signed off by Mirabel): IDX `idx` 40 bps; US equities and ETFs `id_retail` 70 bps (default, Indonesian retail app) or `us_zero_commission` 25 bps; SGX/KLSE/HKEX/TSE and unknown markets `placeholder` 70 bps. Pick a non-default profile per market with `MARKET_FEE_PROFILES` (JSON, e.g. `{"US_EQ": "us_zero_commission"}`). FX conversion is not part of grading. The profile name is stored in `signal_outcomes.fee_profile` |
| Returns | `raw_return_pct` = close at bar H vs `entry_price`, signed by direction (bearish signals gain when price falls); `net_return_pct = raw_return_pct - fee_bps / 100` (both in percent) |
| `pending` | Fewer than H bars elapsed and not invalidated |
| `invalidated` | A **close** beyond `invalidation_level` on or before bar H (below for bullish, above for bearish). Wicks do not invalidate |
| `hit` | Not invalidated through bar H and `net_return_pct > 0` at bar H |
| `miss` | Not invalidated through bar H and `net_return_pct <= 0` at bar H |
| MFE / MAE | From intraday highs and lows over bars 1..H, signed by direction |
| Win rate | `hits / (hits + misses + invalidated)`; resolved signals only, pending excluded |
| Exit return | `exit_return_pct`: for `hit`/`miss`, the net return at bar H; for `invalidated`, the net return at the **close of the invalidation bar** (stop discipline; daily bars can gap through the level, so not the level itself). `net_return_pct` at bar H is kept as a research field |
| Expectancy | Mean `exit_return_pct` of resolved signals (headline). `invalidation_rate` is reported separately |
| Baseline | Ticker-matched random-date baseline (as `app/evaluation`); report excess return |
| Confidence | Cluster-bootstrap 95% CI on win rate and expectancy |
| Low sample | `low_sample = true` when `n < 30`; the UI then shows raw counts and suppresses colouring |

### Similarity buckets (2-3 keys per detector)

| Detector | Keys |
|---|---|
| Divergence | `sub_type` (`regular`, `hidden`), `grade` (`oversold`, `neutral`). Optional third key `liquidity_tier` (`high`, `mid`, `low`) only once sample density holds |
| Triangle | `direction` (`bullish`, `bearish`), `confidence_tier` (`high` >= 75, `mid` 50-74, `low` < 50), `volume_tier` (`high` >= 1.2x, `normal` 0.7-1.2x, `low` < 0.7x) |
| Future detectors | Up to 3 registered keys (`bucket_key_1..3`) |

### Stocks that leave the market (#355)

- **Nothing is deleted.** A ticker that leaves an index keeps its prices, signals and outcomes, and stays in every track record. `index_membership_periods` records each stay.
- **Stopped trading** is judged by traded volume: 20 stored bars with volume 0 after the last traded bar (a suspension), or, for IDX only (its list is the whole exchange), off the list while the exchange has traded 20 sessions since the stock's last trade. Missing bars alone never stop a listed stock. 20 sessions is our assumption, not an exchange rule. Equities and ETFs only.
- **Provisional close.** Each open outcome on such a stock, with a signal dated before the last trade, is closed at the last traded close (`hit` if the net return is positive, else `miss`; same fee as the outcome). It is recomputed on every stats rebuild, so it disappears when trading resumes.
- **Log and report (#385).** After each committed stats rebuild (daily sync, `backfill`, `update`, `rebuild-stats`) the job log gets one `provisional stop` line per stock that got its first provisional close (ticker, market, last trade date, rule `zero_volume` or `off_list`), one `provisional restart` line per stock that had one and no longer meets the rule (with the date it traded again, `none` if it is only back on the list), and a `provisional report` line for all markets and for each market with something to count: stopped stocks with an open signal, by rule, closes, new stops and restarts since the last rebuild. The previous set is the stored closes, so a stock whose open signals were all graded meanwhile is no longer followed and its return is not logged.
- **One market at a time (#363).** The daily step refreshes and reports only the rating market that synced, so its `market=ALL` line is the total of that market. `backfill` and `rebuild-stats` cover every market.
- **Where it counts.** Only `signal_market_ratings` (#351-#353). `signal_outcomes` and the legacy `signal_bucket_stats` numbers are unchanged, because the #342 shadow reads them.
- **Limits.** The last traded price can flatter a real delisting, where holders may recover less or nothing. A stock dropped from a selective index that keeps trading is no longer fetched, so its open signals stay `pending`.

## 3. Storage (#132 — shipped in `DB_DESIGN.md` v1.4.0, migration `0003`)

Signals are persisted, not computed per request. A full-history scan costs about 3-6 s per ticker for two detectors on 2 vCPU (Shinobu's measurement, 2026-12-09). That is too slow for chart switching, and market-wide buckets need every ticker.

| Table | Key | Content |
|---|---|---|
| `signal_events` | PK `id` BIGSERIAL; UNIQUE `(ticker_id, detector_id, detector_version, params_hash, dedup_key)` | `signal_date`, `direction`, `sub_type`, `entry_price`, `invalidation_level`, `target_level`, `geometry` JSONB, `context` JSONB, `bucket` JSONB, `liquidity_tier`, `mcap_tier` (fire-time terciles, #189), `created_at`. Immutable once written (tiers are set once, after insert) |
| `signal_outcomes` | PK `(event_id, horizon_bars)` | `status`, `raw_return_pct`, `net_return_pct` (bar H), `exit_return_pct`, `exit_bar`, `fee_bps`, `fee_profile`, `mfe_pct`, `mae_pct`, `bars_to_invalidation`, `target_hit`, `bars_to_target`, `resolved_at`. Only `pending` rows are updated; a resolved row is final |
| `signal_bucket_stats` | PK `(detector_id, detector_version, bucket_hash, horizon_bars, scope)` | `bucket` JSONB, `n`, `hits`, `misses`, `invalidated`, `win_rate`, `expectancy_pct`, CI bounds, `avg_mfe_pct`, `avg_mae_pct`, `baseline_excess_pct`, `low_sample`, `computed_at`. Rebuilt after each grading run; the daily step rebuilds only the market that synced plus `ALL` (#363) |

Further notes:
- **Indexes:** `signal_events (ticker_id, detector_id, signal_date)` and `signal_events (detector_id, signal_date)`.
- **Detector versions:** a new detector version writes new events. Old versions stay queryable, and the API defaults to the current version.
- **Updates:** a one-time backfill CLI, chunked and streaming per ticker, runs under the guarded job wrapper (#138). After each sync, an incremental pass rescans each ticker's trailing `lookback_bars` window, writes new events, and grades matured `pending` rows.
- **Size estimate for JCI:** about 62k events and 250k outcome rows, below 100 MB.

## 4. API (#133 — shipped in `API_CONTRACT.md` v1.3.0)

All endpoints are read-only and live under `/api/v1`.

### `GET /detectors`
Registry for the UI, which builds its layer list from it.
```json
{ "detectors": [ { "id": "divergence", "name": "Bullish RSI divergence", "version": "1.0.0",
  "description": "...", "directions": ["bullish"], "sub_types": ["regular", "hidden"],
  "horizons": [5, 10, 20, 60], "default_horizon": 20, "bucket_keys": ["sub_type", "grade"],
  "overlay_kind": "lines", "default_params": {} } ] }
```

### `GET /tickers/{symbol}/signals/history`
Query: `detector_id` (csv, default all), `start_date`, `end_date` (the view range; default full history), `horizon` (default 20), `include_pending` (default true).
```json
{ "symbol": "BBNI", "horizon": 20,
  "events": [ { "id": 123, "detector_id": "triangle", "detector_version": "1.0.0",
    "signal_date": "2026-03-02", "direction": "bullish", "sub_type": "symmetrical",
    "entry_price": 4410, "invalidation_level": 4300, "target_level": 4700,
    "bucket": { "direction": "bullish", "confidence_tier": "high", "volume_tier": "high" },
    "geometry": {}, "context": {},
    "outcomes": { "5": { "status": "hit", "raw_return_pct": 2.1, "net_return_pct": 1.7,
      "exit_return_pct": 1.7, "mfe_pct": 3.0, "mae_pct": -0.8, "bars_to_invalidation": null } } } ],
  "ticker_summary": { "triangle": "<AuditStats>" },
  "view_summary": { "triangle": "<AuditStats>" },
  "similar_summary": { "triangle": "<AuditStats + matched_keys>" } }
```
`AuditStats` = `{ n, hits, misses, invalidated, pending, win_rate, expectancy_pct, ci_low, ci_high, avg_mfe_pct, avg_mae_pct, invalidation_rate, baseline_excess_pct, low_sample, horizon }`.

### `GET /signals/summary`
Query: `detector_id` (required), bucket key filters, `horizon`, `index_code`. Returns market-wide `AuditStats` from `signal_bucket_stats`.

### `GET /signals/{event_id}/similar`
Query: `horizon`. Returns the event's bucket `AuditStats` plus `recent_examples` (`symbol`, `signal_date`, `entry_price`, `net_return_pct`, `status`). It is shared by the chart inspector and the screener's expandable row.

Errors follow `API_CONTRACT.md` section 11: `404` for an unknown ticker, event or detector, and `400`/`422` for bad parameters.

## 5. Frontend (#134, #135, #136)

- **Toolbar:** a range control (1M, 3M, 6M, 1Y, ALL), plus Indicators and Overlays popovers and a Signal Audit panel (docked at xl, a sheet below that). The state lives in the URL; `?mode=` stays as an alias.
- **Markers:**
  - hit: green arrow;
  - miss: red circle;
  - invalidated: amber cross;
  - pending: square.

  Shapes differ as well as colours, for colour-blind users.
- **Hover and click:** hover shows the result in the fixed-height HUD; a click pins the inspector, with every horizon, MFE/MAE and the invalidation.
- **Win-rate panel:** tabs "This ticker" (view range or full history) and "Similar setups". When `low_sample` is true it shows raw counts and a Low sample badge.
- **Screener:** one compact edge column, plus an expandable row that uses `/signals/{event_id}/similar`.

## Changelog

| Version | Date | Changes |
|---------|------|---------|
| 0.3 | 2026-12-10 | Detector versions side by side; divergence 1.1.0 candidate (ATR invalidation, trend and liquidity filters) and the walk-forward CLI (#187). Default stays 1.0.0. |
| 0.2 | 2026-12-09 | Mirabel: headline expectancy books invalidated signals at the close of the invalidation bar (`exit_return_pct`, `exit_bar`); bar-H `net_return_pct` stays as a research field. |
| 0.1 | 2026-12-09 | Approved design (#130): detector plugin interface, grading rules from Mirabel's sign-off, persisted tables, read-only endpoints, chart UX. |
