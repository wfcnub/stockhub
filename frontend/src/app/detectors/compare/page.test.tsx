import { QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { createQueryClient } from '@/components/providers/QueryProvider';
import { TooltipProvider } from '@/components/ui/tooltip';
import { ApiError } from '@/lib/api';
import type { AuditStats, VersionCompareResponse } from '@/types';

const nav = vi.hoisted(() => ({ replace: vi.fn(), search: '' }));
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: nav.replace, push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(nav.search),
  usePathname: () => '/detectors/compare',
}));

const api = vi.hoisted(() => ({
  getDetectors: vi.fn(),
  getIndexes: vi.fn(),
  getVersionCompare: vi.fn(),
}));
vi.mock('@/lib/api', async (importOriginal) => ({ ...(await importOriginal<object>()), ...api }));

import DetectorVersionComparePage from './page';

function stats(horizon: number, overrides: Partial<AuditStats> = {}): AuditStats {
  return {
    horizon,
    n: 142,
    hits: 71,
    misses: 53,
    invalidated: 18,
    pending: 0,
    win_rate: 0.5,
    win_rate_ci_low: 0.42,
    win_rate_ci_high: 0.58,
    expectancy_pct: 0.15,
    ci_low: -0.25,
    ci_high: 0.55,
    avg_mfe_pct: 4.1,
    avg_mae_pct: -3.4,
    invalidation_rate: 0.127,
    baseline_excess_pct: -0.05,
    baseline_excess_ci_low: -0.45,
    baseline_excess_ci_high: 0.35,
    low_sample: false,
    edge_status: 'unproven',
    market_edge_status: 'unproven',
    profit_status: 'unproven',
    actionable: false,
    info_only: false,
    ...overrides,
  };
}

const COMPARE: VersionCompareResponse = {
  detector_id: 'divergence',
  scope: 'ALL',
  version_a: '1.0.0',
  version_b: '1.1.0',
  default_version: '1.0.0',
  versions: ['1.0.0', '1.1.0'],
  computed_at: '2026-12-09T10:00:00+00:00',
  horizons: [
    {
      horizon: 20,
      a: stats(20),
      b: stats(20, {
        n: 120,
        win_rate: 0.57,
        baseline_excess_pct: 0.9,
        baseline_excess_ci_low: 0.5,
        baseline_excess_ci_high: 1.3,
        edge_status: 'edge',
      }),
      baseline_excess_diff_pct: 0.95,
      win_rate_diff: 0.07,
    },
    {
      horizon: 60,
      a: stats(60),
      b: stats(60, { n: 18, low_sample: true, win_rate: 0.61 }),
      baseline_excess_diff_pct: 1.4,
      win_rate_diff: 0.11,
    },
  ],
};

function renderPage() {
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <TooltipProvider>
        <DetectorVersionComparePage />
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
      { id: 'divergence', name: 'Bullish RSI divergence' },
      { id: 'triangle', name: 'Triangle patterns' },
    ],
  });
  api.getIndexes.mockResolvedValue([{ id: 2, code: 'LQ45', name: 'LQ45', is_active: true }]);
  api.getVersionCompare.mockResolvedValue(COMPARE);
});

