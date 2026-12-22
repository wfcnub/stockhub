import { describe, expect, it } from 'vitest';
import type { AuditStats, SignalHistoryEvent } from '@/types';
import type { DetectorRegistryEntry } from '@/lib/chartPageState';
import { CHART_DETECTOR_REGISTRY } from '@/lib/chartPageState';
import {
  EDGE_STATUS_COPY,
  STATS_NUMBER_LOCALE,
  formatEdgeExpectancy,
  formatRatePct,
  formatStatCount,
  applyEdgeGate,
  applyScreenerRatingFilter,
  collectDetectorMarketRatings,
  describeMarketRating,
  formatActionableSummary,
  formatStockAvgMove,
  isEdgeGated,
  describeStatsScope,
  resolveTickerEdgeStatus,
  statsScopeFromApi,
  toEdgeStatus,
  buildSignalMarkers,
  describeTrackRecordEdge,
  formatCompactEdgeCell,
  findEventForChartInteraction,
  formatSignedPct,
  formatWinRateDisplay,
  describeTrackRecordCoverage,
} from './signalAudit';

function makeStats(overrides: Partial<AuditStats> = {}): AuditStats {
  return {
    horizon: 20,
    n: 40,
    hits: 24,
    misses: 12,
    invalidated: 4,
    pending: 1,
    win_rate: 0.6,
    win_rate_ci_low: 0.44,
    win_rate_ci_high: 0.74,
    expectancy_pct: 1.2,
    baseline_excess_pct: 0.5,
    baseline_excess_ci_low: -0.3,
    baseline_excess_ci_high: 1.3,
    ci_low: -0.4,
    ci_high: 1.4,
    invalidation_rate: 0.1,
    avg_mfe_pct: 4.5,
    avg_mae_pct: -2.1,
    low_sample: false,
    edge_status: 'unproven',
    market_edge_status: 'unproven',
    profit_status: 'unproven',
    actionable: false,
    info_only: false,
    ...overrides,
  };
}

describe('formatWinRateDisplay', () => {
  it('shows raw hit/n counts and lowSample flag when n < 30', () => {
    const res = formatWinRateDisplay(makeStats({ n: 12, hits: 7, misses: 4, invalidated: 1, low_sample: true }));
    expect(res.lowSample).toBe(true);
    expect(res.primary).toBe('7 / 12');
  });

  it('shows percentage win rate when n >= 30', () => {
    const res = formatWinRateDisplay(makeStats({ n: 40, hits: 24, win_rate: 0.6, low_sample: false }));
    expect(res.lowSample).toBe(false);
    expect(res.primary).toBe('60.0%');
  });

  it('handles empty pre-backfill state cleanly', () => {
    const res = formatWinRateDisplay(
      makeStats({ n: 0, hits: 0, misses: 0, invalidated: 0, pending: 0, win_rate: null, low_sample: true }),
    );
    expect(res.primary).toBe('0 / 0');
    expect(res.secondary).toBe('No resolved signals');
  });
});

