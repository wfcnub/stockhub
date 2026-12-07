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
import { parseBooleanParam, parseBoundedInteger } from '@/lib/urlParams';
import type { DivergenceConfigParams } from '@/lib/api';
import type {
  BreakoutDirection,
  DivergenceScreenerItem,
  DivergenceScreenerResponse,
  TriangleConfigParams,
  TriangleScreenerItem,
  TriangleState,
  TriangleType,
} from '@/types';

type ScreenerMode = 'divergence' | 'triangle';

type SignalFilter = 'all' | 'regular' | 'hidden';
type StrategyFilter = 'all' | 'BULLISH_CONFIRMED' | 'BULLISH_AGGRESSIVE' | 'BULLISH_EMERGING';
type GradeFilter = 'all' | 'oversold' | 'neutral';

type TriangleTypeFilter = 'all' | TriangleType;
type TriangleStateFilter = 'all' | TriangleState;
type TriangleDirectionFilter = 'all' | BreakoutDirection;

type NormalizedSignalType = Exclude<SignalFilter, 'all'>;
type NormalizedStrategyType = Exclude<StrategyFilter, 'all'>;
type NormalizedGrade = 'oversold' | 'neutral';

const DEFAULT_ITEMS_PER_PAGE = 10;
const ITEMS_PER_PAGE_OPTIONS = [10, 20, 50] as const;

// Contract allows 1-30 days for /screener/divergences and /screener/triangles.
const DEFAULT_LOOKBACK_DAYS = 7;
const LOOKBACK_DAYS_OPTIONS = [1, 3, 7, 14, 30] as const;

const DEFAULT_PIVOT_LEFT_WINDOW = 5;
const DEFAULT_CONFIRMED_RIGHT_MIN = 2;
const DEFAULT_CONFIRMED_RIGHT_MAX = 5;
const DEFAULT_AGGRESSIVE_RIGHT_MIN = 0;
const DEFAULT_AGGRESSIVE_RIGHT_MAX = 1;

const DEFAULT_TRIANGLE_LOOKBACK_BARS = 60;
const DEFAULT_TRIANGLE_PIVOT_LEFT = 3;
const DEFAULT_TRIANGLE_PIVOT_RIGHT = 1;
const DEFAULT_TRIANGLE_MIN_CONFIDENCE = 0;

type DivergenceItemAliases = Partial<{
  divergence_type: unknown;
  logic_type: unknown;
  signal_type: unknown;
  strategy: unknown;
  strategy_name: unknown;
  strategyType: unknown;
  grade_type: unknown;
  signal_grade: unknown;
}>;

function normalizeToken(value: unknown): string | null {
  if (typeof value !== 'string') {
    return null;
  }

  const normalized = value
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '');

  return normalized.length > 0 ? normalized : null;
}

function firstDefined(...values: unknown[]): unknown {
  for (const value of values) {
    if (value !== undefined && value !== null) {
      return value;
    }
  }

  return null;
}

function normalizeSignalType(value: unknown): NormalizedSignalType | null {
  const normalized = normalizeToken(value);
  if (!normalized) {
    return null;
  }

  if (
    normalized === 'regular' ||
    normalized === 'regular_bullish' ||
    normalized === 'bullish_regular' ||
    normalized.includes('regular')
  ) {
    return 'regular';
  }
  if (
    normalized === 'hidden' ||
    normalized === 'hidden_bullish' ||
    normalized === 'bullish_hidden' ||
    normalized.includes('hidden')
  ) {
    return 'hidden';
  }

  return null;
}

function normalizeGrade(value: unknown): NormalizedGrade | null {
  const normalized = normalizeToken(value);
  if (!normalized) {
    return null;
  }

  if (normalized.includes('oversold')) {
    return 'oversold';
  }
  if (normalized.includes('neutral')) {
    return 'neutral';
  }

  return null;
}

