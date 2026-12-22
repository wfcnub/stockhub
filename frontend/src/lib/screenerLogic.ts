import type { DivergenceConfigParams } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { ANY_MARKET, applyMarketParams, marketQueryParams, parseMarketFilter } from '@/lib/markets';
import type { MarketFilter } from '@/lib/markets';
import { tickerHref } from '@/lib/symbols';
import { parseBooleanParam, parseBoundedInteger } from '@/lib/urlParams';
import type {
  BreakoutDirection,
  DivergenceScreenerItem,
  DivergenceScreenerResponse,
  TriangleConfigParams,
  TriangleScreenerItem,
  TriangleState,
  TriangleType,
} from '@/types';

/**
 * Pure screener logic: filter and URL parameter parsing, request parameter building, result
 * normalisation, filtering, paging and summary counts. The screener page only wires it to state and
 * rendering; screenerLogic.test.ts covers it.
 */

export type ScreenerMode = 'divergence' | 'triangle' | 'fundamentals';

export type SignalFilter = 'all' | 'regular' | 'hidden';
export type StrategyFilter = 'all' | 'BULLISH_CONFIRMED' | 'BULLISH_AGGRESSIVE' | 'BULLISH_EMERGING';
export type GradeFilter = 'all' | 'oversold' | 'neutral';

export type TriangleTypeFilter = 'all' | TriangleType;
export type TriangleStateFilter = 'all' | TriangleState;
export type TriangleDirectionFilter = 'all' | BreakoutDirection;

export type NormalizedSignalType = Exclude<SignalFilter, 'all'>;
export type NormalizedStrategyType = Exclude<StrategyFilter, 'all'>;
export type NormalizedGrade = 'oversold' | 'neutral';

export const DEFAULT_ITEMS_PER_PAGE = 10;
export const ITEMS_PER_PAGE_OPTIONS = [10, 20, 50] as const;

// Contract allows 1-30 days for /screener/divergences and /screener/triangles.
export const DEFAULT_LOOKBACK_DAYS = 7;
export const LOOKBACK_DAYS_OPTIONS = [1, 3, 7, 14, 30] as const;

export const MIN_PIVOT_LEFT_WINDOW = 2;
export const MAX_PIVOT_LEFT_WINDOW = 20;
export const MIN_CONFIRMED_RIGHT = 1;
export const MAX_RIGHT_WINDOW = 10;

export const DEFAULT_PIVOT_LEFT_WINDOW = 5;
export const DEFAULT_CONFIRMED_RIGHT_MIN = 2;
export const DEFAULT_CONFIRMED_RIGHT_MAX = 4;
export const DEFAULT_AGGRESSIVE_RIGHT_MIN = 0;
export const DEFAULT_AGGRESSIVE_RIGHT_MAX = 1;

export const DEFAULT_TRIANGLE_LOOKBACK_BARS = 60;
export const DEFAULT_TRIANGLE_PIVOT_LEFT = 3;
export const DEFAULT_TRIANGLE_PIVOT_RIGHT = 1;
export const DEFAULT_TRIANGLE_MIN_CONFIDENCE = 0;

/** Matches the backend `le=1e18` limit on `min_traded_value`. */
export const MAX_MIN_TRADED_VALUE = 1e18;

export interface LiquidityPreset {
  label: string;
  value: number;
}

/** Quick IDR presets for the 20-day minimum traded value filter. */
export const LIQUIDITY_PRESETS: readonly LiquidityPreset[] = [
  { label: '500M', value: 500_000_000 },
  { label: '1B', value: 1_000_000_000 },
  { label: '5B', value: 5_000_000_000 },
];

/**
 * Presets in other listing currencies: roughly the same liquidity tiers as the IDR ones, rounded
 * to amounts people type. Converting with `/fx/rates` comes with the base-currency toggle (#148).
 */
const LIQUIDITY_PRESETS_BY_CURRENCY: Readonly<Record<string, readonly LiquidityPreset[]>> = {
  IDR: LIQUIDITY_PRESETS,
  USD: [
    { label: '1M', value: 1_000_000 },
    { label: '10M', value: 10_000_000 },
    { label: '50M', value: 50_000_000 },
  ],
  SGD: [
    { label: '1M', value: 1_000_000 },
    { label: '5M', value: 5_000_000 },
    { label: '20M', value: 20_000_000 },
  ],
  MYR: [
    { label: '1M', value: 1_000_000 },
    { label: '5M', value: 5_000_000 },
    { label: '20M', value: 20_000_000 },
  ],
  HKD: [
    { label: '10M', value: 10_000_000 },
    { label: '50M', value: 50_000_000 },
    { label: '200M', value: 200_000_000 },
  ],
  JPY: [
    { label: '100M', value: 100_000_000 },
    { label: '1B', value: 1_000_000_000 },
    { label: '5B', value: 5_000_000_000 },
  ],
};

