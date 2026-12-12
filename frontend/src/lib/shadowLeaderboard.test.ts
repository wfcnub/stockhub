import { describe, expect, it } from 'vitest';
import type { ShadowDetectorRow } from '@/types';
import {
  DEFAULT_WINDOW_DAYS,
  buildShadowLeaderboardSearchParams,
  LATE_MIN_SIGNALS,
  detectionLag,
  formatLagBars,
  lagCostPct,
  parseShadowLeaderboardUrlState,
  shadowStatusCopy,
  sparklinePoints,
  summarizeShadow,
  toShadowLeaderboardParams,
} from './shadowLeaderboard';

const getter = (query: string) => {
  const params = new URLSearchParams(query);
  return (key: string) => params.get(key);
};

const row = (overrides: Partial<ShadowDetectorRow>): ShadowDetectorRow => ({
  detector_id: 'pocket_pivot',
  detector_version: '1.0.0',
  live_signals: 0,
  pending: 0,
  window_trades: 0,
  window_expectancy_pct: null,
  window_graded_expectancy_pct: null,
  window_index_return_pct: null,
  window_excess_pct: null,
  window_index_trades: 0,
  resolved_before_entry: 0,
  window_win_rate: null,
  avg_lag_bars: null,
  status: 'no_live_data',
  paper: { trades: 0, final_equity: 100, total_return_pct: 0, max_drawdown_pct: 0, first_entry: null, equity: [] },
  ...overrides,
});

describe('shadow leaderboard url state', () => {
  it('defaults to all markets and a 90-day window', () => {
    expect(parseShadowLeaderboardUrlState(getter(''))).toEqual({ index: null, windowDays: DEFAULT_WINDOW_DAYS });
  });

  it('reads the index and an offered window, and ignores other windows', () => {
    expect(parseShadowLeaderboardUrlState(getter('index=jci&window=180'))).toEqual({ index: 'JCI', windowDays: 180 });
    expect(parseShadowLeaderboardUrlState(getter('window=45')).windowDays).toBe(90);
  });

  it('round-trips and leaves defaults out of the URL', () => {
    expect(buildShadowLeaderboardSearchParams({ index: null, windowDays: 90 })).toBe('');
    expect(buildShadowLeaderboardSearchParams({ index: 'SP500', windowDays: 30 })).toBe('index=SP500&window=30');
  });

  it('maps to API params', () => {
    expect(toShadowLeaderboardParams({ index: null, windowDays: 90 })).toEqual({ window_days: 90 });
    expect(toShadowLeaderboardParams({ index: 'JCI', windowDays: 365 })).toEqual({
      window_days: 365,
      index_code: 'JCI',
    });
  });
});

describe('shadow leaderboard helpers', () => {
  it('describes each status with the min trade count', () => {
    expect(shadowStatusCopy('below_zero', 30).label).toBe('Below zero (live)');
    expect(shadowStatusCopy('low_sample', 12).description).toContain('Fewer than 12');
  });

  it('computes the lag cost as graded minus live', () => {
    expect(lagCostPct({ window_expectancy_pct: 0.84, window_graded_expectancy_pct: 1.02 })).toBeCloseTo(0.18);
    expect(lagCostPct({ window_expectancy_pct: null, window_graded_expectancy_pct: 1 })).toBeNull();
  });

  it('summarizes the rows', () => {
    const summary = summarizeShadow([
      row({ status: 'below_zero', window_trades: 12 }),
      row({ status: 'above_zero', window_trades: 20 }),
      row({ status: 'low_sample', window_trades: 3 }),
      row({ status: 'no_live_data' }),
    ]);
    expect(summary).toEqual({ detectors: 4, belowZero: 1, aboveZero: 1, thin: 2, liveTrades: 35 });
  });

  it('draws a sparkline inside the box', () => {
    expect(sparklinePoints([], 60, 20)).toBe('');
    expect(sparklinePoints([100], 60, 20)).toBe('30,10');
    expect(sparklinePoints([100, 110, 105], 60, 20)).toBe('1,19 30,1 59,10');
  });
});

describe('detection lag (#304)', () => {
  it('is the share of live signals resolved before entry', () => {
    expect(detectionLag({ live_signals: 40, resolved_before_entry: 10 })).toEqual({ goneShare: 0.25, late: false });
    expect(detectionLag({ live_signals: 0, resolved_before_entry: 0 })).toEqual({ goneShare: null, late: false });
  });

  it('flags a detector when at least half its signals arrive too late, with enough signals', () => {
    expect(detectionLag({ live_signals: 20, resolved_before_entry: 10 }).late).toBe(true);
    expect(detectionLag({ live_signals: 20, resolved_before_entry: 9 }).late).toBe(false);
    expect(detectionLag({ live_signals: LATE_MIN_SIGNALS - 1, resolved_before_entry: 8 }).late).toBe(false);
  });

  it('writes the average bars to entry', () => {
    expect(formatLagBars(1.24)).toBe('avg 1.2 bars to entry');
    expect(formatLagBars(null)).toBe('no live entries');
  });
});
