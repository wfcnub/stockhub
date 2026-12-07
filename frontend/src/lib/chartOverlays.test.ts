import { describe, expect, it } from 'vitest';
import type { ChartDataPoint, DivergenceEvent, TriangleEvent } from '@/types';
import { getChartThemeColors } from './chartTheme';
import {
  MAX_LOOKBACK_BARS,
  clipLineToRect,
  dateStringToUnixSeconds,
  getDivergenceBox,
  getDivergenceColor,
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
} from './chartOverlays';

const theme = getChartThemeColors();

function divergence(overrides: Partial<DivergenceEvent> = {}): DivergenceEvent {
  return {
    strategy_type: 'BULLISH_CONFIRMED',
    type: 'regular',
    logic_type: 'regular',
    line_style: 'dashed',
    color_hex: '#000000',
    grade: 'neutral',
    confirmation_degree: 2,
    p1: { timestamp: 0, low: 10, rsi_14: 30 },
    p2: { timestamp: 0, low: 9, rsi_14: 35 },
    trough_timestamp: 0,
    confirmation_timestamp: 0,
    signal_timestamp: 0,
    invalidation_level: null,
    action: '',
    ...overrides,
  } as DivergenceEvent;
}

function triangle(overrides: Partial<TriangleEvent> = {}): TriangleEvent {
  return {
    triangle_type: 'symmetrical',
    state: 'breakout',
    breakout_direction: 'bullish',
    line_style: 'solid',
    color_hex: '#000000',
    confidence_level: 'medium',
    confidence_score: 70,
    upper_touch_count: 3,
    lower_touch_count: 2,
    total_touch_count: 5,
    breakout_close_count: 2,
    volume_ratio: 1.4,
    upper_line: { start_timestamp: 0, start_price: 120, end_timestamp: 1, end_price: 110 },
    lower_line: { start_timestamp: 0, start_price: 80, end_timestamp: 1, end_price: 90 },
    formation_start_timestamp: 0,
    apex_timestamp: 1,
    signal_timestamp: 1,
    invalidation_level: null,
    action: '',
    ...overrides,
  };
}

/** `count` consecutive daily bars from 2026-01-01. */
function bars(count: number): ChartDataPoint[] {
  return Array.from({ length: count }, (_, i) => ({
    date: new Date(Date.UTC(2026, 0, 1 + i)).toISOString().slice(0, 10),
    price: { open: 1, high: 1, low: 1, close: 1, volume: 1 },
    indicators: {},
  }));
}

describe('dates', () => {
  it('converts between unix seconds and chart dates', () => {
    expect(timestampToChartDate(1767225600)).toBe('2026-01-01');
    expect(dateStringToUnixSeconds('2026-01-01')).toBe(1767225600);
  });

  it('accepts only finite numbers', () => {
    expect(isFiniteNumber(1)).toBe(true);
    expect(isFiniteNumber(Number.NaN)).toBe(false);
    expect(isFiniteNumber(Infinity)).toBe(false);
    expect(isFiniteNumber('1')).toBe(false);
  });
});

describe('colours', () => {
  it('picks the MA colour and falls back for unknown periods', () => {
    expect(getMAColor(50, theme)).toBe(theme.ma[50]);
    expect(getMAColor(7, theme)).toBe(theme.macd);
  });

  it('colours divergences by strategy', () => {
    expect(getDivergenceColor(divergence({ strategy_type: 'BULLISH_AGGRESSIVE' }), theme)).toBe(theme.signalAggressive);
    expect(getDivergenceColor(divergence({ strategy_type: 'BULLISH_EMERGING' }), theme)).toBe(theme.signalPending);
    expect(getDivergenceColor(divergence(), theme)).toBe(theme.signalConfirmed);
  });

  it('colours triangles: pending, then up and down for breakouts, never the brand green', () => {
    expect(getTriangleColor(triangle({ state: 'potential', breakout_direction: null }), theme)).toBe(
      theme.signalPending,
    );
    expect(getTriangleColor(triangle({ breakout_direction: 'bearish' }), theme)).toBe(theme.negative);
    expect(getTriangleColor(triangle({ breakout_direction: 'bullish' }), theme)).toBe(theme.positive);
  });

  it('draws more confident triangles heavier and more opaque', () => {
    expect(getTriangleLineWidth('high')).toBeGreaterThan(getTriangleLineWidth('medium'));
    expect(getTriangleLineWidth('medium')).toBeGreaterThan(getTriangleLineWidth('low'));
    expect(getTriangleOpacity('high')).toBeGreaterThan(getTriangleOpacity('medium'));
    expect(getTriangleOpacity('medium')).toBeGreaterThan(getTriangleOpacity('low'));
    expect(getTriangleMarkerSize('high')).toBe(10);
    expect(getTriangleMarkerSize('low')).toBe(8);
  });

  it('places the triangle signal marker by direction', () => {
    expect(getTriangleSignalPrice(triangle({ breakout_direction: 'bullish' }))).toBe(110);
    expect(getTriangleSignalPrice(triangle({ breakout_direction: 'bearish' }))).toBe(90);
    expect(getTriangleSignalPrice(triangle({ state: 'potential', breakout_direction: null }))).toBe(100);
  });
});

