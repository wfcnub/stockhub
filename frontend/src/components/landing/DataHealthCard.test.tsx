import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { DataHealthResponse } from '@/types';
import { ApiError } from '@/lib/api';
import { DataHealthCard } from './DataHealthCard';

const getIndexesMock = vi.fn();
const getDataHealthMock = vi.fn();

vi.mock('@/lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/api')>();
  return {
    ...actual,
    getIndexes: (...args: unknown[]) => getIndexesMock(...args),
    getDataHealth: (...args: unknown[]) => getDataHealthMock(...args),
  };
});

const HEALTH: DataHealthResponse = {
  generated_at: '2026-12-10T11:00:00Z',
  last_run_at: '2026-12-10T10:45:00Z',
  index: null,
  status: 'fail',
  checks: [
    { id: 'stale_bars', status: 'warn', count: 3, threshold: { warn: 1, fail: 20 }, sample_tickers: ['SMGR'] },
    { id: 'missing_sessions', status: 'ok', count: 0, threshold: { warn: 1, fail: 10 }, sample_tickers: [] },
    {
      id: 'zero_null_ohlc',
      status: 'fail',
      count: 6,
      threshold: { warn: 1, fail: 5 },
      sample_tickers: ['GOTO', 'MDKA'],
      detail: 'Zero close on 2026-12-09.',
    },
    { id: 'split_adjustments', status: 'ok', count: 0, threshold: { warn: 1, fail: 2 }, sample_tickers: [] },
    { id: 'sync_missed', status: 'warn', count: 3, threshold: { warn: 1, fail: 3 }, sample_tickers: ['LQ45'] },
  ],
};

function renderCard() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <DataHealthCard />
    </QueryClientProvider>,
  );
}

describe('DataHealthCard (#193)', () => {
  beforeEach(() => {
    getIndexesMock.mockResolvedValue([]);
    getDataHealthMock.mockReset();
  });

  it('shows the overall status and lists failing checks first, with samples and thresholds', async () => {
    getDataHealthMock.mockResolvedValue(HEALTH);
    renderCard();

    const list = await screen.findByRole('list', { name: 'Data checks' });
    const rows = within(list).getAllByTestId('data-health-check');
    expect(rows.map((row) => row.querySelector('p')?.textContent)).toEqual([
      'Zero or empty prices',
      'Stale prices',
      'Missed syncs',
      'Missing sessions',
      'split adjustments',
    ]);
    expect(getDataHealthMock).toHaveBeenCalledWith(null, expect.anything());

    const region = screen.getByRole('region', { name: 'Data health' });
    expect(within(region).getAllByText('Failing')[0]).toHaveAttribute('data-health-status', 'fail');
    expect(within(rows[0]).getByText('Zero close on 2026-12-09.')).toBeInTheDocument();
    expect(within(rows[0]).getByText('warn at 1, fail at 5')).toBeInTheDocument();
    expect(within(rows[0]).getByRole('link', { name: 'GOTO' })).toHaveAttribute('href', '/tickers/GOTO');
    expect(within(rows[0]).getByText('+4 more')).toBeInTheDocument();
    expect(within(rows[1]).getByText('+2 more')).toBeInTheDocument();
    expect(screen.getByText(/last sync 10 Dec 2026, 17:45 WIB/)).toBeInTheDocument();

    // sync_missed samples are index codes: plain text, no ticker link, no "+N more" (count is days).
    expect(within(rows[2]).getByText('LQ45')).toBeInTheDocument();
    expect(within(rows[2]).queryByRole('link')).not.toBeInTheDocument();
    expect(within(rows[2]).queryByText(/more$/)).not.toBeInTheDocument();
  });

  it('lists the scheduled jobs in words, without the raw detail (#360)', async () => {
    const jobs = {
      id: 'jobs',
      status: 'warn' as const,
      count: 1,
      threshold: { warn: 1, fail: 3 },
      sample_tickers: [],
      detail: 'raw text',
      jobs: [
        { job: 'backup', state: 'ok', ended_at: '2026-12-21T17:41:00Z' },
        { job: 'sync-us', state: 'ok', missed: true },
      ],
    };
    getDataHealthMock.mockResolvedValue({ ...HEALTH, checks: [...HEALTH.checks, jobs] });
    renderCard();

    const list = await screen.findByRole('list', { name: 'Scheduled jobs' });
    expect(
      within(list)
        .getAllByTestId('data-health-job')
        .map((row) => row.textContent),
    ).toEqual(['US sync:missedno good run yet', 'Backup:ok22 Dec 2026, 00:41 WIB']);
    expect(screen.queryByText('raw text')).not.toBeInTheDocument();
  });

  it('looks as before when the backend has no job data (#360)', async () => {
    getDataHealthMock.mockResolvedValue(HEALTH);
    const before = renderCard();
    await screen.findByRole('list', { name: 'Data checks' });
    const html = before.container.innerHTML;
    before.unmount();

    const empty = { id: 'jobs', status: 'ok' as const, count: 0, threshold: { warn: 1, fail: 3 }, sample_tickers: [] };
    getDataHealthMock.mockResolvedValue({ ...HEALTH, checks: [...HEALTH.checks, { ...empty, jobs: [] }] });
    const after = renderCard();
    await screen.findByRole('list', { name: 'Data checks' });
    const strip = (text: string) => text.replace(/(id|for|aria-controls)="[^"]*"/g, '');
    expect(strip(after.container.innerHTML)).toBe(strip(html));
    expect(screen.queryByText('Scheduled jobs')).not.toBeInTheDocument();
  });

  it('says the checks are not available yet when the backend has no /health/data', async () => {
    getDataHealthMock.mockRejectedValue(new ApiError('Not Found (HTTP 404)', 404));
    renderCard();

    expect(await screen.findByText(/This backend does not run data checks yet/)).toBeInTheDocument();
    expect(screen.queryByText('Failed to load data health')).not.toBeInTheDocument();
  });

  it('shows other errors as an error notice', async () => {
    getDataHealthMock.mockRejectedValue(new ApiError('Backend unavailable (HTTP 502)', 502));
    renderCard();

    expect(await screen.findByText('Failed to load data health')).toBeInTheDocument();
    expect(screen.getByText('Backend unavailable (HTTP 502)')).toBeInTheDocument();
  });
});
