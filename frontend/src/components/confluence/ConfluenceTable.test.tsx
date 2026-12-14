import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { ZERO_FRESHNESS_NOTE } from '@/lib/confluence';
import type { ConfluenceItem } from '@/types';
import { ConfluenceTable } from './ConfluenceTable';

const item: ConfluenceItem = {
  symbol: 'BBCA',
  index_code: 'LQ45',
  sector: 'Financials',
  score: 36.2,
  agreement_count: 1,
  components: { edge: 0, agreement: 1, freshness: 0, liquidity: 1, fundamentals: 0.62 },
  median_traded_value_20d: 1.25e12,
  signals: [
    {
      event_id: 1,
      detector_id: 'divergence',
      detector_version: '1.0.0',
      strategy_id: 'BULLISH_CONFIRMED',
      direction: 'bullish',
      sub_type: 'regular',
      signal_date: '2026-12-08',
      age_bars: 2,
      edge_status: 'unproven',
      edge_window_bars: null,
      half_edge_bars: null,
    },
    {
      event_id: 2,
      detector_id: 'triangle',
      detector_version: '1.0.0',
      strategy_id: 'BREAKDOWN',
      direction: 'bearish',
      sub_type: 'regular',
      signal_date: '2026-12-06',
      age_bars: 4,
      edge_status: 'edge',
      edge_window_bars: 20,
      half_edge_bars: 7.5,
    },
  ],
  missing: ['pbv'],
  low_sample: true,
};

describe('ConfluenceTable', () => {
  it('shows score, five parts, liquidity, signals and data gaps', () => {
    render(<ConfluenceTable items={[item]} direction="bullish" rankOffset={50} isLoading={false} />);
    const row = screen.getByTestId('confluence-row');
    expect(within(row).getByText('51')).toBeInTheDocument();
    expect(within(row).getByRole('link', { name: 'BBCA' })).toHaveAttribute('href', '/tickers/BBCA');
    expect(within(row).getByText('36,2')).toBeInTheDocument();
    for (const label of ['Edge', 'Agreement', 'Freshness', 'Liquidity', 'Fundamentals']) {
      expect(within(row).getAllByText(label).length).toBeGreaterThan(0);
    }
    expect(within(row).getByText('62%')).toBeInTheDocument();
    expect(within(row).getByText('Rp 1,25 T')).toBeInTheDocument();
    expect(within(row).getByText('2 bars old · no edge window')).toBeInTheDocument();
    expect(within(row).getByText('opposite, bearish')).toBeInTheDocument();
    expect(within(row).getByTestId('confluence-missing')).toHaveTextContent('Missing: P/BV');
    expect(within(row).getByTestId('confluence-low-sample')).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: '20-day median traded value' })).toBeInTheDocument();
  });

  it('says so when nothing matches', () => {
    render(<ConfluenceTable items={[]} direction="bearish" rankOffset={0} isLoading={false} />);
    expect(screen.getByText('No ticker has a live signal in this direction with these filters.')).toBeInTheDocument();
  });

  it('renders an empty score and reason when score is null while keeping all five components (#331)', () => {
    const nullScored: ConfluenceItem = {
      ...item,
      symbol: 'GOTO',
      score: null,
      score_reason: 'no proven signal',
      signals: [{ ...item.signals[0], edge_status: 'no_edge' }],
    };
    render(<ConfluenceTable items={[nullScored]} direction="bullish" rankOffset={0} isLoading={false} />);
    const row = screen.getByTestId('confluence-row');
    expect(within(row).getByTestId('confluence-score')).toHaveTextContent('—');
    expect(within(row).getByTestId('confluence-score-reason')).toHaveTextContent('no proven signal');
    for (const label of ['Edge', 'Agreement', 'Freshness', 'Liquidity', 'Fundamentals']) {
      expect(within(row).getAllByText(label).length).toBeGreaterThan(0);
    }
    expect(within(row).queryByTestId('confluence-freshness-note')).not.toBeInTheDocument();
  });

  it('shows the zero-freshness note only when every signal lacks a decay window and freshness is 0 (#331)', () => {
    const zeroFreshness: ConfluenceItem = {
      ...item,
      symbol: 'BBCA',
      score: 36.2,
      score_reason: null,
      components: { edge: 0, agreement: 1, freshness: 0, liquidity: 1, fundamentals: 0.62 },
      signals: [item.signals[0]],
    };
    const withWindow: ConfluenceItem = {
      ...item,
      symbol: 'TLKM',
      score: 68.5,
      score_reason: null,
      components: { edge: 1, agreement: 0.5, freshness: 0.85, liquidity: 1, fundamentals: 0.55 },
      signals: [item.signals[1]],
    };
    render(
      <ConfluenceTable items={[zeroFreshness, withWindow]} direction="bullish" rankOffset={0} isLoading={false} />,
    );
    const [firstRow, secondRow] = screen.getAllByTestId('confluence-row');
    expect(within(firstRow).getByTestId('confluence-freshness-note')).toHaveTextContent(ZERO_FRESHNESS_NOTE);
    expect(within(secondRow).queryByTestId('confluence-freshness-note')).not.toBeInTheDocument();
  });

  it('still shows the zero-freshness note on a mixed-direction row when only the opposite signal has a decay window (#336)', () => {
    const mixedRow: ConfluenceItem = {
      ...item,
      symbol: 'IEF',
      score: 28.4,
      score_reason: null,
      components: { edge: 0, agreement: 0, freshness: 0, liquidity: 0.8, fundamentals: 0.5 },
      // Bullish signal has edge_window_bars: null; opposite bearish signal has edge_window_bars: 20.
      signals: [item.signals[0], item.signals[1]],
    };
    render(<ConfluenceTable items={[mixedRow]} direction="bullish" rankOffset={0} isLoading={false} />);
    const row = screen.getByTestId('confluence-row');
    expect(within(row).getByTestId('confluence-freshness-note')).toHaveTextContent(ZERO_FRESHNESS_NOTE);
  });
});
