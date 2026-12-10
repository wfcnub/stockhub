import { QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { createQueryClient } from '@/components/providers/QueryProvider';
import type { FundamentalsCoverageResponse, FundamentalsRow } from '@/types';

const nav = vi.hoisted(() => ({ replace: vi.fn(), search: '' }));
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: nav.replace, push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(nav.search),
}));

const api = vi.hoisted(() => ({
  getFundamentalsScreener: vi.fn(),
  getFundamentalsCoverage: vi.fn(),
  getIndexes: vi.fn(),
}));
vi.mock('@/lib/api', async (importOriginal) => ({ ...(await importOriginal<object>()), ...api }));

import { FundamentalsScreener } from './FundamentalsScreener';

const DETECTORS = [
  { id: 'divergence', label: 'RSI divergence' },
  { id: 'triangle', label: 'Triangle' },
] as never;

function row(overrides: Partial<FundamentalsRow>): FundamentalsRow {
  return {
    symbol: 'BBCA',
    name: 'Bank Central Asia Tbk',
    sector: 'Financial Services',
    index_code: 'LQ45',
    exchange: 'IDX',
    currency: 'IDR',
    asset_class: 'equity',
    as_of: '2026-12-05',
    stale: false,
    pe_ratio: 22.4,
    pbv: 4.6,
    dividend_yield: 2.85,
    roe: 21.3,
    eps: 412.5,
    market_cap: 1.12e15,
    missing: [],
    last_date: '2026-12-09',
    last_close: 9875,
    avg_traded_value_20d: 7.5e11,
    active_signals: 2,
    ...overrides,
  };
}

const COVERAGE: FundamentalsCoverageResponse = {
  index_code: null,
  active_tickers: 15,
  with_metrics: 14,
  stale: 1,
  newest_as_of: '2026-12-05',
  oldest_as_of: '2026-10-31',
  stale_after_days: 30,
  fields: [
    { field: 'pe_ratio', available: 12, coverage_pct: 80 },
    { field: 'pbv', available: 14, coverage_pct: 93.3 },
    { field: 'dividend_yield', available: 6, coverage_pct: 40 },
    { field: 'roe', available: 13, coverage_pct: 86.7 },
    { field: 'eps', available: 14, coverage_pct: 93.3 },
    { field: 'market_cap', available: 14, coverage_pct: 93.3 },
  ],
};

function renderTab(search = 'mode=fundamentals') {
  nav.search = search;
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <FundamentalsScreener detectors={DETECTORS} />
    </QueryClientProvider>,
  );
}

function lastReplacedUrl(): string {
  return nav.replace.mock.calls.at(-1)?.[0] ?? '';
}

beforeEach(() => {
  nav.replace.mockReset();
  api.getFundamentalsScreener.mockReset().mockResolvedValue({
    total: 2,
    newest_as_of: '2026-12-05',
    stale_after_days: 30,
    results: [
      row({}),
      row({
        symbol: 'GOTO',
        name: 'GoTo Gojek Tokopedia Tbk',
        sector: 'Technology',
        as_of: '2026-10-31',
        stale: true,
        pe_ratio: null,
        dividend_yield: null,
        roe: -4.2,
        missing: ['pe_ratio', 'dividend_yield'],
        active_signals: 0,
      }),
    ],
  });
  api.getFundamentalsCoverage.mockReset().mockResolvedValue(COVERAGE);
  api.getIndexes.mockReset().mockResolvedValue([
    {
      id: 1,
      code: 'LQ45',
      name: 'LQ45',
      yfinance_suffix: '.JK',
      is_active: true,
      ticker_count: 45,
      created_at: null,
      last_synced_at: null,
    },
  ]);
});

