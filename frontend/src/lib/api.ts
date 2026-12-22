import axios, { AxiosError } from 'axios';
import type {
  ShadowLeaderboardParams,
  ShadowLeaderboardResponse,
  CorporateActionsResponse,
  CalendarEventsParams,
  CalendarEventsResponse,
  MarketRegimeParams,
  MarketRegimeResponse,
  LabAuditRequest,
  LabAuditResponse,
  VersionCompareParams,
  VersionCompareResponse,
  ChartDataResponse,
  DataHealthResponse,
  ChartQueryParams,
  CreateIndexRequest,
  DeleteIndexResponse,
  DetectorsListResponse,
  DivergenceConfigParams,
  DivergenceScreenerResponse,
  FundamentalsCoverageResponse,
  FxRatesResponse,
  FundamentalsScreenerParams,
  FundamentalsScreenerResponse,
  Index,
  IndexesResponse,
  JournalSummary,
  JournalTrade,
  JournalTradeCreate,
  JournalTradesParams,
  JournalTradesResponse,
  JournalTradeUpdate,
  ScreenerQueryParams,
  ScreenerResponse,
  SignalSummaryParams,
  SignalSummaryResponse,
  SimilarSignalsParams,
  SimilarSignalsResponse,
  Stats,
  SyncProgressResult,
  SyncStartResponse,
  SyncStopResponse,
  LatestPriceResponse,
  TickerDetails,
  TickerDivergencesResponse,
  TickerSignalHistoryParams,
  TickerSignalHistoryResponse,
  TickersQueryParams,
  TickersResponse,
  TickerTrianglesResponse,
  TriangleConfigParams,
  TriangleScreenerResponse,
  UpdateIndexRequest,
  WatchlistDetail,
  WatchlistItemCreate,
  WatchlistSummary,
  WatchlistsListResponse,
  ConfluenceParams,
  ConfluenceResponse,
} from '@/types';

// Re-exported because pages import it from '@/lib/api'.
export type { DivergenceConfigParams };

// API contract: all public routes live under /api/v1 (see API_CONTRACT.md, "Environment Variable").
const DEFAULT_API_URL = 'http://localhost:8000/api/v1';

export const API_BASE_URL = (process.env.NEXT_PUBLIC_API_URL || DEFAULT_API_URL).replace(/\/+$/, '');

/** True when the browser talks to this app's own origin (the /api proxy) instead of the backend directly. */
const USES_SAME_ORIGIN_PROXY = API_BASE_URL.startsWith('/');

/**
 * Whether write endpoints (sync start/stop, index create/update/delete) can be used from the UI.
 *
 * The /api proxy forwards GET and HEAD (plus watchlist and journal writes) until the backend has an admin token, so by default
 * writes are disabled when the client uses the same-origin proxy and enabled when it talks to the
 * backend directly (local dev). Override with NEXT_PUBLIC_ADMIN_ACTIONS=enabled|disabled.
 */
export const ADMIN_ACTIONS_ENABLED =
  process.env.NEXT_PUBLIC_ADMIN_ACTIONS === 'enabled'
    ? true
    : process.env.NEXT_PUBLIC_ADMIN_ACTIONS === 'disabled'
      ? false
      : !USES_SAME_ORIGIN_PROXY;

export const ADMIN_ACTIONS_DISABLED_MESSAGE =
  'Admin actions are disabled: this deployment is read-only until the admin token is configured.';

/**
 * Whether watchlist writes (create, rename, delete, add and remove tickers) are offered. Watchlists are
 * user data, not admin actions, so they are on by default; the same-origin proxy must forward their
 * write methods (see apiProxy.ts). Set NEXT_PUBLIC_WATCHLIST_WRITES=disabled to make them read-only.
 */
export const WATCHLIST_WRITES_ENABLED = process.env.NEXT_PUBLIC_WATCHLIST_WRITES !== 'disabled';

export const WATCHLIST_WRITES_DISABLED_MESSAGE = 'Watchlists are read-only on this deployment.';