/** Presets for the min traded value filter in a currency; IDR's for unknown currencies. */
export function liquidityPresets(currency: string): readonly LiquidityPreset[] {
  return LIQUIDITY_PRESETS_BY_CURRENCY[currency.toUpperCase()] ?? LIQUIDITY_PRESETS;
}

export type LiquidityParseResult =
  | { status: 'empty'; value: null }
  | { status: 'partial'; value: null }
  | { status: 'valid'; value: number }
  | { status: 'capped'; value: number }
  | { status: 'invalid'; value: null };

const LIQUIDITY_SUFFIX_MULTIPLIERS: Record<string, number> = {
  k: 1e3,
  m: 1e6,
  b: 1e9,
  t: 1e12,
};

const COMMA_NUMBER_PATTERN = /^\d{1,3}(?:,\d{3})+(?:\.\d+)?$/;
const PLAIN_NUMBER_PATTERN = /^(?:\d+(?:\.\d+)?|\.\d+)$/;
const SCIENTIFIC_NUMBER_PATTERN = /^(?:\d+(?:\.\d+)?|\.\d+)[eE][+-]?\d+$/;

function isPartialLiquidityInput(normalized: string): boolean {
  return (
    normalized === '0' ||
    normalized === '.' ||
    normalized === '0.' ||
    /^\d+\.$/.test(normalized) ||
    /^\d{1,3}(?:,\d{3})*,$/.test(normalized) ||
    /^[0-9]*\.?[0-9]*[eE][+-]?$/.test(normalized)
  );
}

/**
 * Parses a user-entered minimum traded value (IDR). Accepts plain numbers, comma-grouped
 * numbers (`1,000,000,000`), scientific notation (`1e9`), and shorthand (`500M`, `1.5B`, `2T`)
 * with an optional `IDR`/`Rp` prefix.
 */
export function parseLiquidityInput(raw: string): LiquidityParseResult {
  const trimmed = raw.trim();
  if (trimmed === '') {
    return { status: 'empty', value: null };
  }

  const normalized = trimmed.replace(/^(?:idr|rp|usd|us\$|sgd|s\$|myr|rm|hkd|hk\$|jpy|¥)\s*/i, '');
  if (normalized === '' || isPartialLiquidityInput(normalized)) {
    return { status: 'partial', value: null };
  }

  let parsed = Number.NaN;
  const suffixMatch = /^(.+?)\s*([kKmMbBtT])$/.exec(normalized);
  if (suffixMatch) {
    const base = suffixMatch[1].trim();
    const multiplier = LIQUIDITY_SUFFIX_MULTIPLIERS[suffixMatch[2].toLowerCase()];
    if (multiplier && (COMMA_NUMBER_PATTERN.test(base) || PLAIN_NUMBER_PATTERN.test(base))) {
      parsed = Number(base.replaceAll(',', '')) * multiplier;
    }
  } else if (COMMA_NUMBER_PATTERN.test(normalized)) {
    parsed = Number(normalized.replaceAll(',', ''));
  } else if (PLAIN_NUMBER_PATTERN.test(normalized) || SCIENTIFIC_NUMBER_PATTERN.test(normalized)) {
    parsed = Number(normalized);
  }

  if (!Number.isFinite(parsed) || parsed <= 0) {
    return { status: 'invalid', value: null };
  }

  if (parsed > MAX_MIN_TRADED_VALUE) {
    return { status: 'capped', value: MAX_MIN_TRADED_VALUE };
  }

  return { status: 'valid', value: parsed };
}

type DivergenceItemAliases = Partial<{
  divergence_type: unknown;
  logic_type: unknown;
  signal_type: unknown;
  strategy: unknown;
  strategy_name: unknown;
  strategyType: unknown;
  grade_type: unknown;
  signal_grade: unknown;
}>;

function normalizeToken(value: unknown): string | null {
  if (typeof value !== 'string') {
    return null;
  }

  const normalized = value
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '');

  return normalized.length > 0 ? normalized : null;
}

function firstDefined(...values: unknown[]): unknown {
  for (const value of values) {
    if (value !== undefined && value !== null) {
      return value;
    }
  }

  return null;
}

