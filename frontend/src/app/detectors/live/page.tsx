'use client';

import { Suspense } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { Info } from 'lucide-react';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import { ShadowLeaderboardTable } from '@/components/detectors/ShadowLeaderboardTable';
import { ControlShell } from '@/components/layout/ControlShell';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';
import { ApiError } from '@/lib/api';
import { formatDate, formatInteger } from '@/lib/format';
import { detectorsQuery, indexesQuery, shadowLeaderboardQuery } from '@/lib/queries';
import {
  SHADOW_LEADERBOARD_PATH,
  WINDOW_OPTIONS,
  buildShadowLeaderboardSearchParams,
  parseShadowLeaderboardUrlState,
  LATE_SHARE_FLAG,
  detectionLag,
  summarizeShadow,
  toShadowLeaderboardParams,
  type ShadowLeaderboardUrlState,
} from '@/lib/shadowLeaderboard';

const TITLE = 'Live leaderboard';
const SUBTITLE = 'How each detector does on signals the daily scan found, priced from when they were seen.';
// Radix Select items cannot have an empty value, so "all markets" uses a sentinel.
const ALL = '__all__';

const plural = (n: number, word: string) => `${formatInteger(n)} ${word}${n === 1 ? '' : 's'}`;

function ShadowLeaderboardContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const state = parseShadowLeaderboardUrlState((key) => searchParams.get(key));
  const detectors = useQuery(detectorsQuery()).data?.detectors ?? [];
  const indexes = useQuery(indexesQuery(true)).data ?? [];
  const result = useQuery({
    ...shadowLeaderboardQuery(toShadowLeaderboardParams(state)),
    placeholderData: keepPreviousData,
  });

  const navigate = (next: ShadowLeaderboardUrlState) => {
    const query = buildShadowLeaderboardSearchParams(next);
    router.replace(query ? `${SHADOW_LEADERBOARD_PATH}?${query}` : SHADOW_LEADERBOARD_PATH, { scroll: false });
  };

  const detectorName = (id: string) => detectors.find((d) => d.id === id)?.name ?? id;
  const data = result.data;
  const summary = data ? summarizeShadow(data.detectors) : null;
  const belowZero = data?.detectors.filter((r) => r.status === 'below_zero') ?? [];
  const late = data?.detectors.filter((r) => detectionLag(r).late) ?? [];

  const error = result.error;
  const errorTitle =
    error instanceof ApiError && error.status === 404
      ? 'Market not found'
      : error instanceof ApiError && error.status === 400
        ? 'Invalid leaderboard settings'
        : 'Could not load the live leaderboard';

  return (
    <ControlShell activeSection="live" title={TITLE} subtitle={SUBTITLE}>
      <div role="note" className="flex gap-3 rounded-lg border bg-muted/30 p-4 text-sm">
        <Info className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        <p className="text-muted-foreground">
          Paper, in-sample results, not validated. Only signals the daily scan stored within {data?.live_lag_days ?? 5}{' '}
          days of their date count as live; backfilled history is left out. Each live trade enters at the open of the
          first bar after it was seen (the first fill you could get after the evening scan) and exits at its graded
          exit, after fees. Signals that resolved before that entry give no trade. The paper portfolio is simulated, no
          orders are placed. Most detectors will show a low sample until live trades build up. This is a research view,
          not a trade recommendation.
        </p>
      </div>

      <section aria-labelledby="shadow-pickers-title" className="flex flex-wrap items-end gap-4">
        <h2 id="shadow-pickers-title" className="sr-only">
          Choose the market and window
        </h2>
        <div className="space-y-1.5">
          <Label htmlFor="shadow-scope">Scope</Label>
          <Select
            value={state.index ?? ALL}
            onValueChange={(value) => navigate({ ...state, index: value === ALL ? null : value })}
          >
            <SelectTrigger id="shadow-scope" className="w-44">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>All markets</SelectItem>
              {indexes.map((index) => (
                <SelectItem key={index.id} value={index.code}>
                  {index.code}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="shadow-window">Rolling window</Label>
          <Select
            value={String(state.windowDays)}
            onValueChange={(value) => navigate({ ...state, windowDays: Number(value) })}
          >
            <SelectTrigger id="shadow-window" className="w-36">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {WINDOW_OPTIONS.map((days) => (
                <SelectItem key={days} value={String(days)}>
                  {days} days
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </section>

      {error ? (
        <ErrorNotice title={errorTitle} message={error.message} />
      ) : data && summary ? (
        <section aria-labelledby="shadow-results-title" className="space-y-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 id="shadow-results-title" className="text-base font-semibold">
              {plural(summary.detectors, 'detector')} · {plural(summary.liveTrades, 'live trade')} in {data.window_days}{' '}
              days
            </h2>
            <p className="text-xs text-muted-foreground" data-testid="shadow-meta">
              Scope {data.index_code ?? 'all markets'} · as of {formatDate(data.as_of)} · status needs {data.min_trades}{' '}
              trades
            </p>
          </div>

          {belowZero.length > 0 ? (
            <div
              role="note"
              className="flex gap-3 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-sm text-amber-900 dark:text-amber-200"
              data-testid="shadow-below-zero-note"
            >
              <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              <p>
                Below zero (live): {belowZero.map((r) => detectorName(r.detector_id)).join(', ')}. Their average paper
                return is below zero over at least {data.min_trades} live trades in this window. That is the sign of the
                mean, not a significance test or a validated verdict on the detector.
              </p>
            </div>
          ) : null}

          {late.length > 0 ? (
            <div
              role="note"
              className="flex gap-3 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-sm text-amber-900 dark:text-amber-200"
              data-testid="shadow-late-note"
            >
              <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              <p>
                Mostly too late to trade: {late.map((r) => detectorName(r.detector_id)).join(', ')}. At least{' '}
                {Math.round(LATE_SHARE_FLAG * 100)}% of their live signals resolved before the live entry, so their
                graded results overstate what could be traded.
              </p>
            </div>
          ) : null}

          {data.detectors.length === 0 ? (
            <p className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">
              No detectors to show for this scope.
            </p>
          ) : (
            <ShadowLeaderboardTable rows={data.detectors} minTrades={data.min_trades} detectorName={detectorName} />
          )}
        </section>
      ) : (
        <Skeleton className="h-72 w-full" aria-busy="true" aria-label="Loading leaderboard" />
      )}
    </ControlShell>
  );
}

export default function ShadowLeaderboardPage() {
  return (
    <Suspense fallback={null}>
      <ShadowLeaderboardContent />
    </Suspense>
  );
}
