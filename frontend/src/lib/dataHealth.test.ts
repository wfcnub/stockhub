import { describe, expect, it } from 'vitest';
import type { DataHealthCheck } from '@/types';
import {
  dataHealthCheckCopy,
  dataHealthSampleKind,
  describeThreshold,
  hiddenSampleCount,
  sortDataHealthChecks,
} from './dataHealth';

const check = (id: string, status: DataHealthCheck['status']): DataHealthCheck => ({
  id,
  status,
  count: 0,
  threshold: { warn: 1, fail: 2 },
  sample_tickers: [],
});

describe('dataHealth helpers (#193)', () => {
  it('orders fail, warn, ok and keeps the backend order within a status', () => {
    const sorted = sortDataHealthChecks([check('a', 'ok'), check('b', 'warn'), check('c', 'fail'), check('d', 'warn')]);
    expect(sorted.map((c) => c.id)).toEqual(['c', 'b', 'd', 'a']);
  });

  it('counts tickers the sample leaves out', () => {
    expect(hiddenSampleCount({ id: 'stale_bars', count: 13, sample_tickers: Array(10).fill('X') })).toBe(3);
    expect(hiddenSampleCount({ id: 'stale_bars', count: 2, sample_tickers: ['A', 'B'] })).toBe(0);
    expect(hiddenSampleCount({ id: 'stale_bars', count: 0, sample_tickers: [] })).toBe(0);
  });

  it('treats sync_missed samples as index codes and never adds "+N more" (its count is trading days)', () => {
    expect(dataHealthSampleKind('sync_missed')).toBe('index');
    expect(dataHealthSampleKind('late_macro_series')).toBe('index');
    expect(dataHealthSampleKind('stale_bars')).toBe('ticker');
    expect(dataHealthSampleKind('new_check')).toBe('ticker');
    expect(hiddenSampleCount({ id: 'sync_missed', count: 4, sample_tickers: ['LQ45'] })).toBe(0);
  });

  it('has copy for the agreed checks and falls back to the id', () => {
    for (const id of [
      'stale_bars',
      'missing_sessions',
      'zero_null_ohlc',
      'history_rewrites',
      'sync_missed',
      'late_macro_series',
      'obsolete_corrections',
    ]) {
      expect(dataHealthCheckCopy(id).description).not.toBe('');
    }
    expect(dataHealthCheckCopy('new_check')).toEqual({ label: 'new check', description: '' });
  });

  it('describes thresholds', () => {
    expect(describeThreshold({ warn: 1, fail: 20 })).toBe('warn at 1, fail at 20');
  });
});