describe('describeTrackRecordEdge', () => {
  it('phrases CI crossing 0 honestly as no measurable edge', () => {
    const desc = describeTrackRecordEdge(
      makeStats({ baseline_excess_pct: 0.25, baseline_excess_ci_low: -0.8, baseline_excess_ci_high: 1.3 }),
    );
    expect(desc.verdict).toBe('neutral');
    expect(desc.label).toBe('No measurable edge');
    expect(desc.detail).toContain('+0.25% vs random');
  });

  it('phrases CI below 0 honestly as worse than random days', () => {
    const desc = describeTrackRecordEdge(
      makeStats({ baseline_excess_pct: -1.35, baseline_excess_ci_low: -2.1, baseline_excess_ci_high: -0.6 }),
    );
    expect(desc.verdict).toBe('negative');
    expect(desc.label).toBe('Worse than random days');
  });

  // Each case: excess range, net range, expected verdict and label (#351).
  it.each([
    ['both ranges above 0', [0.9, 3.3], [0.4, 2.8], 'positive', 'Outperforms random days'],
    ['excess above 0, net crosses 0', [0.9, 3.3], [-0.4, 1.4], 'neutral', 'Beats random entries, profit not proven'],
    ['excess above 0, net below 0', [0.71, 1.15], [-1.53, -1.28], 'neutral', 'Loses less than random'],
    ['excess below 0, net above 0', [-0.55, -0.25], [0.51, 0.75], 'negative', 'Worse than random days'],
    ['excess crosses 0, net above 0', [-0.2, 0.3], [0.51, 0.75], 'neutral', 'No measurable edge'],
    ['excess crosses 0, net below 0', [-0.2, 0.3], [-1.5, -1.2], 'neutral', 'No measurable edge'],
  ] as const)('takes the verdict from the excess range: %s', (_name, excess, net, verdict, label) => {
    const stats = makeStats({
      baseline_excess_pct: (excess[0] + excess[1]) / 2,
      baseline_excess_ci_low: excess[0],
      baseline_excess_ci_high: excess[1],
      ci_low: net[0],
      ci_high: net[1],
    });
    const desc = describeTrackRecordEdge(stats);
    expect(desc).toMatchObject({ verdict, label });
    expect(desc.detail).toContain(`95% CI ${formatSignedPct(excess[0])} to ${formatSignedPct(excess[1])}`);
    expect(formatCompactEdgeCell(stats)).toMatchObject({ verdict, secondary: label });
  });

  it('shows no range and no verdict when the API sends no excess range', () => {
    const desc = describeTrackRecordEdge(
      makeStats({ baseline_excess_ci_low: null, baseline_excess_ci_high: null, ci_low: 0.9, ci_high: 3.3 }),
    );
    expect(desc).toEqual({ verdict: 'neutral', label: 'No measurable edge', detail: '+0.50% vs random (n=40)' });
  });

  it('handles null or empty stats', () => {
    expect(describeTrackRecordEdge(null).label).toBe('No resolved sample yet');
    expect(describeTrackRecordEdge(makeStats({ n: 0, baseline_excess_pct: null })).label).toBe(
      'No resolved sample yet',
    );
  });
});

describe('buildSignalMarkers & chart interaction lookup', () => {
  const events: SignalHistoryEvent[] = [
    {
      id: 2,
      detector_id: 'divergence',
      detector_version: '1.0.0',
      signal_date: '2026-03-10',
      direction: 'bullish',
      sub_type: 'hidden',
      entry_price: 9100,
      invalidation_level: 8900,
      target_level: null,
      bucket: { sub_type: 'hidden', grade: 'neutral' },
      geometry: {},
      context: {},
      maturity: 'experimental',
      outcomes: {
        '20': {
          status: 'invalidated',
          raw_return_pct: -2.0,
          net_return_pct: -2.4,
          exit_return_pct: -2.4,
          exit_bar: 20,
          fee_bps: 40,
          mfe_pct: 0.4,
          mae_pct: -3.0,
          bars_to_invalidation: 4,
          target_hit: null,
          bars_to_target: null,
        },
      },
      market_edge_status: 'unproven',
      profit_status: 'unproven',
      actionable: false,
      info_only: false,
    },
    {
      id: 1,
      detector_id: 'triangle',
      detector_version: '1.0.0',
      signal_date: '2026-03-02',
      direction: 'bullish',
      sub_type: 'symmetrical',
      entry_price: 8900,
      invalidation_level: 8700,
      target_level: 9500,
      bucket: { direction: 'bullish' },
      geometry: {},
      context: {},
      maturity: 'stable',
      outcomes: {
        '20': {
          status: 'hit',
          raw_return_pct: 4.4,
          net_return_pct: 4.0,
          exit_return_pct: 4.0,
          exit_bar: 20,
          fee_bps: 40,
          mfe_pct: 5.0,
          mae_pct: -0.5,
          bars_to_invalidation: null,
          target_hit: true,
          bars_to_target: 12,
        },
      },
      market_edge_status: 'unproven',
      profit_status: 'unproven',
      actionable: false,
      info_only: false,
    },
  ];

  it('sorts markers ascending by date and maps hit/invalidated shapes & colors', () => {
    const markers = buildSignalMarkers(events, 20, {
      positive: '#16a34a',
      negative: '#dc2626',
      signalPending: '#d97706',
      muted: '#6b7280',
    });

    expect(markers).toHaveLength(2);
    expect(markers[0]).toMatchObject({ id: 'sig-1', time: '2026-03-02', shape: 'arrowUp', color: '#16a34a' });
    expect(markers[1]).toMatchObject({ id: 'sig-2', time: '2026-03-10', shape: 'square', color: '#d97706', text: '✕' });
  });

  it('matches hovered/clicked events by marker id first, then by bar date', () => {
    expect(findEventForChartInteraction(events, 'sig-1', '2026-03-10')?.id).toBe(1);
    expect(findEventForChartInteraction(events, undefined, '2026-03-10')?.id).toBe(2);
    expect(findEventForChartInteraction(events, undefined, '2026-01-01')).toBeNull();
  });

  it('formats signed percentages safely', () => {
    expect(formatSignedPct(3.456)).toBe('+3.46%');
    expect(formatSignedPct(-1.2)).toBe('-1.20%');
    expect(formatSignedPct(null)).toBe('—');
  });
});

