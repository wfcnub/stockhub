'use client';

import { useCallback, useMemo } from 'react';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useParams, usePathname, useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import type { ChartDataPoint, DivergenceEvent, TriangleEvent, TriangleType, TriangleConfigParams } from '@/types';
import {
  chartQuery,
  detectorsQuery,
  similarSignalsQuery,
  tickerActionsQuery,
  calendarEventsQuery,
  tickerDivergencesQuery,
  tickerQuery,
  tickerSignalHistoryQuery,
  tickerTrianglesQuery,
} from '@/lib/queries';
import { KeyMetrics, RegimeBadge, TickerChart, MACDChart, TradeTicket } from '@/components/ticker';
import { ChevronLeft } from 'lucide-react';
import { ControlShell } from '@/components/layout/ControlShell';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import { AddToWatchlist } from '@/components/watchlists/AddToWatchlist';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { parseBooleanParam, parseBoundedInteger } from '@/lib/urlParams';
import {
  buildChartPageSearchParams,
  hydrateDetectorRegistry,
  parseChartPageState,
  type ChartPageState,
} from '@/lib/chartPageState';
import { parseMarkerId } from '@/lib/signalAudit';
import { regimeIndexFor } from '@/lib/chartEvents';
import { parseTickerParam } from '@/lib/symbols';

// Stable empty references so memoised values do not change identity on every render.
const EMPTY_CHART_DATA: ChartDataPoint[] = [];
const EMPTY_DIVERGENCES: DivergenceEvent[] = [];
const EMPTY_TRIANGLES: TriangleEvent[] = [];

const DEFAULT_TRIANGLE_LOOKBACK_BARS = 60;
const DEFAULT_TRIANGLE_PIVOT_LEFT = 3;
const DEFAULT_TRIANGLE_PIVOT_RIGHT = 1;
const DEFAULT_TRIANGLE_MIN_CONFIDENCE = 0;

function normalizeIndexCode(value: string): string {
  return value.trim().toUpperCase();
}

