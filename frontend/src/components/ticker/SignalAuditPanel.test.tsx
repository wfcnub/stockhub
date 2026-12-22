import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import type { SignalHistoryEvent, TickerSignalHistoryResponse } from '@/types';
import { hydrateDetectorRegistry } from '@/lib/chartPageState';
import { SignalAuditPanel } from './SignalAuditPanel';

// Fixture mimics a backend that predates edge_status, so it is cast past the generated type.
const HYDRATED_DETECTORS = hydrateDetectorRegistry([
  {
    id: 'divergence',
    name: 'Bullish RSI divergence',
    version: '1.0.0',
    description: 'Bullish RSI divergence detector.',
    maturity: 'stable',
    directions: ['bullish'],
    sub_types: ['regular', 'hidden'],
    horizons: [5, 10, 20, 60],
    default_horizon: 20,
    bucket_keys: ['sub_type', 'grade'],
    overlay_kind: 'lines',
    default_params: {},
    track_record: {
      source: 'signal_bucket_stats',
      detector_version: '1.0.0',
      evaluated_at: '2026-12-09T10:00:00+00:00',
      horizons: {
        '20': {
          horizon: 20,
          n: 142,
          hits: 71,
          misses: 53,
          invalidated: 18,
          pending: 4,
          win_rate: 0.5,
          win_rate_ci_low: 0.42,
          win_rate_ci_high: 0.58,
          expectancy_pct: 0.15,
          baseline_excess_pct: -0.05,
          baseline_excess_ci_low: -0.6,
          baseline_excess_ci_high: 0.5,
          ci_low: -0.92,
          ci_high: 0.82,
          invalidation_rate: 0.127,
          avg_mfe_pct: 4.1,
          avg_mae_pct: -3.4,
          low_sample: false,
        },
      },
    },
    strategies: [
      { id: 'BULLISH_CONFIRMED', maturity: 'stable', track_record: null },
      { id: 'BULLISH_AGGRESSIVE', maturity: 'experimental', track_record: null },
      { id: 'BULLISH_EMERGING', maturity: 'experimental', track_record: null },
    ],
  },
] as unknown as Parameters<typeof hydrateDetectorRegistry>[0]);

const SAMPLE_EVENT: SignalHistoryEvent = {
  id: 102,
  detector_id: 'divergence',
  detector_version: '1.0.0',
  signal_date: '2026-03-02',
  direction: 'bullish',
  sub_type: 'hidden',
  entry_price: 4410,
  invalidation_level: 4300,
  target_level: 4700,
  bucket: { sub_type: 'hidden', grade: 'neutral' },
  geometry: {},
  context: { strategy_type: 'BULLISH_AGGRESSIVE' },
  maturity: 'experimental',
  outcomes: {
    '5': {
      status: 'hit',
      raw_return_pct: 1.8,
      net_return_pct: 1.4,
      exit_return_pct: 1.4,
      exit_bar: 5,
      fee_bps: 40,
      mfe_pct: 2.1,
      mae_pct: -0.4,
      bars_to_invalidation: null,
      target_hit: false,
      bars_to_target: null,
    },
    '10': {
      status: 'miss',
      raw_return_pct: -0.2,
      net_return_pct: -0.6,
      exit_return_pct: -0.6,
      exit_bar: 10,
      fee_bps: 40,
      mfe_pct: 2.1,
      mae_pct: -1.2,
      bars_to_invalidation: null,
      target_hit: false,
      bars_to_target: null,
    },
    '20': {
      status: 'invalidated',
      raw_return_pct: -2.4,
      net_return_pct: -2.8,
      exit_return_pct: -2.8,
      exit_bar: 20,
      fee_bps: 40,
      mfe_pct: 2.1,
      mae_pct: -3.5,
      bars_to_invalidation: 14,
      target_hit: null,
      bars_to_target: null,
    },
    '60': {
      status: 'pending',
      raw_return_pct: null,
      net_return_pct: null,
      exit_return_pct: null,
      exit_bar: null,
      fee_bps: 40,
      mfe_pct: null,
      mae_pct: null,
      bars_to_invalidation: 14,
      target_hit: null,
      bars_to_target: null,
    },
  },
  market_edge_status: 'unproven',
  profit_status: 'unproven',
  actionable: false,
  info_only: false,
};