export function normalizeSignalType(value: unknown): NormalizedSignalType | null {
  const normalized = normalizeToken(value);
  if (!normalized) {
    return null;
  }

  if (
    normalized === 'regular' ||
    normalized === 'regular_bullish' ||
    normalized === 'bullish_regular' ||
    normalized.includes('regular')
  ) {
    return 'regular';
  }
  if (
    normalized === 'hidden' ||
    normalized === 'hidden_bullish' ||
    normalized === 'bullish_hidden' ||
    normalized.includes('hidden')
  ) {
    return 'hidden';
  }

  return null;
}

export function normalizeGrade(value: unknown): NormalizedGrade | null {
  const normalized = normalizeToken(value);
  if (!normalized) {
    return null;
  }

  if (normalized.includes('oversold')) {
    return 'oversold';
  }
  if (normalized.includes('neutral')) {
    return 'neutral';
  }

  return null;
}

export function normalizeStrategyType(value: unknown): NormalizedStrategyType | null {
  const normalized = normalizeToken(value);
  if (!normalized) {
    return null;
  }

  if (normalized.includes('aggressive')) {
    return 'BULLISH_AGGRESSIVE';
  }
  if (normalized.includes('emerging')) {
    return 'BULLISH_EMERGING';
  }
  if (normalized.includes('confirmed')) {
    return 'BULLISH_CONFIRMED';
  }

  return null;
}

export function toSignalFilter(value: string): SignalFilter {
  if (value === 'regular' || value === 'hidden') {
    return value;
  }

  return 'all';
}

export function toGradeFilter(value: string): GradeFilter {
  if (value === 'oversold' || value === 'neutral') {
    return value;
  }

  return 'all';
}

export function toStrategyFilter(value: string): StrategyFilter {
  if (value === 'BULLISH_CONFIRMED' || value === 'BULLISH_AGGRESSIVE' || value === 'BULLISH_EMERGING') {
    return value;
  }

  return 'all';
}

export function toMode(value: string | null): ScreenerMode {
  return value === 'triangle' || value === 'fundamentals' ? value : 'divergence';
}

export function toTriangleTypeFilter(value: string | null): TriangleTypeFilter {
  if (value === 'ascending' || value === 'descending' || value === 'symmetrical') {
    return value;
  }

  return 'all';
}

export function toTriangleStateFilter(value: string | null): TriangleStateFilter {
  if (value === 'potential' || value === 'breakout') {
    return value;
  }

  return 'all';
}

export function toTriangleDirectionFilter(value: string | null): TriangleDirectionFilter {
  if (value === 'bullish' || value === 'bearish') {
    return value;
  }

  return 'all';
}

export function normalizeIndexCode(value: string): string {
  return value.trim().toUpperCase();
}

/** Parses a positive numeric minimum traded value from URL or input; empty, invalid, or <= 0 becomes null, and values above MAX_MIN_TRADED_VALUE are capped. */
export function parseMinTradedValue(value: string | null): number | null {
  if (value === null) {
    return null;
  }

  const result = parseLiquidityInput(value);
  return result.status === 'valid' || result.status === 'capped' ? result.value : null;
}

export function resolveTriangleState(
  includePotential: boolean,
  includeBreakouts: boolean,
  stateFilter: TriangleStateFilter,
): TriangleStateFilter | null {
  if (!includePotential && !includeBreakouts) {
    return null;
  }

  if (includePotential && includeBreakouts) {
    return stateFilter;
  }

  return includePotential ? 'potential' : 'breakout';
}

export function formatTimestamp(unixSeconds: number): string {
  return formatDate(new Date(unixSeconds * 1000));
}

/** Whole calendar days between a daily signal and today, in plain words: `today`, `1 day ago`, `4 days ago`. */
export function formatSignalAge(unixSeconds: number, now: Date = new Date()): string {
  const signalDay = Math.floor(unixSeconds / 86_400);
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) / 86_400_000;
  const days = Math.max(0, today - signalDay);
  if (days === 0) return 'today';
  return days === 1 ? '1 day ago' : `${days} days ago`;
}

export function formatTriangleType(value: TriangleType): string {
  if (value === 'ascending') {
    return 'Ascending';
  }
  if (value === 'descending') {
    return 'Descending';
  }
  return 'Symmetrical';
}

export function formatBreakoutDirection(value: BreakoutDirection | null): string {
  if (!value) {
    return '-';
  }

  return value === 'bullish' ? 'Bullish' : 'Bearish';
}

// Stable empty references so memoised values do not change identity on every render.
export const EMPTY_DIVERGENCE_RESULTS: DivergenceScreenerItem[] = [];
export const EMPTY_TRIANGLE_RESULTS: TriangleScreenerItem[] = [];