function normalizeStrategyType(value: unknown): NormalizedStrategyType | null {
  const normalized = normalizeToken(value);
  if (!normalized) {
    return null;
  }

  if (normalized.includes('aggressive')) {
    return 'BULLISH_AGGRESSIVE';
  }
  if (normalized.includes('emerging')) {
    return 'BULLISH_EMERGING';
  }
  if (normalized.includes('confirmed')) {
    return 'BULLISH_CONFIRMED';
  }

  return null;
}

function toSignalFilter(value: string): SignalFilter {
  if (value === 'regular' || value === 'hidden') {
    return value;
  }

  return 'all';
}

function toGradeFilter(value: string): GradeFilter {
  if (value === 'oversold' || value === 'neutral') {
    return value;
  }

  return 'all';
}

function toStrategyFilter(value: string): StrategyFilter {
  if (value === 'BULLISH_CONFIRMED' || value === 'BULLISH_AGGRESSIVE' || value === 'BULLISH_EMERGING') {
    return value;
  }

  return 'all';
}

function toMode(value: string | null): ScreenerMode {
  return value === 'triangle' ? 'triangle' : 'divergence';
}

function toTriangleTypeFilter(value: string | null): TriangleTypeFilter {
  if (value === 'ascending' || value === 'descending' || value === 'symmetrical') {
    return value;
  }

  return 'all';
}

function toTriangleStateFilter(value: string | null): TriangleStateFilter {
  if (value === 'potential' || value === 'breakout') {
    return value;
  }

  return 'all';
}

function toTriangleDirectionFilter(value: string | null): TriangleDirectionFilter {
  if (value === 'bullish' || value === 'bearish') {
    return value;
  }

  return 'all';
}

function normalizeIndexCode(value: string): string {
  return value.trim().toUpperCase();
}

function resolveTriangleState(
  includePotential: boolean,
  includeBreakouts: boolean,
  stateFilter: TriangleStateFilter,
): TriangleStateFilter | null {
  if (!includePotential && !includeBreakouts) {
    return null;
  }

  if (includePotential && includeBreakouts) {
    return stateFilter;
  }

  return includePotential ? 'potential' : 'breakout';
}

function formatTimestamp(unixSeconds: number): string {
  return new Date(unixSeconds * 1000).toLocaleString('en-GB', {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
  });
}

function formatPrice(value: number): string {
  return value.toLocaleString('id-ID', {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  });
}