const EMPTY_HISTORY: TickerSignalHistoryResponse = {
  symbol: 'BBNI',
  horizon: 20,
  events: [],
  ticker_summary: {},
  view_summary: {},
  similar_summary: {},
};

const LOW_SAMPLE_HISTORY: TickerSignalHistoryResponse = {
  symbol: 'BBNI',
  horizon: 20,
  events: [SAMPLE_EVENT],
  ticker_summary: {
    divergence: {
      horizon: 20,
      n: 8,
      hits: 3,
      misses: 3,
      invalidated: 2,
      pending: 1,
      win_rate: 0.375,
      win_rate_ci_low: 0.1,
      win_rate_ci_high: 0.7,
      expectancy_pct: -0.8,
      baseline_excess_pct: -1.4,
      baseline_excess_ci_low: -2.4,
      baseline_excess_ci_high: -0.4,
      ci_low: -2.2,
      ci_high: -0.5,
      invalidation_rate: 0.25,
      avg_mfe_pct: 2.9,
      avg_mae_pct: -3.2,
      low_sample: true,
      edge_status: 'unproven',
      market_edge_status: 'unproven',
      profit_status: 'unproven',
      actionable: false,
      info_only: false,
    },
  },
  view_summary: {
    divergence: {
      horizon: 20,
      n: 1,
      hits: 0,
      misses: 0,
      invalidated: 1,
      pending: 0,
      win_rate: 0,
      win_rate_ci_low: 0,
      win_rate_ci_high: 0.8,
      expectancy_pct: -2.8,
      baseline_excess_pct: -3.0,
      baseline_excess_ci_low: -5.2,
      baseline_excess_ci_high: -0.8,
      ci_low: -5.0,
      ci_high: -1.0,
      invalidation_rate: 1,
      avg_mfe_pct: 2.1,
      avg_mae_pct: -3.5,
      low_sample: true,
      edge_status: 'unproven',
      market_edge_status: 'unproven',
      profit_status: 'unproven',
      actionable: false,
      info_only: false,
    },
  },
  similar_summary: {
    divergence: {
      horizon: 20,
      n: 45,
      hits: 22,
      misses: 17,
      invalidated: 6,
      pending: 2,
      win_rate: 0.489,
      win_rate_ci_low: 0.35,
      win_rate_ci_high: 0.63,
      expectancy_pct: 0.1,
      baseline_excess_pct: -0.1,
      baseline_excess_ci_low: -0.9,
      baseline_excess_ci_high: 0.7,
      ci_low: -0.9,
      ci_high: 0.7,
      invalidation_rate: 0.133,
      avg_mfe_pct: 3.8,
      avg_mae_pct: -2.9,
      low_sample: false,
      edge_status: 'unproven',
      market_edge_status: 'unproven',
      profit_status: 'unproven',
      actionable: false,
      info_only: false,
      matched_keys: { sub_type: 'hidden', grade: 'neutral' },
    },
  },
};

