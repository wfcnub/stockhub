'use client';

import { Suspense } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { ChevronLeft, ChevronRight, Info } from 'lucide-react';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import { ConfluenceTable } from '@/components/confluence/ConfluenceTable';
import { ControlShell } from '@/components/layout/ControlShell';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import {
  CONFLUENCE_PAGE_SIZE,
  CONFLUENCE_PATH,
  GROUP_MARKET_WIDE_LABEL,
  MIN_TRADED_VALUE_OPTIONS,
  buildConfluenceSearchParams,
  hasNoRankedRows,
  noProvenEdge,
  noRankedSignalsHeading,
  nothingActionableHeading,
  parseConfluenceUrlState,
  toConfluenceParams,
  type ConfluenceDirection,
  type ConfluenceUrlState,
} from '@/lib/confluence';
import { formatDate, formatInteger, formatRupiahCompact } from '@/lib/format';
import { confluenceQuery, indexesQuery } from '@/lib/queries';
import { ACTIONABLE_FILTER_LABEL, NOTHING_ACTIONABLE_DETAIL } from '@/lib/signalAudit';

const TITLE = 'Confluence';
const SUBTITLE =
  'Tickers ordered by signal agreement count and freshness. Ranking not validated; not a trade recommendation.';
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
  const showNothingActionable = Boolean(data) && state.actionableOnly && total === 0 && items.length === 0;
  const showNoRankedNotice = Boolean(data) && !state.actionableOnly && hasNoRankedRows(items, state.page);
  const showNoProvenEdgeNotice =
    Boolean(data) && !state.actionableOnly && !showNoRankedNotice && items.length > 0 && noProvenEdge(items);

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
            Rows are ordered by net detector agreement count and then freshness, with no composite score. This ranking
            is not validated, does not say what to buy or sell, and StockHub places no orders.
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
            id="confluence-actionable-only"
            checked={state.actionableOnly}
            onCheckedChange={(checked) => navigate({ ...state, actionableOnly: checked, page: 0 })}
          />
          <Label htmlFor="confluence-actionable-only">{ACTIONABLE_FILTER_LABEL}</Label>
        </div>

        <div className="flex h-9 items-center gap-2">
          <Switch
            id="confluence-experimental"
            checked={state.includeExperimental}
            onCheckedChange={(checked) => navigate({ ...state, includeExperimental: checked, page: 0 })}
          />
          <Label htmlFor="confluence-experimental">Include experimental signals (unvalidated)</Label>
        </div>

        <div className="flex h-9 items-center gap-2">
          <Switch
            id="confluence-group-market-wide"
            checked={state.groupMarketWide}
            onCheckedChange={(checked) => navigate({ ...state, groupMarketWide: checked })}
          />
          <Label htmlFor="confluence-group-market-wide">{GROUP_MARKET_WIDE_LABEL}</Label>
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
            <Badge
              variant="outline"
              data-testid="confluence-not-validated"
              className="border-amber-500/40 bg-amber-500/10 text-amber-800 dark:text-amber-200"
            >
              Ranking not validated
            </Badge>
          </div>

          {showNothingActionable ? (
            <div
              role="status"
              data-testid="confluence-nothing-actionable"
              className="rounded-lg border border-dashed bg-muted/20 p-4 text-sm"
            >
              <p className="font-semibold text-foreground">{nothingActionableHeading(state.index)}</p>
              <p className="mt-1 text-xs text-muted-foreground">{NOTHING_ACTIONABLE_DETAIL}</p>
            </div>
          ) : showNoRankedNotice ? (
            <div
              role="status"
              data-testid="confluence-no-scored-notice"
              className="rounded-lg border border-dashed bg-muted/20 p-4 text-sm"
            >
              <p className="font-semibold text-foreground">{noRankedSignalsHeading(state.index)}</p>
              <p className="mt-1 text-xs text-muted-foreground">
                {items.length > 0
                  ? 'Every ticker listed below has only no-edge signals in this direction.'
                  : 'No ticker currently has a live signal with these filters. Experimental signals stay off by default because they are unvalidated.'}
              </p>
            </div>
          ) : showNoProvenEdgeNotice ? (
            <p
              data-testid="confluence-no-proven-edge-notice"
              className="rounded-lg border border-dashed bg-muted/20 p-3 text-xs text-muted-foreground"
            >
              No live signal on this page has edge credit; rows are ordered by agreement count and freshness.
            </p>
          ) : null}

          {state.groupMarketWide && items.length > 0 ? (
            <p data-testid="confluence-group-note" className="text-xs text-muted-foreground">
              {items.some((item) => item.market_wide_move)
                ? 'Grouped within this page only; rank numbers are unchanged. Signals in one move are closer to one event than to separate ones.'
                : 'No row on this page is part of a market-wide move.'}
            </p>
          ) : null}

          <ConfluenceTable
            groupMarketWide={state.groupMarketWide}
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
