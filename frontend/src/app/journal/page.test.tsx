import { QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { createQueryClient } from '@/components/providers/QueryProvider';
import { TooltipProvider } from '@/components/ui/tooltip';
import type { JournalSummary, JournalTrade } from '@/types';

const nav = vi.hoisted(() => ({ replace: vi.fn(), search: '' }));
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: nav.replace, push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(nav.search),
  usePathname: () => '/journal',
}));

const api = vi.hoisted(() => ({
  getJournalTrades: vi.fn(),
  getJournalSummary: vi.fn(),
  createJournalTrade: vi.fn(),
  updateJournalTrade: vi.fn(),
  deleteJournalTrade: vi.fn(),
  getChartData: vi.fn(),
}));
vi.mock('@/lib/api', async (importOriginal) => ({ ...(await importOriginal<object>()), ...api }));

import JournalPage from './page';

const CLOSED: JournalTrade = {
  id: 7,
  symbol: 'BBCA',
  side: 'long',
  status: 'closed',
  entry_date: '2026-03-03',
  entry_price: 1000,
  quantity: 100,
  entry_fees: 150,
  exit_date: '2026-03-20',
  exit_price: 1100,
  exit_fees: 250,
  stop_price: 950,
  target_price: 1200,
  thesis: 'Bullish divergence at support',
  exit_note: null,
  gross_pnl: 10000,
  net_pnl: 9600,
  net_return_pct: 9.6,
  initial_risk: 5000,
  r_multiple: 1.92,
  holding_days: 17,
  signal_event_id: 123,
  signal: {
    event_id: 123,
    detector_id: 'divergence',
    detector_version: '1.0.0',
    direction: 'bullish',
    sub_type: 'regular',
    signal_date: '2026-03-02',
    entry_price: 1000,
    side_matches: true,
    horizon: 20,
    outcome_status: 'hit',
    outcome_net_return_pct: 5,
    agrees: true,
  },
  created_at: '2026-03-03T00:00:00Z',
  updated_at: '2026-03-20T00:00:00Z',
};

const OPEN: JournalTrade = {
  ...CLOSED,
  id: 8,
  symbol: 'BBRI',
  status: 'open',
  entry_date: '2026-03-10',
  exit_date: null,
  exit_price: null,
  exit_fees: 0,
  gross_pnl: null,
  net_pnl: null,
  net_return_pct: null,
  r_multiple: null,
  holding_days: null,
  signal_event_id: null,
  signal: null,
  thesis: null,
};

const SUMMARY: JournalSummary = {
  open_trades: 1,
  closed_trades: 1,
  wins: 1,
  losses: 0,
  win_rate: 1,
  avg_r: 1.92,
  r_trades: 1,
  avg_net_return_pct: 9.6,
  total_net_pnl: 9600,
  linked_closed_trades: 1,
  signal_agreement_rate: 1,
  low_sample: true,
  by_detector: [{ detector_id: 'divergence', closed_trades: 1, wins: 1, win_rate: 1, avg_r: 1.92 }],
};

