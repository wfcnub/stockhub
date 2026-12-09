'use client';

import { useEffect, useRef, useState } from 'react';
import {
  createChart,
  ColorType,
  IChartApi,
  ISeriesApi,
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
} from 'lightweight-charts';
import type { MouseEventParams, Time } from 'lightweight-charts';
import { useTheme } from 'next-themes';
import type { ChartDataPoint, TimeRangeValue, DivergenceEvent, TriangleEvent } from '@/types';
import { TIME_RANGES, MA_PERIOD_OPTIONS } from '@/types';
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
import { Card } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import {
  CHART_DECIMAL_FORMAT,
  CHART_PRICE_FORMAT,
  CHART_VOLUME_FORMAT,
  formatDecimal,
  formatInteger,
  formatPrice,
} from '@/lib/format';
import type { ChartViewMode } from '@/lib/urlParams';

export type { ChartViewMode };

interface TickerChartProps {
  symbol: string;
  data: ChartDataPoint[];
  divergences: DivergenceEvent[];
  triangles: TriangleEvent[];
  isLoading: boolean;
  error: string | null;
  initialViewMode?: ChartViewMode;
  selectedRange: TimeRangeValue;
  selectedMA: number[];
  onRangeChange: (range: TimeRangeValue) => void;
  onMAChange: (periods: number[]) => void;
}

