import { QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { createQueryClient } from '@/components/providers/QueryProvider';
import { ApiError } from '@/lib/api';
import type { WatchlistSummary } from '@/types';

const api = vi.hoisted(() => ({
  getWatchlists: vi.fn(),
  createWatchlist: vi.fn(),
  addWatchlistItem: vi.fn(),
}));
vi.mock('@/lib/api', async (importOriginal) => ({ ...(await importOriginal<object>()), ...api }));

import { AddToWatchlist } from './AddToWatchlist';

const T = '2026-12-01T00:00:00Z';
const list = (id: number, name: string, item_count = 0): WatchlistSummary => ({
  id,
  name,
  item_count,
  created_at: T,
  updated_at: T,
});

beforeEach(() => {
  vi.clearAllMocks();
  api.getWatchlists.mockResolvedValue([list(1, 'Core banks', 3), list(2, 'Energy')]);
  api.addWatchlistItem.mockImplementation(async (id: number) => list(id, id === 1 ? 'Core banks' : 'Energy', 1));
  api.createWatchlist.mockImplementation(async (name: string) => list(3, name));
});

function renderButton(variant?: 'compact') {
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <AddToWatchlist symbol="ADRO" variant={variant} />
    </QueryClientProvider>,
  );
}

async function openPopover(name = 'Add to watchlist') {
  const user = userEvent.setup();
  await user.click(screen.getByRole('button', { name }));
  return { user, popover: await screen.findByTestId('add-to-watchlist') };
}

describe('AddToWatchlist', () => {
  it('does not load watchlists until opened', () => {
    renderButton();
    expect(api.getWatchlists).not.toHaveBeenCalled();
  });

  it('adds the symbol to a list and marks it as added', async () => {
    renderButton();
    const { user, popover } = await openPopover();
    await user.click(await within(popover).findByRole('button', { name: /Energy/ }));
    expect(api.addWatchlistItem).toHaveBeenCalledWith(2, { symbol: 'ADRO' });
    expect(await within(popover).findByText('ADRO added to Energy.')).toBeInTheDocument();
    expect(within(popover).getByRole('button', { name: /Energy/ })).toBeDisabled();
  });

  it("shows the backend's reason when the symbol is already on the list", async () => {
    api.addWatchlistItem.mockRejectedValue(new ApiError("ADRO is already on watchlist 'Core banks' (HTTP 409)", 409));
    renderButton();
    const { user, popover } = await openPopover();
    await user.click(await within(popover).findByRole('button', { name: /Core banks/ }));
    expect(await within(popover).findByText("ADRO is already on watchlist 'Core banks'")).toBeInTheDocument();
  });

  it('creates a new list and adds the symbol to it', async () => {
    renderButton();
    const { user, popover } = await openPopover();
    await within(popover).findByRole('button', { name: /Energy/ });
    await user.type(within(popover).getByLabelText('New watchlist name'), 'Coal');
    await user.click(within(popover).getByRole('button', { name: 'Create' }));
    expect(api.createWatchlist).toHaveBeenCalledWith('Coal');
    expect(api.addWatchlistItem).toHaveBeenCalledWith(3, { symbol: 'ADRO' });
    expect(await within(popover).findByText('ADRO added to Coal.')).toBeInTheDocument();
  });

  it('checks a new name before creating it', async () => {
    renderButton();
    const { user, popover } = await openPopover();
    await within(popover).findByRole('button', { name: /Energy/ });
    await user.type(within(popover).getByLabelText('New watchlist name'), 'ENERGY');
    await user.click(within(popover).getByRole('button', { name: 'Create' }));
    expect(within(popover).getByText('A watchlist with this name exists.')).toBeInTheDocument();
    expect(api.createWatchlist).not.toHaveBeenCalled();
  });

  it('names the compact screener button after its symbol', async () => {
    renderButton('compact');
    const { popover } = await openPopover('Watchlist for ADRO');
    expect(within(popover).getByText('Add ADRO to a watchlist')).toBeInTheDocument();
  });
});
