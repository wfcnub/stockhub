/**
 * Confluence ranking (#220, API_CONTRACT `GET /signals/confluence`): URL state, query params and copy.
 * The page is a ranking aid, never a trade recommendation; the copy here says so in plain words.
 */

import type { ConfluenceItem, ConfluenceParams, ConfluenceSignal } from '@/types';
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
  /** Show only rows with an actionable 20-bar signal (#351). */
  actionableOnly: boolean;
  /** Zero-based page. */
  page: number;
}

export const DEFAULT_CONFLUENCE_STATE: ConfluenceUrlState = {
  direction: 'bullish',
  index: '',
  minTradedValue: null,
  includeExperimental: false,
  actionableOnly: false,
  page: 0,
};

/** Presets for the minimum 20-day median traded value, in rupiah. */
export const MIN_TRADED_VALUE_OPTIONS = [1e9, 1e10, 5e10, 1e11, 1e12] as const;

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
    actionableOnly: parseBooleanParam(get('actionable_only')),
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
  if (state.actionableOnly) params.set('actionable_only', 'true');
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

/** Backend `score_reason` when a ticker has only `no_edge` (or no) signals in the requested direction (#331, #340). */
export const NO_PROVEN_SIGNAL_REASON = 'no proven signal';

/** True when a row has only `no_edge` (or no) signals in the requested direction and therefore sorts last (#340). */
export function isNoProvenSignalRow(item: Pick<ConfluenceItem, 'score_reason'>): boolean {
  return item.score_reason === NO_PROVEN_SIGNAL_REASON;
}

/**
 * Filters confluence rows when "Actionable only" is active (#351).
 * A row with `actionable === true` is kept even if its legacy pooled `edge_status` is `no_edge`
 * or its legacy `score_reason` is `"no proven signal"`.
 */
export function filterConfluenceItems<T extends Pick<ConfluenceItem, 'actionable'>>(
  items: readonly T[],
  actionableOnly: boolean,
): T[] {
  if (!actionableOnly) return [...items];
  return items.filter((item) => Boolean(item.actionable));
}

/**
 * True when the current view has no ranked row (#337, #341): either no rows at all, or on the first page
 * every row has `score_reason === "no proven signal"` (those rows sort last, so page 0 having none means the view has none).
 * Actionable rows are never treated as "no proven signal".
 */
export function hasNoRankedRows(
  items: readonly Pick<ConfluenceItem, 'score_reason' | 'actionable'>[],
  page: number,
): boolean {
  if (items.length === 0) return true;
  return page === 0 && items.every((item) => !item.actionable && isNoProvenSignalRow(item));
}

/** Heading for the empty-signal state on `/confluence` (#337, #351); never calls a signal "proven". */
export function noProvenSignalsHeading(indexCode: string): string {
  return indexCode ? `Nothing actionable on ${indexCode} today` : 'Nothing actionable today';
}

/** One-line note under freshness when every signal in the requested direction lacks a decay window (#331, #341). */
export const ZERO_FRESHNESS_NOTE = 'Freshness 0: no signal has a proven decay window.';

/**
 * True when a ranked row has freshness 0 and no signal in the requested direction carries a proven decay window (#331, #336, #341).
 * Opposite-direction signals do not contribute to freshness on the backend, so they are ignored here.
 * "no proven signal" rows already show their status, so they omit this note.
 */
export function hasZeroFreshnessOnly(
  item: Pick<ConfluenceItem, 'score_reason' | 'components' | 'signals'>,
  direction: string,
): boolean {
  const directionSignals = item.signals.filter((signal) => signal.direction === direction);
  return (
    !isNoProvenSignalRow(item) &&
    item.components.freshness === 0 &&
    directionSignals.length > 0 &&
    directionSignals.every((signal) => signal.edge_window_bars === null)
  );
}
