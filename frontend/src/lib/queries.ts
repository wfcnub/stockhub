import { keepPreviousData, queryOptions } from '@tanstack/react-query';
import {
  getChartData,
  getDetectors,
  getDivergenceScreener,
  getFundamentalsCoverage,
  getFxRates,
  getMarketRegime,
  getTickerActions,
  getCalendarEvents,
  getFundamentalsScreener,
  getIndexes,
  getLatestPrice,
  getJournalSummary,
  getJournalTrades,
  getConfluence,
  getSignalSummary,
  getSimilarSignals,
  getShadowLeaderboard,
  getVersionCompare,
  getStats,
  getDataHealth,
  getSyncProgress,
  getTicker,
  getTickerDivergences,
  getTickers,
  getTickerSignalHistory,
  getTickerTriangles,
  getTriangleScreener,
  getWatchlist,
  getWatchlists,
} from '@/lib/api';
import type { FundamentalsCoverageParams } from '@/lib/api';
import type {
  CalendarEventsParams,
  ChartQueryParams,
  MarketRegimeParams,
  DivergenceConfigParams,
  FundamentalsScreenerParams,
  JournalTradesParams,
  SignalSummaryParams,
  SimilarSignalsParams,
  ShadowLeaderboardParams,
  VersionCompareParams,
  TickerSignalHistoryParams,
  TickersQueryParams,
  TriangleConfigParams,
  ConfluenceParams,
} from '@/types';

/**
 * Query keys and options, one per endpoint. `signal` is passed to the HTTP client so superseded
 * requests (changed filters, unmount) are cancelled instead of racing.
 */

const SECOND = 1000;
const MINUTE = 60 * SECOND;

/** Screener and overlay detection run over market data on demand and are slow: cache them longer. */
const SLOW_STALE_TIME = 5 * MINUTE;

export const queryKeys = {
  stats: () => ['stats'] as const,
  // Prefix used to invalidate every index list after an index is added, edited or deleted.
  indexesAll: () => ['indexes'] as const,
  indexes: (activeOnly?: boolean) => ['indexes', { activeOnly: activeOnly ?? null }] as const,
  latestPrice: (symbol: string) => ['latest-price', symbol] as const,
  tickers: (params: TickersQueryParams) => ['tickers', params] as const,
  ticker: (symbol: string) => ['ticker', symbol] as const,
  chart: (symbol: string, params: ChartQueryParams) => ['chart', symbol, params] as const,
  tickerDivergences: (symbol: string, params: DivergenceConfigParams) =>
    ['ticker-divergences', symbol, params] as const,
  tickerTriangles: (symbol: string, params: TriangleConfigParams | undefined) =>
    ['ticker-triangles', symbol, params ?? null] as const,
  divergenceScreener: (days: number, params: DivergenceConfigParams) => ['screener-divergences', days, params] as const,
  triangleScreener: (days: number, params: TriangleConfigParams) => ['screener-triangles', days, params] as const,
  fundamentalsScreener: (params: FundamentalsScreenerParams) => ['screener-fundamentals', params] as const,
  fundamentalsCoverage: (params: FundamentalsCoverageParams) => ['screener-fundamentals-coverage', params] as const,
  syncProgress: (syncId?: string) => ['sync-progress', syncId ?? 'active'] as const,
  dataHealth: (index: string | null) => ['data-health', index ?? 'all'] as const,
  fxRates: () => ['fx-rates', 'USD'] as const,
  tickerActions: (symbol: string) => ['ticker-actions', symbol] as const,
  calendarEvents: (params: CalendarEventsParams) => ['calendar-events', params] as const,
  marketRegime: (params: MarketRegimeParams) => ['market-regime', params] as const,
  detectors: () => ['detectors'] as const,
  tickerSignalHistory: (symbol: string, params: TickerSignalHistoryParams) =>
    ['ticker-signal-history', symbol, params] as const,
  signalSummary: (params: SignalSummaryParams) => ['signal-summary', params] as const,
  confluence: (params: ConfluenceParams) => ['confluence', params] as const,
  versionCompare: (params: VersionCompareParams) => ['version-compare', params] as const,
  shadowLeaderboard: (params: ShadowLeaderboardParams) => ['shadow-leaderboard', params] as const,
  similarSignals: (eventId: number, params: SimilarSignalsParams) => ['similar-signals', eventId, params] as const,
  // Prefix used to invalidate the list and every detail after a watchlist write.
  watchlistsAll: () => ['watchlists'] as const,
  watchlists: () => ['watchlists', 'list'] as const,
  watchlist: (id: number) => ['watchlists', 'detail', id] as const,
  // Prefix used to invalidate the trade list and the summary after a journal write.
  journalAll: () => ['journal'] as const,
  journalTrades: (params: JournalTradesParams) => ['journal', 'trades', params] as const,
  journalSummary: () => ['journal', 'summary'] as const,
};