function formatRsi(value: number): string {
  return value.toLocaleString('id-ID', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function formatTriangleType(value: TriangleType): string {
  if (value === 'ascending') {
    return 'Ascending';
  }
  if (value === 'descending') {
    return 'Descending';
  }
  return 'Symmetrical';
}

function formatBreakoutDirection(value: BreakoutDirection | null): string {
  if (!value) {
    return '-';
  }

  return value === 'bullish' ? 'Bullish' : 'Bearish';
}

// Stable empty references so memoised values do not change identity on every render.
const EMPTY_DIVERGENCE_RESULTS: DivergenceScreenerItem[] = [];
const EMPTY_TRIANGLE_RESULTS: TriangleScreenerItem[] = [];

function normalizeDivergenceResults(response: DivergenceScreenerResponse): DivergenceScreenerItem[] {
  return response.results.map((item) => {
    const itemWithAliases = item as DivergenceScreenerItem & DivergenceItemAliases;
    const signalType = normalizeSignalType(
      firstDefined(
        itemWithAliases.type,
        itemWithAliases.divergence_type,
        itemWithAliases.logic_type,
        itemWithAliases.signal_type,
      ),
    );
    const grade = normalizeGrade(
      firstDefined(itemWithAliases.grade, itemWithAliases.grade_type, itemWithAliases.signal_grade),
    );
    const strategyType = normalizeStrategyType(
      firstDefined(
        itemWithAliases.strategy_type,
        itemWithAliases.strategy,
        itemWithAliases.strategy_name,
        itemWithAliases.strategyType,
      ),
    );

    const signalTimestamp =
      typeof (item as { signal_timestamp?: unknown }).signal_timestamp === 'number'
        ? Number((item as { signal_timestamp: number }).signal_timestamp)
        : typeof item.confirmation_timestamp === 'number'
          ? Number(item.confirmation_timestamp)
          : Number(item.p2.timestamp);

    const invalidationLevel =
      typeof (item as { invalidation_level?: unknown }).invalidation_level === 'number'
        ? Number((item as { invalidation_level: number }).invalidation_level)
        : null;

    const isInvalidated =
      typeof (item as { is_invalidated?: unknown }).is_invalidated === 'boolean'
        ? Boolean((item as { is_invalidated: boolean }).is_invalidated)
        : false;

    const inferredStrategyType =
      strategyType ?? (invalidationLevel !== null ? 'BULLISH_AGGRESSIVE' : 'BULLISH_CONFIRMED');

    const inferredGrade =
      grade ?? (inferredStrategyType === 'BULLISH_AGGRESSIVE' && item.p2.rsi_14 <= 30 ? 'oversold' : 'neutral');

    const actionHint =
      typeof (item as { action?: unknown }).action === 'string'
        ? String((item as { action: string }).action)
        : inferredStrategyType === 'BULLISH_AGGRESSIVE'
          ? 'Potential Bottom - Monitor for Open Entry.'
          : 'Confirmed divergence setup';

    return {
      ...item,
      type: signalType ?? 'regular',
      strategy_type: inferredStrategyType,
      grade: inferredGrade,
      signal_timestamp: signalTimestamp,
      invalidation_level: invalidationLevel,
      is_invalidated: isInvalidated,
      action: actionHint,
    };
  });
}

function ScreenerContent() {
  const router = useRouter();
  const searchParams = useSearchParams();

  const initialMode = toMode(searchParams.get('mode'));
  const initialPageSizeValue = Number(searchParams.get('page_size'));
  const initialItemsPerPage = ITEMS_PER_PAGE_OPTIONS.some((size) => size === initialPageSizeValue)
    ? initialPageSizeValue
    : DEFAULT_ITEMS_PER_PAGE;
  const initialPageValue = Number(searchParams.get('page'));
  const initialPage = Number.isInteger(initialPageValue) && initialPageValue > 0 ? initialPageValue - 1 : 0;

  const initialLookbackDaysValue = Number(searchParams.get('days'));
  const initialLookbackDays = LOOKBACK_DAYS_OPTIONS.some((option) => option === initialLookbackDaysValue)
    ? initialLookbackDaysValue
    : DEFAULT_LOOKBACK_DAYS;

  const initialPivotLeft = parseBoundedInteger(searchParams.get('pivot_left'), DEFAULT_PIVOT_LEFT_WINDOW, 1, 20);
  const initialConfirmedMin = parseBoundedInteger(searchParams.get('conf_min'), DEFAULT_CONFIRMED_RIGHT_MIN, 0, 10);
  const initialConfirmedMax = parseBoundedInteger(searchParams.get('conf_max'), DEFAULT_CONFIRMED_RIGHT_MAX, 0, 10);
  const initialAggressiveMin = parseBoundedInteger(searchParams.get('agg_min'), DEFAULT_AGGRESSIVE_RIGHT_MIN, 0, 10);
  const initialAggressiveMax = parseBoundedInteger(searchParams.get('agg_max'), DEFAULT_AGGRESSIVE_RIGHT_MAX, 0, 10);
  const initialAuditMode = parseBooleanParam(searchParams.get('audit'), false);

  const initialTriangleTypeFilter = toTriangleTypeFilter(searchParams.get('tri_type'));
  const initialTriangleStateFilter = toTriangleStateFilter(searchParams.get('tri_state'));
  const initialTriangleDirectionFilter = toTriangleDirectionFilter(searchParams.get('tri_dir'));
  const initialTriangleMinConfidence = parseBoundedInteger(
    searchParams.get('tri_min_conf'),
    DEFAULT_TRIANGLE_MIN_CONFIDENCE,
    0,
    100,
  );
  const initialTriangleIncludePotential = parseBooleanParam(searchParams.get('tri_potential'), true);
  const initialTriangleIncludeBreakouts = parseBooleanParam(searchParams.get('tri_breakout'), true);
  const initialTriangleLookbackBars = parseBoundedInteger(
    searchParams.get('tri_lookback'),
    DEFAULT_TRIANGLE_LOOKBACK_BARS,
    30,
    180,
  );
  const initialTrianglePivotLeft = parseBoundedInteger(
    searchParams.get('tri_left'),
    DEFAULT_TRIANGLE_PIVOT_LEFT,
    1,
    10,
  );
  const initialTrianglePivotRight = parseBoundedInteger(
    searchParams.get('tri_right'),
    DEFAULT_TRIANGLE_PIVOT_RIGHT,
    0,
    10,
  );
  const initialTriangleBreakoutRelaxed = parseBooleanParam(searchParams.get('tri_breakout_relaxed'), false);
  const initialTriangleIndexCode = normalizeIndexCode(searchParams.get('tri_index') || '');

  const [mode, setMode] = useState<ScreenerMode>(initialMode);

  const [strategyFilter, setStrategyFilter] = useState<StrategyFilter>('all');
  const [signalFilter, setSignalFilter] = useState<SignalFilter>('all');
  const [gradeFilter, setGradeFilter] = useState<GradeFilter>('all');

  const [triangleTypeFilter, setTriangleTypeFilter] = useState<TriangleTypeFilter>(initialTriangleTypeFilter);
  const [triangleStateFilter, setTriangleStateFilter] = useState<TriangleStateFilter>(initialTriangleStateFilter);
  const [triangleDirectionFilter, setTriangleDirectionFilter] =
    useState<TriangleDirectionFilter>(initialTriangleDirectionFilter);
  const [triangleMinConfidence, setTriangleMinConfidence] = useState(initialTriangleMinConfidence);

  const [itemsPerPage, setItemsPerPage] = useState(initialItemsPerPage);
  const [page, setPage] = useState(initialPage);

  const [lookbackDays, setLookbackDays] = useState(initialLookbackDays);
  const [pivotLeftWindow, setPivotLeftWindow] = useState(initialPivotLeft);
  const [confirmedRightMin, setConfirmedRightMin] = useState(initialConfirmedMin);
  const [confirmedRightMax, setConfirmedRightMax] = useState(initialConfirmedMax);
  const [aggressiveRightMin, setAggressiveRightMin] = useState(initialAggressiveMin);
  const [aggressiveRightMax, setAggressiveRightMax] = useState(initialAggressiveMax);
  const [includeInvalidated, setIncludeInvalidated] = useState(initialAuditMode);

  const [triangleIncludePotential, setTriangleIncludePotential] = useState(initialTriangleIncludePotential);
  const [triangleIncludeBreakouts, setTriangleIncludeBreakouts] = useState(initialTriangleIncludeBreakouts);
  const [triangleLookbackBars, setTriangleLookbackBars] = useState(initialTriangleLookbackBars);
  const [trianglePivotLeftWindow, setTrianglePivotLeftWindow] = useState(initialTrianglePivotLeft);
  const [trianglePivotRightWindow, setTrianglePivotRightWindow] = useState(initialTrianglePivotRight);
  const [triangleBreakoutRelaxed, setTriangleBreakoutRelaxed] = useState(initialTriangleBreakoutRelaxed);
  const [triangleIndexCode, setTriangleIndexCode] = useState(initialTriangleIndexCode);

  const effectiveTriangleState = useMemo(() => {
    return resolveTriangleState(triangleIncludePotential, triangleIncludeBreakouts, triangleStateFilter);
  }, [triangleIncludePotential, triangleIncludeBreakouts, triangleStateFilter]);

  const buildTriangleTickerHref = useCallback(
    (symbol: string) => {
      const params = new URLSearchParams();
      params.set('mode', 'triangle');

      if (triangleTypeFilter !== 'all') params.set('tri_type', triangleTypeFilter);
      if (triangleStateFilter !== 'all') params.set('tri_state', triangleStateFilter);
      if (triangleDirectionFilter !== 'all') params.set('tri_dir', triangleDirectionFilter);
      if (triangleMinConfidence !== DEFAULT_TRIANGLE_MIN_CONFIDENCE) {
        params.set('tri_min_conf', String(triangleMinConfidence));
      }
      if (!triangleIncludePotential) params.set('tri_potential', '0');
      if (!triangleIncludeBreakouts) params.set('tri_breakout', '0');
      if (triangleLookbackBars !== DEFAULT_TRIANGLE_LOOKBACK_BARS) {
        params.set('tri_lookback', String(triangleLookbackBars));
      }
      if (trianglePivotLeftWindow !== DEFAULT_TRIANGLE_PIVOT_LEFT) {
        params.set('tri_left', String(trianglePivotLeftWindow));
      }
      if (trianglePivotRightWindow !== DEFAULT_TRIANGLE_PIVOT_RIGHT) {
        params.set('tri_right', String(trianglePivotRightWindow));
      }
      if (triangleBreakoutRelaxed) params.set('tri_breakout_relaxed', '1');

      const normalizedIndexCode = normalizeIndexCode(triangleIndexCode);
      if (normalizedIndexCode) {
        params.set('tri_index', normalizedIndexCode);
      }

      return `/tickers/${symbol}?${params.toString()}`;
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
  const divergenceParams: DivergenceConfigParams = {
    pivot_left_window: pivotLeftWindow,
    confirmed_right_min: confirmedRightMin,
    confirmed_right_max: confirmedRightMax,
    aggressive_right_min: aggressiveRightMin,
    aggressive_right_max: aggressiveRightMax,
    include_invalidated: includeInvalidated,
  };
  const divergenceQuery = useQuery({
    ...divergenceScreenerQuery(lookbackDays, divergenceParams),
    enabled: mode === 'divergence',
    select: normalizeDivergenceResults,
  });

  const triangleParams: TriangleConfigParams = {
    lookback_bars: triangleLookbackBars,
    pivot_left_window: trianglePivotLeftWindow,
    pivot_right_window: trianglePivotRightWindow,
    breakout_relaxed: triangleBreakoutRelaxed,
    triangle_types: triangleTypeFilter === 'all' ? undefined : [triangleTypeFilter],
    direction: triangleDirectionFilter,
    min_confidence: triangleMinConfidence,
    state: effectiveTriangleState === null || effectiveTriangleState === 'all' ? undefined : effectiveTriangleState,
    index_code: normalizeIndexCode(triangleIndexCode) || undefined,
    limit: 500,
  };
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
    const params = new URLSearchParams();

    if (mode === 'triangle') {
      params.set('mode', 'triangle');
    }

    if (itemsPerPage !== DEFAULT_ITEMS_PER_PAGE) params.set('page_size', String(itemsPerPage));
    if (page > 0) params.set('page', String(page + 1));
    if (lookbackDays !== DEFAULT_LOOKBACK_DAYS) params.set('days', String(lookbackDays));

    if (mode === 'divergence') {
      if (pivotLeftWindow !== DEFAULT_PIVOT_LEFT_WINDOW) params.set('pivot_left', String(pivotLeftWindow));
      if (confirmedRightMin !== DEFAULT_CONFIRMED_RIGHT_MIN) params.set('conf_min', String(confirmedRightMin));
      if (confirmedRightMax !== DEFAULT_CONFIRMED_RIGHT_MAX) params.set('conf_max', String(confirmedRightMax));
      if (aggressiveRightMin !== DEFAULT_AGGRESSIVE_RIGHT_MIN) params.set('agg_min', String(aggressiveRightMin));
      if (aggressiveRightMax !== DEFAULT_AGGRESSIVE_RIGHT_MAX) params.set('agg_max', String(aggressiveRightMax));
      if (includeInvalidated) params.set('audit', '1');
    } else {
      if (triangleTypeFilter !== 'all') params.set('tri_type', triangleTypeFilter);
      if (triangleStateFilter !== 'all') params.set('tri_state', triangleStateFilter);
      if (triangleDirectionFilter !== 'all') params.set('tri_dir', triangleDirectionFilter);
      if (triangleMinConfidence !== DEFAULT_TRIANGLE_MIN_CONFIDENCE)
        params.set('tri_min_conf', String(triangleMinConfidence));
      if (!triangleIncludePotential) params.set('tri_potential', '0');
      if (!triangleIncludeBreakouts) params.set('tri_breakout', '0');
      if (triangleLookbackBars !== DEFAULT_TRIANGLE_LOOKBACK_BARS)
        params.set('tri_lookback', String(triangleLookbackBars));
      if (trianglePivotLeftWindow !== DEFAULT_TRIANGLE_PIVOT_LEFT)
        params.set('tri_left', String(trianglePivotLeftWindow));
      if (trianglePivotRightWindow !== DEFAULT_TRIANGLE_PIVOT_RIGHT)
        params.set('tri_right', String(trianglePivotRightWindow));
      if (triangleBreakoutRelaxed) params.set('tri_breakout_relaxed', '1');
      if (normalizeIndexCode(triangleIndexCode)) params.set('tri_index', normalizeIndexCode(triangleIndexCode));
    }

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

  const filteredDivergenceResults = useMemo(() => {
    return divergenceResults.filter((item) => {
      const normalizedStrategy = normalizeStrategyType(item.strategy_type);
      const normalizedSignalType = normalizeSignalType(item.type);
      const normalizedGrade = normalizeGrade(item.grade);

      if (strategyFilter !== 'all' && normalizedStrategy !== strategyFilter) {
        return false;
      }

      if (signalFilter !== 'all' && normalizedSignalType !== signalFilter) {
        return false;
      }

      if (gradeFilter === 'oversold') {
        if (normalizedGrade !== 'oversold') {
          return false;
        }
      } else if (gradeFilter !== 'all' && normalizedGrade !== gradeFilter) {
        return false;
      }

      return true;
    });
  }, [gradeFilter, divergenceResults, signalFilter, strategyFilter]);

  const filteredTriangleResults = useMemo(() => {
    if (effectiveTriangleState === null) {
      return [];
    }

    return triangleResults.filter((item) => {
      if (triangleTypeFilter !== 'all' && item.triangle_type !== triangleTypeFilter) {
        return false;
      }

      if (effectiveTriangleState !== 'all' && item.state !== effectiveTriangleState) {
        return false;
      }

      if (triangleDirectionFilter !== 'all') {
        if (item.state !== 'breakout') {
          return false;
        }
        if (item.breakout_direction !== triangleDirectionFilter) {
          return false;
        }
      }

      if (item.confidence_score < triangleMinConfidence) {
        return false;
      }

      return true;
    });
  }, [effectiveTriangleState, triangleResults, triangleTypeFilter, triangleDirectionFilter, triangleMinConfidence]);

  const activeFilteredCount = mode === 'divergence' ? filteredDivergenceResults.length : filteredTriangleResults.length;

  // Keep the page inside the filtered result count. Adjusting state while rendering is React's
  // recommended alternative to an effect for derived state.
  if (!isLoading) {
    const maxPage = Math.max(0, Math.ceil(activeFilteredCount / itemsPerPage) - 1);
    if (page > maxPage) {
      setPage(maxPage);
    }
  }

  const paginatedDivergenceResults = useMemo(() => {
    const start = page * itemsPerPage;
    return filteredDivergenceResults.slice(start, start + itemsPerPage);
  }, [filteredDivergenceResults, itemsPerPage, page]);

  const paginatedTriangleResults = useMemo(() => {
    const start = page * itemsPerPage;
    return filteredTriangleResults.slice(start, start + itemsPerPage);
  }, [filteredTriangleResults, itemsPerPage, page]);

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

  const regularCount = divergenceResults.filter((item) => item.type === 'regular').length;
  const hiddenCount = divergenceResults.filter((item) => item.type === 'hidden').length;
  const aggressiveCount = divergenceResults.filter((item) => item.strategy_type === 'BULLISH_AGGRESSIVE').length;
  const confirmedCount = divergenceResults.filter((item) => item.strategy_type === 'BULLISH_CONFIRMED').length;
  const emergingCount = divergenceResults.filter((item) => item.strategy_type === 'BULLISH_EMERGING').length;
  const invalidatedCount = divergenceResults.filter((item) => item.is_invalidated === true).length;
  const oversoldCount = divergenceResults.filter((item) => normalizeGrade(item.grade) === 'oversold').length;

  const trianglePotentialCount = triangleResults.filter((item) => item.state === 'potential').length;
  const triangleBreakoutCount = triangleResults.filter((item) => item.state === 'breakout').length;
  const triangleBullishCount = triangleResults.filter((item) => item.breakout_direction === 'bullish').length;
  const triangleBearishCount = triangleResults.filter((item) => item.breakout_direction === 'bearish').length;
  const triangleHighConfidenceCount = triangleResults.filter((item) => item.confidence_level === 'high').length;

  const totalPages = Math.ceil(activeFilteredCount / itemsPerPage);
  const visibleStart = activeFilteredCount === 0 ? 0 : page * itemsPerPage + 1;
  const visibleEnd = Math.min((page + 1) * itemsPerPage, activeFilteredCount);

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
            {formatPrice(row.original.p1.low)} / {formatRsi(row.original.p1.rsi_14)}
          </span>
        ),
      },
      {
        id: 'p2',
        header: 'P2 low / RSI',
        cell: ({ row }) => (
          <span className="text-muted-foreground tabular-nums">
            {formatPrice(row.original.p2.low)} / {formatRsi(row.original.p2.rsi_14)}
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
            <span className="font-semibold">{row.original.confidence_score}</span>{' '}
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
            {row.original.volume_ratio !== null
              ? row.original.volume_ratio.toLocaleString('en-US', {
                  minimumFractionDigits: 2,
                  maximumFractionDigits: 2,
                })
              : '-'}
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
        <TabsList aria-label="Screening mode">
          <TabsTrigger value="divergence">Divergence</TabsTrigger>
          <TabsTrigger value="triangle">Triangle</TabsTrigger>
        </TabsList>
      </Tabs>

      {mode === 'divergence' ? (
        <StatStrip
          isLoading={isLoading}
          items={[
            { label: 'Regular bullish', value: regularCount },
            { label: 'Hidden bullish', value: hiddenCount },
            { label: 'Confirmed', value: confirmedCount, color: STRATEGY_COLORS.BULLISH_CONFIRMED },
            { label: 'Aggressive', value: aggressiveCount, color: STRATEGY_COLORS.BULLISH_AGGRESSIVE },
            {
              label: 'Emerging',
              value: emergingCount,
              color: STRATEGY_COLORS.BULLISH_EMERGING,
              note: includeInvalidated ? `Invalidated: ${invalidatedCount}` : undefined,
            },
            { label: 'Oversold grade', value: oversoldCount, color: 'var(--warning)' },
          ]}
        />
      ) : (
        <StatStrip
          isLoading={isLoading}
          items={[
            { label: 'Potential', value: trianglePotentialCount, color: 'var(--signal-pending)' },
            { label: 'Breakouts', value: triangleBreakoutCount },
            { label: 'Bullish breakouts', value: triangleBullishCount, color: 'var(--positive)' },
            { label: 'Bearish breakouts', value: triangleBearishCount, color: 'var(--negative)' },
            { label: 'High confidence', value: triangleHighConfidenceCount },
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

function SymbolCell({ symbol, name, href }: { symbol: string; name: string; href: string }) {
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
