'use client';

import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import {
  createChart,
  createSeriesMarkers,
  ColorType,
  IChartApi,
  ISeriesApi,
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
} from 'lightweight-charts';
import type { ISeriesMarkersPluginApi, MouseEventParams, Time } from 'lightweight-charts';
import { useTheme } from 'next-themes';
import type {
  CalendarEventItem,
  CorporateActionItem,
  ChartDataPoint,
  TimeRangeValue,
  DivergenceEvent,
  TriangleEvent,
  MACDMovingAverageType,
  SignalHistoryEvent,
  SimilarSignalsResponse,
  TickerSignalHistoryResponse,
} from '@/types';
import { getChartThemeColors, withAlpha } from '@/lib/chartTheme';
import {
  getDivergenceBox,
  getDivergenceStyle,
  getMAColor,
  getOverlayLineGeometry,
  getTriangleColor,
  getTriangleLineWidth,
  getTriangleMarkerSize,
  getTriangleOpacity,
  getTriangleSignalPrice,
  isDivergenceShown,
  isFiniteNumber,
  isHistoricalDivergence,
  timestampToChartDate,
} from '@/lib/chartOverlays';
import { buildCursorReadout, formatDateLabel, timeToDateKey } from '@/lib/chartCursor';
import type { CursorReadout } from '@/lib/chartCursor';
import {
  CHART_DETECTOR_REGISTRY,
  type DetectorId,
  type DetectorRegistryEntry,
  type SignalAuditHorizon,
} from '@/lib/chartPageState';
import {
  buildSignalMarkers,
  findEventForChartInteraction,
  formatSignedPct,
  getOutcomeAtHorizon,
  getStatusLabel,
  parseMarkerId,
  SignalLevelsPrimitive,
} from '@/lib/signalAudit';
import {
  buildCalendarMarkers,
  buildEventMarkers,
  CALENDAR_KIND_LABELS,
  CALENDAR_KIND_LETTERS,
  describeCalendarEvent,
  describeChartEvent,
  mergeMarkers,
  placeCalendarEvents,
  placeChartEvents,
  upcomingCalendarEvents,
  type CalendarChartEvent,
  type ChartEvent,
} from '@/lib/chartEvents';
import { ChartToolbar, type DivergenceOverlayOptions } from '@/components/ticker/ChartToolbar';
import { SignalAuditPanel } from '@/components/ticker/SignalAuditPanel';
import { Card } from '@/components/ui/card';
import { Sheet, SheetContent, SheetHeader, SheetTitle } from '@/components/ui/sheet';
import { Skeleton } from '@/components/ui/skeleton';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import {
  CHART_DECIMAL_FORMAT,
  chartPriceFormat,
  CHART_VOLUME_FORMAT,
  formatDecimal,
  formatInteger,
  formatPrice,
} from '@/lib/format';

const CHART_HEIGHT = 540;
const EMPTY_ACTIONS: readonly CorporateActionItem[] = [];
const EMPTY_CALENDAR: readonly CalendarEventItem[] = [];
const XL_MEDIA_QUERY = '(min-width: 1280px)';

function subscribeXlMedia(onStoreChange: () => void): () => void {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return () => {};
  }
  const media = window.matchMedia(XL_MEDIA_QUERY);
  media.addEventListener('change', onStoreChange);
  return () => media.removeEventListener('change', onStoreChange);
}

function getXlMediaSnapshot(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return false;
  }
  return window.matchMedia(XL_MEDIA_QUERY).matches;
}

function getXlMediaServerSnapshot(): boolean {
  return false;
}

function createOverlayLine(
  overlay: HTMLDivElement,
  x1: number,
  y1: number,
  x2: number,
  y2: number,
  lineColor: string,
  lineStyle: 'solid' | 'dashed' | 'dotted',
  lineWidth = 2,
) {
  const geometry = getOverlayLineGeometry(x1, y1, x2, y2, overlay.clientWidth, overlay.clientHeight);
  if (!geometry) {
    return;
  }

  const line = document.createElement('div');
  line.style.position = 'absolute';
  line.style.left = `${geometry.left}px`;
  line.style.top = `${geometry.top}px`;
  line.style.width = `${geometry.length}px`;
  line.style.borderTop = `${lineWidth}px ${lineStyle} ${lineColor}`;
  line.style.transformOrigin = '0 0';
  line.style.transform = `rotate(${geometry.angle}deg)`;
  overlay.appendChild(line);
}

export interface TickerChartProps {
  symbol: string;
  /** Quote currency and asset class (#147): set the price precision of the axis, labels and readout. */
  currency?: string | null;
  assetClass?: string | null;
  /** The ticker's home index (e.g. `JCI`), shown as the scope of the audit panel's similar-setup stats (#323). */
  homeIndex?: string | null;
  detectors?: readonly DetectorRegistryEntry[];
  data: ChartDataPoint[];
  divergences: DivergenceEvent[];
  triangles: TriangleEvent[];
  signalHistory?: TickerSignalHistoryResponse;
  signalHistoryLoading?: boolean;
  signalHistoryError?: string | null;
  similarSignals?: SimilarSignalsResponse;
  similarSignalsLoading?: boolean;
  isLoading: boolean;
  error: string | null;
  selectedRange: TimeRangeValue;
  selectedMA: number[];
  showRsi: boolean;
  showMacd: boolean;
  macdType: MACDMovingAverageType;
  overlays: DetectorId[];
  histLayers: DetectorId[];
  horizon: SignalAuditHorizon;
  selectedSignalId: string | null;
  /** Dividend and split markers (#149); off unless the page turns them on. */
  showEvents?: boolean;
  corporateActions?: readonly CorporateActionItem[];
  onShowEventsChange?: (checked: boolean) => void;
  /** Earnings and central-bank meeting markers (#283); off unless the page turns them on. */
  showCalendar?: boolean;
  calendarEvents?: readonly CalendarEventItem[];
  onShowCalendarChange?: (checked: boolean) => void;
  onRangeChange: (range: TimeRangeValue) => void;
  onMAChange: (periods: number[]) => void;
  onShowRsiChange: (checked: boolean) => void;
  onShowMacdChange: (checked: boolean) => void;
  onMacdTypeChange: (mode: MACDMovingAverageType) => void;
  onOverlaysChange: (next: DetectorId[]) => void;
  onHistLayersChange: (next: DetectorId[]) => void;
  onHorizonChange: (horizon: SignalAuditHorizon) => void;
  onSelectSignal?: (signalId: string | null) => void;
  onClearSelectedSignal: () => void;
}

