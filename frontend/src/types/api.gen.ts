/**
 * Generated from the backend OpenAPI schema by scripts/api-types.mjs. Do not edit by hand:
 * run `npm run types:gen` after a backend API change, and `npm run types:check` to verify.
 */

export interface paths {
    "/": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Root */
        get: operations["root__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/alerts/signals": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Audited signal alerts (agent API) */
        get: operations["list_signal_alerts_api_v1_alerts_signals_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/calendar/events": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Calendar Events
         * @description Earnings dates of a ticker and FOMC, BoJ and BI meeting dates. Read-only.
         */
        get: operations["get_calendar_events_api_v1_calendar_events_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/charts/{ticker_symbol}/divergences": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Ticker Divergences */
        get: operations["get_ticker_divergences_api_v1_charts__ticker_symbol__divergences_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/charts/{ticker_symbol}/triangles": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Ticker Triangles */
        get: operations["get_ticker_triangles_api_v1_charts__ticker_symbol__triangles_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/detectors": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Detectors
         * @description List all registered signal detectors with maturity labels and measured track records.
         */
        get: operations["get_detectors_api_v1_detectors_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/fx/rates": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Fx Rates
         * @description Cross rates between USD, IDR, SGD, HKD, MYR and JPY from the daily Yahoo FX closes.
         */
        get: operations["get_fx_rates_api_v1_fx_rates_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/health/data": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Data Health
         * @description Post-sync data checks: stale bars, missing sessions, zero/null OHLC, history rewrites,
         *     missed syncs and results of the scheduled jobs. The overall status is the worst check status.
         */
        get: operations["data_health_api_v1_health_data_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/indexes": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Indexes
         * @description List all indexes with optional filtering.
         *
         *     Returns list of indexes with their details.
         */
        get: operations["list_indexes_api_v1_indexes_get"];
        put?: never;
        /**
         * Create Index
         * @description Create a new market index.
         *
         *     Returns the created index.
         */
        post: operations["create_index_api_v1_indexes_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/indexes/{index_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Index
         * @description Get a single index by ID.
         *
         *     Returns the index details.
         */
        get: operations["get_index_api_v1_indexes__index_id__get"];
        put?: never;
        post?: never;
        /**
         * Delete Index
         * @description Delete an index.
         *
         *     By default, performs a soft delete (sets is_active=False).
         *     Set hard_delete=true to permanently remove the index.
         *
         *     Note: Hard delete will cascade delete all associated tickers and their data.
         */
        delete: operations["delete_index_api_v1_indexes__index_id__delete"];
        options?: never;
        head?: never;
        /**
         * Update Index
         * @description Update an existing index.
         *
         *     Supports partial updates (only provided fields are updated).
         */
        patch: operations["update_index_api_v1_indexes__index_id__patch"];
        trace?: never;
    };
    "/api/v1/indicators/available-types": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Available Indicator Types
         * @description List all available indicator types that can be computed
         */
        get: operations["get_available_indicator_types_api_v1_indicators_available_types_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/indicators/{ticker_symbol}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Indicators
         * @description Get technical indicators for a ticker.
         *
         *     - **ticker_symbol**: Stock symbol (e.g., 'BBCA')
         *     - **indicator_type**: Optional filter - sma, ema, macd, macd_sma, macd_ema, rsi, vwap
         *     - **window_period**: Optional filter for MA periods
         */
        get: operations["get_indicators_api_v1_indicators__ticker_symbol__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/indicators/{ticker_symbol}/latest": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Latest Indicators
         * @description Get the most recent indicator values for a ticker.
         *     Returns the latest computed values for all indicator types.
         */
        get: operations["get_latest_indicators_api_v1_indicators__ticker_symbol__latest_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/journal/summary": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Journal Summary
         * @description Win rate, average R and signal agreement over closed trades, overall and per detector.
         */
        get: operations["journal_summary_api_v1_journal_summary_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/journal/trades": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Trades
         * @description Journal entries, newest entry date first, with P&L, R and the linked signal's outcome.
         */
        get: operations["list_trades_api_v1_journal_trades_get"];
        put?: never;
        /**
         * Create Trade
         * @description Log a trade. 404 for an unknown symbol or signal event; 400 when the signal is for
         *     another ticker.
         */
        post: operations["create_trade_api_v1_journal_trades_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/journal/trades/{trade_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Trade
         * @description One journal entry.
         */
        get: operations["get_trade_api_v1_journal_trades__trade_id__get"];
        put?: never;
        post?: never;
        /**
         * Delete Trade
         * @description Delete a journal entry.
         */
        delete: operations["delete_trade_api_v1_journal_trades__trade_id__delete"];
        options?: never;
        head?: never;
        /**
         * Update Trade
         * @description Edit, close (set exit_date and exit_price) or reopen (clear both) a trade.
         */
        patch: operations["update_trade_api_v1_journal_trades__trade_id__patch"];
        trace?: never;
    };
    "/api/v1/lab/audit": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Lab Audit
         * @description Historical audit of stored signals matching any of the rules, as one portfolio.
         */
        post: operations["lab_audit_api_v1_lab_audit_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/lab/shadow": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Lab Shadow
         * @description Live detector leaderboard with shadow paper portfolios (#154). Read-only.
         */
        get: operations["lab_shadow_api_v1_lab_shadow_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/macro/series": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Macro Series
         * @description Tracked macro series with their newest observation. Empty until the first macro sync.
         */
        get: operations["list_macro_series_api_v1_macro_series_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/macro/series/{code}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Macro Series
         * @description Observations of one series, oldest first. Codes are case-insensitive.
         */
        get: operations["get_macro_series_api_v1_macro_series__code__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/market/regime": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Daily market regime of an index */
        get: operations["get_market_regime_api_v1_market_regime_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/prices/{symbol}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Price History
         * @description Get historical price data for a ticker
         */
        get: operations["get_price_history_api_v1_prices__symbol__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/prices/{symbol}/latest": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Latest Price
         * @description Get the latest price for a ticker
         */
        get: operations["get_latest_price_api_v1_prices__symbol__latest_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/screener": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Stock Screener
         * @description Stock screener with technical presets and fundamental/price filters.
         *
         *     Returns tickers matching the criteria.
         */
        get: operations["stock_screener_api_v1_screener_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/screener/divergences": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Divergence Screener */
        get: operations["get_divergence_screener_api_v1_screener_divergences_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/screener/fundamentals": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Fundamentals Screener
         * @description Active tickers with their latest fundamentals. A range filter drops rows where that
         *     field is missing; leave it unset to keep them.
         */
        get: operations["fundamentals_screener_api_v1_screener_fundamentals_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/screener/fundamentals/coverage": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Fundamentals Coverage
         * @description How many active tickers have each fundamental field in their latest metrics row.
         */
        get: operations["fundamentals_coverage_api_v1_screener_fundamentals_coverage_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/screener/triangles": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Triangle Screener */
        get: operations["get_triangle_screener_api_v1_screener_triangles_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/signals/compare": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Compare Detector Versions
         * @description Per-horizon AuditStats of two detector versions over all their buckets (#188).
         */
        get: operations["compare_detector_versions_api_v1_signals_compare_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/signals/confluence": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Signal Confluence
         * @description Rank tickers by agreement count, then freshness (#151, #340). Ranking not validated.
         */
        get: operations["get_signal_confluence_api_v1_signals_confluence_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/signals/summary": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Signals Summary
         * @description Return market-wide AuditStats for a detector and optional bucket filters.
         */
        get: operations["get_signals_summary_api_v1_signals_summary_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/signals/{event_id}/similar": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Similar Signals
         * @description Return bucket AuditStats and recent similar historical examples for one signal event.
         */
        get: operations["get_similar_signals_api_v1_signals__event_id__similar_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/stats": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Platform Stats
         * @description Get platform statistics for the Hero section.
         *
         *     Returns aggregate data for the Landing Page Hero section.
         */
        get: operations["get_platform_stats_api_v1_stats_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/sync/discover/{index_code}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Discover Tickers
         * @description Discover and sync ticker list for an index from the remote source.
         *
         *     This will add new tickers, deactivate removed tickers, and reactivate
         *     tickers that have returned to the index.
         */
        post: operations["discover_tickers_api_v1_sync_discover__index_code__post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/sync/init-index": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Init Index
         * @description Initialize an index in the database.
         *
         *     This creates the index record. Use /sync/start to populate and sync tickers.
         */
        post: operations["init_index_api_v1_sync_init_index_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/sync/migrate-macd": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Migrate Macd Data
         * @description Migrate legacy MACD storage and backfill selectable MACD modes.
         *
         *     - Renames legacy `macd` rows to `macd_ema`
         *     - Recalculates and upserts both `macd_ema` and `macd_sma` using existing price data
         */
        post: operations["migrate_macd_data_api_v1_sync_migrate_macd_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/sync/progress": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Sync Progress
         * @description Poll sync job progress.
         *
         *     Returns current status, processed count, and progress percentage, or
         *     ``{"status": "idle"}`` when no sync_id is given and no sync job is active.
         */
        get: operations["get_sync_progress_api_v1_sync_progress_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/sync/start": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Start Sync
         * @description Start a sync job for all tickers in an index.
         *
         *     Creates the job and starts the sync worker process (`python -m app.sync run --sync-id`),
         *     which updates the ticker list and then syncs price data for all active tickers.
         *     Returns a sync_id that can be used to poll progress. 409 if a sync for this index is
         *     already active.
         */
        post: operations["start_sync_api_v1_sync_start_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/sync/status/{symbol}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Sync Status
         * @description Get last sync status for a ticker
         */
        get: operations["get_sync_status_api_v1_sync_status__symbol__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/sync/stop": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Stop Sync
         * @description Stop an active sync job.
         *
         *     If sync_id is omitted, the latest active sync job will be stopped.
         */
        post: operations["stop_sync_api_v1_sync_stop_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/tickers/": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Tickers
         * @description Get all tickers with optional filters.
         *
         *     Supports pagination and filtering by index, sector, and search.
         */
        get: operations["get_tickers_api_v1_tickers__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/tickers/{symbol}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Ticker
         * @description Get ticker details by symbol.
         *
         *     Includes the most recent fundamental metrics.
         */
        get: operations["get_ticker_api_v1_tickers__symbol__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/tickers/{symbol}/actions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Ticker Actions
         * @description Stored dividends and splits of a ticker, oldest first (#192).
         */
        get: operations["get_ticker_actions_api_v1_tickers__symbol__actions_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/tickers/{symbol}/chart": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Ticker Chart
         * @description Get chart data for ticker.
         *
         *     Returns unified time-series data for Price + Technical Indicators.
         */
        get: operations["get_ticker_chart_api_v1_tickers__symbol__chart_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/tickers/{symbol}/signals/history": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Ticker Signal History
         * @description Return persisted historical signals, graded outcomes, and audit summaries for one ticker.
         */
        get: operations["get_ticker_signal_history_api_v1_tickers__symbol__signals_history_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/watchlists": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Watchlists
         * @description All watchlists, oldest first, with their item counts.
         */
        get: operations["list_watchlists_api_v1_watchlists_get"];
        put?: never;
        /**
         * Create Watchlist
         * @description Create a named watchlist. Names are unique, case-insensitively.
         */
        post: operations["create_watchlist_api_v1_watchlists_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/watchlists/{watchlist_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Watchlist
         * @description A watchlist with one row per ticker: last close and change, 20-day median traded value,
         *     signals still open at the default horizon, and this ticker's own track record.
         */
        get: operations["get_watchlist_api_v1_watchlists__watchlist_id__get"];
        put?: never;
        post?: never;
        /**
         * Delete Watchlist
         * @description Delete a watchlist and its items. Tickers and signals are untouched.
         */
        delete: operations["delete_watchlist_api_v1_watchlists__watchlist_id__delete"];
        options?: never;
        head?: never;
        /**
         * Rename Watchlist
         * @description Rename a watchlist.
         */
        patch: operations["rename_watchlist_api_v1_watchlists__watchlist_id__patch"];
        trace?: never;
    };
    "/api/v1/watchlists/{watchlist_id}/items": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Add Watchlist Item
         * @description Add a ticker by symbol. 404 for an unknown symbol, 409 if it is already on the list.
         */
        post: operations["add_watchlist_item_api_v1_watchlists__watchlist_id__items_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/watchlists/{watchlist_id}/items/{symbol}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /**
         * Remove Watchlist Item
         * @description Remove a ticker from a watchlist. 404 if the list or the item does not exist.
         */
        delete: operations["remove_watchlist_item_api_v1_watchlists__watchlist_id__items__symbol__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Health
         * @description Liveness + DB check for the container healthcheck and monitoring.
         *
         *     200 {"status": "healthy"} only when the database answers; otherwise 503.
         *     Sync def on purpose: FastAPI runs it in the threadpool, so a slow DB never blocks the loop.
         */
        get: operations["health_health_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /** AlertAudit */
        AlertAudit: {
            /** Baseline Excess Pct */
            baseline_excess_pct?: number | null;
            /** Expectancy Pct */
            expectancy_pct?: number | null;
            /** Horizon Bars */
            horizon_bars: number;
            /** Low Sample */
            low_sample: boolean;
            /** N */
            n: number;
            /** Win Rate */
            win_rate?: number | null;
        };
        /**
         * AuditStatsResponse
         * @description Summary grading statistics for a set of signals at one horizon.
         */
        AuditStatsResponse: {
            /**
             * Actionable
             * @default false
             */
            actionable: boolean;
            /** Avg Mae Pct */
            avg_mae_pct: number | null;
            /** Avg Mfe Pct */
            avg_mfe_pct: number | null;
            /** Baseline Excess Ci High */
            baseline_excess_ci_high?: number | null;
            /** Baseline Excess Ci Low */
            baseline_excess_ci_low?: number | null;
            /** Baseline Excess Pct */
            baseline_excess_pct: number | null;
            /** Block Count */
            block_count?: number | null;
            /** Block Unit */
            block_unit?: ("month" | "quarter") | null;
            /** Ci High */
            ci_high: number | null;
            /** Ci Low */
            ci_low: number | null;
            /**
             * Edge Status
             * @default unproven
             * @enum {string}
             */
            edge_status: "edge" | "no_edge" | "unproven";
            /** Expectancy Pct */
            expectancy_pct: number | null;
            /** Hits */
            hits: number;
            /** Horizon */
            horizon: number;
            /** Inactive Ticker Count */
            inactive_ticker_count?: number | null;
            /**
             * Info Only
             * @default false
             */
            info_only: boolean;
            /** Invalidated */
            invalidated: number;
            /** Invalidation Rate */
            invalidation_rate: number | null;
            /** Low Sample */
            low_sample: boolean;
            /** Market Avg Excess Return Pct */
            market_avg_excess_return_pct?: number | null;
            /** Market Avg Net Return Pct */
            market_avg_net_return_pct?: number | null;
            /**
             * Market Edge Status
             * @default unproven
             * @enum {string}
             */
            market_edge_status: "edge" | "no_edge" | "unproven";
            /** Market Excess Ci High */
            market_excess_ci_high?: number | null;
            /** Market Excess Ci Low */
            market_excess_ci_low?: number | null;
            /** Market Inactive Ticker Count */
            market_inactive_ticker_count?: number | null;
            /** Market Provisional Close Count */
            market_provisional_close_count?: number | null;
            /** Market Sample Count */
            market_sample_count?: number | null;
            /** Misses */
            misses: number;
            /** N */
            n: number;
            /** Net Ci High */
            net_ci_high?: number | null;
            /** Net Ci Low */
            net_ci_low?: number | null;
            /** Pending */
            pending: number;
            /**
             * Profit Status
             * @default unproven
             * @enum {string}
             */
            profit_status: "profitable" | "losing" | "unproven";
            /** Rating Market */
            rating_market?: string | null;
            /** Rating Market Label */
            rating_market_label?: string | null;
            /** Stock Avg Return Pct */
            stock_avg_return_pct?: number | null;
            /** Win Rate */
            win_rate: number | null;
            /** Win Rate Ci High */
            win_rate_ci_high: number | null;
            /** Win Rate Ci Low */
            win_rate_ci_low: number | null;
        };
        /** AvailableIndicatorTypesResponse */
        AvailableIndicatorTypesResponse: {
            /** Indicator Types */
            indicator_types: components["schemas"]["IndicatorTypeInfo"][];
        };
        /** CalendarEventItem */
        CalendarEventItem: {
            /**
             * Event Date
             * @description YYYY-MM-DD: earnings date, or the decision day of a meeting
             */
            event_date: string;
            /**
             * First Seen At
             * @description When this date was first stored (ISO 8601, UTC)
             */
            first_seen_at: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "earnings" | "fomc" | "boj" | "bi_rdg";
            /**
             * Source
             * @description yahoo, fed, boj or bi
             */
            source: string;
            /** Source Url */
            source_url?: string | null;
            /**
             * Starts On
             * @description First day of a multi-day meeting
             */
            starts_on?: string | null;
            /**
             * Status
             * @enum {string}
             */
            status: "scheduled" | "reported";
            /**
             * Superseded At
             * @description When the source moved this date; only with as_of in the past
             */
            superseded_at?: string | null;
            /**
             * Symbol
             * @description Ticker symbol; null for central-bank events
             */
            symbol?: string | null;
        };
        /** CalendarEventsResponse */
        CalendarEventsResponse: {
            /** Data */
            data: components["schemas"]["CalendarEventItem"][];
            /** Total */
            total: number;
        };
        /**
         * ChartIndicators
         * @description Indicator values of one chart bar.
         *
         *     `ma_<period>` keys (for example `ma_20`) are numbers and vary with the stored SMA windows,
         *     so they are open-ended extras. `macd` is the mode picked by `macd_ma_type`; `macd_modes`
         *     holds every stored mode.
         */
        ChartIndicators: {
            macd?: components["schemas"]["MacdPoint"] | null;
            /** Macd Modes */
            macd_modes?: {
                [key: string]: components["schemas"]["MacdPoint"];
            } | null;
            /** Rsi 14 */
            rsi_14?: number | null;
        } & {
            [key: string]: number | null;
        };
        /** ChartPoint */
        ChartPoint: {
            /** Date */
            date: string;
            indicators: components["schemas"]["ChartIndicators"];
            price: components["schemas"]["ChartPrice"];
        };
        /** ChartPrice */
        ChartPrice: {
            /** Close */
            close: number;
            /** High */
            high: number | null;
            /** Low */
            low: number | null;
            /** Open */
            open: number | null;
            /** Volume */
            volume: number | null;
        };
        /** ChartResponse */
        ChartResponse: {
            /** Data */
            data: components["schemas"]["ChartPoint"][];
            /**
             * Macd Ma Type
             * @enum {string}
             */
            macd_ma_type: "sma" | "ema";
            /** Range */
            range: string;
            /** Symbol */
            symbol: string;
        };
        /**
         * ConfluenceComponentsResponse
         * @description Score components, each in [0, 1] (#151).
         */
        ConfluenceComponentsResponse: {
            /** Agreement */
            agreement: number;
            /** Edge */
            edge: number;
            /** Freshness */
            freshness: number;
            /** Fundamentals */
            fundamentals: number;
            /** Liquidity */
            liquidity: number;
        };
        /**
         * ConfluenceItemResponse
         * @description One ticker's confluence row.
         */
        ConfluenceItemResponse: {
            /**
             * Actionable
             * @default false
             */
            actionable: boolean;
            /**
             * Agreement Count
             * @description Distinct detectors firing in the direction minus distinct ones firing the opposite way, floor 0; no_edge signals are not counted. First sort key.
             */
            agreement_count: number;
            components: components["schemas"]["ConfluenceComponentsResponse"];
            /** Index Code */
            index_code: string;
            /** Low Sample */
            low_sample: boolean;
            /** @description The row's market-wide signal in the requested direction with the highest same_day_count; null when it has none. Information only (#354). */
            market_wide_move: components["schemas"]["MarketWideMoveResponse"] | null;
            /** Median Traded Value 20D */
            median_traded_value_20d: number | null;
            /** Missing */
            missing: string[];
            /** Rating Market */
            rating_market?: string | null;
            /** Rating Market Label */
            rating_market_label?: string | null;
            /**
             * Score
             * @description Always null: the score is not validated (#221).
             */
            score: number | null;
            /** Score Reason */
            score_reason?: string | null;
            /** Sector */
            sector: string | null;
            /** Signals */
            signals: components["schemas"]["ConfluenceSignalResponse"][];
            /** Symbol */
            symbol: string;
        };
        /**
         * ConfluenceResponse
         * @description Response envelope for GET /api/v1/signals/confluence.
         */
        ConfluenceResponse: {
            /** As Of */
            as_of: string | null;
            /**
             * Direction
             * @enum {string}
             */
            direction: "bullish" | "bearish";
            /** Horizon Bars */
            horizon_bars: number;
            /** Items */
            items: components["schemas"]["ConfluenceItemResponse"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
            weights: components["schemas"]["ConfluenceComponentsResponse"];
        };
        /**
         * ConfluenceSignalResponse
         * @description One live pending signal behind a confluence row.
         */
        ConfluenceSignalResponse: {
            /**
             * Actionable
             * @default false
             */
            actionable: boolean;
            /** Age Bars */
            age_bars: number;
            /** Block Count */
            block_count?: number | null;
            /** Block Unit */
            block_unit?: ("month" | "quarter") | null;
            /** Detector Id */
            detector_id: string;
            /** Detector Version */
            detector_version: string;
            /**
             * Direction
             * @enum {string}
             */
            direction: "bullish" | "bearish";
            /**
             * Edge Status
             * @enum {string}
             */
            edge_status: "edge" | "no_edge" | "unproven";
            /** Edge Window Bars */
            edge_window_bars: number | null;
            /** Event Id */
            event_id: number;
            /**
             * Expectancy Pct
             * @description Absolute net expectancy (%) of the strategy bucket at the default horizon, from the same home-index stats row as edge_status (#302, #318).
             */
            expectancy_pct?: number | null;
            /** Half Edge Bars */
            half_edge_bars: number | null;
            /**
             * Info Only
             * @default false
             */
            info_only: boolean;
            /** Market Avg Excess Return Pct */
            market_avg_excess_return_pct?: number | null;
            /** Market Avg Net Return Pct */
            market_avg_net_return_pct?: number | null;
            /**
             * Market Edge Status
             * @default unproven
             * @enum {string}
             */
            market_edge_status: "edge" | "no_edge" | "unproven";
            /** Market Excess Ci High */
            market_excess_ci_high?: number | null;
            /** Market Excess Ci Low */
            market_excess_ci_low?: number | null;
            /** Market Inactive Ticker Count */
            market_inactive_ticker_count?: number | null;
            /** Market Provisional Close Count */
            market_provisional_close_count?: number | null;
            /** Market Sample Count */
            market_sample_count?: number | null;
            /**
             * Market Wide
             * @description same_day_share of 0.05 or more and same_day_count of 10 or more.
             */
            market_wide: boolean;
            /** Net Ci High */
            net_ci_high?: number | null;
            /** Net Ci Low */
            net_ci_low?: number | null;
            /**
             * Profit Status
             * @default unproven
             * @enum {string}
             */
            profit_status: "profitable" | "losing" | "unproven";
            /** Rating Market */
            rating_market?: string | null;
            /** Rating Market Label */
            rating_market_label?: string | null;
            /**
             * Same Day Count
             * @description Active tickers of the same market (rating_market) with a signal from this detector in this direction on signal_date (#354).
             */
            same_day_count: number;
            /**
             * Same Day Share
             * @description same_day_count over all active tickers of that market, 0 to 1.
             */
            same_day_share: number;
            /** Signal Date */
            signal_date: string;
            /** Stock Avg Return Pct */
            stock_avg_return_pct?: number | null;
            /** Strategy Id */
            strategy_id: string;
            /** Sub Type */
            sub_type: string;
        };
        /**
         * CorporateActionItem
         * @description One dividend or split (#192).
         */
        CorporateActionItem: {
            /**
             * Action Type
             * @enum {string}
             */
            action_type: "dividend" | "split";
            /** Ex Date */
            ex_date: string;
            /** History */
            history?: ("consistent" | "unadjusted" | "unknown") | null;
            /** Value */
            value: number;
        };
        /**
         * CorporateActionsResponse
         * @description Response for GET /tickers/{symbol}/actions (#192).
         */
        CorporateActionsResponse: {
            /** Actions */
            actions: components["schemas"]["CorporateActionItem"][];
            /** Currency */
            currency: string;
            /** Source */
            source: string;
            /** Symbol */
            symbol: string;
        };
        /** DataHealthCheck */
        DataHealthCheck: {
            /**
             * Count
             * @description Affected tickers; for sync_missed the most trading days missed by one index; for jobs the rows that need attention
             */
            count: number;
            /** Detail */
            detail?: string | null;
            /**
             * Id
             * @description stale_bars | missing_sessions | zero_null_ohlc | history_rewrites | price_spikes | sync_missed | late_macro_series | obsolete_corrections | dividend_rewrites | jobs; clients should show unknown ids as they are
             */
            id: string;
            /**
             * Jobs
             * @description Only for the jobs check
             */
            jobs?: components["schemas"]["ScheduledJob"][] | null;
            /**
             * Sample Tickers
             * @description At most 10 symbols (index codes for sync_missed, series codes for late_macro_series)
             */
            sample_tickers: string[];
            /**
             * Status
             * @enum {string}
             */
            status: "ok" | "warn" | "fail";
            threshold: components["schemas"]["DataHealthThreshold"];
        };
        /** DataHealthResponse */
        DataHealthResponse: {
            /** Checks */
            checks: components["schemas"]["DataHealthCheck"][];
            /**
             * Generated At
             * Format: date-time
             */
            generated_at: string;
            /**
             * Index
             * @description The index checked; null for all active indexes
             */
            index: string | null;
            /**
             * Last Run At
             * @description The latest finished sync job
             */
            last_run_at: string | null;
            /**
             * Status
             * @description The worst check status
             * @enum {string}
             */
            status: "ok" | "warn" | "fail";
        };
        /** DataHealthThreshold */
        DataHealthThreshold: {
            /** Fail */
            fail: number;
            /** Warn */
            warn: number;
        };
        /**
         * DetectorRegistryItemResponse
         * @description Public metadata for one registered detector plugin.
         */
        DetectorRegistryItemResponse: {
            /** Bucket Keys */
            bucket_keys: string[];
            /** Default Horizon */
            default_horizon: number;
            /** Default Params */
            default_params: {
                [key: string]: unknown;
            };
            /** Description */
            description: string;
            /** Directions */
            directions: string[];
            /**
             * Edge Status
             * @default unproven
             * @enum {string}
             */
            edge_status: "edge" | "no_edge" | "unproven";
            /** Horizons */
            horizons: number[];
            /** Id */
            id: string;
            /**
             * Maturity
             * @enum {string}
             */
            maturity: "stable" | "experimental";
            /** Name */
            name: string;
            /** Overlay Kind */
            overlay_kind: string;
            /** Strategies */
            strategies: components["schemas"]["DetectorStrategyResponse"][];
            /** Sub Types */
            sub_types: string[];
            track_record: components["schemas"]["StrategyTrackRecordResponse"] | null;
            /** Version */
            version: string;
        };
        /**
         * DetectorStrategyResponse
         * @description Per-strategy maturity label and measured track record.
         */
        DetectorStrategyResponse: {
            /**
             * Edge Status
             * @default unproven
             * @enum {string}
             */
            edge_status: "edge" | "no_edge" | "unproven";
            /** Edge Window Bars */
            edge_window_bars?: number | null;
            /** Half Edge Bars */
            half_edge_bars?: number | null;
            /** Id */
            id: string;
            /** Market Ratings */
            market_ratings?: components["schemas"]["MarketRatingItemResponse"][];
            /**
             * Maturity
             * @enum {string}
             */
            maturity: "stable" | "experimental";
            track_record: components["schemas"]["StrategyTrackRecordResponse"] | null;
        };
        /**
         * DetectorsListResponse
         * @description Response envelope for GET /api/v1/detectors.
         */
        DetectorsListResponse: {
            /** Detectors */
            detectors: components["schemas"]["DetectorRegistryItemResponse"][];
        };
        /** DiscoverResponse */
        DiscoverResponse: {
            /** Added */
            added: number;
            /** Deactivated */
            deactivated: number;
            /** Index Code */
            index_code: string;
            /** Reactivated */
            reactivated: number;
            /** Total Active Tickers */
            total_active_tickers: number;
            /** Total Remote */
            total_remote: number;
        };
        /** DivergenceEvent */
        DivergenceEvent: {
            /** Action */
            action: string;
            /** Color Hex */
            color_hex: string;
            /** Confirmation Degree */
            confirmation_degree: number;
            /** Confirmation Timestamp */
            confirmation_timestamp: number;
            /**
             * Grade
             * @enum {string}
             */
            grade: "oversold" | "neutral";
            /** Invalidation Level */
            invalidation_level: number;
            /** Is Invalidated */
            is_invalidated: boolean;
            /**
             * Line Style
             * @enum {string}
             */
            line_style: "dashed" | "dotted";
            /**
             * Logic Type
             * @enum {string}
             */
            logic_type: "regular" | "hidden";
            p1: components["schemas"]["DivergencePoint"];
            p2: components["schemas"]["DivergencePoint"];
            /** Signal Timestamp */
            signal_timestamp: number;
            /**
             * Strategy Type
             * @enum {string}
             */
            strategy_type: "BULLISH_CONFIRMED" | "BULLISH_AGGRESSIVE" | "BULLISH_EMERGING";
            /** Trough Timestamp */
            trough_timestamp: number;
            /**
             * Type
             * @enum {string}
             */
            type: "regular" | "hidden";
        };
        /** DivergencePoint */
        DivergencePoint: {
            /** Close */
            close: number;
            /** Low */
            low: number;
            /** Rsi 14 */
            rsi_14: number;
            /** Timestamp */
            timestamp: number;
        };
        /** DivergenceScreenerEvent */
        DivergenceScreenerEvent: {
            /** Action */
            action: string;
            /**
             * Actionable
             * @default false
             */
            actionable: boolean;
            /**
             * Asset Class
             * @default equity
             */
            asset_class: string;
            /** Avg Traded Value 20D */
            avg_traded_value_20d?: number | null;
            /** Block Count */
            block_count?: number | null;
            /** Block Unit */
            block_unit?: ("month" | "quarter") | null;
            /** Color Hex */
            color_hex: string;
            /** Confirmation Degree */
            confirmation_degree: number;
            /** Confirmation Timestamp */
            confirmation_timestamp: number;
            /**
             * Currency
             * @description Quote currency of the prices
             * @default IDR
             */
            currency: string;
            /**
             * Edge Status
             * @default unproven
             * @enum {string}
             */
            edge_status: "edge" | "no_edge" | "unproven";
            /**
             * Exchange
             * @description Listing exchange code
             * @default IDX
             */
            exchange: string;
            /**
             * Expectancy Pct
             * @description Net expectancy (%) of the row's strategy at the detector's default horizon (20 bars), from the same home-index stats row as edge_status; null without one (#324).
             */
            expectancy_pct?: number | null;
            /**
             * Grade
             * @enum {string}
             */
            grade: "oversold" | "neutral";
            /**
             * Info Only
             * @default false
             */
            info_only: boolean;
            /** Invalidation Level */
            invalidation_level: number;
            /** Is Invalidated */
            is_invalidated: boolean;
            /**
             * Line Style
             * @enum {string}
             */
            line_style: "dashed" | "dotted";
            /**
             * Logic Type
             * @enum {string}
             */
            logic_type: "regular" | "hidden";
            /** Market Avg Excess Return Pct */
            market_avg_excess_return_pct?: number | null;
            /** Market Avg Net Return Pct */
            market_avg_net_return_pct?: number | null;
            /**
             * Market Edge Status
             * @default unproven
             * @enum {string}
             */
            market_edge_status: "edge" | "no_edge" | "unproven";
            /** Market Excess Ci High */
            market_excess_ci_high?: number | null;
            /** Market Excess Ci Low */
            market_excess_ci_low?: number | null;
            /** Market Inactive Ticker Count */
            market_inactive_ticker_count?: number | null;
            /** Market Provisional Close Count */
            market_provisional_close_count?: number | null;
            /** Market Sample Count */
            market_sample_count?: number | null;
            /** Name */
            name: string | null;
            /** Net Ci High */
            net_ci_high?: number | null;
            /** Net Ci Low */
            net_ci_low?: number | null;
            p1: components["schemas"]["DivergencePoint"];
            p2: components["schemas"]["DivergencePoint"];
            /**
             * Profit Status
             * @default unproven
             * @enum {string}
             */
            profit_status: "profitable" | "losing" | "unproven";
            /** Rating Market */
            rating_market?: string | null;
            /** Rating Market Label */
            rating_market_label?: string | null;
            /** Signal Timestamp */
            signal_timestamp: number;
            /** Stock Avg Return Pct */
            stock_avg_return_pct?: number | null;
            /**
             * Strategy Type
             * @enum {string}
             */
            strategy_type: "BULLISH_CONFIRMED" | "BULLISH_AGGRESSIVE" | "BULLISH_EMERGING";
            /** Symbol */
            symbol: string;
            /** Trough Timestamp */
            trough_timestamp: number;
            /**
             * Type
             * @enum {string}
             */
            type: "regular" | "hidden";
        };
        /** DivergenceScreenerResponse */
        DivergenceScreenerResponse: {
            /** Count */
            count: number;
            /** Include Invalidated */
            include_invalidated: boolean;
            /** Lookback Days */
            lookback_days: number;
            /** Min Traded Value */
            min_traded_value?: number | null;
            /** Results */
            results: components["schemas"]["DivergenceScreenerEvent"][];
        };
        /**
         * ErrorDetail
         * @description Body of every HTTPException (FastAPI's default error shape).
         */
        ErrorDetail: {
            /** Detail */
            detail: string;
        };
        /** FundamentalsCoverageResponse */
        FundamentalsCoverageResponse: {
            /** Active Tickers */
            active_tickers: number;
            /** Fields */
            fields: components["schemas"]["FundamentalsFieldCoverage"][];
            /** Index Code */
            index_code: string | null;
            /** Newest As Of */
            newest_as_of: string | null;
            /** Oldest As Of */
            oldest_as_of: string | null;
            /** Stale */
            stale: number;
            /** Stale After Days */
            stale_after_days: number;
            /** With Metrics */
            with_metrics: number;
        };
        /** FundamentalsFieldCoverage */
        FundamentalsFieldCoverage: {
            /** Available */
            available: number;
            /** Coverage Pct */
            coverage_pct: number | null;
            /** Field */
            field: string;
        };
        /** FundamentalsRow */
        FundamentalsRow: {
            /**
             * Active Signals
             * @description signal events still pending at the default horizon
             */
            active_signals: number;
            /**
             * As Of
             * @description observation_date of the latest key_metrics row
             */
            as_of: string | null;
            /**
             * Asset Class
             * @default equity
             */
            asset_class: string;
            /** Avg Traded Value 20D */
            avg_traded_value_20d: number | null;
            /**
             * Currency
             * @description Quote currency of prices and market_cap
             * @default IDR
             */
            currency: string;
            /**
             * Dividend Yield
             * @description percent
             */
            dividend_yield: number | null;
            /** Eps */
            eps: number | null;
            /**
             * Exchange
             * @description Listing exchange code
             * @default IDX
             */
            exchange: string;
            /** Index Code */
            index_code: string;
            /** Last Close */
            last_close: number | null;
            /** Last Date */
            last_date: string | null;
            /**
             * Market Cap
             * @description quote currency
             */
            market_cap: number | null;
            /**
             * Missing
             * @description fundamental fields that are null in the latest row
             */
            missing: string[];
            /** Name */
            name: string | null;
            /** Pbv */
            pbv: number | null;
            /** Pe Ratio */
            pe_ratio: number | null;
            /**
             * Roe
             * @description percent
             */
            roe: number | null;
            /** Sector */
            sector: string | null;
            /**
             * Stale
             * @description as_of is missing or more than `stale_after_days` older than the newest as_of
             */
            stale: boolean;
            /** Symbol */
            symbol: string;
        };
        /** FundamentalsScreenerResponse */
        FundamentalsScreenerResponse: {
            /** Newest As Of */
            newest_as_of: string | null;
            /** Results */
            results: components["schemas"]["FundamentalsRow"][];
            /** Stale After Days */
            stale_after_days: number;
            /** Total */
            total: number;
        };
        /** FxRatesResponse */
        FxRatesResponse: {
            /**
             * As Of
             * @description Oldest observation date used for any rate (YYYY-MM-DD)
             */
            as_of?: string | null;
            /**
             * Base
             * @description Base currency (ISO 4217)
             */
            base: string;
            /**
             * Date
             * @description Date the rates are for (YYYY-MM-DD): the requested date, else the newest observation used (for USD to USD alone, the newest stored FX observation); null only without any stored FX data
             */
            date?: string | null;
            /**
             * Dates
             * @description Observation date behind each rate (the older of its two USD legs; the USD to USD identity takes the response's reference date)
             */
            dates: {
                [key: string]: string;
            };
            /**
             * Rates
             * @description Units of each quote currency for 1 unit of the base currency
             */
            rates: {
                [key: string]: number;
            };
            /**
             * Source
             * @default yahoo
             * @constant
             */
            source: "yahoo";
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** HealthResponse */
        HealthResponse: {
            /** Detail */
            detail?: string | null;
            /**
             * Status
             * @description "healthy", or "unhealthy" with detail on 503
             */
            status: string;
        };
        /** IndexCreate */
        IndexCreate: {
            /**
             * Asset Class
             * @description Default equity.
             */
            asset_class?: string | null;
            /** Code */
            code: string;
            /**
             * Currency
             * @description Defaults from the exchange.
             */
            currency?: string | null;
            /**
             * Exchange
             * @description Listing exchange of the index members (#140), default IDX; fixed after creation.
             */
            exchange?: string | null;
            /** Name */
            name: string;
            /**
             * Timezone
             * @description IANA name; defaults from the exchange.
             */
            timezone?: string | null;
            /**
             * Yfinance Suffix
             * @default
             */
            yfinance_suffix: string | null;
        };
        /**
         * IndexDeleteResponse
         * @description Soft delete also returns `is_active: false`; hard delete omits it.
         */
        IndexDeleteResponse: {
            /** Code */
            code: string;
            /** Deleted */
            deleted: boolean;
            /** Hard Delete */
            hard_delete: boolean;
            /** Id */
            id: number;
            /** Is Active */
            is_active?: boolean | null;
            /** Message */
            message: string;
        };
        /** IndexListResponse */
        IndexListResponse: {
            /** Data */
            data: components["schemas"]["IndexResponse"][];
            /** Total */
            total: number;
        };
        /** IndexResponse */
        IndexResponse: {
            /** Asset Class */
            asset_class: string;
            /** Code */
            code: string;
            /** Created At */
            created_at: string | null;
            /** Currency */
            currency: string;
            /** Exchange */
            exchange: string;
            /** Id */
            id: number;
            /** Is Active */
            is_active: boolean;
            /** Last Synced At */
            last_synced_at: string | null;
            /** Name */
            name: string;
            /** Ticker Count */
            ticker_count: number;
            /** Timezone */
            timezone: string;
            /** Yfinance Suffix */
            yfinance_suffix: string;
        };
        /** IndexUpdate */
        IndexUpdate: {
            /** Asset Class */
            asset_class?: string | null;
            /** Code */
            code?: string | null;
            /** Currency */
            currency?: string | null;
            /** Is Active */
            is_active?: boolean | null;
            /** Name */
            name?: string | null;
            /** Timezone */
            timezone?: string | null;
            /** Yfinance Suffix */
            yfinance_suffix?: string | null;
        };
        /** IndicatorRow */
        IndicatorRow: {
            /** Date */
            date: string;
            /**
             * Extra Data
             * @description JSON text (MACD signal and histogram) or null
             */
            extra_data: string | null;
            /** Indicator Type */
            indicator_type: string;
            /** Value */
            value: number | null;
            /** Window Period */
            window_period: number | null;
        };
        /** IndicatorTypeInfo */
        IndicatorTypeInfo: {
            /** Default Mode */
            default_mode?: string | null;
            /** Default Periods */
            default_periods: number[] | null;
            /** Modes */
            modes?: string[] | null;
            /** Name */
            name: string;
            /** Params */
            params?: {
                [key: string]: number;
            } | null;
            /** Storage Types */
            storage_types?: string[] | null;
            /** Type */
            type: string;
        };
        /** IndicatorsResponse */
        IndicatorsResponse: {
            /** Indicators */
            indicators: components["schemas"]["IndicatorRow"][];
            /** Ticker */
            ticker: string;
        };
        /** InitIndexResponse */
        InitIndexResponse: {
            /** Code */
            code: string;
            /** Id */
            id: number;
            /** Name */
            name: string;
            /** Yfinance Suffix */
            yfinance_suffix: string;
        };
        /** JournalDetectorSummary */
        JournalDetectorSummary: {
            /** Avg R */
            avg_r: number | null;
            /** Closed Trades */
            closed_trades: number;
            /** Detector Id */
            detector_id: string;
            /** Win Rate */
            win_rate: number | null;
            /** Wins */
            wins: number;
        };
        /** JournalLinkedSignal */
        JournalLinkedSignal: {
            /**
             * Agrees
             * @description For a closed trade with a resolved signal: true when the trade made money and the signal hit, or lost money and the signal did not. Null otherwise.
             */
            agrees: boolean | null;
            /** Detector Id */
            detector_id: string;
            /** Detector Version */
            detector_version: string;
            /** Direction */
            direction: string;
            /** Entry Price */
            entry_price: number;
            /** Event Id */
            event_id: number;
            /** Horizon */
            horizon: number;
            /** Outcome Net Return Pct */
            outcome_net_return_pct: number | null;
            /**
             * Outcome Status
             * @description pending, hit, miss or invalidated at `horizon`; null if not graded yet
             */
            outcome_status: string | null;
            /**
             * Side Matches
             * @description long with a bullish signal, or short with a bearish one
             */
            side_matches: boolean;
            /**
             * Signal Date
             * Format: date
             */
            signal_date: string;
            /** Sub Type */
            sub_type: string;
        };
        /** JournalSummaryResponse */
        JournalSummaryResponse: {
            /** Avg Net Return Pct */
            avg_net_return_pct: number | null;
            /**
             * Avg R
             * @description mean r_multiple over closed trades that have one
             */
            avg_r: number | null;
            /** By Detector */
            by_detector: components["schemas"]["JournalDetectorSummary"][];
            /** Closed Trades */
            closed_trades: number;
            /** Linked Closed Trades */
            linked_closed_trades: number;
            /**
             * Losses
             * @description closed trades with net_pnl < 0
             */
            losses: number;
            /**
             * Low Sample
             * @description true when closed_trades < 30
             */
            low_sample: boolean;
            /** Open Trades */
            open_trades: number;
            /**
             * R Trades
             * @description closed trades with an r_multiple
             */
            r_trades: number;
            /** Signal Agreement Rate */
            signal_agreement_rate: number | null;
            /**
             * Total Net Pnl
             * @description Sum of net_pnl in each quote currency; meaningful only for one currency
             */
            total_net_pnl: number;
            /** Win Rate */
            win_rate: number | null;
            /**
             * Wins
             * @description closed trades with net_pnl > 0
             */
            wins: number;
        };
        /** JournalTradeCreate */
        JournalTradeCreate: {
            /**
             * Entry Date
             * Format: date
             */
            entry_date: string;
            /**
             * Entry Fees
             * @default 0
             */
            entry_fees: number;
            /** Entry Price */
            entry_price: number;
            /** Exit Date */
            exit_date?: string | null;
            /**
             * Exit Fees
             * @default 0
             */
            exit_fees: number;
            /** Exit Note */
            exit_note?: string | null;
            /** Exit Price */
            exit_price?: number | null;
            /** Quantity */
            quantity: number;
            /**
             * Side
             * @default long
             * @enum {string}
             */
            side: "long" | "short";
            /** Signal Event Id */
            signal_event_id?: number | null;
            /** Stop Price */
            stop_price?: number | null;
            /** Symbol */
            symbol: string;
            /** Target Price */
            target_price?: number | null;
            /** Thesis */
            thesis?: string | null;
        };
        /** JournalTradeRow */
        JournalTradeRow: {
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Entry Date
             * Format: date
             */
            entry_date: string;
            /** Entry Fees */
            entry_fees: number;
            /** Entry Price */
            entry_price: number;
            /** Exit Date */
            exit_date: string | null;
            /** Exit Fees */
            exit_fees: number;
            /** Exit Note */
            exit_note: string | null;
            /** Exit Price */
            exit_price: number | null;
            /**
             * Gross Pnl
             * @description (exit - entry) * quantity, sign-flipped for short
             */
            gross_pnl: number | null;
            /** Holding Days */
            holding_days: number | null;
            /** Id */
            id: number;
            /**
             * Initial Risk
             * @description |entry - stop| * quantity when the stop is on the losing side of entry
             */
            initial_risk: number | null;
            /**
             * Net Pnl
             * @description gross_pnl minus entry and exit fees
             */
            net_pnl: number | null;
            /**
             * Net Return Pct
             * @description net_pnl / (entry_price * quantity) * 100
             */
            net_return_pct: number | null;
            /** Quantity */
            quantity: number;
            /**
             * R Multiple
             * @description net_pnl / initial_risk
             */
            r_multiple: number | null;
            /**
             * Side
             * @enum {string}
             */
            side: "long" | "short";
            signal: components["schemas"]["JournalLinkedSignal"] | null;
            /** Signal Event Id */
            signal_event_id: number | null;
            /**
             * Status
             * @enum {string}
             */
            status: "open" | "closed";
            /** Stop Price */
            stop_price: number | null;
            /** Symbol */
            symbol: string;
            /** Target Price */
            target_price: number | null;
            /** Thesis */
            thesis: string | null;
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
        };
        /**
         * JournalTradeUpdate
         * @description Partial update. Omitted fields stay; an explicit null clears an optional field.
         *
         *     Close a trade by sending `exit_date` and `exit_price`; reopen it by clearing both.
         *     The symbol cannot change: delete the entry and log it again.
         */
        JournalTradeUpdate: {
            /** Entry Date */
            entry_date?: string | null;
            /** Entry Fees */
            entry_fees?: number | null;
            /** Entry Price */
            entry_price?: number | null;
            /** Exit Date */
            exit_date?: string | null;
            /** Exit Fees */
            exit_fees?: number | null;
            /** Exit Note */
            exit_note?: string | null;
            /** Exit Price */
            exit_price?: number | null;
            /** Quantity */
            quantity?: number | null;
            /** Side */
            side?: ("long" | "short") | null;
            /** Signal Event Id */
            signal_event_id?: number | null;
            /** Stop Price */
            stop_price?: number | null;
            /** Target Price */
            target_price?: number | null;
            /** Thesis */
            thesis?: string | null;
        };
        /** JournalTradesListResponse */
        JournalTradesListResponse: {
            /** Total */
            total: number;
            /** Trades */
            trades: components["schemas"]["JournalTradeRow"][];
        };
        /** KeyMetrics */
        KeyMetrics: {
            /** Dividend Yield */
            dividend_yield: number | null;
            /** Eps */
            eps: number | null;
            /** Market Cap */
            market_cap: number | null;
            /** Observation Date */
            observation_date: string;
            /** Pbv */
            pbv: number | null;
            /** Pe Ratio */
            pe_ratio: number | null;
            /** Roe */
            roe: number | null;
        };
        /** LabAuditCore */
        LabAuditCore: {
            all_signals: components["schemas"]["LabTradeStats"];
            benchmark: components["schemas"]["LabBenchmark"] | null;
            /** Equity */
            equity: components["schemas"]["LabEquityPoint"][];
            /** Exit */
            exit: string;
            /** Horizon */
            horizon: number;
            /** Matched */
            matched: number;
            /** Monthly */
            monthly: components["schemas"]["LabMonth"][];
            /** Pending */
            pending: number;
            portfolio: components["schemas"]["LabPortfolio"];
            /** Rules */
            rules: components["schemas"]["LabRuleStats"][];
            /** Seed */
            seed: number;
            taken: components["schemas"]["LabTradeStats"];
            /** Trades */
            trades: components["schemas"]["LabTrade"][];
            /** Trades Truncated */
            trades_truncated: boolean;
        };
        /** LabAuditRequest */
        LabAuditRequest: {
            /** End */
            end?: string | null;
            /**
             * Exit
             * @default invalidation
             * @enum {string}
             */
            exit: "invalidation" | "horizon";
            /**
             * Horizon
             * @default 20
             */
            horizon: number;
            /** Index Code */
            index_code?: string | null;
            /** Liquidity Tiers */
            liquidity_tiers?: ("low" | "mid" | "high" | "unknown")[] | null;
            /**
             * Max Positions
             * @default 10
             */
            max_positions: number;
            /** Mcap Tiers */
            mcap_tiers?: ("low" | "mid" | "high" | "unknown")[] | null;
            /**
             * One Per Ticker
             * @default true
             */
            one_per_ticker: boolean;
            /** Rules */
            rules: components["schemas"]["LabRule"][];
            /**
             * Seed
             * @description Seed of the same-day tie-break hash (after liquidity tier)
             * @default 0
             */
            seed: number;
            /**
             * Split
             * @description Also return the audit of the dev half (signals up to 2023-12-31) and the test half (2024-01-01 onward) separately, to check a rule set out of sample
             * @default false
             */
            split: boolean;
            /** Start */
            start?: string | null;
        };
        /** LabAuditResponse */
        LabAuditResponse: {
            all_signals: components["schemas"]["LabTradeStats"];
            benchmark: components["schemas"]["LabBenchmark"] | null;
            /** Equity */
            equity: components["schemas"]["LabEquityPoint"][];
            /** Exit */
            exit: string;
            /** Horizon */
            horizon: number;
            /** Matched */
            matched: number;
            /** Monthly */
            monthly: components["schemas"]["LabMonth"][];
            /** Pending */
            pending: number;
            portfolio: components["schemas"]["LabPortfolio"];
            /** Rules */
            rules: components["schemas"]["LabRuleStats"][];
            /** Seed */
            seed: number;
            /** @description Only when the request sets split */
            split?: components["schemas"]["LabSplit"] | null;
            taken: components["schemas"]["LabTradeStats"];
            /** Trades */
            trades: components["schemas"]["LabTrade"][];
            /** Trades Truncated */
            trades_truncated: boolean;
        };
        /** LabBenchmark */
        LabBenchmark: {
            /** Cagr Pct */
            cagr_pct: number | null;
            /** End */
            end: string;
            /** Equity */
            equity: components["schemas"]["LabBenchmarkPoint"][];
            /** Index Code */
            index_code: string;
            /** Series */
            series: string;
            /** Start */
            start: string;
            /** Total Return Pct */
            total_return_pct: number;
        };
        /** LabBenchmarkPoint */
        LabBenchmarkPoint: {
            /** Date */
            date: string;
            /** Equity */
            equity: number;
        };
        /** LabEquityPoint */
        LabEquityPoint: {
            /** Date */
            date: string;
            /** Drawdown Pct */
            drawdown_pct: number;
            /** Equity */
            equity: number;
        };
        /** LabMonth */
        LabMonth: {
            /** Month */
            month: number;
            /** Return Pct */
            return_pct: number;
            /** Trades */
            trades: number;
            /** Year */
            year: number;
        };
        /** LabPortfolio */
        LabPortfolio: {
            /** Cagr Pct */
            cagr_pct: number | null;
            /** Capped Trades */
            capped_trades: number;
            /** Excess Total Return Pct */
            excess_total_return_pct: number | null;
            /** Final Equity */
            final_equity: number;
            /** First Entry */
            first_entry: string | null;
            /** Last Exit */
            last_exit: string | null;
            /** Max Drawdown Pct */
            max_drawdown_pct: number;
            /** Skipped Capacity */
            skipped_capacity: number;
            /** Skipped Same Ticker */
            skipped_same_ticker: number;
            /** Start Equity */
            start_equity: number;
            /** Total Return Pct */
            total_return_pct: number;
        };
        /** LabRule */
        LabRule: {
            /**
             * Bucket
             * @description Bucket key -> allowed values (any of); keys must be the detector's
             */
            bucket?: {
                [key: string]: string[];
            };
            /** Detector Id */
            detector_id: string;
            /** Direction */
            direction?: ("bullish" | "bearish") | null;
            /** Sub Types */
            sub_types?: string[] | null;
            /**
             * Version
             * @description Detector version; default the registry default
             */
            version?: string | null;
        };
        /** LabRuleStats */
        LabRuleStats: {
            /** Detector Id */
            detector_id: string;
            /** Detector Version */
            detector_version: string;
            /** Matched */
            matched: number;
            /** Rule Index */
            rule_index: number;
            /** Skipped Capacity */
            skipped_capacity: number;
            taken: components["schemas"]["LabTradeStats"];
        };
        /** LabSplit */
        LabSplit: {
            /** @description null when start is after dev_end (no dev-period signals requested) */
            dev?: components["schemas"]["LabAuditCore"] | null;
            /** Dev End */
            dev_end: string;
            /** @description null when end is before test_start (no test-period signals requested) */
            test?: components["schemas"]["LabAuditCore"] | null;
            /** Test Start */
            test_start: string;
        };
        /** LabTrade */
        LabTrade: {
            /** Detector Id */
            detector_id: string;
            /** Direction */
            direction: string;
            /** Entry Date */
            entry_date: string;
            /** Event Id */
            event_id: number;
            /** Exit Bar */
            exit_bar: number;
            /** Exit Date */
            exit_date: string;
            /** Return Pct */
            return_pct: number;
            /** Rule Index */
            rule_index: number;
            /** Sub Type */
            sub_type: string;
            /** Symbol */
            symbol: string;
        };
        /** LabTradeStats */
        LabTradeStats: {
            /** Avg Hold Bars */
            avg_hold_bars: number | null;
            /** Avg Return Pct */
            avg_return_pct: number | null;
            /** Median Return Pct */
            median_return_pct: number | null;
            /** N */
            n: number;
            /** Profit Factor */
            profit_factor: number | null;
            /** Win Rate */
            win_rate: number | null;
        };
        /** LatestIndicatorRow */
        LatestIndicatorRow: {
            /** Extra Data */
            extra_data: string | null;
            /** Indicator Type */
            indicator_type: string;
            /** Value */
            value: number | null;
            /** Window Period */
            window_period: number | null;
        };
        /** LatestIndicatorsResponse */
        LatestIndicatorsResponse: {
            /** Date */
            date: string | null;
            /** Indicators */
            indicators: components["schemas"]["LatestIndicatorRow"][];
            /** Ticker */
            ticker: string;
        };
        /** LatestPriceBar */
        LatestPriceBar: {
            /** Adj Close */
            adj_close: number | null;
            /** Close */
            close: number;
            /** Date */
            date: string;
            /** High */
            high: number | null;
            /** Low */
            low: number | null;
            /** Open */
            open: number | null;
            /** Volume */
            volume: number | null;
        };
        /** LatestPriceResponse */
        LatestPriceResponse: {
            data: components["schemas"]["LatestPriceBar"];
            ticker: components["schemas"]["PriceTicker"];
        };
        /** MacdPoint */
        MacdPoint: {
            /** Histogram */
            histogram: number | null;
            /**
             * Ma Type
             * @enum {string}
             */
            ma_type: "sma" | "ema";
            /** Signal */
            signal: number | null;
            /** Value */
            value: number;
        };
        /** MacroObservationItem */
        MacroObservationItem: {
            /** Date */
            date: string;
            /** Value */
            value: number;
        };
        /** MacroSeriesListResponse */
        MacroSeriesListResponse: {
            /** Data */
            data: components["schemas"]["MacroSeriesSummary"][];
            /** Total */
            total: number;
        };
        /** MacroSeriesObservationsResponse */
        MacroSeriesObservationsResponse: {
            /** Count */
            count: number;
            /** Data */
            data: components["schemas"]["MacroObservationItem"][];
            series: components["schemas"]["MacroSeriesSummary"];
        };
        /** MacroSeriesSummary */
        MacroSeriesSummary: {
            /**
             * Code
             * @description Series code, e.g. USDIDR
             */
            code: string;
            /**
             * Frequency
             * @enum {string}
             */
            frequency: "daily" | "monthly";
            /** Is Active */
            is_active: boolean;
            /**
             * Last Error
             * @description Error of the last failed run, if any
             */
            last_error?: string | null;
            /** Last Synced At */
            last_synced_at?: string | null;
            /**
             * Latest Date
             * @description Newest stored observation (YYYY-MM-DD)
             */
            latest_date?: string | null;
            /** Latest Value */
            latest_value?: number | null;
            /** Name */
            name: string;
            /** Observation Count */
            observation_count: number;
            /**
             * Source
             * @enum {string}
             */
            source: "yahoo" | "fred";
            /**
             * Source Symbol
             * @description Symbol or series id at the source, e.g. IDR=X, DGS10
             */
            source_symbol: string;
            /** Unit */
            unit: string;
        };
        /**
         * MarketRatingItemResponse
         * @description Per-market, per-direction calendar-block rating for one strategy (#351, #352, #353).
         */
        MarketRatingItemResponse: {
            /**
             * Actionable
             * @default false
             */
            actionable: boolean;
            /** Avg Excess Return Pct */
            avg_excess_return_pct?: number | null;
            /** Avg Net Return Pct */
            avg_net_return_pct?: number | null;
            /** Block Count */
            block_count: number;
            /**
             * Block Unit
             * @enum {string}
             */
            block_unit: "month" | "quarter";
            /**
             * Direction
             * @enum {string}
             */
            direction: "bullish" | "bearish";
            /** Excess Ci High */
            excess_ci_high?: number | null;
            /** Excess Ci Low */
            excess_ci_low?: number | null;
            /** Horizon Bars */
            horizon_bars: number;
            /** Inactive Ticker Count */
            inactive_ticker_count?: number | null;
            /**
             * Info Only
             * @default false
             */
            info_only: boolean;
            /**
             * Market Edge Status
             * @default unproven
             * @enum {string}
             */
            market_edge_status: "edge" | "no_edge" | "unproven";
            /** Net Ci High */
            net_ci_high?: number | null;
            /** Net Ci Low */
            net_ci_low?: number | null;
            /**
             * Profit Status
             * @default unproven
             * @enum {string}
             */
            profit_status: "profitable" | "losing" | "unproven";
            /** Provisional Close Count */
            provisional_close_count?: number | null;
            /** Rating Market */
            rating_market: string;
            /** Rating Market Label */
            rating_market_label: string;
            /** Sample Count */
            sample_count: number;
            /** Stock Avg Return Pct */
            stock_avg_return_pct?: number | null;
            /** Week Excess Ci High */
            week_excess_ci_high?: number | null;
            /** Week Excess Ci Low */
            week_excess_ci_low?: number | null;
        };
        /** MarketRegimeResponse */
        MarketRegimeResponse: {
            /** History */
            history: components["schemas"]["RegimeDayOut"][];
            /** Index Code */
            index_code: string;
            latest: components["schemas"]["RegimeDayOut"] | null;
            /** Regime Version */
            regime_version: string;
            /** Validated */
            validated: boolean;
        };
        /**
         * MarketWideMoveResponse
         * @description The largest market-wide move behind a confluence row (#354).
         */
        MarketWideMoveResponse: {
            /** Detector Id */
            detector_id: string;
            /**
             * Direction
             * @enum {string}
             */
            direction: "bullish" | "bearish";
            /** Same Day Count */
            same_day_count: number;
            /** Same Day Share */
            same_day_share: number;
            /** Signal Date */
            signal_date: string;
        };
        /**
         * MigrateMacdResponse
         * @description Counters come from `DataSyncService.migrate_macd_modes`; the no-match answer has fewer.
         */
        MigrateMacdResponse: {
            /** Duplicate Legacy Rows Removed */
            duplicate_legacy_rows_removed?: number | null;
            /** Include Inactive */
            include_inactive: boolean;
            /** Index Code */
            index_code: string | null;
            /** Legacy Rows Migrated */
            legacy_rows_migrated: number;
            /** Macd Ema Added */
            macd_ema_added: number;
            /** Macd Sma Added */
            macd_sma_added: number;
            /** Message */
            message: string;
            /** Tickers Processed */
            tickers_processed: number;
        };
        /**
         * NotFoundBody
         * @description 200 body some indicator routes return for an unknown ticker (kept for compatibility).
         */
        NotFoundBody: {
            /** Error */
            error: string;
        };
        /** PriceBar */
        PriceBar: {
            /** Adj Close */
            adj_close: number | null;
            /** Close */
            close: number;
            /** Date */
            date: string;
            /** High */
            high: number | null;
            /** Low */
            low: number | null;
            /** Open */
            open: number | null;
            /** Volume */
            volume: number | null;
        };
        /** PriceHistoryResponse */
        PriceHistoryResponse: {
            /** Count */
            count: number;
            /** Data */
            data: components["schemas"]["PriceBar"][];
            ticker: components["schemas"]["PriceTicker"];
        };
        /** PriceTicker */
        PriceTicker: {
            /** Name */
            name: string | null;
            /** Symbol */
            symbol: string;
        };
        /** RegimeDayOut */
        RegimeDayOut: {
            /** Breadth */
            breadth: number | null;
            /** Close */
            close: number;
            /** Date */
            date: string;
            /** Raw State */
            raw_state: ("crisis" | "bear" | "bull_volatile" | "bull" | "neutral") | null;
            /** Sma200 */
            sma200: number | null;
            /** Sma50 Slope */
            sma50_slope: number | null;
            /** State */
            state: ("crisis" | "bear" | "bull_volatile" | "bull" | "neutral") | null;
            /** Vol Pct */
            vol_pct: number | null;
        };
        /** RootResponse */
        RootResponse: {
            /** Message */
            message: string;
            /** Version */
            version: string;
        };
        /**
         * ScheduledJob
         * @description The last known result of one scheduled server job (#360).
         */
        ScheduledJob: {
            /**
             * Ended At
             * @description For disk-check the time of the check
             */
            ended_at: string | null;
            /**
             * Job
             * @description Job name, e.g. sync-jci, backup or disk-check
             */
            job: string;
            /**
             * Last Ok At
             * @description End of the last run that went well
             */
            last_ok_at: string | null;
            /**
             * Missed
             * @description A run that went well is overdue
             */
            missed: boolean;
            /** Started At */
            started_at: string | null;
            /**
             * State
             * @description warn and critical only for disk-check (free disk space). unknown: no readable status file
             * @enum {string}
             */
            state: "running" | "ok" | "failed" | "killed" | "timeout" | "skipped_low_disk" | "unknown" | "warn" | "critical";
        };
        /**
         * ScreenerPresetResponse
         * @description Returned for `preset=bullish_divergence` (not implemented yet: always empty).
         */
        ScreenerPresetResponse: {
            /** Preset */
            preset: string;
            /** Results */
            results: components["schemas"]["ScreenerRow"][];
        };
        /** ScreenerResponse */
        ScreenerResponse: {
            /** Results */
            results: components["schemas"]["ScreenerRow"][];
            /** Total */
            total: number;
        };
        /** ScreenerRow */
        ScreenerRow: {
            /** Latest Close */
            latest_close: number | null;
            /** Latest Volume */
            latest_volume: number | null;
            /** Name */
            name: string | null;
            /** Sector */
            sector: string | null;
            /** Symbol */
            symbol: string;
        };
        /** ShadowDetectorRow */
        ShadowDetectorRow: {
            /** Avg Lag Bars */
            avg_lag_bars: number | null;
            /** Detector Id */
            detector_id: string;
            /** Detector Version */
            detector_version: string;
            /** Live Signals */
            live_signals: number;
            paper: components["schemas"]["ShadowPaper"];
            /** Pending */
            pending: number;
            /** Resolved Before Entry */
            resolved_before_entry: number;
            /**
             * Status
             * @enum {string}
             */
            status: "above_zero" | "below_zero" | "low_sample" | "no_live_data";
            /** Window Excess Pct */
            window_excess_pct: number | null;
            /** Window Expectancy Pct */
            window_expectancy_pct: number | null;
            /** Window Graded Expectancy Pct */
            window_graded_expectancy_pct: number | null;
            /** Window Index Return Pct */
            window_index_return_pct: number | null;
            /** Window Index Trades */
            window_index_trades: number;
            /** Window Trades */
            window_trades: number;
            /** Window Win Rate */
            window_win_rate: number | null;
        };
        /** ShadowEquityPoint */
        ShadowEquityPoint: {
            /** Date */
            date: string;
            /** Drawdown Pct */
            drawdown_pct: number;
            /** Equity */
            equity: number;
        };
        /** ShadowLeaderboardResponse */
        ShadowLeaderboardResponse: {
            /** As Of */
            as_of: string;
            /** Detectors */
            detectors: components["schemas"]["ShadowDetectorRow"][];
            /** Index Code */
            index_code: string | null;
            /** Live Lag Days */
            live_lag_days: number;
            /** Min Trades */
            min_trades: number;
            /** Window Days */
            window_days: number;
        };
        /** ShadowPaper */
        ShadowPaper: {
            /** Equity */
            equity: components["schemas"]["ShadowEquityPoint"][];
            /** Final Equity */
            final_equity: number;
            /** First Entry */
            first_entry: string | null;
            /** Max Drawdown Pct */
            max_drawdown_pct: number;
            /** Total Return Pct */
            total_return_pct: number;
            /** Trades */
            trades: number;
        };
        /** SignalAlert */
        SignalAlert: {
            /**
             * Actionable
             * @default false
             */
            actionable: boolean;
            audit?: components["schemas"]["AlertAudit"] | null;
            /** Block Count */
            block_count?: number | null;
            /** Block Unit */
            block_unit?: ("month" | "quarter") | null;
            /** Detector Id */
            detector_id: string;
            /** Detector Version */
            detector_version: string;
            /** Direction */
            direction: string;
            /**
             * Edge Status
             * @enum {string}
             */
            edge_status: "edge" | "no_edge" | "unproven";
            /** Entry Price */
            entry_price: number;
            /** Event Id */
            event_id: number;
            /** Index Code */
            index_code: string;
            /**
             * Info Only
             * @default false
             */
            info_only: boolean;
            /** Invalidation Level */
            invalidation_level?: number | null;
            /** Market Avg Excess Return Pct */
            market_avg_excess_return_pct?: number | null;
            /** Market Avg Net Return Pct */
            market_avg_net_return_pct?: number | null;
            /**
             * Market Edge Status
             * @default unproven
             * @enum {string}
             */
            market_edge_status: "edge" | "no_edge" | "unproven";
            /** Market Excess Ci High */
            market_excess_ci_high?: number | null;
            /** Market Excess Ci Low */
            market_excess_ci_low?: number | null;
            /** Market Inactive Ticker Count */
            market_inactive_ticker_count?: number | null;
            /** Market Provisional Close Count */
            market_provisional_close_count?: number | null;
            /** Market Sample Count */
            market_sample_count?: number | null;
            /**
             * Market Wide
             * @description same_day_share of 0.05 or more and same_day_count of 10 or more.
             */
            market_wide: boolean;
            /** Net Ci High */
            net_ci_high?: number | null;
            /** Net Ci Low */
            net_ci_low?: number | null;
            /**
             * Profit Status
             * @default unproven
             * @enum {string}
             */
            profit_status: "profitable" | "losing" | "unproven";
            /** Rating Market */
            rating_market?: string | null;
            /** Rating Market Label */
            rating_market_label?: string | null;
            /**
             * Same Day Count
             * @description Active tickers of the market with this detector and direction that day (#354).
             */
            same_day_count: number;
            /**
             * Same Day Share
             * @description same_day_count over all active tickers of the market, 0 to 1.
             */
            same_day_share: number;
            /**
             * Signal Date
             * Format: date
             */
            signal_date: string;
            /** Stock Avg Return Pct */
            stock_avg_return_pct?: number | null;
            /** Sub Type */
            sub_type: string;
            /** Symbol */
            symbol: string;
            /** Target Level */
            target_level?: number | null;
        };
        /** SignalAlertsResponse */
        SignalAlertsResponse: {
            /** Items */
            items: components["schemas"]["SignalAlert"][];
            /**
             * Next Cursor
             * @description Pass as `since` to continue. Null when nothing newer exists.
             */
            next_cursor?: number | null;
        };
        /**
         * SignalHistoryEventResponse
         * @description One persisted historical signal event with its chart geometry and graded outcomes.
         */
        SignalHistoryEventResponse: {
            /**
             * Actionable
             * @default false
             */
            actionable: boolean;
            /** Block Count */
            block_count?: number | null;
            /** Block Unit */
            block_unit?: ("month" | "quarter") | null;
            /** Bucket */
            bucket: {
                [key: string]: string;
            };
            /** Context */
            context: {
                [key: string]: unknown;
            };
            /** Detector Id */
            detector_id: string;
            /** Detector Version */
            detector_version: string;
            /**
             * Direction
             * @enum {string}
             */
            direction: "bullish" | "bearish";
            /** Entry Price */
            entry_price: number;
            /** Geometry */
            geometry: {
                [key: string]: unknown;
            };
            /** Id */
            id: number;
            /**
             * Info Only
             * @default false
             */
            info_only: boolean;
            /** Invalidation Level */
            invalidation_level: number | null;
            /** Market Avg Excess Return Pct */
            market_avg_excess_return_pct?: number | null;
            /** Market Avg Net Return Pct */
            market_avg_net_return_pct?: number | null;
            /**
             * Market Edge Status
             * @default unproven
             * @enum {string}
             */
            market_edge_status: "edge" | "no_edge" | "unproven";
            /** Market Excess Ci High */
            market_excess_ci_high?: number | null;
            /** Market Excess Ci Low */
            market_excess_ci_low?: number | null;
            /** Market Inactive Ticker Count */
            market_inactive_ticker_count?: number | null;
            /** Market Provisional Close Count */
            market_provisional_close_count?: number | null;
            /** Market Sample Count */
            market_sample_count?: number | null;
            /**
             * Maturity
             * @enum {string}
             */
            maturity: "stable" | "experimental";
            /** Net Ci High */
            net_ci_high?: number | null;
            /** Net Ci Low */
            net_ci_low?: number | null;
            /** Outcomes */
            outcomes: {
                [key: string]: components["schemas"]["SignalOutcomeResponse"];
            };
            /**
             * Profit Status
             * @default unproven
             * @enum {string}
             */
            profit_status: "profitable" | "losing" | "unproven";
            /** Rating Market */
            rating_market?: string | null;
            /** Rating Market Label */
            rating_market_label?: string | null;
            /** Signal Date */
            signal_date: string;
            /** Stock Avg Return Pct */
            stock_avg_return_pct?: number | null;
            /** Sub Type */
            sub_type: string;
            /** Target Level */
            target_level: number | null;
        };
        /**
         * SignalOutcomeResponse
         * @description Graded forward outcome for one signal event at one horizon.
         */
        SignalOutcomeResponse: {
            /** Bars To Invalidation */
            bars_to_invalidation: number | null;
            /** Bars To Target */
            bars_to_target: number | null;
            /** Exit Bar */
            exit_bar: number | null;
            /** Exit Return Pct */
            exit_return_pct: number | null;
            /** Fee Bps */
            fee_bps: number;
            /** Mae Pct */
            mae_pct: number | null;
            /** Mfe Pct */
            mfe_pct: number | null;
            /** Net Return Pct */
            net_return_pct: number | null;
            /** Raw Return Pct */
            raw_return_pct: number | null;
            /**
             * Status
             * @enum {string}
             */
            status: "pending" | "hit" | "miss" | "invalidated";
            /** Target Hit */
            target_hit: boolean | null;
        };
        /**
         * SignalSummaryResponse
         * @description Response envelope for GET /api/v1/signals/summary.
         */
        SignalSummaryResponse: {
            /** Bucket */
            bucket: {
                [key: string]: string;
            };
            /** Computed At */
            computed_at: string | null;
            /** Detector Id */
            detector_id: string;
            /** Detector Version */
            detector_version: string;
            /** Scope */
            scope: string;
            stats: components["schemas"]["AuditStatsResponse"];
            /** Tiers */
            tiers?: {
                [key: string]: string;
            };
        };
        /**
         * SimilarAuditStatsResponse
         * @description Market-wide bucket stats plus the bucket key-values that were matched.
         */
        SimilarAuditStatsResponse: {
            /**
             * Actionable
             * @default false
             */
            actionable: boolean;
            /** Avg Mae Pct */
            avg_mae_pct: number | null;
            /** Avg Mfe Pct */
            avg_mfe_pct: number | null;
            /** Baseline Excess Ci High */
            baseline_excess_ci_high?: number | null;
            /** Baseline Excess Ci Low */
            baseline_excess_ci_low?: number | null;
            /** Baseline Excess Pct */
            baseline_excess_pct: number | null;
            /** Block Count */
            block_count?: number | null;
            /** Block Unit */
            block_unit?: ("month" | "quarter") | null;
            /** Ci High */
            ci_high: number | null;
            /** Ci Low */
            ci_low: number | null;
            /**
             * Edge Status
             * @default unproven
             * @enum {string}
             */
            edge_status: "edge" | "no_edge" | "unproven";
            /** Expectancy Pct */
            expectancy_pct: number | null;
            /** Hits */
            hits: number;
            /** Horizon */
            horizon: number;
            /** Inactive Ticker Count */
            inactive_ticker_count?: number | null;
            /**
             * Info Only
             * @default false
             */
            info_only: boolean;
            /** Invalidated */
            invalidated: number;
            /** Invalidation Rate */
            invalidation_rate: number | null;
            /** Low Sample */
            low_sample: boolean;
            /** Market Avg Excess Return Pct */
            market_avg_excess_return_pct?: number | null;
            /** Market Avg Net Return Pct */
            market_avg_net_return_pct?: number | null;
            /**
             * Market Edge Status
             * @default unproven
             * @enum {string}
             */
            market_edge_status: "edge" | "no_edge" | "unproven";
            /** Market Excess Ci High */
            market_excess_ci_high?: number | null;
            /** Market Excess Ci Low */
            market_excess_ci_low?: number | null;
            /** Market Inactive Ticker Count */
            market_inactive_ticker_count?: number | null;
            /** Market Provisional Close Count */
            market_provisional_close_count?: number | null;
            /** Market Sample Count */
            market_sample_count?: number | null;
            /** Matched Keys */
            matched_keys: {
                [key: string]: string;
            };
            /** Misses */
            misses: number;
            /** N */
            n: number;
            /** Net Ci High */
            net_ci_high?: number | null;
            /** Net Ci Low */
            net_ci_low?: number | null;
            /** Pending */
            pending: number;
            /**
             * Profit Status
             * @default unproven
             * @enum {string}
             */
            profit_status: "profitable" | "losing" | "unproven";
            /** Rating Market */
            rating_market?: string | null;
            /** Rating Market Label */
            rating_market_label?: string | null;
            /** Stock Avg Return Pct */
            stock_avg_return_pct?: number | null;
            /** Win Rate */
            win_rate: number | null;
            /** Win Rate Ci High */
            win_rate_ci_high: number | null;
            /** Win Rate Ci Low */
            win_rate_ci_low: number | null;
        };
        /**
         * SimilarExampleResponse
         * @description One recent historical signal from the same similarity bucket.
         */
        SimilarExampleResponse: {
            /** Entry Price */
            entry_price: number;
            /** Event Id */
            event_id: number;
            /** Exit Return Pct */
            exit_return_pct: number | null;
            /** Net Return Pct */
            net_return_pct: number | null;
            /** Signal Date */
            signal_date: string;
            /**
             * Status
             * @enum {string}
             */
            status: "pending" | "hit" | "miss" | "invalidated";
            /** Symbol */
            symbol: string;
        };
        /**
         * SimilarSignalsResponse
         * @description Response envelope for GET /api/v1/signals/{event_id}/similar.
         */
        SimilarSignalsResponse: {
            /** Detector Id */
            detector_id: string;
            /** Detector Version */
            detector_version: string;
            /** Event Id */
            event_id: number;
            /** Horizon */
            horizon: number;
            /** Matched Keys */
            matched_keys: {
                [key: string]: string;
            };
            /** Recent Examples */
            recent_examples: components["schemas"]["SimilarExampleResponse"][];
            /** Scope */
            scope: string;
            stats: components["schemas"]["AuditStatsResponse"];
        };
        /** StatsIndex */
        StatsIndex: {
            /** Code */
            code: string;
            /** Last Sync */
            last_sync: string | null;
            /** Name */
            name: string;
            /** Ticker Count */
            ticker_count: number;
            /** Yfinance Suffix */
            yfinance_suffix: string;
        };
        /** StatsResponse */
        StatsResponse: {
            /** Indexes */
            indexes: components["schemas"]["StatsIndex"][];
            /** Last Global Sync */
            last_global_sync: string | null;
            /** Total Indexes */
            total_indexes: number;
            /** Total Tickers */
            total_tickers: number;
            /** Version */
            version: string;
        };
        /**
         * StrategyTrackRecordResponse
         * @description Measured track record sourced from persisted signal_bucket_stats (no hardcoded numbers).
         */
        StrategyTrackRecordResponse: {
            /** Detector Version */
            detector_version: string;
            /** Evaluated At */
            evaluated_at: string;
            /** Horizons */
            horizons: {
                [key: string]: components["schemas"]["AuditStatsResponse"];
            };
            /** Source */
            source: string;
        };
        /** SyncIdleResponse */
        SyncIdleResponse: {
            /**
             * Status
             * @constant
             */
            status: "idle";
        };
        /** SyncProgress */
        SyncProgress: {
            /** Current Ticker */
            current_ticker: string | null;
            /** Estimated Remaining Seconds */
            estimated_remaining_seconds: number;
            /** Failed Tickers */
            failed_tickers: number;
            /** Percent Complete */
            percent_complete: number;
            /** Processed Tickers */
            processed_tickers: number;
            /** Total Tickers */
            total_tickers: number;
        };
        /** SyncProgressResponse */
        SyncProgressResponse: {
            progress: components["schemas"]["SyncProgress"];
            /**
             * Status
             * @enum {string}
             */
            status: "pending" | "in_progress" | "completed" | "failed" | "cancelled";
            /** Sync Id */
            sync_id: string;
        };
        /** SyncStartResponse */
        SyncStartResponse: {
            /** Index Code */
            index_code: string;
            /** Message */
            message: string;
            /**
             * Status
             * @constant
             */
            status: "in_progress";
            /** Sync Id */
            sync_id: string;
        };
        /** SyncStatusResponse */
        SyncStatusResponse: {
            /** Is Active */
            is_active: boolean;
            /** Last Sync Date */
            last_sync_date: string | null;
            /** Last Sync Timestamp */
            last_sync_timestamp: string | null;
            /** Name */
            name: string | null;
            /** Status */
            status: string;
            /** Symbol */
            symbol: string;
        };
        /** SyncStopResponse */
        SyncStopResponse: {
            /** Message */
            message: string;
            /**
             * Status
             * @enum {string}
             */
            status: "pending" | "in_progress" | "completed" | "failed" | "cancelled";
            /** Sync Id */
            sync_id: string;
        };
        /** TickerDetail */
        TickerDetail: {
            /** Asset Class */
            asset_class: string;
            /**
             * Canonical Id
             * @description EXCHANGE:SYMBOL, e.g. IDX:BBCA (#140).
             */
            canonical_id: string;
            /** Currency */
            currency: string;
            /** Exchange */
            exchange: string;
            /**
             * Index
             * @description Home index code.
             */
            index: string | null;
            /** Industry */
            industry: string | null;
            key_metrics: components["schemas"]["KeyMetrics"] | null;
            /** Name */
            name: string | null;
            /** Sector */
            sector: string | null;
            /** Symbol */
            symbol: string;
            /** Timezone */
            timezone: string;
        };
        /** TickerDivergencesResponse */
        TickerDivergencesResponse: {
            /** Events */
            events: components["schemas"]["DivergenceEvent"][];
            /** Include Invalidated */
            include_invalidated: boolean;
            /** Symbol */
            symbol: string;
        };
        /** TickerListItem */
        TickerListItem: {
            /** Asset Class */
            asset_class: string;
            /**
             * Canonical Id
             * @description EXCHANGE:SYMBOL, e.g. IDX:BBCA (#140).
             */
            canonical_id: string;
            /** Currency */
            currency: string;
            /** Exchange */
            exchange: string;
            /**
             * Index
             * @description Home index code.
             */
            index: string | null;
            /** Industry */
            industry: string | null;
            /** Name */
            name: string | null;
            /** Sector */
            sector: string | null;
            /** Symbol */
            symbol: string;
            /** Timezone */
            timezone: string;
        };
        /** TickerListResponse */
        TickerListResponse: {
            /** Data */
            data: components["schemas"]["TickerListItem"][];
            /** Total */
            total: number;
        };
        /**
         * TickerSignalHistoryResponse
         * @description Response envelope for GET /api/v1/tickers/{symbol}/signals/history.
         */
        TickerSignalHistoryResponse: {
            /** Events */
            events: components["schemas"]["SignalHistoryEventResponse"][];
            /** Horizon */
            horizon: number;
            /** Similar Summary */
            similar_summary: {
                [key: string]: components["schemas"]["SimilarAuditStatsResponse"];
            };
            /** Symbol */
            symbol: string;
            /** Ticker Summary */
            ticker_summary: {
                [key: string]: components["schemas"]["AuditStatsResponse"];
            };
            /** View Summary */
            view_summary: {
                [key: string]: components["schemas"]["AuditStatsResponse"];
            };
        };
        /** TickerTrianglesResponse */
        TickerTrianglesResponse: {
            /** Events */
            events: components["schemas"]["TriangleEvent"][];
            /** Symbol */
            symbol: string;
        };
        /** TriangleEvent */
        TriangleEvent: {
            /** Action */
            action: string;
            /** Apex Timestamp */
            apex_timestamp: number;
            /** Breakout Close Count */
            breakout_close_count: number;
            /** Breakout Direction */
            breakout_direction: ("bullish" | "bearish") | null;
            /** Color Hex */
            color_hex: string;
            /**
             * Confidence Level
             * @enum {string}
             */
            confidence_level: "low" | "medium" | "high";
            /** Confidence Score */
            confidence_score: number;
            /** Formation Start Timestamp */
            formation_start_timestamp: number;
            /** Invalidation Level */
            invalidation_level: number | null;
            /**
             * Line Style
             * @enum {string}
             */
            line_style: "dashed" | "solid";
            lower_line: components["schemas"]["TriangleLine"];
            /** Lower Touch Count */
            lower_touch_count: number;
            /** Signal Timestamp */
            signal_timestamp: number;
            /**
             * State
             * @enum {string}
             */
            state: "potential" | "breakout";
            /** Total Touch Count */
            total_touch_count: number;
            /**
             * Triangle Type
             * @enum {string}
             */
            triangle_type: "symmetrical" | "ascending" | "descending";
            upper_line: components["schemas"]["TriangleLine"];
            /** Upper Touch Count */
            upper_touch_count: number;
            /** Volume Ratio */
            volume_ratio: number | null;
        };
        /** TriangleLine */
        TriangleLine: {
            /** End Price */
            end_price: number;
            /** End Timestamp */
            end_timestamp: number;
            /** Start Price */
            start_price: number;
            /** Start Timestamp */
            start_timestamp: number;
        };
        /** TriangleScreenerEvent */
        TriangleScreenerEvent: {
            /** Action */
            action: string;
            /**
             * Actionable
             * @default false
             */
            actionable: boolean;
            /** Apex Timestamp */
            apex_timestamp: number;
            /**
             * Asset Class
             * @default equity
             */
            asset_class: string;
            /** Avg Traded Value 20D */
            avg_traded_value_20d?: number | null;
            /** Block Count */
            block_count?: number | null;
            /** Block Unit */
            block_unit?: ("month" | "quarter") | null;
            /** Breakout Close Count */
            breakout_close_count: number;
            /** Breakout Direction */
            breakout_direction: ("bullish" | "bearish") | null;
            /** Color Hex */
            color_hex: string;
            /**
             * Confidence Level
             * @enum {string}
             */
            confidence_level: "low" | "medium" | "high";
            /** Confidence Score */
            confidence_score: number;
            /**
             * Currency
             * @description Quote currency of the prices
             * @default IDR
             */
            currency: string;
            /**
             * Edge Status
             * @default unproven
             * @enum {string}
             */
            edge_status: "edge" | "no_edge" | "unproven";
            /**
             * Exchange
             * @description Listing exchange code
             * @default IDX
             */
            exchange: string;
            /**
             * Expectancy Pct
             * @description Net expectancy (%) of the row's strategy at the detector's default horizon (20 bars), from the same home-index stats row as edge_status; null without one (#324).
             */
            expectancy_pct?: number | null;
            /** Formation Start Timestamp */
            formation_start_timestamp: number;
            /**
             * Info Only
             * @default false
             */
            info_only: boolean;
            /** Invalidation Level */
            invalidation_level: number | null;
            /**
             * Line Style
             * @enum {string}
             */
            line_style: "dashed" | "solid";
            lower_line: components["schemas"]["TriangleLine"];
            /** Lower Touch Count */
            lower_touch_count: number;
            /** Market Avg Excess Return Pct */
            market_avg_excess_return_pct?: number | null;
            /** Market Avg Net Return Pct */
            market_avg_net_return_pct?: number | null;
            /**
             * Market Edge Status
             * @default unproven
             * @enum {string}
             */
            market_edge_status: "edge" | "no_edge" | "unproven";
            /** Market Excess Ci High */
            market_excess_ci_high?: number | null;
            /** Market Excess Ci Low */
            market_excess_ci_low?: number | null;
            /** Market Inactive Ticker Count */
            market_inactive_ticker_count?: number | null;
            /** Market Provisional Close Count */
            market_provisional_close_count?: number | null;
            /** Market Sample Count */
            market_sample_count?: number | null;
            /** Name */
            name: string | null;
            /** Net Ci High */
            net_ci_high?: number | null;
            /** Net Ci Low */
            net_ci_low?: number | null;
            /**
             * Profit Status
             * @default unproven
             * @enum {string}
             */
            profit_status: "profitable" | "losing" | "unproven";
            /** Rating Market */
            rating_market?: string | null;
            /** Rating Market Label */
            rating_market_label?: string | null;
            /** Signal Timestamp */
            signal_timestamp: number;
            /**
             * State
             * @enum {string}
             */
            state: "potential" | "breakout";
            /** Stock Avg Return Pct */
            stock_avg_return_pct?: number | null;
            /** Symbol */
            symbol: string;
            /** Total Touch Count */
            total_touch_count: number;
            /**
             * Triangle Type
             * @enum {string}
             */
            triangle_type: "symmetrical" | "ascending" | "descending";
            upper_line: components["schemas"]["TriangleLine"];
            /** Upper Touch Count */
            upper_touch_count: number;
            /** Volume Ratio */
            volume_ratio: number | null;
        };
        /** TriangleScreenerResponse */
        TriangleScreenerResponse: {
            /** Count */
            count: number;
            /** Lookback Days */
            lookback_days: number;
            /** Min Traded Value */
            min_traded_value?: number | null;
            /** Results */
            results: components["schemas"]["TriangleScreenerEvent"][];
        };
        /** ValidationError */
        ValidationError: {
            /** Context */
            ctx?: Record<string, never>;
            /** Input */
            input?: unknown;
            /** Location */
            loc: (string | number)[];
            /** Message */
            msg: string;
            /** Error Type */
            type: string;
        };
        /**
         * VersionCompareHorizon
         * @description One grading horizon of GET /signals/compare: stats for both versions side by side.
         */
        VersionCompareHorizon: {
            a: components["schemas"]["AuditStatsResponse"];
            b: components["schemas"]["AuditStatsResponse"];
            /** Baseline Excess Diff Pct */
            baseline_excess_diff_pct: number | null;
            /** Horizon */
            horizon: number;
            /** Win Rate Diff */
            win_rate_diff: number | null;
        };
        /**
         * VersionCompareResponse
         * @description Response envelope for GET /api/v1/signals/compare (#188).
         */
        VersionCompareResponse: {
            /** Computed At */
            computed_at: string | null;
            /** Default Version */
            default_version: string;
            /** Detector Id */
            detector_id: string;
            /** Horizons */
            horizons: components["schemas"]["VersionCompareHorizon"][];
            /** Scope */
            scope: string;
            /** Version A */
            version_a: string;
            /** Version B */
            version_b: string;
            /** Versions */
            versions: string[];
        };
        /** WatchlistActiveSignal */
        WatchlistActiveSignal: {
            /** Detector Id */
            detector_id: string;
            /** Detector Version */
            detector_version: string;
            /** Direction */
            direction: string;
            /** Entry Price */
            entry_price: number;
            /** Event Id */
            event_id: number;
            /** Invalidation Level */
            invalidation_level: number | null;
            /**
             * Signal Date
             * Format: date
             */
            signal_date: string;
            /** Sub Type */
            sub_type: string;
            /** Target Level */
            target_level: number | null;
        };
        /** WatchlistCreate */
        WatchlistCreate: {
            /** Name */
            name: string;
        };
        /** WatchlistDetailResponse */
        WatchlistDetailResponse: {
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Id */
            id: number;
            /** Items */
            items: components["schemas"]["WatchlistItemRow"][];
            /** Name */
            name: string;
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
        };
        /** WatchlistItemCreate */
        WatchlistItemCreate: {
            /** Note */
            note?: string | null;
            /** Symbol */
            symbol: string;
        };
        /** WatchlistItemRow */
        WatchlistItemRow: {
            /** Active Signals */
            active_signals: components["schemas"]["WatchlistActiveSignal"][];
            /**
             * Added At
             * Format: date-time
             */
            added_at: string;
            /** Avg Traded Value 20D */
            avg_traded_value_20d: number | null;
            /** Change Pct */
            change_pct: number | null;
            /** Last Close */
            last_close: number | null;
            /** Last Date */
            last_date: string | null;
            /** Name */
            name: string | null;
            /** Note */
            note: string | null;
            /** Prev Close */
            prev_close: number | null;
            /** Sector */
            sector: string | null;
            /** Symbol */
            symbol: string;
            /** Track Record */
            track_record: components["schemas"]["WatchlistTrackRecord"][];
        };
        /** WatchlistRename */
        WatchlistRename: {
            /** Name */
            name: string;
        };
        /** WatchlistSummary */
        WatchlistSummary: {
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Id */
            id: number;
            /** Item Count */
            item_count: number;
            /** Name */
            name: string;
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
        };
        /**
         * WatchlistTrackRecord
         * @description This ticker's resolved outcomes for one detector at the default horizon (net of fees).
         */
        WatchlistTrackRecord: {
            /** Avg Net Return Pct */
            avg_net_return_pct: number | null;
            /** Detector Id */
            detector_id: string;
            /** Hits */
            hits: number;
            /** Horizon */
            horizon: number;
            /** Low Sample */
            low_sample: boolean;
            /** N */
            n: number;
            /** Win Rate */
            win_rate: number | null;
        };
        /** WatchlistsListResponse */
        WatchlistsListResponse: {
            /** Watchlists */
            watchlists: components["schemas"]["WatchlistSummary"][];
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    root__get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RootResponse"];
                };
            };
        };
    };
    list_signal_alerts_api_v1_alerts_signals_get: {
        parameters: {
            query?: {
                /** @description Cursor: last event_id seen */
                since?: number;
                index_code?: string | null;
                detector_id?: string | null;
                /** @description Only this edge status (overrides include_experimental) */
                edge_status?: ("edge" | "no_edge" | "unproven") | null;
                /** @description Also return `no_edge` signals */
                include_experimental?: boolean;
                /** @description Also return signals older than the latest session - 1 */
                include_backfill?: boolean;
                /** @description Only return actionable (20-bar edge + profitable) signals (#351) */
                actionable_only?: boolean;
                limit?: number;
            };
            header?: {
                authorization?: string | null;
            };
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SignalAlertsResponse"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
            /** @description Too Many Requests */
            429: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
        };
    };
    get_calendar_events_api_v1_calendar_events_get: {
        parameters: {
            query?: {
                /** @description Add this ticker's earnings dates */
                symbol?: string | null;
                /** @description First event date, YYYY-MM-DD (inclusive) */
                from?: string | null;
                /** @description Last event date, YYYY-MM-DD (inclusive) */
                to?: string | null;
                /** @description Comma-separated kinds; default all */
                kinds?: string | null;
                /** @description Replay the calendar as known at this instant (ISO 8601) */
                as_of?: string | null;
                limit?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CalendarEventsResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_ticker_divergences_api_v1_charts__ticker_symbol__divergences_get: {
        parameters: {
            query?: {
                /** @description Number of bars to the left of a pivot that must be higher */
                pivot_left_window?: number;
                /** @description Minimum right bars for a pivot to be confirmed */
                confirmed_right_min?: number;
                /** @description Maximum right bars for a confirmed pivot */
                confirmed_right_max?: number;
                /** @description Minimum right bars for an aggressive pivot */
                aggressive_right_min?: number;
                /** @description Maximum right bars for an aggressive pivot */
                aggressive_right_max?: number;
                /** @description Include invalidated aggressive/emerging events */
                include_invalidated?: boolean;
            };
            header?: never;
            path: {
                ticker_symbol: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TickerDivergencesResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_ticker_triangles_api_v1_charts__ticker_symbol__triangles_get: {
        parameters: {
            query?: {
                /** @description Historical bars used for triangle detection */
                lookback_bars?: number;
                /** @description Pivot-left bars for local highs/lows */
                pivot_left_window?: number;
                /** @description Pivot-right bars for local highs/lows */
                pivot_right_window?: number;
                /** @description Include potential triangle events */
                include_potential?: boolean;
                /** @description Include breakout triangle events */
                include_breakouts?: boolean;
                /** @description CSV filter: symmetrical,ascending,descending */
                triangle_types?: string;
                /** @description Breakout direction filter: all,bullish,bearish */
                direction?: string;
                /** @description Minimum confidence score (0-100) */
                min_confidence?: number;
                /** @description If true, uses a lower breakout buffer to increase breakout sensitivity */
                breakout_relaxed?: boolean;
            };
            header?: never;
            path: {
                ticker_symbol: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TickerTrianglesResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_detectors_api_v1_detectors_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DetectorsListResponse"];
                };
            };
        };
    };
    get_fx_rates_api_v1_fx_rates_get: {
        parameters: {
            query?: {
                /** @description Base currency, e.g. IDR */
                base?: string;
                /** @description Comma-separated quote currencies (default: every supported one) */
                quotes?: string | null;
                /** @description Alias of quotes (merged with it when both are given) */
                quote?: string | null;
                /** @description Rates as of this date (YYYY-MM-DD); default latest */
                date?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["FxRatesResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    data_health_api_v1_health_data_get: {
        parameters: {
            query?: {
                /** @description Index code, e.g. JCI. Default: all active indexes */
                index?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DataHealthResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_indexes_api_v1_indexes_get: {
        parameters: {
            query?: {
                /** @description Filter by active status */
                is_active?: boolean | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["IndexListResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_index_api_v1_indexes_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["IndexCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["IndexResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_index_api_v1_indexes__index_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                index_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["IndexResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_index_api_v1_indexes__index_id__delete: {
        parameters: {
            query?: {
                /** @description Permanently delete the index (also deletes all associated tickers) */
                hard_delete?: boolean;
            };
            header?: never;
            path: {
                index_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["IndexDeleteResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_index_api_v1_indexes__index_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                index_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["IndexUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["IndexResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_available_indicator_types_api_v1_indicators_available_types_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AvailableIndicatorTypesResponse"];
                };
            };
        };
    };
    get_indicators_api_v1_indicators__ticker_symbol__get: {
        parameters: {
            query?: {
                /** @description Filter by indicator type: sma, ema, macd, macd_sma, macd_ema, rsi, vwap */
                indicator_type?: string | null;
                /** @description Filter by window period (e.g., 14 for RSI, 20 for SMA) */
                window_period?: number | null;
                limit?: number;
            };
            header?: never;
            path: {
                ticker_symbol: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["IndicatorsResponse"] | components["schemas"]["NotFoundBody"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_latest_indicators_api_v1_indicators__ticker_symbol__latest_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                ticker_symbol: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["LatestIndicatorsResponse"] | components["schemas"]["NotFoundBody"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    journal_summary_api_v1_journal_summary_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["JournalSummaryResponse"];
                };
            };
        };
    };
    list_trades_api_v1_journal_trades_get: {
        parameters: {
            query?: {
                /** @description Filter by symbol */
                symbol?: string | null;
                /** @description open or closed */
                status?: ("open" | "closed") | null;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["JournalTradesListResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_trade_api_v1_journal_trades_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["JournalTradeCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["JournalTradeRow"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_trade_api_v1_journal_trades__trade_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                trade_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["JournalTradeRow"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_trade_api_v1_journal_trades__trade_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                trade_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_trade_api_v1_journal_trades__trade_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                trade_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["JournalTradeUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["JournalTradeRow"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    lab_audit_api_v1_lab_audit_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["LabAuditRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["LabAuditResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    lab_shadow_api_v1_lab_shadow_get: {
        parameters: {
            query?: {
                /** @description Grading horizon; default each detector's default */
                horizon?: number | null;
                index_code?: string | null;
                window_days?: number;
                min_trades?: number;
                max_positions?: number;
                /** @description End of the rolling window, ISO date (YYYY-MM-DD); default today */
                as_of?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ShadowLeaderboardResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_macro_series_api_v1_macro_series_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MacroSeriesListResponse"];
                };
            };
        };
    };
    get_macro_series_api_v1_macro_series__code__get: {
        parameters: {
            query?: {
                /** @description First date (YYYY-MM-DD), inclusive */
                start_date?: string | null;
                /** @description Last date (YYYY-MM-DD), inclusive */
                end_date?: string | null;
            };
            header?: never;
            path: {
                code: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MacroSeriesObservationsResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_market_regime_api_v1_market_regime_get: {
        parameters: {
            query?: {
                /** @description Index code: JCI, SP500 or NDX (404 until the index is onboarded) */
                index_code?: string;
                /** @description regime_version; default current */
                version?: string | null;
                /** @description First history date (inclusive). Default: 365 days before end, or before the latest stored day when end is not given */
                start?: string | null;
                /** @description Last history date (inclusive) */
                end?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MarketRegimeResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_price_history_api_v1_prices__symbol__get: {
        parameters: {
            query?: {
                /** @description Start date (YYYY-MM-DD) */
                start_date?: string | null;
                /** @description End date (YYYY-MM-DD) */
                end_date?: string | null;
            };
            header?: never;
            path: {
                symbol: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PriceHistoryResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_latest_price_api_v1_prices__symbol__latest_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                symbol: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["LatestPriceResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    stock_screener_api_v1_screener_get: {
        parameters: {
            query?: {
                /** @description Preset name: bullish_divergence */
                preset?: string | null;
                /** @description Minimum latest price */
                min_price?: number | null;
                /** @description Maximum latest price */
                max_price?: number | null;
                /** @description Minimum average volume */
                min_volume?: number | null;
                /** @description Filter by sector */
                sector?: string | null;
                /** @description Minimum P/E ratio */
                min_pe?: number | null;
                /** @description Maximum P/E ratio */
                max_pe?: number | null;
                /** @description Minimum market cap */
                min_market_cap?: number | null;
                /** @description Maximum market cap */
                max_market_cap?: number | null;
                limit?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ScreenerResponse"] | components["schemas"]["ScreenerPresetResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_divergence_screener_api_v1_screener_divergences_get: {
        parameters: {
            query?: {
                /** @description Return divergence signals within the last N days */
                days?: number;
                /** @description Include invalidated aggressive events for audit mode */
                include_invalidated?: boolean;
                /** @description Maximum number of rows returned */
                limit?: number;
                /** @description Number of bars to the left of a pivot that must be higher */
                pivot_left_window?: number;
                /** @description Minimum right bars for a pivot to be confirmed */
                confirmed_right_min?: number;
                /** @description Maximum right bars for a confirmed pivot */
                confirmed_right_max?: number;
                /** @description Minimum right bars for an aggressive pivot */
                aggressive_right_min?: number;
                /** @description Maximum right bars for an aggressive pivot */
                aggressive_right_max?: number;
                /** @description Minimum 20-day median daily traded value (close * volume) */
                min_traded_value?: number | null;
                /** @description Filter by exchange code, comma-separated for several (e.g. IDX,NASDAQ) */
                exchange?: string | null;
                /** @description Filter by asset class, comma-separated for several (e.g. equity,etf) */
                asset_class?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DivergenceScreenerResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    fundamentals_screener_api_v1_screener_fundamentals_get: {
        parameters: {
            query?: {
                /** @description Index code, e.g. JCI */
                index_code?: string | null;
                /** @description Sector, case-insensitive */
                sector?: string | null;
                /** @description Minimum P/E */
                min_pe?: number | null;
                /** @description Maximum P/E */
                max_pe?: number | null;
                /** @description Minimum P/BV */
                min_pbv?: number | null;
                /** @description Maximum P/BV */
                max_pbv?: number | null;
                /** @description Minimum dividend yield, percent */
                min_dividend_yield?: number | null;
                /** @description Maximum dividend yield, percent */
                max_dividend_yield?: number | null;
                /** @description Minimum ROE, percent */
                min_roe?: number | null;
                /** @description Maximum ROE, percent */
                max_roe?: number | null;
                /** @description Minimum market cap, quote currency */
                min_market_cap?: number | null;
                /** @description Maximum market cap, quote currency */
                max_market_cap?: number | null;
                /** @description Minimum 20-day median close * volume */
                min_traded_value?: number | null;
                /** @description true: only tickers with a pending signal; false: only without */
                has_active_signal?: boolean | null;
                /** @description Count only this detector's signals for has_active_signal and active_signals */
                signal_detector?: string | null;
                /** @description Filter by exchange code, comma-separated for several (e.g. IDX,NASDAQ) */
                exchange?: string | null;
                /** @description Filter by asset class, comma-separated for several (e.g. equity,etf) */
                asset_class?: string | null;
                /** @description Drop rows whose metrics are stale */
                exclude_stale?: boolean;
                /** @description Sort field; nulls always last */
                sort?: "symbol" | "pe_ratio" | "pbv" | "dividend_yield" | "roe" | "eps" | "market_cap" | "avg_traded_value_20d" | "as_of";
                order?: "asc" | "desc";
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["FundamentalsScreenerResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    fundamentals_coverage_api_v1_screener_fundamentals_coverage_get: {
        parameters: {
            query?: {
                /** @description Index code, e.g. JCI */
                index_code?: string | null;
                /** @description Filter by exchange code, comma-separated for several (e.g. IDX,NASDAQ) */
                exchange?: string | null;
                /** @description Filter by asset class, comma-separated for several (e.g. equity,etf) */
                asset_class?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["FundamentalsCoverageResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_triangle_screener_api_v1_screener_triangles_get: {
        parameters: {
            query?: {
                /** @description Return triangle signals within the last N days */
                days?: number;
                /** @description Maximum number of rows returned */
                limit?: number;
                /** @description Optional index code scope for screening universe */
                index_code?: string | null;
                /** @description State filter: all,potential,breakout */
                state?: string;
                /** @description Breakout direction filter: all,bullish,bearish */
                direction?: string;
                /** @description CSV filter: symmetrical,ascending,descending */
                triangle_types?: string;
                /** @description Minimum confidence score (0-100) */
                min_confidence?: number;
                /** @description Historical bars used for triangle detection */
                lookback_bars?: number;
                /** @description Pivot-left bars for local highs/lows */
                pivot_left_window?: number;
                /** @description Pivot-right bars for local highs/lows */
                pivot_right_window?: number;
                /** @description If true, uses a lower breakout buffer to increase breakout sensitivity */
                breakout_relaxed?: boolean;
                /** @description Minimum 20-day median daily traded value (close * volume) */
                min_traded_value?: number | null;
                /** @description Filter by exchange code, comma-separated for several (e.g. IDX,NASDAQ) */
                exchange?: string | null;
                /** @description Filter by asset class, comma-separated for several (e.g. equity,etf) */
                asset_class?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TriangleScreenerResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    compare_detector_versions_api_v1_signals_compare_get: {
        parameters: {
            query: {
                /** @description Registered detector ID (e.g. divergence) */
                detector_id: string;
                /** @description Baseline version; defaults to the detector's default version */
                version_a?: string | null;
                /** @description Candidate version; defaults to the newest version other than version_a */
                version_b?: string | null;
                /** @description Optional index scope (e.g. JCI); omit for ALL markets */
                index_code?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["VersionCompareResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_signal_confluence_api_v1_signals_confluence_get: {
        parameters: {
            query?: {
                /** @description Rank tickers by pending signals in this direction */
                direction?: "bullish" | "bearish";
                /** @description Optional index scope (e.g. JCI); omit for ALL markets */
                index_code?: string | null;
                /** @description Drop tickers whose 20-day median close x volume is below this */
                min_traded_value?: number | null;
                /** @description Include signals from experimental detectors and strategies */
                include_experimental?: boolean;
                /** @description Only return tickers with an actionable (20-bar edge + profitable) signal in the requested direction; bypasses the maturity filter (#351) */
                actionable_only?: boolean;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ConfluenceResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_signals_summary_api_v1_signals_summary_get: {
        parameters: {
            query: {
                /** @description Registered detector ID (e.g. divergence, triangle) */
                detector_id: string;
                /** @description Grading horizon in trading bars (5, 10, 20, 60) */
                horizon?: number;
                /** @description Optional index scope (e.g. JCI); omit for ALL markets */
                index_code?: string | null;
                sub_type?: string | null;
                grade?: string | null;
                direction?: string | null;
                confidence_tier?: string | null;
                volume_tier?: string | null;
                /** @description Optional generic bucket filters as CSV key=value pairs */
                bucket_filter?: string | null;
                /** @description Optional liquidity tier frozen at fire time: tercile of the 20-bar median traded value within the home exchange (#189) */
                liquidity_tier?: ("low" | "mid" | "high" | "unknown") | null;
                /** @description Optional market-cap tier frozen at fire time: tercile within the home exchange, 'unknown' when no market cap was observed by then (#189) */
                mcap_tier?: ("low" | "mid" | "high" | "unknown") | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SignalSummaryResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_similar_signals_api_v1_signals__event_id__similar_get: {
        parameters: {
            query?: {
                /** @description Grading horizon in trading bars (5, 10, 20, 60) */
                horizon?: number;
                /** @description Optional index scope (e.g. JCI); omit for ALL markets */
                index_code?: string | null;
                /** @description Maximum number of recent similar examples to return */
                limit?: number;
            };
            header?: never;
            path: {
                /** @description Persisted signal_events.id */
                event_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SimilarSignalsResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_platform_stats_api_v1_stats_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StatsResponse"];
                };
            };
        };
    };
    discover_tickers_api_v1_sync_discover__index_code__post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                index_code: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DiscoverResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
            /** @description Internal Server Error */
            500: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
        };
    };
    init_index_api_v1_sync_init_index_post: {
        parameters: {
            query: {
                /** @description Index code (e.g., JCI) */
                code: string;
                /** @description Index name */
                name: string;
                /** @description Yahoo Finance suffix (e.g., .JK for IDX) */
                yfinance_suffix?: string;
                /** @description Listing exchange of the members (#140); sets currency and timezone. */
                exchange?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InitIndexResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    migrate_macd_data_api_v1_sync_migrate_macd_post: {
        parameters: {
            query?: {
                /** @description Optional index code scope (e.g., JCI) */
                index_code?: string | null;
                /** @description Include inactive tickers */
                include_inactive?: boolean;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MigrateMacdResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_sync_progress_api_v1_sync_progress_get: {
        parameters: {
            query?: {
                /** @description Sync job ID (optional; latest active job if omitted) */
                sync_id?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SyncProgressResponse"] | components["schemas"]["SyncIdleResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    start_sync_api_v1_sync_start_post: {
        parameters: {
            query: {
                /** @description Index code to sync (e.g., JCI) */
                index_code: string;
                /** @description Start date YYYY-MM-DD */
                start_date?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SyncStartResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
            /** @description Internal Server Error */
            500: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
        };
    };
    get_sync_status_api_v1_sync_status__symbol__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                symbol: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SyncStatusResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    stop_sync_api_v1_sync_stop_post: {
        parameters: {
            query?: {
                /** @description Sync job ID (optional; latest active job if omitted) */
                sync_id?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SyncStopResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_tickers_api_v1_tickers__get: {
        parameters: {
            query?: {
                /** @description Search by symbol or name */
                search?: string | null;
                /** @description Filter by index code */
                index?: string | null;
                /** @description Filter by sector */
                sector?: string | null;
                /** @description Filter by exchange code, comma-separated for several (e.g. IDX,NASDAQ) */
                exchange?: string | null;
                /** @description Filter by asset class, comma-separated for several (e.g. equity,etf) */
                asset_class?: string | null;
                limit?: number;
                offset?: number;
                /** @description Alias for offset */
                skip?: number | null;
                /** @description Sort field: symbol or name */
                sort_by?: string;
                /** @description Sort order: asc or desc */
                sort_order?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TickerListResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_ticker_api_v1_tickers__symbol__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                symbol: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TickerDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_ticker_actions_api_v1_tickers__symbol__actions_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                symbol: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CorporateActionsResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_ticker_chart_api_v1_tickers__symbol__chart_get: {
        parameters: {
            query?: {
                /** @description Preset range: 1M, 3M, 6M, 1Y, 5Y, ALL */
                range?: string;
                /** @description Comma-separated MA periods */
                ma_periods?: string;
                /** @description MACD moving-average mode: sma or ema */
                macd_ma_type?: string;
            };
            header?: never;
            path: {
                symbol: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ChartResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_ticker_signal_history_api_v1_tickers__symbol__signals_history_get: {
        parameters: {
            query?: {
                /** @description CSV of detector IDs to include (default: all registered detectors) */
                detector_id?: string | null;
                /** @description View range start date (YYYY-MM-DD) */
                start_date?: string | null;
                /** @description View range end date (YYYY-MM-DD) */
                end_date?: string | null;
                /** @description Primary grading horizon in trading bars (5, 10, 20, 60) */
                horizon?: number;
                /** @description Include signals whose outcome at the requested horizon is still pending */
                include_pending?: boolean;
            };
            header?: never;
            path: {
                symbol: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TickerSignalHistoryResponse"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_watchlists_api_v1_watchlists_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["WatchlistsListResponse"];
                };
            };
        };
    };
    create_watchlist_api_v1_watchlists_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["WatchlistCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["WatchlistSummary"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_watchlist_api_v1_watchlists__watchlist_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                watchlist_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["WatchlistDetailResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_watchlist_api_v1_watchlists__watchlist_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                watchlist_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    rename_watchlist_api_v1_watchlists__watchlist_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                watchlist_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["WatchlistRename"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["WatchlistSummary"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    add_watchlist_item_api_v1_watchlists__watchlist_id__items_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                watchlist_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["WatchlistItemCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["WatchlistSummary"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    remove_watchlist_item_api_v1_watchlists__watchlist_id__items__symbol__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                symbol: string;
                watchlist_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    health_health_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HealthResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HealthResponse"];
                };
            };
        };
    };
}
