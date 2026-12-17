/**
 * Copy and helpers for the dashboard data-health card (#193, `GET /health/data`).
 *
 * The backend computes post-sync checks; each has a count of affected tickers (or rows, or trading
 * days for `sync_missed`), a warn/fail threshold, and up to 10 samples. Samples are ticker symbols,
 * except for `sync_missed` (index codes) and `late_macro_series` (series codes). The card shows the worst status first.
 */
import type { DataHealthCheck, DataHealthStatus } from '@/types';

export interface DataHealthCheckCopy {
  label: string;
  /** What a non-zero count means, in plain words. */
  description: string;
}

export const DATA_HEALTH_CHECK_COPY: Record<string, DataHealthCheckCopy> = {
  stale_bars: {
    label: 'Stale prices',
    description: 'Tickers with no new daily bar although the market traded.',
  },
  missing_sessions: {
    label: 'Missing sessions',
    description: 'Trading days absent from a ticker’s history, compared with the trading calendar.',
  },
  zero_null_ohlc: {
    label: 'Zero or empty prices',
    description: 'Bars with a zero or missing open, high, low or close.',
  },
  history_rewrites: {
    label: 'History rewrites',
    description: 'Stored closes the data provider changed after the fact by more than the allowed share.',
  },
  price_spikes: {
    label: 'Price spikes',
    description: 'One-day moves over 40% that reverse on the next bar, a sign of a bad price print.',
  },
  dividend_rewrites: {
    label: 'Dividend adjustments',
    description: 'Older prices still to be adjusted for a dividend; they need a look before any change.',
  },
  sync_missed: {
    label: 'Missed syncs',
    description: 'Trading days on which the scheduled sync did not run.',
  },
  late_macro_series: {
    label: 'Late market data',
    description: 'Currencies, commodities or index levels more than one session behind.',
  },
  obsolete_corrections: {
    label: 'Outdated price fixes',
    description: 'Our manual price corrections that the data provider has since fixed; they can be removed.',
  },
};

/** Checks whose samples are index or series codes rather than ticker symbols. */
const INDEX_SAMPLE_CHECKS = new Set(['sync_missed', 'late_macro_series']);

/** Whether a check's samples are ticker symbols (linkable to /tickers) or index/series codes. */
export function dataHealthSampleKind(id: string): 'ticker' | 'index' {
  return INDEX_SAMPLE_CHECKS.has(id) ? 'index' : 'ticker';
}

/** Copy for a check, falling back to its id for checks this UI does not know yet. */
export function dataHealthCheckCopy(id: string): DataHealthCheckCopy {
  return DATA_HEALTH_CHECK_COPY[id] ?? { label: id.replace(/_/g, ' '), description: '' };
}

export const DATA_HEALTH_STATUS_LABEL: Record<DataHealthStatus, string> = {
  ok: 'Healthy',
  warn: 'Warning',
  fail: 'Failing',
};

export const DATA_HEALTH_STATUS_CLASSES: Record<DataHealthStatus, string> = {
  // text-positive on its own 10% tint misses 4.5:1 in the light theme, so light uses a darker teal.
  ok: 'border-positive/40 bg-positive/10 text-teal-800 dark:text-positive',
  warn: 'border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300',
  fail: 'border-destructive/40 bg-destructive/10 text-destructive',
};

const STATUS_RANK: Record<DataHealthStatus, number> = { fail: 0, warn: 1, ok: 2 };

/** Failing checks first, then warnings, then healthy ones; the backend's order breaks ties. */
export function sortDataHealthChecks(checks: readonly DataHealthCheck[]): DataHealthCheck[] {
  return checks
    .map((check, index) => ({ check, index }))
    .sort((a, b) => (STATUS_RANK[a.check.status] ?? 3) - (STATUS_RANK[b.check.status] ?? 3) || a.index - b.index)
    .map(({ check }) => check);
}

/**
 * How many affected tickers the sample leaves out ("+3 more"); 0 when the sample covers the count.
 * Always 0 for checks with index-code samples: their count is trading days, not indexes.
 */
export function hiddenSampleCount(check: Pick<DataHealthCheck, 'id' | 'count' | 'sample_tickers'>): number {
  if (dataHealthSampleKind(check.id) === 'index') return 0;
  return Math.max(0, check.count - check.sample_tickers.length);
}

/** "warn at 1, fail at 20" for the threshold line. */
export function describeThreshold(threshold: DataHealthCheck['threshold']): string {
  return `warn at ${threshold.warn}, fail at ${threshold.fail}`;
}