export function TickerChart({
  symbol,
  currency = null,
  assetClass = null,
  homeIndex = null,
  detectors = CHART_DETECTOR_REGISTRY,
  data,
  divergences,
  triangles,
  signalHistory,
  signalHistoryLoading = false,
  signalHistoryError = null,
  similarSignals,
  similarSignalsLoading = false,
  isLoading,
  error,
  selectedRange,
  selectedMA,
  showRsi,
  showMacd,
  macdType,
  overlays,
  histLayers,
  horizon,
  selectedSignalId,
  showEvents = false,
  corporateActions = EMPTY_ACTIONS,
  onShowEventsChange,
  showCalendar = false,
  calendarEvents = EMPTY_CALENDAR,
  onShowCalendarChange,
  onRangeChange,
  onMAChange,
  onShowRsiChange,
  onShowMacdChange,
  onMacdTypeChange,
  onOverlaysChange,
  onHistLayersChange,
  onHorizonChange,
  onSelectSignal,
  onClearSelectedSignal,
}: TickerChartProps) {
  const priceFormat = useMemo(() => chartPriceFormat(currency, assetClass), [currency, assetClass]);
  // Read by the effects that create the price and MA series; updated before they run.
  const priceFormatRef = useRef(priceFormat);
  const formatQuote = useCallback(
    (value: number | null | undefined) => formatPrice(value, currency, assetClass),
    [currency, assetClass],
  );
  const chartContainerRef = useRef<HTMLDivElement>(null);
  const overlayLayerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const queueOverlayRenderRef = useRef<(() => void) | null>(null);
  const renderOverlayFnRef = useRef<() => void>(() => {});
  const lastFitKeyRef = useRef<string | null>(null);

  const { resolvedTheme } = useTheme();
  const isXlViewport = useSyncExternalStore(subscribeXlMedia, getXlMediaSnapshot, getXlMediaServerSnapshot);

  const [auditOpen, setAuditOpen] = useState(() => histLayers.length > 0 || selectedSignalId !== null);
  const [divergenceOptions, setDivergenceOptions] = useState<DivergenceOverlayOptions>({
    showEmerging: true,
    showHistorical: false,
    showInvalidated: false,
  });
  const [cursorReadout, setCursorReadout] = useState<CursorReadout | null>(null);
  const [hoveredSignal, setHoveredSignal] = useState<SignalHistoryEvent | null>(null);
  const [themeRefreshKey, setThemeRefreshKey] = useState(0);

  const hasDivergenceOverlay = overlays.includes('divergence');
  const hasTriangleOverlay = overlays.includes('triangle');
  const hasChartData = data.length > 0;
  const historyEvents = useMemo(
    () => (histLayers.length > 0 ? (signalHistory?.events ?? []) : []),
    [histLayers.length, signalHistory?.events],
  );
  const selectedNumericSignalId = useMemo(() => parseMarkerId(selectedSignalId), [selectedSignalId]);
  const selectedEvent = useMemo(
    () =>
      selectedNumericSignalId !== null
        ? (historyEvents.find((event) => event.id === selectedNumericSignalId) ?? null)
        : null,
    [historyEvents, selectedNumericSignalId],
  );

  const dataByDate = useMemo(() => new Map(data.map((point) => [point.date, point])), [data]);
  const chartEvents = useMemo(
    () =>
      showEvents
        ? placeChartEvents(
            corporateActions,
            data.map((point) => point.date),
          )
        : [],
    [showEvents, corporateActions, data],
  );
  const calendarChartEvents = useMemo(
    () =>
      showCalendar
        ? placeCalendarEvents(
            calendarEvents,
            data.map((point) => point.date),
          )
        : [],
    [showCalendar, calendarEvents, data],
  );
  const calendarEventsByDate = useMemo(() => {
    const byDate = new Map<string, CalendarChartEvent[]>();
    for (const event of calendarChartEvents) {
      byDate.set(event.barDate, [...(byDate.get(event.barDate) ?? []), event]);
    }
    return byDate;
  }, [calendarChartEvents]);
  const upcomingEvents = useMemo(
    () => (showCalendar ? upcomingCalendarEvents(calendarEvents, data[data.length - 1]?.date) : []),
    [showCalendar, calendarEvents, data],
  );
  const chartEventsByDate = useMemo(() => {
    const byDate = new Map<string, ChartEvent[]>();
    for (const event of chartEvents) {
      byDate.set(event.barDate, [...(byDate.get(event.barDate) ?? []), event]);
    }
    return byDate;
  }, [chartEvents]);
  const latestStateRef = useRef({
    data,
    dataByDate,
    selectedMA,
    showRsi,
    divergences,
    triangles,
    hasDivergenceOverlay,
    hasTriangleOverlay,
    divergenceOptions,
    historyEvents,
    onSelectSignal,
  });

  const seriesRef = useRef<{
    candlestick: ISeriesApi<'Candlestick'> | null;
    volume: ISeriesApi<'Histogram'> | null;
    rsi: ISeriesApi<'Line'> | null;
    rsiThresholds: ISeriesApi<'Line'>[];
    ma: Map<number, ISeriesApi<'Line'>>;
    signalMarkers: ISeriesMarkersPluginApi<Time> | null;
    signalLevels: SignalLevelsPrimitive | null;
  }>({
    candlestick: null,
    volume: null,
    rsi: null,
    rsiThresholds: [],
    ma: new Map(),
    signalMarkers: null,
    signalLevels: null,
  });

  // Declared before the effects that create series, so a new chart starts with this precision; a
  // ticker in another currency updates the series that already exist.
  useEffect(() => {
    priceFormatRef.current = priceFormat;
    const seriesStore = seriesRef.current;
    seriesStore.candlestick?.applyOptions({ priceFormat });
    seriesStore.ma.forEach((series) => series.applyOptions({ priceFormat }));
  }, [priceFormat]);

  useEffect(() => {
    latestStateRef.current = {
      data,
      dataByDate,
      selectedMA,
      showRsi,
      divergences,
      triangles,
      hasDivergenceOverlay,
      hasTriangleOverlay,
      divergenceOptions,
      historyEvents,
      onSelectSignal,
    };
  }, [
    data,
    dataByDate,
    selectedMA,
    showRsi,
    divergences,
    triangles,
    hasDivergenceOverlay,
    hasTriangleOverlay,
    divergenceOptions,
    historyEvents,
    onSelectSignal,
  ]);

  useEffect(() => {
    let raf1 = 0;
    let raf2 = 0;

    // Wait for theme class and CSS variables to settle before updating chart colors.
    raf1 = window.requestAnimationFrame(() => {
      raf2 = window.requestAnimationFrame(() => {
        setThemeRefreshKey((value) => value + 1);
      });
    });

    return () => {
      if (raf1) window.cancelAnimationFrame(raf1);
      if (raf2) window.cancelAnimationFrame(raf2);
    };
  }, [resolvedTheme]);

  // Keep one persistent Lightweight Charts instance alive across range/MA/RSI/overlay/theme toggles.
  useEffect(() => {
    const container = chartContainerRef.current;
    if (!hasChartData || !container) {
      return;
    }

    const themeColors = getChartThemeColors();
    const chart = createChart(container, {
      layout: {
        background: { type: ColorType.Solid, color: themeColors.background },
        textColor: themeColors.textColor,
      },
      grid: {
        vertLines: { color: themeColors.gridColor },
        horzLines: { color: themeColors.gridColor },
      },
      width: container.clientWidth,
      height: CHART_HEIGHT,
      crosshair: {
        mode: 1,
        vertLine: { color: themeColors.crosshair },
        horzLine: { color: themeColors.crosshair },
      },
      rightPriceScale: {
        borderColor: themeColors.borderColor,
        scaleMargins: { top: 0.05, bottom: 0.2 },
      },
      timeScale: {
        borderColor: themeColors.borderColor,
        timeVisible: true,
      },
    });

    chartRef.current = chart;
    const seriesStore = seriesRef.current;

    const candlestickSeries = chart.addSeries(CandlestickSeries, {
      priceFormat: priceFormatRef.current,
      upColor: themeColors.positive,
      downColor: themeColors.negative,
      borderDownColor: themeColors.negative,
      borderUpColor: themeColors.positive,
      wickDownColor: themeColors.negative,
      wickUpColor: themeColors.positive,
    });
    seriesStore.candlestick = candlestickSeries;
    seriesStore.signalMarkers = createSeriesMarkers(candlestickSeries, []);
    const signalLevels = new SignalLevelsPrimitive();
    candlestickSeries.attachPrimitive(signalLevels);
    seriesStore.signalLevels = signalLevels;

    const volumeSeries = chart.addSeries(HistogramSeries, {
      color: themeColors.muted,
      priceFormat: CHART_VOLUME_FORMAT,
      priceScaleId: 'volume',
    });
    chart.priceScale('volume').applyOptions({
      scaleMargins: { top: 0.8, bottom: 0 },
      borderVisible: false,
      visible: false,
    });
    seriesStore.volume = volumeSeries;

    const renderOverlay = () => {
      const overlay = overlayLayerRef.current;
      const candleSeries = seriesStore.candlestick;
      const rsiSeries = seriesStore.rsi;

      if (!overlay || !candleSeries) {
        return;
      }

      overlay.replaceChildren();
      const overlayWidth = overlay.clientWidth;
      const overlayHeight = overlay.clientHeight;
      if (overlayWidth <= 0 || overlayHeight <= 0) {
        return;
      }

      const current = latestStateRef.current;
      const colors = getChartThemeColors();

      if (current.hasDivergenceOverlay) {
        current.divergences.forEach((event) => {
          const isHistoricalEvent = isHistoricalDivergence(event, current.data);
          if (
            !isDivergenceShown(event, isHistoricalEvent, {
              showInvalidated: current.divergenceOptions.showInvalidated,
              showHistorical: current.divergenceOptions.showHistorical,
              showEmerging: current.divergenceOptions.showEmerging,
            })
          ) {
            return;
          }

          const p1Time = timestampToChartDate(event.p1.timestamp);
          const p2Time = timestampToChartDate(event.p2.timestamp);
          const x1 = chart.timeScale().timeToCoordinate(p1Time);
          const x2 = chart.timeScale().timeToCoordinate(p2Time);
          const y1 = candleSeries.priceToCoordinate(event.p1.low);
          const y2 = candleSeries.priceToCoordinate(event.p2.low);
          const style = getDivergenceStyle(event, isHistoricalEvent, colors);
          const lineStyle = event.line_style === 'dotted' ? 'dotted' : 'dashed';

          if (x1 === null || x2 === null || y1 === null || y2 === null) {
            return;
          }

          const boxGeometry = getDivergenceBox(x1, x2, y1, y2, overlayWidth, overlayHeight);
          if (!boxGeometry) {
            return;
          }

          const box = document.createElement('div');
          box.style.position = 'absolute';
          box.style.left = `${boxGeometry.left}px`;
          box.style.top = `${boxGeometry.top}px`;
          box.style.width = `${boxGeometry.width}px`;
          box.style.height = `${boxGeometry.height}px`;
          box.style.borderRadius = '4px';
          box.style.backgroundColor = withAlpha(style.boxColor, style.backgroundOpacity);
          box.style.border = `1px ${lineStyle} ${withAlpha(style.boxColor, style.borderOpacity)}`;
          overlay.appendChild(box);

          createOverlayLine(overlay, x1, y1, x2, y2, style.lineColor, lineStyle, 2);

          if (current.showRsi && rsiSeries && isFiniteNumber(event.p1.rsi_14) && isFiniteNumber(event.p2.rsi_14)) {
            const rsiY1 = rsiSeries.priceToCoordinate(event.p1.rsi_14);
            const rsiY2 = rsiSeries.priceToCoordinate(event.p2.rsi_14);
            if (rsiY1 !== null && rsiY2 !== null) {
              createOverlayLine(overlay, x1, rsiY1, x2, rsiY2, style.lineColor, lineStyle, 2);
            }
          }
        });
      }

      if (current.hasTriangleOverlay) {
        current.triangles.forEach((event) => {
          const triangleColor = getTriangleColor(event, colors);
          const opacity = getTriangleOpacity(event.confidence_level);
          const lineColor = withAlpha(triangleColor, opacity);
          const lineStyle = event.line_style === 'dashed' ? 'dashed' : 'solid';
          const lineWidth = getTriangleLineWidth(event.confidence_level);

          const upperX1 = chart.timeScale().timeToCoordinate(timestampToChartDate(event.upper_line.start_timestamp));
          const upperX2 = chart.timeScale().timeToCoordinate(timestampToChartDate(event.upper_line.end_timestamp));
          const lowerX1 = chart.timeScale().timeToCoordinate(timestampToChartDate(event.lower_line.start_timestamp));
          const lowerX2 = chart.timeScale().timeToCoordinate(timestampToChartDate(event.lower_line.end_timestamp));

          const upperY1 = candleSeries.priceToCoordinate(event.upper_line.start_price);
          const upperY2 = candleSeries.priceToCoordinate(event.upper_line.end_price);
          const lowerY1 = candleSeries.priceToCoordinate(event.lower_line.start_price);
          const lowerY2 = candleSeries.priceToCoordinate(event.lower_line.end_price);

          if (upperX1 !== null && upperX2 !== null && upperY1 !== null && upperY2 !== null) {
            createOverlayLine(overlay, upperX1, upperY1, upperX2, upperY2, lineColor, lineStyle, lineWidth);
          }

          if (lowerX1 !== null && lowerX2 !== null && lowerY1 !== null && lowerY2 !== null) {
            createOverlayLine(overlay, lowerX1, lowerY1, lowerX2, lowerY2, lineColor, lineStyle, lineWidth);
          }

          const signalX = chart.timeScale().timeToCoordinate(timestampToChartDate(event.signal_timestamp));
          const signalY = candleSeries.priceToCoordinate(getTriangleSignalPrice(event));
          if (signalX === null || signalY === null) {
            return;
          }

          const markerSize = getTriangleMarkerSize(event.confidence_level);
          const marker = document.createElement('div');
          marker.style.position = 'absolute';
          marker.style.left = `${signalX - markerSize / 2}px`;
          marker.style.top = `${signalY - markerSize / 2}px`;
          marker.style.width = `${markerSize}px`;
          marker.style.height = `${markerSize}px`;
          marker.style.borderRadius = '50%';
          marker.style.backgroundColor = withAlpha(triangleColor, 0.25);
          marker.style.border = `2px solid ${withAlpha(triangleColor, opacity)}`;
          overlay.appendChild(marker);
        });
      }
    };

    renderOverlayFnRef.current = renderOverlay;

    let overlayRenderFrame = 0;
    const queueOverlayRender = () => {
      if (overlayRenderFrame) {
        window.cancelAnimationFrame(overlayRenderFrame);
      }
      overlayRenderFrame = window.requestAnimationFrame(() => {
        overlayRenderFrame = 0;
        renderOverlayFnRef.current();
      });
    };
    queueOverlayRenderRef.current = queueOverlayRender;

    const handleCrosshairMove = (param: MouseEventParams<Time>) => {
      if (!param.point || !param.time) {
        setCursorReadout(null);
        return;
      }

      const dateKey = param.time ? timeToDateKey(param.time) : null;
      if (!dateKey) {
        setCursorReadout(null);
        setHoveredSignal(null);
        return;
      }

      const current = latestStateRef.current;
      setHoveredSignal(findEventForChartInteraction(current.historyEvents, param.hoveredObjectId, dateKey));
      const mappedPoint = current.dataByDate.get(dateKey);
      if (!mappedPoint) {
        setCursorReadout(null);
        return;
      }

      setCursorReadout(
        buildCursorReadout(
          dateKey,
          mappedPoint,
          {
            candle: seriesStore.candlestick ? param.seriesData.get(seriesStore.candlestick) : undefined,
            volume: seriesStore.volume ? param.seriesData.get(seriesStore.volume) : undefined,
            rsi: seriesStore.rsi ? param.seriesData.get(seriesStore.rsi) : undefined,
            ma: (period) => {
              const maSeries = seriesStore.ma.get(period);
              return maSeries ? param.seriesData.get(maSeries) : undefined;
            },
          },
          current.selectedMA,
        ),
      );
    };

    const handleChartClick = (param: MouseEventParams<Time>) => {
      const current = latestStateRef.current;
      if (current.historyEvents.length === 0 || !current.onSelectSignal) {
        return;
      }
      const dateKey = param.time ? timeToDateKey(param.time) : null;
      const clicked = findEventForChartInteraction(current.historyEvents, param.hoveredObjectId, dateKey);
      if (clicked) {
        current.onSelectSignal(String(clicked.id));
        setAuditOpen(true);
      }
    };

    const handleVisibleRangeChange = () => {
      queueOverlayRender();
    };

    chart.timeScale().subscribeVisibleTimeRangeChange(handleVisibleRangeChange);
    chart.timeScale().subscribeVisibleLogicalRangeChange(handleVisibleRangeChange);
    chart.subscribeCrosshairMove(handleCrosshairMove);
    chart.subscribeClick(handleChartClick);

    const handleContainerResize = () => {
      if (chartContainerRef.current) {
        chart.applyOptions({ width: chartContainerRef.current.clientWidth });
        queueOverlayRender();
      }
    };

    const resizeObserver = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(handleContainerResize) : null;
    if (resizeObserver) {
      resizeObserver.observe(container);
    }
    window.addEventListener('resize', handleContainerResize);

    const overlayElement = overlayLayerRef.current;
    return () => {
      window.removeEventListener('resize', handleContainerResize);
      resizeObserver?.disconnect();
      chart.timeScale().unsubscribeVisibleTimeRangeChange(handleVisibleRangeChange);
      chart.timeScale().unsubscribeVisibleLogicalRangeChange(handleVisibleRangeChange);
      chart.unsubscribeCrosshairMove(handleCrosshairMove);
      chart.unsubscribeClick(handleChartClick);
      if (overlayRenderFrame) {
        window.cancelAnimationFrame(overlayRenderFrame);
      }
      overlayElement?.replaceChildren();
      if (chartRef.current === chart) {
        chartRef.current = null;
      }
      if (seriesStore.signalMarkers) {
        seriesStore.signalMarkers.detach();
        seriesStore.signalMarkers = null;
      }
      if (seriesStore.candlestick && seriesStore.signalLevels) {
        seriesStore.candlestick.detachPrimitive(seriesStore.signalLevels);
        seriesStore.signalLevels = null;
      }
      seriesStore.candlestick = null;
      seriesStore.volume = null;
      seriesStore.rsi = null;
      seriesStore.rsiThresholds = [];
      seriesStore.ma.clear();
      queueOverlayRenderRef.current = null;
      lastFitKeyRef.current = null;
      chart.remove();
    };
  }, [hasChartData]);

  // Apply theme colors to the existing chart instance without recreating it.
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;

    const themeColors = getChartThemeColors();
    chart.applyOptions({
      layout: {
        background: { type: ColorType.Solid, color: themeColors.background },
        textColor: themeColors.textColor,
      },
      grid: {
        vertLines: { color: themeColors.gridColor },
        horzLines: { color: themeColors.gridColor },
      },
      crosshair: {
        vertLine: { color: themeColors.crosshair },
        horzLine: { color: themeColors.crosshair },
      },
      rightPriceScale: { borderColor: themeColors.borderColor },
      timeScale: { borderColor: themeColors.borderColor },
    });

    const seriesStore = seriesRef.current;
    seriesStore.candlestick?.applyOptions({
      upColor: themeColors.positive,
      downColor: themeColors.negative,
      borderDownColor: themeColors.negative,
      borderUpColor: themeColors.positive,
      wickDownColor: themeColors.negative,
      wickUpColor: themeColors.positive,
    });

    seriesStore.rsi?.applyOptions({ color: themeColors.rsi });
    const thresholdColors = [themeColors.positive, themeColors.muted, themeColors.negative];
    seriesStore.rsiThresholds.forEach((line, index) => {
      line.applyOptions({ color: thresholdColors[index] ?? themeColors.muted });
    });

    seriesStore.ma.forEach((maSeries, period) => {
      maSeries.applyOptions({ color: getMAColor(period, themeColors) });
    });

    queueOverlayRenderRef.current?.();
  }, [themeRefreshKey, hasChartData]);

  // Update candle & volume data on the existing series.
  useEffect(() => {
    const chart = chartRef.current;
    const seriesStore = seriesRef.current;
    if (!chart || !seriesStore.candlestick || !seriesStore.volume || !data.length) {
      return;
    }

    const themeColors = getChartThemeColors();
    const candleData = data
      .filter(
        (d) =>
          isFiniteNumber(d.price.open) &&
          isFiniteNumber(d.price.high) &&
          isFiniteNumber(d.price.low) &&
          isFiniteNumber(d.price.close),
      )
      .map((d) => ({
        time: d.date as string,
        open: d.price.open,
        high: d.price.high,
        low: d.price.low,
        close: d.price.close,
      }));

    const volumeData = data.map((d) => ({
      time: d.date as string,
      value: isFiniteNumber(d.price.volume) ? d.price.volume : 0,
      color: d.price.close >= (d.price.open ?? 0) ? themeColors.volumeUp : themeColors.volumeDown,
    }));

    seriesStore.candlestick.setData(candleData);
    seriesStore.volume.setData(volumeData);

    const fitKey = `${symbol}:${selectedRange}:${data[0]?.date ?? ''}:${data[data.length - 1]?.date ?? ''}`;
    if (lastFitKeyRef.current !== fitKey) {
      chart.timeScale().fitContent();
      lastFitKeyRef.current = fitKey;
    }

    queueOverlayRenderRef.current?.();
  }, [symbol, selectedRange, data, themeRefreshKey]);

  // Incrementally add/remove/update MA series on the existing chart.
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart || !data.length) return;

    const seriesStore = seriesRef.current;
    const themeColors = getChartThemeColors();
    const desired = new Set(selectedMA);

    for (const [period, maSeries] of seriesStore.ma.entries()) {
      if (!desired.has(period)) {
        chart.removeSeries(maSeries);
        seriesStore.ma.delete(period);
      }
    }

    selectedMA.forEach((period) => {
      let maSeries = seriesStore.ma.get(period);
      if (!maSeries) {
        maSeries = chart.addSeries(LineSeries, {
          color: getMAColor(period, themeColors),
          lineWidth: 2,
          priceScaleId: 'right',
          priceFormat: priceFormatRef.current,
        });
        seriesStore.ma.set(period, maSeries);
      }

      const maKey = `ma_${period}` as keyof (typeof data)[0]['indicators'];
      const maData = data.flatMap((d) => {
        const maValue = d.indicators[maKey];
        if (!isFiniteNumber(maValue)) {
          return [];
        }
        return [{ time: d.date as string, value: maValue }];
      });
      maSeries.setData(maData);
    });
  }, [data, selectedMA, hasChartData]);

  // Toggle RSI-14 sub-pane in-place on the existing chart (fixed height, no CLS).
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart || !data.length) return;

    const seriesStore = seriesRef.current;
    const themeColors = getChartThemeColors();

    chart.applyOptions({
      rightPriceScale: {
        scaleMargins: showRsi ? { top: 0.05, bottom: 0.4 } : { top: 0.05, bottom: 0.2 },
      },
    });
    chart.priceScale('volume').applyOptions({
      scaleMargins: { top: showRsi ? 0.88 : 0.8, bottom: 0 },
    });

    if (showRsi) {
      if (!seriesStore.rsi) {
        seriesStore.rsi = chart.addSeries(LineSeries, {
          color: themeColors.rsi,
          lineWidth: 2,
          priceScaleId: 'rsi',
          priceFormat: CHART_DECIMAL_FORMAT,
        });
        chart.priceScale('rsi').applyOptions({
          scaleMargins: { top: 0.64, bottom: 0.16 },
          borderVisible: false,
        });
      }

      const rsiData = data.flatMap((d) =>
        isFiniteNumber(d.indicators.rsi_14) ? [{ time: d.date as string, value: d.indicators.rsi_14 }] : [],
      );
      seriesStore.rsi.setData(rsiData);

      const thresholds = [
        { value: 30, color: themeColors.positive },
        { value: 50, color: themeColors.muted },
        { value: 70, color: themeColors.negative },
      ];
      if (seriesStore.rsiThresholds.length === 0) {
        seriesStore.rsiThresholds = thresholds.map((threshold) =>
          chart.addSeries(LineSeries, {
            color: threshold.color,
            lineWidth: 1,
            lineStyle: 2,
            priceScaleId: 'rsi',
            priceFormat: CHART_DECIMAL_FORMAT,
          }),
        );
      }
      seriesStore.rsiThresholds.forEach((line, index) => {
        const value = thresholds[index]?.value ?? 50;
        line.setData(data.map((d) => ({ time: d.date as string, value })));
      });
    } else {
      if (seriesStore.rsi) {
        chart.removeSeries(seriesStore.rsi);
        seriesStore.rsi = null;
      }
      if (seriesStore.rsiThresholds.length > 0) {
        seriesStore.rsiThresholds.forEach((line) => chart.removeSeries(line));
        seriesStore.rsiThresholds = [];
      }
    }

    queueOverlayRenderRef.current?.();
  }, [data, showRsi, hasChartData]);

  // Re-render overlays when detector toggles or signal data change.
  useEffect(() => {
    queueOverlayRenderRef.current?.();
  }, [divergences, triangles, hasDivergenceOverlay, hasTriangleOverlay, divergenceOptions, showRsi, hasChartData]);

  // Sync historical signal markers and chart events via Lightweight Charts v5 createSeriesMarkers. One
  // plugin holds both so markers on the same bar stack instead of overlapping.
  useEffect(() => {
    const markersPlugin = seriesRef.current.signalMarkers;
    if (!markersPlugin) return;
    if (historyEvents.length === 0 && chartEvents.length === 0 && calendarChartEvents.length === 0) {
      markersPlugin.setMarkers([]);
      return;
    }
    const themeColors = getChartThemeColors();
    markersPlugin.setMarkers(
      mergeMarkers(
        buildSignalMarkers(historyEvents, horizon, themeColors, selectedNumericSignalId),
        buildEventMarkers(chartEvents, themeColors),
        buildCalendarMarkers(calendarChartEvents, themeColors),
      ),
    );
  }, [
    historyEvents,
    chartEvents,
    calendarChartEvents,
    horizon,
    selectedNumericSignalId,
    themeRefreshKey,
    hasChartData,
  ]);

  // Sync pinned signal price levels (entry, invalidation, target) via canvas primitive.
  useEffect(() => {
    const levelsPrimitive = seriesRef.current.signalLevels;
    if (!levelsPrimitive) return;
    if (!selectedEvent) {
      levelsPrimitive.setVisual(null);
      return;
    }
    const themeColors = getChartThemeColors();
    levelsPrimitive.setVisual({
      entryPrice: selectedEvent.entry_price,
      invalidationLevel: selectedEvent.invalidation_level,
      targetLevel: selectedEvent.target_level,
      entryColor: themeColors.textColor,
      invalidationColor: themeColors.signalPending,
      targetColor: themeColors.positive,
    });
  }, [selectedEvent, themeRefreshKey, hasChartData]);

  const showInitialSkeleton = isLoading && !hasChartData;
  const showUpdatingBar = isLoading && hasChartData;

  if (showInitialSkeleton) {
    return (
      <Card className="gap-4 px-5 py-5" aria-busy="true">
        <Skeleton className="h-8 w-full" />
        <Skeleton className="h-[540px] w-full rounded-lg" />
      </Card>
    );
  }

  if (error) {
    return <ErrorNotice title="Failed to load chart data" message={error} />;
  }

  if (!hasChartData) {
    return <Card className="px-5 py-10 text-center text-muted-foreground">No chart data for {symbol} yet.</Card>;
  }

  const auditPanelProps = {
    symbol,
    homeIndex,
    detectors,
    histLayers,
    horizon,
    selectedSignalId,
    history: signalHistory,
    historyLoading: signalHistoryLoading,
    historyError: signalHistoryError,
    selectedEvent,
    similarSignals,
    similarLoading: similarSignalsLoading,
    onHistLayersChange,
    onHorizonChange,
    onSelectSignal,
    onClearSelectedSignal,
  };

  const hoveredOutcome = hoveredSignal ? getOutcomeAtHorizon(hoveredSignal, horizon) : null;

  return (
    <div className="flex items-stretch gap-4">
      <Card className="min-w-0 flex-1 gap-3 px-4 py-4 md:px-5">
        <ChartToolbar
          detectors={detectors}
          selectedRange={selectedRange}
          selectedMA={selectedMA}
          showRsi={showRsi}
          showMacd={showMacd}
          macdType={macdType}
          overlays={overlays}
          showEvents={showEvents}
          showCalendar={showCalendar}
          histLayers={histLayers}
          auditOpen={auditOpen}
          divergenceOptions={divergenceOptions}
          onRangeChange={onRangeChange}
          onMAChange={onMAChange}
          onShowRsiChange={onShowRsiChange}
          onShowMacdChange={onShowMacdChange}
          onMacdTypeChange={onMacdTypeChange}
          onOverlaysChange={onOverlaysChange}
          onShowEventsChange={onShowEventsChange}
          onShowCalendarChange={onShowCalendarChange}
          onDivergenceOptionsChange={setDivergenceOptions}
          onAuditOpenChange={setAuditOpen}
        />

        {/* Fixed-height HUD bar so hover readout never shifts layout */}
        <div
          data-testid="chart-hud"
          className="flex h-10 items-center overflow-hidden whitespace-nowrap rounded-lg border bg-muted/30 px-3 text-xs tabular-nums"
        >
          {cursorReadout ? (
            <div className="flex min-w-0 items-center gap-3 truncate text-muted-foreground">
              <span className="font-semibold text-foreground">{formatDateLabel(cursorReadout.date)}</span>
              <span>O {formatQuote(cursorReadout.open)}</span>
              <span>H {formatQuote(cursorReadout.high)}</span>
              <span>L {formatQuote(cursorReadout.low)}</span>
              <span
                className={
                  (cursorReadout.close ?? 0) >= (cursorReadout.open ?? 0)
                    ? 'font-medium text-positive'
                    : 'font-medium text-negative'
                }
              >
                C {formatQuote(cursorReadout.close)}
              </span>
              {cursorReadout.volume !== null ? <span>Vol {formatInteger(cursorReadout.volume)}</span> : null}
              {cursorReadout.rsi !== null ? (
                <span style={{ color: 'var(--chart-rsi)' }}>RSI {formatDecimal(cursorReadout.rsi)}</span>
              ) : null}
              {cursorReadout.maValues.map((maValue) => (
                <span key={maValue.period} style={{ color: `var(--ma-${maValue.period})` }}>
                  MA{maValue.period} {maValue.value !== null ? formatQuote(maValue.value) : '-'}
                </span>
              ))}
              {(chartEventsByDate.get(cursorReadout.date) ?? []).map((event) => (
                <span
                  key={`${event.action.action_type}-${event.action.ex_date}`}
                  data-testid="hud-event-pill"
                  className="ml-1 inline-flex items-center rounded border border-border bg-background px-1.5 py-0.5 text-[11px] font-medium text-foreground"
                >
                  {describeChartEvent(event.action, currency)}
                  {event.action.ex_date !== event.barDate ? ` (ex-date ${formatDateLabel(event.action.ex_date)})` : ''}
                </span>
              ))}
              {(calendarEventsByDate.get(cursorReadout.date) ?? []).map(({ barDate, event }) => (
                <span
                  key={`${event.kind}-${event.event_date}`}
                  data-testid="hud-calendar-pill"
                  className="ml-1 inline-flex items-center rounded border border-border bg-background px-1.5 py-0.5 text-[11px] font-medium text-foreground"
                >
                  {describeCalendarEvent(event)}
                  {event.event_date !== barDate ? ` (on ${formatDateLabel(event.event_date)})` : ''}
                </span>
              ))}
              {hoveredSignal ? (
                <span
                  data-testid="hud-signal-pill"
                  className="ml-1 inline-flex items-center gap-1 rounded border border-border bg-background px-1.5 py-0.5 text-[11px] font-medium text-foreground"
                >
                  <span>{hoveredSignal.detector_id}</span>
                  <span>·</span>
                  <span>{hoveredOutcome ? getStatusLabel(hoveredOutcome.status) : 'Pending'}</span>
                  {hoveredOutcome ? (
                    <span>
                      +{horizon}d {formatSignedPct(hoveredOutcome.net_return_pct, 1)} (raw{' '}
                      {formatSignedPct(hoveredOutcome.raw_return_pct, 1)})
                    </span>
                  ) : null}
                </span>
              ) : null}
            </div>
          ) : (
            <span className="truncate text-muted-foreground">
              {showRsi
                ? 'Hover the chart to inspect OHLC, volume, RSI 14 and moving averages.'
                : 'Hover the chart to inspect OHLC, volume and moving averages.'}
            </span>
          )}
        </div>

        <div className="relative h-[540px] w-full overflow-hidden">
          {showUpdatingBar ? (
            <div
              role="progressbar"
              aria-label="Updating chart data"
              className="pointer-events-none absolute inset-x-0 top-0 z-30 h-0.5 overflow-hidden bg-primary/20"
            >
              <div className="h-full w-1/3 animate-pulse rounded-full bg-primary" />
            </div>
          ) : null}
          <div ref={chartContainerRef} className="h-[540px] w-full" />
          <div ref={overlayLayerRef} className="pointer-events-none absolute inset-0 z-10 overflow-hidden" />
        </div>

        {/* Fixed single-line legend strip to prevent vertical CLS when toggling overlays */}
        <ul
          tabIndex={0}
          className="flex h-6 items-center gap-x-4 overflow-x-auto whitespace-nowrap text-xs text-muted-foreground"
          aria-label="Chart legend"
        >
          <LegendItem color="var(--positive)" label="Up candle" swatch="block" />
          <LegendItem color="var(--negative)" label="Down candle" swatch="block" />
          {showRsi ? <LegendItem color="var(--chart-rsi)" label="RSI 14" /> : null}
          {hasDivergenceOverlay ? (
            <>
              <LegendItem color="var(--signal-confirmed)" label="Confirmed divergence" lineStyle="dashed" />
              <LegendItem color="var(--signal-aggressive)" label="Aggressive divergence" lineStyle="dotted" />
              <LegendItem color="var(--signal-pending)" label="Emerging divergence" lineStyle="dotted" />
            </>
          ) : null}
          {hasTriangleOverlay ? (
            <>
              <LegendItem color="var(--signal-pending)" label="Potential triangle" lineStyle="dashed" />
              <LegendItem color="var(--positive)" label="Bullish breakout" />
              <LegendItem color="var(--negative)" label="Bearish breakout" />
            </>
          ) : null}
          {showEvents ? (
            <>
              <LegendItem color="var(--chart-1)" label="D Ex-dividend" swatch="dot" />
              <LegendItem color="var(--signal-aggressive)" label="S Split" swatch="block" />
            </>
          ) : null}
          {showCalendar ? (
            <>
              <LegendItem color="var(--chart-2)" label="E Earnings" swatch="dot" />
              <LegendItem
                color="var(--subtle-foreground)"
                label={(['fomc', 'boj', 'bi_rdg'] as const)
                  .map(
                    (kind) => `${CALENDAR_KIND_LETTERS[kind]} ${CALENDAR_KIND_LABELS[kind].replace(' decision', '')}`,
                  )
                  .join(' · ')}
                swatch="block"
              />
            </>
          ) : null}
          {histLayers.length > 0 ? (
            <>
              <LegendItem color="var(--positive)" label="Signal hit" swatch="block" />
              <LegendItem color="var(--negative)" label="Signal miss" swatch="block" />
              <LegendItem color="var(--signal-pending)" label="Invalidated" swatch="block" />
            </>
          ) : null}
        </ul>

        {showCalendar ? (
          <div className="space-y-1 text-[11px] leading-snug text-muted-foreground" data-testid="calendar-credit">
            {upcomingEvents.length > 0 ? (
              <p data-testid="calendar-upcoming">
                Next:{' '}
                {upcomingEvents
                  .map(
                    (event) =>
                      `${event.kind === 'earnings' ? describeCalendarEvent(event) : CALENDAR_KIND_LABELS[event.kind]} ${formatDateLabel(event.event_date)}`,
                  )
                  .join(' · ')}
              </p>
            ) : null}
            <p>
              Event dates, display only: earnings from Yahoo Finance (personal use only); FOMC from the{' '}
              <a
                href="https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
                target="_blank"
                rel="noreferrer"
                className="underline underline-offset-2 hover:text-foreground"
              >
                Federal Reserve
              </a>
              ; BoJ meetings: Source:{' '}
              <a
                href="https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm"
                target="_blank"
                rel="noreferrer"
                className="underline underline-offset-2 hover:text-foreground"
              >
                Bank of Japan
              </a>
              ; BI board meetings from Bank Indonesia&apos;s yearly schedule. Coverage is what each source lists.
            </p>
          </div>
        ) : null}
      </Card>

      {auditOpen && isXlViewport ? (
        <Card
          className="w-80 shrink-0 p-4 animate-in fade-in-0 slide-in-from-right-2 duration-200 ease-out"
          data-testid="signal-audit-dock"
        >
          <SignalAuditPanel {...auditPanelProps} onClose={() => setAuditOpen(false)} />
        </Card>
      ) : null}

      {!isXlViewport ? (
        <Sheet open={auditOpen} onOpenChange={setAuditOpen}>
          <SheetContent side="right" className="w-80 p-5 sm:max-w-sm">
            <SheetHeader className="sr-only">
              <SheetTitle>Signal Audit</SheetTitle>
            </SheetHeader>
            <SignalAuditPanel {...auditPanelProps} />
          </SheetContent>
        </Sheet>
      ) : null}
    </div>
  );
}

function LegendItem({
  color,
  label,
  lineStyle = 'solid',
  swatch = 'line',
}: {
  color: string;
  label: string;
  lineStyle?: 'solid' | 'dashed' | 'dotted';
  swatch?: 'line' | 'block' | 'dot';
}) {
  return (
    <li className="flex shrink-0 items-center gap-1.5">
      {swatch === 'dot' ? (
        <span aria-hidden="true" className="size-2 rounded-full" style={{ backgroundColor: color }} />
      ) : swatch === 'block' ? (
        <span aria-hidden="true" className="h-3 w-1.5 rounded-[2px]" style={{ backgroundColor: color }} />
      ) : (
        <span aria-hidden="true" className="w-4" style={{ borderTop: `2px ${lineStyle} ${color}` }} />
      )}
      <span>{label}</span>
    </li>
  );
}
