/**
 * Confluence ranking (#220, API_CONTRACT `GET /signals/confluence`): URL state, query params and copy.
 * The page is a ranking aid, never a trade recommendation; the copy here says so in plain words.
 */

import type { ConfluenceComponentKey, ConfluenceItem, ConfluenceParams, ConfluenceSignal } from '@/types';
import { parseBooleanParam } from '@/lib/urlParams';

export const CONFLUENCE_PATH = '/confluence';
export const CONFLUENCE_PAGE_SIZE = 50;

export type ConfluenceDirection = 'bullish' | 'bearish';

export interface ConfluenceUrlState {
  direction: ConfluenceDirection;
  /** Index code, or `''` for all indexes. */
  index: string;
  /** Minimum 20-day median traded value in rupiah, or `null` for no minimum. */
  minTradedValue: number | null;
  includeExperimental: boolean;
  /** Zero-based page. */
  page: number;
}

export const DEFAULT_CONFLUENCE_STATE: ConfluenceUrlState = {
  direction: 'bullish',
  index: '',
  minTradedValue: null,
  includeExperimental: false,
  page: 0,
};

/** Presets for the minimum 20-day median traded value, in rupiah. */
export const MIN_TRADED_VALUE_OPTIONS = [1e9, 1e10, 5e10, 1e11, 1e12] as const;

/** Order and copy of the five score components. The fifth is "fundamentals", never "quality" (#220). */
export const CONFLUENCE_COMPONENTS: readonly { key: ConfluenceComponentKey; label: string; description: string }[] = [
  {
    key: 'edge',
    label: 'Edge',
    description: 'How the best proven strategy among its live signals ranks. Unproven or no-edge strategies score 0.',
  },
  {
    key: 'agreement',
    label: 'Agreement',
    description: 'How many detectors point the same way, minus those pointing the other way.',
  },
  {
    key: 'freshness',
    label: 'Freshness',
    description: "How young the freshest signal is against its strategy's edge window. 0 when there is no window.",
  },
  {
    key: 'liquidity',
    label: 'Liquidity',
    description: '20-day median traded value, ranked within the index.',
  },
  {
    key: 'fundamentals',
    label: 'Fundamentals',
    description: 'ROE (higher is better) and P/BV (lower is better), ranked within the sector.',
  },
];

const MISSING_LABELS: Record<string, string> = {
  liquidity: '20-day median traded value',
  roe: 'ROE',
  pbv: 'P/BV',
};

type ParamGetter = (key: string) => string | null;

export function parseConfluenceUrlState(get: ParamGetter): ConfluenceUrlState {
  const direction = get('direction') === 'bearish' ? 'bearish' : 'bullish';
  const index = (get('index_code') ?? '').trim().toUpperCase();
  const minRaw = Number(get('min_traded_value'));
  const minTradedValue = Number.isFinite(minRaw) && minRaw > 0 ? minRaw : null;
  const pageRaw = Number(get('page'));
  const page = Number.isInteger(pageRaw) && pageRaw > 1 ? pageRaw - 1 : 0;
  return {
    direction,
    index,
    minTradedValue,
    includeExperimental: parseBooleanParam(get('include_experimental')),
    page,
  };
}

/** URL query under the API's own parameter names; defaults are left out. Pages are one-based in the URL. */
export function buildConfluenceSearchParams(state: ConfluenceUrlState): string {
  const params = new URLSearchParams();
  if (state.direction !== 'bullish') params.set('direction', state.direction);
  if (state.index) params.set('index_code', state.index);
  if (state.minTradedValue !== null) params.set('min_traded_value', String(state.minTradedValue));
  if (state.includeExperimental) params.set('include_experimental', 'true');
  if (state.page > 0) params.set('page', String(state.page + 1));
  return params.toString();
}

export function toConfluenceParams(state: ConfluenceUrlState): ConfluenceParams {
  return {
    direction: state.direction,
    index_code: state.index || undefined,
    min_traded_value: state.minTradedValue ?? undefined,
    include_experimental: state.includeExperimental || undefined,
    limit: CONFLUENCE_PAGE_SIZE,
    offset: state.page * CONFLUENCE_PAGE_SIZE,
  };
}

/** Plain names for the inputs the backend could not find. */
export function describeMissing(missing: readonly string[]): string[] {
  return missing.map((key) => MISSING_LABELS[key] ?? key.replace(/_/g, ' '));
}

/** "2 bars old · edge window 20 bars", or "no edge window" when the strategy has no decay clock. */
export function describeSignalTiming(signal: Pick<ConfluenceSignal, 'age_bars' | 'edge_window_bars'>): string {
  const age = `${signal.age_bars} ${signal.age_bars === 1 ? 'bar' : 'bars'} old`;
  const window = signal.edge_window_bars === null ? 'no edge window' : `edge window ${signal.edge_window_bars} bars`;
  return `${age} · ${window}`;
}

/** Readable strategy name: `BULLISH_CONFIRMED` becomes "bullish confirmed". */
export function strategyLabel(strategyId: string): string {
  return strategyId.toLowerCase().replace(/_/g, ' ');
}

/** True when no row on the page gets any edge credit, which is the normal state until a strategy proves edge (#187). */
export function noProvenEdge(items: readonly { components: { edge: number } }[]): boolean {
  return items.every((item) => item.components.edge === 0);
}

/**
 * True when the current view has no scored row (#337): either no rows at all, or on the first page
 * every row has `score === null` (null-scored rows sort last, so page 0 having none means the view has none).
 */
export function hasNoScoredRows(items: readonly { score: number | null }[], page: number): boolean {
  if (items.length === 0) return true;
  return page === 0 && items.every((item) => item.score === null);
}

/** Heading for the empty-score state on `/confluence` (#337); neutral wording when "All indexes" is selected. */
export function noProvenSignalsHeading(indexCode: string): string {
  return indexCode ? `No proven signals on ${indexCode} right now` : 'No proven signals right now';
}

/** One-line note under the component breakdown when every signal on a scored row has freshness 0 (#331). */
export const ZERO_FRESHNESS_NOTE =
  'Freshness 0: no signal has a proven decay window; score uses agreement, liquidity and fundamentals only.';

/**
 * True when a scored row has freshness 0 and no signal in the scored direction carries a proven decay window (#331, #336).
 * Opposite-direction signals do not contribute to freshness on the backend, so they are ignored here.
 * Null-scored rows already show their `score_reason` ("no proven signal"), so they omit this note.
 */
export function hasZeroFreshnessOnly(
  item: Pick<ConfluenceItem, 'score' | 'components' | 'signals'>,
  direction: string,
): boolean {
  const scoredSignals = item.signals.filter((signal) => signal.direction === direction);
  return (
    item.score !== null &&
    item.components.freshness === 0 &&
    scoredSignals.length > 0 &&
    scoredSignals.every((signal) => signal.edge_window_bars === null)
  );
}
