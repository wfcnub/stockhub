import { describe, expect, it } from 'vitest';
import {
  CONFLUENCE_COMPONENTS,
  DEFAULT_CONFLUENCE_STATE,
  ZERO_FRESHNESS_NOTE,
  buildConfluenceSearchParams,
  describeMissing,
  describeSignalTiming,
  hasNoScoredRows,
  hasZeroFreshnessOnly,
  noProvenEdge,
  noProvenSignalsHeading,
  parseConfluenceUrlState,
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
    const query = 'direction=bearish&index_code=LQ45&min_traded_value=10000000000&include_experimental=true&page=2';
    const state = parse(query);
    expect(state).toEqual({
      direction: 'bearish',
      index: 'LQ45',
      minTradedValue: 1e10,
      includeExperimental: true,
      page: 1,
    });
    expect(buildConfluenceSearchParams(state)).toBe(query);
  });

  it('ignores bad values instead of sending them', () => {
    expect(parse('direction=sideways&min_traded_value=-5&page=0')).toEqual(DEFAULT_CONFLUENCE_STATE);
    expect(parse('min_traded_value=abc').minTradedValue).toBeNull();
  });

  it('builds API params with a 50-row page', () => {
    expect(toConfluenceParams({ ...DEFAULT_CONFLUENCE_STATE, page: 2 })).toEqual({
      direction: 'bullish',
      index_code: undefined,
      min_traded_value: undefined,
      include_experimental: undefined,
      limit: 50,
      offset: 100,
    });
  });
});

describe('confluence copy', () => {
  it('names the fifth component fundamentals, not quality', () => {
    expect(CONFLUENCE_COMPONENTS.map((c) => c.label)).toEqual([
      'Edge',
      'Agreement',
      'Freshness',
      'Liquidity',
      'Fundamentals',
    ]);
    expect(CONFLUENCE_COMPONENTS.find((c) => c.key === 'liquidity')?.description).toMatch(/20-day median/);
  });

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

  it('detects when the current view has no scored rows and formats the heading (#337)', () => {
    expect(hasNoScoredRows([], 0)).toBe(true);
    expect(hasNoScoredRows([], 2)).toBe(true);
    expect(hasNoScoredRows([{ score: null }, { score: null }], 0)).toBe(true);
    expect(hasNoScoredRows([{ score: 32.5 }, { score: null }], 0)).toBe(false);
    // Page 2+ can contain trailing null-scored rows even when page 1 had scored rows.
    expect(hasNoScoredRows([{ score: null }], 1)).toBe(false);

    expect(noProvenSignalsHeading('LQ45')).toBe('No proven signals on LQ45 right now');
    expect(noProvenSignalsHeading('')).toBe('No proven signals right now');
  });

  it('shows the zero-freshness note only for scored rows where no signal in the scored direction has a decay window (#331, #336)', () => {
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

    expect(ZERO_FRESHNESS_NOTE).toBe(
      'Freshness 0: no signal has a proven decay window; score uses agreement, liquidity and fundamentals only.',
    );
    expect(hasZeroFreshnessOnly({ score: 35, components: baseComponents, signals: [noWindow] }, 'bullish')).toBe(true);
    expect(hasZeroFreshnessOnly({ score: null, components: baseComponents, signals: [noWindow] }, 'bullish')).toBe(
      false,
    );
    expect(
      hasZeroFreshnessOnly({ score: 35, components: baseComponents, signals: [noWindow, withWindow] }, 'bullish'),
    ).toBe(false);
    // Mixed-direction row (#336, e.g. IEF/EIDO bullish): opposite-direction decay window does not hide the note.
    expect(
      hasZeroFreshnessOnly(
        { score: 35, components: baseComponents, signals: [noWindow, oppositeWithWindow] },
        'bullish',
      ),
    ).toBe(true);
    // In the opposite direction, that same decay window does count, so the note stays hidden.
    expect(
      hasZeroFreshnessOnly(
        { score: 35, components: baseComponents, signals: [noWindow, oppositeWithWindow] },
        'bearish',
      ),
    ).toBe(false);
    expect(
      hasZeroFreshnessOnly(
        { score: 52, components: { ...baseComponents, freshness: 0.85 }, signals: [withWindow] },
        'bullish',
      ),
    ).toBe(false);
  });
});
