import { QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { createQueryClient } from '@/components/providers/QueryProvider';
import { TooltipProvider } from '@/components/ui/tooltip';
import { ApiError } from '@/lib/api';
import { LabResults } from '@/components/lab/LabResults';
import { LAB_DISCLAIMER, REALISED_DRAWDOWN_LABEL, defaultDraft } from '@/lib/strategyLab';
import type { LabAuditResponse, LabTradeStats } from '@/types';

vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => '/lab',
  useSearchParams: () => new URLSearchParams(),
}));

const api = vi.hoisted(() => ({
  getDetectors: vi.fn(),
  getIndexes: vi.fn(),
  getSignalSummary: vi.fn(),
  runLabAudit: vi.fn(),
}));
vi.mock('@/lib/api', async (importOriginal) => ({ ...(await importOriginal<object>()), ...api }));

import StrategyLabPage from './page';

const DETECTORS = [
  {
    id: 'divergence',
    name: 'RSI divergence',
    directions: ['bullish'],
    sub_types: ['regular', 'hidden'],
    horizons: [5, 10, 20, 60],
    bucket_keys: ['sub_type'],
    edge_status: 'no_edge',
    strategies: [],
  },
  {
    id: 'triangle',
    name: 'Triangle',
    directions: ['bullish', 'bearish'],
    sub_types: ['ascending', 'descending', 'symmetrical'],
    horizons: [5, 10, 20],
    bucket_keys: ['direction'],
    edge_status: 'unproven',
    strategies: [],
  },
];

const stats = (n: number): LabTradeStats => ({
  n,
  win_rate: 0.55,
  avg_return_pct: 0.8,
  median_return_pct: 0.5,
  profit_factor: 1.3,
  avg_hold_bars: 9.5,
});

function response(overrides: Partial<LabAuditResponse> = {}): LabAuditResponse {
  return {
    horizon: 20,
    exit: 'invalidation',
    matched: 120,
    pending: 3,
    all_signals: stats(100),
    taken: stats(40),
    portfolio: {
      start_equity: 100,
      final_equity: 112.4,
      total_return_pct: 12.4,
      cagr_pct: 6.1,
      max_drawdown_pct: -7.25,
      first_entry: '2024-01-02',
      last_exit: '2025-12-01',
      skipped_capacity: 30,
      skipped_same_ticker: 5,
      excess_total_return_pct: 8.3,
      capped_trades: 0,
    },
    benchmark: {
      index_code: 'JCI',
      series: 'JKSE',
      start: '2024-01-02',
      end: '2025-12-01',
      total_return_pct: 4.1,
      cagr_pct: 2.1,
      equity: [
        { date: '2024-02-01', equity: 100.5 },
        { date: '2025-12-01', equity: 104.1 },
      ],
    },
    seed: 0,
    rules: [
      {
        rule_index: 0,
        detector_id: 'divergence',
        detector_version: '1.0.0',
        matched: 120,
        skipped_capacity: 30,
        taken: stats(40),
      },
    ],
    equity: [
      { date: '2024-02-01', equity: 101, drawdown_pct: 0 },
      { date: '2024-03-01', equity: 95, drawdown_pct: -5.94 },
      { date: '2025-12-01', equity: 112.4, drawdown_pct: 0 },
    ],
    monthly: [
      { year: 2024, month: 2, return_pct: 1, trades: 2 },
      { year: 2024, month: 3, return_pct: -5.94, trades: 3 },
    ],
    trades: [
      {
        event_id: 1,
        rule_index: 0,
        detector_id: 'divergence',
        symbol: 'BBCA',
        sub_type: 'regular',
        direction: 'bullish',
        entry_date: '2024-01-02',
        exit_date: '2024-02-01',
        exit_bar: 20,
        return_pct: 1,
      },
    ],
    trades_truncated: false,
    ...overrides,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  api.getDetectors.mockResolvedValue({ detectors: DETECTORS });
  api.getIndexes.mockResolvedValue([
    { id: 1, code: 'JCI', name: 'Composite' },
    { id: 2, code: 'LQ45', name: 'LQ45' },
  ]);
  api.getSignalSummary.mockImplementation(async (params: { detector_id: string }) => ({
    stats: { edge_status: params.detector_id === 'divergence' ? 'no_edge' : 'unproven' },
  }));
  api.runLabAudit.mockResolvedValue(response());
});

