import { QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { createQueryClient } from '@/components/providers/QueryProvider';
import { TooltipProvider } from '@/components/ui/tooltip';
import { ApiError } from '@/lib/api';
import type { ShadowDetectorRow, ShadowLeaderboardResponse } from '@/types';

const nav = vi.hoisted(() => ({ replace: vi.fn(), search: '' }));
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: nav.replace, push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(nav.search),
  usePathname: () => '/detectors/live',
}));

const api = vi.hoisted(() => ({
  getDetectors: vi.fn(),
  getIndexes: vi.fn(),
  getShadowLeaderboard: vi.fn(),
}));
vi.mock('@/lib/api', async (importOriginal) => ({ ...(await importOriginal<object>()), ...api }));

import ShadowLeaderboardPage from './page';

const EMPTY_PAPER = {
  trades: 0,
  final_equity: 100,
  total_return_pct: 0,
  max_drawdown_pct: 0,
  first_entry: null,
  equity: [],
};

function row(overrides: Partial<ShadowDetectorRow>): ShadowDetectorRow {
  return {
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
    paper: EMPTY_PAPER,
    ...overrides,
  };
}

const LEADERBOARD: ShadowLeaderboardResponse = {
  as_of: '2026-12-11',
  window_days: 90,
  min_trades: 30,
  live_lag_days: 5,
  index_code: null,
  detectors: [
    row({
      detector_id: 'pocket_pivot',
      live_signals: 42,
      pending: 9,
      window_trades: 31,
      window_expectancy_pct: 0.84,
      window_graded_expectancy_pct: 1.02,
      window_index_return_pct: 0.61,
      window_excess_pct: 0.23,
      window_index_trades: 31,
      resolved_before_entry: 2,
      window_win_rate: 0.55,
      avg_lag_bars: 1,
      status: 'above_zero',
      paper: {
        trades: 28,
        final_equity: 102.3,
        total_return_pct: 2.3,
        max_drawdown_pct: -1.9,
        first_entry: '2026-09-12',
        equity: [
          { date: '2026-10-01', equity: 101, drawdown_pct: 0 },
          { date: '2026-11-01', equity: 102.3, drawdown_pct: 0 },
        ],
      },
    }),
    row({
      detector_id: 'divergence',
      live_signals: 30,
      resolved_before_entry: 18,
      window_trades: 30,
      window_expectancy_pct: -0.6,
      window_graded_expectancy_pct: -0.2,
      window_win_rate: 0.43,
      avg_lag_bars: 1.2,
      status: 'below_zero',
    }),
    row({
      detector_id: 'triangle',
      live_signals: 4,
      resolved_before_entry: 3,
      window_trades: 3,
      window_expectancy_pct: 1.5,
      status: 'low_sample',
    }),
    row({ detector_id: 'rs_breakout' }),
  ],
};

