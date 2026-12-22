'use client';

import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ControlShell } from '@/components/layout/ControlShell';
import { DivergenceScreener } from '@/components/screener/DivergenceScreener';
import { EdgeGateToggle } from '@/components/screener/EdgeGateToggle';
import { FundamentalsScreener } from '@/components/screener/FundamentalsScreener';
import { AmountCurrencyProvider, AmountCurrencyToggle } from '@/components/screener/AmountCurrency';
import { MarketFilterBar } from '@/components/screener/MarketFilterBar';
import { PHONE_TOUCH_TARGETS, PhoneFiltersButton } from '@/components/screener/PhoneFilters';
import { ScreenerPagination } from '@/components/screener/ScreenerControls';
import { TriangleScreener } from '@/components/screener/TriangleScreener';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { detectorsQuery, divergenceScreenerQuery, triangleScreenerQuery } from '@/lib/queries';
import { hydrateDetectorRegistry } from '@/lib/chartPageState';
import { ACTIONABLE_FILTER_LABEL, applyScreenerRatingFilter, resolveTickerEdgeStatus } from '@/lib/signalAudit';
import { activeFilterCount, parseFundamentalsUrlState } from '@/lib/fundamentalsScreener';
import { applyMarketParams, liquidityCurrency } from '@/lib/markets';
import type { MarketFilter } from '@/lib/markets';
import {
  DEFAULT_AGGRESSIVE_RIGHT_MAX,
  DEFAULT_AGGRESSIVE_RIGHT_MIN,
  DEFAULT_CONFIRMED_RIGHT_MAX,
  DEFAULT_CONFIRMED_RIGHT_MIN,
  DEFAULT_ITEMS_PER_PAGE,
  DEFAULT_LOOKBACK_DAYS,
  DEFAULT_PIVOT_LEFT_WINDOW,
  DEFAULT_TRIANGLE_LOOKBACK_BARS,
  DEFAULT_TRIANGLE_MIN_CONFIDENCE,
  DEFAULT_TRIANGLE_PIVOT_LEFT,
  DEFAULT_TRIANGLE_PIVOT_RIGHT,
  EMPTY_DIVERGENCE_RESULTS,
  EMPTY_TRIANGLE_RESULTS,
  ITEMS_PER_PAGE_OPTIONS,
  LOOKBACK_DAYS_OPTIONS,
  buildDivergenceQueryParams,
  buildScreenerSearchParams,
  buildTriangleQueryParams,
  countActiveScreenerFilters,
  divergenceTickerHref,
  filterDivergenceResults,
  filterTriangleResults,
  getMaxPage,
  getVisibleRange,
  isTriangleResultTruncated,
  normalizeDivergenceResults,
  paginate,
  parseScreenerUrlState,
  resolveTriangleState,
  summarizeDivergences,
  summarizeTriangles,
  triangleTickerHref,
  updateDivergenceWindow,
} from '@/lib/screenerLogic';
import type {
  DivergenceSettings,
  DivergenceWindowField,
  GradeFilter,
  ScreenerMode,
  ScreenerTicker,
  ScreenerUrlState,
  SignalFilter,
  StrategyFilter,
  TriangleDirectionFilter,
  TriangleStateFilter,
  TriangleTypeFilter,
} from '@/lib/screenerLogic';
import { cn } from '@/lib/utils';