/**
 * Whether trade-journal writes (log, edit, close, delete) are offered. The journal is the user's own
 * bookkeeping, not an admin action, so it is on by default; the /api proxy forwards its write
 * methods (API_CONTRACT, proxy rules). Set NEXT_PUBLIC_JOURNAL_WRITES=disabled to make it read-only.
 */
export const JOURNAL_WRITES_ENABLED = process.env.NEXT_PUBLIC_JOURNAL_WRITES !== 'disabled';

export const JOURNAL_WRITES_DISABLED_MESSAGE = 'The trade journal is read-only on this deployment.';

export const SESSION_EXPIRED_MESSAGE =
  'Could not reach StockHub. If your session expired, reload the page to sign in again.';

const client = axios.create({
  baseURL: API_BASE_URL,
  headers: { 'Content-Type': 'application/json' },
});

// ============ Errors ============

/**
 * Error thrown for every failed request.
 *
 * `message` is human readable and always ends with `(HTTP <status>)` when the server answered, so
 * callers that only inspect `error.message` (e.g. `message.includes('404')`) keep working.
 * Contract error bodies are `{ "detail": string | ValidationIssue[] }`.
 */
export class ApiError extends Error {
  readonly status: number | null;
  /** `session` = the request most likely hit an Access login redirect (reload to sign in again). */
  readonly kind: 'session' | 'admin-disabled' | null;

  constructor(message: string, status: number | null, kind: 'session' | 'admin-disabled' | null = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.kind = kind;
  }
}

export function isSessionError(error: unknown): boolean {
  return error instanceof ApiError && error.kind === 'session';
}

function assertAdminActionsEnabled(): void {
  if (!ADMIN_ACTIONS_ENABLED) {
    throw new ApiError(ADMIN_ACTIONS_DISABLED_MESSAGE, 405, 'admin-disabled');
  }
}

/**
 * Behind Cloudflare Access an expired session answers API calls with a redirect to the login host.
 * The browser blocks that cross-origin redirect (no response, network error), or a login page
 * (text/html) comes back instead of JSON.
 */
function looksLikeAccessLogin(status: number | null, contentType: unknown): boolean {
  if (status === null) {
    return USES_SAME_ORIGIN_PROXY;
  }
  return typeof contentType === 'string' && contentType.includes('text/html') && [200, 401, 403].includes(status);
}

function formatDetail(detail: unknown): string | null {
  if (typeof detail === 'string' && detail.trim()) {
    return detail;
  }

  if (Array.isArray(detail)) {
    const messages = detail
      .map((issue) => {
        if (issue && typeof issue === 'object' && 'msg' in issue) {
          const { msg, loc } = issue as { msg?: unknown; loc?: unknown };
          const field = Array.isArray(loc) ? loc.filter((part) => part !== 'query' && part !== 'body').join('.') : '';
          return typeof msg === 'string' ? (field ? `${field}: ${msg}` : msg) : null;
        }
        return null;
      })
      .filter((message): message is string => Boolean(message));

    return messages.length > 0 ? messages.join('; ') : null;
  }

  return null;
}

function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) {
    return error;
  }

  if (axios.isAxiosError(error)) {
    const axiosError = error as AxiosError<{ detail?: unknown; error?: unknown }>;
    const status = axiosError.response?.status ?? null;

    if (looksLikeAccessLogin(status, axiosError.response?.headers?.['content-type'])) {
      return new ApiError(SESSION_EXPIRED_MESSAGE, status, 'session');
    }

    if (status === null) {
      return new ApiError(`Cannot reach the StockHub API at ${API_BASE_URL}`, null);
    }

    const body = axiosError.response?.data;
    // Contract notes a legacy `{ "error": ... }` shape on indicator endpoints.
    const detail = formatDetail(body?.detail) ?? (typeof body?.error === 'string' ? body.error : null);
    return new ApiError(`${detail ?? 'Request failed'} (HTTP ${status})`, status);
  }

  return new ApiError(error instanceof Error ? error.message : 'Unexpected error', null);
}