describe('historical divergences', () => {
  const data = bars(MAX_LOOKBACK_BARS + 5);
  const atBar = (index: number) => divergence({ signal_timestamp: dateStringToUnixSeconds(data[index].date) });

  it('is historical once the signal is 60 or more bars old', () => {
    expect(isHistoricalDivergence(atBar(data.length - 1 - MAX_LOOKBACK_BARS), data)).toBe(true);
    expect(isHistoricalDivergence(atBar(data.length - MAX_LOOKBACK_BARS), data)).toBe(false);
    expect(isHistoricalDivergence(atBar(data.length - 1), data)).toBe(false);
  });

  it('is not historical without data or when the signal bar is unknown', () => {
    expect(isHistoricalDivergence(atBar(0), [])).toBe(false);
    expect(isHistoricalDivergence(divergence({ signal_timestamp: 1 }), data)).toBe(false);
  });
});

describe('divergence visibility and style', () => {
  const all = { showInvalidated: true, showHistorical: true, showEmerging: true };

  it('hides what the toggles hide', () => {
    expect(isDivergenceShown(divergence(), false, all)).toBe(true);
    expect(isDivergenceShown(divergence({ is_invalidated: true }), false, { ...all, showInvalidated: false })).toBe(
      false,
    );
    expect(isDivergenceShown(divergence(), true, { ...all, showHistorical: false })).toBe(false);
    expect(
      isDivergenceShown(divergence({ strategy_type: 'BULLISH_EMERGING' }), false, { ...all, showEmerging: false }),
    ).toBe(false);
    expect(isDivergenceShown(divergence({ is_invalidated: true }), false, { ...all, showEmerging: false })).toBe(true);
  });

  it('uses the signal colour for live divergences and stronger fills for oversold ones', () => {
    const style = getDivergenceStyle(divergence({ grade: 'oversold' }), false, theme);
    expect(style.lineColor).toBe(theme.signalConfirmed);
    expect(style.boxColor).toBe(theme.signalConfirmed);
    expect(style.backgroundOpacity).toBe(0.2);
    expect(getDivergenceStyle(divergence(), false, theme).backgroundOpacity).toBe(0.1);
  });

  it('fades invalidated divergences and greys historical ones', () => {
    const invalidated = getDivergenceStyle(divergence({ is_invalidated: true }), false, theme);
    expect(invalidated.lineColor).not.toBe(theme.signalConfirmed);
    expect(invalidated.boxColor).toBe(theme.signalConfirmed);
    expect([invalidated.backgroundOpacity, invalidated.borderOpacity]).toEqual([0.06, 0.35]);

    const historical = getDivergenceStyle(divergence(), true, theme);
    expect(historical.boxColor).toBe(theme.muted);
    expect([historical.backgroundOpacity, historical.borderOpacity]).toEqual([0.04, 0.25]);
  });
});

describe('overlay geometry', () => {
  it('pads the divergence box by 8px and clips it to the overlay', () => {
    expect(getDivergenceBox(100, 40, 50, 80, 500, 300)).toEqual({ left: 40, top: 42, width: 60, height: 46 });
    expect(getDivergenceBox(-20, 40, 2, 3, 500, 300)).toEqual({ left: 0, top: 0, width: 40, height: 11 });
    expect(getDivergenceBox(480, 700, 50, 80, 500, 300)).toEqual({ left: 480, top: 42, width: 20, height: 46 });
  });

  it('has no box when it lies outside the overlay', () => {
    expect(getDivergenceBox(600, 700, 50, 80, 500, 300)).toBeNull();
    expect(getDivergenceBox(10, 20, 400, 410, 500, 300)).toBeNull();
  });

  it('clips lines to a rectangle', () => {
    expect(clipLineToRect(10, 10, 50, 50, 0, 0, 100, 100)).toEqual({ x1: 10, y1: 10, x2: 50, y2: 50 });
    expect(clipLineToRect(-50, 50, 150, 50, 0, 0, 100, 100)).toEqual({ x1: 0, y1: 50, x2: 100, y2: 50 });
    expect(clipLineToRect(-10, -10, 110, 110, 0, 0, 100, 100)).toEqual({ x1: 0, y1: 0, x2: 100, y2: 100 });
    expect(clipLineToRect(-50, 10, -10, 90, 0, 0, 100, 100)).toBeNull();
    expect(clipLineToRect(10, -20, 10, -5, 0, 0, 100, 100)).toBeNull();
  });

  it('describes a line as position, length and angle', () => {
    const diagonal = getOverlayLineGeometry(0, 0, 30, 40, 100, 100);
    expect(diagonal).toMatchObject({ left: 0, top: 0, length: 50 });
    expect(diagonal?.angle).toBeCloseTo(53.13, 2);
    expect(getOverlayLineGeometry(10, 20, 110, 20, 200, 100)).toEqual({ left: 10, top: 20, length: 100, angle: 0 });
  });

  it('skips lines that are empty, outside, or drawn in an empty overlay', () => {
    expect(getOverlayLineGeometry(5, 5, 5, 5, 100, 100)).toBeNull();
    expect(getOverlayLineGeometry(200, 5, 300, 5, 100, 100)).toBeNull();
    expect(getOverlayLineGeometry(0, 0, 10, 10, 0, 100)).toBeNull();
    expect(getOverlayLineGeometry(0, 0, 10, 10, 100, 0)).toBeNull();
  });
});
