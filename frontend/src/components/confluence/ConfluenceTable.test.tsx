import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { ZERO_FRESHNESS_NOTE } from '@/lib/confluence';
import type { ConfluenceItem } from '@/types';
import { ConfluenceTable } from './ConfluenceTable';

const item: ConfluenceItem = {
  symbol: 'BBCA',
  index_code: 'LQ45',
  sector: 'Financials',
  score: null,
  score_reason: 'ranking not validated',
  agreement_count: 1,
  market_wide_move: null,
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
      market_edge_status: 'unproven',
      profit_status: 'unproven',
      actionable: false,
      info_only: false,
      same_day_count: 1,
      same_day_share: 0.001,
      market_wide: false,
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
      market_edge_status: 'unproven',
      profit_status: 'unproven',
      actionable: false,
      info_only: false,
      same_day_count: 1,
      same_day_share: 0.001,
      market_wide: false,
    },
  ],
  missing: ['pbv'],
  low_sample: true,
  actionable: false,
};

describe('ConfluenceTable', () => {
  it('shows agreement count, freshness, liquidity, signals and data gaps without a score column (#341)', () => {
    render(<ConfluenceTable items={[item]} direction="bullish" rankOffset={50} isLoading={false} />);
    const row = screen.getByTestId('confluence-row');
    expect(within(row).getByText('51')).toBeInTheDocument();
    expect(within(row).getByRole('link', { name: 'BBCA' })).toHaveAttribute('href', '/tickers/BBCA');
    expect(within(row).getByTestId('confluence-agreement')).toHaveTextContent('1');
    expect(within(row).getByTestId('confluence-freshness')).toHaveTextContent('0%');
    expect(screen.queryByRole('columnheader', { name: 'Score' })).not.toBeInTheDocument();
    expect(screen.queryByRole('columnheader', { name: 'Score parts' })).not.toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Agreement' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Freshness' })).toBeInTheDocument();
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

  it('marks no-proven-signal rows and omits the zero-freshness note on them (#331, #341)', () => {
    const noProven: ConfluenceItem = {
      ...item,
      symbol: 'GOTO',
      score: null,
      score_reason: 'no proven signal',
      agreement_count: 0,
      signals: [{ ...item.signals[0], edge_status: 'no_edge' }],
    };
    render(<ConfluenceTable items={[noProven]} direction="bullish" rankOffset={0} isLoading={false} />);
    const row = screen.getByTestId('confluence-row');
    expect(within(row).getByTestId('confluence-agreement')).toHaveTextContent('0');
    expect(within(row).getByTestId('confluence-no-proven-signal')).toHaveTextContent('no proven signal');
    expect(within(row).getByTestId('confluence-freshness')).toHaveTextContent('0%');
    expect(within(row).queryByTestId('confluence-freshness-note')).not.toBeInTheDocument();
  });

  it('shows the zero-freshness note only when every signal in the requested direction lacks a decay window and freshness is 0 (#331, #341)', () => {
    const zeroFreshness: ConfluenceItem = {
      ...item,
      symbol: 'BBCA',
      score: null,
      score_reason: 'ranking not validated',
      agreement_count: 2,
      components: { edge: 0, agreement: 1, freshness: 0, liquidity: 1, fundamentals: 0.62 },
      signals: [item.signals[0]],
    };
    const withWindow: ConfluenceItem = {
      ...item,
      symbol: 'TLKM',
      score: null,
      score_reason: 'ranking not validated',
      agreement_count: 1,
      components: { edge: 1, agreement: 0.5, freshness: 0.85, liquidity: 1, fundamentals: 0.55 },
      signals: [{ ...item.signals[1], direction: 'bullish' }],
    };
    render(
      <ConfluenceTable items={[zeroFreshness, withWindow]} direction="bullish" rankOffset={0} isLoading={false} />,
    );
    const [firstRow, secondRow] = screen.getAllByTestId('confluence-row');
    expect(within(firstRow).getByTestId('confluence-freshness-note')).toHaveTextContent(ZERO_FRESHNESS_NOTE);
    expect(within(secondRow).getByTestId('confluence-freshness')).toHaveTextContent('85%');
    expect(within(secondRow).queryByTestId('confluence-freshness-note')).not.toBeInTheDocument();
  });

  it('still shows the zero-freshness note on a mixed-direction row when only the opposite signal has a decay window (#336, #341)', () => {
    const mixedRow: ConfluenceItem = {
      ...item,
      symbol: 'IEF',
      score: null,
      score_reason: 'ranking not validated',
      agreement_count: 0,
      components: { edge: 0, agreement: 0, freshness: 0, liquidity: 0.8, fundamentals: 0.5 },
      // Bullish signal has edge_window_bars: null; opposite bearish signal has edge_window_bars: 20.
      signals: [item.signals[0], item.signals[1]],
    };
    render(<ConfluenceTable items={[mixedRow]} direction="bullish" rankOffset={0} isLoading={false} />);
    const row = screen.getByTestId('confluence-row');
    expect(within(row).getByTestId('confluence-freshness-note')).toHaveTextContent(ZERO_FRESHNESS_NOTE);
  });
});

describe('ConfluenceTable market-wide moves (#354)', () => {
  const wide: ConfluenceItem = {
    ...item,
    symbol: 'ADRO',
    rating_market_label: 'IDX',
    market_wide_move: {
      detector_id: 'divergence',
      direction: 'bullish',
      signal_date: '2026-12-08',
      same_day_count: 57,
      same_day_share: 0.06,
    },
    signals: [{ ...item.signals[0]!, same_day_count: 57, same_day_share: 0.06, market_wide: true }],
  };
  const symbols = () => screen.getAllByTestId('confluence-row').map((r) => within(r).getByRole('link').textContent);

  it('flags only market-wide signals and keeps the server order by default', () => {
    render(<ConfluenceTable items={[item, wide]} direction="bullish" rankOffset={0} isLoading={false} />);
    expect(screen.getAllByTestId('confluence-market-wide')).toHaveLength(1);
    expect(screen.getByTestId('confluence-market-wide')).toHaveTextContent('Part of a market-wide move (57 stocks)');
    expect(screen.queryByTestId('confluence-move-group')).not.toBeInTheDocument();
    expect(symbols()).toEqual(['BBCA', 'ADRO']);
  });

  it('groups on request and keeps each rank', () => {
    render(
      <ConfluenceTable items={[item, wide]} direction="bullish" rankOffset={0} isLoading={false} groupMarketWide />,
    );
    expect(screen.getByTestId('confluence-move-group')).toHaveTextContent('57 stocks in the market, 1 listed here');
    expect(screen.getByTestId('confluence-other-rows')).toBeInTheDocument();
    expect(symbols()).toEqual(['ADRO', 'BBCA']);
    expect(screen.getAllByTestId('confluence-row')[0]!.querySelector('td')).toHaveTextContent('2');
  });
});
