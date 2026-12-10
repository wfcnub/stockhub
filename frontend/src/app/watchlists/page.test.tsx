import { QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { createQueryClient } from '@/components/providers/QueryProvider';
import { TooltipProvider } from '@/components/ui/tooltip';
import { ApiError } from '@/lib/api';
import type { WatchlistDetail, WatchlistItemRow, WatchlistSummary } from '@/types';

const nav = vi.hoisted(() => ({ replace: vi.fn(), search: '' }));
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: nav.replace, push: vi.fn() }),
  usePathname: () => '/watchlists',
  useSearchParams: () => new URLSearchParams(nav.search),
}));

const api = vi.hoisted(() => ({
  getWatchlists: vi.fn(),
  getWatchlist: vi.fn(),
  createWatchlist: vi.fn(),
  renameWatchlist: vi.fn(),
  deleteWatchlist: vi.fn(),
  addWatchlistItem: vi.fn(),
  removeWatchlistItem: vi.fn(),
}));
vi.mock('@/lib/api', async (importOriginal) => ({ ...(await importOriginal<object>()), ...api }));

import WatchlistsPage from './page';

const T = '2026-12-01T00:00:00Z';

function row(symbol: string, overrides: Partial<WatchlistItemRow> = {}): WatchlistItemRow {
  return {
    symbol,
    name: `${symbol} Tbk`,
    sector: 'Financials',
    note: null,
    added_at: T,
    last_close: 9_850,
    last_date: '2026-12-09',
    prev_close: 9_700,
    change_pct: 1.55,
    avg_traded_value_20d: 1_200_000_000_000,
    active_signals: [],
    track_record: [],
    ...overrides,
  };
}

/** A tiny fake backend so writes change what the next read returns. */
let store: Map<number, { name: string; items: WatchlistItemRow[] }>;
const summary = (id: number): WatchlistSummary => ({
  id,
  name: store.get(id)!.name,
  item_count: store.get(id)!.items.length,
  created_at: T,
  updated_at: T,
});

beforeEach(() => {
  vi.clearAllMocks();
  nav.search = '';
  store = new Map([
    [1, { name: 'Core banks', items: [row('BBCA'), row('BBRI', { change_pct: -0.8 })] }],
    [2, { name: 'Energy', items: [] }],
  ]);
  api.getWatchlists.mockImplementation(async () => [...store.keys()].map(summary));
  api.getWatchlist.mockImplementation(async (id: number): Promise<WatchlistDetail> => {
    const list = store.get(id);
    if (!list) throw new ApiError('Watchlist not found (HTTP 404)', 404);
    return { id, name: list.name, created_at: T, updated_at: T, items: list.items };
  });
  api.createWatchlist.mockImplementation(async (name: string) => {
    const id = Math.max(0, ...store.keys()) + 1;
    store.set(id, { name, items: [] });
    return summary(id);
  });
  api.renameWatchlist.mockImplementation(async (id: number, name: string) => {
    store.get(id)!.name = name;
    return summary(id);
  });
  api.deleteWatchlist.mockImplementation(async (id: number) => {
    store.delete(id);
  });
  api.addWatchlistItem.mockImplementation(async (id: number, { symbol }: { symbol: string }) => {
    const list = store.get(id)!;
    if (list.items.some((item) => item.symbol === symbol)) {
      throw new ApiError(`${symbol} is already on watchlist '${list.name}' (HTTP 409)`, 409);
    }
    list.items.push(row(symbol));
    return summary(id);
  });
  api.removeWatchlistItem.mockImplementation(async (id: number, symbol: string) => {
    const list = store.get(id)!;
    list.items = list.items.filter((item) => item.symbol !== symbol);
  });
});

