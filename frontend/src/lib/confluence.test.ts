import type { ConfluenceItem } from '@/types';
import { describe, expect, it } from 'vitest';
import {
  DEFAULT_CONFLUENCE_STATE,
  NO_PROVEN_SIGNAL_REASON,
  ZERO_FRESHNESS_NOTE,
  buildConfluenceSearchParams,
  describeMissing,
  describeSignalTiming,
  hasNoRankedRows,
  hasZeroFreshnessOnly,
  noProvenEdge,
  noRankedSignalsHeading,
  nothingActionableHeading,
  parseConfluenceUrlState,
  groupByMarketWideMove,
  marketWideNote,
  strategyLabel,
  toConfluenceParams,
} from './confluence';

const parse = (query: string) => {
  const params = new URLSearchParams(query);
  return parseConfluenceUrlState((key) => params.get(key));
};

describe('confluence URL state', () => {
  it('defaults to bullish, all indexes, no minimum, no experimental, first page', () => {
    expect(parse('')).toEqual(DEFAULT_CONFLUENCE_STATE);
    expect(buildConfluenceSearchParams(DEFAULT_CONFLUENCE_STATE)).toBe('');
  });

  it('round-trips every filter under the API parameter names', () => {
    const query =
      'direction=bearish&index_code=LQ45&min_traded_value=10000000000&include_experimental=true&actionable_only=true&group=market_wide&page=2';
    const state = parse(query);
    expect(state).toEqual({
      direction: 'bearish',
      index: 'LQ45',
      minTradedValue: 1e10,
      includeExperimental: true,
      actionableOnly: true,
      groupMarketWide: true,
      page: 1,
    });
    expect(buildConfluenceSearchParams(state)).toBe(query);
  });

  it('ignores bad values instead of sending them', () => {
    expect(parse('direction=sideways&min_traded_value=-5&page=0')).toEqual(DEFAULT_CONFLUENCE_STATE);
    expect(parse('min_traded_value=abc').minTradedValue).toBeNull();
  });

  it('builds API params with a 50-row page and forwards actionable_only to the server', () => {
    expect(toConfluenceParams({ ...DEFAULT_CONFLUENCE_STATE, page: 2 })).toEqual({
      direction: 'bullish',
      index_code: undefined,
      min_traded_value: undefined,
      include_experimental: undefined,
      actionable_only: undefined,
      limit: 50,
      offset: 100,
    });
    expect(toConfluenceParams({ ...DEFAULT_CONFLUENCE_STATE, actionableOnly: true })).toEqual({
      direction: 'bullish',
      index_code: undefined,
      min_traded_value: undefined,
      include_experimental: undefined,
      actionable_only: true,
      limit: 50,
      offset: 0,
    });
  });
});

