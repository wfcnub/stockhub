import type { Time } from 'lightweight-charts';
import type { ChartDataPoint } from '@/types';
import { isFiniteNumber } from '@/lib/chartOverlays';

/** Helpers that turn Lightweight Charts crosshair data into the cursor readout above the chart. */

export interface CursorReadout {
  date: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  volume: number | null;
  rsi: number | null;
  maValues: Array<{ period: number; value: number | null }>;
}

export function isBusinessDayLike(value: unknown): value is { year: number; month: number; day: number } {
  if (!value || typeof value !== 'object') {
    return false;
  }

  const candidate = value as { year?: unknown; month?: unknown; day?: unknown };
  return isFiniteNumber(candidate.year) && isFiniteNumber(candidate.month) && isFiniteNumber(candidate.day);
}

export function timeToDateKey(value: Time): string {
  if (typeof value === 'string') {
    return value;
  }

  if (typeof value === 'number') {
    return new Date(value * 1000).toISOString().slice(0, 10);
  }

  if (isBusinessDayLike(value)) {
    const month = String(value.month).padStart(2, '0');
    const day = String(value.day).padStart(2, '0');
    return `${value.year}-${month}-${day}`;
  }

  return '';
}

export function isOHLCValue(value: unknown): value is { open: number; high: number; low: number; close: number } {
  if (!value || typeof value !== 'object') {
    return false;
  }

  const candidate = value as {
    open?: unknown;
    high?: unknown;
    low?: unknown;
    close?: unknown;
  };

  return (
    isFiniteNumber(candidate.open) &&
    isFiniteNumber(candidate.high) &&
    isFiniteNumber(candidate.low) &&
    isFiniteNumber(candidate.close)
  );
}

export function isSingleValueData(value: unknown): value is { value: number } {
  if (!value || typeof value !== 'object') {
    return false;
  }

  const candidate = value as { value?: unknown };
  return isFiniteNumber(candidate.value);
}

export function formatDateLabel(dateKey: string): string {
  const date = new Date(`${dateKey}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) {
    return dateKey;
  }

  return date.toLocaleDateString('en-GB', {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
  });
}

/** The series values the crosshair reports for one bar; any of them may be missing or malformed. */
export interface CrosshairSeriesValues {
  candle: unknown;
  volume: unknown;
  rsi: unknown;
  /** The crosshair value of the MA series for a period, when that series is drawn. */
  ma: (period: number) => unknown;
}

/**
 * Builds the cursor readout for a bar: the chart's own value wins, and the bar's data fills any gap.
 */
export function buildCursorReadout(
  dateKey: string,
  point: ChartDataPoint,
  values: CrosshairSeriesValues,
  selectedMA: number[],
): CursorReadout {
  const candle = isOHLCValue(values.candle) ? values.candle : null;

  const volume = isSingleValueData(values.volume)
    ? values.volume.value
    : isFiniteNumber(point.price.volume)
      ? point.price.volume
      : null;

  const rsiFromPoint = isFiniteNumber(point.indicators.rsi_14) ? point.indicators.rsi_14 : null;
  const rsi = isSingleValueData(values.rsi) ? values.rsi.value : rsiFromPoint;

  const maValues = selectedMA.map((period) => {
    const fromSeries = values.ma(period);
    const maIndicatorKey = `ma_${period}` as keyof ChartDataPoint['indicators'];
    const fromPoint = point.indicators[maIndicatorKey];
    const fallbackValue = isFiniteNumber(fromPoint) ? fromPoint : null;

    return { period, value: isSingleValueData(fromSeries) ? fromSeries.value : fallbackValue };
  });

  return {
    date: dateKey,
    open: candle ? candle.open : point.price.open,
    high: candle ? candle.high : point.price.high,
    low: candle ? candle.low : point.price.low,
    close: candle ? candle.close : point.price.close,
    volume,
    rsi,
    maValues,
  };
}