export default function TickerDetailPage() {
  const params = useParams();
  const pathname = usePathname();
  const router = useRouter();
  const searchParams = useSearchParams();
  // Bare `BBCA` or canonical `NASDAQ:AAPL` (#147); the API accepts both in every ticker path.
  const symbol = parseTickerParam(params.symbol);

  const detectorsResult = useQuery(detectorsQuery());
  const detectors = useMemo(
    () => hydrateDetectorRegistry(detectorsResult.data?.detectors),
    [detectorsResult.data?.detectors],
  );

  const pageState = useMemo(() => parseChartPageState(searchParams, detectors), [searchParams, detectors]);

  const updateState = useCallback(
    (patch: Partial<ChartPageState>) => {
      const nextState: ChartPageState = { ...pageState, ...patch };
      const nextParams = buildChartPageSearchParams(nextState, searchParams);
      const query = nextParams.toString();
      router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
    },
    [pageState, pathname, router, searchParams],
  );

  const triangleQueryParams = useMemo<TriangleConfigParams | undefined>(() => {
    const hasTriangleOverlay = pageState.overlays.includes('triangle');
    if (!hasTriangleOverlay && searchParams.get('mode') !== 'triangle') {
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
  }, [pageState.overlays, searchParams]);

  const tickerResult = useQuery(tickerQuery(symbol));
  const chartResult = useQuery({
    ...chartQuery(symbol, {
      range: pageState.range,
      ma_periods: pageState.ma.length > 0 ? pageState.ma.join(',') : undefined,
    }),
    // Keep showing the previous range/MA data under the progress bar while the next one loads.
    placeholderData: keepPreviousData,
  });
  // Divergence and triangle overlays are optional: a failed request never blocks the main chart.
  const divergencesResult = useQuery(tickerDivergencesQuery(symbol, { include_invalidated: true }));
  const trianglesResult = useQuery(tickerTrianglesQuery(symbol, triangleQueryParams));
  // Chart events load only when the layer is on; a failure just leaves the markers out.
  const actionsResult = useQuery({ ...tickerActionsQuery(symbol), enabled: pageState.events });

  const rawChartData = chartResult.data?.data ?? EMPTY_CHART_DATA;
  const viewStartDate = rawChartData[0]?.date;
  const viewEndDate = rawChartData[rawChartData.length - 1]?.date;
  // Earnings of this ticker and central-bank meetings from the first bar on; no upper bound, so the next
  // dates after the last bar can be listed under the chart (#283).
  const calendarResult = useQuery({
    ...calendarEventsQuery({ symbol, from: viewStartDate, limit: 2000 }),
    enabled: pageState.cal && Boolean(viewStartDate),
  });

  const signalHistoryResult = useQuery({
    ...tickerSignalHistoryQuery(symbol, {
      detector_id: pageState.hist,
      start_date: viewStartDate,
      end_date: viewEndDate,
      horizon: pageState.horizon,
      include_pending: true,
    }),
    enabled: pageState.hist.length > 0,
    placeholderData: keepPreviousData,
  });

  const pinnedEventId = useMemo(() => parseMarkerId(pageState.sig), [pageState.sig]);
  const similarSignalsResult = useQuery({
    ...similarSignalsQuery(pinnedEventId ?? 0, { horizon: pageState.horizon, limit: 10 }),
    enabled: pinnedEventId !== null && pageState.hist.length > 0,
  });

  // The trade ticket is long only, so only a bullish pinned signal prefills it.
  const pinnedLongSignal = useMemo(() => {
    if (pinnedEventId === null) return null;
    const event = signalHistoryResult.data?.events.find((item) => item.id === pinnedEventId);
    return event && event.direction === 'bullish' ? event : null;
  }, [pinnedEventId, signalHistoryResult.data]);

  const ticker = tickerResult.data ?? null;
  const isLoading = tickerResult.isPending;
  const error = tickerResult.error ? tickerResult.error.message : null;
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

      const selectedMacd = modeData[pageState.macdType] ?? modeData.sma ?? modeData.ema ?? point.indicators.macd;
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
  }, [rawChartData, pageState.macdType]);

  const isSelectedMacdModeAvailable = useMemo(() => {
    return rawChartData.some((point) => Boolean(point.indicators.macd_modes?.[pageState.macdType]));
  }, [rawChartData, pageState.macdType]);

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
          <Skeleton className="h-[580px] rounded-xl" />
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
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button asChild variant="ghost" size="sm" className="-ml-2 text-muted-foreground hover:text-foreground">
          <Link href="/tickers">
            <ChevronLeft data-icon="inline-start" />
            Back to tickers
          </Link>
        </Button>
        <div className="flex flex-wrap items-center gap-2">
          <RegimeBadge indexCode={regimeIndexFor(ticker)} />
          <AddToWatchlist symbol={symbol} />
          <TradeTicket symbol={symbol} data={rawChartData} pinnedSignal={pinnedLongSignal} />
        </div>
      </div>

      {error ? (
        <ErrorNotice title="Failed to load ticker profile" message={error} />
      ) : ticker ? (
        <KeyMetrics
          symbol={ticker.symbol}
          name={ticker.name}
          sector={ticker.sector}
          metrics={ticker.key_metrics}
          exchange={ticker.exchange}
          currency={ticker.currency}
        />
      ) : (
        <p className="rounded-xl border border-dashed p-4 text-sm text-muted-foreground">No profile for this ticker.</p>
      )}

      <TickerChart
        symbol={symbol}
        currency={ticker?.currency}
        assetClass={ticker?.asset_class}
        homeIndex={ticker?.index}
        detectors={detectors}
        data={rawChartData}
        divergences={divergences}
        triangles={triangles}
        signalHistory={signalHistoryResult.data}
        signalHistoryLoading={signalHistoryResult.isFetching}
        signalHistoryError={signalHistoryResult.error ? signalHistoryResult.error.message : null}
        similarSignals={similarSignalsResult.data}
        similarSignalsLoading={similarSignalsResult.isFetching}
        isLoading={chartLoading}
        error={chartError}
        selectedRange={pageState.range}
        selectedMA={pageState.ma}
        showRsi={pageState.showRsi}
        showMacd={pageState.showMacd}
        macdType={pageState.macdType}
        overlays={pageState.overlays}
        histLayers={pageState.hist}
        horizon={pageState.horizon}
        selectedSignalId={pageState.sig}
        showEvents={pageState.events}
        corporateActions={actionsResult.data?.actions}
        onShowEventsChange={(events) => updateState({ events })}
        showCalendar={pageState.cal}
        calendarEvents={calendarResult.data?.data}
        onShowCalendarChange={(cal) => updateState({ cal })}
        onRangeChange={(range) => updateState({ range })}
        onMAChange={(ma) => updateState({ ma })}
        onShowRsiChange={(showRsi) => updateState({ showRsi })}
        onShowMacdChange={(showMacd) => updateState({ showMacd })}
        onMacdTypeChange={(macdType) => updateState({ macdType })}
        onOverlaysChange={(overlays) => {
          const addedDivergence = overlays.includes('divergence') && !pageState.overlays.includes('divergence');
          updateState({
            overlays,
            ...(addedDivergence ? { showRsi: true } : {}),
          });
        }}
        onHistLayersChange={(hist) => updateState({ hist })}
        onHorizonChange={(horizon) => updateState({ horizon })}
        onSelectSignal={(sig) => updateState({ sig })}
        onClearSelectedSignal={() => updateState({ sig: null })}
      />

      {pageState.showMacd ? (
        <div className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-muted-foreground">
              Momentum · MACD ({pageState.macdType.toUpperCase()})
            </h3>
            {!isSelectedMacdModeAvailable ? (
              <p className="text-xs text-muted-foreground">
                {pageState.macdType.toUpperCase()} unavailable; showing stored MACD.
              </p>
            ) : null}
          </div>
          <MACDChart data={macdChartData} mode={pageState.macdType} />
        </div>
      ) : null}
    </ControlShell>
  );
}
