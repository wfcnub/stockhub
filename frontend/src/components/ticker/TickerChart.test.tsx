import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { ChartDataPoint } from '@/types';
import { TickerChart } from './TickerChart';

vi.mock('next-themes', () => ({
  useTheme: () => ({ resolvedTheme: 'dark' }),
}));

vi.mock('lightweight-charts', () => {
  const createSeries = () => ({
    setData: vi.fn(),
    priceToCoordinate: vi.fn(() => 0),
    priceScale: () => ({ applyOptions: vi.fn() }),
  });

  return {
    ColorType: { Solid: 'solid' },
    CandlestickSeries: 'CandlestickSeries',
    HistogramSeries: 'HistogramSeries',
    LineSeries: 'LineSeries',
    createChart: vi.fn(() => ({
      addSeries: vi.fn(() => createSeries()),
      priceScale: vi.fn(() => ({ applyOptions: vi.fn() })),
      timeScale: () => ({
        fitContent: vi.fn(),
        timeToCoordinate: vi.fn(() => 0),
        subscribeVisibleLogicalRangeChange: vi.fn(),
        subscribeVisibleTimeRangeChange: vi.fn(),
        unsubscribeVisibleLogicalRangeChange: vi.fn(),
        unsubscribeVisibleTimeRangeChange: vi.fn(),
      }),
      subscribeCrosshairMove: vi.fn(),
      unsubscribeCrosshairMove: vi.fn(),
      applyOptions: vi.fn(),
      remove: vi.fn(),
    })),
  };
});

const SAMPLE_DATA: ChartDataPoint[] = [
  {
    date: '2026-03-02',
    price: { open: 9000, high: 9200, low: 8950, close: 9150, volume: 1200000 },
    indicators: { rsi_14: 54.2, macd: null, macd_modes: null },
  },
];

describe('TickerChart', () => {
  it('opens in Price view by default', () => {
    render(
      <TickerChart
        symbol="BBCA"
        data={SAMPLE_DATA}
        divergences={[]}
        triangles={[]}
        isLoading={false}
        error={null}
        selectedRange="ALL"
        selectedMA={[]}
        onRangeChange={vi.fn()}
        onMAChange={vi.fn()}
      />,
    );

    expect(screen.getByRole('heading', { name: 'Price' })).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'Price' })).toBeChecked();
  });

  it('respects initialViewMode="triangle_patterns" on first render', () => {
    render(
      <TickerChart
        symbol="BBNI"
        data={SAMPLE_DATA}
        divergences={[]}
        triangles={[]}
        isLoading={false}
        error={null}
        initialViewMode="triangle_patterns"
        selectedRange="ALL"
        selectedMA={[]}
        onRangeChange={vi.fn()}
        onMAChange={vi.fn()}
      />,
    );

    expect(screen.getByRole('heading', { name: 'Triangle patterns' })).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'Triangle patterns' })).toBeChecked();
  });

  it('respects initialViewMode="bullish_divergence" on first render', () => {
    render(
      <TickerChart
        symbol="BBNI"
        data={SAMPLE_DATA}
        divergences={[]}
        triangles={[]}
        isLoading={false}
        error={null}
        initialViewMode="bullish_divergence"
        selectedRange="ALL"
        selectedMA={[]}
        onRangeChange={vi.fn()}
        onMAChange={vi.fn()}
      />,
    );

    expect(screen.getByRole('heading', { name: 'Price and RSI divergences' })).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'Bullish divergence' })).toBeChecked();
  });
});