describe('edge gate (#186)', () => {
  const registry: DetectorRegistryEntry[] = [
    {
      ...CHART_DETECTOR_REGISTRY[0],
      edgeStatus: 'no_edge',
      strategies: [
        { id: 'BULLISH_CONFIRMED', maturity: 'experimental', edge_status: 'unproven', track_record: null },
        { id: 'BULLISH_AGGRESSIVE', maturity: 'experimental', edge_status: 'no_edge', track_record: null },
        // No edge_status: older backends omit it, so the detector status must win.
        {
          id: 'BULLISH_EMERGING',
          maturity: 'experimental',
          track_record: null,
        } as unknown as DetectorRegistryEntry['strategies'][number],
      ],
    },
    { ...CHART_DETECTOR_REGISTRY[1], edgeStatus: 'edge' },
  ];

  it('narrows only the three known statuses', () => {
    expect(toEdgeStatus('edge')).toBe('edge');
    expect(toEdgeStatus('no_edge')).toBe('no_edge');
    expect(toEdgeStatus('unproven')).toBe('unproven');
    expect(toEdgeStatus('EDGE')).toBeNull();
    expect(toEdgeStatus(undefined)).toBeNull();
    expect(toEdgeStatus(null)).toBeNull();
  });

  it('reads only the row status, never the pooled strategy or detector label (#323)', () => {
    expect(resolveTickerEdgeStatus('edge')).toBe('edge');
    expect(resolveTickerEdgeStatus('unproven')).toBe('unproven');
    // The registry here says no_edge for BULLISH_AGGRESSIVE (all markets); a row without a status stays unknown.
    expect(registry.find((d) => d.id === 'divergence')?.edgeStatus).toBe('no_edge');
    expect(resolveTickerEdgeStatus(undefined)).toBeNull();
    expect(resolveTickerEdgeStatus(null)).toBeNull();
    expect(resolveTickerEdgeStatus('EDGE')).toBeNull();
    expect(isEdgeGated(resolveTickerEdgeStatus(undefined))).toBe(false);
  });

  it('names the scope a number comes from (#323)', () => {
    expect(statsScopeFromApi('ALL')).toEqual({ kind: 'all' });
    expect(statsScopeFromApi('jci')).toEqual({ kind: 'index', code: 'JCI' });
    expect(statsScopeFromApi(undefined)).toBeNull();
    expect(describeStatsScope({ kind: 'all' }).label).toBe('All markets');
    expect(describeStatsScope({ kind: 'all' }).hint).toMatch(/IDX and US ETFs/);
    expect(describeStatsScope({ kind: 'index', code: 'US_ETF' }).label).toBe('US_ETF only');
    expect(describeStatsScope({ kind: 'index', code: null }).label).toBe('Home index');
    expect(describeStatsScope({ kind: 'ticker' }).label).toBe('This ticker');
  });

  it('hides only no_edge rows by default and shows every state when opted in', () => {
    const rows = [
      { id: 'a', status: 'edge' as const },
      { id: 'b', status: 'no_edge' as const },
      { id: 'c', status: 'unproven' as const },
      { id: 'd', status: null },
    ];
    const gated = applyEdgeGate(rows, false, (row) => row.status);
    expect(gated.visible.map((row) => row.id)).toEqual(['a', 'c', 'd']);
    expect(gated.hiddenCount).toBe(1);

    const open = applyEdgeGate(rows, true, (row) => row.status);
    expect(open.visible.map((row) => row.id)).toEqual(['a', 'b', 'c', 'd']);
    expect(open.hiddenCount).toBe(0);
  });
});

