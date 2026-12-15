import type { SeriesMarker, Time } from 'lightweight-charts';
import type { ChartThemeColors } from '@/lib/chartTheme';
import { currencyPrefix, formatDate, formatNumber, formatPrice } from '@/lib/format';
import type {
  CalendarEventItem,
  CalendarEventKind,
  CorporateActionItem,
  MarketRegimeResponse,
  RegimeDay,
  RegimeState,
} from '@/types';

// ============ Chart events: dividends and splits (#149) ============

/** A stored corporate action placed on the bar it applies to. */
export interface ChartEvent {
  /** The trading bar the marker sits on: the ex-date, or the first bar after it. */
  barDate: string;
  action: CorporateActionItem;
}

/** Marker ids of chart events; never a signal id, so clicks on them never pin a signal. */
export const EVENT_MARKER_PREFIX = 'ev-';

/**
 * Places actions on the visible bars. An ex-date on a non-trading day moves to the next bar; actions
 * before the first bar or after the last one are left out. `barDates` must be sorted ascending.
 */
export function placeChartEvents(actions: readonly CorporateActionItem[], barDates: readonly string[]): ChartEvent[] {
  if (barDates.length === 0) return [];
  const first = barDates[0];
  const last = barDates[barDates.length - 1];
  const placed: ChartEvent[] = [];
  for (const action of actions) {
    if (action.ex_date < first || action.ex_date > last) continue;
    const barDate = barDates[lowerBound(barDates, action.ex_date)];
    if (barDate) placed.push({ barDate, action });
  }
  return placed.sort(
    (a, b) => a.barDate.localeCompare(b.barDate) || a.action.action_type.localeCompare(b.action.action_type),
  );
}