function renderJournal(search = '') {
  nav.search = search;
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <TooltipProvider>
        <JournalPage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

function lastReplacedUrl(): string {
  return nav.replace.mock.calls.at(-1)?.[0] ?? '';
}

beforeEach(() => {
  nav.replace.mockReset();
  api.getJournalTrades.mockReset().mockResolvedValue({ total: 2, trades: [OPEN, CLOSED] });
  api.getJournalSummary.mockReset().mockResolvedValue(SUMMARY);
  api.createJournalTrade.mockReset();
  api.updateJournalTrade.mockReset();
  api.deleteJournalTrade.mockReset().mockResolvedValue(undefined);
});

describe('JournalPage', () => {
  it('lists trades with P&L, R and signal agreement, and says it never places orders', async () => {
    renderJournal();
    const rows = await screen.findAllByTestId('journal-row');
    expect(rows).toHaveLength(2);
    expect(within(rows[0]).getByText('Open')).toBeInTheDocument();
    expect(within(rows[1]).getByText('Agrees')).toBeInTheDocument();
    expect(within(rows[1]).getByText(/1[.,]92/)).toBeInTheDocument();
    expect(screen.getByText(/never places orders/)).toBeInTheDocument();
    expect(screen.getByText('Showing 1 to 2 of 2 trades')).toBeInTheDocument();
    expect(api.getJournalTrades).toHaveBeenCalledWith({ limit: 25, offset: 0 }, expect.anything());
  });

  it('sends the status and ticker filters through the URL', async () => {
    const user = userEvent.setup();
    renderJournal('page=2');
    await screen.findAllByTestId('journal-row');
    await user.click(screen.getByRole('radio', { name: 'Closed' }));
    expect(lastReplacedUrl()).toBe('/journal?status=closed');
    await user.type(screen.getByLabelText('Ticker'), 'bbca');
    await user.click(screen.getByRole('button', { name: 'Filter' }));
    expect(lastReplacedUrl()).toBe('/journal?ticker=BBCA');
  });

  it('logs a trade with the typed values', async () => {
    const user = userEvent.setup();
    api.createJournalTrade.mockResolvedValue({ ...OPEN, id: 9, symbol: 'TLKM' });
    renderJournal();
    await screen.findAllByTestId('journal-row');
    await user.click(screen.getByRole('button', { name: 'Log trade' }));
    const dialog = await screen.findByRole('dialog');
    await user.type(within(dialog).getByLabelText('Ticker'), 'tlkm');
    await user.type(within(dialog).getByLabelText('Entry price'), '3.200');
    await user.type(within(dialog).getByLabelText('Quantity (shares)'), '1000');
    await user.click(within(dialog).getByRole('button', { name: 'Log trade' }));
    await waitFor(() => expect(api.createJournalTrade).toHaveBeenCalledTimes(1));
    expect(api.createJournalTrade.mock.calls[0][0]).toMatchObject({
      symbol: 'TLKM',
      side: 'long',
      entry_price: 3200,
      quantity: 1000,
    });
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('closes an open trade with an exit price', async () => {
    const user = userEvent.setup();
    api.updateJournalTrade.mockResolvedValue({ ...OPEN, status: 'closed', exit_date: '2026-03-20', exit_price: 1100 });
    renderJournal();
    const rows = await screen.findAllByTestId('journal-row');
    await user.click(within(rows[0]).getByRole('button', { name: /^Close BBRI/ }));
    const dialog = await screen.findByRole('dialog');
    await user.clear(within(dialog).getByLabelText('Exit date'));
    await user.type(within(dialog).getByLabelText('Exit date'), '2026-03-20');
    await user.type(within(dialog).getByLabelText('Exit price'), '1100');
    await user.click(within(dialog).getByRole('button', { name: 'Close trade' }));
    await waitFor(() => expect(api.updateJournalTrade).toHaveBeenCalledTimes(1));
    const [id, body] = api.updateJournalTrade.mock.calls[0];
    expect(id).toBe(8);
    expect(body).toMatchObject({ exit_date: '2026-03-20', exit_price: 1100 });
    expect(body).not.toHaveProperty('symbol');
  });

  it('asks before deleting an entry', async () => {
    const user = userEvent.setup();
    renderJournal();
    const rows = await screen.findAllByTestId('journal-row');
    await user.click(within(rows[1]).getByRole('button', { name: /^Delete BBCA/ }));
    const confirm = await screen.findByRole('alertdialog');
    expect(within(confirm).getByText(/cannot be undone/)).toBeInTheDocument();
    await user.click(within(confirm).getByRole('button', { name: 'Keep it' }));
    expect(api.deleteJournalTrade).not.toHaveBeenCalled();
    await user.click(within(rows[1]).getByRole('button', { name: /^Delete BBCA/ }));
    await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Delete' }));
    await waitFor(() => expect(api.deleteJournalTrade).toHaveBeenCalledWith(7));
  });

  it('opens a prefilled form from a "Log trade" link and drops the prefill params', async () => {
    renderJournal('new=1&symbol=TLKM&side=short&entry_price=4150&stop_price=4300&signal_event_id=101');
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByLabelText('Ticker')).toHaveValue('TLKM');
    expect(within(dialog).getByLabelText('Entry price')).toHaveValue('4150');
    expect(within(dialog).getByLabelText('Stop')).toHaveValue('4300');
    expect(within(dialog).getByLabelText('Signal event')).toHaveValue('101');
    await waitFor(() => expect(lastReplacedUrl()).toBe('/journal'));
  });

  it('opens a paper trade with the next open after the signal as the entry (#305)', async () => {
    api.getChartData.mockResolvedValue({
      symbol: 'TLKM',
      range: '3M',
      macd_ma_type: 'ema',
      data: [
        { date: '2026-03-02', price: { open: 4000, close: 4050 }, indicators: {} },
        { date: '2026-03-03', price: { open: 4060, close: 4100 }, indicators: {} },
        { date: '2026-03-04', price: { open: 4120, close: 4080 }, indicators: {} },
      ],
    });
    renderJournal(
      'new=1&paper=1&symbol=TLKM&side=long&stop_price=3900&detector=Divergence&sub_type=hidden&signal_date=2026-03-02&horizon=10',
    );
    const dialog = await screen.findByRole('dialog', { name: 'Log a paper trade' });
    expect(within(dialog).getByText(/nothing goes to a broker and no order is placed/)).toBeInTheDocument();
    expect(within(dialog).getByLabelText('Entry date')).toHaveValue('2026-03-03');
    expect(within(dialog).getByLabelText('Entry price')).toHaveValue('4060');
    expect(within(dialog).getByLabelText('Stop')).toHaveValue('3900');
    expect(String((within(dialog).getByLabelText('Thesis') as HTMLInputElement).value)).toMatch(
      /^Paper trade, no real money\. Divergence \(hidden\) signal on .+, \+10d horizon, entry at the next open\.$/,
    );
    expect(within(dialog).queryByTestId('paper-entry-pending')).not.toBeInTheDocument();
    await waitFor(() => expect(lastReplacedUrl()).toBe('/journal'));
  });

  it('leaves the paper entry blank when the next bar is not stored yet', async () => {
    api.getChartData.mockResolvedValue({
      symbol: 'TLKM',
      range: '3M',
      macd_ma_type: 'ema',
      data: [{ date: '2026-03-02', price: { open: 4000, close: 4050 }, indicators: {} }],
    });
    renderJournal('new=1&paper=1&symbol=TLKM&side=long&detector=Triangle&signal_date=2026-03-02&horizon=20');
    const dialog = await screen.findByRole('dialog', { name: 'Log a paper trade' });
    expect(within(dialog).getByLabelText('Entry price')).toHaveValue('');
    expect(within(dialog).getByTestId('paper-entry-pending')).toBeInTheDocument();
  });

  it('shows an empty state with a pointer to signals', async () => {
    api.getJournalTrades.mockResolvedValue({ total: 0, trades: [] });
    renderJournal();
    expect(await screen.findByText('No trades yet.')).toBeInTheDocument();
  });
});
