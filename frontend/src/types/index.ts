// API types for the StockHub backend.
//
// Response and request-body types are aliases of the generated ones (`api.gen.ts`, built from
// backend/openapi.json by `npm run types:gen`), so components keep their imports.
// Query-parameter types and the UI option lists are hand-written: they describe what the UI sends,
// not what the API returns.
//
// Notes on the generated shapes:
// - Chart rows: `ChartDataPoint['indicators']` has dynamic `ma_<period>` keys (the backend model is
//   `extra="allow"`), typed by the index signature `[key: string]: number | null`. Read them with a
//   `` `ma_${period}` `` key; `rsi_14`, `macd` and `macd_modes` are the fixed members.
// - `GET /indicators/{symbol}` and `/latest` answer HTTP 200 with either the data or `{ error }`
//   (`NotFoundBody`), so a 200 does not mean data. The UI does not call them; see `IndicatorsResult`.

import type { components, operations } from './api.gen';

type Schemas = components['schemas'];

// ============ Platform Statistics ============

export type IndexInfo = Schemas['StatsIndex'];
export type Stats = Schemas['StatsResponse'];

// ============ Index Selection ============

export type Index = Schemas['IndexResponse'];
export type IndexesResponse = Schemas['IndexListResponse'];
export type CreateIndexRequest = Schemas['IndexCreate'];
export type UpdateIndexRequest = Schemas['IndexUpdate'];
export type DeleteIndexResponse = Schemas['IndexDeleteResponse'];

// ============ Sync Operations ============

export type SyncStatus = Schemas['SyncProgressResponse']['status'];
export type SyncStartResponse = Schemas['SyncStartResponse'];
export type SyncStopResponse = Schemas['SyncStopResponse'];
export type SyncProgress = Schemas['SyncProgressResponse'];
export type SyncIdleStatus = { status: 'idle' };
export type SyncProgressResult = SyncProgress | SyncIdleStatus;

// ============ Ticker Discovery ============

export type TickerListItem = Schemas['TickerListItem'];
export type TickersResponse = Schemas['TickerListResponse'];

/** `GET /prices/{symbol}/latest`. */
export type LatestPriceResponse = Schemas['LatestPriceResponse'];

export interface TickersQueryParams {
  offset?: number;
  skip?: number;
  limit?: number;
  search?: string;
  index?: string;
  sector?: string;
  /** Exchange code such as `IDX` or `NASDAQ`; comma-separated for several. */
  exchange?: string;
  /** `equity`, `etf`, `index`, `fx`, `crypto`, `rate` or `commodity`; comma-separated for several. */
  asset_class?: string;
  sort_by?: 'symbol' | 'name';
  sort_order?: 'asc' | 'desc';
}

// ============ Ticker Details ============

export type KeyMetrics = Schemas['KeyMetrics'];
export type TickerDetails = Schemas['TickerDetail'];

// ============ Chart Data ============

export type ChartDataPoint = Schemas['ChartPoint'];
export type MACDMovingAverageType = Schemas['ChartResponse']['macd_ma_type'];
export type ChartDataResponse = Schemas['ChartResponse'];

export interface ChartQueryParams {
  range?: '1M' | '3M' | '6M' | '1Y' | '5Y' | 'ALL';
  ma_periods?: string; // Comma-separated, e.g., "10,15,20,50,100,200"
  macd_ma_type?: MACDMovingAverageType;
}

// ============ Indicators (not used by the UI yet) ============

export type NotFoundBody = Schemas['NotFoundBody'];
/** Indicator routes answer 200 with the data or `{ error }`; narrow with `'error' in result`. */
export type IndicatorsResult = Schemas['IndicatorsResponse'] | NotFoundBody;
export type LatestIndicatorsResult = Schemas['LatestIndicatorsResponse'] | NotFoundBody;

// ============ Screener ============

export interface ScreenerQueryParams {
  preset?: string;
  min_price?: number;
  max_price?: number;
  min_volume?: number;
  sector?: string;
  min_pe?: number;
  max_pe?: number;
  min_market_cap?: number;
  max_market_cap?: number;
  limit?: number; // 1-500, default 50
}

// Both modes return rows of the same shape (`ScreenerRow`); preset mode (preset=bullish_divergence)
// answers `{ preset, results }`, custom filters `{ total, results }`.
export type ScreenerPresetResult = Schemas['ScreenerRow'];
export type ScreenerPresetResponse = Schemas['ScreenerPresetResponse'];
export type ScreenerCustomResult = Schemas['ScreenerRow'];
export type ScreenerCustomResponse = Schemas['ScreenerResponse'];
export type ScreenerResponse = ScreenerPresetResponse | ScreenerCustomResponse;
export type ScreenerResult = ScreenerPresetResult;