describe('edge label and absolute expectancy (#302)', () => {
  it('calls a passing gate "Beats random entry"', () => {
    expect(EDGE_STATUS_COPY.edge.label).toBe('Beats random entry');
    expect(EDGE_STATUS_COPY.no_edge.label).toBe('No edge');
  });

  it('writes the expectancy next to the label, or nothing when unknown', () => {
    expect(formatEdgeExpectancy(0.84)).toBe('avg +0.84%');
    expect(formatEdgeExpectancy(-1.5)).toBe('avg -1.50%');
    expect(formatEdgeExpectancy(null)).toBeNull();
    expect(formatEdgeExpectancy(Number.NaN)).toBeNull();
  });
});

describe('stats number locale (#303)', () => {
  it('writes counts and percentages in en on the Lab and Versions pages', () => {
    expect(STATS_NUMBER_LOCALE).toBe('en-US');
    expect(formatStatCount(20556)).toBe('20,556');
    expect(formatStatCount(1234567.4)).toBe('1,234,567');
    expect(formatStatCount(null)).toBe('—');
    expect(formatRatePct(0.449)).toBe('44.9%');
    expect(formatSignedPct(12.345)).toBe('+12.35%');
  });
});

describe('per-market, per-direction ratings (#351, #353)', () => {
  it('maps actionable, losing, unproven-profit, and 60-bar info-only ratings to Mirabel-approved labels and tones', () => {
    const actionable = describeMarketRating({
      market_edge_status: 'edge',
      profit_status: 'profitable',
      actionable: true,
      info_only: false,
      rating_market: 'IDX',
      rating_market_label: 'IDX',
      block_count: 71,
      block_unit: 'month',
    });
    expect(actionable?.label).toBe('Beats random and profitable');
    expect(actionable?.tone).toBe('positive');
    expect(actionable?.description).toContain('Rated on IDX (71 months).');

    const losing = describeMarketRating({
      market_edge_status: 'edge',
      profit_status: 'losing',
      actionable: false,
      info_only: false,
      rating_market: 'US_EQ',
      rating_market_label: 'US stocks',
    });
    expect(losing?.label).toBe('Loses less than random');
    expect(losing?.tone).toBe('neutral');

    const unprovenProfit = describeMarketRating({
      rating_market: 'IDX',
      market_edge_status: 'edge',
      profit_status: 'unproven',
      actionable: false,
      info_only: false,
    });
    expect(unprovenProfit?.label).toBe('Beats random entries, profit not proven');
    expect(unprovenProfit?.tone).toBe('neutral');

    const infoOnly60 = describeMarketRating({
      rating_market: 'IDX',
      market_edge_status: 'edge',
      profit_status: 'profitable',
      actionable: true,
      info_only: true,
    });
    expect(infoOnly60?.actionable).toBe(false);
    expect(infoOnly60?.tone).toBe('neutral');
    expect(infoOnly60?.label).toContain('(info only)');

    // Payloads without rating_market (e.g. /signals/summary, /signals/compare) are not market ratings.
    expect(
      describeMarketRating({
        rating_market: null,
        market_edge_status: 'unproven',
        profit_status: 'unproven',
        edge_status: 'no_edge',
        actionable: false,
        info_only: false,
      }),
    ).toBeNull();
  });

  it('formats the net/excess range and market signal count next to the positive badge', () => {
    expect(
      formatActionableSummary({
        rating_market: 'IDX',
        actionable: true,
        info_only: false,
        market_avg_net_return_pct: 4.27,
        net_ci_low: 1.86,
        net_ci_high: 6.69,
        market_avg_excess_return_pct: 2.83,
        market_excess_ci_low: 0.12,
        market_excess_ci_high: 5.53,
        market_sample_count: 8055,
      }),
    ).toBe('+4.3% after costs (range +1.9% to +6.7%), +2.8% vs random entries (range +0.1% to +5.5%), 8,055 signals');
    expect(
      formatActionableSummary({ rating_market: 'IDX', actionable: false, info_only: false, market_sample_count: 8055 }),
    ).toBeNull();
    expect(
      formatActionableSummary({ rating_market: 'IDX', actionable: true, info_only: true, market_sample_count: 8055 }),
    ).toBeNull();
    expect(
      formatActionableSummary({ rating_market: null, actionable: true, info_only: false, market_sample_count: 8055 }),
    ).toBeNull();
  });

  it('formats stock average move only for bearish signals', () => {
    expect(formatStockAvgMove(0.77, 'bearish')).toBe('stock avg +0.77%');
    expect(formatStockAvgMove(0.77, 'bullish')).toBeNull();
    expect(formatStockAvgMove(null, 'bearish')).toBeNull();
  });

  it('never lets legacy pooled no_edge hide a row that is actionable on its own market (#351)', () => {
    const rows = [
      { id: 'act-no-edge', edge_status: 'no_edge' as const, actionable: true },
      { id: 'plain-no-edge', edge_status: 'no_edge' as const, actionable: false },
      { id: 'unproven', edge_status: 'unproven' as const, actionable: false },
    ];

    const actionableOnly = applyScreenerRatingFilter(
      rows,
      { actionableOnly: true, showExperimental: false },
      { getLegacyEdgeStatus: (r) => r.edge_status, isActionable: (r) => r.actionable },
    );
    expect(actionableOnly.visible.map((r) => r.id)).toEqual(['act-no-edge']);

    const defaultView = applyScreenerRatingFilter(
      rows,
      { actionableOnly: false, showExperimental: false },
      { getLegacyEdgeStatus: (r) => r.edge_status, isActionable: (r) => r.actionable },
    );
    expect(defaultView.visible.map((r) => r.id)).toEqual(['act-no-edge', 'unproven']);
    expect(defaultView.hiddenCount).toBe(1);
  });

  it('collects bullish and bearish market ratings separately for two-way detectors (#353)', () => {
    const rows = collectDetectorMarketRatings(
      {
        strategies: [
          {
            id: 'release',
            maturity: 'experimental',
            edge_status: 'edge',
            track_record: null,
            market_ratings: [
              {
                rating_market: 'IDX',
                rating_market_label: 'IDX',
                direction: 'bullish',
                horizon_bars: 20,
                sample_count: 8055,
                block_count: 71,
                block_unit: 'month',
                avg_net_return_pct: 4.27,
                net_ci_low: 1.86,
                net_ci_high: 6.69,
                avg_excess_return_pct: 2.83,
                excess_ci_low: 0.12,
                excess_ci_high: 5.53,
                stock_avg_return_pct: 4.65,
                market_edge_status: 'edge',
                profit_status: 'profitable',
                actionable: true,
                info_only: false,
              },
              {
                rating_market: 'IDX',
                rating_market_label: 'IDX',
                direction: 'bearish',
                horizon_bars: 20,
                sample_count: 9236,
                block_count: 70,
                block_unit: 'month',
                avg_net_return_pct: -0.37,
                net_ci_low: -1.86,
                net_ci_high: 1.12,
                avg_excess_return_pct: 1.89,
                excess_ci_low: 0.26,
                excess_ci_high: 3.52,
                stock_avg_return_pct: 0.08,
                market_edge_status: 'edge',
                profit_status: 'unproven',
                actionable: false,
                info_only: false,
              },
            ],
          },
        ],
      },
      20,
    );
    expect(rows).toHaveLength(2);
    expect(rows.map((r) => r.rating.direction)).toEqual(['bearish', 'bullish']);
  });
});

describe('describeTrackRecordCoverage (#355)', () => {
  it('shows nothing while the counts are null (not rebuilt yet)', () => {
    expect(describeTrackRecordCoverage({ inactive: null, provisional: null })).toEqual({ note: null, text: null });
    expect(describeTrackRecordCoverage({})).toEqual({ note: null, text: null });
  });

  it('says current listings only when the inactive count is 0', () => {
    expect(describeTrackRecordCoverage({ inactive: 0, provisional: 0 })).toEqual({
      note: 'Current listings only',
      text: null,
    });
  });

  it('counts departed stocks and provisional closes without judging them', () => {
    const r = describeTrackRecordCoverage({ inactive: 1, provisional: 1 });
    expect(r.note).toBeNull();
    expect(r.text).toBe(
      'Includes 1 departed stock; 1 open signal closed provisionally because the stock stopped trading',
    );
    expect(r.text).not.toMatch(/proven|avoid/i);
  });
});