async function request<T>(promise: Promise<{ data: T }>): Promise<T> {
  try {
    const response = await promise;
    return response.data;
  } catch (error) {
    throw toApiError(error);
  }
}

/** Read calls accept an AbortSignal so TanStack Query can cancel requests that are no longer needed. */
export interface RequestOptions {
  signal?: AbortSignal;
}

function withSignal<C extends object>(
  config: C | undefined,
  options: RequestOptions,
): (C & RequestOptions) | undefined {
  return options.signal ? ({ ...config, signal: options.signal } as C & RequestOptions) : config;
}

function csv(values: readonly string[] | undefined): string | undefined {
  return values && values.length > 0 ? values.join(',') : undefined;
}

// ============ Stats ============

export function getStats(options: RequestOptions = {}): Promise<Stats> {
  return request(client.get<Stats>('/stats', withSignal(undefined, options)));
}

// ============ Indexes ============

/** `GET /indexes`. Pass `true` to list only active indexes. Returns the unwrapped `data` array. */
export async function getIndexes(isActive?: boolean, options: RequestOptions = {}): Promise<Index[]> {
  const response = await request<IndexesResponse>(
    client.get<IndexesResponse>(
      '/indexes',
      withSignal({ params: isActive === undefined ? undefined : { is_active: isActive } }, options),
    ),
  );
  return response.data;
}

export async function addIndex(payload: CreateIndexRequest): Promise<Index> {
  assertAdminActionsEnabled();
  return request(client.post<Index>('/indexes', payload));
}

export async function updateIndex(id: number, payload: UpdateIndexRequest): Promise<Index> {
  assertAdminActionsEnabled();
  return request(client.patch<Index>(`/indexes/${id}`, payload));
}

/** `DELETE /indexes/{id}`. Soft delete by default; `hardDelete` permanently removes the index and its tickers. */
export async function deleteIndex(id: number, hardDelete = false): Promise<DeleteIndexResponse> {
  assertAdminActionsEnabled();
  return request(client.delete<DeleteIndexResponse>(`/indexes/${id}`, { params: { hard_delete: hardDelete } }));
}

// ============ Sync ============

export async function startSync(indexCode: string, startDate?: string): Promise<SyncStartResponse> {
  assertAdminActionsEnabled();
  return request(
    client.post<SyncStartResponse>('/sync/start', null, {
      params: { index_code: indexCode, start_date: startDate },
    }),
  );
}

/** Without `syncId` the server returns the latest active job, or `{ status: 'idle' }` when none is running. */
export function getSyncProgress(syncId?: string, options: RequestOptions = {}): Promise<SyncProgressResult> {
  return request(
    client.get<SyncProgressResult>('/sync/progress', withSignal({ params: { sync_id: syncId } }, options)),
  );
}

/** `GET /health/data` (#193): read-only post-sync data checks, for all active indexes or one `index`. */
export function getDataHealth(index?: string | null, options: RequestOptions = {}): Promise<DataHealthResponse> {
  return request(
    client.get<DataHealthResponse>('/health/data', withSignal({ params: index ? { index } : undefined }, options)),
  );
}

export async function stopSync(syncId?: string): Promise<SyncStopResponse> {
  assertAdminActionsEnabled();
  return request(client.post<SyncStopResponse>('/sync/stop', null, { params: { sync_id: syncId } }));
}

// ============ Tickers ============

export function getTickers(params: TickersQueryParams = {}, options: RequestOptions = {}): Promise<TickersResponse> {
  return request(client.get<TickersResponse>('/tickers', withSignal({ params }, options)));
}

export function getTicker(symbol: string, options: RequestOptions = {}): Promise<TickerDetails> {
  return request(client.get<TickerDetails>(`/tickers/${encodeURIComponent(symbol)}`, withSignal(undefined, options)));
}