export function normalizeDivergenceResults(response: DivergenceScreenerResponse): DivergenceScreenerItem[] {
  return response.results.map((item) => {
    const itemWithAliases = item as DivergenceScreenerItem & DivergenceItemAliases;
    const signalType = normalizeSignalType(
      firstDefined(
        itemWithAliases.type,
        itemWithAliases.divergence_type,
        itemWithAliases.logic_type,
        itemWithAliases.signal_type,
      ),
    );
    const grade = normalizeGrade(
      firstDefined(itemWithAliases.grade, itemWithAliases.grade_type, itemWithAliases.signal_grade),
    );
    const strategyType = normalizeStrategyType(
      firstDefined(
        itemWithAliases.strategy_type,
        itemWithAliases.strategy,
        itemWithAliases.strategy_name,
        itemWithAliases.strategyType,
      ),
    );

    const signalTimestamp =
      typeof (item as { signal_timestamp?: unknown }).signal_timestamp === 'number'
        ? Number((item as { signal_timestamp: number }).signal_timestamp)
        : typeof item.confirmation_timestamp === 'number'
          ? Number(item.confirmation_timestamp)
          : Number(item.p2.timestamp);

    const invalidationLevel =
      typeof (item as { invalidation_level?: unknown }).invalidation_level === 'number'
        ? Number((item as { invalidation_level: number }).invalidation_level)
        : null;

    const isInvalidated =
      typeof (item as { is_invalidated?: unknown }).is_invalidated === 'boolean'
        ? Boolean((item as { is_invalidated: boolean }).is_invalidated)
        : false;

    const inferredStrategyType =
      strategyType ?? (invalidationLevel !== null ? 'BULLISH_AGGRESSIVE' : 'BULLISH_CONFIRMED');

    const inferredGrade =
      grade ?? (inferredStrategyType === 'BULLISH_AGGRESSIVE' && item.p2.rsi_14 <= 30 ? 'oversold' : 'neutral');

    const actionHint =
      typeof (item as { action?: unknown }).action === 'string'
        ? String((item as { action: string }).action)
        : inferredStrategyType === 'BULLISH_AGGRESSIVE'
          ? 'Potential Bottom - Monitor for Open Entry.'
          : 'Confirmed divergence setup';

    return {
      ...item,
      type: signalType ?? 'regular',
      strategy_type: inferredStrategyType,
      grade: inferredGrade,
      signal_timestamp: signalTimestamp,
      invalidation_level: invalidationLevel,
      is_invalidated: isInvalidated,
      action: actionHint,
    };
  });
}

export interface DivergenceSettings {
  pivotLeft: number;
  confirmedMin: number;
  confirmedMax: number;
  aggressiveMin: number;
  aggressiveMax: number;
  includeInvalidated: boolean;
}

export type DivergenceWindowField = 'pivotLeft' | 'confirmedMin' | 'confirmedMax' | 'aggressiveMin' | 'aggressiveMax';

function clampInt(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, Math.trunc(value)));
}

/**
 * Enforces the backend divergence bucket ordering invariant:
 *   0 <= aggressiveMin <= aggressiveMax < confirmedMin <= confirmedMax < pivotLeft <= 20
 * with each right-window value in [0, 10] and pivotLeft in [2, 20].
 */
export function clampDivergenceWindows(settings: DivergenceSettings): DivergenceSettings {
  const pivotLeft = clampInt(settings.pivotLeft, MIN_PIVOT_LEFT_WINDOW, MAX_PIVOT_LEFT_WINDOW);
  const maxConfirmed = Math.min(MAX_RIGHT_WINDOW, pivotLeft - 1);
  const confirmedMax = clampInt(settings.confirmedMax, MIN_CONFIRMED_RIGHT, maxConfirmed);
  const confirmedMin = clampInt(settings.confirmedMin, MIN_CONFIRMED_RIGHT, confirmedMax);
  const aggressiveMax = clampInt(settings.aggressiveMax, 0, Math.min(MAX_RIGHT_WINDOW, confirmedMin - 1));
  const aggressiveMin = clampInt(settings.aggressiveMin, 0, aggressiveMax);

  return {
    ...settings,
    pivotLeft,
    confirmedMin,
    confirmedMax,
    aggressiveMin,
    aggressiveMax,
  };
}

/**
 * Updates one divergence window input and adjusts neighboring bounds so the combination
 * always satisfies the backend ordering rules.
 */