function ScreenerContent() {
  const router = useRouter();
  const searchParams = useSearchParams();

  const initial = parseScreenerUrlState((key) => searchParams.get(key));

  const [mode, setMode] = useState<ScreenerMode>(initial.mode);

  const [strategyFilter, setStrategyFilter] = useState<StrategyFilter>('all');
  const [signalFilter, setSignalFilter] = useState<SignalFilter>('all');
  const [gradeFilter, setGradeFilter] = useState<GradeFilter>('all');

  const [triangleTypeFilter, setTriangleTypeFilter] = useState<TriangleTypeFilter>(initial.triangle.type);
  const [triangleStateFilter, setTriangleStateFilter] = useState<TriangleStateFilter>(initial.triangle.state);
  const [triangleDirectionFilter, setTriangleDirectionFilter] = useState<TriangleDirectionFilter>(
    initial.triangle.direction,
  );
  const [triangleMinConfidence, setTriangleMinConfidence] = useState(initial.triangle.minConfidence);

  const [itemsPerPage, setItemsPerPage] = useState(initial.itemsPerPage);
  const [page, setPage] = useState(initial.page);

  const [lookbackDays, setLookbackDays] = useState(initial.lookbackDays);
  const [minTradedValue, setMinTradedValue] = useState<number | null>(initial.minTradedValue);
  const [showExperimental, setShowExperimental] = useState(initial.showExperimental);
  const [actionableOnly, setActionableOnly] = useState(initial.actionableOnly);
  const [market, setMarket] = useState<MarketFilter>(initial.market);
  const liquidity = liquidityCurrency(market);
  const [divergenceSettings, setDivergenceSettings] = useState<DivergenceSettings>(initial.divergence);
  const {
    pivotLeft: pivotLeftWindow,
    confirmedMin: confirmedRightMin,
    confirmedMax: confirmedRightMax,
    aggressiveMin: aggressiveRightMin,
    aggressiveMax: aggressiveRightMax,
    includeInvalidated,
  } = divergenceSettings;

  const handleDivergenceWindowChange = useCallback((field: DivergenceWindowField, value: number) => {
    setDivergenceSettings((current) => updateDivergenceWindow(current, field, value));
  }, []);

  const [triangleIncludePotential, setTriangleIncludePotential] = useState(initial.triangle.includePotential);
  const [triangleIncludeBreakouts, setTriangleIncludeBreakouts] = useState(initial.triangle.includeBreakouts);
  const [triangleLookbackBars, setTriangleLookbackBars] = useState(initial.triangle.lookbackBars);
  const [trianglePivotLeftWindow, setTrianglePivotLeftWindow] = useState(initial.triangle.pivotLeft);
  const [trianglePivotRightWindow, setTrianglePivotRightWindow] = useState(initial.triangle.pivotRight);
  const [triangleBreakoutRelaxed, setTriangleBreakoutRelaxed] = useState(initial.triangle.breakoutRelaxed);
  const [triangleIndexCode, setTriangleIndexCode] = useState(initial.triangle.indexCode);

  const effectiveTriangleState = useMemo(() => {
    return resolveTriangleState(triangleIncludePotential, triangleIncludeBreakouts, triangleStateFilter);
  }, [triangleIncludePotential, triangleIncludeBreakouts, triangleStateFilter]);

  const buildDivergenceTickerHref = useCallback(
    (ticker: ScreenerTicker) => divergenceTickerHref(ticker, { includeInvalidated }),
    [includeInvalidated],
  );

  const buildTriangleTickerHref = useCallback(
    (ticker: ScreenerTicker) => {
      return triangleTickerHref(ticker, {
        type: triangleTypeFilter,
        state: triangleStateFilter,
        direction: triangleDirectionFilter,
        minConfidence: triangleMinConfidence,
        includePotential: triangleIncludePotential,
        includeBreakouts: triangleIncludeBreakouts,
        lookbackBars: triangleLookbackBars,
        pivotLeft: trianglePivotLeftWindow,
        pivotRight: trianglePivotRightWindow,
        breakoutRelaxed: triangleBreakoutRelaxed,
        indexCode: triangleIndexCode,
      });
    },
    [
      triangleTypeFilter,
      triangleStateFilter,
      triangleDirectionFilter,
      triangleMinConfidence,
      triangleIncludePotential,
      triangleIncludeBreakouts,
      triangleLookbackBars,
      trianglePivotLeftWindow,
      trianglePivotRightWindow,
      triangleBreakoutRelaxed,
      triangleIndexCode,
    ],
  );

  // Screener calls are slow, so results are cached per parameter set (see lib/queries.ts); changing a
  // parameter fetches (or reuses) the matching result, and a request that is no longer needed is cancelled.
  const divergenceParams = buildDivergenceQueryParams(
    {
      pivotLeft: pivotLeftWindow,
      confirmedMin: confirmedRightMin,
      confirmedMax: confirmedRightMax,
      aggressiveMin: aggressiveRightMin,
      aggressiveMax: aggressiveRightMax,
      includeInvalidated,
    },
    minTradedValue,
    market,
  );
  const divergenceQuery = useQuery({
    ...divergenceScreenerQuery(lookbackDays, divergenceParams),
    enabled: mode === 'divergence',
    select: normalizeDivergenceResults,
  });

  const triangleParams = buildTriangleQueryParams(
    {
      type: triangleTypeFilter,
      state: triangleStateFilter,
      direction: triangleDirectionFilter,
      minConfidence: triangleMinConfidence,
      includePotential: triangleIncludePotential,
      includeBreakouts: triangleIncludeBreakouts,
      lookbackBars: triangleLookbackBars,
      pivotLeft: trianglePivotLeftWindow,
      pivotRight: trianglePivotRightWindow,
      breakoutRelaxed: triangleBreakoutRelaxed,
      indexCode: triangleIndexCode,
    },
    effectiveTriangleState,
    minTradedValue,
    market,
  );
  // Neither "potential" nor "breakout" selected: nothing to ask the server for.
  const triangleQuery = useQuery({
    ...triangleScreenerQuery(lookbackDays, triangleParams),
    enabled: mode === 'triangle' && effectiveTriangleState !== null,
  });

  const divergenceResults = divergenceQuery.data ?? EMPTY_DIVERGENCE_RESULTS;
  const triangleResults = triangleQuery.data?.results ?? EMPTY_TRIANGLE_RESULTS;

  const activeQuery = mode === 'divergence' ? divergenceQuery : triangleQuery;
  const [isRefreshing, setIsRefreshing] = useState(false);
  // "Apply" refetches without swapping the table for the loading state; parameter changes show it.
  const isLoading = activeQuery.isFetching && !isRefreshing;
  const error = activeQuery.error ? activeQuery.error.message : null;

  const handleApply = async () => {
    closeFilters();
    setIsRefreshing(true);
    try {
      await activeQuery.refetch();
    } finally {
      setIsRefreshing(false);
    }
  };

  const urlState: ScreenerUrlState = {
    mode,
    itemsPerPage,
    page,
    lookbackDays,
    minTradedValue,
    showExperimental,
    actionableOnly,
    market,
    divergence: {
      pivotLeft: pivotLeftWindow,
      confirmedMin: confirmedRightMin,
      confirmedMax: confirmedRightMax,
      aggressiveMin: aggressiveRightMin,
      aggressiveMax: aggressiveRightMax,
      includeInvalidated,
    },
    triangle: {
      type: triangleTypeFilter,
      state: triangleStateFilter,
      direction: triangleDirectionFilter,
      minConfidence: triangleMinConfidence,
      includePotential: triangleIncludePotential,
      includeBreakouts: triangleIncludeBreakouts,
      lookbackBars: triangleLookbackBars,
      pivotLeft: trianglePivotLeftWindow,
      pivotRight: trianglePivotRightWindow,
      breakoutRelaxed: triangleBreakoutRelaxed,
      indexCode: triangleIndexCode,
    },
  };
  const nextQueryString = buildScreenerSearchParams(urlState).toString();

  useEffect(() => {
    // The fundamentals tab reads and writes its own URL parameters.
    if (mode === 'fundamentals' || nextQueryString === searchParams.toString()) return;
    router.replace(`/screener${nextQueryString ? `?${nextQueryString}` : ''}`, { scroll: false });
  }, [mode, nextQueryString, router, searchParams]);

  // On a phone every filter sits behind one button (#362); wider screens always show them.
  const [filtersOpen, setFiltersOpen] = useState(false);
  const filtersButtonRef = useRef<HTMLButtonElement>(null);
  const closeFilters = () => {
    setFiltersOpen(false);
    // Apply is about to be hidden, so focus moves to the button that opened it. No-op where that button is hidden.
    filtersButtonRef.current?.focus();
  };
  const activeFilters =
    mode === 'fundamentals'
      ? activeFilterCount(parseFundamentalsUrlState((key) => searchParams.get(key)).filters) +
        Array.from(applyMarketParams(new URLSearchParams(), market).keys()).length
      : countActiveScreenerFilters(urlState, { strategy: strategyFilter, signal: signalFilter, grade: gradeFilter });

  const detectorsResult = useQuery(detectorsQuery());
  const detectors = useMemo(
    () => hydrateDetectorRegistry(detectorsResult.data?.detectors),
    [detectorsResult.data?.detectors],
  );

  // Market rating filter (#351) + legacy edge gate (#186): "Actionable only" shows every `actionable` row even
  // when its legacy pooled `edge_status` is `no_edge`; default mode also never hides an `actionable` row.
  const divergenceGate = useMemo(
    () =>
      applyScreenerRatingFilter(
        filterDivergenceResults(divergenceResults, {
          strategy: strategyFilter,
          signal: signalFilter,
          grade: gradeFilter,
        }),
        { actionableOnly, showExperimental },
        {
          getLegacyEdgeStatus: (item) => resolveTickerEdgeStatus(item.edge_status),
          isActionable: (item) => Boolean(item.actionable),
        },
      ),
    [actionableOnly, gradeFilter, divergenceResults, signalFilter, strategyFilter, showExperimental],
  );
  const filteredDivergenceResults = divergenceGate.visible;

  const triangleGate = useMemo(
    () =>
      applyScreenerRatingFilter(
        filterTriangleResults(
          triangleResults,
          { type: triangleTypeFilter, direction: triangleDirectionFilter, minConfidence: triangleMinConfidence },
          effectiveTriangleState,
        ),
        { actionableOnly, showExperimental },
        {
          getLegacyEdgeStatus: (item) => resolveTickerEdgeStatus(item.edge_status),
          isActionable: (item) => Boolean(item.actionable),
        },
      ),
    [
      actionableOnly,
      effectiveTriangleState,
      triangleResults,
      triangleTypeFilter,
      triangleDirectionFilter,
      triangleMinConfidence,
      showExperimental,
    ],
  );
  const filteredTriangleResults = triangleGate.visible;
  const activeHiddenCount = mode === 'divergence' ? divergenceGate.hiddenCount : triangleGate.hiddenCount;

  const handleShowExperimentalChange = (checked: boolean) => {
    setShowExperimental(checked);
    setPage(0);
  };

  const handleActionableOnlyChange = (checked: boolean) => {
    setActionableOnly(checked);
    setPage(0);
  };

  const activeFilteredCount = mode === 'divergence' ? filteredDivergenceResults.length : filteredTriangleResults.length;

  // Keep the page inside the filtered result count. Adjusting state while rendering is React's
  // recommended alternative to an effect for derived state.
  if (!isLoading) {
    const maxPage = getMaxPage(activeFilteredCount, itemsPerPage);
    if (page > maxPage) {
      setPage(maxPage);
    }
  }

  const paginatedDivergenceResults = useMemo(
    () => paginate(filteredDivergenceResults, page, itemsPerPage),
    [filteredDivergenceResults, itemsPerPage, page],
  );

  const paginatedTriangleResults = useMemo(
    () => paginate(filteredTriangleResults, page, itemsPerPage),
    [filteredTriangleResults, itemsPerPage, page],
  );

  const handleLookbackDaysChange = (value: number) => {
    setLookbackDays(LOOKBACK_DAYS_OPTIONS.some((option) => option === value) ? value : DEFAULT_LOOKBACK_DAYS);
    setPage(0);
  };

  const handleMinTradedValueChange = (value: number | null) => {
    setMinTradedValue(value);
    setPage(0);
  };

  const handleItemsPerPageChange = (value: number) => {
    const nextItemsPerPage = ITEMS_PER_PAGE_OPTIONS.some((size) => size === value) ? value : DEFAULT_ITEMS_PER_PAGE;

    setItemsPerPage(nextItemsPerPage);
    setPage(0);
  };

  const handleResetDivergenceDefaults = () => {
    setMinTradedValue(null);
    setDivergenceSettings((current) => ({
      ...current,
      pivotLeft: DEFAULT_PIVOT_LEFT_WINDOW,
      confirmedMin: DEFAULT_CONFIRMED_RIGHT_MIN,
      confirmedMax: DEFAULT_CONFIRMED_RIGHT_MAX,
      aggressiveMin: DEFAULT_AGGRESSIVE_RIGHT_MIN,
      aggressiveMax: DEFAULT_AGGRESSIVE_RIGHT_MAX,
    }));
  };

  const handleResetTriangleDefaults = () => {
    setMinTradedValue(null);
    setTriangleTypeFilter('all');
    setTriangleStateFilter('all');
    setTriangleDirectionFilter('all');
    setTriangleMinConfidence(DEFAULT_TRIANGLE_MIN_CONFIDENCE);
    setTriangleIncludePotential(true);
    setTriangleIncludeBreakouts(true);
    setTriangleLookbackBars(DEFAULT_TRIANGLE_LOOKBACK_BARS);
    setTrianglePivotLeftWindow(DEFAULT_TRIANGLE_PIVOT_LEFT);
    setTrianglePivotRightWindow(DEFAULT_TRIANGLE_PIVOT_RIGHT);
    setTriangleBreakoutRelaxed(false);
    setTriangleIndexCode('');
  };

  const handleModeChange = (nextMode: ScreenerMode) => {
    if (nextMode === mode) {
      return;
    }

    setMode(nextMode);
    setPage(0);
    if (nextMode === 'fundamentals') {
      const params = applyMarketParams(new URLSearchParams({ mode: 'fundamentals' }), market);
      router.replace(`/screener?${params.toString()}`, { scroll: false });
    }
  };

  // One market filter for every tab; the fundamentals tab reads it from the URL.
  const handleMarketChange = (next: MarketFilter) => {
    // The min traded value is typed in the market's currency; 500M rupiah is not US$ 500M, so a
    // currency change clears it rather than silently reusing the number.
    const currencyChanged = liquidityCurrency(next).currency !== liquidity.currency;
    setMarket(next);
    setPage(0);
    if (currencyChanged) setMinTradedValue(null);
    if (mode === 'fundamentals') {
      const params = applyMarketParams(new URLSearchParams(searchParams.toString()), next);
      params.delete('page');
      if (currencyChanged) params.delete('min_traded_value');
      router.replace(`/screener?${params.toString()}`, { scroll: false });
    }
  };

  const divergenceCounts = summarizeDivergences(divergenceResults);
  const triangleCounts = summarizeTriangles(triangleResults);
  const { totalPages, visibleStart, visibleEnd } = getVisibleRange(activeFilteredCount, page, itemsPerPage);

  return (
    <ControlShell activeSection="screener" title={SCREENER_TITLES[mode]} subtitle={SCREENER_SUBTITLES[mode]}>
      <AmountCurrencyProvider>
        <div className={cn('space-y-6 max-md:space-y-4', PHONE_TOUCH_TARGETS)}>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Tabs value={mode} onValueChange={(value) => handleModeChange(value as ScreenerMode)}>
              {/* The tabs switch the whole page, so there is no single panel for `aria-controls` to point at. */}
              <TabsList aria-label="Screening mode" className="max-md:h-auto!">
                <TabsTrigger value="divergence" aria-controls={undefined}>
                  Divergence
                </TabsTrigger>
                <TabsTrigger value="triangle" aria-controls={undefined}>
                  Triangle
                </TabsTrigger>
                <TabsTrigger value="fundamentals" aria-controls={undefined}>
                  Fundamentals
                </TabsTrigger>
              </TabsList>
            </Tabs>
            <PhoneFiltersButton
              ref={filtersButtonRef}
              open={filtersOpen}
              onToggle={() => setFiltersOpen((open) => !open)}
              activeCount={activeFilters}
              hiddenCount={mode === 'fundamentals' || isLoading ? 0 : activeHiddenCount}
            />
            {mode !== 'fundamentals' ? (
              <div
                id="screener-rating-filters"
                className={cn('flex flex-wrap items-center gap-4 max-md:gap-y-1', !filtersOpen && 'max-md:hidden')}
              >
                <div className="flex items-center gap-2 max-md:min-h-11" data-testid="actionable-only-filter">
                  <Switch id="actionableOnly" checked={actionableOnly} onCheckedChange={handleActionableOnlyChange} />
                  <Label htmlFor="actionableOnly" className="text-sm font-medium">
                    {ACTIONABLE_FILTER_LABEL}
                  </Label>
                </div>
                <EdgeGateToggle
                  checked={showExperimental}
                  onCheckedChange={handleShowExperimentalChange}
                  hiddenCount={activeHiddenCount}
                  isLoading={isLoading}
                />
              </div>
            ) : null}
          </div>
          <div
            id="screener-market-filters"
            className={cn('flex flex-wrap items-start justify-between gap-3', !filtersOpen && 'max-md:hidden')}
          >
            <MarketFilterBar value={market} onChange={handleMarketChange} />
            <AmountCurrencyToggle />
          </div>

          {mode === 'fundamentals' ? (
            <FundamentalsScreener detectors={detectors} filtersOpen={filtersOpen} onFiltersApplied={closeFilters} />
          ) : mode === 'divergence' ? (
            <DivergenceScreener
              detectors={detectors}
              counts={divergenceCounts}
              rows={paginatedDivergenceResults}
              actionableOnly={actionableOnly}
              isLoading={isLoading}
              isRefreshing={isRefreshing}
              filtersOpen={filtersOpen}
              error={error}
              strategyFilter={strategyFilter}
              onStrategyFilterChange={setStrategyFilter}
              signalFilter={signalFilter}
              onSignalFilterChange={setSignalFilter}
              gradeFilter={gradeFilter}
              onGradeFilterChange={setGradeFilter}
              lookbackDays={lookbackDays}
              onLookbackDaysChange={handleLookbackDaysChange}
              minTradedValue={minTradedValue}
              onMinTradedValueChange={handleMinTradedValueChange}
              liquidity={liquidity}
              itemsPerPage={itemsPerPage}
              onItemsPerPageChange={handleItemsPerPageChange}
              includeInvalidated={includeInvalidated}
              onIncludeInvalidatedChange={(checked) => {
                setDivergenceSettings((current) => ({ ...current, includeInvalidated: checked }));
                setPage(0);
              }}
              pivotLeftWindow={pivotLeftWindow}
              onPivotLeftWindowChange={(value) => handleDivergenceWindowChange('pivotLeft', value)}
              confirmedRightMin={confirmedRightMin}
              onConfirmedRightMinChange={(value) => handleDivergenceWindowChange('confirmedMin', value)}
              confirmedRightMax={confirmedRightMax}
              onConfirmedRightMaxChange={(value) => handleDivergenceWindowChange('confirmedMax', value)}
              aggressiveRightMin={aggressiveRightMin}
              onAggressiveRightMinChange={(value) => handleDivergenceWindowChange('aggressiveMin', value)}
              aggressiveRightMax={aggressiveRightMax}
              onAggressiveRightMaxChange={(value) => handleDivergenceWindowChange('aggressiveMax', value)}
              onReset={handleResetDivergenceDefaults}
              onApply={handleApply}
              getTickerHref={buildDivergenceTickerHref}
            />
          ) : (
            <TriangleScreener
              detectors={detectors}
              counts={triangleCounts}
              rows={paginatedTriangleResults}
              actionableOnly={actionableOnly}
              isLoading={isLoading}
              isRefreshing={isRefreshing}
              filtersOpen={filtersOpen}
              error={error}
              typeFilter={triangleTypeFilter}
              onTypeFilterChange={setTriangleTypeFilter}
              stateFilter={triangleStateFilter}
              onStateFilterChange={setTriangleStateFilter}
              directionFilter={triangleDirectionFilter}
              onDirectionFilterChange={setTriangleDirectionFilter}
              minConfidence={triangleMinConfidence}
              onMinConfidenceChange={setTriangleMinConfidence}
              lookbackDays={lookbackDays}
              onLookbackDaysChange={handleLookbackDaysChange}
              minTradedValue={minTradedValue}
              onMinTradedValueChange={handleMinTradedValueChange}
              liquidity={liquidity}
              itemsPerPage={itemsPerPage}
              onItemsPerPageChange={handleItemsPerPageChange}
              includePotential={triangleIncludePotential}
              onIncludePotentialChange={(checked) => {
                setTriangleIncludePotential(checked);
                setPage(0);
              }}
              includeBreakouts={triangleIncludeBreakouts}
              onIncludeBreakoutsChange={(checked) => {
                setTriangleIncludeBreakouts(checked);
                setPage(0);
              }}
              breakoutRelaxed={triangleBreakoutRelaxed}
              onBreakoutRelaxedChange={(checked) => {
                setTriangleBreakoutRelaxed(checked);
                setPage(0);
              }}
              lookbackBars={triangleLookbackBars}
              onLookbackBarsChange={setTriangleLookbackBars}
              pivotLeftWindow={trianglePivotLeftWindow}
              onPivotLeftWindowChange={setTrianglePivotLeftWindow}
              pivotRightWindow={trianglePivotRightWindow}
              onPivotRightWindowChange={setTrianglePivotRightWindow}
              indexCode={triangleIndexCode}
              onIndexCodeChange={setTriangleIndexCode}
              isTruncated={isTriangleResultTruncated(triangleResults.length)}
              onReset={handleResetTriangleDefaults}
              onApply={handleApply}
              getTickerHref={buildTriangleTickerHref}
            />
          )}

          {mode === 'fundamentals' ? null : (
            <ScreenerPagination
              activeFilteredCount={activeFilteredCount}
              visibleStart={visibleStart}
              visibleEnd={visibleEnd}
              page={page}
              totalPages={totalPages}
              onPageChange={setPage}
            />
          )}
        </div>
      </AmountCurrencyProvider>
    </ControlShell>
  );
}

const SCREENER_TITLES: Record<ScreenerMode, string> = {
  divergence: 'Signal screener',
  triangle: 'Pattern screener',
  fundamentals: 'Fundamentals screener',
};

const SCREENER_SUBTITLES: Record<ScreenerMode, string> = {
  divergence: 'Fresh bullish RSI divergences, newest signal first.',
  triangle: 'Recent triangle setups and breakouts, scored by confidence.',
  fundamentals: 'Valuation and quality metrics from Yahoo Finance, filtered and sorted on the server.',
};

function ScreenerLoading() {
  return (
    <ControlShell activeSection="screener" title="Signal screener" subtitle="Loading screener signals...">
      <div className="space-y-6" aria-busy="true">
        <Skeleton className="h-10 w-56 rounded-full" />
        <Skeleton className="h-20 rounded-xl" />
        <Skeleton className="h-56 rounded-xl" />
        <Skeleton className="h-80 rounded-xl" />
      </div>
    </ControlShell>
  );
}

export default function ScreenerPage() {
  return (
    <Suspense fallback={<ScreenerLoading />}>
      <ScreenerContent />
    </Suspense>
  );
}