/** `GET /prices/{symbol}/latest`: the last stored daily bar. */
export function getLatestPrice(symbol: string, options: RequestOptions = {}): Promise<LatestPriceResponse> {
  return request(
    client.get<LatestPriceResponse>(`/prices/${encodeURIComponent(symbol)}/latest`, withSignal(undefined, options)),
  );
}

export function getChartData(
  symbol: string,
  params: ChartQueryParams = {},
  options: RequestOptions = {},
): Promise<ChartDataResponse> {
  return request(
    client.get<ChartDataResponse>(`/tickers/${encodeURIComponent(symbol)}/chart`, withSignal({ params }, options)),
  );
}

// ============ Screener ============

/** Generic screener: preset mode returns `{ preset, results }`, custom filters return `{ total, results }`. */
export function getScreener(params: ScreenerQueryParams = {}, options: RequestOptions = {}): Promise<ScreenerResponse> {
  return request(client.get<ScreenerResponse>('/screener', withSignal({ params }, options)));
}

// ============ Divergences ============

export function getTickerDivergences(
  symbol: string,
  params: DivergenceConfigParams = {},
  options: RequestOptions = {},
): Promise<TickerDivergencesResponse> {
  // `limit`, `min_traded_value` and the market filters only exist on the screener endpoint.
  const {
    limit: _limit,
    min_traded_value: _minTradedValue,
    exchange: _exchange,
    asset_class: _assetClass,
    ...chartParams
  } = params;
  return request(
    client.get<TickerDivergencesResponse>(
      `/charts/${encodeURIComponent(symbol)}/divergences`,
      withSignal({ params: chartParams }, options),
    ),
  );
}

/** `days` is the lookback window (contract: 1-30, default 7). */
export function getDivergenceScreener(
  days = 7,
  params: DivergenceConfigParams = {},
  options: RequestOptions = {},
): Promise<DivergenceScreenerResponse> {
  return request(
    client.get<DivergenceScreenerResponse>(
      '/screener/divergences',
      withSignal({ params: { days, ...params } }, options),
    ),
  );
}

// ============ Triangles ============

export async function getTickerTriangles(
  symbol: string,
  params: TriangleConfigParams = {},
  options: RequestOptions = {},
): Promise<TickerTrianglesResponse> {
  // The ticker endpoint has no `state`, `index_code`, `min_traded_value` or `limit` params (those are screener-only);
  // `state` is applied client-side so the ticker page keeps its existing filter behaviour.
  const {
    state,
    index_code: _indexCode,
    min_traded_value: _minTradedValue,
    exchange: _exchange,
    asset_class: _assetClass,
    limit: _limit,
    triangle_types,
    ...chartParams
  } = params;

  const response = await request(
    client.get<TickerTrianglesResponse>(
      `/charts/${encodeURIComponent(symbol)}/triangles`,
      withSignal({ params: { ...chartParams, triangle_types: csv(triangle_types) } }, options),
    ),
  );

  if (!state || state === 'all') {
    return response;
  }

  return { ...response, events: response.events.filter((event) => event.state === state) };
}

/** `days` is the lookback window (contract: 1-30, default 7). */
export function getTriangleScreener(
  days = 7,
  params: TriangleConfigParams = {},
  options: RequestOptions = {},
): Promise<TriangleScreenerResponse> {
  const { triangle_types, ...rest } = params;
  return request(
    client.get<TriangleScreenerResponse>(
      '/screener/triangles',
      withSignal({ params: { days, ...rest, triangle_types: csv(triangle_types) } }, options),
    ),
  );
}

// ============ Fundamentals screener (#194) ============

/** `GET /screener/fundamentals`: latest fundamentals per active ticker; the server filters, sorts and pages. */
export function getFundamentalsScreener(
  params: FundamentalsScreenerParams = {},
  options: RequestOptions = {},
): Promise<FundamentalsScreenerResponse> {
  return request(client.get<FundamentalsScreenerResponse>('/screener/fundamentals', withSignal({ params }, options)));
}

