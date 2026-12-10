'use client';

import { useMutation, useQueryClient } from '@tanstack/react-query';
import { createJournalTrade, deleteJournalTrade, updateJournalTrade } from '@/lib/api';
import { queryKeys } from '@/lib/queries';
import type { JournalTradeCreate, JournalTradeUpdate } from '@/types';

/** Every journal write; each one refreshes the trade list and the summary afterwards. */
export function useJournalMutations() {
  const queryClient = useQueryClient();
  const invalidate = () => queryClient.invalidateQueries({ queryKey: queryKeys.journalAll() });

  const create = useMutation({
    mutationFn: (body: JournalTradeCreate) => createJournalTrade(body),
    onSettled: invalidate,
  });
  const update = useMutation({
    mutationFn: ({ id, body }: { id: number; body: JournalTradeUpdate }) => updateJournalTrade(id, body),
    onSettled: invalidate,
  });
  const remove = useMutation({
    mutationFn: (id: number) => deleteJournalTrade(id),
    onSettled: invalidate,
  });

  return { create, update, remove };
}
