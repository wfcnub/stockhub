import { describe, expect, it } from 'vitest';
import type { AuditStats } from '@/types';
import {
  buildVersionCompareSearchParams,
  compareVerdict,
  formatCiRange,
  formatPctDiff,
  formatPpDiff,
  parseVersionCompareUrlState,
  toVersionCompareParams,
} from './versionCompare';

function stats(overrides: Partial<AuditStats> = {}): AuditStats {
  return {
    horizon: 20,
    n: 120,
    hits: 60,
    misses: 45,
    invalidated: 15,
    pending: 0,
    win_rate: 0.5,
    win_rate_ci_low: 0.42,
    win_rate_ci_high: 0.58,
    expectancy_pct: 0.2,
    ci_low: -0.2,
    ci_high: 0.6,
    avg_mfe_pct: 4,
    avg_mae_pct: -3,
    invalidation_rate: 0.125,
    baseline_excess_pct: 0,
    baseline_excess_ci_low: -0.4,
    baseline_excess_ci_high: 0.4,
    low_sample: false,
    edge_status: 'unproven',
    market_edge_status: 'unproven',
    profit_status: 'unproven',
    actionable: false,
    info_only: false,
    ...overrides,
  };
}

describe('version compare URL state', () => {
  it('parses, normalises and round-trips', () => {
    const query = new URLSearchParams('detector=divergence&a=1.0.0&b=1.1.0&index=lq45');
    const state = parseVersionCompareUrlState((key) => query.get(key));
    expect(state).toEqual({ detector: 'divergence', versionA: '1.0.0', versionB: '1.1.0', index: 'LQ45' });
    expect(buildVersionCompareSearchParams(state)).toBe('detector=divergence&a=1.0.0&b=1.1.0&index=LQ45');
  });

  it('drops empty values and leaves versions to the backend defaults', () => {
    const state = parseVersionCompareUrlState((key) => (key === 'a' ? '  ' : null));
    expect(buildVersionCompareSearchParams(state)).toBe('');
    expect(toVersionCompareParams('divergence', state)).toEqual({ detector_id: 'divergence' });
  });
});

describe('diff formatting', () => {
  it('shows rate differences in percentage points with a real minus sign', () => {
    expect(formatPpDiff(0.07)).toBe('+7.0 pp');
    expect(formatPpDiff(-0.032)).toBe('−3.2 pp');
    expect(formatPpDiff(0)).toBe('0.0 pp');
    expect(formatPpDiff(null)).toBe('—');
  });

  it('shows percentage differences with two decimals', () => {
    expect(formatPctDiff(0.95)).toBe('+0.95%');
    expect(formatPctDiff(-0.004)).toBe('0.00%');
    expect(formatPctDiff(-1.2)).toBe('−1.20%');
    expect(formatPctDiff(undefined)).toBe('—');
  });

  it('formats a CI range only when both bounds exist', () => {
    const fmt = (v: number) => `${v}%`;
    expect(formatCiRange(-1, 2, fmt)).toBe('-1% to 2%');
    expect(formatCiRange(null, 2, fmt)).toBeNull();
  });
});

describe('compareVerdict', () => {
  it('calls a winner only when the baseline-excess CIs do not overlap', () => {
    const a = stats();
    const better = stats({ baseline_excess_pct: 0.9, baseline_excess_ci_low: 0.5, baseline_excess_ci_high: 1.3 });
    expect(compareVerdict({ a, b: better }).verdict).toBe('b_better');
    expect(compareVerdict({ a: better, b: a }).verdict).toBe('a_better');
    const close = stats({ baseline_excess_ci_low: 0.2, baseline_excess_ci_high: 1 });
    expect(compareVerdict({ a, b: close })).toEqual({
      verdict: 'overlap',
      label: 'No clear difference: the 95% CIs overlap',
    });
  });

  it('refuses to call a winner on low or empty samples or missing CIs', () => {
    const a = stats();
    expect(compareVerdict({ a, b: stats({ n: 18, low_sample: true }) }).verdict).toBe('low_sample');
    expect(compareVerdict({ a, b: stats({ n: 0 }) }).verdict).toBe('empty');
    expect(compareVerdict({ a, b: stats({ baseline_excess_ci_low: null }) }).verdict).toBe('no_ci');
  });
});