function lowerBound(sorted: readonly string[], target: string): number {
  let lo = 0;
  let hi = sorted.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (sorted[mid] < target) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

/** Split ratio as old:new shares: 5 -> "1:5", 0.1 -> "10:1" (a reverse split). */
export function formatSplitRatio(value: number): string {
  if (!Number.isFinite(value) || value <= 0) return '-';
  if (value >= 1) return `1:${formatNumber(value, 2)}`;
  return `${formatNumber(1 / value, 2)}:1`;
}

/** One-line description, for the readout and the marker tooltip. */
export function describeChartEvent(action: CorporateActionItem, currency?: string | null): string {
  if (action.action_type === 'dividend') {
    return `Ex-dividend ${currencyPrefix(currency)} ${formatPrice(action.value, currency)} per share`;
  }
  const base = `Split ${formatSplitRatio(action.value)}`;
  return action.history === 'unadjusted' ? `${base} · older prices not rescaled yet` : base;
}

/** Markers for the candle series: D above the bar for dividends, S for splits. */
export function buildEventMarkers(
  events: readonly ChartEvent[],
  themeColors: Pick<ChartThemeColors, 'macd' | 'signalAggressive'>,
): SeriesMarker<Time>[] {
  return events.map((event, index) => {
    const isDividend = event.action.action_type === 'dividend';
    return {
      id: `${EVENT_MARKER_PREFIX}${index}`,
      time: event.barDate as Time,
      position: 'aboveBar',
      shape: isDividend ? 'circle' : 'square',
      color: isDividend ? themeColors.macd : themeColors.signalAggressive,
      size: 1,
      text: isDividend ? 'D' : 'S',
    };
  });
}

// ============ Calendar events: earnings and central-bank meetings (#283) ============

/** A calendar date placed on the bar it applies to. */
export interface CalendarChartEvent {
  /** The event date, or the first bar after it when that day had no trading. */
  barDate: string;
  event: CalendarEventItem;
}

export const CALENDAR_KIND_LABELS: Record<CalendarEventKind, string> = {
  earnings: 'Earnings',
  fomc: 'FOMC decision',
  boj: 'BoJ policy decision',
  bi_rdg: 'BI board decision',
};

/** One letter per kind, drawn on the marker and repeated in the legend. */
export const CALENDAR_KIND_LETTERS: Record<CalendarEventKind, string> = {
  earnings: 'E',
  fomc: 'F',
  boj: 'J',
  bi_rdg: 'B',
};

/** Same placement rule as dividends: a date on a non-trading day moves to the next bar; outside the bars it is left out. */
export function placeCalendarEvents(
  events: readonly CalendarEventItem[],
  barDates: readonly string[],
): CalendarChartEvent[] {
  if (barDates.length === 0) return [];
  const first = barDates[0];
  const last = barDates[barDates.length - 1];
  const placed: CalendarChartEvent[] = [];
  for (const event of events) {
    if (event.event_date < first || event.event_date > last) continue;
    const barDate = barDates[lowerBound(barDates, event.event_date)];
    if (barDate) placed.push({ barDate, event });
  }
  return placed.sort((a, b) => a.barDate.localeCompare(b.barDate) || a.event.kind.localeCompare(b.event.kind));
}

/** One-line description, for the readout. */
export function describeCalendarEvent(event: CalendarEventItem): string {
  if (event.kind === 'earnings') return event.status === 'reported' ? 'Earnings (reported)' : 'Earnings (scheduled)';
  const label = CALENDAR_KIND_LABELS[event.kind];
  return event.starts_on && event.starts_on !== event.event_date
    ? `${label} (meeting ${formatDate(event.starts_on)} to ${formatDate(event.event_date)})`
    : label;
}

/** Markers below the bar (dividends and splits sit above): a circle for earnings, a square for meetings. */
export function buildCalendarMarkers(
  events: readonly CalendarChartEvent[],
  themeColors: Pick<ChartThemeColors, 'macdSignal' | 'muted'>,
): SeriesMarker<Time>[] {
  return events.map(({ barDate, event }, index) => {
    const isEarnings = event.kind === 'earnings';
    return {
      id: `${EVENT_MARKER_PREFIX}cal-${index}`,
      time: barDate as Time,
      position: 'belowBar',
      shape: isEarnings ? 'circle' : 'square',
      color: isEarnings ? themeColors.macdSignal : themeColors.muted,
      size: 1,
      text: CALENDAR_KIND_LETTERS[event.kind],
    };
  });
}

/** The next earnings date and the next meeting after `afterDate` (the last bar), for a line under the chart. */
export function upcomingCalendarEvents(
  events: readonly CalendarEventItem[],
  afterDate: string | undefined,
): CalendarEventItem[] {
  if (!afterDate) return [];
  const later = events
    .filter((event) => event.event_date > afterDate)
    .sort((a, b) => a.event_date.localeCompare(b.event_date));
  const earnings = later.find((event) => event.kind === 'earnings');
  const meeting = later.find((event) => event.kind !== 'earnings');
  return [earnings, meeting].filter((event): event is CalendarEventItem => Boolean(event));
}

/** Lightweight Charts needs markers in time order; signal and event markers share one plugin. */
export function mergeMarkers(...groups: SeriesMarker<Time>[][]): SeriesMarker<Time>[] {
  return groups.flat().sort((a, b) => String(a.time).localeCompare(String(b.time)));
}

// ============ Market regime badge (#144, #149) ============

/** Indexes with a stored regime (API section 19). */
export const REGIME_INDEXES = new Set(['JCI', 'SP500', 'NDX', 'STI', 'HSI', 'N225', 'KLCI']);

// Mirrors the backend's EXCHANGE_BROAD_INDEX; `US` is the composite exchange of SP500/NDX/US_ETF (#142).
const REGIME_INDEX_BY_EXCHANGE: Record<string, string> = {
  IDX: 'JCI',
  US: 'SP500',
  NASDAQ: 'SP500',
  NYSE: 'SP500',
  NYSEARCA: 'SP500',
  BATS: 'SP500',
  AMEX: 'SP500',
  SGX: 'STI',
  HKEX: 'HSI',
  TSE: 'N225',
  KLSE: 'KLCI',
};

/**
 * The broad index whose regime applies to a ticker: its home index when that has a regime (JCI, SP500,
 * NDX), else the broad index of its exchange (an LQ45 stock gets JCI). Null when none applies.
 */
export function regimeIndexFor(
  ticker: { index?: string | null; exchange?: string | null } | null | undefined,
): string | null {
  if (!ticker) return null;
  const home = ticker.index?.trim().toUpperCase();
  if (home && REGIME_INDEXES.has(home)) return home;
  return REGIME_INDEX_BY_EXCHANGE[ticker.exchange?.trim().toUpperCase() ?? ''] ?? null;
}

export const REGIME_LABELS: Record<RegimeState, string> = {
  crisis: 'Crisis',
  bear: 'Bear',
  bull_volatile: 'Volatile bull',
  bull: 'Bull',
  neutral: 'Neutral',
};

export const REGIME_DESCRIPTIONS: Record<RegimeState, string> = {
  crisis: 'Very high volatility with the index below its 200-day average.',
  bear: 'Index below its 200-day average with a falling 50-day average.',
  bull_volatile: 'Index above its 200-day average, but volatility is high.',
  bull: 'Index above its 200-day average, 50-day average rising, most members above their 50-day average.',
  neutral: 'None of the other states applies.',
};

export interface RegimeSummary {
  state: RegimeState;
  asOf: string;
  /** First day of the current run of this state inside the returned history. */
  since: string;
  /** True when the run starts at the first returned day, so it began earlier. */
  sinceIsLowerBound: boolean;
  latest: RegimeDay;
  validated: boolean;
  version: string;
  indexCode: string;
}

/** The current state and since when it holds; null when no day has a state yet. */
export function summarizeRegime(response: MarketRegimeResponse | undefined): RegimeSummary | null {
  if (!response) return null;
  const history = response.history.filter((day) => day.state !== null);
  const latest = response.latest?.state ? response.latest : history[history.length - 1];
  if (!latest?.state) return null;

  const state = latest.state;
  let startIndex = history.findIndex((day) => day.date === latest.date);
  if (startIndex === -1) startIndex = history.length;
  while (startIndex > 0 && history[startIndex - 1].state === state) startIndex -= 1;
  const sinceDay = history[startIndex] ?? latest;

  return {
    state,
    asOf: latest.date,
    since: sinceDay.date,
    sinceIsLowerBound: startIndex === 0 && history.length > 0,
    latest,
    validated: response.validated,
    version: response.regime_version,
    indexCode: response.index_code,
  };
}

export function formatRegimeSince(summary: RegimeSummary): string {
  return summary.sinceIsLowerBound ? `since before ${formatDate(summary.since)}` : `since ${formatDate(summary.since)}`;
}
