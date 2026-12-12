import type { ShadowDetectorRow, ShadowLeaderboardParams, ShadowStatus } from '@/types';

/** Route of the live detector leaderboard (#154). */
export const SHADOW_LEADERBOARD_PATH = '/detectors/live';

/** Rolling windows offered in the UI, in calendar days. The API accepts 7-730. */
export const WINDOW_OPTIONS = [30, 90, 180, 365] as const;
export const DEFAULT_WINDOW_DAYS = 90;

export interface ShadowLeaderboardUrlState {
  index: string | null;
  windowDays: number;
}

export function parseShadowLeaderboardUrlState(get: (key: string) => string | null): ShadowLeaderboardUrlState {
  const index = get('index')?.trim().toUpperCase() || null;
  const rawWindow = Number(get('window'));
  const windowDays = (WINDOW_OPTIONS as readonly number[]).includes(rawWindow) ? rawWindow : DEFAULT_WINDOW_DAYS;
  return { index, windowDays };
}

export function buildShadowLeaderboardSearchParams(state: ShadowLeaderboardUrlState): string {
  const params = new URLSearchParams();
  if (state.index) params.set('index', state.index);
  if (state.windowDays !== DEFAULT_WINDOW_DAYS) params.set('window', String(state.windowDays));
  return params.toString();
}

export function toShadowLeaderboardParams(state: ShadowLeaderboardUrlState): ShadowLeaderboardParams {
  const params: ShadowLeaderboardParams = { window_days: state.windowDays };
  if (state.index) params.index_code = state.index;
  return params;
}

export interface ShadowStatusCopy {
  label: string;
  description: string;
}

export function shadowStatusCopy(status: ShadowStatus, minTrades: number): ShadowStatusCopy {
  switch (status) {
    case 'below_zero':
      return {
        label: 'Below zero (live)',
        description: `Average live return is below zero over at least ${minTrades} paper trades in the window. The sign of the mean, not a significance test or a verdict on the detector.`,
      };
    case 'above_zero':
      return {
        label: 'Above zero (live)',
        description: `Average live return is zero or more over at least ${minTrades} paper trades in the window. The sign of the mean, not a significance test or a validated edge.`,
      };
    case 'low_sample':
      return {
        label: 'Low sample',
        description: `Fewer than ${minTrades} live trades closed in the window. Too few to judge.`,
      };
    case 'no_live_data':
      return {
        label: 'No live data',
        description: 'No live trade closed in the window yet.',
      };
  }
}

/**
 * Return lost to seeing the signal late: graded expectancy (entry at the signal close) minus live
 * expectancy (entry at the next open after the daily scan stored it). Positive means the delay costs money.
 */
export function lagCostPct(row: Pick<ShadowDetectorRow, 'window_expectancy_pct' | 'window_graded_expectancy_pct'>) {
  const live = row.window_expectancy_pct;
  const graded = row.window_graded_expectancy_pct;
  if (live === null || graded === null || !Number.isFinite(live) || !Number.isFinite(graded)) return null;
  return graded - live;
}

/** A detector is flagged when at least this share of its live signals resolved before the live entry (#304). */
export const LATE_SHARE_FLAG = 0.5;
/** Fewer live signals than this are too few to flag: one late signal out of two says little. */
export const LATE_MIN_SIGNALS = 10;

export interface DetectionLag {
  /** Share of live signals already resolved before the live entry bar (0-1), null without live signals. */
  goneShare: number | null;
  /** Most live signals arrive too late to trade. */
  late: boolean;
}

/**
 * Detection lag of a detector (#304): `resolved_before_entry / live_signals`, flagged as mostly too
 * late from {@link LATE_SHARE_FLAG} with at least {@link LATE_MIN_SIGNALS} live signals.
 */
export function detectionLag(row: Pick<ShadowDetectorRow, 'live_signals' | 'resolved_before_entry'>): DetectionLag {
  if (!row.live_signals || row.live_signals <= 0) return { goneShare: null, late: false };
  const goneShare = Math.min(1, Math.max(0, row.resolved_before_entry / row.live_signals));
  return { goneShare, late: row.live_signals >= LATE_MIN_SIGNALS && goneShare >= LATE_SHARE_FLAG };
}

/** Average bars from the signal bar to the live entry, in the same en style as the percentages: `1.2 bars`. */
export function formatLagBars(bars: number | null | undefined): string {
  if (bars === null || bars === undefined || !Number.isFinite(bars)) return 'no live entries';
  return `avg ${bars.toFixed(1)} bars to entry`;
}

export interface ShadowSummary {
  detectors: number;
  belowZero: number;
  aboveZero: number;
  thin: number;
  liveTrades: number;
}

export function summarizeShadow(rows: ShadowDetectorRow[]): ShadowSummary {
  return {
    detectors: rows.length,
    belowZero: rows.filter((r) => r.status === 'below_zero').length,
    aboveZero: rows.filter((r) => r.status === 'above_zero').length,
    thin: rows.filter((r) => r.status === 'low_sample' || r.status === 'no_live_data').length,
    liveTrades: rows.reduce((sum, r) => sum + r.window_trades, 0),
  };
}

/** SVG polyline points of an equity curve inside a width x height box (y grows downward). */
export function sparklinePoints(values: number[], width: number, height: number, pad = 1): string {
  if (values.length === 0) return '';
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const step = values.length > 1 ? (width - pad * 2) / (values.length - 1) : 0;
  return values
    .map((v, i) => {
      const x = values.length > 1 ? pad + i * step : width / 2;
      const y = max === min ? height / 2 : pad + (1 - (v - min) / span) * (height - pad * 2);
      return `${round(x)},${round(y)}`;
    })
    .join(' ');
}

const round = (n: number) => Math.round(n * 10) / 10;
