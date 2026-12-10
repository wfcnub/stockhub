'use client';

import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { Suspense, useState, type FormEvent } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Bookmark, Pencil, Plus, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import { ControlShell } from '@/components/layout/ControlShell';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { WatchlistNameDialog } from '@/components/watchlists/WatchlistNameDialog';
import { WatchlistTable } from '@/components/watchlists/WatchlistTable';
import { useWatchlistMutations } from '@/components/watchlists/useWatchlistMutations';
import { WATCHLIST_WRITES_DISABLED_MESSAGE, WATCHLIST_WRITES_ENABLED } from '@/lib/api';
import { formatInteger } from '@/lib/format';
import { watchlistQuery, watchlistsQuery } from '@/lib/queries';
import {
  WATCHLIST_ITEM_LIMIT,
  WATCHLIST_LIMIT,
  WATCHLIST_PARAM,
  isPlausibleSymbol,
  normalizeSymbol,
  parseWatchlistParam,
  pickWatchlistId,
  watchlistErrorMessage,
} from '@/lib/watchlists';
import type { WatchlistSummary } from '@/types';

const TITLE = 'Watchlists';
const SUBTITLE = 'Tickers you follow, with their open signals and track record.';

function WatchlistsContent() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const listsResult = useQuery(watchlistsQuery());
  const lists = listsResult.data ?? [];
  const selectedId = pickWatchlistId(parseWatchlistParam(searchParams.get(WATCHLIST_PARAM)), lists);
  const mutations = useWatchlistMutations();

  const [dialog, setDialog] = useState<'create' | 'rename' | null>(null);
  const [dialogError, setDialogError] = useState<string | null>(null);

  const select = (id: number | null) => {
    const params = new URLSearchParams(searchParams.toString());
    if (id === null) params.delete(WATCHLIST_PARAM);
    else params.set(WATCHLIST_PARAM, String(id));
    const query = params.toString();
    router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
  };

  const selected = lists.find((list) => list.id === selectedId) ?? null;
  const names = lists.map((list) => list.name);

  const openDialog = (mode: 'create' | 'rename') => {
    setDialogError(null);
    setDialog(mode);
  };

  const submitName = async (name: string) => {
    setDialogError(null);
    try {
      if (dialog === 'rename' && selected) {
        const renamed = await mutations.rename.mutateAsync({ id: selected.id, name });
        toast.success(`Renamed to ${renamed.name}.`);
      } else {
        const created = await mutations.create.mutateAsync(name);
        toast.success(`Watchlist ${created.name} created.`);
        select(created.id);
      }
      setDialog(null);
    } catch (error) {
      setDialogError(watchlistErrorMessage(error, 'Could not save the watchlist.'));
    }
  };

  const canCreate = WATCHLIST_WRITES_ENABLED && lists.length < WATCHLIST_LIMIT;

  return (
    <ControlShell activeSection="watchlists" title={TITLE} subtitle={SUBTITLE}>
      <div className="grid gap-6 2xl:grid-cols-[16rem_minmax(0,1fr)]">
        <Card className="h-fit gap-3 py-4">
          <CardHeader className="flex flex-row items-center justify-between gap-2 px-4">
            <CardTitle className="text-base">Your lists</CardTitle>
            {WATCHLIST_WRITES_ENABLED ? (
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="gap-1"
                disabled={!canCreate}
                onClick={() => openDialog('create')}
              >
                <Plus className="size-4" aria-hidden="true" />
                New watchlist
              </Button>
            ) : null}
          </CardHeader>
          <CardContent className="px-2">
            {listsResult.isPending ? (
              <div className="grid gap-2 px-2" aria-busy="true">
                <Skeleton className="h-8" />
                <Skeleton className="h-8" />
              </div>
            ) : listsResult.error ? (
              <ErrorNotice title="Could not load watchlists" message={listsResult.error.message} />
            ) : lists.length === 0 ? (
              <p className="px-2 text-sm text-muted-foreground">No watchlists yet.</p>
            ) : (
              <WatchlistNav lists={lists} selectedId={selectedId} onSelect={select} />
            )}
            {WATCHLIST_WRITES_ENABLED && lists.length >= WATCHLIST_LIMIT ? (
              <p className="mt-2 px-2 text-xs text-muted-foreground">
                You have the maximum of {WATCHLIST_LIMIT} watchlists.
              </p>
            ) : null}
          </CardContent>
        </Card>

        <section aria-label="Watchlist detail" className="min-w-0">
          {listsResult.isPending ? (
            <Skeleton className="h-80 rounded-xl" />
          ) : listsResult.error ? null : selected ? (
            <WatchlistDetailCard
              key={selected.id}
              summary={selected}
              onRename={() => openDialog('rename')}
              onDeleted={() => select(null)}
            />
          ) : (
            <EmptyState onCreate={canCreate ? () => openDialog('create') : null} />
          )}
        </section>
      </div>

      <WatchlistNameDialog
        open={dialog !== null}
        onOpenChange={(open) => {
          if (!open) setDialog(null);
        }}
        mode={dialog ?? 'create'}
        initialName={dialog === 'rename' ? selected?.name : undefined}
        existingNames={names}
        pending={mutations.create.isPending || mutations.rename.isPending}
        serverError={dialogError}
        onSubmit={submitName}
      />
    </ControlShell>
  );
}