// ============ Divergence Detection ============

// The schema types `invalidation_level` as a plain number; the UI also tolerates a missing level
// (`screenerLogic.normalizeDivergenceResults` maps it to null), so the alias widens it.
type WithNullableInvalidation<T extends { invalidation_level: number }> = Omit<T, 'invalidation_level'> & {
  invalidation_level: number | null;
};

export type DivergenceEvent = WithNullableInvalidation<Schemas['DivergenceEvent']>;
export type DivergenceType = DivergenceEvent['type'];
export type DivergenceGrade = DivergenceEvent['grade'];
export type DivergenceStrategyType = DivergenceEvent['strategy_type'];
export type DivergenceLineStyle = DivergenceEvent['line_style'];
export type DivergencePoint = Schemas['DivergencePoint'];
export type TickerDivergencesResponse = Schemas['TickerDivergencesResponse'];
export type DivergenceScreenerItem = WithNullableInvalidation<Schemas['DivergenceScreenerEvent']> & WithEdgeStatus;
export type DivergenceScreenerResponse = Schemas['DivergenceScreenerResponse'];

export interface DivergenceConfigParams {
  pivot_left_window?: number;
  confirmed_right_min?: number;
  confirmed_right_max?: number;
  aggressive_right_min?: number;
  aggressive_right_max?: number;
  include_invalidated?: boolean;
  min_traded_value?: number;
  /** Screener only (#148): exchange code, e.g. IDX or NASDAQ. */
  exchange?: string;
  /** Screener only (#148): equity, etf, index, fx, crypto, rate or commodity. */
  asset_class?: string;
  limit?: number;
}

// ============ Triangle Detection ============

export type TriangleEvent = Schemas['TriangleEvent'];
export type TriangleType = TriangleEvent['triangle_type'];
export type TriangleState = TriangleEvent['state'];
export type BreakoutDirection = NonNullable<TriangleEvent['breakout_direction']>;
export type TriangleConfidenceLevel = TriangleEvent['confidence_level'];
export type TriangleLine = Schemas['TriangleLine'];
export type TickerTrianglesResponse = Schemas['TickerTrianglesResponse'];
export type TriangleScreenerItem = Schemas['TriangleScreenerEvent'] & WithEdgeStatus;
export type TriangleScreenerResponse = Schemas['TriangleScreenerResponse'];

export interface TriangleConfigParams {
  lookback_bars?: number;
  pivot_left_window?: number;
  pivot_right_window?: number;
  breakout_relaxed?: boolean;
  include_potential?: boolean;
  include_breakouts?: boolean;
  triangle_types?: TriangleType[];
  direction?: 'all' | BreakoutDirection;
  state?: 'all' | TriangleState;
  min_confidence?: number;
  index_code?: string;
  min_traded_value?: number;
  /** Screener only (#148). */
  exchange?: string;
  /** Screener only (#148). */
  asset_class?: string;
  limit?: number;
}

// ============ Edge gate (#186, API contract v1.4.0, additive) ============

/**
 * Per detector-version / bucket verdict at the default horizon:
 * `edge` when the baseline-excess CI low > 0, `no_edge` when the CI high < 0, otherwise `unproven`
 * (including low-sample buckets). Optional until every backend serves it; absent means "unknown".
 */
export const EDGE_STATUSES = ['edge', 'no_edge', 'unproven'] as const;
export type EdgeStatus = (typeof EDGE_STATUSES)[number];

export interface WithEdgeStatus {
  edge_status?: EdgeStatus | null;
}

// ============ Per-market, per-direction calendar-block ratings (#351, #352, #353) ============

export const PROFIT_STATUSES = ['profitable', 'losing', 'unproven'] as const;
export type ProfitStatus = (typeof PROFIT_STATUSES)[number];

export type RatingBlockUnit = 'month' | 'quarter';

export type MarketRatingItem = Schemas['MarketRatingItemResponse'];

/** Common market-rating fields exposed alongside legacy `edge_status` on signals, rows, and stats. */
export interface SignalMarketRating {
  rating_market?: string | null;
  rating_market_label?: string | null;
  market_edge_status?: EdgeStatus | null;
  profit_status?: ProfitStatus | null;
  actionable?: boolean;
  info_only?: boolean;
  block_count?: number | null;
  block_unit?: RatingBlockUnit | null;
  net_ci_low?: number | null;
  net_ci_high?: number | null;
  /** Market-rating sample count (never fall back to legacy pooled `sample_count` or `n`). */
  market_sample_count?: number | null;
  market_avg_net_return_pct?: number | null;
  market_avg_excess_return_pct?: number | null;
  market_excess_ci_low?: number | null;
  market_excess_ci_high?: number | null;
  stock_avg_return_pct?: number | null;
  /** Legacy pooled/home-index edge_status (#186), kept untouched for #342 compatibility. */
  edge_status?: EdgeStatus | null;
}

