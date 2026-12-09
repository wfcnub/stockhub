'use client';

import { useState, useMemo } from 'react';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useParams, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import type {
  ChartDataPoint,
  TimeRangeValue,
  DivergenceEvent,
  TriangleEvent,
  TriangleType,
  TriangleConfigParams,
  MACDMovingAverageType,
} from '@/types';
import { chartQuery, tickerDivergencesQuery, tickerQuery, tickerTrianglesQuery } from '@/lib/queries';
import { KeyMetrics, TickerChart, MACDChart } from '@/components/ticker';
import { ChevronLeft } from 'lucide-react';
import { ControlShell } from '@/components/layout/ControlShell';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { parseBooleanParam, parseBoundedInteger, parseChartViewMode } from '@/lib/urlParams';

// Stable empty references so memoised values do not change identity on every render.
const EMPTY_CHART_DATA: ChartDataPoint[] = [];
const EMPTY_DIVERGENCES: DivergenceEvent[] = [];
const EMPTY_TRIANGLES: TriangleEvent[] = [];

const DEFAULT_MA_PERIODS = [10, 15, 20, 50, 100, 200];

const DEFAULT_TRIANGLE_LOOKBACK_BARS = 60;
const DEFAULT_TRIANGLE_PIVOT_LEFT = 3;
const DEFAULT_TRIANGLE_PIVOT_RIGHT = 1;
const DEFAULT_TRIANGLE_MIN_CONFIDENCE = 0;

function normalizeIndexCode(value: string): string {
  return value.trim().toUpperCase();
}