/** Filters `GET /screener/fundamentals/coverage` takes: an index and the market filters (#148). */
export interface FundamentalsCoverageParams {
  index_code?: string;
  exchange?: string;
  asset_class?: string;
}

/** `GET /screener/fundamentals/coverage`: how many active tickers have each field. */
export function getFundamentalsCoverage(
  params: FundamentalsCoverageParams = {},
  options: RequestOptions = {},
): Promise<FundamentalsCoverageResponse> {
  return request(
    client.get<FundamentalsCoverageResponse>('/screener/fundamentals/coverage', withSignal({ params }, options)),
  );
}

/** `GET /fx/rates` (#143): the newest daily cross rates; base USD and every other currency by default. */
export function getFxRates(
  params: { base?: string; quotes?: string; date?: string } = {},
  options: RequestOptions = {},
): Promise<FxRatesResponse> {
  return request(client.get<FxRatesResponse>('/fx/rates', withSignal({ params }, options)));
}

export function getTickerActions(symbol: string, options: RequestOptions = {}): Promise<CorporateActionsResponse> {
  return request(
    client.get<CorporateActionsResponse>(
      `/tickers/${encodeURIComponent(symbol)}/actions`,
      withSignal(undefined, options),
    ),
  );
}

/** `GET /calendar/events` (#282): earnings dates of a ticker and FOMC, BoJ and BI meeting dates. */
export function getCalendarEvents(
  params: CalendarEventsParams = {},
  options: RequestOptions = {},
): Promise<CalendarEventsResponse> {
  return request(client.get<CalendarEventsResponse>('/calendar/events', withSignal({ params }, options)));
}

export function getMarketRegime(
  params: MarketRegimeParams = {},
  options: RequestOptions = {},
): Promise<MarketRegimeResponse> {
  return request(client.get<MarketRegimeResponse>('/market/regime', withSignal({ params }, options)));
}

// ============ Signal History & Detector Registry ============

export function getDetectors(options: RequestOptions = {}): Promise<DetectorsListResponse> {
  return request(client.get<DetectorsListResponse>('/detectors', withSignal(undefined, options)));
}

export function getTickerSignalHistory(
  symbol: string,
  params: TickerSignalHistoryParams = {},
  options: RequestOptions = {},
): Promise<TickerSignalHistoryResponse> {
  const { detector_id, ...rest } = params;
  const detectorCsv = Array.isArray(detector_id) ? csv(detector_id) : detector_id || undefined;
  return request(
    client.get<TickerSignalHistoryResponse>(
      `/tickers/${encodeURIComponent(symbol)}/signals/history`,
      withSignal({ params: { ...rest, detector_id: detectorCsv } }, options),
    ),
  );
}

export function getSignalSummary(
  params: SignalSummaryParams,
  options: RequestOptions = {},
): Promise<SignalSummaryResponse> {
  return request(client.get<SignalSummaryResponse>('/signals/summary', withSignal({ params }, options)));
}

export function getConfluence(params: ConfluenceParams, options: RequestOptions = {}): Promise<ConfluenceResponse> {
  return request(client.get<ConfluenceResponse>('/signals/confluence', withSignal({ params }, options)));
}

/** `GET /signals/compare`: per-horizon stats of two versions of one detector (#188). */
export function getVersionCompare(
  params: VersionCompareParams,
  options: RequestOptions = {},
): Promise<VersionCompareResponse> {
  return request(client.get<VersionCompareResponse>('/signals/compare', withSignal({ params }, options)));
}

/**
 * `POST /lab/audit`: historical audit of a strategy built from stored, graded signals (#153). Read-only on
 * the backend; POST only because the strategy is a JSON body. The same-origin proxy forwards it.
 */
export function runLabAudit(body: LabAuditRequest, options: RequestOptions = {}): Promise<LabAuditResponse> {
  return request(client.post<LabAuditResponse>('/lab/audit', body, withSignal(undefined, options)));
}

