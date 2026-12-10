/**
 * Fundamentals screener tab (#194): URL state, API parameters and labels. The URL uses the API's own
 * parameter names (`min_pe`, `sort`, ...) so a shared link reads like the request it makes.
 */
import {
  MAX_MIN_TRADED_VALUE,
  normalizeIndexCode,
  parseLiquidityInput,
  parseMinTradedValue,
} from '@/lib/screenerLogic';
import { applyMarketParams, marketQueryParams, parseMarketFilter } from '@/lib/markets';
import type { MarketFilter } from '@/lib/markets';
import type { FundamentalsRow, FundamentalsScreenerParams, FundamentalsSort } from '@/types';

export type RangeKey = 'pe' | 'pbv' | 'dividend_yield' | 'roe' | 'market_cap';
export type SignalPresence = 'any' | 'with' | 'without';
export type SortOrder = 'asc' | 'desc';

export interface RangeField {
  key: RangeKey;
  label: string;
  /** Unit shown after the inputs. */
  unit: string;
  minParam: keyof FundamentalsScreenerParams & string;
  maxParam: keyof FundamentalsScreenerParams & string;
  /** Market cap takes IDR shorthand (`10T`); the ratios take plain, possibly negative, numbers. */
  kind: 'ratio' | 'idr';
}

export const RANGE_FIELDS: readonly RangeField[] = [
  { key: 'pe', label: 'P/E', unit: 'x', minParam: 'min_pe', maxParam: 'max_pe', kind: 'ratio' },
  { key: 'pbv', label: 'P/BV', unit: 'x', minParam: 'min_pbv', maxParam: 'max_pbv', kind: 'ratio' },
  {
    key: 'dividend_yield',
    label: 'Dividend yield',
    unit: '%',
    minParam: 'min_dividend_yield',
    maxParam: 'max_dividend_yield',
    kind: 'ratio',
  },
  { key: 'roe', label: 'ROE', unit: '%', minParam: 'min_roe', maxParam: 'max_roe', kind: 'ratio' },
  {
    key: 'market_cap',
    label: 'Market cap',
    unit: 'IDR',
    minParam: 'min_market_cap',
    maxParam: 'max_market_cap',
    kind: 'idr',
  },
];

export const SORT_KEYS: readonly FundamentalsSort[] = [
  'market_cap',
  'symbol',
  'pe_ratio',
  'pbv',
  'dividend_yield',
  'roe',
  'eps',
  'avg_traded_value_20d',
  'as_of',
];

export const DEFAULT_SORT: FundamentalsSort = 'market_cap';
export const DEFAULT_ORDER: SortOrder = 'desc';
export const FUNDAMENTALS_PAGE_SIZES = [25, 50, 100] as const;
export const DEFAULT_FUNDAMENTALS_PAGE_SIZE = 50;

/** The labels the API uses in `missing[]`, for the "missing from source" hints. */
export const FIELD_LABELS: Record<string, string> = {
  pe_ratio: 'P/E',
  pbv: 'P/BV',
  dividend_yield: 'Dividend yield',
  roe: 'ROE',
  eps: 'EPS',
  market_cap: 'Market cap',
};

/** Yahoo's sector names, the source of `sector`; offered as suggestions, any text is accepted. */
export const YAHOO_SECTORS = [
  'Basic Materials',
  'Communication Services',
  'Consumer Cyclical',
  'Consumer Defensive',
  'Energy',
  'Financial Services',
  'Healthcare',
  'Industrials',
  'Real Estate',
  'Technology',
  'Utilities',
] as const;

export interface NumberRange {
  min: number | null;
  max: number | null;
}

export type Ranges = Record<RangeKey, NumberRange>;

export interface FundamentalsFilters {
  indexCode: string;
  sector: string;
  ranges: Ranges;
  minTradedValue: number | null;
  signal: SignalPresence;
  /** Empty means every detector. */
  detector: string;
  excludeStale: boolean;
}

export interface FundamentalsUrlState {
  filters: FundamentalsFilters;
  /** Exchange and asset class (#148); set by the market bar above the tabs, kept apart from the form. */
  market: MarketFilter;
  sort: FundamentalsSort;
  order: SortOrder;
  /** Zero-based; the URL carries it one-based. */
  page: number;
  pageSize: number;
}

export const EMPTY_RANGES: Ranges = {
  pe: { min: null, max: null },
  pbv: { min: null, max: null },
  dividend_yield: { min: null, max: null },
  roe: { min: null, max: null },
  market_cap: { min: null, max: null },
};

export const DEFAULT_FUNDAMENTALS_FILTERS: FundamentalsFilters = {
  indexCode: '',
  sector: '',
  ranges: EMPTY_RANGES,
  minTradedValue: null,
  signal: 'any',
  detector: '',
  excludeStale: false,
};

/** A finite number from the URL; market cap must be positive like the other IDR amounts. */
function parseRangeValue(raw: string | null, kind: RangeField['kind']): number | null {
  if (raw === null || raw.trim() === '') return null;
  if (kind === 'idr') return parseMinTradedValue(raw);
  const value = Number(raw);
  return Number.isFinite(value) ? value : null;
}

/** Text typed into a range box: `null` for empty, `undefined` when it isn't a number. */
export function parseRangeInput(raw: string, kind: RangeField['kind']): number | null | undefined {
  const trimmed = raw.trim();
  if (trimmed === '') return null;
  if (kind === 'idr') {
    const result = parseLiquidityInput(trimmed);
    return result.status === 'valid' || result.status === 'capped' ? result.value : undefined;
  }
  // Accept a decimal comma (id-ID) as well as a dot.
  const normalized = trimmed.replace(',', '.');
  if (!/^-?(?:\d+(?:\.\d*)?|\.\d+)$/.test(normalized)) return undefined;
  return Number(normalized);
}