export const statsQuery = () =>
  queryOptions({
    queryKey: queryKeys.stats(),
    queryFn: ({ signal }) => getStats({ signal }),
    staleTime: MINUTE,
  });

export const indexesQuery = (activeOnly?: boolean) =>
  queryOptions({
    queryKey: queryKeys.indexes(activeOnly),
    queryFn: ({ signal }) => getIndexes(activeOnly, { signal }),
    staleTime: MINUTE,
  });

export const tickersQuery = (params: TickersQueryParams) =>
  queryOptions({
    queryKey: queryKeys.tickers(params),
    queryFn: ({ signal }) => getTickers(params, { signal }),
    staleTime: MINUTE,
  });

export const tickerQuery = (symbol: string) =>
  queryOptions({
    queryKey: queryKeys.ticker(symbol),
    queryFn: ({ signal }) => getTicker(symbol, { signal }),
    staleTime: 5 * MINUTE,
  });

export const latestPriceQuery = (symbol: string) =>
  queryOptions({
    queryKey: queryKeys.latestPrice(symbol),
    queryFn: ({ signal }) => getLatestPrice(symbol, { signal }),
    staleTime: 5 * MINUTE,
  });

export const chartQuery = (symbol: string, params: ChartQueryParams) =>
  queryOptions({
    queryKey: queryKeys.chart(symbol, params),
    queryFn: ({ signal }) => getChartData(symbol, params, { signal }),
    staleTime: 5 * MINUTE,
  });

export const tickerDivergencesQuery = (symbol: string, params: DivergenceConfigParams) =>
  queryOptions({
    queryKey: queryKeys.tickerDivergences(symbol, params),
    queryFn: ({ signal }) => getTickerDivergences(symbol, params, { signal }),
    staleTime: SLOW_STALE_TIME,
  });

export const tickerTrianglesQuery = (symbol: string, params: TriangleConfigParams | undefined) =>
  queryOptions({
    queryKey: queryKeys.tickerTriangles(symbol, params),
    queryFn: ({ signal }) => getTickerTriangles(symbol, params, { signal }),
    staleTime: SLOW_STALE_TIME,
  });

export const divergenceScreenerQuery = (days: number, params: DivergenceConfigParams) =>
  queryOptions({
    queryKey: queryKeys.divergenceScreener(days, params),
    queryFn: ({ signal }) => getDivergenceScreener(days, params, { signal }),
    staleTime: SLOW_STALE_TIME,
  });

export const triangleScreenerQuery = (days: number, params: TriangleConfigParams) =>
  queryOptions({
    queryKey: queryKeys.triangleScreener(days, params),
    queryFn: ({ signal }) => getTriangleScreener(days, params, { signal }),
    staleTime: SLOW_STALE_TIME,
  });

export const fundamentalsScreenerQuery = (params: FundamentalsScreenerParams) =>
  queryOptions({
    queryKey: queryKeys.fundamentalsScreener(params),
    queryFn: ({ signal }) => getFundamentalsScreener(params, { signal }),
    staleTime: SLOW_STALE_TIME,
    // Keep the current page on screen while the next page or sort loads.
    placeholderData: keepPreviousData,
  });

export const fundamentalsCoverageQuery = (params: FundamentalsCoverageParams) =>
  queryOptions({
    queryKey: queryKeys.fundamentalsCoverage(params),
    queryFn: ({ signal }) => getFundamentalsCoverage(params, { signal }),
    staleTime: SLOW_STALE_TIME,
  });

/** Daily closes change once a day; the USD-based table converts between any two currencies. */
export const fxRatesQuery = () =>
  queryOptions({
    queryKey: queryKeys.fxRates(),
    queryFn: ({ signal }) => getFxRates({}, { signal }),
    staleTime: SLOW_STALE_TIME,
  });

/** Dividends and splits change a few times a year. */
export const tickerActionsQuery = (symbol: string) =>
  queryOptions({
    queryKey: queryKeys.tickerActions(symbol),
    queryFn: ({ signal }) => getTickerActions(symbol, { signal }),
    staleTime: SLOW_STALE_TIME,
  });