// ============ Signal History & Detector Registry ============

export type DetectorMaturity = Schemas['DetectorRegistryItemResponse']['maturity'];
export type AuditStats = Schemas['AuditStatsResponse'] & WithEdgeStatus;
export type SimilarAuditStats = Schemas['SimilarAuditStatsResponse'];
export type StrategyTrackRecord = Schemas['StrategyTrackRecordResponse'];
export type DetectorStrategy = Schemas['DetectorStrategyResponse'] & WithEdgeStatus;
export type DetectorRegistryItem = Schemas['DetectorRegistryItemResponse'] & WithEdgeStatus;
export type DetectorsListResponse = Schemas['DetectorsListResponse'];
export type SignalOutcomeStatus = Schemas['SignalOutcomeResponse']['status'];
export type SignalOutcome = Schemas['SignalOutcomeResponse'];
export type SignalHistoryEvent = Schemas['SignalHistoryEventResponse'];
export type TickerSignalHistoryResponse = Schemas['TickerSignalHistoryResponse'];
export type SignalSummaryResponse = Schemas['SignalSummaryResponse'];
export type SimilarExample = Schemas['SimilarExampleResponse'];
export type SimilarSignalsResponse = Schemas['SimilarSignalsResponse'];

export interface TickerSignalHistoryParams {
  detector_id?: string | readonly string[];
  start_date?: string;
  end_date?: string;
  horizon?: 5 | 10 | 20 | 60;
  include_pending?: boolean;
}

// ============ Confluence (#151, #220) ============

export type ConfluenceResponse = Schemas['ConfluenceResponse'];
export type ConfluenceItem = Schemas['ConfluenceItemResponse'];
export type ConfluenceSignal = Schemas['ConfluenceSignalResponse'];
export type ConfluenceComponents = Schemas['ConfluenceComponentsResponse'];
export type ConfluenceComponentKey = keyof ConfluenceComponents;

export interface ConfluenceParams {
  direction?: 'bullish' | 'bearish';
  index_code?: string;
  min_traded_value?: number;
  include_experimental?: boolean;
  actionable_only?: boolean;
  limit?: number;
  offset?: number;
}

export interface SignalSummaryParams {
  detector_id: string;
  horizon?: 5 | 10 | 20 | 60;
  index_code?: string;
  sub_type?: string;
  grade?: string;
  direction?: string;
  confidence_tier?: string;
  volume_tier?: string;
  bucket_filter?: string;
}

export interface SimilarSignalsParams {
  horizon?: 5 | 10 | 20 | 60;
  index_code?: string;
  limit?: number;
}

// ============ Detector version compare (#188) ============

export type VersionCompareHorizon = Schemas['VersionCompareHorizon'];
export type VersionCompareResponse = Schemas['VersionCompareResponse'];

export interface VersionCompareParams {
  detector_id: string;
  version_a?: string;
  version_b?: string;
  index_code?: string;
}

// ============ Strategy lab (#153) ============

export type LabAuditRequest = Schemas['LabAuditRequest'];
export type LabAuditResponse = Schemas['LabAuditResponse'];
export type LabRule = Schemas['LabRule'];
export type LabRuleStats = Schemas['LabRuleStats'];
export type LabTradeStats = Schemas['LabTradeStats'];
export type LabTrade = Schemas['LabTrade'];
export type LabMonth = Schemas['LabMonth'];
export type LabEquityPoint = Schemas['LabEquityPoint'];
export type LabPortfolio = Schemas['LabPortfolio'];
export type LabBenchmark = Schemas['LabBenchmark'];
export type LabSplit = Schemas['LabSplit'];
export type LabAuditCore = Schemas['LabAuditCore'];
export type LabTier = NonNullable<LabAuditRequest['liquidity_tiers']>[number];

// ============ Live detector leaderboard (#154) ============

export type ShadowLeaderboardResponse = Schemas['ShadowLeaderboardResponse'];
export type ShadowDetectorRow = Schemas['ShadowDetectorRow'];
export type ShadowPaper = Schemas['ShadowPaper'];
export type ShadowEquityPoint = Schemas['ShadowEquityPoint'];
export type ShadowStatus = ShadowDetectorRow['status'];

export interface ShadowLeaderboardParams {
  index_code?: string;
  window_days?: number;
  horizon?: number;
  min_trades?: number;
  max_positions?: number;
  as_of?: string;
}

// ============ Watchlists (#190) ============

