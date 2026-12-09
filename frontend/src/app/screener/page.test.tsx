import { QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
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
  api.getDivergenceScreener.mockReset().mockResolvedValue({ lookback_days: 7, count: 0, results: [] });
  api.getTriangleScreener.mockReset().mockResolvedValue({ lookback_days: 7, count: 0, results: [] });
  api.getIndexes.mockReset().mockResolvedValue([]);
});

describe('screener URL defaults', () => {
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
});