function WatchlistNav({
  lists,
  selectedId,
  onSelect,
}: {
  lists: readonly WatchlistSummary[];
  selectedId: number | null;
  onSelect: (id: number) => void;
}) {
  return (
    <ul className="flex flex-wrap gap-1 2xl:grid 2xl:gap-0.5" aria-label="Watchlists">
      {lists.map((list) => {
        const active = list.id === selectedId;
        return (
          <li key={list.id}>
            <button
              type="button"
              aria-current={active ? 'true' : undefined}
              onClick={() => onSelect(list.id)}
              className={`flex max-w-64 items-center justify-between gap-3 rounded-md px-2 py-1.5 2xl:w-full 2xl:max-w-none text-left text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                active ? 'bg-muted font-medium' : 'hover:bg-muted/60'
              }`}
            >
              <span className="truncate">{list.name}</span>
              <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
                {formatInteger(list.item_count)}
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function EmptyState({ onCreate }: { onCreate: (() => void) | null }) {
  return (
    <Card className="items-center gap-3 py-12 text-center">
      <Bookmark className="size-8 text-muted-foreground" aria-hidden="true" />
      <p className="font-medium">Follow tickers in a watchlist</p>
      <p className="max-w-sm text-sm text-muted-foreground">
        A watchlist shows each ticker&apos;s last price, open signals and how past signals worked out.
      </p>
      {onCreate ? (
        <Button type="button" onClick={onCreate} className="gap-1">
          <Plus className="size-4" aria-hidden="true" />
          New watchlist
        </Button>
      ) : !WATCHLIST_WRITES_ENABLED ? (
        <p className="text-sm text-muted-foreground">{WATCHLIST_WRITES_DISABLED_MESSAGE}</p>
      ) : null}
    </Card>
  );
}

function WatchlistDetailCard({
  summary,
  onRename,
  onDeleted,
}: {
  summary: WatchlistSummary;
  onRename: () => void;
  onDeleted: () => void;
}) {
  const detailResult = useQuery(watchlistQuery(summary.id));
  const { remove, addItem, removeItem } = useWatchlistMutations();
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [symbolInput, setSymbolInput] = useState('');
  const [addError, setAddError] = useState<string | null>(null);
  const [removingSymbol, setRemovingSymbol] = useState<string | null>(null);

  const items = detailResult.data?.items ?? [];
  const full = summary.item_count >= WATCHLIST_ITEM_LIMIT;

  const submitSymbol = async (event: FormEvent) => {
    event.preventDefault();
    const symbol = normalizeSymbol(symbolInput);
    if (!isPlausibleSymbol(symbol)) {
      setAddError('Enter a ticker symbol, e.g. BBCA.');
      return;
    }
    setAddError(null);
    try {
      await addItem.mutateAsync({ id: summary.id, symbol });
      setSymbolInput('');
      toast.success(`${symbol} added to ${summary.name}.`);
    } catch (error) {
      setAddError(watchlistErrorMessage(error, 'Could not add the ticker.'));
    }
  };

  const removeSymbol = async (symbol: string) => {
    setRemovingSymbol(symbol);
    try {
      await removeItem.mutateAsync({ id: summary.id, symbol });
      toast.success(`${symbol} removed from ${summary.name}.`);
    } catch (error) {
      toast.error(watchlistErrorMessage(error, `Could not remove ${symbol}.`));
    } finally {
      setRemovingSymbol(null);
    }
  };

  const deleteList = async () => {
    try {
      await remove.mutateAsync(summary.id);
      toast.success(`Watchlist ${summary.name} deleted.`);
      setConfirmDelete(false);
      onDeleted();
    } catch (error) {
      toast.error(watchlistErrorMessage(error, 'Could not delete the watchlist.'));
    }
  };

  return (
    <Card className="gap-4 py-4" data-testid="watchlist-detail">
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3 px-4">
        <div className="min-w-0">
          <CardTitle className="truncate text-lg">{summary.name}</CardTitle>
          <p className="text-sm text-muted-foreground">
            {formatInteger(summary.item_count)} {summary.item_count === 1 ? 'ticker' : 'tickers'}
          </p>
        </div>
        {WATCHLIST_WRITES_ENABLED ? (
          <div className="flex gap-2">
            <Button type="button" variant="outline" size="sm" className="gap-1" onClick={onRename}>
              <Pencil className="size-3.5" aria-hidden="true" />
              Rename
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="gap-1 text-destructive hover:text-destructive"
              onClick={() => setConfirmDelete(true)}
            >
              <Trash2 className="size-3.5" aria-hidden="true" />
              Delete
            </Button>
          </div>
        ) : null}
      </CardHeader>

      <CardContent className="grid gap-4 px-4">
        {WATCHLIST_WRITES_ENABLED ? (
          <form onSubmit={submitSymbol} className="grid gap-1.5" noValidate>
            <div className="flex max-w-sm gap-2">
              <Input
                aria-label="Ticker symbol to add"
                placeholder="Add a ticker, e.g. BBCA"
                value={symbolInput}
                onChange={(event) => setSymbolInput(event.target.value)}
                disabled={full}
                autoCapitalize="characters"
                spellCheck={false}
              />
              <Button type="submit" disabled={full || addItem.isPending}>
                Add
              </Button>
            </div>
            {full ? (
              <p className="text-xs text-muted-foreground">
                This list has the maximum of {WATCHLIST_ITEM_LIMIT} tickers.
              </p>
            ) : null}
            {addError ? (
              <p role="alert" className="text-sm text-destructive">
                {addError}
              </p>
            ) : null}
          </form>
        ) : (
          <p className="text-sm text-muted-foreground">{WATCHLIST_WRITES_DISABLED_MESSAGE}</p>
        )}

        {detailResult.isPending ? (
          <Skeleton className="h-48 rounded-lg" />
        ) : detailResult.error ? (
          <ErrorNotice title="Could not load this watchlist" message={detailResult.error.message} />
        ) : items.length === 0 ? (
          <p className="rounded-lg border border-dashed px-4 py-8 text-center text-sm text-muted-foreground">
            No tickers yet. Add one above, or use &ldquo;Add to watchlist&rdquo; on a ticker page or in the screener.
          </p>
        ) : (
          <WatchlistTable
            items={items}
            canEdit={WATCHLIST_WRITES_ENABLED}
            removingSymbol={removingSymbol}
            onRemove={removeSymbol}
          />
        )}
      </CardContent>

      <AlertDialog open={confirmDelete} onOpenChange={setConfirmDelete}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete {summary.name}?</AlertDialogTitle>
            <AlertDialogDescription>
              This removes the list and its {formatInteger(summary.item_count)} tickers. Signals and price data are not
              affected.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              disabled={remove.isPending}
              onClick={(event) => {
                event.preventDefault();
                void deleteList();
              }}
            >
              Delete
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Card>
  );
}

function WatchlistsLoading() {
  return (
    <ControlShell activeSection="watchlists" title={TITLE} subtitle="Loading watchlists...">
      <div className="grid gap-6 2xl:grid-cols-[16rem_minmax(0,1fr)]" aria-busy="true">
        <Skeleton className="h-48 rounded-xl" />
        <Skeleton className="h-80 rounded-xl" />
      </div>
    </ControlShell>
  );
}

export default function WatchlistsPage() {
  return (
    <Suspense fallback={<WatchlistsLoading />}>
      <WatchlistsContent />
    </Suspense>
  );
}
