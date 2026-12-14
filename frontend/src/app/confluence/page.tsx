'use client';

import { Suspense } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { ChevronLeft, ChevronRight, Info } from 'lucide-react';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import { ConfluenceTable } from '@/components/confluence/ConfluenceTable';
import { ControlShell } from '@/components/layout/ControlShell';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import {
  CONFLUENCE_COMPONENTS,
  CONFLUENCE_PAGE_SIZE,
  CONFLUENCE_PATH,
  MIN_TRADED_VALUE_OPTIONS,
  buildConfluenceSearchParams,
  hasNoScoredRows,
  noProvenEdge,
  noProvenSignalsHeading,
  parseConfluenceUrlState,
  toConfluenceParams,
  type ConfluenceDirection,
  type ConfluenceUrlState,
} from '@/lib/confluence';
import { formatDate, formatInteger, formatRupiahCompact } from '@/lib/format';
import { confluenceQuery, indexesQuery } from '@/lib/queries';

const TITLE = 'Confluence';
const SUBTITLE = 'Tickers ranked by how their live signals line up. A ranking aid, not a trade recommendation.';
// Radix Select items cannot have an empty value, so "all" and "any" use a sentinel.
const ANY = '__any__';

function ConfluenceContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const state = parseConfluenceUrlState((key) => searchParams.get(key));
  const result = useQuery({ ...confluenceQuery(toConfluenceParams(state)), placeholderData: keepPreviousData });
  const indexes = useQuery(indexesQuery(true)).data ?? [];

  const navigate = (next: ConfluenceUrlState) => {
    const query = buildConfluenceSearchParams(next);
    router.replace(query ? `${CONFLUENCE_PATH}?${query}` : CONFLUENCE_PATH, { scroll: false });
  };

  const data = result.data;
  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const lastPage = Math.max(0, Math.ceil(total / CONFLUENCE_PAGE_SIZE) - 1);
  const from = total === 0 ? 0 : state.page * CONFLUENCE_PAGE_SIZE + 1;
  const to = Math.min(total, (state.page + 1) * CONFLUENCE_PAGE_SIZE);
  const weights = data?.weights;
  const showNoScoredNotice = Boolean(data) && hasNoScoredRows(items, state.page);
  const showNoProvenEdgeNotice = Boolean(data) && !showNoScoredNotice && items.length > 0 && noProvenEdge(items);

  return (
    <ControlShell activeSection="confluence" title={TITLE} subtitle={SUBTITLE}>
      <div
        role="note"
        aria-label="Ranking aid, not a trade recommendation"
        className="flex gap-3 rounded-lg border border-amber-500/40 bg-amber-500/10 p-4 text-sm"
      >
        <Info className="mt-0.5 size-4 shrink-0 text-amber-700 dark:text-amber-300" aria-hidden="true" />
        <div className="space-y-1">
          <p className="font-semibold">Ranking aid, not a trade recommendation.</p>
          <p className="text-muted-foreground">
            The score only orders tickers by how their live signals agree. It does not say what to buy or sell, and
            StockHub places no orders. Most strategies are still unproven or show no edge, so the edge part (and
            freshness, when a strategy has no edge window) is often 0.
          </p>
        </div>
      </div>

      <section aria-labelledby="confluence-filters-title" className="flex flex-wrap items-end gap-4">
        <h2 id="confluence-filters-title" className="sr-only">
          Filters
        </h2>
        <div className="space-y-1.5">
          <span className="text-sm font-medium" id="confluence-direction-label">
            Direction
          </span>
          <ToggleGroup
            type="single"
            variant="outline"
            value={state.direction}
            onValueChange={(value) => {
              if (value) navigate({ ...state, direction: value as ConfluenceDirection, page: 0 });
            }}
            aria-labelledby="confluence-direction-label"
          >
            <ToggleGroupItem value="bullish" className="h-9 px-3 text-sm">
              Bullish
            </ToggleGroupItem>
            <ToggleGroupItem value="bearish" className="h-9 px-3 text-sm">
              Bearish
            </ToggleGroupItem>
          </ToggleGroup>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="confluence-index">Index</Label>
          <Select
            value={state.index || ANY}
            onValueChange={(value) => navigate({ ...state, index: value === ANY ? '' : value, page: 0 })}
          >
            <SelectTrigger id="confluence-index" className="w-44">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ANY}>All indexes</SelectItem>
              {indexes.map((index) => (
                <SelectItem key={index.id} value={index.code}>
                  {index.code}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="confluence-min-traded">Min 20-day median traded value</Label>
          <Select
            value={state.minTradedValue === null ? ANY : String(state.minTradedValue)}
            onValueChange={(value) =>
              navigate({ ...state, minTradedValue: value === ANY ? null : Number(value), page: 0 })
            }
          >
            <SelectTrigger id="confluence-min-traded" className="w-56">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ANY}>Any</SelectItem>
              {state.minTradedValue !== null &&
              !MIN_TRADED_VALUE_OPTIONS.some((option) => option === state.minTradedValue) ? (
                <SelectItem value={String(state.minTradedValue)}>
                  {formatRupiahCompact(state.minTradedValue)}
                </SelectItem>
              ) : null}
              {MIN_TRADED_VALUE_OPTIONS.map((option) => (
                <SelectItem key={option} value={String(option)}>
                  {formatRupiahCompact(option)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="flex h-9 items-center gap-2">
          <Switch
            id="confluence-experimental"
            checked={state.includeExperimental}
            onCheckedChange={(checked) => navigate({ ...state, includeExperimental: checked, page: 0 })}
          />
          <Label htmlFor="confluence-experimental">Include experimental signals (unvalidated)</Label>
        </div>
      </section>

      {result.error ? (
        <ErrorNotice title="Failed to load the confluence ranking" message={result.error.message} />
      ) : null}

      {!result.error ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-muted-foreground">
            <p aria-live="polite">
              {result.isPending
                ? 'Loading ranking...'
                : `${formatInteger(total)} ${total === 1 ? 'ticker' : 'tickers'} · ${state.direction} · ${
                    data?.horizon_bars ?? 20
                  }-bar horizon · as of ${formatDate(data?.as_of ?? null)}`}
            </p>
            {weights ? (
              <p>
                Weights:{' '}
                {CONFLUENCE_COMPONENTS.map(
                  ({ key, label }) => `${label.toLowerCase()} ${Math.round(weights[key] * 100)}%`,
                ).join(', ')}
              </p>
            ) : null}
          </div>

          {showNoScoredNotice ? (
            <div
              role="status"
              data-testid="confluence-no-scored-notice"
              className="rounded-lg border border-dashed bg-muted/20 p-4 text-sm"
            >
              <p className="font-semibold text-foreground">{noProvenSignalsHeading(state.index)}</p>
              <p className="mt-1 text-xs text-muted-foreground">
                {items.length > 0
                  ? 'Every ticker listed below has only no-edge signals in this direction, so no score is shown.'
                  : 'No ticker currently has a scored live signal with these filters. Experimental signals stay off by default because they are unvalidated.'}
              </p>
            </div>
          ) : showNoProvenEdgeNotice ? (
            <p
              data-testid="confluence-no-proven-edge-notice"
              className="rounded-lg border border-dashed bg-muted/20 p-3 text-xs text-muted-foreground"
            >
              No live signal on this page comes from a strategy with a proven edge yet, so every edge score is 0 and the
              ranking rests on agreement, freshness, liquidity and fundamentals.
            </p>
          ) : null}

          <ConfluenceTable
            items={items}
            direction={state.direction}
            rankOffset={state.page * CONFLUENCE_PAGE_SIZE}
            isLoading={result.isPending}
          />

          {total > CONFLUENCE_PAGE_SIZE ? (
            <nav aria-label="Pages" className="flex items-center justify-between gap-2 text-sm">
              <span className="text-muted-foreground">
                {formatInteger(from)} to {formatInteger(to)} of {formatInteger(total)}
              </span>
              <div className="flex gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={state.page === 0}
                  onClick={() => navigate({ ...state, page: state.page - 1 })}
                >
                  <ChevronLeft aria-hidden="true" /> Previous
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={state.page >= lastPage}
                  onClick={() => navigate({ ...state, page: state.page + 1 })}
                >
                  Next <ChevronRight aria-hidden="true" />
                </Button>
              </div>
            </nav>
          ) : null}
        </>
      ) : null}
    </ControlShell>
  );
}

export default function ConfluencePage() {
  return (
    <Suspense fallback={null}>
      <ConfluenceContent />
    </Suspense>
  );
}
