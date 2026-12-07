'use client';

import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { type ColumnDef } from '@tanstack/react-table';
import { ArrowDownRight, ArrowUpRight, ChevronLeft, ChevronRight, RotateCcw } from 'lucide-react';
import { ControlShell } from '@/components/layout/ControlShell';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import { ResultsTable } from '@/components/screener/ResultsTable';
import { SignalBadge } from '@/components/screener/SignalBadge';
import { StatStrip } from '@/components/screener/StatStrip';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Separator } from '@/components/ui/separator';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { divergenceScreenerQuery, triangleScreenerQuery } from '@/lib/queries';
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
  filterDivergenceResults,
  filterTriangleResults,
  formatBreakoutDirection,
  formatTimestamp,
  formatTriangleType,
  getMaxPage,
  getVisibleRange,
  normalizeDivergenceResults,
  normalizeGrade,
  paginate,
  parseScreenerUrlState,
  resolveTriangleState,
  summarizeDivergences,
  summarizeTriangles,
  normalizeIndexCode,
  toGradeFilter,
  toSignalFilter,
  toStrategyFilter,
  toTriangleDirectionFilter,
  toTriangleStateFilter,
  toTriangleTypeFilter,
  triangleTickerHref,
} from '@/lib/screenerLogic';
import type {
  GradeFilter,
  ScreenerMode,
  SignalFilter,
  StrategyFilter,
  TriangleDirectionFilter,
  TriangleStateFilter,
  TriangleTypeFilter,
} from '@/lib/screenerLogic';
import type { BreakoutDirection, DivergenceScreenerItem, TriangleScreenerItem } from '@/types';
import { formatDecimal, formatNumber, formatPrice } from '@/lib/format';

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
  const [pivotLeftWindow, setPivotLeftWindow] = useState(initial.divergence.pivotLeft);
  const [confirmedRightMin, setConfirmedRightMin] = useState(initial.divergence.confirmedMin);
  const [confirmedRightMax, setConfirmedRightMax] = useState(initial.divergence.confirmedMax);
  const [aggressiveRightMin, setAggressiveRightMin] = useState(initial.divergence.aggressiveMin);
  const [aggressiveRightMax, setAggressiveRightMax] = useState(initial.divergence.aggressiveMax);
  const [includeInvalidated, setIncludeInvalidated] = useState(initial.divergence.includeInvalidated);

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

  const buildTriangleTickerHref = useCallback(
    (symbol: string) => {
      return triangleTickerHref(symbol, {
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
  const divergenceParams = buildDivergenceQueryParams({
    pivotLeft: pivotLeftWindow,
    confirmedMin: confirmedRightMin,
    confirmedMax: confirmedRightMax,
    aggressiveMin: aggressiveRightMin,
    aggressiveMax: aggressiveRightMax,
    includeInvalidated,
  });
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
    setIsRefreshing(true);
    try {
      await activeQuery.refetch();
    } finally {
      setIsRefreshing(false);
    }
  };

  useEffect(() => {
    const params = buildScreenerSearchParams({
      mode,
      itemsPerPage,
      page,
      lookbackDays,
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
    });

    const currentQueryString = searchParams.toString();
    const queryString = params.toString();

    if (queryString === currentQueryString) {
      return;
    }

    router.replace(`/screener${queryString ? `?${queryString}` : ''}`, { scroll: false });
  }, [
    mode,
    itemsPerPage,
    page,
    lookbackDays,
    pivotLeftWindow,
    confirmedRightMin,
    confirmedRightMax,
    aggressiveRightMin,
    aggressiveRightMax,
    includeInvalidated,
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
    router,
    searchParams,
  ]);

  const filteredDivergenceResults = useMemo(
    () =>
      filterDivergenceResults(divergenceResults, {
        strategy: strategyFilter,
        signal: signalFilter,
        grade: gradeFilter,
      }),
    [gradeFilter, divergenceResults, signalFilter, strategyFilter],
  );

  const filteredTriangleResults = useMemo(
    () =>
      filterTriangleResults(
        triangleResults,
        { type: triangleTypeFilter, direction: triangleDirectionFilter, minConfidence: triangleMinConfidence },
        effectiveTriangleState,
      ),
    [effectiveTriangleState, triangleResults, triangleTypeFilter, triangleDirectionFilter, triangleMinConfidence],
  );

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

  const handleItemsPerPageChange = (value: number) => {
    const nextItemsPerPage = ITEMS_PER_PAGE_OPTIONS.some((size) => size === value) ? value : DEFAULT_ITEMS_PER_PAGE;

    setItemsPerPage(nextItemsPerPage);
    setPage(0);
  };

  const handleResetDivergenceDefaults = () => {
    setPivotLeftWindow(DEFAULT_PIVOT_LEFT_WINDOW);
    setConfirmedRightMin(DEFAULT_CONFIRMED_RIGHT_MIN);
    setConfirmedRightMax(DEFAULT_CONFIRMED_RIGHT_MAX);
    setAggressiveRightMin(DEFAULT_AGGRESSIVE_RIGHT_MIN);
    setAggressiveRightMax(DEFAULT_AGGRESSIVE_RIGHT_MAX);
  };

  const handleResetTriangleDefaults = () => {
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
  };

  const divergenceCounts = summarizeDivergences(divergenceResults);
  const triangleCounts = summarizeTriangles(triangleResults);

  const { totalPages, visibleStart, visibleEnd } = getVisibleRange(activeFilteredCount, page, itemsPerPage);

  const divergenceColumns = useMemo<ColumnDef<DivergenceScreenerItem>[]>(
    () => [
      {
        id: 'signal_date',
        header: 'Signal date',
        cell: ({ row }) => (
          <span className="text-muted-foreground tabular-nums">{formatTimestamp(row.original.signal_timestamp)}</span>
        ),
      },
      {
        id: 'symbol',
        header: 'Symbol',
        cell: ({ row }) => (
          <SymbolCell
            symbol={row.original.symbol}
            name={row.original.name}
            href={buildTriangleTickerHref(row.original.symbol)}
          />
        ),
      },
      {
        id: 'strategy',
        header: 'Strategy',
        cell: ({ row }) => {
          const strategy = row.original.strategy_type;
          return (
            <div className="flex items-center gap-1.5">
              <SignalBadge color={STRATEGY_COLORS[strategy] ?? STRATEGY_COLORS.BULLISH_CONFIRMED}>
                {strategy === 'BULLISH_AGGRESSIVE'
                  ? 'Aggressive'
                  : strategy === 'BULLISH_EMERGING'
                    ? 'Emerging'
                    : 'Confirmed'}
              </SignalBadge>
              {row.original.is_invalidated ? (
                <Badge variant="outline" className="border-destructive/40 text-destructive">
                  Invalidated
                </Badge>
              ) : null}
            </div>
          );
        },
      },
      {
        id: 'type',
        header: 'Type',
        cell: ({ row }) => <SignalBadge>{row.original.type}</SignalBadge>,
      },
      {
        id: 'grade',
        header: 'Grade',
        cell: ({ row }) => {
          const grade = normalizeGrade(row.original.grade) ?? 'neutral';
          return <SignalBadge color={grade === 'oversold' ? 'var(--warning)' : undefined}>{grade}</SignalBadge>;
        },
      },
      {
        id: 'confirmation',
        header: 'Conf.',
        cell: ({ row }) => (
          <span className="tabular-nums">
            {(row.original as { confirmation_degree?: number }).confirmation_degree ?? '-'}
          </span>
        ),
      },
      {
        id: 'p1',
        header: 'P1 low / RSI',
        cell: ({ row }) => (
          <span className="text-muted-foreground tabular-nums">
            {formatPrice(row.original.p1.low)} / {formatDecimal(row.original.p1.rsi_14)}
          </span>
        ),
      },
      {
        id: 'p2',
        header: 'P2 low / RSI',
        cell: ({ row }) => (
          <span className="text-muted-foreground tabular-nums">
            {formatPrice(row.original.p2.low)} / {formatDecimal(row.original.p2.rsi_14)}
          </span>
        ),
      },
    ],
    [buildTriangleTickerHref],
  );

  const triangleColumns = useMemo<ColumnDef<TriangleScreenerItem>[]>(
    () => [
      {
        id: 'signal_date',
        header: 'Signal date',
        cell: ({ row }) => (
          <span className="text-muted-foreground tabular-nums">{formatTimestamp(row.original.signal_timestamp)}</span>
        ),
      },
      {
        id: 'symbol',
        header: 'Symbol',
        cell: ({ row }) => (
          <SymbolCell
            symbol={row.original.symbol}
            name={row.original.name}
            href={buildTriangleTickerHref(row.original.symbol)}
          />
        ),
      },
      {
        id: 'triangle_type',
        header: 'Type',
        cell: ({ row }) => <SignalBadge>{formatTriangleType(row.original.triangle_type)}</SignalBadge>,
      },
      {
        id: 'state',
        header: 'State',
        cell: ({ row }) => (
          <SignalBadge color={row.original.state === 'potential' ? 'var(--signal-pending)' : undefined}>
            {row.original.state}
          </SignalBadge>
        ),
      },
      {
        id: 'direction',
        header: 'Direction',
        cell: ({ row }) => <DirectionCell direction={row.original.breakout_direction} />,
      },
      {
        id: 'confidence',
        header: 'Confidence',
        cell: ({ row }) => (
          <span className="tabular-nums">
            <span className="font-semibold tabular-nums">{formatNumber(row.original.confidence_score, 1)}</span>{' '}
            <span className="text-muted-foreground capitalize">{row.original.confidence_level}</span>
          </span>
        ),
      },
      {
        id: 'touches',
        header: 'Touches U/L/T',
        cell: ({ row }) => (
          <span className="text-muted-foreground tabular-nums">
            {row.original.upper_touch_count} / {row.original.lower_touch_count} / {row.original.total_touch_count}
          </span>
        ),
      },
      {
        id: 'breakout_closes',
        header: 'Breakout closes',
        cell: ({ row }) => <span className="tabular-nums">{row.original.breakout_close_count}</span>,
      },
      {
        id: 'volume_ratio',
        header: 'Volume ratio',
        cell: ({ row }) => (
          <span className="tabular-nums">
            {row.original.volume_ratio !== null ? formatDecimal(row.original.volume_ratio) : '-'}
          </span>
        ),
      },
      {
        id: 'action',
        header: 'Action',
        cell: ({ row }) => <span className="whitespace-normal text-muted-foreground">{row.original.action}</span>,
      },
    ],
    [buildTriangleTickerHref],
  );

  const lookbackSelect = (
    <FilterField label="Lookback" htmlFor="lookbackDays">
      <Select value={String(lookbackDays)} onValueChange={(value) => handleLookbackDaysChange(Number(value))}>
        <SelectTrigger id="lookbackDays" className="w-full">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {LOOKBACK_DAYS_OPTIONS.map((option) => (
            <SelectItem key={option} value={String(option)}>
              {option === 1 ? '1 day' : `${option} days`}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </FilterField>
  );

  const pageSizeSelect = (
    <FilterField label="Rows per page" htmlFor="itemsPerPage">
      <Select value={String(itemsPerPage)} onValueChange={(value) => handleItemsPerPageChange(Number(value))}>
        <SelectTrigger id="itemsPerPage" className="w-full" aria-label="Items per page">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {ITEMS_PER_PAGE_OPTIONS.map((size) => (
            <SelectItem key={size} value={String(size)}>
              {size} / page
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </FilterField>
  );

  const applyButtons = (
    <div className="flex gap-2 sm:col-span-2 sm:justify-end lg:col-span-1 lg:self-end">
      <Button
        variant="outline"
        onClick={mode === 'divergence' ? handleResetDivergenceDefaults : handleResetTriangleDefaults}
      >
        <RotateCcw data-icon="inline-start" />
        Reset
      </Button>
      <Button onClick={handleApply} disabled={isRefreshing}>
        {isRefreshing ? 'Applying...' : 'Apply'}
      </Button>
    </div>
  );

  return (
    <ControlShell
      activeSection="screener"
      title={mode === 'divergence' ? 'Signal screener' : 'Pattern screener'}
      subtitle={
        mode === 'divergence'
          ? 'Fresh bullish RSI divergences, newest signal first.'
          : 'Recent triangle setups and breakouts, scored by confidence.'
      }
    >
      <Tabs value={mode} onValueChange={(value) => handleModeChange(value as ScreenerMode)}>
        {/* The tabs switch the whole page, so there is no single panel for `aria-controls` to point at. */}
        <TabsList aria-label="Screening mode">
          <TabsTrigger value="divergence" aria-controls={undefined}>
            Divergence
          </TabsTrigger>
          <TabsTrigger value="triangle" aria-controls={undefined}>
            Triangle
          </TabsTrigger>
        </TabsList>
      </Tabs>

      {mode === 'divergence' ? (
        <StatStrip
          isLoading={isLoading}
          items={[
            { label: 'Regular bullish', value: divergenceCounts.regular },
            { label: 'Hidden bullish', value: divergenceCounts.hidden },
            { label: 'Confirmed', value: divergenceCounts.confirmed, color: STRATEGY_COLORS.BULLISH_CONFIRMED },
            { label: 'Aggressive', value: divergenceCounts.aggressive, color: STRATEGY_COLORS.BULLISH_AGGRESSIVE },
            {
              label: 'Emerging',
              value: divergenceCounts.emerging,
              color: STRATEGY_COLORS.BULLISH_EMERGING,
              note: includeInvalidated ? `Invalidated: ${divergenceCounts.invalidated}` : undefined,
            },
            { label: 'Oversold grade', value: divergenceCounts.oversold, color: 'var(--warning)' },
          ]}
        />
      ) : (
        <StatStrip
          isLoading={isLoading}
          items={[
            { label: 'Potential', value: triangleCounts.potential, color: 'var(--signal-pending)' },
            { label: 'Breakouts', value: triangleCounts.breakout },
            { label: 'Bullish breakouts', value: triangleCounts.bullish, color: 'var(--positive)' },
            { label: 'Bearish breakouts', value: triangleCounts.bearish, color: 'var(--negative)' },
            { label: 'High confidence', value: triangleCounts.highConfidence },
          ]}
        />
      )}

      <Card className="gap-6 px-5 py-5">
        {mode === 'divergence' ? (
          <>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
              <FilterField label="Strategy" htmlFor="strategyFilter">
                <Select value={strategyFilter} onValueChange={(value) => setStrategyFilter(toStrategyFilter(value))}>
                  <SelectTrigger id="strategyFilter" className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">All strategies</SelectItem>
                    <SelectItem value="BULLISH_CONFIRMED">Bullish confirmed</SelectItem>
                    <SelectItem value="BULLISH_AGGRESSIVE">Bullish aggressive</SelectItem>
                    <SelectItem value="BULLISH_EMERGING">Bullish emerging</SelectItem>
                  </SelectContent>
                </Select>
              </FilterField>
              <FilterField label="Signal type" htmlFor="signalFilter">
                <Select value={signalFilter} onValueChange={(value) => setSignalFilter(toSignalFilter(value))}>
                  <SelectTrigger id="signalFilter" className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">All signals</SelectItem>
                    <SelectItem value="regular">Regular bullish</SelectItem>
                    <SelectItem value="hidden">Hidden bullish</SelectItem>
                  </SelectContent>
                </Select>
              </FilterField>
              <FilterField label="Grade" htmlFor="gradeFilter">
                <Select value={gradeFilter} onValueChange={(value) => setGradeFilter(toGradeFilter(value))}>
                  <SelectTrigger id="gradeFilter" className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">All grades</SelectItem>
                    <SelectItem value="oversold">Oversold</SelectItem>
                    <SelectItem value="neutral">Neutral</SelectItem>
                  </SelectContent>
                </Select>
              </FilterField>
              {lookbackSelect}
              {pageSizeSelect}
            </div>

            <SwitchField
              id="auditMode"
              label="Include invalidated signals"
              checked={includeInvalidated}
              onCheckedChange={(checked) => {
                setIncludeInvalidated(checked);
                setPage(0);
              }}
            />

            <Separator />

            <fieldset className="space-y-3">
              <legend className="text-sm font-semibold">Detection settings</legend>
              <p className="text-xs text-muted-foreground">
                Bars on each side of a pivot. Wider right windows confirm more but signal later.
              </p>
              <div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-6">
                <NumberField
                  id="pivotLeftWindow"
                  label="Pivot left"
                  min={1}
                  max={20}
                  value={pivotLeftWindow}
                  onChange={setPivotLeftWindow}
                />
                <NumberField
                  id="confirmedRightMin"
                  label="Confirmed min"
                  min={0}
                  max={10}
                  value={confirmedRightMin}
                  onChange={setConfirmedRightMin}
                />
                <NumberField
                  id="confirmedRightMax"
                  label="Confirmed max"
                  min={0}
                  max={10}
                  value={confirmedRightMax}
                  onChange={setConfirmedRightMax}
                />
                <NumberField
                  id="aggressiveRightMin"
                  label="Aggressive min"
                  min={0}
                  max={10}
                  value={aggressiveRightMin}
                  onChange={setAggressiveRightMin}
                />
                <NumberField
                  id="aggressiveRightMax"
                  label="Aggressive max"
                  min={0}
                  max={10}
                  value={aggressiveRightMax}
                  onChange={setAggressiveRightMax}
                />
                {applyButtons}
              </div>
            </fieldset>
          </>
        ) : (
          <>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-6">
              <FilterField label="Triangle type" htmlFor="triangleTypeFilter">
                <Select
                  value={triangleTypeFilter}
                  onValueChange={(value) => setTriangleTypeFilter(toTriangleTypeFilter(value))}
                >
                  <SelectTrigger id="triangleTypeFilter" className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">All types</SelectItem>
                    <SelectItem value="symmetrical">Symmetrical</SelectItem>
                    <SelectItem value="ascending">Ascending</SelectItem>
                    <SelectItem value="descending">Descending</SelectItem>
                  </SelectContent>
                </Select>
              </FilterField>
              <FilterField label="State" htmlFor="triangleStateFilter">
                <Select
                  value={triangleStateFilter}
                  onValueChange={(value) => setTriangleStateFilter(toTriangleStateFilter(value))}
                >
                  <SelectTrigger id="triangleStateFilter" className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">All states</SelectItem>
                    <SelectItem value="potential">Potential</SelectItem>
                    <SelectItem value="breakout">Breakout</SelectItem>
                  </SelectContent>
                </Select>
              </FilterField>
              <FilterField label="Direction" htmlFor="triangleDirectionFilter">
                <Select
                  value={triangleDirectionFilter}
                  onValueChange={(value) => setTriangleDirectionFilter(toTriangleDirectionFilter(value))}
                >
                  <SelectTrigger id="triangleDirectionFilter" className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">All directions</SelectItem>
                    <SelectItem value="bullish">Bullish</SelectItem>
                    <SelectItem value="bearish">Bearish</SelectItem>
                  </SelectContent>
                </Select>
              </FilterField>
              <NumberField
                id="triangleMinConfidence"
                label="Min confidence"
                min={0}
                max={100}
                value={triangleMinConfidence}
                onChange={setTriangleMinConfidence}
              />
              {lookbackSelect}
              {pageSizeSelect}
            </div>

            <div className="flex flex-wrap gap-x-8 gap-y-3">
              <SwitchField
                id="triangleIncludePotential"
                label="Include potential"
                checked={triangleIncludePotential}
                onCheckedChange={(checked) => {
                  setTriangleIncludePotential(checked);
                  setPage(0);
                }}
              />
              <SwitchField
                id="triangleIncludeBreakouts"
                label="Include breakouts"
                checked={triangleIncludeBreakouts}
                onCheckedChange={(checked) => {
                  setTriangleIncludeBreakouts(checked);
                  setPage(0);
                }}
              />
              <SwitchField
                id="triangleBreakoutRelaxed"
                label="Relaxed breakout rule"
                checked={triangleBreakoutRelaxed}
                onCheckedChange={(checked) => {
                  setTriangleBreakoutRelaxed(checked);
                  setPage(0);
                }}
              />
            </div>

            <Separator />

            <fieldset className="space-y-3">
              <legend className="text-sm font-semibold">Detection settings</legend>
              <p className="text-xs text-muted-foreground">
                Narrow windows find more triangles; wide windows are stricter.
              </p>
              <div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-5">
                <NumberField
                  id="triangleLookback"
                  label="Lookback bars"
                  min={30}
                  max={180}
                  value={triangleLookbackBars}
                  onChange={setTriangleLookbackBars}
                />
                <NumberField
                  id="trianglePivotLeft"
                  label="Pivot left"
                  min={1}
                  max={10}
                  value={trianglePivotLeftWindow}
                  onChange={setTrianglePivotLeftWindow}
                />
                <NumberField
                  id="trianglePivotRight"
                  label="Pivot right"
                  min={0}
                  max={10}
                  value={trianglePivotRightWindow}
                  onChange={setTrianglePivotRightWindow}
                />
                <FilterField label="Index code" htmlFor="triangleIndexCode">
                  <Input
                    id="triangleIndexCode"
                    value={triangleIndexCode}
                    onChange={(e) => setTriangleIndexCode(normalizeIndexCode(e.target.value))}
                    placeholder="Any"
                    className="uppercase"
                  />
                </FilterField>
                {applyButtons}
              </div>
            </fieldset>
          </>
        )}
      </Card>

      {error ? <ErrorNotice title="Failed to load signals" message={error} /> : null}

      <Card className="gap-0 py-0">
        {mode === 'divergence' ? (
          <ResultsTable
            columns={divergenceColumns}
            rows={paginatedDivergenceResults}
            getRowId={(item) =>
              `${item.symbol}-${item.strategy_type}-${item.type}-${item.p1.timestamp}-${item.p2.timestamp}-${item.signal_timestamp}`
            }
            isLoading={isLoading}
            loadingLabel="Loading divergence signals..."
            emptyMessage="No divergence signals match this filter."
          />
        ) : (
          <ResultsTable
            columns={triangleColumns}
            rows={paginatedTriangleResults}
            getRowId={(item) =>
              `${item.symbol}-${item.triangle_type}-${item.state}-${item.signal_timestamp}-${item.confidence_score}`
            }
            isLoading={isLoading}
            loadingLabel="Loading triangle signals..."
            emptyMessage="No triangle signals match this filter."
          />
        )}
      </Card>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-sm text-muted-foreground tabular-nums" aria-live="polite">
          {activeFilteredCount === 0
            ? '0 signals shown'
            : `Showing ${visibleStart} to ${visibleEnd} of ${activeFilteredCount} signals`}
        </p>
        {totalPages > 1 ? (
          <div className="flex gap-2">
            <Button variant="outline" onClick={() => setPage(Math.max(0, page - 1))} disabled={page === 0}>
              <ChevronLeft data-icon="inline-start" />
              Previous
            </Button>
            <Button
              variant="outline"
              onClick={() => setPage(Math.min(totalPages - 1, page + 1))}
              disabled={page >= totalPages - 1}
            >
              Next
              <ChevronRight data-icon="inline-end" />
            </Button>
          </div>
        ) : null}
      </div>
    </ControlShell>
  );
}

const STRATEGY_COLORS: Record<string, string> = {
  BULLISH_CONFIRMED: 'var(--signal-confirmed)',
  BULLISH_AGGRESSIVE: 'var(--signal-aggressive)',
  BULLISH_EMERGING: 'var(--signal-pending)',
};

function FilterField({ label, htmlFor, children }: { label: string; htmlFor: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0 space-y-1.5">
      <Label htmlFor={htmlFor} className="text-xs text-muted-foreground">
        {label}
      </Label>
      {children}
    </div>
  );
}

function NumberField({
  id,
  label,
  min,
  max,
  value,
  onChange,
}: {
  id: string;
  label: string;
  min: number;
  max: number;
  value: number;
  onChange: (value: number) => void;
}) {
  return (
    <FilterField label={label} htmlFor={id}>
      <Input
        id={id}
        type="number"
        inputMode="numeric"
        min={min}
        max={max}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="tabular-nums"
      />
    </FilterField>
  );
}

function SwitchField({
  id,
  label,
  checked,
  onCheckedChange,
}: {
  id: string;
  label: string;
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
}) {
  return (
    <div className="flex items-center gap-3">
      <Switch id={id} checked={checked} onCheckedChange={onCheckedChange} />
      <Label htmlFor={id} className="text-sm font-medium">
        {label}
      </Label>
    </div>
  );
}

function SymbolCell({ symbol, name, href }: { symbol: string; name: string | null; href: string }) {
  return (
    <div className="min-w-0">
      <Link
        href={href}
        className="font-mono font-semibold hover:underline focus-visible:underline focus-visible:outline-none"
      >
        {symbol}
      </Link>
      <p className="max-w-[14rem] truncate text-xs text-muted-foreground">{name}</p>
    </div>
  );
}

function DirectionCell({ direction }: { direction: BreakoutDirection | null }) {
  if (!direction) {
    return <span className="text-muted-foreground">-</span>;
  }

  const isBullish = direction === 'bullish';
  const Icon = isBullish ? ArrowUpRight : ArrowDownRight;
  return (
    <span className={`inline-flex items-center gap-1 font-medium ${isBullish ? 'text-positive' : 'text-negative'}`}>
      <Icon className="size-4" aria-hidden="true" />
      {formatBreakoutDirection(direction)}
    </span>
  );
}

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
