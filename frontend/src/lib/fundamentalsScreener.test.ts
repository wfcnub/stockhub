import { describe, expect, it } from 'vitest';
import {
  DEFAULT_FUNDAMENTALS_FILTERS,
  EMPTY_RANGES,
  activeFilterCount,
  buildFundamentalsSearchParams,
  missingLabel,
  nextSort,
  parseFundamentalsUrlState,
  parseRangeInput,
  rangeProblem,
  toFundamentalsQueryParams,
} from './fundamentalsScreener';
import { ANY_MARKET } from './markets';
import { buildScreenerSearchParams, parseScreenerUrlState, toMode } from './screenerLogic';

const parse = (query: string) => {
  const params = new URLSearchParams(query);
  return parseFundamentalsUrlState((key) => params.get(key));
};

describe('parseFundamentalsUrlState', () => {
  it('defaults to market cap descending, 50 rows, first page, no filters', () => {
    const state = parse('mode=fundamentals');
    expect(state).toEqual({
      filters: DEFAULT_FUNDAMENTALS_FILTERS,
      market: ANY_MARKET,
      sort: 'market_cap',
      order: 'desc',
      page: 0,
      pageSize: 50,
    });
  });

  it('reads every filter by its API name, with negative ratios and a one-based page', () => {
    const state = parse(
      'mode=fundamentals&index_code=lq45&sector=Energy&min_pe=-5&max_pe=15&min_roe=10&min_market_cap=1e13' +
        '&min_traded_value=1000000000&has_active_signal=true&signal_detector=triangle&exclude_stale=true' +
        '&sort=roe&order=asc&page=3&page_size=25',
    );
    expect(state.filters).toEqual({
      indexCode: 'LQ45',
      sector: 'Energy',
      ranges: {
        ...EMPTY_RANGES,
        pe: { min: -5, max: 15 },
        roe: { min: 10, max: null },
        market_cap: { min: 1e13, max: null },
      },
      minTradedValue: 1_000_000_000,
      signal: 'with',
      detector: 'triangle',
      excludeStale: true,
    });
    expect(state).toMatchObject({ sort: 'roe', order: 'asc', page: 2, pageSize: 25 });
  });

  it('drops values the API would reject', () => {
    const state = parse('sort=price&order=up&page=-2&page_size=7&min_pe=abc&min_market_cap=-1&signal_detector=DROP;');
    expect(state).toMatchObject({ sort: 'market_cap', order: 'desc', page: 0, pageSize: 50 });
    expect(state.filters.ranges.pe.min).toBeNull();
    expect(state.filters.ranges.market_cap.min).toBeNull();
    expect(state.filters.detector).toBe('');
  });

  it('reads has_active_signal=false as "without"', () => {
    expect(parse('has_active_signal=false').filters.signal).toBe('without');
  });
});

describe('URL and request round trip', () => {
  it('writes only non-default values and reads them back unchanged', () => {
    const state = parse(
      'mode=fundamentals&sector=Energy&max_pbv=1.5&has_active_signal=false&sort=symbol&order=asc&page=2',
    );
    const query = buildFundamentalsSearchParams(state).toString();
    expect(query).toBe(
      'mode=fundamentals&sector=Energy&max_pbv=1.5&has_active_signal=false&sort=symbol&order=asc&page=2',
    );
    expect(parse(query)).toEqual(state);
  });

  it('keeps the default state to mode=fundamentals', () => {
    expect(buildFundamentalsSearchParams(parse('')).toString()).toBe('mode=fundamentals');
  });

  it('turns the page into limit and offset for the API', () => {
    const params = toFundamentalsQueryParams(parse('min_dividend_yield=4&page=3&page_size=25'));
    expect(params).toEqual({ min_dividend_yield: 4, sort: 'market_cap', order: 'desc', limit: 25, offset: 50 });
  });
});

describe('parseRangeInput', () => {
  it('accepts plain, negative and decimal-comma ratios', () => {
    expect(parseRangeInput('', 'ratio')).toBeNull();
    expect(parseRangeInput(' 12.5 ', 'ratio')).toBe(12.5);
    expect(parseRangeInput('-3', 'ratio')).toBe(-3);
    expect(parseRangeInput('2,5', 'ratio')).toBe(2.5);
    expect(parseRangeInput('abc', 'ratio')).toBeUndefined();
    expect(parseRangeInput('1e3', 'ratio')).toBeUndefined();
  });

  it('reads IDR shorthand for market cap and rejects zero or text', () => {
    expect(parseRangeInput('10T', 'idr')).toBe(1e13);
    expect(parseRangeInput('500B', 'idr')).toBe(5e11);
    expect(parseRangeInput('0', 'idr')).toBeUndefined();
    expect(parseRangeInput('lots', 'idr')).toBeUndefined();
  });
});

describe('helpers', () => {
  it('names the first range whose minimum is above its maximum', () => {
    expect(rangeProblem(EMPTY_RANGES)).toBeNull();
    expect(rangeProblem({ ...EMPTY_RANGES, pbv: { min: 3, max: 1 } })).toBe('P/BV: the minimum is above the maximum.');
    expect(rangeProblem({ ...EMPTY_RANGES, roe: { min: 5, max: 5 } })).toBeNull();
  });

  it('starts a new numeric column descending, the ticker column ascending, and flips the same column', () => {
    expect(nextSort({ sort: 'market_cap', order: 'desc' }, 'pe_ratio')).toEqual({ sort: 'pe_ratio', order: 'desc' });
    expect(nextSort({ sort: 'market_cap', order: 'desc' }, 'symbol')).toEqual({ sort: 'symbol', order: 'asc' });
    expect(nextSort({ sort: 'pe_ratio', order: 'desc' }, 'pe_ratio')).toEqual({ sort: 'pe_ratio', order: 'asc' });
  });

  it('labels missing fields and counts active filters', () => {
    expect(missingLabel({ missing: ['pe_ratio', 'dividend_yield'] })).toBe('P/E, Dividend yield');
    expect(activeFilterCount(DEFAULT_FUNDAMENTALS_FILTERS)).toBe(0);
    expect(activeFilterCount(parse('sector=Energy&min_pe=1&max_pe=9&exclude_stale=true').filters)).toBe(3);
  });
});

describe('screener mode', () => {
  it('recognises the fundamentals tab and leaves its parameters to the tab', () => {
    expect(toMode('fundamentals')).toBe('fundamentals');
    const state = parseScreenerUrlState((key) => new URLSearchParams('mode=fundamentals&days=14').get(key));
    expect(state.mode).toBe('fundamentals');
    expect(buildScreenerSearchParams(state).toString()).toBe('mode=fundamentals');
  });
});