describe('SignalAuditPanel', () => {
  it('badges chart signal layers with the edge-gate status of the detector and its no_edge strategies (#186)', () => {
    const gated = HYDRATED_DETECTORS.map((detector) => ({
      ...detector,
      edgeStatus: 'no_edge' as const,
      strategies: detector.strategies.map((strategy) => ({
        ...strategy,
        edge_status: strategy.id === 'BULLISH_CONFIRMED' ? ('unproven' as const) : ('no_edge' as const),
      })),
    }));
    render(
      <SignalAuditPanel
        symbol="BBNI"
        detectors={gated}
        histLayers={['divergence']}
        horizon={20}
        selectedSignalId={null}
        history={EMPTY_HISTORY}
        onHistLayersChange={vi.fn()}
        onHorizonChange={vi.fn()}
        onClearSelectedSignal={vi.fn()}
      />,
    );

    // Detector-level labels from GET /detectors are pooled across markets, so they say so.
    expect(screen.getAllByText('No edge · all markets').length).toBe(2);
    expect(screen.getByTestId('audit-no-edge-divergence')).toHaveTextContent(/Bullish Aggressive, Bullish Emerging/i);
  });

  it('renders no edge-status badge on layers when the backend reports none', () => {
    render(
      <SignalAuditPanel
        symbol="BBNI"
        detectors={HYDRATED_DETECTORS}
        histLayers={['divergence']}
        horizon={20}
        selectedSignalId={null}
        history={EMPTY_HISTORY}
        onHistLayersChange={vi.fn()}
        onHorizonChange={vi.fn()}
        onClearSelectedSignal={vi.fn()}
      />,
    );
    expect(document.querySelector('[data-edge-status]')).toBeNull();
  });

  it('renders empty pre-backfill state cleanly with low sample badge', () => {
    render(
      <SignalAuditPanel
        symbol="BBNI"
        detectors={HYDRATED_DETECTORS}
        histLayers={['divergence']}
        horizon={20}
        selectedSignalId={null}
        history={EMPTY_HISTORY}
        onHistLayersChange={vi.fn()}
        onHorizonChange={vi.fn()}
        onClearSelectedSignal={vi.fn()}
      />,
    );

    expect(screen.getByText(/No historical signals recorded yet at \+20d/i)).toBeInTheDocument();
    expect(screen.getByText('Low sample')).toBeInTheDocument();
    expect(screen.getByText('Experimental')).toBeInTheDocument();
    expect(screen.getByText(/Bullish Aggressive, Bullish Emerging/i)).toBeInTheDocument();
    expect(screen.getByText(/No measurable edge/i)).toBeInTheDocument();
  });

  it('shows raw counts on low sample, honest wording, and pinned signal multi-horizon net/raw returns', async () => {
    const user = userEvent.setup();
    render(
      <SignalAuditPanel
        symbol="BBNI"
        detectors={HYDRATED_DETECTORS}
        histLayers={['divergence']}
        horizon={20}
        selectedSignalId="102"
        history={LOW_SAMPLE_HISTORY}
        selectedEvent={SAMPLE_EVENT}
        onHistLayersChange={vi.fn()}
        onHorizonChange={vi.fn()}
        onSelectSignal={vi.fn()}
        onClearSelectedSignal={vi.fn()}
      />,
    );

    // Pinned inspector shows net and raw returns plus invalidation bar note
    expect(screen.getByTestId('signal-inspector')).toBeInTheDocument();
    expect(screen.getByText('-2.8%')).toBeInTheDocument();
    expect(screen.getByText('-2.4%')).toBeInTheDocument();
    expect(screen.getByText(/Invalidated on bar \+14/i)).toBeInTheDocument();

    // "Log as paper trade" opens the journal with this signal prefilled (#191, #305)
    const logTrade = screen.getByRole('link', { name: /Log as paper trade/ });
    const href = new URL(logTrade.getAttribute('href') ?? '', 'http://x');
    expect(href.pathname).toBe('/journal');
    expect(href.searchParams.get('paper')).toBe('1');
    expect(href.searchParams.get('symbol')).toBe('BBNI');
    expect(href.searchParams.get('signal_event_id')).toBe(String(SAMPLE_EVENT.id));
    expect(href.searchParams.get('signal_date')).toBe(SAMPLE_EVENT.signal_date.slice(0, 10));
    expect(href.searchParams.get('horizon')).toBeTruthy();
    expect(href.searchParams.get('entry_price')).toBeNull();

    // View summary has low sample (n=1) and negative CI wording
    expect(screen.getByText('Low sample (n=1)')).toBeInTheDocument();
    expect(screen.getByText('0 / 1')).toBeInTheDocument();
    expect(screen.getByText('Worse than random days')).toBeInTheDocument();

    // Switch to Similar setups tab
    await user.click(screen.getByRole('tab', { name: 'Similar setups' }));
    expect(screen.getByText('48.9%')).toBeInTheDocument();
    expect(screen.getByText('sub_type: hidden')).toBeInTheDocument();
  });

  it('says which scope each number comes from (#323)', async () => {
    const user = userEvent.setup();
    render(
      <SignalAuditPanel
        symbol="BBNI"
        homeIndex="jci"
        detectors={HYDRATED_DETECTORS}
        histLayers={['divergence']}
        horizon={20}
        selectedSignalId={null}
        history={LOW_SAMPLE_HISTORY}
        onHistLayersChange={vi.fn()}
        onHorizonChange={vi.fn()}
        onClearSelectedSignal={vi.fn()}
      />,
    );

    // GET /detectors track record is pooled across markets.
    expect(screen.getByText(/^Track record \(\+20d, all markets\):/)).toBeInTheDocument();
    // "This ticker" summaries are the ticker's own signals.
    expect(document.querySelector('[data-stats-scope="ticker"]')).toHaveTextContent('This ticker');
    // Similar-setup summaries come from the ticker's home index.
    await user.click(screen.getByRole('tab', { name: 'Similar setups' }));
    expect(document.querySelector('[data-stats-scope="index"]')).toHaveTextContent('JCI only');
  });

  it('shows bullish and bearish market ratings separately for two-way detectors and labels pinned ratings as Strategy rating (#351, #353)', () => {
    const twoWayDetectors = [
      {
        ...HYDRATED_DETECTORS[0],
        id: 'volatility_squeeze',
        label: 'Volatility squeeze',
        strategies: [
          {
            id: 'release',
            maturity: 'experimental' as const,
            edge_status: 'edge' as const,
            track_record: null,
            market_ratings: [
              {
                rating_market: 'IDX',
                rating_market_label: 'IDX',
                direction: 'bullish' as const,
                horizon_bars: 20,
                sample_count: 8055,
                inactive_ticker_count: 0,
                provisional_close_count: 0,
                block_count: 71,
                block_unit: 'month' as const,
                avg_net_return_pct: 4.27,
                net_ci_low: 1.86,
                net_ci_high: 6.69,
                avg_excess_return_pct: 2.83,
                excess_ci_low: 0.12,
                excess_ci_high: 5.53,
                stock_avg_return_pct: 4.65,
                market_edge_status: 'edge' as const,
                profit_status: 'profitable' as const,
                actionable: true,
                info_only: false,
              },
              {
                rating_market: 'IDX',
                rating_market_label: 'IDX',
                direction: 'bearish' as const,
                horizon_bars: 20,
                sample_count: 9236,
                inactive_ticker_count: 3,
                provisional_close_count: 2,
                block_count: 70,
                block_unit: 'month' as const,
                avg_net_return_pct: -0.37,
                net_ci_low: -1.86,
                net_ci_high: 1.12,
                avg_excess_return_pct: 1.89,
                excess_ci_low: 0.26,
                excess_ci_high: 3.52,
                stock_avg_return_pct: 0.08,
                market_edge_status: 'edge' as const,
                profit_status: 'unproven' as const,
                actionable: false,
                info_only: false,
              },
            ],
          },
        ],
      },
    ];

    render(
      <SignalAuditPanel
        symbol="BBCA"
        homeIndex="JCI"
        detectors={twoWayDetectors}
        histLayers={['volatility_squeeze']}
        horizon={20}
        selectedSignalId="102"
        history={LOW_SAMPLE_HISTORY}
        selectedEvent={{
          ...SAMPLE_EVENT,
          direction: 'bearish',
          market_edge_status: 'edge',
          profit_status: 'losing',
          actionable: false,
          info_only: false,
          rating_market: 'IDX',
          rating_market_label: 'IDX',
          stock_avg_return_pct: 2.2,
        }}
        onHistLayersChange={vi.fn()}
        onHorizonChange={vi.fn()}
        onClearSelectedSignal={vi.fn()}
      />,
    );

    const ratingsList = screen.getByTestId('detector-market-ratings-volatility_squeeze');
    expect(ratingsList).toHaveTextContent('Release · bullish');
    expect(ratingsList).toHaveTextContent('Beats random and profitable');
    expect(ratingsList).toHaveTextContent('Release · bearish');
    expect(ratingsList).toHaveTextContent('Beats random entries, profit not proven');
    expect(ratingsList).toHaveTextContent('stock avg +0.08%');
    // #355: coverage line per rating; "current listings only" only while the inactive count is 0.
    const coverage = screen.getAllByTestId('market-rating-coverage');
    expect(coverage).toHaveLength(2);
    const texts = coverage.map((c) => c.textContent ?? '');
    expect(texts.filter((t) => t.includes('Current listings only'))).toHaveLength(1);
    const departed = coverage.find((c) => c.textContent?.includes('departed'))!;
    expect(departed).toHaveTextContent(
      'Includes 3 departed stocks; 2 open signals closed provisionally because the stock stopped trading',
    );
    expect(departed).not.toHaveTextContent('Current listings only');

    const pinnedRating = screen.getByTestId('pinned-strategy-rating');
    expect(pinnedRating).toHaveTextContent('Strategy rating (IDX):');
    expect(pinnedRating).toHaveTextContent('Loses less than random');
    expect(pinnedRating).toHaveTextContent('stock avg +2.20%');
    expect(screen.queryByTestId('detector-rating-horizon-volatility_squeeze')).not.toBeInTheDocument();
  });

  it('labels the detector list ratings as "20-bar rating" when 5 or 10 bars is selected and omits strategy rating when rating_market is null', () => {
    const twoWayDetectors = [
      {
        ...HYDRATED_DETECTORS[0],
        id: 'volatility_squeeze',
        label: 'Volatility squeeze',
        strategies: [
          {
            id: 'release',
            maturity: 'experimental' as const,
            edge_status: 'edge' as const,
            track_record: null,
            market_ratings: [
              {
                rating_market: 'IDX',
                rating_market_label: 'IDX',
                direction: 'bullish' as const,
                horizon_bars: 20,
                sample_count: 8055,
                block_count: 71,
                block_unit: 'month' as const,
                avg_net_return_pct: 4.27,
                net_ci_low: 1.86,
                net_ci_high: 6.69,
                avg_excess_return_pct: 2.83,
                excess_ci_low: 0.12,
                excess_ci_high: 5.53,
                stock_avg_return_pct: 4.65,
                market_edge_status: 'edge' as const,
                profit_status: 'profitable' as const,
                actionable: true,
                info_only: false,
              },
            ],
          },
        ],
      },
    ];

    render(
      <SignalAuditPanel
        symbol="BBCA"
        homeIndex="JCI"
        detectors={twoWayDetectors}
        histLayers={['volatility_squeeze']}
        horizon={10}
        selectedSignalId="102"
        history={LOW_SAMPLE_HISTORY}
        selectedEvent={{
          ...SAMPLE_EVENT,
          rating_market: null,
          market_edge_status: 'unproven',
          profit_status: 'unproven',
          actionable: false,
          info_only: false,
        }}
        onHistLayersChange={vi.fn()}
        onHorizonChange={vi.fn()}
        onClearSelectedSignal={vi.fn()}
      />,
    );

    expect(screen.getByTestId('detector-rating-horizon-volatility_squeeze')).toHaveTextContent('20-bar rating');
    expect(screen.queryByTestId('pinned-strategy-rating')).not.toBeInTheDocument();
  });

  it('shows stock average move on a bearish similar-setups strategy rating (#351)', async () => {
    const user = userEvent.setup();
    render(
      <SignalAuditPanel
        symbol="BBCA"
        homeIndex="JCI"
        detectors={HYDRATED_DETECTORS}
        histLayers={['divergence']}
        horizon={20}
        selectedSignalId={null}
        history={{
          ...LOW_SAMPLE_HISTORY,
          events: [{ ...SAMPLE_EVENT, direction: 'bearish' }],
          similar_summary: {
            divergence: {
              ...LOW_SAMPLE_HISTORY.similar_summary.divergence,
              matched_keys: { direction: 'bearish', sub_type: 'regular' },
              rating_market: 'IDX',
              rating_market_label: 'IDX',
              market_edge_status: 'edge',
              profit_status: 'losing',
              actionable: false,
              info_only: false,
              stock_avg_return_pct: 2.2,
            },
          },
        }}
        onHistLayersChange={vi.fn()}
        onHorizonChange={vi.fn()}
        onClearSelectedSignal={vi.fn()}
      />,
    );

    await user.click(screen.getByRole('tab', { name: 'Similar setups' }));
    const similarRating = screen.getByTestId('similar-strategy-rating');
    expect(similarRating).toHaveTextContent('Strategy rating (IDX):');
    expect(similarRating).toHaveTextContent('Loses less than random');
    expect(similarRating).toHaveTextContent('stock avg +2.20%');
  });
});
