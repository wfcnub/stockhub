import { QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { createQueryClient } from '@/components/providers/QueryProvider';
import { TooltipProvider } from '@/components/ui/tooltip';

const nav = vi.hoisted(() => ({ replace: vi.fn(), search: '' }));
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: nav.replace, push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(nav.search),
}));

const api = vi.hoisted(() => ({
  getDivergenceScreener: vi.fn(),
  getTriangleScreener: vi.fn(),
  getIndexes: vi.fn(),
  getDetectors: vi.fn(),
  getSignalSummary: vi.fn(),
  getFundamentalsScreener: vi.fn(),
  getFundamentalsCoverage: vi.fn(),
  getFxRates: vi.fn(),
  getLatestPrice: vi.fn(),
}));
vi.mock('@/lib/api', async (importOriginal) => ({ ...(await importOriginal<object>()), ...api }));

import ScreenerPage from './page';

function renderScreener(search = '') {
  nav.search = search;
  return render(
    <QueryClientProvider client={createQueryClient()}>
      {/* The root layout provides this in the app. */}
      <TooltipProvider>
        <ScreenerPage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

function lastReplacedUrl(): string {
  return nav.replace.mock.calls.at(-1)?.[0] ?? '';
}

beforeEach(() => {
  nav.replace.mockReset();
  window.localStorage.clear();
  api.getFxRates.mockReset().mockResolvedValue({
    base: 'USD',
    date: null,
    as_of: '2026-12-09',
    source: 'yahoo',
    rates: { IDR: 16_400, SGD: 1.34 },
    dates: { IDR: '2026-12-09', SGD: '2026-12-09' },
  });
  api.getDivergenceScreener.mockReset().mockResolvedValue({ lookback_days: 7, count: 0, results: [] });
  api.getTriangleScreener.mockReset().mockResolvedValue({ lookback_days: 7, count: 0, results: [] });
  api.getIndexes.mockReset().mockResolvedValue([]);
  api.getFundamentalsScreener
    .mockReset()
    .mockResolvedValue({ total: 0, newest_as_of: null, stale_after_days: 30, results: [] });
  api.getFundamentalsCoverage.mockReset().mockResolvedValue({
    index_code: null,
    active_tickers: 0,
    with_metrics: 0,
    stale: 0,
    newest_as_of: null,
    oldest_as_of: null,
    stale_after_days: 30,
    fields: [],
  });
  api.getDetectors.mockReset().mockResolvedValue({
    detectors: [
      {
        id: 'divergence',
        name: 'Bullish RSI divergence',
        version: '1.0.0',
        description: 'Divergence detector',
        maturity: 'stable',
        directions: ['bullish'],
        sub_types: ['regular', 'hidden'],
        horizons: [5, 10, 20, 60],
        default_horizon: 20,
        bucket_keys: ['sub_type', 'grade'],
        overlay_kind: 'lines',
        default_params: {},
        track_record: null,
        strategies: [
          { id: 'BULLISH_CONFIRMED', maturity: 'stable', track_record: null },
          {
            id: 'BULLISH_AGGRESSIVE',
            maturity: 'experimental',
            track_record: {
              source: 'signal_bucket_stats',
              detector_version: '1.0.0',
              evaluated_at: '2026-12-09T10:00:00+00:00',
              horizons: {
                '20': {
                  horizon: 20,
                  n: 210,
                  hits: 88,
                  misses: 92,
                  invalidated: 30,
                  pending: 2,
                  win_rate: 0.419,
                  win_rate_ci_low: 0.354,
                  win_rate_ci_high: 0.487,
                  expectancy_pct: -1.1,
                  baseline_excess_pct: -1.35,
                  baseline_excess_ci_low: -2.1,
                  baseline_excess_ci_high: -0.6,
                  ci_low: -2.1,
                  ci_high: -0.6,
                  invalidation_rate: 0.143,
                  avg_mfe_pct: 3.1,
                  avg_mae_pct: -4.2,
                  low_sample: false,
                },
              },
            },
          },
          { id: 'BULLISH_EMERGING', maturity: 'experimental', track_record: null },
        ],
      },
      {
        id: 'triangle',
        name: 'Triangle patterns',
        version: '1.0.0',
        description: 'Triangle detector',
        maturity: 'stable',
        directions: ['bullish', 'bearish'],
        sub_types: ['ascending', 'descending', 'symmetrical'],
        horizons: [5, 10, 20, 60],
        default_horizon: 20,
        bucket_keys: ['direction', 'confidence_tier', 'volume_tier'],
        overlay_kind: 'lines',
        default_params: {},
        track_record: null,
        strategies: [
          { id: 'BREAKOUT_BULLISH', maturity: 'stable', track_record: null },
          { id: 'BREAKOUT_BEARISH', maturity: 'stable', track_record: null },
        ],
      },
    ],
  });
  api.getSignalSummary.mockReset().mockResolvedValue({
    detector_id: 'divergence',
    detector_version: '1.0.0',
    scope: 'ALL',
    bucket: { sub_type: 'regular', grade: 'neutral' },
    computed_at: '2026-12-09T10:00:00+00:00',
    stats: {
      horizon: 20,
      n: 45,
      hits: 22,
      misses: 17,
      invalidated: 6,
      pending: 1,
      win_rate: 0.489,
      win_rate_ci_low: 0.35,
      win_rate_ci_high: 0.63,
      expectancy_pct: 0.1,
      baseline_excess_pct: -0.05,
      baseline_excess_ci_low: -0.6,
      baseline_excess_ci_high: 0.5,
      ci_low: -0.92,
      ci_high: 0.82,
      invalidation_rate: 0.133,
      avg_mfe_pct: 3.8,
      avg_mae_pct: -2.9,
      low_sample: false,
    },
  });
});

describe('screener URL defaults', () => {
  it('switches to the fundamentals tab with a clean URL and keeps its parameters', async () => {
    renderScreener('?days=14');
    await waitFor(() => expect(api.getDivergenceScreener).toHaveBeenCalled());

    await userEvent.setup().click(screen.getByRole('tab', { name: 'Fundamentals' }));

    await waitFor(() => expect(lastReplacedUrl()).toBe('/screener?mode=fundamentals'));
    expect(screen.getByRole('heading', { name: 'Fundamentals screener' })).toBeInTheDocument();
  });

  it('opens the fundamentals tab from a shared link without rewriting its filters', async () => {
    renderScreener('mode=fundamentals&min_roe=15&sort=roe');

    await waitFor(() =>
      expect(api.getFundamentalsScreener).toHaveBeenCalledWith(
        expect.objectContaining({ min_roe: 15, sort: 'roe' }),
        expect.anything(),
      ),
    );
    expect(api.getDivergenceScreener).not.toHaveBeenCalled();
    expect(nav.replace).not.toHaveBeenCalled();
  });

  it('sends the market filters (#148) to the screener, keeps them in the URL and across tabs', async () => {
    renderScreener('?exchange=nasdaq&asset_class=equity');
    await waitFor(() =>
      expect(api.getDivergenceScreener).toHaveBeenCalledWith(
        7,
        expect.objectContaining({ exchange: 'NASDAQ', asset_class: 'equity' }),
        expect.anything(),
      ),
    );
    await waitFor(() => expect(lastReplacedUrl()).toBe('/screener?exchange=NASDAQ&asset_class=equity'));

    const user = userEvent.setup();
    await user.click(screen.getByRole('tab', { name: 'Triangle' }));
    await waitFor(() =>
      expect(api.getTriangleScreener).toHaveBeenCalledWith(
        7,
        expect.objectContaining({ exchange: 'NASDAQ', asset_class: 'equity' }),
        expect.anything(),
      ),
    );

    await user.click(screen.getByRole('tab', { name: 'Fundamentals' }));
    await waitFor(() =>
      expect(lastReplacedUrl()).toBe('/screener?mode=fundamentals&exchange=NASDAQ&asset_class=equity'),
    );
  });

  it('drops an unknown market from a shared link and clears a known one with "Any market"', async () => {
    renderScreener('?exchange=SGX&asset_class=bond');
    await waitFor(() =>
      expect(api.getDivergenceScreener).toHaveBeenCalledWith(
        7,
        expect.not.objectContaining({ asset_class: expect.anything() }),
        expect.anything(),
      ),
    );
    expect(screen.getByRole('combobox', { name: 'Exchange' })).toHaveTextContent('SGX (Singapore)');
    expect(screen.getByRole('combobox', { name: 'Asset class' })).toHaveTextContent('All asset classes');

    await userEvent.setup().click(screen.getByRole('button', { name: 'Any market' }));
    await waitFor(() => expect(lastReplacedUrl()).toBe('/screener'));
    expect(api.getDivergenceScreener).toHaveBeenLastCalledWith(
      7,
      expect.not.objectContaining({ exchange: expect.anything() }),
      expect.anything(),
    );
    expect(screen.queryByRole('button', { name: 'Any market' })).not.toBeInTheDocument();
  });

  it('links a non-IDX row by EXCHANGE:SYMBOL and shows its prices and value in its own currency', async () => {
    api.getDivergenceScreener.mockResolvedValue({
      lookback_days: 7,
      count: 1,
      results: [
        {
          symbol: 'AAPL',
          name: 'Apple Inc.',
          exchange: 'NASDAQ',
          currency: 'USD',
          asset_class: 'equity',
          type: 'regular',
          strategy_type: 'BULLISH_CONFIRMED',
          grade: 'neutral',
          line_style: 'dashed',
          color_hex: '#f472b6',
          p1: { timestamp: 1700000000, low: 182.4, rsi_14: 28 },
          p2: { timestamp: 1700500000, low: 179.85, rsi_14: 34 },
          signal_timestamp: 1700600000,
          confirmation_timestamp: 1700600000,
          invalidation_level: null,
          is_invalidated: false,
          action: 'Confirmed divergence setup',
          avg_traded_value_20d: 12_400_000_000,
        },
      ],
    });

    renderScreener('?exchange=NASDAQ');
    const link = await screen.findByRole('link', { name: 'AAPL' });
    expect(link).toHaveAttribute('href', '/tickers/NASDAQ%3AAAPL?mode=divergence');
    const row = within(link.closest('tr') as HTMLElement);
    expect(row.getByText('NASDAQ')).toBeInTheDocument();
    expect(row.getByText('182,40 / 28,00')).toBeInTheDocument();
    expect(row.getByText('US$ 12,40 B')).toBeInTheDocument();
  });

  it('labels min traded value in the selected exchange currency, else IDR per listing (#148)', async () => {
    const { unmount } = renderScreener();
    await waitFor(() => expect(api.getDivergenceScreener).toHaveBeenCalledTimes(1));
    expect(screen.getByText(/applied in each listing's own currency/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '500M' })).toBeInTheDocument();
    unmount();

    renderScreener('?exchange=NASDAQ');
    await waitFor(() => expect(api.getDivergenceScreener).toHaveBeenCalledTimes(2));
    expect(screen.getByText(/20-day median daily traded value in USD/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '500M' })).not.toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole('button', { name: '10M' }));
    await waitFor(() => expect(api.getDivergenceScreener).toHaveBeenCalledTimes(3));
    expect(api.getDivergenceScreener.mock.calls[2][1]).toMatchObject({
      exchange: 'NASDAQ',
      min_traded_value: 10_000_000,
    });

    // Back to any market: the USD threshold is not reused as rupiah.
    await userEvent.setup().click(screen.getByRole('button', { name: 'Any market' }));
    await waitFor(() => expect(api.getDivergenceScreener).toHaveBeenCalledTimes(4));
    expect(api.getDivergenceScreener.mock.calls[3][1].min_traded_value).toBeUndefined();
    expect(screen.getByLabelText('Min traded value (20d)')).toHaveValue('');
  });

  it('shows amounts natively, or converted to USD or IDR with /fx/rates, and remembers the choice', async () => {
    const row = (symbol: string, exchange: string, currency: string, value: number) => ({
      symbol,
      name: symbol,
      exchange,
      currency,
      asset_class: 'equity',
      type: 'regular',
      strategy_type: 'BULLISH_CONFIRMED',
      grade: 'neutral',
      line_style: 'dashed',
      color_hex: '#f472b6',
      p1: { timestamp: 1700000000, low: 100, rsi_14: 28 },
      p2: { timestamp: 1700500000, low: 99, rsi_14: 34 },
      signal_timestamp: 1700600000,
      confirmation_timestamp: 1700600000,
      invalidation_level: null,
      is_invalidated: false,
      action: 'Confirmed divergence setup',
      avg_traded_value_20d: value,
    });
    api.getDivergenceScreener.mockResolvedValue({
      lookback_days: 7,
      count: 2,
      results: [row('BBCA', 'IDX', 'IDR', 16_400_000_000_000), row('AAPL', 'NASDAQ', 'USD', 12_400_000_000)],
    });
    const user = userEvent.setup();
    const { unmount } = renderScreener();
    const rowOf = async (symbol: string) =>
      within((await screen.findByRole('link', { name: symbol })).closest('tr') as HTMLElement);

    expect((await rowOf('BBCA')).getByText('16,40 T')).toBeInTheDocument();
    expect((await rowOf('AAPL')).getByText('US$ 12,40 B')).toBeInTheDocument();
    expect(api.getFxRates).not.toHaveBeenCalled();

    await user.click(screen.getByRole('radio', { name: 'USD' }));
    expect(await (await rowOf('BBCA')).findByText('≈ US$ 1,00 B')).toHaveAttribute(
      'title',
      'Rp 16,40 T at 09 Dec 2026 rates',
    );
    expect((await rowOf('AAPL')).getByText('US$ 12,40 B')).toBeInTheDocument();
    expect(screen.getByText(/converted at daily closes of 09 Dec 2026 \(Yahoo\)/)).toBeInTheDocument();

    await user.click(screen.getByRole('radio', { name: 'IDR' }));
    expect(await (await rowOf('AAPL')).findByText('≈ Rp 203,36 T')).toBeInTheDocument();
    expect(window.localStorage.getItem('stockhub.amountCurrency')).toBe('IDR');
    unmount();

    // The choice survives a reload.
    renderScreener();
    expect(await (await rowOf('AAPL')).findByText('≈ Rp 203,36 T')).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'IDR' })).toHaveAttribute('aria-checked', 'true');
  });

  it('keeps native amounts and says so when exchange rates fail', async () => {
    window.localStorage.setItem('stockhub.amountCurrency', 'USD');
    api.getFxRates.mockRejectedValue(new Error('Not Found (HTTP 404)'));
    renderScreener();
    expect(await screen.findByText(/Exchange rates are unavailable/)).toBeInTheDocument();
  });

  it('does not write tri_right=0 (or any default) when switching to triangle mode', async () => {
    renderScreener();
    await waitFor(() => expect(api.getDivergenceScreener).toHaveBeenCalled());

    // The mode switch is a shadcn Tabs list; Radix activates a tab on pointer down, so use a real click.
    await userEvent.setup().click(screen.getByRole('tab', { name: 'Triangle' }));

    await waitFor(() => expect(api.getTriangleScreener).toHaveBeenCalled());
    await waitFor(() => expect(lastReplacedUrl()).toContain('mode=triangle'));
    expect(lastReplacedUrl()).not.toContain('tri_right');
    expect(lastReplacedUrl()).not.toContain('tri_left');
  });

  it('requests the contract default pivot_right_window of 1 when the URL has no tri_right', async () => {
    renderScreener('?mode=triangle');

    await waitFor(() => expect(api.getTriangleScreener).toHaveBeenCalled());

    const [days, params] = api.getTriangleScreener.mock.calls[0];
    expect(days).toBe(7);
    expect(params.pivot_right_window).toBe(1);
    expect(params.pivot_left_window).toBe(3);
  });

  it('keeps an explicit tri_right=0 (0 is valid) and leaves the URL as is', async () => {
    renderScreener('?mode=triangle&tri_right=0');

    await waitFor(() => expect(api.getTriangleScreener).toHaveBeenCalled());

    expect(api.getTriangleScreener.mock.calls[0][1].pivot_right_window).toBe(0);
    // The URL already matches the state (tri_right=0 is a non-default value), so it is left alone.
    expect(nav.replace).not.toHaveBeenCalled();
  });

  it('keeps explicit 0 for aggressive right-window params instead of replacing it with the default', async () => {
    renderScreener('?conf_min=1&conf_max=1&agg_min=0&agg_max=0');

    await waitFor(() => expect(api.getDivergenceScreener).toHaveBeenCalled());

    const params = api.getDivergenceScreener.mock.calls[0][1];
    expect(params.confirmed_right_min).toBe(1);
    expect(params.confirmed_right_max).toBe(1);
    expect(params.aggressive_right_min).toBe(0);
    expect(params.aggressive_right_max).toBe(0);
  });

  it('clamps confirmed_right_max below pivot_left_window for old URLs like ?pivot_left=3', async () => {
    renderScreener('?pivot_left=3');

    await waitFor(() => expect(api.getDivergenceScreener).toHaveBeenCalled());

    expect(api.getDivergenceScreener.mock.calls[0][1]).toMatchObject({
      pivot_left_window: 3,
      confirmed_right_min: 2,
      confirmed_right_max: 2,
      aggressive_right_min: 0,
      aggressive_right_max: 1,
    });
  });

  it('uses the divergence defaults when those params are missing', async () => {
    renderScreener();

    await waitFor(() => expect(api.getDivergenceScreener).toHaveBeenCalled());

    expect(api.getDivergenceScreener.mock.calls[0][1]).toMatchObject({
      pivot_left_window: 5,
      confirmed_right_min: 2,
      confirmed_right_max: 4,
      aggressive_right_min: 0,
      aggressive_right_max: 1,
      include_invalidated: false,
    });
  });

  it('forwards min_traded_value from the URL to both screeners and clears it on reset', async () => {
    renderScreener('?min_traded_value=1000000000');

    await waitFor(() => expect(api.getDivergenceScreener).toHaveBeenCalled());
    expect(api.getDivergenceScreener.mock.calls[0][1].min_traded_value).toBe(1000000000);
    expect(screen.getByLabelText('Min traded value (20d)')).toHaveValue('1000000000');

    const user = userEvent.setup();
    await user.click(screen.getByRole('tab', { name: 'Triangle' }));

    await waitFor(() => expect(api.getTriangleScreener).toHaveBeenCalled());
    expect(api.getTriangleScreener.mock.calls[0][1].min_traded_value).toBe(1000000000);
    await waitFor(() => expect(lastReplacedUrl()).toContain('min_traded_value=1000000000'));

    await user.click(screen.getByRole('button', { name: /Reset/i }));
    await waitFor(() => expect(screen.getByLabelText('Min traded value (20d)')).toHaveValue(''));
    await waitFor(() => expect(lastReplacedUrl()).not.toContain('min_traded_value'));
  });

  it('keeps partial liquidity input intact without clearing or refetching', async () => {
    renderScreener();
    await waitFor(() => expect(api.getDivergenceScreener).toHaveBeenCalledTimes(1));

    const user = userEvent.setup();
    const input = screen.getByLabelText('Min traded value (20d)');

    await user.type(input, '0.');
    expect(input).toHaveValue('0.');
    expect(api.getDivergenceScreener).toHaveBeenCalledTimes(1);

    await user.clear(input);
    await user.type(input, '1e');
    expect(input).toHaveValue('1e');
    expect(api.getDivergenceScreener).toHaveBeenCalledTimes(1);
  });

  it('triggers a single fetch after typing a multi-digit liquidity value', async () => {
    renderScreener();
    await waitFor(() => expect(api.getDivergenceScreener).toHaveBeenCalledTimes(1));

    const user = userEvent.setup();
    const input = screen.getByLabelText('Min traded value (20d)');

    await user.type(input, '500000000');
    // Immediately after typing, debounce has not fired yet.
    expect(api.getDivergenceScreener).toHaveBeenCalledTimes(1);

    await waitFor(() => expect(api.getDivergenceScreener).toHaveBeenCalledTimes(2), { timeout: 1500 });
    expect(api.getDivergenceScreener.mock.calls[1][1].min_traded_value).toBe(500000000);
  });

  it('caps oversized liquidity input at 1e18 and shows a validation hint', async () => {
    renderScreener();
    await waitFor(() => expect(api.getDivergenceScreener).toHaveBeenCalledTimes(1));

    const user = userEvent.setup();
    const input = screen.getByLabelText('Min traded value (20d)');

    await user.type(input, '2e18{Enter}');

    expect(screen.getByRole('alert')).toHaveTextContent(/1e18/i);
    await waitFor(() => expect(api.getDivergenceScreener).toHaveBeenCalledTimes(2));
    expect(api.getDivergenceScreener.mock.calls[1][1].min_traded_value).toBe(1e18);
  });

  it('supports IDR quick presets (500M / 1B / 5B), shorthand input, and validation hints on both tabs', async () => {
    renderScreener();
    await waitFor(() => expect(api.getDivergenceScreener).toHaveBeenCalledTimes(1));

    const user = userEvent.setup();
    const preset500m = screen.getByRole('button', { name: '500M' });
    await user.click(preset500m);

    await waitFor(() => expect(api.getDivergenceScreener).toHaveBeenCalledTimes(2));
    expect(api.getDivergenceScreener.mock.calls[1][1].min_traded_value).toBe(500_000_000);
    expect(preset500m).toHaveAttribute('aria-pressed', 'true');

    // Switch to Triangle tab and verify the shared liquidity filter + presets work there too
    await user.click(screen.getByRole('tab', { name: 'Triangle' }));
    await waitFor(() => expect(api.getTriangleScreener).toHaveBeenCalledTimes(1));
    expect(api.getTriangleScreener.mock.calls[0][1].min_traded_value).toBe(500_000_000);

    const input = screen.getByLabelText('Min traded value (20d)');
    await user.clear(input);
    await user.type(input, '1,000,000,000{Enter}');
    await waitFor(() => expect(api.getTriangleScreener).toHaveBeenCalledTimes(2));
    expect(api.getTriangleScreener.mock.calls[1][1].min_traded_value).toBe(1_000_000_000);

    // Bad input shows a validation message instead of silently ignoring it
    await user.clear(input);
    await user.type(input, 'not-a-number{Enter}');
    expect(screen.getByRole('alert')).toHaveTextContent(/positive IDR value/i);
  });

  it('links divergence rows to ?mode=divergence (never ?mode=triangle) and preserves audit=1', async () => {
    api.getDivergenceScreener.mockResolvedValue({
      lookback_days: 7,
      count: 1,
      results: [
        {
          symbol: 'BBCA',
          name: 'Bank Central Asia',
          type: 'regular',
          strategy_type: 'BULLISH_CONFIRMED',
          grade: 'oversold',
          line_style: 'dashed',
          color_hex: '#f472b6',
          p1: { timestamp: 1700000000, low: 9000, rsi_14: 28 },
          p2: { timestamp: 1700500000, low: 8900, rsi_14: 34 },
          signal_timestamp: 1700600000,
          confirmation_timestamp: 1700600000,
          invalidation_level: null,
          is_invalidated: false,
          action: 'Confirmed divergence setup',
        },
      ],
    });

    const { unmount } = renderScreener();
    const link = await screen.findByRole('link', { name: 'BBCA' });
    expect(link).toHaveAttribute('href', '/tickers/BBCA?mode=divergence');
    expect(link.getAttribute('href')).not.toContain('mode=triangle');
    unmount();

    renderScreener('?audit=1');
    const auditedLink = await screen.findByRole('link', { name: 'BBCA' });
    expect(auditedLink).toHaveAttribute('href', '/tickers/BBCA?mode=divergence&audit=1');
  });

  it('shows registry-driven Experimental badges, 20d avg value, compact Edge cell, and expandable similar-setup audit row', async () => {
    api.getDivergenceScreener.mockResolvedValue({
      lookback_days: 7,
      count: 1,
      results: [
        {
          symbol: 'BBRI',
          name: 'Bank Rakyat Indonesia',
          type: 'regular',
          strategy_type: 'BULLISH_AGGRESSIVE',
          grade: 'neutral',
          line_style: 'dotted',
          color_hex: '#f472b6',
          p1: { timestamp: 1700000000, low: 4800, rsi_14: 34 },
          p2: { timestamp: 1700500000, low: 4750, rsi_14: 39 },
          signal_timestamp: 1700600000,
          confirmation_timestamp: 1700600000,
          invalidation_level: 4650,
          is_invalidated: false,
          avg_traded_value_20d: 1_500_000_000,
          action: 'Potential bottom',
        },
      ],
    });

    const user = userEvent.setup();
    renderScreener();

    // Row renders 20d avg value and strategy-driven Experimental badge + worse-than-random edge cell
    await screen.findByRole('link', { name: 'BBRI' });
    expect(screen.getByText('1,50 B')).toBeInTheDocument();
    expect(screen.getAllByText('Experimental').length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText('42% / -1.4% (n=210)')).toBeInTheDocument();
    // The compact figure is the pooled strategy track record, so it says "all markets" (#324).
    expect(screen.getByText('Worse than random days · all markets')).toBeInTheDocument();

    // Expand the row to inspect similar setups from GET /signals/summary
    await user.click(screen.getByRole('button', { name: /Inspect historical edge for BBRI/i }));
    const auditPanel = await screen.findByTestId('screener-audit-row-BBRI');
    expect(auditPanel).toHaveTextContent('No measurable edge');
    expect(auditPanel).toHaveTextContent('48.9%');
    expect(api.getSignalSummary).toHaveBeenCalledWith(
      expect.objectContaining({ detector_id: 'divergence', horizon: 20, sub_type: 'regular', grade: 'neutral' }),
      expect.anything(),
    );
  });

  it("shows the row's own home-index expectancy next to its edge badge and hides it when null (#324)", async () => {
    const row = (symbol: string, expectancy_pct: number | null) => ({
      symbol,
      name: symbol,
      type: 'regular',
      strategy_type: 'BULLISH_CONFIRMED',
      grade: 'neutral',
      line_style: 'solid',
      color_hex: '#f472b6',
      p1: { timestamp: 1700000000, low: 4800, rsi_14: 34 },
      p2: { timestamp: 1700500000, low: 4750, rsi_14: 39 },
      signal_timestamp: 1700600000,
      confirmation_timestamp: 1700600000,
      invalidation_level: 4650,
      is_invalidated: false,
      avg_traded_value_20d: 1_500_000_000,
      action: 'Potential bottom',
      edge_status: 'unproven',
      expectancy_pct,
    });
    api.getDivergenceScreener.mockResolvedValue({
      lookback_days: 7,
      count: 2,
      results: [row('BBRI', -0.37), row('BBNI', null)],
    });

    const user = userEvent.setup();
    renderScreener();
    await screen.findByRole('link', { name: 'BBRI' });

    // Only BBRI has a home-index expectancy; the pooled track record never stands in for BBNI's.
    const cellAvgs = screen.getAllByTestId('edge-expectancy');
    expect(cellAvgs).toHaveLength(1);
    expect(cellAvgs[0]).toHaveTextContent('avg -0.37%');

    // The row panel badge uses the same row figure, not the all-markets bucket summary.
    await user.click(screen.getByRole('button', { name: /Inspect historical edge for BBRI/i }));
    const panel = await screen.findByTestId('screener-audit-row-BBRI');
    const panelAvg = panel.querySelector('[data-testid="edge-expectancy"]');
    expect(panelAvg).toHaveTextContent('avg -0.37%');

    await user.click(screen.getByRole('button', { name: /Inspect historical edge for BBNI/i }));
    const emptyPanel = await screen.findByTestId('screener-audit-row-BBNI');
    expect(emptyPanel.querySelector('[data-testid="edge-expectancy"]')).toBeNull();
  });

  describe('edge gate (#186)', () => {
    const divergenceRow = (symbol: string, strategy_type: string, edge_status?: string) => ({
      symbol,
      name: symbol,
      type: 'regular',
      strategy_type,
      grade: 'neutral',
      line_style: 'dashed',
      color_hex: '#f472b6',
      p1: { timestamp: 1700000000, low: 9000, rsi_14: 28 },
      p2: { timestamp: 1700500000, low: 8900, rsi_14: 34 },
      signal_timestamp: 1700600000,
      confirmation_timestamp: 1700600000,
      invalidation_level: null,
      is_invalidated: false,
      action: 'Setup',
      ...(edge_status ? { edge_status } : {}),
    });

    const triangleRow = (symbol: string, edge_status: string) => ({
      symbol,
      name: symbol,
      triangle_type: 'ascending',
      state: 'breakout',
      breakout_direction: 'bullish',
      line_style: 'solid',
      color_hex: '#000000',
      confidence_level: 'high',
      confidence_score: 80,
      upper_touch_count: 3,
      lower_touch_count: 2,
      total_touch_count: 5,
      breakout_close_count: 2,
      volume_ratio: 1.5,
      upper_line: { start_timestamp: 1, start_price: 2, end_timestamp: 3, end_price: 1 },
      lower_line: { start_timestamp: 1, start_price: 0.5, end_timestamp: 3, end_price: 0.9 },
      formation_start_timestamp: 1700000000,
      apex_timestamp: 1700900000,
      signal_timestamp: 1700600000,
      invalidation_level: 0.5,
      action: 'Breakout up',
      edge_status,
    });

    beforeEach(() => {
      api.getDivergenceScreener.mockResolvedValue({
        lookback_days: 7,
        count: 3,
        results: [
          divergenceRow('EDGE1', 'BULLISH_CONFIRMED', 'edge'),
          divergenceRow('NOEDG', 'BULLISH_AGGRESSIVE', 'no_edge'),
          divergenceRow('UNPRV', 'BULLISH_EMERGING', 'unproven'),
        ],
      });
    });

    it('hides no_edge rows by default, keeps edge and unproven, and badges the edge column', async () => {
      renderScreener();
      await screen.findByRole('link', { name: 'EDGE1' });
      expect(screen.getByRole('link', { name: 'UNPRV' })).toBeInTheDocument();
      expect(screen.queryByRole('link', { name: 'NOEDG' })).not.toBeInTheDocument();
      expect(screen.getByRole('switch', { name: /Show experimental signals/i })).not.toBeChecked();
      expect(screen.getByText('1 signal with no measured edge hidden')).toBeInTheDocument();
      expect(document.querySelector('[data-edge-status="edge"]')).not.toBeNull();
      expect(document.querySelector('[data-edge-status="unproven"]')).not.toBeNull();
      expect(document.querySelector('[data-edge-status="no_edge"]')).toBeNull();
    });

    it('shows no_edge rows with a No edge badge when toggled on and keeps the choice in the URL', async () => {
      const user = userEvent.setup();
      renderScreener();
      await screen.findByRole('link', { name: 'EDGE1' });

      await user.click(screen.getByRole('switch', { name: /Show experimental signals/i }));
      expect(await screen.findByRole('link', { name: 'NOEDG' })).toBeInTheDocument();
      expect(document.querySelector('[data-edge-status="no_edge"]')).toHaveTextContent('No edge');
      await waitFor(() => expect(lastReplacedUrl()).toContain('experimental=1'));
    });

    it('restores the opt-in from ?experimental=1', async () => {
      renderScreener('?experimental=1');
      expect(await screen.findByRole('link', { name: 'NOEDG' })).toBeInTheDocument();
      expect(screen.getByRole('switch', { name: /Show experimental signals/i })).toBeChecked();
    });

    it('never hides rows without a reported status (backend before contract v1.4.0)', async () => {
      api.getDivergenceScreener.mockResolvedValue({
        lookback_days: 7,
        count: 1,
        results: [divergenceRow('LEGCY', 'BULLISH_AGGRESSIVE')],
      });
      renderScreener();
      expect(await screen.findByRole('link', { name: 'LEGCY' })).toBeInTheDocument();
      expect(screen.getByText('No signals hidden')).toBeInTheDocument();
    });

    it('leaves triangle rows unchanged unless their own status is no_edge', async () => {
      api.getTriangleScreener.mockResolvedValue({
        lookback_days: 7,
        count: 3,
        results: [triangleRow('TEDGE', 'edge'), triangleRow('TUNPR', 'unproven'), triangleRow('TNOED', 'no_edge')],
      });
      renderScreener('?mode=triangle');
      await screen.findByRole('link', { name: 'TEDGE' });
      expect(screen.getByRole('link', { name: 'TUNPR' })).toBeInTheDocument();
      expect(screen.queryByRole('link', { name: 'TNOED' })).not.toBeInTheDocument();
    });

    it("shows a triangle row's own home-index expectancy and hides it when null (#324)", async () => {
      api.getTriangleScreener.mockResolvedValue({
        lookback_days: 7,
        count: 2,
        results: [
          { ...triangleRow('TEDGE', 'edge'), expectancy_pct: 0.64 },
          { ...triangleRow('TPOTN', 'unproven'), state: 'potential', breakout_direction: null, expectancy_pct: null },
        ],
      });
      const user = userEvent.setup();
      renderScreener('?mode=triangle');
      await screen.findByRole('link', { name: 'TEDGE' });

      const cellAvgs = screen.getAllByTestId('edge-expectancy');
      expect(cellAvgs).toHaveLength(1);
      expect(cellAvgs[0]).toHaveTextContent('avg +0.64%');

      await user.click(screen.getByRole('button', { name: /Inspect historical edge for TEDGE/i }));
      const panel = await screen.findByTestId('screener-audit-row-TEDGE');
      expect(panel.querySelector('[data-testid="edge-expectancy"]')).toHaveTextContent('avg +0.64%');

      await user.click(screen.getByRole('button', { name: /Inspect historical edge for TPOTN/i }));
      const emptyPanel = await screen.findByTestId('screener-audit-row-TPOTN');
      expect(emptyPanel.querySelector('[data-testid="edge-expectancy"]')).toBeNull();
    });

    it('Actionable only shows an actionable row even when its legacy pooled edge_status is no_edge (#351)', async () => {
      api.getDivergenceScreener.mockResolvedValue({
        lookback_days: 7,
        count: 2,
        results: [
          {
            ...divergenceRow('ACTV', 'BULLISH_AGGRESSIVE', 'no_edge'),
            market_edge_status: 'edge',
            profit_status: 'profitable',
            actionable: true,
            info_only: false,
            rating_market: 'IDX',
            rating_market_label: 'IDX',
          },
          {
            ...divergenceRow('UNPR', 'BULLISH_CONFIRMED', 'unproven'),
            market_edge_status: 'unproven',
            profit_status: 'unproven',
            actionable: false,
            info_only: false,
          },
        ],
      });

      renderScreener('?actionable=1');
      expect(await screen.findByRole('link', { name: 'ACTV' })).toBeInTheDocument();
      expect(screen.queryByRole('link', { name: 'UNPR' })).not.toBeInTheDocument();
      expect(screen.getByText('Beats random and profitable')).toBeInTheDocument();
    });

    it('shows view-specific "No actionable ... signals today" states when Actionable only matches zero rows (#351)', async () => {
      api.getTriangleScreener.mockResolvedValue({
        lookback_days: 7,
        count: 1,
        results: [
          {
            ...triangleRow('TBEAR', 'edge'),
            breakout_direction: 'bearish',
            rating_market: 'US_EQ',
            rating_market_label: 'US stocks',
            market_edge_status: 'edge',
            profit_status: 'losing',
            actionable: false,
            info_only: false,
            stock_avg_return_pct: 0.77,
          },
        ],
      });

      const user = userEvent.setup();
      const { unmount } = renderScreener('?mode=triangle');
      expect(await screen.findByRole('link', { name: 'TBEAR' })).toBeInTheDocument();
      expect(screen.getByText('Loses less than random')).toBeInTheDocument();
      expect(screen.getByTestId('stock-avg-move')).toHaveTextContent('stock avg +0.77%');

      await user.click(screen.getByRole('switch', { name: 'Actionable only' }));
      expect(await screen.findByTestId('screener-nothing-actionable')).toHaveTextContent(
        'No actionable triangle signals today',
      );
      expect(screen.queryByRole('link', { name: 'TBEAR' })).not.toBeInTheDocument();
      unmount();

      api.getDivergenceScreener.mockResolvedValue({
        lookback_days: 7,
        count: 1,
        results: [
          {
            ...divergenceRow('DLOSS', 'BULLISH_CONFIRMED', 'unproven'),
            rating_market: 'IDX',
            rating_market_label: 'IDX',
            market_edge_status: 'unproven',
            profit_status: 'unproven',
            actionable: false,
            info_only: false,
          },
        ],
      });
      renderScreener('?actionable=1');
      expect(await screen.findByTestId('screener-nothing-actionable')).toHaveTextContent(
        'No actionable divergence signals today',
      );
    });

    it('shows a truncation notice when the triangle screener hits its 500-row limit (#362)', async () => {
      const fiveHundredRows = Array.from({ length: 500 }, (_, i) => ({
        ...triangleRow(`T${String(i).padStart(4, '0')}`, 'unproven'),
        signal_timestamp: 1_765_000_000 + i,
      }));
      api.getTriangleScreener.mockResolvedValue({
        lookback_days: 7,
        count: 500,
        results: fiveHundredRows,
      });
      renderScreener('?mode=triangle');

      const notice = await screen.findByTestId('triangle-limit-notice');
      expect(notice).toHaveTextContent('The search stopped at 500 triangle results.');
      expect(notice).toHaveAttribute('role', 'status');
    });

    it('hides the truncation notice when triangle results are below 500 rows (#362)', async () => {
      api.getTriangleScreener.mockResolvedValue({
        lookback_days: 7,
        count: 2,
        results: [triangleRow('TEDGE', 'edge'), triangleRow('TUNPR', 'unproven')],
      });
      renderScreener('?mode=triangle');

      await screen.findByRole('link', { name: 'TEDGE' });
      expect(screen.queryByTestId('triangle-limit-notice')).not.toBeInTheDocument();
    });
  });

  describe('phone filters button (#362)', () => {
    it('counts the active filters, opens the filters and closes them on Apply', async () => {
      const user = userEvent.setup();
      renderScreener('?actionable=1&exchange=NASDAQ');
      const button = await screen.findByTestId('phone-filters-button');
      expect(button).toHaveTextContent('2 active');
      expect(button).toHaveAttribute('aria-expanded', 'false');

      await user.click(button);
      expect(button).toHaveAttribute('aria-expanded', 'true');

      await user.click(screen.getByRole('button', { name: /apply/i }));
      expect(button).toHaveAttribute('aria-expanded', 'false');
      expect(button).toHaveFocus();
    });

    it('counts the fundamentals filters from the URL', async () => {
      renderScreener('?mode=fundamentals&exchange=NASDAQ&min_market_cap=100');
      expect(await screen.findByTestId('phone-filters-button')).toHaveTextContent('2 active');
    });
  });
});