/** `GET /lab/shadow`: live detector leaderboard with a shadow paper portfolio per detector (#154). */
export function getShadowLeaderboard(
  params: ShadowLeaderboardParams = {},
  options: RequestOptions = {},
): Promise<ShadowLeaderboardResponse> {
  return request(client.get<ShadowLeaderboardResponse>('/lab/shadow', withSignal({ params }, options)));
}

export function getSimilarSignals(
  eventId: number,
  params: SimilarSignalsParams = {},
  options: RequestOptions = {},
): Promise<SimilarSignalsResponse> {
  return request(client.get<SimilarSignalsResponse>(`/signals/${eventId}/similar`, withSignal({ params }, options)));
}

// ============ Watchlists (#190) ============

function assertWatchlistWritesEnabled(): void {
  if (!WATCHLIST_WRITES_ENABLED) {
    throw new ApiError(WATCHLIST_WRITES_DISABLED_MESSAGE, 405, 'admin-disabled');
  }
}

/** `GET /watchlists`: summaries ordered by creation. */
export async function getWatchlists(options: RequestOptions = {}): Promise<WatchlistSummary[]> {
  const response = await request(client.get<WatchlistsListResponse>('/watchlists', withSignal(undefined, options)));
  return response.watchlists;
}

export function getWatchlist(id: number, options: RequestOptions = {}): Promise<WatchlistDetail> {
  return request(client.get<WatchlistDetail>(`/watchlists/${id}`, withSignal(undefined, options)));
}

export function createWatchlist(name: string): Promise<WatchlistSummary> {
  assertWatchlistWritesEnabled();
  return request(client.post<WatchlistSummary>('/watchlists', { name }));
}

export function renameWatchlist(id: number, name: string): Promise<WatchlistSummary> {
  assertWatchlistWritesEnabled();
  return request(client.patch<WatchlistSummary>(`/watchlists/${id}`, { name }));
}

export async function deleteWatchlist(id: number): Promise<void> {
  assertWatchlistWritesEnabled();
  await request(client.delete(`/watchlists/${id}`));
}

export function addWatchlistItem(id: number, item: WatchlistItemCreate): Promise<WatchlistSummary> {
  assertWatchlistWritesEnabled();
  return request(client.post<WatchlistSummary>(`/watchlists/${id}/items`, item));
}

export async function removeWatchlistItem(id: number, symbol: string): Promise<void> {
  assertWatchlistWritesEnabled();
  await request(client.delete(`/watchlists/${id}/items/${encodeURIComponent(symbol)}`));
}

// ============ Trade journal (#191) ============
// Manual bookkeeping only: there is no broker connection and no order execution.

function assertJournalWritesEnabled(): void {
  if (!JOURNAL_WRITES_ENABLED) {
    throw new ApiError(JOURNAL_WRITES_DISABLED_MESSAGE, 405, 'admin-disabled');
  }
}

/** `GET /journal/trades`: newest entry date first. */
export function getJournalTrades(
  params: JournalTradesParams = {},
  options: RequestOptions = {},
): Promise<JournalTradesResponse> {
  return request(client.get<JournalTradesResponse>('/journal/trades', withSignal({ params }, options)));
}

export function getJournalSummary(options: RequestOptions = {}): Promise<JournalSummary> {
  return request(client.get<JournalSummary>('/journal/summary', withSignal(undefined, options)));
}

export function createJournalTrade(body: JournalTradeCreate): Promise<JournalTrade> {
  assertJournalWritesEnabled();
  return request(client.post<JournalTrade>('/journal/trades', body));
}

/** `PATCH /journal/trades/{id}`: omitted fields stay, `null` clears an optional field. */
export function updateJournalTrade(id: number, body: JournalTradeUpdate): Promise<JournalTrade> {
  assertJournalWritesEnabled();
  return request(client.patch<JournalTrade>(`/journal/trades/${id}`, body));
}

export async function deleteJournalTrade(id: number): Promise<void> {
  assertJournalWritesEnabled();
  await request(client.delete(`/journal/trades/${id}`));
}
