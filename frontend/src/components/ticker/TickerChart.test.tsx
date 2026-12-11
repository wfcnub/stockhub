import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { ChartDataPoint } from '@/types';
import { TickerChart, type TickerChartProps } from './TickerChart';

const createChartMock = vi.fn();
const setMarkersMock = vi.fn();

vi.mock('next-themes', () => ({
  useTheme: () => ({ resolvedTheme: 'dark' }),
}));

vi.mock('lightweight-charts', () => {
  const createSeries = () => ({
    setData: vi.fn(),
    applyOptions: vi.fn(),
    priceToCoordinate: vi.fn(() => 0),
    priceScale: () => ({ applyOptions: vi.fn() }),
    attachPrimitive: vi.fn(),
    detachPrimitive: vi.fn(),
  });

  return {
    ColorType: { Solid: 'solid' },
    CandlestickSeries: 'CandlestickSeries',
    HistogramSeries: 'HistogramSeries',
    LineSeries: 'LineSeries',
    createSeriesMarkers: () => ({
      setMarkers: setMarkersMock,
      detach: vi.fn(),
    }),
    createChart: (...args: unknown[]) => {
      createChartMock(...args);
      return {
        addSeries: vi.fn(() => createSeries()),
        removeSeries: vi.fn(),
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
        subscribeClick: vi.fn(),
        unsubscribeClick: vi.fn(),
        applyOptions: vi.fn(),
        remove: vi.fn(),
      };
    },
  };
});

const SAMPLE_DATA: ChartDataPoint[] = [
  {
    date: '2026-03-02',
    price: { open: 9000, high: 9200, low: 8950, close: 9150, volume: 1200000 },
    indicators: { rsi_14: 54.2, macd: null, macd_modes: null },
  },
];

function buildProps(overrides: Partial<TickerChartProps> = {}): TickerChartProps {
  return {
    symbol: 'BBCA',
    data: SAMPLE_DATA,
    divergences: [],
    triangles: [],
    isLoading: false,
    error: null,
    selectedRange: 'ALL',
    selectedMA: [20, 50],
    showRsi: false,
    showMacd: true,
    macdType: 'sma',
    overlays: [],
    histLayers: [],
    horizon: 20,
    selectedSignalId: null,
    onRangeChange: vi.fn(),
    onMAChange: vi.fn(),
    onShowRsiChange: vi.fn(),
    onShowMacdChange: vi.fn(),
    onMacdTypeChange: vi.fn(),
    onOverlaysChange: vi.fn(),
    onHistLayersChange: vi.fn(),
    onHorizonChange: vi.fn(),
    onClearSelectedSignal: vi.fn(),
    ...overrides,
  };
}

describe('TickerChart', () => {
  beforeEach(() => {
    createChartMock.mockClear();
    setMarkersMock.mockClear();
  });

  it('keeps one Lightweight Charts instance alive across MA, RSI, overlay, and refetch updates', () => {
    const props = buildProps();
    const { rerender } = render(<TickerChart {...props} />);
    expect(createChartMock).toHaveBeenCalledTimes(1);

    rerender(<TickerChart {...props} selectedMA={[10, 20, 50, 200]} showRsi={true} overlays={['triangle']} />);
    expect(createChartMock).toHaveBeenCalledTimes(1);

    rerender(<TickerChart {...props} isLoading={true} />);
    expect(createChartMock).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('progressbar', { name: 'Updating chart data' })).toBeInTheDocument();
  });

  it('opens Indicators and Overlays popovers and forwards toggle changes', async () => {
    const user = userEvent.setup();
    const onShowRsiChange = vi.fn();
    const onOverlaysChange = vi.fn();
    render(<TickerChart {...buildProps({ onShowRsiChange, onOverlaysChange })} />);

    await user.click(screen.getByRole('button', { name: /Indicators/i }));
    await user.click(screen.getByRole('switch', { name: 'RSI 14 pane' }));
    expect(onShowRsiChange).toHaveBeenCalledWith(true);

    await user.click(screen.getByRole('button', { name: /Overlays/i }));
    await user.click(screen.getByRole('switch', { name: 'Triangle patterns' }));
    expect(onOverlaysChange).toHaveBeenCalledWith(['triangle']);
  });

  it('shows the dividends and splits switch and forwards it', async () => {
    const user = userEvent.setup();
    const onShowEventsChange = vi.fn();
    render(<TickerChart {...buildProps({ onShowEventsChange })} />);

    await user.click(screen.getByRole('button', { name: /Overlays/i }));
    await user.click(screen.getByRole('switch', { name: 'Dividends and splits' }));
    expect(onShowEventsChange).toHaveBeenCalledWith(true);
  });

  it('puts dividend and split markers on the candles when events are on', () => {
    render(
      <TickerChart
        {...buildProps({
          showEvents: true,
          corporateActions: [
            { ex_date: '2026-03-02', action_type: 'dividend', value: 20, history: null },
            { ex_date: '2020-01-01', action_type: 'split', value: 5, history: null },
          ],
        })}
      />,
    );
    const lastCall = setMarkersMock.mock.calls.at(-1)?.[0] as { text?: string; time: string }[];
    expect(lastCall).toEqual([expect.objectContaining({ text: 'D' })]);
    expect(screen.getByRole('list', { name: 'Chart legend' })).toHaveTextContent('D Ex-dividend');
  });
});