function renderPage(search = '') {
  nav.search = search;
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <TooltipProvider>
        <WatchlistsPage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

const lastReplacedUrl = () => nav.replace.mock.calls.at(-1)?.[0] ?? '';

describe('WatchlistsPage', () => {
  it('shows the first list by default with its rows', async () => {
    renderPage();
    const table = await screen.findByTestId('watchlist-table');
    expect(within(table).getByRole('link', { name: /BBCA/ })).toHaveAttribute('href', '/tickers/BBCA');
    expect(within(table).getByText('+1,55%')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Core banks/ })).toHaveAttribute('aria-current', 'true');
    expect(api.getWatchlist).toHaveBeenCalledWith(1, expect.anything());
  });

  it('opens the list named in ?list= and writes clicks back to the URL', async () => {
    const user = userEvent.setup();
    renderPage('list=2');
    expect(await screen.findByText(/No tickers yet/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Core banks/ }));
    expect(lastReplacedUrl()).toBe('/watchlists?list=1');
  });

  it('falls back to the first list when ?list= is unknown', async () => {
    renderPage('list=99');
    expect(await screen.findByTestId('watchlist-table')).toBeInTheDocument();
  });

  it('adds a ticker, upper-cased, and shows a duplicate as a readable error', async () => {
    const user = userEvent.setup();
    renderPage('list=1');
    await screen.findByTestId('watchlist-table');
    const input = screen.getByLabelText('Ticker symbol to add');

    await user.type(input, 'tlkm');
    await user.click(screen.getByRole('button', { name: 'Add' }));
    expect(api.addWatchlistItem).toHaveBeenCalledWith(1, { symbol: 'TLKM' });
    expect(await screen.findByRole('link', { name: /TLKM/ })).toBeInTheDocument();
    expect(input).toHaveValue('');

    await user.type(input, 'BBCA');
    await user.click(screen.getByRole('button', { name: 'Add' }));
    expect(await screen.findByRole('alert')).toHaveTextContent("BBCA is already on watchlist 'Core banks'");
  });

  it('rejects a malformed symbol without calling the API', async () => {
    const user = userEvent.setup();
    renderPage('list=1');
    await screen.findByTestId('watchlist-table');
    await user.type(screen.getByLabelText('Ticker symbol to add'), 'BB CA');
    await user.click(screen.getByRole('button', { name: 'Add' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Enter a ticker symbol');
    expect(api.addWatchlistItem).not.toHaveBeenCalled();
  });

  it('removes a ticker from the table', async () => {
    const user = userEvent.setup();
    renderPage('list=1');
    const table = await screen.findByTestId('watchlist-table');
    await user.click(within(table).getByRole('button', { name: 'Remove BBRI' }));
    expect(api.removeWatchlistItem).toHaveBeenCalledWith(1, 'BBRI');
    await waitFor(() => expect(screen.queryByRole('link', { name: /BBRI/ })).not.toBeInTheDocument());
  });

  it('creates a list, blocks duplicate names client-side, and selects the new list', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByTestId('watchlist-table');
    await user.click(screen.getByRole('button', { name: 'New watchlist' }));
    const dialog = screen.getByRole('dialog');
    const field = within(dialog).getByLabelText('Name');

    await user.type(field, 'energy');
    await user.click(within(dialog).getByRole('button', { name: 'Create' }));
    expect(within(dialog).getByText('A watchlist with this name exists.')).toBeInTheDocument();
    expect(api.createWatchlist).not.toHaveBeenCalled();

    await user.clear(field);
    await user.type(field, '  Consumer   picks ');
    await user.click(within(dialog).getByRole('button', { name: 'Create' }));
    expect(api.createWatchlist).toHaveBeenCalledWith('Consumer picks');
    await waitFor(() => expect(lastReplacedUrl()).toBe('/watchlists?list=3'));
  });

  it('renames the selected list', async () => {
    const user = userEvent.setup();
    renderPage('list=2');
    await screen.findByText(/No tickers yet/);
    await user.click(screen.getByRole('button', { name: 'Rename' }));
    const field = within(screen.getByRole('dialog')).getByLabelText('Name');
    expect(field).toHaveValue('Energy');
    await user.clear(field);
    await user.type(field, 'Energy and coal');
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Rename' }));
    expect(api.renameWatchlist).toHaveBeenCalledWith(2, 'Energy and coal');
    expect(await screen.findByRole('button', { name: /Energy and coal/ })).toBeInTheDocument();
  });

  it('deletes a list after confirming and clears ?list=', async () => {
    const user = userEvent.setup();
    renderPage('list=2');
    await screen.findByText(/No tickers yet/);
    await user.click(screen.getByRole('button', { name: 'Delete' }));
    const confirm = screen.getByRole('alertdialog');
    expect(confirm).toHaveTextContent('Delete Energy?');
    await user.click(within(confirm).getByRole('button', { name: 'Delete' }));
    expect(api.deleteWatchlist).toHaveBeenCalledWith(2);
    await waitFor(() => expect(lastReplacedUrl()).toBe('/watchlists'));
  });

  it('invites the user to create a first list when there are none', async () => {
    store.clear();
    renderPage();
    expect(await screen.findByText('Follow tickers in a watchlist')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'New watchlist' })).toHaveLength(2);
  });

  it('shows a load error', async () => {
    api.getWatchlists.mockRejectedValue(new ApiError('Backend unavailable (HTTP 503)', 503));
    renderPage();
    expect(await screen.findByText('Could not load watchlists')).toBeInTheDocument();
  });
});