export function updateDivergenceWindow(
  current: DivergenceSettings,
  field: DivergenceWindowField,
  rawValue: number,
): DivergenceSettings {
  if (!Number.isFinite(rawValue)) {
    return current;
  }

  const next = { ...current };
  const value = Math.trunc(rawValue);

  if (field === 'pivotLeft') {
    next.pivotLeft = value;
    return clampDivergenceWindows(next);
  }

  const maxConfirmed = Math.min(MAX_RIGHT_WINDOW, current.pivotLeft - 1);
  const maxAggressive = Math.min(MAX_RIGHT_WINDOW, current.pivotLeft - 2);

  if (field === 'confirmedMax') {
    next.confirmedMax = clampInt(value, MIN_CONFIRMED_RIGHT, maxConfirmed);
    return clampDivergenceWindows(next);
  }

  if (field === 'confirmedMin') {
    next.confirmedMin = clampInt(value, MIN_CONFIRMED_RIGHT, maxConfirmed);
    if (next.confirmedMin > next.confirmedMax) {
      next.confirmedMax = next.confirmedMin;
    }
    return clampDivergenceWindows(next);
  }

  if (field === 'aggressiveMax') {
    next.aggressiveMax = clampInt(value, 0, maxAggressive);
    if (next.aggressiveMax >= next.confirmedMin) {
      next.confirmedMin = next.aggressiveMax + 1;
      if (next.confirmedMin > next.confirmedMax) {
        next.confirmedMax = next.confirmedMin;
      }
    }
    return clampDivergenceWindows(next);
  }

  next.aggressiveMin = clampInt(value, 0, maxAggressive);
  if (next.aggressiveMin > next.aggressiveMax) {
    next.aggressiveMax = next.aggressiveMin;
    if (next.aggressiveMax >= next.confirmedMin) {
      next.confirmedMin = next.aggressiveMax + 1;
      if (next.confirmedMin > next.confirmedMax) {
        next.confirmedMax = next.confirmedMin;
      }
    }
  }
  return clampDivergenceWindows(next);
}

export interface TriangleFilters {
  type: TriangleTypeFilter;
  state: TriangleStateFilter;
  direction: TriangleDirectionFilter;
  minConfidence: number;
  includePotential: boolean;
  includeBreakouts: boolean;
  lookbackBars: number;
  pivotLeft: number;
  pivotRight: number;
  breakoutRelaxed: boolean;
  indexCode: string;
}

export interface ScreenerUrlState {
  mode: ScreenerMode;
  itemsPerPage: number;
  /** Zero-based; the URL carries it one-based. */
  page: number;
  lookbackDays: number;
  /** Optional minimum 20-day median daily traded value (close * volume). */
  minTradedValue: number | null;
  /** Edge gate (#186): show `no_edge` signals. Off by default; shared by both tabs. */
  showExperimental: boolean;
  /** Market rating filter (#351): show only 20-bar actionable (`edge` + `profitable`) signals. Off by default. */
  actionableOnly: boolean;
  /** Exchange and asset-class filters (#148), shared by every tab and sent to the server. */
  market: MarketFilter;
  divergence: DivergenceSettings;
  triangle: TriangleFilters;
}

