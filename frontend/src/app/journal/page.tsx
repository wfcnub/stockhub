'use client';

import { Suspense, useEffect, useState, type FormEvent } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { ChevronLeft, ChevronRight, Plus } from 'lucide-react';
import { toast } from 'sonner';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import { JournalSummaryCards } from '@/components/journal/JournalSummaryCards';
import { JournalTradeDialog, type JournalDialogMode } from '@/components/journal/JournalTradeDialog';
import { JournalTradeTable } from '@/components/journal/JournalTradeTable';
import { useJournalMutations } from '@/components/journal/useJournalMutations';
import { ControlShell } from '@/components/layout/ControlShell';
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
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { JOURNAL_WRITES_DISABLED_MESSAGE, JOURNAL_WRITES_ENABLED } from '@/lib/api';
import { formatDate, formatInteger } from '@/lib/format';
import {
  JOURNAL_PAGE_SIZE,
  JOURNAL_PATH,
  JOURNAL_STATUS_FILTERS,
  buildJournalSearchParams,
  chartRangeSince,
  emptyJournalForm,
  hasLogTradePrefill,
  journalCloseForm,
  journalFormFromPrefill,
  journalFormFromTrade,
  nextOpenAfter,
  paperTradeThesis,
  parseJournalUrlState,
  readPaperTradeInfo,
  toCreateBody,
  toJournalTradesParams,
  toUpdateBody,
  todayIso,
  type JournalFormValues,
  type JournalStatusFilter,
  type JournalUrlState,
  type NormalizedJournalTrade,
  type PaperTradeInfo,
} from '@/lib/journal';
import { chartQuery, journalSummaryQuery, journalTradesQuery } from '@/lib/queries';
import type { JournalTrade } from '@/types';

const TITLE = 'Trade journal';
const SUBTITLE = 'Trades you made, logged by hand, with P&L, R and how they compare with the signal.';

const STATUS_LABELS: Record<JournalStatusFilter, string> = { all: 'All', open: 'Open', closed: 'Closed' };

interface DialogState {
  mode: JournalDialogMode;
  values: JournalFormValues;
  trade: JournalTrade | null;
  /** Set for "Log as paper trade" (#305); `entryFound` is false when the next bar is not stored yet. */
  paper?: { entryFound: boolean };
}

interface PendingPaperTrade {
  info: PaperTradeInfo;
  values: JournalFormValues;
}

function JournalContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const state = parseJournalUrlState((key) => searchParams.get(key));
  const tradesResult = useQuery({
    ...journalTradesQuery(toJournalTradesParams(state)),
    placeholderData: keepPreviousData,
  });
  const summaryResult = useQuery(journalSummaryQuery());
  const mutations = useJournalMutations();

  // "Log trade" on a signal links here with the trade prefilled; the form opens once on arrival.
  const prefill = hasLogTradePrefill((key) => searchParams.get(key));
  // "Log as paper trade" waits for the price history so the entry is the next open after the signal.
  const [pendingPaper, setPendingPaper] = useState<PendingPaperTrade | null>(() => {
    if (!prefill || !JOURNAL_WRITES_ENABLED) return null;
    const get = (key: string) => searchParams.get(key);
    const info = readPaperTradeInfo(get);
    if (!info) return null;
    const values = journalFormFromPrefill(get, todayIso());
    if (!values.symbol) return null;
    return { info, values: { ...values, thesis: paperTradeThesis(info, (iso) => formatDate(iso)) } };
  });
  const [dialogState, setDialogState] = useState<DialogState | null>(() =>
    prefill && JOURNAL_WRITES_ENABLED && !pendingPaper
      ? { mode: 'create', values: journalFormFromPrefill((key) => searchParams.get(key), todayIso()), trade: null }
      : null,
  );
  const paperChart = useQuery({
    ...chartQuery(pendingPaper?.values.symbol ?? '', {
      range: chartRangeSince(pendingPaper?.info.signalDate ?? todayIso(), todayIso()),
    }),
    enabled: pendingPaper !== null,
  });
  // The paper-trade form opens once the price history has loaded (or failed, leaving the entry blank).
  const paperFill =
    pendingPaper && paperChart.data
      ? nextOpenAfter(
          paperChart.data.data.map((point) => ({ date: point.date, ...point.price })),
          pendingPaper.info.signalDate,
        )
      : null;
  const paperDialog: DialogState | null =
    pendingPaper && !paperChart.isPending
      ? {
          mode: 'create',
          values: paperFill
            ? { ...pendingPaper.values, entryDate: paperFill.date, entryPrice: String(paperFill.price) }
            : pendingPaper.values,
          trade: null,
          paper: { entryFound: paperFill !== null },
        }
      : null;
  const dialog = dialogState ?? paperDialog;
  const setDialog = (next: DialogState | null) => {
    setPendingPaper(null);
    setDialogState(next);
  };
  const [pendingDelete, setPendingDelete] = useState<JournalTrade | null>(null);
  const [tickerInput, setTickerInput] = useState(state.symbol);

  const navigate = (next: JournalUrlState) => {
    const query = buildJournalSearchParams(next);
    router.replace(query ? `${JOURNAL_PATH}?${query}` : JOURNAL_PATH, { scroll: false });
  };

  // Drop the prefill params so a reload or a shared link does not open the form again.
  useEffect(() => {
    if (!prefill) return;
    const query = buildJournalSearchParams(parseJournalUrlState((key) => searchParams.get(key)));
    router.replace(query ? `${JOURNAL_PATH}?${query}` : JOURNAL_PATH, { scroll: false });
  }, [prefill, router, searchParams]);

  const data = tradesResult.data;
  const total = data?.total ?? 0;
  const trades = data?.trades ?? [];
  const maxPage = Math.max(0, Math.ceil(total / JOURNAL_PAGE_SIZE) - 1);

  // A page past the end (after deletes, or a stale link) moves back to the last page.
  useEffect(() => {
    if (data && state.page > maxPage) navigate({ ...state, page: maxPage });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, maxPage, state.page]);

  const save = async (trade: NormalizedJournalTrade) => {
    if (!dialog) return;
    if (dialog.mode === 'create') {
      const created = await mutations.create.mutateAsync(toCreateBody(trade));
      toast.success(`Logged ${created.symbol} ${created.side} from ${formatDate(created.entry_date)}.`);
    } else if (dialog.trade) {
      const updated = await mutations.update.mutateAsync({ id: dialog.trade.id, body: toUpdateBody(trade) });
      toast.success(
        dialog.mode === 'close' && updated.status === 'closed'
          ? `Closed ${updated.symbol}.`
          : `Saved ${updated.symbol}.`,
      );
    }
    setDialog(null);
  };

  const confirmDelete = async () => {
    if (!pendingDelete) return;
    const trade = pendingDelete;
    try {
      await mutations.remove.mutateAsync(trade.id);
      toast.success(`Deleted the ${trade.symbol} entry.`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Could not delete the entry.');
    } finally {
      setPendingDelete(null);
    }
  };

  const applyTicker = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    navigate({ ...state, symbol: tickerInput.trim().toUpperCase(), page: 0 });
  };

  const filtered = state.status !== 'all' || state.symbol !== '';
  const from = total === 0 ? 0 : state.page * JOURNAL_PAGE_SIZE + 1;
  const to = Math.min(total, (state.page + 1) * JOURNAL_PAGE_SIZE);

  return (
    <ControlShell activeSection="journal" title={TITLE} subtitle={SUBTITLE}>
      <p className="rounded-lg border border-dashed bg-muted/20 p-3 text-xs text-muted-foreground">
        Bookkeeping only: you type in trades you placed with your broker. StockHub has no broker connection and never
        places orders.
      </p>

      {summaryResult.error ? (
        <ErrorNotice title="Failed to load the journal summary" message={summaryResult.error.message} />
      ) : (
        <JournalSummaryCards summary={summaryResult.data} isLoading={summaryResult.isPending} />
      )}

      <section aria-labelledby="journal-trades-title" className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="flex flex-wrap items-end gap-3">
            <h2 id="journal-trades-title" className="sr-only">
              Trades
            </h2>
            <ToggleGroup
              type="single"
              variant="outline"
              value={state.status}
              onValueChange={(value) => {
                if (value) navigate({ ...state, status: value as JournalStatusFilter, page: 0 });
              }}
              aria-label="Trade status"
            >
              {JOURNAL_STATUS_FILTERS.map((status) => (
                <ToggleGroupItem key={status} value={status} className="h-9 px-3 text-sm">
                  {STATUS_LABELS[status]}
                </ToggleGroupItem>
              ))}
            </ToggleGroup>
            <form className="flex items-end gap-2" onSubmit={applyTicker} aria-label="Filter by ticker">
              <div className="space-y-1.5">
                <Label htmlFor="journal-ticker-filter" className="text-xs text-muted-foreground">
                  Ticker
                </Label>
                <Input
                  id="journal-ticker-filter"
                  value={tickerInput}
                  placeholder="All tickers"
                  className="h-9 w-36 font-mono uppercase"
                  onChange={(event) => setTickerInput(event.target.value)}
                />
              </div>
              <Button type="submit" variant="outline" size="sm" className="h-9">
                Filter
              </Button>
              {state.symbol ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="h-9"
                  onClick={() => {
                    setTickerInput('');
                    navigate({ ...state, symbol: '', page: 0 });
                  }}
                >
                  Clear
                </Button>
              ) : null}
            </form>
          </div>
          {JOURNAL_WRITES_ENABLED ? (
            <Button
              type="button"
              onClick={() => setDialog({ mode: 'create', values: emptyJournalForm(todayIso()), trade: null })}
            >
              <Plus data-icon="inline-start" />
              Log trade
            </Button>
          ) : (
            <p className="text-xs text-muted-foreground">{JOURNAL_WRITES_DISABLED_MESSAGE}</p>
          )}
        </div>

        {tradesResult.error ? (
          <ErrorNotice title="Failed to load trades" message={tradesResult.error.message} />
        ) : tradesResult.isPending ? (
          <Skeleton className="h-64 w-full rounded-xl" aria-label="Loading trades" />
        ) : trades.length === 0 ? (
          <div className="rounded-xl border border-dashed p-8 text-center text-sm text-muted-foreground">
            {filtered ? (
              'No trades match these filters.'
            ) : (
              <>
                <p className="font-medium text-foreground">No trades yet.</p>
                <p className="mt-1">
                  Log one here, or open a signal in a ticker&apos;s signal history and choose &quot;Log trade&quot;.
                </p>
              </>
            )}
          </div>
        ) : (
          <>
            <JournalTradeTable
              trades={trades}
              writesEnabled={JOURNAL_WRITES_ENABLED}
              onEdit={(trade) => setDialog({ mode: 'edit', values: journalFormFromTrade(trade), trade })}
              onClose={(trade) => setDialog({ mode: 'close', values: journalCloseForm(trade, todayIso()), trade })}
              onDelete={setPendingDelete}
            />
            <nav className="flex items-center justify-between gap-3 text-sm" aria-label="Trade pages">
              <p className="text-muted-foreground tabular-nums">
                Showing {formatInteger(from)} to {formatInteger(to)} of {formatInteger(total)} trades
              </p>
              {maxPage > 0 ? (
                <div className="flex items-center gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={state.page === 0}
                    onClick={() => navigate({ ...state, page: state.page - 1 })}
                  >
                    <ChevronLeft data-icon="inline-start" />
                    Previous
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={state.page >= maxPage}
                    onClick={() => navigate({ ...state, page: state.page + 1 })}
                  >
                    Next
                    <ChevronRight data-icon="inline-end" />
                  </Button>
                </div>
              ) : null}
            </nav>
          </>
        )}
      </section>

      <JournalTradeDialog
        open={dialog !== null}
        mode={dialog?.mode ?? 'create'}
        paper={dialog?.paper}
        initialValues={dialog?.values ?? emptyJournalForm(todayIso())}
        onSubmit={save}
        onOpenChange={(open) => {
          if (!open) setDialog(null);
        }}
      />

      <AlertDialog open={pendingDelete !== null} onOpenChange={(open) => !open && setPendingDelete(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete this journal entry?</AlertDialogTitle>
            <AlertDialogDescription>
              {pendingDelete
                ? `${pendingDelete.symbol} ${pendingDelete.side} from ${formatDate(pendingDelete.entry_date)} is removed from the journal and its stats. This cannot be undone.`
                : null}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep it</AlertDialogCancel>
            <AlertDialogAction variant="destructive" onClick={confirmDelete}>
              Delete
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </ControlShell>
  );
}

export default function JournalPage() {
  return (
    <Suspense fallback={<Skeleton className="m-8 h-96" />}>
      <JournalContent />
    </Suspense>
  );
}