describe('DetectorVersionComparePage', () => {
  it('compares the default versions of divergence horizon by horizon', async () => {
    renderPage();

    expect(await screen.findByRole('heading', { name: 'Bullish RSI divergence: 1.0.0 vs 1.1.0' })).toBeInTheDocument();
    expect(api.getVersionCompare).toHaveBeenCalledWith({ detector_id: 'divergence' }, expect.anything());

    const h20 = screen.getByRole('region', { name: '+20 trading days' });
    expect(within(h20).getByText('Version B beat version A: the 95% CIs do not overlap')).toBeInTheDocument();
    const winRow = within(h20).getByRole('row', { name: /Win rate/ });
    expect(within(winRow).getByText('50.0%')).toBeInTheDocument();
    expect(within(winRow).getByText('57.0%')).toBeInTheDocument();
    expect(within(winRow).getByText('+7.0 pp')).toBeInTheDocument();
    const excessRow = within(h20).getByRole('row', { name: /Excess vs random entry/ });
    expect(within(excessRow).getByText('95% CI +0.50% to +1.30%')).toBeInTheDocument();
    expect(within(excessRow).getByText('+0.95%')).toBeInTheDocument();

    const h60 = screen.getByRole('region', { name: '+60 trading days' });
    expect(within(h60).getByText('Too few resolved signals to tell the versions apart')).toBeInTheDocument();
    expect(within(h60).getByText('Low sample')).toBeInTheDocument();
    expect(screen.getByText(/stats from 09 Dec 2026/)).toBeInTheDocument();
  });

  it('writes counts in en, the same as the Lab (#303)', async () => {
    api.getVersionCompare.mockResolvedValue({
      ...COMPARE,
      horizons: [{ ...COMPARE.horizons[0], a: stats(20, { n: 20556 }), b: stats(20, { n: 21790 }) }],
    });
    renderPage();
    const h20 = await screen.findByRole('region', { name: '+20 trading days' });
    const nRow = within(h20).getByRole('row', { name: /20,556/ });
    expect(nRow).toHaveTextContent('21,790');
    expect(nRow).toHaveTextContent('+1,234');
    expect(h20).not.toHaveTextContent('20.556');
  });

  it('keeps detector, versions and scope in the URL', async () => {
    const user = userEvent.setup();
    nav.search = 'detector=divergence&a=1.0.0&b=1.1.0';
    renderPage();
    await screen.findByRole('heading', { name: 'Bullish RSI divergence: 1.0.0 vs 1.1.0' });
    expect(api.getVersionCompare).toHaveBeenCalledWith(
      { detector_id: 'divergence', version_a: '1.0.0', version_b: '1.1.0' },
      expect.anything(),
    );

    await user.click(screen.getByRole('button', { name: 'Swap versions A and B' }));
    expect(nav.replace).toHaveBeenLastCalledWith('/detectors/compare?detector=divergence&a=1.1.0&b=1.0.0', {
      scroll: false,
    });

    await user.click(screen.getByRole('combobox', { name: 'Version A (baseline)' }));
    await user.click(await screen.findByRole('option', { name: '1.1.0' }));
    // Picking B's version for A swaps the pair instead of comparing a version with itself.
    expect(nav.replace).toHaveBeenLastCalledWith('/detectors/compare?detector=divergence&a=1.1.0&b=1.0.0', {
      scroll: false,
    });

    await user.click(screen.getByRole('combobox', { name: 'Scope' }));
    await user.click(await screen.findByRole('option', { name: 'LQ45' }));
    expect(nav.replace).toHaveBeenLastCalledWith('/detectors/compare?detector=divergence&a=1.0.0&b=1.1.0&index=LQ45', {
      scroll: false,
    });

    await user.click(screen.getByRole('combobox', { name: 'Detector' }));
    await user.click(await screen.findByRole('option', { name: 'Triangle patterns' }));
    expect(nav.replace).toHaveBeenLastCalledWith('/detectors/compare?detector=triangle', { scroll: false });
  });

  it('explains when a detector has only one version', async () => {
    nav.search = 'detector=triangle';
    api.getVersionCompare.mockRejectedValue(
      new ApiError('triangle has only one version (1.0.0); nothing to compare (HTTP 400)', 400),
    );
    renderPage();

    expect(await screen.findByText('Nothing to compare')).toBeInTheDocument();
    expect(screen.getByText(/only one version/)).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: /trading days/ })).not.toBeInTheDocument();
  });

  it('shows legacy edge_status labels when /signals/compare sends default market_edge_status with rating_market null (#351)', async () => {
    api.getVersionCompare.mockResolvedValue({
      ...COMPARE,
      horizons: [
        {
          ...COMPARE.horizons[0],
          a: stats(20, { edge_status: 'no_edge', rating_market: null, market_edge_status: 'unproven' }),
          b: stats(20, { edge_status: 'edge', rating_market: null, market_edge_status: 'unproven' }),
        },
      ],
    });
    renderPage();

    const h20 = await screen.findByRole('region', { name: '+20 trading days' });
    const edgeRow = within(h20).getByRole('row', { name: /Edge status/ });
    expect(within(edgeRow).getByText('No edge')).toBeInTheDocument();
    expect(within(edgeRow).getByText('Beats random entry')).toBeInTheDocument();
    expect(within(edgeRow).queryByText('Unproven')).not.toBeInTheDocument();
  });
});