function toSort(raw: string | null): FundamentalsSort {
  return SORT_KEYS.find((key) => key === raw) ?? DEFAULT_SORT;
}

function toSignal(raw: string | null): SignalPresence {
  if (raw === 'true') return 'with';
  if (raw === 'false') return 'without';
  return 'any';
}

/** Detector ids are lower-case words; anything else is dropped rather than sent. */
function toDetector(raw: string | null): string {
  return raw && /^[a-z][a-z0-9_]{0,63}$/.test(raw) ? raw : '';
}

export function parseFundamentalsUrlState(get: (key: string) => string | null): FundamentalsUrlState {
  const ranges = { ...EMPTY_RANGES };
  for (const field of RANGE_FIELDS) {
    ranges[field.key] = {
      min: parseRangeValue(get(field.minParam), field.kind),
      max: parseRangeValue(get(field.maxParam), field.kind),
    };
  }
  const pageSizeValue = Number(get('page_size'));
  const pageValue = Number(get('page'));
  return {
    filters: {
      indexCode: normalizeIndexCode(get('index_code') ?? ''),
      sector: (get('sector') ?? '').trim().slice(0, 100),
      ranges,
      minTradedValue: parseMinTradedValue(get('min_traded_value')),
      signal: toSignal(get('has_active_signal')),
      detector: toDetector(get('signal_detector')),
      excludeStale: get('exclude_stale') === 'true',
    },
    market: parseMarketFilter(get),
    sort: toSort(get('sort')),
    order: get('order') === 'asc' ? 'asc' : 'desc',
    page: Number.isInteger(pageValue) && pageValue > 0 ? pageValue - 1 : 0,
    pageSize: FUNDAMENTALS_PAGE_SIZES.some((size) => size === pageSizeValue)
      ? pageSizeValue
      : DEFAULT_FUNDAMENTALS_PAGE_SIZE,
  };
}

/** The filters as API parameters, without paging or sort. */
function filterParams(filters: FundamentalsFilters): FundamentalsScreenerParams {
  const params: FundamentalsScreenerParams = {};
  if (filters.indexCode) params.index_code = filters.indexCode;
  if (filters.sector) params.sector = filters.sector;
  for (const field of RANGE_FIELDS) {
    const { min, max } = filters.ranges[field.key];
    if (min !== null) (params as Record<string, unknown>)[field.minParam] = min;
    if (max !== null) (params as Record<string, unknown>)[field.maxParam] = max;
  }
  if (filters.minTradedValue !== null && filters.minTradedValue > 0) {
    params.min_traded_value = Math.min(filters.minTradedValue, MAX_MIN_TRADED_VALUE);
  }
  if (filters.signal !== 'any') params.has_active_signal = filters.signal === 'with';
  if (filters.detector) params.signal_detector = filters.detector;
  if (filters.excludeStale) params.exclude_stale = true;
  return params;
}

/** The request for a state: filters, then sort, order and the page as limit/offset. */
export function toFundamentalsQueryParams(state: FundamentalsUrlState): FundamentalsScreenerParams {
  return {
    ...filterParams(state.filters),
    ...marketQueryParams(state.market),
    sort: state.sort,
    order: state.order,
    limit: state.pageSize,
    offset: state.page * state.pageSize,
  };
}

/** `mode=fundamentals` plus every value that differs from its default. */
export function buildFundamentalsSearchParams(state: FundamentalsUrlState): URLSearchParams {
  const params = new URLSearchParams({ mode: 'fundamentals' });
  for (const [key, value] of Object.entries(filterParams(state.filters))) {
    params.set(key, String(value));
  }
  applyMarketParams(params, state.market);
  if (state.sort !== DEFAULT_SORT) params.set('sort', state.sort);
  if (state.order !== DEFAULT_ORDER) params.set('order', state.order);
  if (state.pageSize !== DEFAULT_FUNDAMENTALS_PAGE_SIZE) params.set('page_size', String(state.pageSize));
  if (state.page > 0) params.set('page', String(state.page + 1));
  return params;
}

/** The first range whose min is above its max (the API answers 400), as a sentence; else null. */
export function rangeProblem(ranges: Ranges): string | null {
  for (const field of RANGE_FIELDS) {
    const { min, max } = ranges[field.key];
    if (min !== null && max !== null && min > max) return `${field.label}: the minimum is above the maximum.`;
  }
  return null;
}

/** Clicking a column: a new column starts in its natural order, the same column flips. */
export function nextSort(
  current: { sort: FundamentalsSort; order: SortOrder },
  column: FundamentalsSort,
): { sort: FundamentalsSort; order: SortOrder } {
  if (current.sort === column) return { sort: column, order: current.order === 'desc' ? 'asc' : 'desc' };
  // Names read A to Z; numbers and dates start with the largest or newest.
  return { sort: column, order: column === 'symbol' ? 'asc' : 'desc' };
}

/** "P/E, ROE" for the fields this row lacks. */
export function missingLabel(row: Pick<FundamentalsRow, 'missing'>): string {
  return row.missing.map((field) => FIELD_LABELS[field] ?? field).join(', ');
}

/** How many filters differ from the defaults, for the "n filters" badge. */
export function activeFilterCount(filters: FundamentalsFilters): number {
  let count = 0;
  if (filters.indexCode) count += 1;
  if (filters.sector) count += 1;
  for (const field of RANGE_FIELDS) {
    const { min, max } = filters.ranges[field.key];
    if (min !== null || max !== null) count += 1;
  }
  if (filters.minTradedValue !== null) count += 1;
  if (filters.signal !== 'any') count += 1;
  if (filters.detector) count += 1;
  if (filters.excludeStale) count += 1;
  return count;
}