/** Earnings and central-bank dates for chart markers (#283); display only, so a failure is not retried. */
export const calendarEventsQuery = (params: CalendarEventsParams) =>
  queryOptions({
    queryKey: queryKeys.calendarEvents(params),
    queryFn: ({ signal }) => getCalendarEvents(params, { signal }),
    staleTime: SLOW_STALE_TIME,
    retry: false,
  });

/** One row per trading day; a 404 (index not onboarded) is final, so no retry. */
export const marketRegimeQuery = (params: MarketRegimeParams) =>
  queryOptions({
    queryKey: queryKeys.marketRegime(params),
    queryFn: ({ signal }) => getMarketRegime(params, { signal }),
    staleTime: SLOW_STALE_TIME,
    retry: false,
  });

/** Progress is live data: never treat it as fresh. */
/** Data checks are computed on request; a minute is fresh enough, and a sync invalidates nothing here. */
export const dataHealthQuery = (index: string | null) =>
  queryOptions({
    queryKey: queryKeys.dataHealth(index),
    queryFn: ({ signal }) => getDataHealth(index, { signal }),
    staleTime: MINUTE,
    retry: false,
  });

export const syncProgressQuery = (syncId?: string) =>
  queryOptions({
    queryKey: queryKeys.syncProgress(syncId),
    queryFn: ({ signal }) => getSyncProgress(syncId, { signal }),
    staleTime: 0,
  });

export const detectorsQuery = () =>
  queryOptions({
    queryKey: queryKeys.detectors(),
    queryFn: ({ signal }) => getDetectors({ signal }),
    staleTime: 10 * MINUTE,
  });

export const tickerSignalHistoryQuery = (symbol: string, params: TickerSignalHistoryParams) =>
  queryOptions({
    queryKey: queryKeys.tickerSignalHistory(symbol, params),
    queryFn: ({ signal }) => getTickerSignalHistory(symbol, params, { signal }),
    staleTime: SLOW_STALE_TIME,
  });

export const signalSummaryQuery = (params: SignalSummaryParams) =>
  queryOptions({
    queryKey: queryKeys.signalSummary(params),
    queryFn: ({ signal }) => getSignalSummary(params, { signal }),
    staleTime: SLOW_STALE_TIME,
  });

export const confluenceQuery = (params: ConfluenceParams) =>
  queryOptions({
    queryKey: queryKeys.confluence(params),
    queryFn: ({ signal }) => getConfluence(params, { signal }),
    staleTime: SLOW_STALE_TIME,
  });

export const versionCompareQuery = (params: VersionCompareParams) =>
  queryOptions({
    queryKey: queryKeys.versionCompare(params),
    queryFn: ({ signal }) => getVersionCompare(params, { signal }),
    staleTime: SLOW_STALE_TIME,
    // 400/404 mean "pick other versions", not a transient failure.
    retry: false,
  });

export const shadowLeaderboardQuery = (params: ShadowLeaderboardParams = {}) =>
  queryOptions({
    queryKey: queryKeys.shadowLeaderboard(params),
    queryFn: ({ signal }) => getShadowLeaderboard(params, { signal }),
    staleTime: SLOW_STALE_TIME,
    // 400/404 mean "pick another scope", not a transient failure.
    retry: false,
  });

export const similarSignalsQuery = (eventId: number, params: SimilarSignalsParams = {}) =>
  queryOptions({
    queryKey: queryKeys.similarSignals(eventId, params),
    queryFn: ({ signal }) => getSimilarSignals(eventId, params, { signal }),
    staleTime: SLOW_STALE_TIME,
  });

export const watchlistsQuery = () =>
  queryOptions({
    queryKey: queryKeys.watchlists(),
    queryFn: ({ signal }) => getWatchlists({ signal }),
    staleTime: MINUTE,
  });

export const watchlistQuery = (id: number) =>
  queryOptions({
    queryKey: queryKeys.watchlist(id),
    queryFn: ({ signal }) => getWatchlist(id, { signal }),
    staleTime: MINUTE,
  });

export const journalTradesQuery = (params: JournalTradesParams) =>
  queryOptions({
    queryKey: queryKeys.journalTrades(params),
    queryFn: ({ signal }) => getJournalTrades(params, { signal }),
    staleTime: MINUTE,
  });

export const journalSummaryQuery = () =>
  queryOptions({
    queryKey: queryKeys.journalSummary(),
    queryFn: ({ signal }) => getJournalSummary({ signal }),
    staleTime: MINUTE,
  });