/** Reads the screener state from the URL, falling back to the defaults for anything missing or out of range. */
export function parseScreenerUrlState(get: (key: string) => string | null): ScreenerUrlState {
  const pageSizeValue = Number(get('page_size'));
  const pageValue = Number(get('page'));
  const lookbackDaysValue = Number(get('days'));

  return {
    mode: toMode(get('mode')),
    itemsPerPage: ITEMS_PER_PAGE_OPTIONS.some((size) => size === pageSizeValue)
      ? pageSizeValue
      : DEFAULT_ITEMS_PER_PAGE,
    page: Number.isInteger(pageValue) && pageValue > 0 ? pageValue - 1 : 0,
    lookbackDays: LOOKBACK_DAYS_OPTIONS.some((option) => option === lookbackDaysValue)
      ? lookbackDaysValue
      : DEFAULT_LOOKBACK_DAYS,
    minTradedValue: parseMinTradedValue(get('min_traded_value')),
    showExperimental: parseBooleanParam(get('experimental'), false),
    actionableOnly: parseBooleanParam(get('actionable'), false),
    market: parseMarketFilter(get),
    divergence: clampDivergenceWindows({
      pivotLeft: parseBoundedInteger(
        get('pivot_left'),
        DEFAULT_PIVOT_LEFT_WINDOW,
        MIN_PIVOT_LEFT_WINDOW,
        MAX_PIVOT_LEFT_WINDOW,
      ),
      confirmedMin: parseBoundedInteger(get('conf_min'), DEFAULT_CONFIRMED_RIGHT_MIN, 0, MAX_RIGHT_WINDOW),
      confirmedMax: parseBoundedInteger(get('conf_max'), DEFAULT_CONFIRMED_RIGHT_MAX, 0, MAX_RIGHT_WINDOW),
      aggressiveMin: parseBoundedInteger(get('agg_min'), DEFAULT_AGGRESSIVE_RIGHT_MIN, 0, MAX_RIGHT_WINDOW),
      aggressiveMax: parseBoundedInteger(get('agg_max'), DEFAULT_AGGRESSIVE_RIGHT_MAX, 0, MAX_RIGHT_WINDOW),
      includeInvalidated: parseBooleanParam(get('audit'), false),
    }),
    triangle: {
      type: toTriangleTypeFilter(get('tri_type')),
      state: toTriangleStateFilter(get('tri_state')),
      direction: toTriangleDirectionFilter(get('tri_dir')),
      minConfidence: parseBoundedInteger(get('tri_min_conf'), DEFAULT_TRIANGLE_MIN_CONFIDENCE, 0, 100),
      includePotential: parseBooleanParam(get('tri_potential'), true),
      includeBreakouts: parseBooleanParam(get('tri_breakout'), true),
      lookbackBars: parseBoundedInteger(get('tri_lookback'), DEFAULT_TRIANGLE_LOOKBACK_BARS, 30, 180),
      pivotLeft: parseBoundedInteger(get('tri_left'), DEFAULT_TRIANGLE_PIVOT_LEFT, 1, 10),
      pivotRight: parseBoundedInteger(get('tri_right'), DEFAULT_TRIANGLE_PIVOT_RIGHT, 0, 10),
      breakoutRelaxed: parseBooleanParam(get('tri_breakout_relaxed'), false),
      indexCode: normalizeIndexCode(get('tri_index') || ''),
    },
  };
}

/** Adds the triangle filters that differ from their defaults to the parameters. */
function appendTriangleParams(params: URLSearchParams, triangle: TriangleFilters): void {
  if (triangle.type !== 'all') params.set('tri_type', triangle.type);
  if (triangle.state !== 'all') params.set('tri_state', triangle.state);
  if (triangle.direction !== 'all') params.set('tri_dir', triangle.direction);
  if (triangle.minConfidence !== DEFAULT_TRIANGLE_MIN_CONFIDENCE) {
    params.set('tri_min_conf', String(triangle.minConfidence));
  }
  if (!triangle.includePotential) params.set('tri_potential', '0');
  if (!triangle.includeBreakouts) params.set('tri_breakout', '0');
  if (triangle.lookbackBars !== DEFAULT_TRIANGLE_LOOKBACK_BARS) {
    params.set('tri_lookback', String(triangle.lookbackBars));
  }
  if (triangle.pivotLeft !== DEFAULT_TRIANGLE_PIVOT_LEFT) params.set('tri_left', String(triangle.pivotLeft));
  if (triangle.pivotRight !== DEFAULT_TRIANGLE_PIVOT_RIGHT) params.set('tri_right', String(triangle.pivotRight));
  if (triangle.breakoutRelaxed) params.set('tri_breakout_relaxed', '1');

  const indexCode = normalizeIndexCode(triangle.indexCode);
  if (indexCode) params.set('tri_index', indexCode);
}

/** The screener URL parameters for a state: only values that differ from the defaults, only the active mode's. */
export function buildScreenerSearchParams(state: ScreenerUrlState): URLSearchParams {
  const params = new URLSearchParams();
  // The fundamentals tab owns its own URL parameters (see fundamentalsScreener.ts).
  if (state.mode === 'fundamentals')
    return applyMarketParams(new URLSearchParams({ mode: 'fundamentals' }), state.market);

  if (state.mode === 'triangle') params.set('mode', 'triangle');
  if (state.itemsPerPage !== DEFAULT_ITEMS_PER_PAGE) params.set('page_size', String(state.itemsPerPage));
  if (state.page > 0) params.set('page', String(state.page + 1));
  if (state.lookbackDays !== DEFAULT_LOOKBACK_DAYS) params.set('days', String(state.lookbackDays));
  if (state.minTradedValue !== null && state.minTradedValue > 0) {
    params.set('min_traded_value', String(state.minTradedValue));
  }
  if (state.showExperimental) params.set('experimental', '1');
  if (state.actionableOnly) params.set('actionable', '1');
  applyMarketParams(params, state.market);

  if (state.mode === 'divergence') {
    const { divergence } = state;
    if (divergence.pivotLeft !== DEFAULT_PIVOT_LEFT_WINDOW) params.set('pivot_left', String(divergence.pivotLeft));
    if (divergence.confirmedMin !== DEFAULT_CONFIRMED_RIGHT_MIN)
      params.set('conf_min', String(divergence.confirmedMin));
    if (divergence.confirmedMax !== DEFAULT_CONFIRMED_RIGHT_MAX)
      params.set('conf_max', String(divergence.confirmedMax));
    if (divergence.aggressiveMin !== DEFAULT_AGGRESSIVE_RIGHT_MIN) {
      params.set('agg_min', String(divergence.aggressiveMin));
    }
    if (divergence.aggressiveMax !== DEFAULT_AGGRESSIVE_RIGHT_MAX) {
      params.set('agg_max', String(divergence.aggressiveMax));
    }
    if (divergence.includeInvalidated) params.set('audit', '1');
  } else if (state.mode === 'triangle') {
    appendTriangleParams(params, state.triangle);
  }

  return params;
}

