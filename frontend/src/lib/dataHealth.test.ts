import { describe, expect, it } from 'vitest';
import type { DataHealthCheck } from '@/types';
import {
  dataHealthCheckCopy,
  dataHealthJobRows,
  dataHealthSampleKind,
  describeCount,
  describeThreshold,
  hiddenSampleCount,
  sortDataHealthChecks,
  visibleDataHealthChecks,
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
    const threshold = { warn: 1, fail: 999 };
    expect(describeCount({ id: 'late_macro_series', count: 1, threshold })).toBe('warn at 1, fail at 999');
    expect(describeCount({ id: 'jobs', count: 1, threshold })).toBe('needs a look');
    expect(describeCount({ id: 'jobs', count: 0, threshold })).toBe('need a look');
  });
});

describe('scheduled job rows (#360)', () => {
  const ended = '2026-12-21T17:41:00Z';
  const lines = (...jobs: Parameters<typeof dataHealthJobRows>[0] & object) =>
    dataHealthJobRows(jobs).map((row) => `${row.label}: ${row.state}${row.time ? `, ${row.time}` : ''} [${row.tone}]`);

  it.each([
    ['ok', 'ok', 'ok'],
    ['failed', 'failed', 'fail'],
    ['killed', 'killed', 'fail'],
    ['timeout', 'timed out', 'fail'],
    ['skipped_low_disk', 'skipped, low disk', 'warn'],
    ['unknown', 'unknown', 'warn'],
    ['constructor', 'unknown', 'warn'],
  ])('says %s in plain words', (state, words, tone) => {
    expect(lines({ job: 'backup', state, ended_at: ended })).toEqual([
      `Backup: ${words}, 22 Dec 2026, 00:41 WIB [${tone}]`,
    ]);
  });

  it('shows a missed run with the last good one, also while a late run is going', () => {
    const missed = { job: 'sync-us', missed: true, started_at: ended, ended_at: ended };
    const text = 'US sync: missed, last good run 22 Dec 2026, 00:41 WIB [warn]';
    expect(lines({ ...missed, state: 'ok', last_ok_at: ended })).toEqual([text]);
    expect(lines({ ...missed, state: 'running', last_ok_at: ended })).toEqual([text]);
    expect(lines({ ...missed, state: 'ok', last_ok_at: null })).toEqual(['US sync: missed, no good run yet [warn]']);
    // The failure is the more useful word.
    expect(lines({ ...missed, state: 'failed' })[0]).toContain('failed');
  });

  it('shows a running job without a status colour', () => {
    expect(lines({ job: 'deploy', state: 'running', started_at: ended })).toEqual([
      'Deploy: running, since 22 Dec 2026, 00:41 WIB [neutral]',
    ]);
  });

  it('names the disk levels', () => {
    const disk = (state: string) => lines({ job: 'disk-check', state })[0];
    expect(disk('ok')).toBe('Disk space: ok [ok]');
    expect(disk('warn')).toBe('Disk space: low [warn]');
    expect(disk('critical')).toBe('Disk space: very low [fail]');
    expect(disk('running')).toBe('Disk space: unknown [warn]');
    expect(lines({ job: 'disk-check', state: 'ok', missed: true, ended_at: ended })).toEqual([
      'Disk space: missed, last check 22 Dec 2026, 00:41 WIB [warn]',
    ]);
  });

  it('puts problems first, then keeps the job order', () => {
    const rows = dataHealthJobRows([
      { job: 'other', state: 'ok' },
      { job: 'deploy', state: 'ok' },
      { job: 'backup', state: 'unknown' },
      { job: 'sync-jci', state: 'running' },
      { job: 'data-jobs', state: 'failed' },
    ]);
    expect(rows.map((row) => row.label)).toEqual(['Data jobs', 'Backup', 'Indonesia sync', 'Deploy', 'Other job']);
  });

  it('never repeats raw ids, states or bad times from the data', () => {
    const [row] = dataHealthJobRows([{ job: '/srv/x', state: 'host-1 /var/log', ended_at: '/etc/passwd' }]);
    expect(row).toMatchObject({ label: 'Other job', state: 'unknown', time: '' });
  });

  it('leaves the jobs check out only when it has no jobs and no warning', () => {
    const ids = (jobs: DataHealthCheck) => visibleDataHealthChecks([check('a', 'ok'), jobs]).map((c) => c.id);
    expect(ids(check('jobs', 'ok'))).toEqual(['a']);
    expect(ids({ ...check('jobs', 'ok'), jobs: [] })).toEqual(['a']);
    expect(ids(check('jobs', 'warn'))).toEqual(['a', 'jobs']);
    expect(ids({ ...check('jobs', 'ok'), jobs: [{ job: 'backup', state: 'ok' }] })).toEqual(['a', 'jobs']);
    expect(dataHealthJobRows(null)).toEqual([]);
  });
});
