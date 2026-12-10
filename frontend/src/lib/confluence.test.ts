import { describe, expect, it } from 'vitest';
import {
  CONFLUENCE_COMPONENTS,
  DEFAULT_CONFLUENCE_STATE,
  buildConfluenceSearchParams,
  describeMissing,
  describeSignalTiming,
  noProvenEdge,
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
});