function renderPage() {
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <TooltipProvider>
        <ShadowLeaderboardPage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

// jsdom lacks the pointer-capture and scroll APIs that Radix Select calls when it opens.
Object.assign(Element.prototype, {
  hasPointerCapture: Element.prototype.hasPointerCapture ?? (() => false),
  releasePointerCapture: Element.prototype.releasePointerCapture ?? (() => undefined),
  scrollIntoView: Element.prototype.scrollIntoView ?? (() => undefined),
});

beforeEach(() => {
  nav.replace.mockReset();
  nav.search = '';
  api.getDetectors.mockResolvedValue({
    detectors: [
      { id: 'pocket_pivot', name: 'Pocket pivot' },
      { id: 'divergence', name: 'Bullish RSI divergence' },
      { id: 'triangle', name: 'Triangle patterns' },
    ],
  });
  api.getIndexes.mockResolvedValue([{ id: 2, code: 'LQ45', name: 'LQ45', is_active: true }]);
  api.getShadowLeaderboard.mockResolvedValue(LEADERBOARD);
});

describe('ShadowLeaderboardPage', () => {
  it('ranks detectors by live expectancy and notes the ones below zero', async () => {
    renderPage();

    expect(await screen.findByRole('heading', { name: '4 detectors · 64 live trades in 90 days' })).toBeInTheDocument();
    expect(api.getShadowLeaderboard).toHaveBeenCalledWith({ window_days: 90 }, expect.anything());
    expect(screen.getByTestId('shadow-meta')).toHaveTextContent('as of 11 Dec 2026');

    expect(await screen.findByTestId('shadow-below-zero-note')).toHaveTextContent(
      'Below zero (live): Bullish RSI divergence.',
    );

    const rows = screen.getAllByTestId('shadow-row');
    expect(rows.map((r) => r.dataset.status)).toEqual(['above_zero', 'below_zero', 'low_sample', 'no_live_data']);

    const pivot = within(rows[0]);
    expect(pivot.getByText('Pocket pivot')).toBeInTheDocument();
    expect(pivot.getByText('+0.84%')).toBeInTheDocument();
    expect(pivot.getByText('+1.02%')).toBeInTheDocument();
    // Lag cost: graded minus live.
    expect(pivot.getByText('+0.18%')).toBeInTheDocument();
    expect(pivot.getByText('55.0%')).toBeInTheDocument();
    expect(pivot.getByText('9 open')).toBeInTheDocument();
    // Detection lag (#304): 2 of 42 live signals resolved before entry.
    const pivotLag = pivot.getByTestId('shadow-detection-lag');
    expect(pivotLag).toHaveTextContent('5% gone before entry');
    expect(pivotLag).toHaveTextContent('avg 1.0 bars to entry');
    expect(pivotLag).toHaveAttribute('data-late', 'false');
    // 18 of 30 resolved before entry: flagged in the row and in a note above the table.
    const divergenceLag = within(rows[1]).getByTestId('shadow-detection-lag');
    expect(divergenceLag).toHaveTextContent('60% gone before entry');
    expect(divergenceLag).toHaveTextContent('Mostly too late');
    expect(divergenceLag).toHaveAttribute('data-late', 'true');
    expect(screen.getByTestId('shadow-late-note')).toHaveTextContent(
      'Mostly too late to trade: Bullish RSI divergence.',
    );
    // 3 of 4 is a high share but too few signals to flag.
    expect(within(rows[2]).getByTestId('shadow-detection-lag')).toHaveAttribute('data-late', 'false');
    expect(within(rows[3]).getByTestId('shadow-detection-lag')).toHaveTextContent('—no live entries');
    // Index return and excess over the same holding periods.
    expect(pivot.getByText('+0.61%')).toBeInTheDocument();
    expect(pivot.getByText('+0.23%')).toBeInTheDocument();
    expect(pivot.getByRole('img', { name: 'Pocket pivot paper equity, +2.30% over 28 trades' })).toBeInTheDocument();

    expect(within(rows[1]).getByText('Below zero (live)')).toBeInTheDocument();
    expect(within(rows[2]).getByText('Low sample')).toBeInTheDocument();
    // Live trades but no index level series (e.g. LQ45): say so instead of a bare dash.
    expect(within(rows[1]).getByText('No benchmark')).toBeInTheDocument();
    // Unknown detector ids fall back to the id.
    expect(within(rows[3]).getByText('rs_breakout')).toBeInTheDocument();
    expect(within(rows[3]).getByText('No trades yet')).toBeInTheDocument();
  });

  it('keeps scope and window in the URL', async () => {
    const user = userEvent.setup();
    nav.search = 'index=LQ45&window=30';
    renderPage();
    await screen.findByRole('heading', { name: /detectors ·/ });
    expect(api.getShadowLeaderboard).toHaveBeenCalledWith({ window_days: 30, index_code: 'LQ45' }, expect.anything());

    await user.click(screen.getByRole('combobox', { name: 'Rolling window' }));
    await user.click(await screen.findByRole('option', { name: '180 days' }));
    expect(nav.replace).toHaveBeenLastCalledWith('/detectors/live?index=LQ45&window=180', { scroll: false });

    await user.click(screen.getByRole('combobox', { name: 'Scope' }));
    await user.click(await screen.findByRole('option', { name: 'All markets' }));
    expect(nav.replace).toHaveBeenLastCalledWith('/detectors/live?window=30', { scroll: false });
  });

  it('shows no note when nothing is below zero', async () => {
    api.getShadowLeaderboard.mockResolvedValue({ ...LEADERBOARD, detectors: [LEADERBOARD.detectors[0]] });
    renderPage();
    await screen.findByRole('heading', { name: '1 detector · 31 live trades in 90 days' });
    expect(screen.queryByTestId('shadow-below-zero-note')).not.toBeInTheDocument();
  });

  it('explains an unknown market', async () => {
    nav.search = 'index=XYZ';
    api.getShadowLeaderboard.mockRejectedValue(new ApiError('Index XYZ not found (HTTP 404)', 404));
    renderPage();
    expect(await screen.findByText('Market not found')).toBeInTheDocument();
    expect(screen.queryByTestId('shadow-row')).not.toBeInTheDocument();
  });
});
