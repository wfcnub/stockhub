/**
 * Copy and helpers for the dashboard data-health card (#193, `GET /health/data`).
 *
 * The backend computes post-sync checks; each has a count of affected tickers (or rows, or trading
 * days for `sync_missed`), a warn/fail threshold, and up to 10 samples. Samples are ticker symbols,
 * except for `sync_missed` (index codes) and `late_macro_series` (series codes). The card shows the worst status first.
 */
import type { DataHealthCheck, DataHealthJob, DataHealthStatus } from '@/types';
import { formatDateTimeWib } from '@/lib/format';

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
  jobs: {
    label: 'Scheduled jobs',
    description: 'The latest run of each sync, backup, data job, restore test and deploy, and the free disk space.',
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
  // The same holds for text-destructive on its tint.
  fail: 'border-destructive/40 bg-destructive/10 text-red-700 dark:text-destructive',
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

/** The line under a check's count: its thresholds, or plain words for the jobs, which only ever warn. */
export function describeCount(check: Pick<DataHealthCheck, 'id' | 'count' | 'threshold'>): string {
  if (check.id === 'jobs') return check.count === 1 ? 'needs a look' : 'need a look';
  return describeThreshold(check.threshold);
}

/** "warn at 1, fail at 20" for the threshold line. */
export function describeThreshold(threshold: DataHealthCheck['threshold']): string {
  return `warn at ${threshold.warn}, fail at ${threshold.fail}`;
}

// ---- Scheduled jobs (#360) ----

/** Known jobs in display order. The key is the backend's job id. */
const JOB_LABEL: Record<string, string> = {
  'sync-jci': 'Indonesia sync',
  'sync-us': 'US sync',
  'sync-hk': 'Hong Kong sync',
  'sync-sg': 'Singapore sync',
  'sync-my': 'Malaysia sync',
  'sync-jp': 'Japan sync',
  backup: 'Backup',
  'data-jobs': 'Data jobs',
  'restore-test': 'Restore test',
  deploy: 'Deploy',
  'disk-check': 'Disk space',
};
const JOB_ORDER = Object.keys(JOB_LABEL);

/** `running` is neither good nor bad yet, so it gets no status colour. */
export type JobTone = DataHealthStatus | 'neutral';

const JOB_STATE: Record<string, { label: string; tone: JobTone }> = {
  ok: { label: 'ok', tone: 'ok' },
  running: { label: 'running', tone: 'neutral' },
  failed: { label: 'failed', tone: 'fail' },
  killed: { label: 'killed', tone: 'fail' },
  timeout: { label: 'timed out', tone: 'fail' },
  skipped_low_disk: { label: 'skipped, low disk', tone: 'warn' },
};
const DISK_STATE: Record<string, { label: string; tone: JobTone }> = {
  ok: { label: 'ok', tone: 'ok' },
  warn: { label: 'low', tone: 'warn' },
  critical: { label: 'very low', tone: 'fail' },
};
const UNKNOWN_STATE = { label: 'unknown', tone: 'warn' as const };
const MISSED_STATE = { label: 'missed', tone: 'warn' as const };

export interface JobRow {
  key: string;
  label: string;
  /** The result in plain words; it carries the meaning without the colour. */
  state: string;
  tone: JobTone;
  time: string;
}

function lookup<T>(table: Record<string, T>, key: string): T | undefined {
  return Object.hasOwn(table, key) ? table[key] : undefined;
}

/**
 * Plain-word rows for the jobs of a check: problems first, then the fixed job order. Only our own words
 * and times reach the screen: an id this UI does not know shows as "Other job" and an unknown state as
 * "unknown", so a path or host name in the data can never show.
 */
export function dataHealthJobRows(jobs: readonly DataHealthJob[] | null | undefined): JobRow[] {
  const rank = (tone: JobTone) => (tone === 'neutral' ? STATUS_RANK.ok : STATUS_RANK[tone]);
  const order = (id: string) => (JOB_ORDER.indexOf(id) + JOB_ORDER.length + 1) % (JOB_ORDER.length + 1);
  return (jobs ?? [])
    .map((job, index) => ({ row: jobRow(job, index), order: order(job.job), index }))
    .sort((a, b) => rank(a.row.tone) - rank(b.row.tone) || a.order - b.order || a.index - b.index)
    .map(({ row }) => row);
}

function jobRow(job: DataHealthJob, index: number): JobRow {
  const isDisk = job.job === 'disk-check';
  const known = lookup(isDisk ? DISK_STATE : JOB_STATE, job.state) ?? UNKNOWN_STATE;
  // A failure says more than "missed"; an old good run or a run still going does not hide a missed one.
  const missed = job.missed === true && (known.tone === 'ok' || known.tone === 'neutral');
  const state = missed ? MISSED_STATE : known;
  const base = {
    key: `${index}`,
    label: lookup(JOB_LABEL, job.job) ?? 'Other job',
    state: state.label,
    tone: state.tone,
  };
  if (missed && isDisk) {
    const lastCheck = formatDateTimeWib(job.ended_at, '');
    return { ...base, time: lastCheck ? `last check ${lastCheck}` : '' };
  }
  if (missed) {
    const lastOk = formatDateTimeWib(job.last_ok_at, '');
    return { ...base, time: lastOk ? `last good run ${lastOk}` : 'no good run yet' };
  }
  if (job.state === 'running' && !isDisk) {
    const started = formatDateTimeWib(job.started_at, '');
    return { ...base, time: started ? `since ${started}` : '' };
  }
  return { ...base, time: formatDateTimeWib(job.ended_at, '') };
}

/** The `jobs` check without any job is left out, so a backend without job data shows the card as before. */
export function visibleDataHealthChecks(checks: readonly DataHealthCheck[]): DataHealthCheck[] {
  return checks.filter((check) => check.id !== 'jobs' || check.status !== 'ok' || Boolean(check.jobs?.length));
}
