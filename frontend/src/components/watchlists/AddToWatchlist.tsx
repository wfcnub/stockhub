'use client';

import { useState, type FormEvent } from 'react';
import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { BookmarkPlus, Check, Plus } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { WATCHLIST_WRITES_ENABLED } from '@/lib/api';
import { watchlistsQuery } from '@/lib/queries';
import { WATCHLIST_NAME_MAX, watchlistErrorMessage, watchlistNameProblem } from '@/lib/watchlists';
import { useWatchlistMutations } from './useWatchlistMutations';

export interface AddToWatchlistProps {
  symbol: string;
  /** `compact` is an icon-sized button for table rows. */
  variant?: 'default' | 'compact';
}

type Feedback = { tone: 'ok' | 'error'; text: string } | null;

/** "Add to watchlist" popover for the ticker page and screener rows (#190). */
export function AddToWatchlist({ symbol, variant = 'default' }: AddToWatchlistProps) {
  const [open, setOpen] = useState(false);

  if (!WATCHLIST_WRITES_ENABLED) return null;

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        {variant === 'compact' ? (
          <Button type="button" variant="outline" size="sm" className="h-7 gap-1 px-2.5 text-[11px]">
            <BookmarkPlus className="size-3" aria-hidden="true" />
            Watchlist <span className="sr-only">for {symbol}</span>
          </Button>
        ) : (
          <Button type="button" variant="outline" size="sm" className="gap-1.5">
            <BookmarkPlus className="size-4" aria-hidden="true" />
            Add to watchlist
          </Button>
        )}
      </PopoverTrigger>
      <PopoverContent align="end" className="w-72 p-0" data-testid="add-to-watchlist">
        {open ? <AddToWatchlistPanel symbol={symbol} /> : null}
      </PopoverContent>
    </Popover>
  );
}

function AddToWatchlistPanel({ symbol }: { symbol: string }) {
  const listsResult = useQuery(watchlistsQuery());
  const { create, addItem } = useWatchlistMutations();
  const [feedback, setFeedback] = useState<Feedback>(null);
  const [added, setAdded] = useState<ReadonlySet<number>>(new Set());
  const [newName, setNewName] = useState('');
  const [nameTouched, setNameTouched] = useState(false);

  const lists = listsResult.data ?? [];
  const busy = create.isPending || addItem.isPending;
  const nameProblem = watchlistNameProblem(
    newName,
    lists.map((list) => list.name),
  );

  const add = async (id: number, listName: string) => {
    setFeedback(null);
    try {
      await addItem.mutateAsync({ id, symbol });
      setAdded((prev) => new Set(prev).add(id));
      setFeedback({ tone: 'ok', text: `${symbol} added to ${listName}.` });
    } catch (error) {
      setFeedback({ tone: 'error', text: watchlistErrorMessage(error, 'Could not add the ticker.') });
    }
  };

  const createAndAdd = async (event: FormEvent) => {
    event.preventDefault();
    setNameTouched(true);
    if (nameProblem) return;
    setFeedback(null);
    try {
      const list = await create.mutateAsync(newName);
      setNewName('');
      setNameTouched(false);
      await add(list.id, list.name);
    } catch (error) {
      setFeedback({ tone: 'error', text: watchlistErrorMessage(error, 'Could not create the watchlist.') });
    }
  };

  return (
    <div className="grid gap-2 p-3">
      <p className="text-sm font-medium">Add {symbol} to a watchlist</p>

      {listsResult.isPending ? (
        <p className="text-sm text-muted-foreground">Loading watchlists...</p>
      ) : listsResult.error ? (
        <p className="text-sm text-destructive">{listsResult.error.message}</p>
      ) : lists.length === 0 ? (
        <p className="text-sm text-muted-foreground">No watchlists yet. Create one below.</p>
      ) : (
        <ul className="-mx-1 max-h-56 overflow-y-auto" aria-label="Watchlists">
          {lists.map((list) => (
            <li key={list.id}>
              <button
                type="button"
                disabled={busy || added.has(list.id)}
                onClick={() => add(list.id, list.name)}
                className="flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-sm outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-default disabled:opacity-60"
              >
                <span className="truncate">{list.name}</span>
                <span className="flex shrink-0 items-center gap-1 text-xs text-muted-foreground tabular-nums">
                  {added.has(list.id) ? <Check className="size-3.5 text-positive" aria-label="Added" /> : null}
                  {list.item_count}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}

      <form onSubmit={createAndAdd} className="flex gap-1.5 border-t pt-2" noValidate>
        <Input
          aria-label="New watchlist name"
          placeholder="New watchlist"
          value={newName}
          maxLength={WATCHLIST_NAME_MAX + 20}
          onChange={(event) => setNewName(event.target.value)}
          className="h-8"
        />
        <Button type="submit" size="sm" className="h-8 gap-1" disabled={busy}>
          <Plus className="size-3.5" aria-hidden="true" />
          Create
        </Button>
      </form>
      {nameTouched && nameProblem ? <p className="text-xs text-destructive">{nameProblem}</p> : null}

      <p
        aria-live="polite"
        className={feedback?.tone === 'error' ? 'text-xs text-destructive' : 'text-xs text-muted-foreground'}
      >
        {feedback?.text}
      </p>
      <Link href="/watchlists" className="text-xs text-muted-foreground underline-offset-2 hover:underline">
        Open watchlists
      </Link>
    </div>
  );
}
