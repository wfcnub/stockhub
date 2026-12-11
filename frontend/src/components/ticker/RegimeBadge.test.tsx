import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { MarketRegimeResponse } from '@/types';
import { ApiError } from '@/lib/api';
import { RegimeBadge } from './RegimeBadge';

const getMarketRegimeMock = vi.fn();

vi.mock('@/lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/api')>();
  return { ...actual, getMarketRegime: (...args: unknown[]) => getMarketRegimeMock(...args) };
});

const REGIME: MarketRegimeResponse = {
  index_code: 'JCI',
  regime_version: '1.0.0',
  validated: false,
  latest: {
    date: '2026-12-09',
    state: 'bull',
    raw_state: 'bull',
    close: 7350.12,
    sma200: 7101.4,
    sma50_slope: 41.2,
    vol_pct: 38.5,
    breadth: 0.56,
  },
  history: [
    {
      date: '2026-12-05',
      state: 'neutral',
      raw_state: 'bull',
      close: 7300,
      sma200: 7100,
      sma50_slope: 30,
      vol_pct: 40,
      breadth: 0.52,
    },
    {
      date: '2026-12-08',
      state: 'bull',
      raw_state: 'bull',
      close: 7320,
      sma200: 7100,
      sma50_slope: 35,
      vol_pct: 39,
      breadth: 0.55,
    },
    {
      date: '2026-12-09',
      state: 'bull',
      raw_state: 'bull',
      close: 7350.12,
      sma200: 7101.4,
      sma50_slope: 41.2,
      vol_pct: 38.5,
      breadth: 0.56,
    },
  ],
};

function renderBadge(indexCode: string | null) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <RegimeBadge indexCode={indexCode} />
    </QueryClientProvider>,
  );
}

describe('RegimeBadge', () => {
  beforeEach(() => {
    getMarketRegimeMock.mockReset();
  });

  it('shows the home index state and since when it holds', async () => {
    getMarketRegimeMock.mockResolvedValue(REGIME);
    renderBadge('jci');

    const badge = await screen.findByTestId('regime-badge');
    expect(badge).toHaveAttribute('data-regime', 'bull');
    expect(badge).toHaveTextContent('JCI · Bull');
    expect(badge).toHaveTextContent('since 08 Dec 2026');
    expect(badge).toHaveAccessibleName(/Display only, not validated/);
    expect(getMarketRegimeMock).toHaveBeenCalledWith({ index_code: 'JCI' }, expect.anything());
  });

  it('renders nothing for an index without a regime yet (404)', async () => {
    getMarketRegimeMock.mockRejectedValue(new ApiError('index SP500 is not onboarded yet', 404));
    const { container } = renderBadge('SP500');
    await vi.waitFor(() => expect(getMarketRegimeMock).toHaveBeenCalled());
    await vi.waitFor(() => expect(container.querySelector('[data-slot="skeleton"]')).toBeNull());
    expect(container).toBeEmptyDOMElement();
  });

  it('says the regime is unavailable on other errors', async () => {
    getMarketRegimeMock.mockRejectedValue(new ApiError('boom', 500));
    renderBadge('JCI');
    expect(await screen.findByTestId('regime-badge-error')).toHaveTextContent('JCI regime unavailable');
  });

  it('asks nothing without a home index', () => {
    const { container } = renderBadge(null);
    expect(container).toBeEmptyDOMElement();
    expect(getMarketRegimeMock).not.toHaveBeenCalled();
  });
});