/** URL parameters that choose the view, not what is filtered. */
const VIEW_PARAMS = new Set(['mode', 'page', 'page_size']);

/** How many divergence or triangle filters differ from their defaults, for the phone "Filters" button (#362). */
export function countActiveScreenerFilters(state: ScreenerUrlState, divergence: DivergenceFilters): number {
  let count = Array.from(buildScreenerSearchParams(state).keys()).filter((key) => !VIEW_PARAMS.has(key)).length;
  if (state.mode === 'divergence') {
    // These three filter in the browser and are not in the URL.
    count += [divergence.strategy, divergence.signal, divergence.grade].filter((value) => value !== 'all').length;
  }
  return count;
}

/** A screener row's ticker: a bare symbol, or a row with its exchange so non-IDX rows link by `EXCHANGE:SYMBOL`. */
export type ScreenerTicker = string | { symbol: string; exchange?: string | null };

/** The ticker page link from a divergence row; opens the chart in divergence mode and preserves audit=1 when on. */
export function divergenceTickerHref(
  ticker: ScreenerTicker,
  divergence: Pick<DivergenceSettings, 'includeInvalidated'>,
): string {
  const params = new URLSearchParams();
  params.set('mode', 'divergence');
  if (divergence.includeInvalidated) {
    params.set('audit', '1');
  }
  return tickerHref(ticker, params);
}

/** The ticker page link from a triangle row; it carries the triangle filters so the chart shows the same patterns. */
export function triangleTickerHref(ticker: ScreenerTicker, triangle: TriangleFilters): string {
  const params = new URLSearchParams();
  params.set('mode', 'triangle');
  appendTriangleParams(params, triangle);
  return tickerHref(ticker, params);
}

/** Maximum rows requested from `GET /screener/triangles` in one call (#362). */
export const TRIANGLE_SCREENER_LIMIT = 500;

/** True when the triangle screener response hit the 500-row API cap and may omit older/lower-ranked rows (#362). */
export function isTriangleResultTruncated(rawCount: number, limit = TRIANGLE_SCREENER_LIMIT): boolean {
  return rawCount >= limit;
}

/** The API parameters for the triangle screener. */
export function buildTriangleQueryParams(
  triangle: TriangleFilters,
  effectiveState: TriangleStateFilter | null,
  minTradedValue?: number | null,
  market: MarketFilter = ANY_MARKET,
): TriangleConfigParams {
  return {
    lookback_bars: triangle.lookbackBars,
    pivot_left_window: triangle.pivotLeft,
    pivot_right_window: triangle.pivotRight,
    breakout_relaxed: triangle.breakoutRelaxed,
    triangle_types: triangle.type === 'all' ? undefined : [triangle.type],
    direction: triangle.direction,
    min_confidence: triangle.minConfidence,
    state: effectiveState === null || effectiveState === 'all' ? undefined : effectiveState,
    index_code: normalizeIndexCode(triangle.indexCode) || undefined,
    ...(minTradedValue !== null && minTradedValue !== undefined && minTradedValue > 0
      ? { min_traded_value: minTradedValue }
      : {}),
    ...marketQueryParams(market),
    limit: TRIANGLE_SCREENER_LIMIT,
  };
}

/** The API parameters for the divergence screener, clamped to satisfy backend ordering rules. */
export function buildDivergenceQueryParams(
  settings: DivergenceSettings,
  minTradedValue?: number | null,
  market: MarketFilter = ANY_MARKET,
): DivergenceConfigParams {
  const safe = clampDivergenceWindows(settings);
  return {
    pivot_left_window: safe.pivotLeft,
    confirmed_right_min: safe.confirmedMin,
    confirmed_right_max: safe.confirmedMax,
    aggressive_right_min: safe.aggressiveMin,
    aggressive_right_max: safe.aggressiveMax,
    include_invalidated: safe.includeInvalidated,
    ...(minTradedValue !== null && minTradedValue !== undefined && minTradedValue > 0
      ? { min_traded_value: minTradedValue }
      : {}),
    ...marketQueryParams(market),
  };
}