export function TickerChart({
  symbol,
  data,
  divergences,
  triangles,
  isLoading,
  error,
  initialViewMode = 'default',
  selectedRange,
  selectedMA,
  onRangeChange,
  onMAChange,
}: TickerChartProps) {
  const chartContainerRef = useRef<HTMLDivElement>(null);
  const divergenceOverlayRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const queueOverlayRenderRef = useRef<(() => void) | null>(null);
  const showInvalidatedAggressiveRef = useRef(false);
  const showHistoricalDivergencesRef = useRef(false);
  const showEmergingRef = useRef(true);
  const { resolvedTheme } = useTheme();
  const [viewMode, setViewMode] = useState<ChartViewMode>(initialViewMode);
  const [showInvalidatedAggressive, setShowInvalidatedAggressive] = useState(false);
  const [showHistoricalDivergences, setShowHistoricalDivergences] = useState(false);
  const [showEmerging, setShowEmerging] = useState(true);
  const [cursorReadout, setCursorReadout] = useState<CursorReadout | null>(null);
  const [themeRefreshKey, setThemeRefreshKey] = useState(0);
  const isBullishView = viewMode === 'bullish_divergence';
  const isTriangleView = viewMode === 'triangle_patterns';
  const seriesRef = useRef<{
    candlestick: ISeriesApi<'Candlestick'> | null;
    volume: ISeriesApi<'Histogram'> | null;
    rsi: ISeriesApi<'Line'> | null;
    rsiThresholds: ISeriesApi<'Line'>[];
    ma: Map<number, ISeriesApi<'Line'>>;
  }>({
    candlestick: null,
    volume: null,
    rsi: null,
    rsiThresholds: [],
    ma: new Map(),
  });

  useEffect(() => {
    let raf1 = 0;
    let raf2 = 0;

    // Wait for the theme class and CSS variables to settle before rebuilding chart colors.
    raf1 = window.requestAnimationFrame(() => {
      raf2 = window.requestAnimationFrame(() => {
        setThemeRefreshKey((value) => value + 1);
      });
    });

    return () => {
      if (raf1) {
        window.cancelAnimationFrame(raf1);
      }
      if (raf2) {
        window.cancelAnimationFrame(raf2);
      }
    };
  }, [resolvedTheme]);

  useEffect(() => {
    if (!chartContainerRef.current || !data.length) return;

    setCursorReadout(null);
    const overlayElement = divergenceOverlayRef.current;
    const seriesStore = seriesRef.current;
    const themeColors = getChartThemeColors();
    const chartHeight = isBullishView ? 620 : 500;
    const dataByDate = new Map(data.map((point) => [point.date, point]));

    const createOverlayLine = (
      overlay: HTMLDivElement,
      x1: number,
      y1: number,
      x2: number,
      y2: number,
      lineColor: string,
      lineStyle: 'solid' | 'dashed' | 'dotted',
      lineWidth = 2,
    ) => {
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
    };

    // Create chart
    const chart = createChart(chartContainerRef.current, {
      layout: {
        background: { type: ColorType.Solid, color: themeColors.background },
        textColor: themeColors.textColor,
      },
      grid: {
        vertLines: { color: themeColors.gridColor },
        horzLines: { color: themeColors.gridColor },
      },
      width: chartContainerRef.current.clientWidth,
      height: chartHeight,
      crosshair: {
        mode: 1,
        vertLine: { color: themeColors.crosshair },
        horzLine: { color: themeColors.crosshair },
      },
      rightPriceScale: {
        borderColor: themeColors.borderColor,
        scaleMargins: isBullishView
          ? {
              top: 0.05,
              bottom: 0.42,
            }
          : {
              top: 0.05,
              bottom: 0.2,
            },
      },
      timeScale: {
        borderColor: themeColors.borderColor,
        timeVisible: true,
      },
    });

    chartRef.current = chart;

    // Add candlestick series
    const candlestickSeries = chart.addSeries(CandlestickSeries, {
      priceFormat: CHART_PRICE_FORMAT,
      upColor: themeColors.positive,
      downColor: themeColors.negative,
      borderDownColor: themeColors.negative,
      borderUpColor: themeColors.positive,
      wickDownColor: themeColors.negative,
      wickUpColor: themeColors.positive,
    });

    seriesStore.candlestick = candlestickSeries;

    // Add volume series
    const volumeSeries = chart.addSeries(HistogramSeries, {
      color: themeColors.muted,
      priceFormat: CHART_VOLUME_FORMAT,
      priceScaleId: 'volume',
    });

    chart.priceScale('volume').applyOptions({
      scaleMargins: {
        top: isBullishView ? 0.88 : 0.8,
        bottom: 0,
      },
      borderVisible: false,
      visible: false,
    });

    seriesStore.volume = volumeSeries;

    if (isBullishView) {
      const rsiSeries = chart.addSeries(LineSeries, {
        color: themeColors.rsi,
        lineWidth: 2,
        priceScaleId: 'rsi',
        priceFormat: CHART_DECIMAL_FORMAT,
      });

      chart.priceScale('rsi').applyOptions({
        scaleMargins: {
          top: 0.64,
          bottom: 0.18,
        },
        borderVisible: false,
      });

      const rsiData = data.flatMap((d) => {
        if (!isFiniteNumber(d.indicators.rsi_14)) {
          return [];
        }

        return [
          {
            time: d.date as string,
            value: d.indicators.rsi_14,
          },
        ];
      });

      rsiSeries.setData(rsiData);
      seriesStore.rsi = rsiSeries;

      const thresholdDefinitions = [
        { value: 30, color: themeColors.positive },
        { value: 50, color: themeColors.muted },
        { value: 70, color: themeColors.negative },
      ];

      const thresholdSeries = thresholdDefinitions.map((threshold) => {
        const thresholdLine = chart.addSeries(LineSeries, {
          color: threshold.color,
          lineWidth: 1,
          lineStyle: 2,
          priceScaleId: 'rsi',
          priceFormat: CHART_DECIMAL_FORMAT,
        });

        thresholdLine.setData(
          data.map((d) => ({
            time: d.date as string,
            value: threshold.value,
          })),
        );

        return thresholdLine;
      });

      seriesStore.rsiThresholds = thresholdSeries;
    } else {
      seriesStore.rsi = null;
      seriesStore.rsiThresholds = [];
    }

    // Add MA lines
    seriesStore.ma.clear();
    selectedMA.forEach((period) => {
      const maSeries = chart.addSeries(LineSeries, {
        color: getMAColor(period, themeColors),
        lineWidth: 2,
        priceScaleId: 'right',
        priceFormat: CHART_PRICE_FORMAT,
      });
      seriesStore.ma.set(period, maSeries);
    });

    // Transform data for chart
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

    candlestickSeries.setData(candleData);
    volumeSeries.setData(volumeData);

    // Add MA data
    selectedMA.forEach((period) => {
      const maKey = `ma_${period}` as keyof (typeof data)[0]['indicators'];
      const maSeries = seriesStore.ma.get(period);
      if (maSeries) {
        const maData = data.flatMap((d) => {
          const maValue = d.indicators[maKey];
          if (!isFiniteNumber(maValue)) {
            return [];
          }

          return [
            {
              time: d.date as string,
              value: maValue,
            },
          ];
        });
        maSeries.setData(maData);
      }
    });

    const renderDivergenceOverlay = () => {
      const overlay = overlayElement;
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

      divergences.forEach((event) => {
        const isHistoricalEvent = isHistoricalDivergence(event, data);

        if (
          !isDivergenceShown(event, isHistoricalEvent, {
            showInvalidated: showInvalidatedAggressiveRef.current,
            showHistorical: showHistoricalDivergencesRef.current,
            showEmerging: showEmergingRef.current,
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
        const style = getDivergenceStyle(event, isHistoricalEvent, themeColors);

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

        if (isBullishView && rsiSeries && isFiniteNumber(event.p1.rsi_14) && isFiniteNumber(event.p2.rsi_14)) {
          const rsiY1 = rsiSeries.priceToCoordinate(event.p1.rsi_14);
          const rsiY2 = rsiSeries.priceToCoordinate(event.p2.rsi_14);

          if (rsiY1 !== null && rsiY2 !== null) {
            createOverlayLine(overlay, x1, rsiY1, x2, rsiY2, style.lineColor, lineStyle, 2);
          }
        }
      });
    };

    const renderTriangleOverlay = () => {
      const overlay = overlayElement;
      const candleSeries = seriesStore.candlestick;

      if (!overlay || !candleSeries) {
        return;
      }

      overlay.replaceChildren();
      const overlayWidth = overlay.clientWidth;
      const overlayHeight = overlay.clientHeight;

      if (overlayWidth <= 0 || overlayHeight <= 0) {
        return;
      }

      triangles.forEach((event) => {
        const triangleColor = getTriangleColor(event, themeColors);
        const opacity = getTriangleOpacity(event.confidence_level);
        const lineColor = withAlpha(triangleColor, opacity);
        const lineStyle = event.line_style === 'dashed' ? 'dashed' : 'solid';
        const lineWidth = getTriangleLineWidth(event.confidence_level);

        const upperStartTime = timestampToChartDate(event.upper_line.start_timestamp);
        const upperEndTime = timestampToChartDate(event.upper_line.end_timestamp);
        const lowerStartTime = timestampToChartDate(event.lower_line.start_timestamp);
        const lowerEndTime = timestampToChartDate(event.lower_line.end_timestamp);

        const upperX1 = chart.timeScale().timeToCoordinate(upperStartTime);
        const upperX2 = chart.timeScale().timeToCoordinate(upperEndTime);
        const lowerX1 = chart.timeScale().timeToCoordinate(lowerStartTime);
        const lowerX2 = chart.timeScale().timeToCoordinate(lowerEndTime);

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

        const signalTime = timestampToChartDate(event.signal_timestamp);
        const signalX = chart.timeScale().timeToCoordinate(signalTime);
        const signalPrice = getTriangleSignalPrice(event);
        const signalY = candleSeries.priceToCoordinate(signalPrice);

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
    };

    const renderOverlay = () => {
      if (isTriangleView) {
        renderTriangleOverlay();
        return;
      }
      if (isBullishView) {
        renderDivergenceOverlay();
        return;
      }

      if (overlayElement) {
        overlayElement.replaceChildren();
      }
    };

    const handleCrosshairMove = (param: MouseEventParams<Time>) => {
      if (!param.point || !param.time) {
        setCursorReadout(null);
        return;
      }

      const dateKey = timeToDateKey(param.time);
      if (!dateKey) {
        setCursorReadout(null);
        return;
      }

      const mappedPoint = dataByDate.get(dateKey);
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
          selectedMA,
        ),
      );
    };

    let overlayRenderFrame = 0;
    const queueOverlayRender = () => {
      if (overlayRenderFrame) {
        window.cancelAnimationFrame(overlayRenderFrame);
      }

      overlayRenderFrame = window.requestAnimationFrame(() => {
        overlayRenderFrame = 0;
        renderOverlay();
      });
    };

    // Store in ref so it can be accessed from other effects
    queueOverlayRenderRef.current = queueOverlayRender;

    const handleVisibleRangeChange = () => {
      queueOverlayRender();
    };

    chart.timeScale().fitContent();
    queueOverlayRender();
    // Schedule another pass for the initial paint after layout settles.
    window.requestAnimationFrame(() => {
      queueOverlayRender();
    });

    chart.timeScale().subscribeVisibleTimeRangeChange(handleVisibleRangeChange);
    chart.timeScale().subscribeVisibleLogicalRangeChange(handleVisibleRangeChange);
    chart.subscribeCrosshairMove(handleCrosshairMove);

    // Keep chart width and divergence overlay in sync with container changes.
    const handleContainerResize = () => {
      if (chartContainerRef.current) {
        chart.applyOptions({ width: chartContainerRef.current.clientWidth });
        queueOverlayRender();
      }
    };

    const resizeObserver = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(handleContainerResize) : null;
    if (chartContainerRef.current && resizeObserver) {
      resizeObserver.observe(chartContainerRef.current);
    }

    window.addEventListener('resize', handleContainerResize);

    return () => {
      window.removeEventListener('resize', handleContainerResize);
      if (resizeObserver) {
        resizeObserver.disconnect();
      }
      chart.timeScale().unsubscribeVisibleTimeRangeChange(handleVisibleRangeChange);
      chart.timeScale().unsubscribeVisibleLogicalRangeChange(handleVisibleRangeChange);
      chart.unsubscribeCrosshairMove(handleCrosshairMove);
      if (overlayRenderFrame) {
        window.cancelAnimationFrame(overlayRenderFrame);
      }
      if (overlayElement) {
        overlayElement.replaceChildren();
      }
      if (chartRef.current === chart) {
        chartRef.current = null;
      }
      seriesStore.candlestick = null;
      seriesStore.volume = null;
      seriesStore.rsi = null;
      seriesStore.rsiThresholds = [];
      seriesStore.ma.clear();
      setCursorReadout(null);
      chart.remove();
    };
  }, [data, selectedMA, themeRefreshKey, divergences, triangles, isBullishView, isTriangleView]);

  // Separate effect to update overlay visibility when divergence toggles change
  // without recreating the chart (preserves zoom/pan state)
  useEffect(() => {
    // Update refs so renderOverlay can see current state values
    showInvalidatedAggressiveRef.current = showInvalidatedAggressive;
    showHistoricalDivergencesRef.current = showHistoricalDivergences;
    showEmergingRef.current = showEmerging;

    // Trigger overlay re-render
    if (queueOverlayRenderRef.current) {
      queueOverlayRenderRef.current();
    }
  }, [showInvalidatedAggressive, showHistoricalDivergences, showEmerging]);

  const chipClass = 'h-8 px-3 text-xs font-semibold';

  if (isLoading) {
    return (
      <Card className="gap-4 px-5 py-5" aria-busy="true">
        <Skeleton className="h-6 w-48" />
        <Skeleton className="h-[460px] w-full rounded-lg" />
      </Card>
    );
  }

  if (error) {
    return <ErrorNotice title="Failed to load chart data" message={error} />;
  }

  if (!data.length) {
    return <Card className="px-5 py-10 text-center text-muted-foreground">No chart data for {symbol} yet.</Card>;
  }

  return (
    <Card className="gap-4 px-4 py-5 md:px-5">
      <div className="flex flex-col gap-3 xl:flex-row xl:items-start xl:justify-between">
        <h3 className="text-lg font-bold">
          {isTriangleView ? 'Triangle patterns' : isBullishView ? 'Price and RSI divergences' : 'Price'}
        </h3>

        <div className="flex flex-col gap-2 xl:items-end">
          <div className="flex flex-wrap gap-2">
            <ToggleGroup
              type="single"
              spacing={1}
              value={viewMode}
              onValueChange={(value) => value && setViewMode(value as ChartViewMode)}
              aria-label="Chart view"
            >
              <ToggleGroupItem value="default" className={chipClass}>
                Price
              </ToggleGroupItem>
              <ToggleGroupItem value="bullish_divergence" className={chipClass}>
                Bullish divergence
              </ToggleGroupItem>
              <ToggleGroupItem value="triangle_patterns" className={chipClass}>
                Triangle patterns
              </ToggleGroupItem>
            </ToggleGroup>

            <ToggleGroup
              type="single"
              spacing={1}
              value={selectedRange}
              onValueChange={(value) => value && onRangeChange(value as TimeRangeValue)}
              aria-label="Time range"
            >
              {TIME_RANGES.map((range) => (
                <ToggleGroupItem key={range.value} value={range.value} className={chipClass}>
                  {range.label}
                </ToggleGroupItem>
              ))}
            </ToggleGroup>
          </div>

          <ToggleGroup
            type="multiple"
            spacing={1}
            value={selectedMA.map(String)}
            onValueChange={(values) =>
              onMAChange(MA_PERIOD_OPTIONS.map((ma) => ma.value).filter((period) => values.includes(String(period))))
            }
            aria-label="Moving averages"
            className="flex-wrap"
          >
            {MA_PERIOD_OPTIONS.map((ma) => (
              <ToggleGroupItem key={ma.value} value={String(ma.value)} className={`${chipClass} gap-1.5`}>
                <span
                  aria-hidden="true"
                  className="size-2 rounded-full"
                  style={{ backgroundColor: `var(--ma-${ma.value})` }}
                />
                {ma.label}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>

          {isBullishView ? (
            <ToggleGroup
              type="multiple"
              spacing={1}
              value={[
                ...(showInvalidatedAggressive ? ['invalidated'] : []),
                ...(showHistoricalDivergences ? ['historical'] : []),
                ...(showEmerging ? ['emerging'] : []),
              ]}
              onValueChange={(values) => {
                setShowInvalidatedAggressive(values.includes('invalidated'));
                setShowHistoricalDivergences(values.includes('historical'));
                setShowEmerging(values.includes('emerging'));
              }}
              aria-label="Divergence overlays"
              className="flex-wrap"
            >
              <ToggleGroupItem value="invalidated" className={chipClass}>
                Invalidated
              </ToggleGroupItem>
              <ToggleGroupItem value="historical" className={chipClass}>
                Historical
              </ToggleGroupItem>
              <ToggleGroupItem value="emerging" className={chipClass}>
                Emerging
              </ToggleGroupItem>
            </ToggleGroup>
          ) : null}
        </div>
      </div>

      <div className="relative w-full">
        <div ref={chartContainerRef} className="w-full" />
        <div className="pointer-events-none absolute top-2 left-2 z-20 max-w-[calc(100%-5rem)] rounded-lg border bg-popover/90 px-3 py-2 text-xs shadow-sm backdrop-blur-sm">
          {cursorReadout ? (
            <div className="space-y-0.5 text-muted-foreground tabular-nums">
              <div className="font-semibold text-foreground">{formatDateLabel(cursorReadout.date)}</div>
              <div>
                O {formatPrice(cursorReadout.open)} · H {formatPrice(cursorReadout.high)}
              </div>
              <div>
                L {formatPrice(cursorReadout.low)} ·{' '}
                <span
                  className={
                    (cursorReadout.close ?? 0) >= (cursorReadout.open ?? 0) ? 'text-positive' : 'text-negative'
                  }
                >
                  C {formatPrice(cursorReadout.close)}
                </span>
              </div>
              {cursorReadout.rsi !== null && (
                <div style={{ color: 'var(--chart-rsi)' }}>RSI 14: {formatDecimal(cursorReadout.rsi)}</div>
              )}
              {cursorReadout.volume !== null && <div>Vol: {formatInteger(cursorReadout.volume)}</div>}
              {!!cursorReadout.maValues.length && (
                <div className="flex flex-wrap gap-x-2">
                  {cursorReadout.maValues.map((maValue) => (
                    <span key={maValue.period} style={{ color: `var(--ma-${maValue.period})` }}>
                      MA {maValue.period}: {maValue.value !== null ? formatPrice(maValue.value) : '-'}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <div className="text-muted-foreground">
              {isBullishView ? 'Hover the chart to read price and RSI' : 'Hover the chart to read price and volume'}
            </div>
          )}
        </div>
        <div ref={divergenceOverlayRef} className="pointer-events-none absolute inset-0 z-10 overflow-hidden" />
      </div>

      <ul className="flex flex-wrap gap-x-5 gap-y-2 text-xs text-muted-foreground" aria-label="Chart legend">
        <LegendItem color="var(--positive)" label="Up candle" swatch="block" />
        <LegendItem color="var(--negative)" label="Down candle" swatch="block" />
        {isTriangleView ? (
          <>
            <LegendItem color="var(--signal-pending)" label="Potential triangle" lineStyle="dashed" />
            <LegendItem color="var(--positive)" label="Bullish breakout" />
            <LegendItem color="var(--negative)" label="Bearish breakout" />
            <li>Thicker lines and larger markers: high confidence</li>
          </>
        ) : isBullishView ? (
          <>
            <LegendItem color="var(--signal-confirmed)" label="Confirmed divergence" lineStyle="dashed" />
            <LegendItem color="var(--signal-aggressive)" label="Aggressive divergence" lineStyle="dotted" />
            <LegendItem color="var(--signal-pending)" label="Emerging divergence" lineStyle="dotted" />
            <LegendItem color="var(--chart-rsi)" label="RSI 14" />
            <li>Oversold zones use stronger shading</li>
            {showInvalidatedAggressive ? <li>Invalidated aggressive lines are faded</li> : null}
            {showHistoricalDivergences ? (
              <LegendItem color="var(--subtle-foreground)" label="Historical (60+ bars old)" lineStyle="dotted" />
            ) : null}
          </>
        ) : null}
      </ul>
    </Card>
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
  swatch?: 'line' | 'block';
}) {
  return (
    <li className="flex items-center gap-2">
      {swatch === 'block' ? (
        <span aria-hidden="true" className="h-3 w-1.5 rounded-[2px]" style={{ backgroundColor: color }} />
      ) : (
        <span aria-hidden="true" className="w-4" style={{ borderTop: `2px ${lineStyle} ${color}` }} />
      )}
      <span>{label}</span>
    </li>
  );
}