describe('FundamentalsScreener', () => {
  it('requests the default sort and page and shows rows, missing values and stale data', async () => {
    renderTab();

    const rows = await screen.findAllByTestId('fundamentals-row');
    expect(api.getFundamentalsScreener).toHaveBeenCalledWith(
      { sort: 'market_cap', order: 'desc', limit: 50, offset: 0 },
      expect.anything(),
    );
    expect(rows).toHaveLength(2);
    expect(within(rows[0]).getByRole('link', { name: 'BBCA' })).toHaveAttribute('href', '/tickers/BBCA');
    expect(within(rows[0]).getByText('1.120,00 T')).toBeInTheDocument();
    expect(within(rows[0]).getByText('2')).toBeInTheDocument();

    expect(within(rows[1]).getByText('P/E missing from Yahoo Finance')).toBeInTheDocument();
    expect(within(rows[1]).getByText('2 missing')).toHaveAttribute(
      'title',
      'Missing from Yahoo Finance: P/E, Dividend yield',
    );
    expect(within(rows[1]).getByText('Stale')).toHaveAttribute('title', 'Older than 30 days');
    expect(screen.getByText('Showing 1 to 2 of 2 tickers')).toBeInTheDocument();
  });

  it('shows coverage per field and the stale count', async () => {
    renderTab();

    const fields = await screen.findByRole('list', { name: 'Coverage by field' });
    expect(within(fields).getAllByRole('listitem')).toHaveLength(6);
    expect(within(fields).getByText('40% (6)')).toBeInTheDocument();
    expect(screen.getByTestId('fundamentals-stale-count')).toHaveTextContent('1');
    expect(screen.getByText(/as of 31 Oct 2026 to 05 Dec 2026; stale after 30 days/)).toBeInTheDocument();
  });

  it('reads filters from the URL and sends them with the page as offset', async () => {
    renderTab('mode=fundamentals&index_code=LQ45&min_pe=5&max_pe=15&exclude_stale=true&page=2&page_size=25');

    await screen.findAllByTestId('fundamentals-row');
    expect(api.getFundamentalsScreener).toHaveBeenCalledWith(
      {
        index_code: 'LQ45',
        min_pe: 5,
        max_pe: 15,
        exclude_stale: true,
        sort: 'market_cap',
        order: 'desc',
        limit: 25,
        offset: 25,
      },
      expect.anything(),
    );
    expect(api.getFundamentalsCoverage).toHaveBeenCalledWith({ index_code: 'LQ45' }, expect.anything());
    expect(screen.getByLabelText('P/E minimum')).toHaveValue('5');
    expect(screen.getByLabelText('P/E maximum')).toHaveValue('15');
  });

  it('sends the market filters (#148) to the screener and coverage, and keeps them when the form applies', async () => {
    const user = userEvent.setup();
    renderTab('mode=fundamentals&exchange=NASDAQ&asset_class=equity');
    await screen.findAllByTestId('fundamentals-row');
    expect(api.getFundamentalsScreener).toHaveBeenCalledWith(
      expect.objectContaining({ exchange: 'NASDAQ', asset_class: 'equity' }),
      expect.anything(),
    );
    expect(api.getFundamentalsCoverage).toHaveBeenCalledWith(
      { exchange: 'NASDAQ', asset_class: 'equity' },
      expect.anything(),
    );

    await user.type(screen.getByLabelText('Sector'), 'Technology');
    await user.click(screen.getByRole('button', { name: 'Apply' }));
    expect(nav.replace.mock.calls.at(-1)?.[0]).toBe(
      '/screener?mode=fundamentals&sector=Technology&exchange=NASDAQ&asset_class=equity',
    );
  });

  it('applies the form to the URL on submit and resets to the first page', async () => {
    const user = userEvent.setup();
    renderTab('mode=fundamentals&page=3');
    await screen.findAllByTestId('fundamentals-row');

    await user.type(screen.getByLabelText('Sector'), 'Energy');
    await user.type(screen.getByLabelText('Dividend yield minimum'), '4,5');
    await user.type(screen.getByLabelText('Market cap minimum'), '10T');
    await user.click(screen.getByRole('switch', { name: 'Hide stale fundamentals' }));
    await user.click(screen.getByRole('button', { name: 'Apply' }));

    expect(lastReplacedUrl()).toBe(
      '/screener?mode=fundamentals&sector=Energy&min_dividend_yield=4.5&min_market_cap=10000000000000&exclude_stale=true',
    );
  });

  it('stops a range whose minimum is above its maximum before calling the API', async () => {
    const user = userEvent.setup();
    renderTab();
    await screen.findAllByTestId('fundamentals-row');

    await user.type(screen.getByLabelText('P/BV minimum'), '3');
    await user.type(screen.getByLabelText('P/BV maximum'), '1');
    await user.click(screen.getByRole('button', { name: 'Apply' }));

    expect(screen.getByRole('alert')).toHaveTextContent('P/BV: the minimum is above the maximum.');
    expect(nav.replace).not.toHaveBeenCalled();
  });

  it('rejects text in a ratio box', async () => {
    const user = userEvent.setup();
    renderTab();
    await screen.findAllByTestId('fundamentals-row');

    await user.type(screen.getByLabelText('ROE minimum'), 'high');
    await user.click(screen.getByRole('button', { name: 'Apply' }));

    expect(screen.getByRole('alert')).toHaveTextContent('ROE: enter a number, or leave it empty.');
    expect(nav.replace).not.toHaveBeenCalled();
  });

  it('sorts on the server from the column headers and reports the order', async () => {
    const user = userEvent.setup();
    renderTab('mode=fundamentals&sort=pe_ratio');
    await screen.findAllByTestId('fundamentals-row');

    expect(screen.getByRole('columnheader', { name: /^P\/E/ })).toHaveAttribute('aria-sort', 'descending');
    expect(screen.getByRole('columnheader', { name: /Mkt cap/ })).toHaveAttribute('aria-sort', 'none');
    expect(screen.getByRole('columnheader', { name: 'Signals' })).not.toHaveAttribute('aria-sort');

    await user.click(screen.getByRole('button', { name: 'P/E' }));
    expect(lastReplacedUrl()).toBe('/screener?mode=fundamentals&sort=pe_ratio&order=asc');

    await user.click(screen.getByRole('button', { name: 'Ticker' }));
    expect(lastReplacedUrl()).toBe('/screener?mode=fundamentals&sort=symbol&order=asc');
  });

  it('moves back to the last page when the URL page is past the results', async () => {
    renderTab('mode=fundamentals&page=9');

    await waitFor(() => expect(lastReplacedUrl()).toBe('/screener?mode=fundamentals'));
  });

  it('says so when nothing matches, and shows API errors', async () => {
    api.getFundamentalsScreener.mockResolvedValueOnce({
      total: 0,
      newest_as_of: null,
      stale_after_days: 30,
      results: [],
    });
    renderTab();
    expect(await screen.findByText(/No tickers match these filters/)).toBeInTheDocument();
    expect(screen.getByText('0 tickers shown')).toBeInTheDocument();
  });

  it('shows the API error message', async () => {
    api.getFundamentalsScreener.mockRejectedValue(new Error('min_pe cannot be greater than max_pe'));
    renderTab();
    expect(await screen.findByText('Failed to load fundamentals')).toBeInTheDocument();
    expect(screen.getByText('min_pe cannot be greater than max_pe')).toBeInTheDocument();
  });

  it('disables the detector choice when asking for tickers without signals', async () => {
    const user = userEvent.setup();
    renderTab('mode=fundamentals&has_active_signal=false');
    await screen.findAllByTestId('fundamentals-row');

    expect(screen.getByRole('combobox', { name: 'Signal detector' })).toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'Reset' }));
    expect(lastReplacedUrl()).toBe('/screener?mode=fundamentals');
  });
});
