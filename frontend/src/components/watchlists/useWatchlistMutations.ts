'use client';

import { useMutation, useQueryClient } from '@tanstack/react-query';
import { addWatchlistItem, createWatchlist, deleteWatchlist, removeWatchlistItem, renameWatchlist } from '@/lib/api';
import { queryKeys } from '@/lib/queries';
import { normalizeSymbol, normalizeWatchlistName } from '@/lib/watchlists';

/** Every watchlist write; each one refreshes the list and the details afterwards. */
export function useWatchlistMutations() {
  const queryClient = useQueryClient();
  const invalidate = () => queryClient.invalidateQueries({ queryKey: queryKeys.watchlistsAll() });

  const create = useMutation({
    mutationFn: (name: string) => createWatchlist(normalizeWatchlistName(name)),
    onSettled: invalidate,
  });
  const rename = useMutation({
    mutationFn: ({ id, name }: { id: number; name: string }) => renameWatchlist(id, normalizeWatchlistName(name)),
    onSettled: invalidate,
  });
  const remove = useMutation({
    mutationFn: (id: number) => deleteWatchlist(id),
    onSuccess: (_data, id) => queryClient.removeQueries({ queryKey: queryKeys.watchlist(id) }),
    onSettled: invalidate,
  });
  const addItem = useMutation({
    mutationFn: ({ id, symbol }: { id: number; symbol: string }) =>
      addWatchlistItem(id, { symbol: normalizeSymbol(symbol) }),
    onSettled: invalidate,
  });
  const removeItem = useMutation({
    mutationFn: ({ id, symbol }: { id: number; symbol: string }) => removeWatchlistItem(id, symbol),
    onSettled: invalidate,
  });

  return { create, rename, remove, addItem, removeItem };
}