function renderPage() {
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <TooltipProvider>
        <StrategyLabPage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe('StrategyLabPage', () => {
  it('starts with one bullish rule on JCI and the required caveat', async () => {
    renderPage();
    const rule = await screen.findByRole('group', { name: 'Rule 1' });
    expect(within(rule).getByRole('combobox', { name: 'Detector' })).toHaveTextContent('RSI divergence');
    expect(within(rule).getByRole('combobox', { name: 'Direction' })).toHaveTextContent('Bullish only');
    expect(screen.getByRole('combobox', { name: 'Universe' })).toHaveTextContent('JCI');
    expect(screen.getByTestId('lab-intro')).toHaveTextContent(LAB_DISCLAIMER);
    expect(screen.getByTestId('lab-rules-note')).toHaveTextContent('(a signal from any rule is a buy)');
  });

  it('writes counts in en, the same as the Versions page (#303)', async () => {
    const base = response();
    api.runLabAudit.mockResolvedValue(response({ matched: 20556, taken: { ...base.taken, n: 1234 } }));
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole('group', { name: 'Rule 1' });
    await user.click(screen.getByRole('button', { name: 'Run audit' }));
    const results = await screen.findByTestId('lab-results');
    expect(results).toHaveTextContent('20,556 signals matched, 1,234 taken');
    expect(results).not.toHaveTextContent('20.556');
  });

  it('runs the audit and shows the result with labels, edge status and warnings', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole('group', { name: 'Rule 1' });
    await user.click(screen.getByRole('button', { name: 'Run audit' }));

    expect(api.runLabAudit).toHaveBeenCalledWith(
      expect.objectContaining({
        rules: [{ detector_id: 'divergence', sub_types: null, direction: 'bullish' }],
        index_code: 'JCI',
        horizon: 20,
        max_positions: 10,
        seed: 0,
      }),
    );
    const results = await screen.findByTestId('lab-results');
    expect(within(results).getByTestId('lab-disclaimer')).toHaveTextContent(LAB_DISCLAIMER);
    expect(within(results).getByTestId('lab-drawdown')).toHaveTextContent(REALISED_DRAWDOWN_LABEL);
    expect(within(results).getByTestId('lab-drawdown')).toHaveTextContent('-7.25%');
    expect(within(results).getByTestId('lab-total-return')).toHaveTextContent('+12.40%');
    expect(within(results).getByTestId('lab-benchmark')).toHaveTextContent('JCI buy and hold+4.10%');
    expect(within(results).getByTestId('lab-excess')).toHaveTextContent('+8.30%');
    expect(within(results).getByTestId('lab-benchmark-line')).toBeInTheDocument();
    // 30 of 120 matched signals of the rule were skipped for full slots: over 20%, highlighted.
    expect(within(results).getByTestId('lab-rule-skipped')).toHaveClass('font-medium');
    expect(within(results).queryByTestId('lab-capped-note')).not.toBeInTheDocument();
    // 30 of 100 resolved signals skipped for capacity is over the 20% warning line.
    expect(within(results).getByTestId('lab-capacity-note')).toHaveTextContent('30%');

    await waitFor(() => expect(within(results).getByTestId('lab-rule-row')).toHaveAttribute('data-edge', 'no_edge'));
    expect(within(results).getByTestId('lab-no-edge-note')).toHaveTextContent('RSI divergence · bullish');
    expect(api.getSignalSummary).toHaveBeenCalledWith(
      { detector_id: 'divergence', horizon: 20, index_code: 'JCI', direction: 'bullish' },
      expect.anything(),
    );
    expect(within(results).getByRole('region', { name: 'Monthly returns' })).toHaveTextContent('2024');
    expect(within(results).getByRole('region', { name: 'Latest taken trades' })).toHaveTextContent('BBCA');
  });

  it('shows a dash without a benchmark and notes capped shorts', async () => {
    const base = response();
    api.runLabAudit.mockResolvedValue(
      response({
        benchmark: null,
        portfolio: { ...base.portfolio, excess_total_return_pct: null, capped_trades: 2 },
      }),
    );
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole('group', { name: 'Rule 1' });
    await user.click(screen.getByRole('button', { name: 'Run audit' }));
    const results = await screen.findByTestId('lab-results');
    expect(within(results).getByTestId('lab-benchmark')).toHaveTextContent('Index buy and hold—');
    expect(within(results).queryByTestId('lab-benchmark-line')).not.toBeInTheDocument();
    expect(within(results).getByTestId('lab-capped-note')).toHaveTextContent(
      '2 short trades lost more than the whole slot',
    );
  });

  it('labels the excess as against a long index when a rule can short', () => {
    const draft = defaultDraft(DETECTORS);
    const view = (direction: 'bullish' | 'bearish' | null) =>
      render(
        <QueryClientProvider client={createQueryClient()}>
          <TooltipProvider>
            <LabResults
              result={response()}
              draft={{ ...draft, rules: draft.rules.map((rule) => ({ ...rule, direction })) }}
              detectorName={(id) => id}
            />
          </TooltipProvider>
        </QueryClientProvider>,
      );
    const bullish = view('bullish');
    expect(screen.getByTestId('lab-excess')).toHaveTextContent('Excess vs index+8.30%');
    bullish.unmount();
    const both = view(null);
    expect(screen.getByTestId('lab-excess')).toHaveTextContent('Excess vs long index+8.30%');
    both.unmount();
    view('bearish');
    expect(screen.getByTestId('lab-excess')).toHaveTextContent('Excess vs long index');
  });

  it('sends split and shows the dev and test halves side by side', async () => {
    const base = response();
    const half = (total: number, index: number, n: number) => ({
      ...base,
      matched: n * 2,
      taken: { ...base.taken, n, win_rate: 0.5 },
      portfolio: { ...base.portfolio, total_return_pct: total, excess_total_return_pct: total - index },
      benchmark: base.benchmark ? { ...base.benchmark, total_return_pct: index } : null,
    });
    api.runLabAudit.mockResolvedValue(
      response({
        split: { dev_end: '2023-12-31', test_start: '2024-01-01', dev: half(18.4, 9.2, 41), test: half(1.2, 4.1, 19) },
      }),
    );
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole('group', { name: 'Rule 1' });
    await user.click(screen.getByRole('switch', { name: 'Dev/test split' }));
    await user.click(screen.getByRole('button', { name: 'Run audit' }));
    expect(api.runLabAudit).toHaveBeenCalledWith(expect.objectContaining({ split: true }));

    const dev = await screen.findByTestId('lab-split-dev');
    expect(within(dev).getByRole('heading', { name: 'dev (in-sample)' })).toBeInTheDocument();
    expect(dev).toHaveTextContent('Signals to 31 Dec 2023');
    expect(dev).toHaveTextContent('Total return+18.40%');
    expect(dev).toHaveTextContent('JCI buy and hold+9.20%');
    expect(dev).toHaveTextContent('Excess vs index+9.20%');
    expect(dev).toHaveTextContent('Win rate (taken)50.0%');
    expect(dev).toHaveTextContent('Trades taken41 of 82 matched');
    const test = screen.getByTestId('lab-split-test');
    expect(within(test).getByRole('heading', { name: 'test (held out)' })).toBeInTheDocument();
    expect(test).toHaveTextContent('Total return+1.20%');
    expect(test).toHaveTextContent('Excess vs index-2.90%');
  });

  it('explains a missing half and hides the split when it was not asked for', async () => {
    const base = response();
    api.runLabAudit.mockResolvedValueOnce(response({ split: null }));
    api.runLabAudit.mockResolvedValueOnce(
      response({ split: { dev_end: '2023-12-31', test_start: '2024-01-01', dev: null, test: base } }),
    );
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole('group', { name: 'Rule 1' });
    await user.click(screen.getByRole('button', { name: 'Run audit' }));
    await screen.findByTestId('lab-results');
    expect(api.runLabAudit).toHaveBeenLastCalledWith(expect.objectContaining({ split: false }));
    expect(screen.queryByTestId('lab-split')).not.toBeInTheDocument();

    await user.click(screen.getByRole('switch', { name: 'Dev/test split' }));
    await user.click(screen.getByRole('button', { name: 'Run audit' }));
    const dev = await screen.findByTestId('lab-split-dev');
    expect(dev).toHaveTextContent('No dev half: the start date is after 31 Dec 2023.');
    expect(screen.getByTestId('lab-split-test')).toHaveTextContent('Total return+12.40%');
  });

  it('sends the tie-break seed', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole('group', { name: 'Rule 1' });
    await user.clear(screen.getByLabelText('Tie-break seed'));
    await user.type(screen.getByLabelText('Tie-break seed'), '7');
    await user.click(screen.getByRole('button', { name: 'Run audit' }));
    expect(api.runLabAudit).toHaveBeenCalledWith(expect.objectContaining({ seed: 7 }));
  });

  it('hides the capacity warning when few signals were skipped', async () => {
    api.runLabAudit.mockResolvedValue(response({ portfolio: { ...response().portfolio, skipped_capacity: 10 } }));
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole('group', { name: 'Rule 1' });
    await user.click(screen.getByRole('button', { name: 'Run audit' }));
    await screen.findByTestId('lab-results');
    expect(screen.queryByTestId('lab-capacity-note')).not.toBeInTheDocument();
  });

  it('adds and removes rules', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole('group', { name: 'Rule 1' });
    await user.click(screen.getByRole('button', { name: 'Add rule' }));
    const second = screen.getByRole('group', { name: 'Rule 2' });
    await user.click(within(second).getByRole('button', { name: /Remove/ }));
    expect(screen.queryByRole('group', { name: 'Rule 2' })).not.toBeInTheDocument();
  });

  it('checks the form before sending', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole('group', { name: 'Rule 1' });
    await user.type(screen.getByLabelText('From'), '2025-02-01');
    await user.type(screen.getByLabelText('To'), '2025-01-01');
    await user.click(screen.getByRole('button', { name: 'Run audit' }));
    expect(screen.getByTestId('lab-errors')).toHaveTextContent('The start date is after the end date.');
    expect(api.runLabAudit).not.toHaveBeenCalled();
  });

  it('shows the backend reason when the audit fails', async () => {
    api.runLabAudit.mockRejectedValue(new ApiError('Too many signals: narrow the rules (HTTP 400)', 400));
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole('group', { name: 'Rule 1' });
    await user.click(screen.getByRole('button', { name: 'Run audit' }));
    expect(await screen.findByText('Too many signals: narrow the rules')).toBeInTheDocument();
  });

  it('keeps legacy edge_status labels when /signals/summary sends default market_edge_status with rating_market null, and keeps legacy edge neutral (#351)', async () => {
    api.getSignalSummary.mockResolvedValue({
      stats: {
        edge_status: 'no_edge',
        rating_market: null,
        rating_market_label: null,
        market_edge_status: 'unproven',
        profit_status: 'unproven',
        actionable: false,
        info_only: false,
      },
    });
    const user = userEvent.setup();
    const { unmount } = renderPage();
    await screen.findByRole('group', { name: 'Rule 1' });
    await user.click(screen.getByRole('button', { name: 'Run audit' }));
    const results = await screen.findByTestId('lab-results');
    const row = within(results).getByTestId('lab-rule-row');
    await waitFor(() => expect(within(row).getByText('No edge')).toBeInTheDocument());
    expect(within(row).queryByText('Unproven')).not.toBeInTheDocument();
    unmount();

    api.getSignalSummary.mockResolvedValue({
      stats: {
        edge_status: 'edge',
        rating_market: null,
        rating_market_label: null,
        market_edge_status: 'unproven',
        profit_status: 'unproven',
        actionable: false,
        info_only: false,
      },
    });
    renderPage();
    await screen.findByRole('group', { name: 'Rule 1' });
    await user.click(screen.getByRole('button', { name: 'Run audit' }));
    const results2 = await screen.findByTestId('lab-results');
    const row2 = within(results2).getByTestId('lab-rule-row');
    const badge = await within(row2).findByText('Beats random entry');
    expect(badge.className).toContain('text-muted-foreground');
    expect(badge.className).not.toContain('emerald');
  });
});