export default function TickerDetailPage() {
  const params = useParams();
  const searchParams = useSearchParams();
  const symbol = params.symbol as string;

  const [selectedRange, setSelectedRange] = useState<TimeRangeValue>('ALL');
  const [selectedMA, setSelectedMA] = useState<number[]>(DEFAULT_MA_PERIODS);
  const [selectedMacdType, setSelectedMacdType] = useState<MACDMovingAverageType>('sma');

  const initialViewMode = parseChartViewMode(searchParams.get('mode'));

  const triangleQueryParams = useMemo<TriangleConfigParams | undefined>(() => {
    if (initialViewMode !== 'triangle_patterns') {
      return undefined;
    }

    const lookbackBars = parseBoundedInteger(searchParams.get('tri_lookback'), DEFAULT_TRIANGLE_LOOKBACK_BARS, 30, 180);
    const pivotLeftWindow = parseBoundedInteger(searchParams.get('tri_left'), DEFAULT_TRIANGLE_PIVOT_LEFT, 1, 10);
    const pivotRightWindow = parseBoundedInteger(searchParams.get('tri_right'), DEFAULT_TRIANGLE_PIVOT_RIGHT, 0, 10);
    const minConfidence = parseBoundedInteger(
      searchParams.get('tri_min_conf'),
      DEFAULT_TRIANGLE_MIN_CONFIDENCE,
      0,
      100,
    );

    const triType = searchParams.get('tri_type');
    const triState = searchParams.get('tri_state');
    const triDirection = searchParams.get('tri_dir');

    const includePotential = parseBooleanParam(searchParams.get('tri_potential'), true);
    const includeBreakouts = parseBooleanParam(searchParams.get('tri_breakout'), true);
    const breakoutRelaxed = parseBooleanParam(searchParams.get('tri_breakout_relaxed'), false);

    const triangleTypes =
      triType === 'ascending' || triType === 'descending' || triType === 'symmetrical'
        ? ([triType] as TriangleType[])
        : undefined;

    const state = triState === 'potential' || triState === 'breakout' ? triState : undefined;
    const direction = triDirection === 'bullish' || triDirection === 'bearish' ? triDirection : 'all';

    const indexCode = normalizeIndexCode(searchParams.get('tri_index') || '');

    return {
      lookback_bars: lookbackBars,
      pivot_left_window: pivotLeftWindow,
      pivot_right_window: pivotRightWindow,
      include_potential: includePotential,
      include_breakouts: includeBreakouts,
      breakout_relaxed: breakoutRelaxed,
      triangle_types: triangleTypes,
      direction,
      state,
      min_confidence: minConfidence,
      index_code: indexCode || undefined,
    };
  }, [initialViewMode, searchParams]);

  const tickerResult = useQuery(tickerQuery(symbol));
  const chartResult = useQuery({
    ...chartQuery(symbol, {
      range: selectedRange,
      ma_periods: selectedMA.length > 0 ? selectedMA.join(',') : undefined,
    }),
    // Keep showing the previous range/MA data (under the loading overlay) while the next one loads.
    placeholderData: keepPreviousData,
  });
  // Divergence and triangle overlays are optional: a failed request never blocks the main chart,
  // it just shows no overlay.
  const divergencesResult = useQuery(tickerDivergencesQuery(symbol, { include_invalidated: true }));
  const trianglesResult = useQuery(tickerTrianglesQuery(symbol, triangleQueryParams));

  const ticker = tickerResult.data ?? null;
  const isLoading = tickerResult.isPending;
  const error = tickerResult.error ? tickerResult.error.message : null;
  const rawChartData = chartResult.data?.data ?? EMPTY_CHART_DATA;
  const chartLoading = chartResult.isFetching;
  const chartError = chartResult.error ? chartResult.error.message : null;
  const divergences = divergencesResult.data?.events ?? EMPTY_DIVERGENCES;
  const triangles = trianglesResult.data?.events ?? EMPTY_TRIANGLES;

  const macdChartData = useMemo(() => {
    return rawChartData.map((point) => {
      const modeData = point.indicators.macd_modes;
      if (!modeData) {
        return point;
      }

      const selectedMacd = modeData[selectedMacdType] ?? modeData.sma ?? modeData.ema ?? point.indicators.macd;

      if (!selectedMacd) {
        return point;
      }

      return {
        ...point,
        // The generated `indicators` type has an index signature for the dynamic `ma_<period>` keys,
        // which TypeScript cannot reconcile with the object-valued `macd`; the cast keeps the shape.
        indicators: {
          ...point.indicators,
          macd: selectedMacd,
        } as ChartDataPoint['indicators'],
      };
    });
  }, [rawChartData, selectedMacdType]);

  const isSelectedMacdModeAvailable = useMemo(() => {
    return rawChartData.some((point) => Boolean(point.indicators.macd_modes?.[selectedMacdType]));
  }, [rawChartData, selectedMacdType]);

  if (isLoading) {
    return (
      <ControlShell
        activeSection="analysis"
        title={symbol}
        subtitle="Loading the profile and chart history..."
        actionLabel="All tickers"
        actionHref="/tickers"
      >
        <div className="space-y-6" aria-busy="true">
          <Skeleton className="h-40 rounded-xl" />
          <Skeleton className="h-[520px] rounded-xl" />
          <Skeleton className="h-48 rounded-xl" />
        </div>
      </ControlShell>
    );
  }

  return (
    <ControlShell
      activeSection="analysis"
      title={symbol}
      subtitle={
        error
          ? 'Some data could not be loaded. The parts that did load are below.'
          : 'Valuation, price structure and momentum.'
      }
      actionLabel="All tickers"
      actionHref="/tickers"
    >
      <Button asChild variant="ghost" size="sm" className="-ml-2 text-muted-foreground hover:text-foreground">
        <Link href="/tickers">
          <ChevronLeft data-icon="inline-start" />
          Back to tickers
        </Link>
      </Button>

      {error ? (
        <ErrorNotice title="Failed to load ticker profile" message={error} />
      ) : ticker ? (
        <KeyMetrics symbol={ticker.symbol} name={ticker.name} sector={ticker.sector} metrics={ticker.key_metrics} />
      ) : (
        <p className="rounded-xl border border-dashed p-4 text-sm text-muted-foreground">No profile for this ticker.</p>
      )}

      <TickerChart
        key={`${symbol}:${initialViewMode}`}
        symbol={symbol}
        data={rawChartData}
        divergences={divergences}
        triangles={triangles}
        isLoading={chartLoading}
        error={chartError}
        initialViewMode={initialViewMode}
        selectedRange={selectedRange}
        selectedMA={selectedMA}
        onRangeChange={setSelectedRange}
        onMAChange={setSelectedMA}
      />

      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="text-lg font-bold">Momentum</h3>
          <div className="flex items-center gap-2">
            <span id="macd-type-label" className="text-sm text-muted-foreground">
              MACD average
            </span>
            <ToggleGroup
              type="single"
              spacing={1}
              value={selectedMacdType}
              onValueChange={(value) => value && setSelectedMacdType(value as MACDMovingAverageType)}
              aria-labelledby="macd-type-label"
            >
              {(['sma', 'ema'] as const).map((mode) => (
                <ToggleGroupItem key={mode} value={mode} className="h-8 px-3 text-xs font-semibold uppercase">
                  {mode}
                </ToggleGroupItem>
              ))}
            </ToggleGroup>
          </div>
        </div>

        {!isSelectedMacdModeAvailable ? (
          <p className="text-xs text-muted-foreground">
            {selectedMacdType.toUpperCase()} data is not available yet for this ticker; showing the stored MACD series
            instead.
          </p>
        ) : null}

        <MACDChart data={macdChartData} mode={selectedMacdType} />
      </div>
    </ControlShell>
  );
}