export interface DivergenceFilters {
  strategy: StrategyFilter;
  signal: SignalFilter;
  grade: GradeFilter;
}

export function filterDivergenceResults(
  items: DivergenceScreenerItem[],
  filters: DivergenceFilters,
): DivergenceScreenerItem[] {
  return items.filter((item) => {
    if (filters.strategy !== 'all' && normalizeStrategyType(item.strategy_type) !== filters.strategy) {
      return false;
    }

    if (filters.signal !== 'all' && normalizeSignalType(item.type) !== filters.signal) {
      return false;
    }

    if (filters.grade !== 'all' && normalizeGrade(item.grade) !== filters.grade) {
      return false;
    }

    return true;
  });
}

/** The detector strategy id a triangle row belongs to (bearish breakouts vs everything else). */
export function triangleStrategyId(item: Pick<TriangleScreenerItem, 'breakout_direction'>): string {
  return item.breakout_direction === 'bearish' ? 'BREAKOUT_BEARISH' : 'BREAKOUT_BULLISH';
}

/** Client-side triangle filters; `effectiveState` null (neither potential nor breakout wanted) means no results. */
export function filterTriangleResults(
  items: TriangleScreenerItem[],
  filters: { type: TriangleTypeFilter; direction: TriangleDirectionFilter; minConfidence: number },
  effectiveState: TriangleStateFilter | null,
): TriangleScreenerItem[] {
  if (effectiveState === null) {
    return [];
  }

  return items.filter((item) => {
    if (filters.type !== 'all' && item.triangle_type !== filters.type) {
      return false;
    }

    if (effectiveState !== 'all' && item.state !== effectiveState) {
      return false;
    }

    if (filters.direction !== 'all') {
      if (item.state !== 'breakout') {
        return false;
      }
      if (item.breakout_direction !== filters.direction) {
        return false;
      }
    }

    return item.confidence_score >= filters.minConfidence;
  });
}

export function paginate<T>(items: T[], page: number, itemsPerPage: number): T[] {
  const start = page * itemsPerPage;
  return items.slice(start, start + itemsPerPage);
}

/** The last valid zero-based page for a result count (0 when there are no results). */
export function getMaxPage(count: number, itemsPerPage: number): number {
  return Math.max(0, Math.ceil(count / itemsPerPage) - 1);
}

/** The one-based range shown under the table ("Showing 11 to 20 of 34"). */
export function getVisibleRange(
  count: number,
  page: number,
  itemsPerPage: number,
): { totalPages: number; visibleStart: number; visibleEnd: number } {
  return {
    totalPages: Math.ceil(count / itemsPerPage),
    visibleStart: count === 0 ? 0 : page * itemsPerPage + 1,
    visibleEnd: Math.min((page + 1) * itemsPerPage, count),
  };
}

export function summarizeDivergences(items: DivergenceScreenerItem[]) {
  const count = (predicate: (item: DivergenceScreenerItem) => boolean) => items.filter(predicate).length;
  return {
    regular: count((item) => item.type === 'regular'),
    hidden: count((item) => item.type === 'hidden'),
    aggressive: count((item) => item.strategy_type === 'BULLISH_AGGRESSIVE'),
    confirmed: count((item) => item.strategy_type === 'BULLISH_CONFIRMED'),
    emerging: count((item) => item.strategy_type === 'BULLISH_EMERGING'),
    invalidated: count((item) => item.is_invalidated === true),
    oversold: count((item) => normalizeGrade(item.grade) === 'oversold'),
  };
}

export type DivergenceSummary = ReturnType<typeof summarizeDivergences>;

export function summarizeTriangles(items: TriangleScreenerItem[]) {
  const count = (predicate: (item: TriangleScreenerItem) => boolean) => items.filter(predicate).length;
  return {
    potential: count((item) => item.state === 'potential'),
    breakout: count((item) => item.state === 'breakout'),
    bullish: count((item) => item.breakout_direction === 'bullish'),
    bearish: count((item) => item.breakout_direction === 'bearish'),
    highConfidence: count((item) => item.confidence_level === 'high'),
  };
}

export type TriangleSummary = ReturnType<typeof summarizeTriangles>;
