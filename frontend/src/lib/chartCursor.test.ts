import { describe, expect, it } from 'vitest';
import type { Time } from 'lightweight-charts';
import type { ChartDataPoint } from '@/types';
import {
  buildCursorReadout,
  formatDateLabel,
  isBusinessDayLike,
  isOHLCValue,
  isSingleValueData,
  timeToDateKey,
} from './chartCursor';

const point: ChartDataPoint = {
  date: '2026-03-02',
  price: { open: 100, high: 110, low: 95, close: 105, volume: 5000 },
  indicators: { rsi_14: 55.5, ma_20: 101, ma_50: 99 },
};

const noSeries = { candle: undefined, volume: undefined, rsi: undefined, ma: () => undefined };

describe('timeToDateKey', () => {
  it('handles string, unix seconds and business-day times', () => {
    expect(timeToDateKey('2026-03-02' as Time)).toBe('2026-03-02');
    expect(timeToDateKey(1772409600 as Time)).toBe('2026-03-02');
    expect(timeToDateKey({ year: 2026, month: 3, day: 2 } as Time)).toBe('2026-03-02');
    expect(timeToDateKey({ year: 2026, month: 11, day: 15 } as Time)).toBe('2026-11-15');
  });

  it('returns an empty key for anything else', () => {
    expect(timeToDateKey({} as Time)).toBe('');
    expect(timeToDateKey(null as unknown as Time)).toBe('');
  });
});

describe('type guards', () => {
  it('recognises business days, candles and single values', () => {
    expect(isBusinessDayLike({ year: 2026, month: 3, day: 2 })).toBe(true);
    expect(isBusinessDayLike({ year: 2026, month: 3 })).toBe(false);
    expect(isBusinessDayLike(null)).toBe(false);
    expect(isOHLCValue({ open: 1, high: 2, low: 0, close: 1 })).toBe(true);
    expect(isOHLCValue({ open: 1, high: 2, low: 0 })).toBe(false);
    expect(isOHLCValue({ open: 1, high: 2, low: 0, close: Number.NaN })).toBe(false);
    expect(isSingleValueData({ value: 3 })).toBe(true);
    expect(isSingleValueData({ value: '3' })).toBe(false);
    expect(isSingleValueData(undefined)).toBe(false);
  });
});

describe('formatDateLabel', () => {
  it('writes day, short month and year', () => {
    expect(formatDateLabel('2026-03-02')).toBe('02 Mar 2026');
  });

  it('returns the key unchanged when it is not a date', () => {
    expect(formatDateLabel('not a date')).toBe('not a date');
  });
});

describe('buildCursorReadout', () => {
  it('falls back to the bar data when the chart reports nothing', () => {
    expect(buildCursorReadout('2026-03-02', point, noSeries, [20, 200])).toEqual({
      date: '2026-03-02',
      open: 100,
      high: 110,
      low: 95,
      close: 105,
      volume: 5000,
      rsi: 55.5,
      maValues: [
        { period: 20, value: 101 },
        { period: 200, value: null },
      ],
    });
  });

  it('prefers the values the chart reports', () => {
    const readout = buildCursorReadout(
      '2026-03-02',
      point,
      {
        candle: { open: 1, high: 3, low: 0.5, close: 2 },
        volume: { value: 42 },
        rsi: { value: 61 },
        ma: (period) => (period === 20 ? { value: 7 } : undefined),
      },
      [20, 50],
    );

    expect(readout).toMatchObject({ open: 1, high: 3, low: 0.5, close: 2, volume: 42, rsi: 61 });
    expect(readout.maValues).toEqual([
      { period: 20, value: 7 },
      { period: 50, value: 99 },
    ]);
  });

  it('ignores malformed chart values', () => {
    const readout = buildCursorReadout(
      '2026-03-02',
      { ...point, indicators: {} },
      { candle: { open: 1 }, volume: { value: 'x' }, rsi: null, ma: () => 'x' },
      [10],
    );

    expect(readout).toMatchObject({ open: 100, close: 105, volume: 5000, rsi: null });
    expect(readout.maValues).toEqual([{ period: 10, value: null }]);
  });
});
