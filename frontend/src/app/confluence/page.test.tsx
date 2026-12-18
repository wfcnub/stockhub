import { QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { createQueryClient } from '@/components/providers/QueryProvider';
import { TooltipProvider } from '@/components/ui/tooltip';
import type { ConfluenceItem, ConfluenceResponse } from '@/types';

const nav = vi.hoisted(() => ({ replace: vi.fn(), search: '' }));
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: nav.replace, push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(nav.search),
  usePathname: () => '/confluence',
}));

const api = vi.hoisted(() => ({
  getConfluence: vi.fn(),
  getIndexes: vi.fn(),
}));
vi.mock('@/lib/api', async (importOriginal) => ({ ...(await importOriginal<object>()), ...api }));

import ConfluencePage from './page';

function makeItem(overrides: Partial<ConfluenceItem> = {}): ConfluenceItem {
  return {
    symbol: 'GOTO',
    index_code: 'LQ45',
    sector: 'Technology',
    score: null,
    score_reason: 'no proven signal',
    agreement_count: 0,
    market_wide_move: null,
    components: { edge: 0, agreement: 0.5, freshness: 0, liquidity: 1, fundamentals: 0.2 },
    median_traded_value_20d: 6.4e11,
    signals: [
      {
        event_id: 1,
        detector_id: 'divergence',
        detector_version: '1.0.0',
        strategy_id: 'BULLISH_HIDDEN',
        direction: 'bullish',
        sub_type: 'hidden',
        signal_date: '2026-12-08',
        age_bars: 2,
        edge_status: 'no_edge',
        edge_window_bars: null,
        half_edge_bars: null,
        market_edge_status: 'unproven',
        profit_status: 'unproven',
        actionable: false,
        info_only: false,
        same_day_count: 1,
        same_day_share: 0.001,
        market_wide: false,
      },
    ],
    missing: [],
    low_sample: false,
    actionable: false,
    ...overrides,
  };
}

function makeResponse(items: ConfluenceItem[], total = items.length): ConfluenceResponse {
  return {
    as_of: '2026-12-10',
    direction: 'bullish',
    horizon_bars: 20,
    weights: { edge: 0.4, agreement: 0.2, freshness: 0.2, liquidity: 0.1, fundamentals: 0.1 },
    total,
    limit: 50,
    offset: 0,
    items,
  };
}

function renderPage(search = '') {
  nav.search = search;
  const queryClient = createQueryClient();
  return render(
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <ConfluencePage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe('ConfluencePage empty state and unvalidated ranking (#337, #341)', () => {
  beforeEach(() => {
    nav.replace.mockReset();
    api.getConfluence.mockReset();
    api.getIndexes.mockReset().mockResolvedValue([{ id: 1, code: 'LQ45', name: 'LQ45', is_active: true }]);
  });

  it('labels the experimental toggle as unvalidated, shows Ranking not validated without weights, and shows neutral no-ranked wording when no rows exist', async () => {
    api.getConfluence.mockResolvedValue(makeResponse([]));
    renderPage('index_code=LQ45');

    const notice = await screen.findByTestId('confluence-no-scored-notice');
    expect(notice).toHaveTextContent('No ranked signals on LQ45 right now');
    expect(notice).not.toHaveTextContent(/actionable/i);
    expect(screen.queryByTestId('confluence-no-proven-edge-notice')).not.toBeInTheDocument();
    expect(screen.getByTestId('confluence-not-validated')).toHaveTextContent('Ranking not validated');
    expect(screen.queryByText(/Weights:/)).not.toBeInTheDocument();
    expect(screen.getByRole('switch', { name: 'Include experimental signals (unvalidated)' })).toBeInTheDocument();
    expect(screen.getByRole('switch', { name: 'Actionable only' })).toBeInTheDocument();
  });

  it('uses neutral wording for All indexes when every row on page 1 has score_reason "no proven signal", without stacking noProvenEdge', async () => {
    api.getConfluence.mockResolvedValue(makeResponse([makeItem()]));
    renderPage('');

    const notice = await screen.findByTestId('confluence-no-scored-notice');
    expect(notice).toHaveTextContent('No ranked signals right now');
    expect(notice).not.toHaveTextContent(/actionable/i);
    expect(notice).toHaveTextContent('only no-edge signals');
    expect(screen.queryByTestId('confluence-no-proven-edge-notice')).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'GOTO' })).toBeInTheDocument();
  });

  it('shows a neutral edge-credit notice instead of the empty notice when a ranked row exists with 0 edge, without calling any rating proven or actionable', async () => {
    api.getConfluence.mockResolvedValue(
      makeResponse([
        makeItem({ symbol: 'BBCA', score: null, score_reason: 'ranking not validated', agreement_count: 2 }),
      ]),
    );
    renderPage('');

    const notice = await screen.findByTestId('confluence-no-proven-edge-notice');
    expect(notice).toHaveTextContent('No live signal on this page has edge credit');
    expect(notice).not.toHaveTextContent(/actionable|proven/i);
    expect(screen.queryByTestId('confluence-no-scored-notice')).not.toBeInTheDocument();
    expect(screen.getByTestId('confluence-not-validated')).toHaveTextContent('Ranking not validated');
  });

  it('sends actionable_only=true to the server and shows "Nothing actionable today" when the server returns zero rows (#351)', async () => {
    api.getConfluence.mockResolvedValue(makeResponse([], 0));
    renderPage('actionable_only=true&index_code=JCI');

    const notice = await screen.findByTestId('confluence-nothing-actionable');
    expect(notice).toHaveTextContent('Nothing actionable on JCI today');
    expect(api.getConfluence).toHaveBeenCalledWith(
      expect.objectContaining({ actionable_only: true, index_code: 'JCI', limit: 50, offset: 0 }),
      expect.anything(),
    );
  });

  it('uses server total and pagination under Actionable only instead of browser-filtering a single page (#351)', async () => {
    const actionableItem = makeItem({
      symbol: 'BBCA',
      actionable: true,
      rating_market: 'IDX',
      rating_market_label: 'IDX',
      score_reason: 'no proven signal',
      agreement_count: 1,
    });
    actionableItem.signals = [
      {
        ...actionableItem.signals[0],
        edge_status: 'no_edge',
        market_edge_status: 'edge',
        profit_status: 'profitable',
        actionable: true,
        info_only: false,
        same_day_count: 1,
        same_day_share: 0.001,
        market_wide: false,
        rating_market: 'IDX',
        rating_market_label: 'IDX',
      },
    ];
    api.getConfluence.mockResolvedValue(makeResponse([actionableItem], 75));
    renderPage('actionable_only=true');

    expect(await screen.findByRole('link', { name: 'BBCA' })).toBeInTheDocument();
    expect(screen.getByText('Beats random and profitable')).toBeInTheDocument();
    expect(screen.queryByTestId('confluence-nothing-actionable')).not.toBeInTheDocument();
    expect(api.getConfluence).toHaveBeenCalledWith(
      expect.objectContaining({ actionable_only: true, limit: 50, offset: 0 }),
      expect.anything(),
    );
    expect(screen.getByText(/75 tickers/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Next/i })).not.toBeDisabled();
  });
});