export type WatchlistSummary = Schemas['WatchlistSummary'];
export type WatchlistsListResponse = Schemas['WatchlistsListResponse'];
export type WatchlistDetail = Schemas['WatchlistDetailResponse'];
export type WatchlistItemRow = Schemas['WatchlistItemRow'];
export type WatchlistActiveSignal = Schemas['WatchlistActiveSignal'];
export type WatchlistTrackRecord = Schemas['WatchlistTrackRecord'];
export type WatchlistItemCreate = Schemas['WatchlistItemCreate'];

// ============ Trade journal (#191, API_CONTRACT §15) ============

export type JournalTrade = Schemas['JournalTradeRow'];
export type JournalLinkedSignal = Schemas['JournalLinkedSignal'];
export type JournalTradeCreate = Schemas['JournalTradeCreate'];
export type JournalTradeUpdate = Schemas['JournalTradeUpdate'];
export type JournalTradesResponse = Schemas['JournalTradesListResponse'];
export type JournalSummary = Schemas['JournalSummaryResponse'];
export type JournalDetectorSummary = Schemas['JournalDetectorSummary'];
export type JournalSide = JournalTrade['side'];
export type JournalStatus = JournalTrade['status'];

export interface JournalTradesParams {
  symbol?: string;
  status?: JournalStatus;
  limit?: number;
  offset?: number;
}

// ============ Time Range Options ============

export const TIME_RANGES = [
  { label: '1M', value: '1M' as const },
  { label: '3M', value: '3M' as const },
  { label: '6M', value: '6M' as const },
  { label: '1Y', value: '1Y' as const },
  { label: '5Y', value: '5Y' as const },
  { label: 'ALL', value: 'ALL' as const },
];

export type TimeRangeValue = (typeof TIME_RANGES)[number]['value'];

// ============ MA Period Options ============

export const MA_PERIOD_OPTIONS = [
  { label: 'MA 10', value: 10 },
  { label: 'MA 15', value: 15 },
  { label: 'MA 20', value: 20 },
  { label: 'MA 50', value: 50 },
  { label: 'MA 100', value: 100 },
  { label: 'MA 200', value: 200 },
];

// ============ Fundamentals screener (#194, API_CONTRACT §14) ============

export type FundamentalsRow = Schemas['FundamentalsRow'];
export type FundamentalsScreenerResponse = Schemas['FundamentalsScreenerResponse'];
export type FundamentalsCoverageResponse = Schemas['FundamentalsCoverageResponse'];

/** `GET /fx/rates` (#143): units of each quote currency for one unit of `base`. */
export type FxRatesResponse = Schemas['FxRatesResponse'];

// ============ Chart events and market regime (#149) ============

export type CorporateActionItem = Schemas['CorporateActionItem'];
export type CorporateActionsResponse = Schemas['CorporateActionsResponse'];
export type CalendarEventItem = Schemas['CalendarEventItem'];
export type CalendarEventKind = CalendarEventItem['kind'];
export type CalendarEventsResponse = Schemas['CalendarEventsResponse'];
/** Query of `GET /calendar/events` (#282). */
export interface CalendarEventsParams {
  symbol?: string;
  from?: string;
  to?: string;
  /** Comma-separated kinds; all when left out. */
  kinds?: string;
  as_of?: string;
  limit?: number;
}
export type MarketRegimeResponse = Schemas['MarketRegimeResponse'];
export type RegimeDay = Schemas['RegimeDayOut'];
export type RegimeState = NonNullable<RegimeDay['state']>;

export interface MarketRegimeParams {
  index_code?: string;
  start?: string;
  end?: string;
}
export type FundamentalsFieldCoverage = Schemas['FundamentalsFieldCoverage'];
export type FundamentalsScreenerParams = NonNullable<
  operations['fundamentals_screener_api_v1_screener_fundamentals_get']['parameters']['query']
>;
export type FundamentalsSort = NonNullable<FundamentalsScreenerParams['sort']>;

// ============ Data health (#193) ============

/** One scheduled job of the `jobs` check (#360). `state` is a plain string: an unknown one is shown as "unknown". */
export interface DataHealthJob {
  job: string;
  state: string;
  started_at?: string | null;
  ended_at?: string | null;
  last_ok_at?: string | null;
  missed?: boolean;
}
/** One check. `id` is a plain string: a newer backend may add checks, which the UI shows by id. */
export type DataHealthCheck = Omit<Schemas['DataHealthCheck'], 'jobs'> & { jobs?: DataHealthJob[] | null };
export type DataHealthResponse = Omit<Schemas['DataHealthResponse'], 'checks'> & { checks: DataHealthCheck[] };
export type DataHealthStatus = DataHealthResponse['status'];