describe('confluence copy', () => {
  it('describes missing inputs, timing and strategies in plain words', () => {
    expect(describeMissing(['liquidity', 'roe', 'pbv', 'other_field'])).toEqual([
      '20-day median traded value',
      'ROE',
      'P/BV',
      'other field',
    ]);
    expect(describeSignalTiming({ age_bars: 1, edge_window_bars: null })).toBe('1 bar old · no edge window');
    expect(describeSignalTiming({ age_bars: 3, edge_window_bars: 20 })).toBe('3 bars old · edge window 20 bars');
    expect(strategyLabel('BULLISH_CONFIRMED')).toBe('bullish confirmed');
  });

  it('spots a page where no row gets edge credit', () => {
    expect(noProvenEdge([{ components: { edge: 0 } }, { components: { edge: 0 } }])).toBe(true);
    expect(noProvenEdge([{ components: { edge: 0 } }, { components: { edge: 0.4 } }])).toBe(false);
  });

  it('detects when the current view has no ranked rows and formats the heading (#337, #341)', () => {
    expect(hasNoRankedRows([], 0)).toBe(true);
    expect(hasNoRankedRows([], 2)).toBe(true);
    expect(
      hasNoRankedRows(
        [
          { score_reason: NO_PROVEN_SIGNAL_REASON, actionable: false },
          { score_reason: NO_PROVEN_SIGNAL_REASON, actionable: false },
        ],
        0,
      ),
    ).toBe(true);
    expect(
      hasNoRankedRows(
        [
          { score_reason: 'ranking not validated', actionable: false },
          { score_reason: NO_PROVEN_SIGNAL_REASON, actionable: false },
        ],
        0,
      ),
    ).toBe(false);
    // An actionable row is never treated as "no proven signal" even if legacy score_reason says so (#351).
    expect(hasNoRankedRows([{ score_reason: NO_PROVEN_SIGNAL_REASON, actionable: true }], 0)).toBe(false);
    // Page 2+ can contain trailing no-proven-signal rows even when page 1 had ranked rows.
    expect(hasNoRankedRows([{ score_reason: NO_PROVEN_SIGNAL_REASON, actionable: false }], 1)).toBe(false);

    expect(noRankedSignalsHeading('LQ45')).toBe('No ranked signals on LQ45 right now');
    expect(noRankedSignalsHeading('')).toBe('No ranked signals right now');
    expect(nothingActionableHeading('LQ45')).toBe('Nothing actionable on LQ45 today');
    expect(nothingActionableHeading('')).toBe('Nothing actionable today');
  });

  it('shows the zero-freshness note only for ranked rows where no signal in the requested direction has a decay window (#331, #336, #341)', () => {
    const baseComponents = { edge: 0, agreement: 1, freshness: 0, liquidity: 1, fundamentals: 0.5 };
    const noWindow = {
      event_id: 1,
      detector_id: 'divergence',
      detector_version: '1.0.0',
      strategy_id: 'BULLISH_CONFIRMED',
      direction: 'bullish' as const,
      sub_type: 'regular',
      signal_date: '2026-12-08',
      age_bars: 2,
      edge_status: 'unproven' as const,
      edge_window_bars: null,
      half_edge_bars: null,
      market_edge_status: 'unproven' as const,
      profit_status: 'unproven' as const,
      actionable: false,
      info_only: false,
      same_day_count: 1,
      same_day_share: 0.001,
      market_wide: false,
    };
    const withWindow = { ...noWindow, event_id: 2, edge_window_bars: 20, half_edge_bars: 10 };
    const oppositeWithWindow = {
      ...noWindow,
      event_id: 3,
      strategy_id: 'BEARISH_CONFIRMED',
      direction: 'bearish' as const,
      edge_window_bars: 20,
      half_edge_bars: 10,
    };

    expect(ZERO_FRESHNESS_NOTE).toBe('Freshness 0: no signal has an edge window.');
    expect(
      hasZeroFreshnessOnly(
        { score_reason: 'ranking not validated', components: baseComponents, signals: [noWindow] },
        'bullish',
      ),
    ).toBe(true);
    expect(
      hasZeroFreshnessOnly(
        { score_reason: NO_PROVEN_SIGNAL_REASON, components: baseComponents, signals: [noWindow] },
        'bullish',
      ),
    ).toBe(false);
    expect(
      hasZeroFreshnessOnly(
        { score_reason: 'ranking not validated', components: baseComponents, signals: [noWindow, withWindow] },
        'bullish',
      ),
    ).toBe(false);
    // Mixed-direction row (#336, e.g. IEF/EIDO bullish): opposite-direction decay window does not hide the note.
    expect(
      hasZeroFreshnessOnly(
        { score_reason: 'ranking not validated', components: baseComponents, signals: [noWindow, oppositeWithWindow] },
        'bullish',
      ),
    ).toBe(true);
    // In the opposite direction, that same decay window does count, so the note stays hidden.
    expect(
      hasZeroFreshnessOnly(
        { score_reason: 'ranking not validated', components: baseComponents, signals: [noWindow, oppositeWithWindow] },
        'bearish',
      ),
    ).toBe(false);
    expect(
      hasZeroFreshnessOnly(
        {
          score_reason: 'ranking not validated',
          components: { ...baseComponents, freshness: 0.85 },
          signals: [withWindow],
        },
        'bullish',
      ),
    ).toBe(false);
  });
});

describe('market-wide moves (#354)', () => {
  const move = {
    detector_id: 'triangle',
    direction: 'bearish' as const,
    signal_date: '2026-12-10',
    same_day_count: 57,
    same_day_share: 0.11,
  };
  const row = (symbol: string, market_wide_move: typeof move | null, rating_market = 'US') =>
    ({ symbol, rating_market, market_wide_move }) as ConfluenceItem;

  it('groups by market, detector, direction and date, keeping server ranks', () => {
    const { groups, others } = groupByMarketWideMove(
      [
        row('A', move),
        row('B', null),
        row('C', { ...move, signal_date: '2026-12-15' }),
        row('D', move),
        row('E', move, 'IDX'),
      ],
      50,
    );
    expect(groups.map((g) => g.rows.map((r) => [r.item.symbol, r.rank]))).toEqual([
      [
        ['A', 51],
        ['D', 54],
      ],
      [['C', 53]],
      [['E', 55]],
    ]);
    expect(others.map((r) => r.rank)).toEqual([52]);
  });

  it('words the note by market', () => {
    expect(marketWideNote(57, 'US')).toBe('Part of a market-wide move (57 stocks)');
    expect(marketWideNote(12, 'US_ETF')).toBe('Part of a market-wide move (12 ETFs)');
  });

  it('keeps grouping in the URL and out of the API request', () => {
    const state = parse('group=market_wide');
    expect(state.groupMarketWide).toBe(true);
    expect(buildConfluenceSearchParams(state)).toBe('group=market_wide');
    expect(toConfluenceParams(state)).toEqual(toConfluenceParams(DEFAULT_CONFLUENCE_STATE));
  });
});
