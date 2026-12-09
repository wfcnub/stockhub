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
        /** AvailableIndicatorTypesResponse */
        AvailableIndicatorTypesResponse: {
            /** Indicator Types */
            indicator_types: components["schemas"]["IndicatorTypeInfo"][];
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
            /** Name */
            name: string | null;
            p1: components["schemas"]["DivergencePoint"];
            p2: components["schemas"]["DivergencePoint"];
            /** Signal Timestamp */
            signal_timestamp: number;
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
            /** Code */
            code: string;
            /** Name */
            name: string;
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
            /** Code */
            code: string;
            /** Created At */
            created_at: string | null;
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
            /** Yfinance Suffix */
            yfinance_suffix: string;
        };
        /** IndexUpdate */
        IndexUpdate: {
            /** Code */
            code?: string | null;
            /** Is Active */
            is_active?: boolean | null;
            /** Name */
            name?: string | null;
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
        /** RootResponse */
        RootResponse: {
            /** Message */
            message: string;
            /** Version */
            version: string;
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
            /** Index */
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
            /** Index */
            index: string | null;
            /** Industry */
            industry: string | null;
            /** Name */
            name: string | null;
            /** Sector */
            sector: string | null;
            /** Symbol */
            symbol: string;
        };
        /** TickerListResponse */
        TickerListResponse: {
            /** Data */
            data: components["schemas"]["TickerListItem"][];
            /** Total */
            total: number;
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
            /** Name */
            name: string | null;
            /** Signal Timestamp */
            signal_timestamp: number;
            /**
             * State
             * @enum {string}
             */
            state: "potential" | "breakout";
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
