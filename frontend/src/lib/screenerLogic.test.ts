import { describe, expect, it } from 'vitest';
import type { DivergenceScreenerItem, DivergenceScreenerResponse, TriangleScreenerItem } from '@/types';
import {
  DEFAULT_ITEMS_PER_PAGE,
  buildDivergenceQueryParams,
  buildScreenerSearchParams,
  buildTriangleQueryParams,
  clampDivergenceWindows,
  countActiveScreenerFilters,
  divergenceTickerHref,
  filterDivergenceResults,
  filterTriangleResults,
  formatBreakoutDirection,
  formatSignalAge,
  formatTriangleType,
  getMaxPage,
  getVisibleRange,
  isTriangleResultTruncated,
  normalizeDivergenceResults,
  normalizeGrade,
  normalizeIndexCode,
  normalizeSignalType,
  normalizeStrategyType,
  paginate,
  parseLiquidityInput,
  parseMinTradedValue,
  parseScreenerUrlState,
  resolveTriangleState,
  summarizeDivergences,
  summarizeTriangles,
  toGradeFilter,
  toMode,
  toSignalFilter,
  toStrategyFilter,
  liquidityPresets,
  triangleTickerHref,
  updateDivergenceWindow,
} from './screenerLogic';
import type { ScreenerUrlState, TriangleFilters } from './screenerLogic';

const fromQuery = (query: string) => {
  const params = new URLSearchParams(query);
  return parseScreenerUrlState((key) => params.get(key));
};

const defaults: ScreenerUrlState = fromQuery('');

function divergenceItem(overrides: Record<string, unknown> = {}): DivergenceScreenerItem {
  return {
    symbol: 'BBCA',
    name: 'Bank Central Asia Tbk',
    strategy_type: 'BULLISH_CONFIRMED',
    type: 'regular',
    logic_type: 'regular',
    line_style: 'dashed',
    color_hex: '#000000',
    grade: 'neutral',
    confirmation_degree: 2,
    p1: { timestamp: 100, low: 10, rsi_14: 30 },
    p2: { timestamp: 200, low: 9, rsi_14: 35 },
    trough_timestamp: 200,
    confirmation_timestamp: 300,
    signal_timestamp: 300,
    invalidation_level: null,
    is_invalidated: false,
    action: '',
    ...overrides,
  } as DivergenceScreenerItem;
}

function triangleItem(overrides: Record<string, unknown> = {}): TriangleScreenerItem {
  return {
    symbol: 'TLKM',
    name: 'Telkom Indonesia Tbk',
    triangle_type: 'symmetrical',
    state: 'breakout',
    breakout_direction: 'bullish',
    line_style: 'solid',
    color_hex: '#000000',
    confidence_level: 'medium',
    confidence_score: 70,
    upper_touch_count: 3,
    lower_touch_count: 2,
    total_touch_count: 5,
    breakout_close_count: 2,
    volume_ratio: 1.4,
    upper_line: { start_timestamp: 0, start_price: 120, end_timestamp: 1, end_price: 110 },
    lower_line: { start_timestamp: 0, start_price: 80, end_timestamp: 1, end_price: 90 },
    formation_start_timestamp: 0,
    apex_timestamp: 1,
    signal_timestamp: 1,
    invalidation_level: null,
    action: '',
    ...overrides,
  } as TriangleScreenerItem;
}

describe('normalising API values', () => {
  it('reads signal types from loose spellings', () => {
    expect(normalizeSignalType('Regular Bullish')).toBe('regular');
    expect(normalizeSignalType('bullish_hidden')).toBe('hidden');
    expect(normalizeSignalType('other')).toBeNull();
    expect(normalizeSignalType(5)).toBeNull();
    expect(normalizeSignalType('  ')).toBeNull();
  });

  it('reads grades and strategies from loose spellings', () => {
    expect(normalizeGrade('Oversold')).toBe('oversold');
    expect(normalizeGrade('neutral zone')).toBe('neutral');
    expect(normalizeGrade('x')).toBeNull();
    expect(normalizeStrategyType('Bullish Aggressive')).toBe('BULLISH_AGGRESSIVE');
    expect(normalizeStrategyType('emerging')).toBe('BULLISH_EMERGING');
    expect(normalizeStrategyType('BULLISH_CONFIRMED')).toBe('BULLISH_CONFIRMED');
    expect(normalizeStrategyType(null)).toBeNull();
  });

  it('turns unknown filter values into "all"', () => {
    expect(toSignalFilter('hidden')).toBe('hidden');
    expect(toSignalFilter('x')).toBe('all');
    expect(toGradeFilter('neutral')).toBe('neutral');
    expect(toGradeFilter('x')).toBe('all');
    expect(toStrategyFilter('BULLISH_EMERGING')).toBe('BULLISH_EMERGING');
    expect(toStrategyFilter('x')).toBe('all');
    expect(toMode('triangle')).toBe('triangle');
    expect(toMode(null)).toBe('divergence');
    expect(normalizeIndexCode('  lq45 ')).toBe('LQ45');
  });

  it('labels triangles and directions', () => {
    expect(formatTriangleType('ascending')).toBe('Ascending');
    expect(formatTriangleType('descending')).toBe('Descending');
    expect(formatTriangleType('symmetrical')).toBe('Symmetrical');
    expect(formatBreakoutDirection(null)).toBe('-');
    expect(formatBreakoutDirection('bullish')).toBe('Bullish');
    expect(formatBreakoutDirection('bearish')).toBe('Bearish');
  });

  it('resolves the triangle state from the two include switches', () => {
    expect(resolveTriangleState(false, false, 'all')).toBeNull();
    expect(resolveTriangleState(true, true, 'breakout')).toBe('breakout');
    expect(resolveTriangleState(true, false, 'all')).toBe('potential');
    expect(resolveTriangleState(false, true, 'all')).toBe('breakout');
  });
});

describe('normalizeDivergenceResults', () => {
  const normalize = (item: Record<string, unknown>) =>
    normalizeDivergenceResults({
      results: [divergenceItem({ action: undefined, ...item })],
    } as unknown as DivergenceScreenerResponse)[0];

  it('keeps well-formed items', () => {
    expect(normalize({})).toMatchObject({
      type: 'regular',
      strategy_type: 'BULLISH_CONFIRMED',
      grade: 'neutral',
      signal_timestamp: 300,
      invalidation_level: null,
      is_invalidated: false,
      action: 'Confirmed divergence setup',
    });
  });

  it('reads aliased fields', () => {
    expect(
      normalize({ type: undefined, divergence_type: 'hidden_bullish', strategy_type: undefined, strategy: 'Emerging' }),
    ).toMatchObject({
      type: 'hidden',
      strategy_type: 'BULLISH_EMERGING',
    });
  });

  it('infers an aggressive strategy from an invalidation level, and oversold from a low RSI', () => {
    const item = normalize({
      strategy_type: undefined,
      grade: undefined,
      invalidation_level: 8.5,
      p2: { timestamp: 200, low: 9, rsi_14: 28 },
    });
    expect(item).toMatchObject({
      strategy_type: 'BULLISH_AGGRESSIVE',
      grade: 'oversold',
      invalidation_level: 8.5,
      action: 'Potential Bottom - Monitor for Open Entry.',
    });
    expect(normalize({ strategy_type: undefined, grade: undefined, invalidation_level: 8.5 }).grade).toBe('neutral');
  });

  it('falls back from signal to confirmation to p2 timestamp', () => {
    expect(normalize({ signal_timestamp: undefined }).signal_timestamp).toBe(300);
    expect(normalize({ signal_timestamp: undefined, confirmation_timestamp: undefined }).signal_timestamp).toBe(200);
  });

  it('keeps the server action and invalidation flag', () => {
    expect(normalize({ action: 'Watch', is_invalidated: true })).toMatchObject({
      action: 'Watch',
      is_invalidated: true,
    });
  });
});

describe('URL state', () => {
  it('uses the defaults for an empty query', () => {
    expect(defaults).toMatchObject({
      mode: 'divergence',
      itemsPerPage: 10,
      page: 0,
      lookbackDays: 7,
      minTradedValue: null,
    });
    expect(defaults.divergence).toEqual({
      pivotLeft: 5,
      confirmedMin: 2,
      confirmedMax: 4,
      aggressiveMin: 0,
      aggressiveMax: 1,
      includeInvalidated: false,
    });
    expect(defaults.triangle).toEqual({
      type: 'all',
      state: 'all',
      direction: 'all',
      minConfidence: 0,
      includePotential: true,
      includeBreakouts: true,
      lookbackBars: 60,
      pivotLeft: 3,
      pivotRight: 1,
      breakoutRelaxed: false,
      indexCode: '',
    });
  });

  it('keeps valid values and replaces invalid or out-of-range ones', () => {
    const state = fromQuery(
      'mode=triangle&page_size=20&page=3&days=14&pivot_left=99&conf_min=-4&audit=1&tri_type=ascending&tri_state=nope&tri_min_conf=250&tri_lookback=10&tri_index=lq45',
    );
    expect(state).toMatchObject({ mode: 'triangle', itemsPerPage: 20, page: 2, lookbackDays: 14 });
    expect(state.divergence).toMatchObject({ pivotLeft: 5, confirmedMin: 2, includeInvalidated: true });
    expect(state.triangle).toMatchObject({
      type: 'ascending',
      state: 'all',
      minConfidence: 0,
      lookbackBars: 60,
      indexCode: 'LQ45',
    });
    expect(fromQuery('page_size=7&days=5&page=0').itemsPerPage).toBe(DEFAULT_ITEMS_PER_PAGE);
    expect(fromQuery('page_size=7&days=5&page=0')).toMatchObject({ lookbackDays: 7, page: 0 });
  });

  it('writes nothing for the defaults', () => {
    expect(buildScreenerSearchParams(defaults).toString()).toBe('');
  });

  it('hides experimental (no_edge) signals by default and keeps the opt-in in the URL on both tabs (#186)', () => {
    expect(defaults.showExperimental).toBe(false);
    expect(fromQuery('experimental=1').showExperimental).toBe(true);
    expect(fromQuery('experimental=0').showExperimental).toBe(false);
    expect(buildScreenerSearchParams({ ...defaults, showExperimental: true }).toString()).toBe('experimental=1');
    expect(buildScreenerSearchParams({ ...defaults, mode: 'triangle', showExperimental: true }).toString()).toBe(
      'mode=triangle&experimental=1',
    );
  });

  it('writes only the active mode and what differs from the defaults', () => {
    const divergence = buildScreenerSearchParams({
      ...defaults,
      itemsPerPage: 50,
      page: 2,
      lookbackDays: 30,
      divergence: { ...defaults.divergence, pivotLeft: 8, includeInvalidated: true },
      triangle: { ...defaults.triangle, type: 'ascending' },
    });
    expect(divergence.toString()).toBe('page_size=50&page=3&days=30&pivot_left=8&audit=1');

    const triangle = buildScreenerSearchParams({
      ...defaults,
      mode: 'triangle',
      divergence: { ...defaults.divergence, pivotLeft: 8 },
      triangle: {
        ...defaults.triangle,
        type: 'ascending',
        includePotential: false,
        breakoutRelaxed: true,
        indexCode: ' lq45',
      },
    });
    expect(triangle.toString()).toBe(
      'mode=triangle&tri_type=ascending&tri_potential=0&tri_breakout_relaxed=1&tri_index=LQ45',
    );
  });

  it('round-trips a state through the URL', () => {
    const state: ScreenerUrlState = {
      mode: 'triangle',
      itemsPerPage: 20,
      page: 1,
      lookbackDays: 3,
      minTradedValue: 1500000000,
      showExperimental: true,
      actionableOnly: true,
      market: { exchange: 'NASDAQ', assetClass: 'etf' },
      divergence: defaults.divergence,
      triangle: {
        type: 'descending',
        state: 'breakout',
        direction: 'bearish',
        minConfidence: 40,
        includePotential: true,
        includeBreakouts: false,
        lookbackBars: 90,
        pivotLeft: 4,
        pivotRight: 2,
        breakoutRelaxed: true,
        indexCode: 'IDX30',
      },
    };
    expect(fromQuery(buildScreenerSearchParams(state).toString())).toEqual(state);
  });

  it('links to the ticker page with divergence mode and never mode=triangle', () => {
    const basic = divergenceTickerHref('BBCA', { includeInvalidated: false });
    expect(basic).toBe('/tickers/BBCA?mode=divergence');
    expect(basic).not.toContain('mode=triangle');

    const audited = divergenceTickerHref('BBCA', { includeInvalidated: true });
    expect(audited).toBe('/tickers/BBCA?mode=divergence&audit=1');
    expect(audited).not.toContain('mode=triangle');
  });

  it('links to the ticker page with the triangle filters', () => {
    const triangle: TriangleFilters = { ...defaults.triangle };
    expect(triangleTickerHref('BBCA', triangle)).toBe('/tickers/BBCA?mode=triangle');
    expect(
      triangleTickerHref('BBCA', { ...triangle, direction: 'bullish', minConfidence: 50, indexCode: 'lq45' }),
    ).toBe('/tickers/BBCA?mode=triangle&tri_dir=bullish&tri_min_conf=50&tri_index=LQ45');
  });

  it('clamps old or conflicting divergence URLs to satisfy backend ordering rules', () => {
    // Old default conf_max=5 with pivot_left=5 must drop to 4.
    expect(fromQuery('pivot_left=5&conf_max=5').divergence).toMatchObject({
      pivotLeft: 5,
      confirmedMin: 2,
      confirmedMax: 4,
      aggressiveMin: 0,
      aggressiveMax: 1,
    });

    // Lowering pivot_left to 3 with default conf_max=4 caps conf_max to 2.
    expect(fromQuery('pivot_left=3').divergence).toMatchObject({
      pivotLeft: 3,
      confirmedMin: 2,
      confirmedMax: 2,
      aggressiveMin: 0,
      aggressiveMax: 1,
    });

    // pivot_left=2 forces conf_min=conf_max=1 and agg_min=agg_max=0.
    expect(fromQuery('pivot_left=2').divergence).toMatchObject({
      pivotLeft: 2,
      confirmedMin: 1,
      confirmedMax: 1,
      aggressiveMin: 0,
      aggressiveMax: 0,
    });

    // pivot_left=1 is below the minimum valid pivotLeft (2), so parseBoundedInteger falls back to default 5.
    expect(fromQuery('pivot_left=1').divergence.pivotLeft).toBe(5);

    // Conflicting min/max ordering in URL is clamped cleanly.
    expect(fromQuery('conf_min=0&conf_max=0&agg_max=0').divergence).toMatchObject({
      pivotLeft: 5,
      confirmedMin: 1,
      confirmedMax: 1,
      aggressiveMin: 0,
      aggressiveMax: 0,
    });
  });

  it('parses and serializes min_traded_value and ignores non-positive or invalid values', () => {
    expect(fromQuery('min_traded_value=1000000000').minTradedValue).toBe(1000000000);
    expect(fromQuery('min_traded_value=1e25').minTradedValue).toBe(1e18);
    expect(fromQuery('min_traded_value=0').minTradedValue).toBeNull();
    expect(fromQuery('min_traded_value=-500').minTradedValue).toBeNull();
    expect(fromQuery('min_traded_value=abc').minTradedValue).toBeNull();
    expect(buildScreenerSearchParams({ ...defaults, minTradedValue: 500000000 }).toString()).toBe(
      'min_traded_value=500000000',
    );
    expect(buildScreenerSearchParams({ ...defaults, minTradedValue: null }).toString()).toBe('');
  });
});

describe('divergence window clamping', () => {
  it('auto-lowers confirmed and aggressive windows when pivot left decreases', () => {
    const atThree = updateDivergenceWindow(defaults.divergence, 'pivotLeft', 3);
    expect(atThree).toMatchObject({
      pivotLeft: 3,
      confirmedMin: 2,
      confirmedMax: 2,
      aggressiveMin: 0,
      aggressiveMax: 1,
    });

    const atTwo = updateDivergenceWindow(atThree, 'pivotLeft', 2);
    expect(atTwo).toMatchObject({
      pivotLeft: 2,
      confirmedMin: 1,
      confirmedMax: 1,
      aggressiveMin: 0,
      aggressiveMax: 0,
    });
  });

  it('keeps neighboring bounds ordered when raising lower fields or lowering upper fields', () => {
    const raisedAggMax = updateDivergenceWindow(defaults.divergence, 'aggressiveMax', 3);
    expect(raisedAggMax).toMatchObject({
      pivotLeft: 5,
      aggressiveMin: 0,
      aggressiveMax: 3,
      confirmedMin: 4,
      confirmedMax: 4,
    });

    const raisedConfMin = updateDivergenceWindow(defaults.divergence, 'confirmedMin', 4);
    expect(raisedConfMin).toMatchObject({ confirmedMin: 4, confirmedMax: 4 });

    const cappedConfMax = updateDivergenceWindow(defaults.divergence, 'confirmedMax', 9);
    expect(cappedConfMax.confirmedMax).toBe(4);
  });

  it('always satisfies all four backend ordering rules across arbitrary inputs', () => {
    for (const pivotLeft of [-1, 0, 1, 2, 3, 4, 5, 12, 25]) {
      for (const confirmedMax of [-1, 0, 1, 4, 5, 10, 15]) {
        for (const confirmedMin of [0, 1, 2, 5, 10]) {
          for (const aggressiveMax of [0, 1, 3, 10]) {
            for (const aggressiveMin of [0, 2, 10]) {
              const safe = clampDivergenceWindows({
                pivotLeft,
                confirmedMin,
                confirmedMax,
                aggressiveMin,
                aggressiveMax,
                includeInvalidated: false,
              });
              expect(safe.pivotLeft).toBeGreaterThanOrEqual(2);
              expect(safe.pivotLeft).toBeLessThanOrEqual(20);
              expect(safe.aggressiveMin).toBeGreaterThanOrEqual(0);
              expect(safe.aggressiveMin).toBeLessThanOrEqual(safe.aggressiveMax);
              expect(safe.aggressiveMax).toBeLessThan(safe.confirmedMin);
              expect(safe.confirmedMin).toBeLessThanOrEqual(safe.confirmedMax);
              expect(safe.confirmedMax).toBeLessThan(safe.pivotLeft);
              expect(safe.confirmedMax).toBeLessThanOrEqual(10);
            }
          }
        }
      }
    }
  });
});

describe('request parameters', () => {
  it('maps the divergence settings', () => {
    expect(buildDivergenceQueryParams({ ...defaults.divergence, includeInvalidated: true })).toEqual({
      pivot_left_window: 5,
      confirmed_right_min: 2,
      confirmed_right_max: 4,
      aggressive_right_min: 0,
      aggressive_right_max: 1,
      include_invalidated: true,
    });
    expect(buildDivergenceQueryParams(defaults.divergence, 1000000000)).toMatchObject({
      min_traded_value: 1000000000,
    });
    expect(buildTriangleQueryParams(defaults.triangle, 'all', 2500000000)).toMatchObject({
      min_traded_value: 2500000000,
    });
  });

  it('maps the triangle filters, leaving out "all"', () => {
    expect(buildTriangleQueryParams(defaults.triangle, 'all')).toMatchObject({
      lookback_bars: 60,
      pivot_left_window: 3,
      pivot_right_window: 1,
      breakout_relaxed: false,
      triangle_types: undefined,
      direction: 'all',
      min_confidence: 0,
      state: undefined,
      index_code: undefined,
      limit: 500,
    });
    expect(
      buildTriangleQueryParams({ ...defaults.triangle, type: 'ascending', indexCode: ' lq45 ' }, 'potential'),
    ).toMatchObject({ triangle_types: ['ascending'], state: 'potential', index_code: 'LQ45' });
    expect(buildTriangleQueryParams(defaults.triangle, null).state).toBeUndefined();
  });
});

describe('filtering', () => {
  const items = [
    divergenceItem({ symbol: 'A', strategy_type: 'BULLISH_CONFIRMED', type: 'regular', grade: 'oversold' }),
    divergenceItem({ symbol: 'B', strategy_type: 'BULLISH_AGGRESSIVE', type: 'hidden', grade: 'neutral' }),
    divergenceItem({ symbol: 'C', strategy_type: 'BULLISH_EMERGING', type: 'regular', grade: 'neutral' }),
  ];
  const symbols = (list: Array<{ symbol: string }>) => list.map((item) => item.symbol);

  it('filters divergences by strategy, signal type and grade', () => {
    expect(symbols(filterDivergenceResults(items, { strategy: 'all', signal: 'all', grade: 'all' }))).toEqual([
      'A',
      'B',
      'C',
    ]);
    expect(
      symbols(filterDivergenceResults(items, { strategy: 'BULLISH_AGGRESSIVE', signal: 'all', grade: 'all' })),
    ).toEqual(['B']);
    expect(symbols(filterDivergenceResults(items, { strategy: 'all', signal: 'regular', grade: 'all' }))).toEqual([
      'A',
      'C',
    ]);
    expect(symbols(filterDivergenceResults(items, { strategy: 'all', signal: 'all', grade: 'oversold' }))).toEqual([
      'A',
    ]);
    expect(symbols(filterDivergenceResults(items, { strategy: 'all', signal: 'regular', grade: 'neutral' }))).toEqual([
      'C',
    ]);
  });

  const triangles = [
    triangleItem({ symbol: 'P', state: 'potential', breakout_direction: null, confidence_score: 90 }),
    triangleItem({ symbol: 'U', breakout_direction: 'bullish', confidence_score: 60 }),
    triangleItem({ symbol: 'D', breakout_direction: 'bearish', confidence_score: 40, triangle_type: 'descending' }),
  ];
  const none = { type: 'all', direction: 'all', minConfidence: 0 } as const;

  it('filters triangles by type, state, direction and confidence', () => {
    expect(symbols(filterTriangleResults(triangles, none, 'all'))).toEqual(['P', 'U', 'D']);
    expect(symbols(filterTriangleResults(triangles, none, 'potential'))).toEqual(['P']);
    expect(symbols(filterTriangleResults(triangles, { ...none, type: 'descending' }, 'all'))).toEqual(['D']);
    expect(symbols(filterTriangleResults(triangles, { ...none, direction: 'bullish' }, 'all'))).toEqual(['U']);
    expect(symbols(filterTriangleResults(triangles, { ...none, minConfidence: 60 }, 'all'))).toEqual(['P', 'U']);
  });

  it('returns nothing when neither potential nor breakouts are wanted', () => {
    expect(filterTriangleResults(triangles, none, null)).toEqual([]);
  });
});

describe('paging and summaries', () => {
  const list = Array.from({ length: 25 }, (_, i) => i + 1);

  it('slices pages', () => {
    expect(paginate(list, 0, 10)).toEqual(list.slice(0, 10));
    expect(paginate(list, 2, 10)).toEqual([21, 22, 23, 24, 25]);
    expect(paginate(list, 5, 10)).toEqual([]);
  });

  it('finds the last page', () => {
    expect(getMaxPage(0, 10)).toBe(0);
    expect(getMaxPage(10, 10)).toBe(0);
    expect(getMaxPage(11, 10)).toBe(1);
    expect(getMaxPage(25, 10)).toBe(2);
  });

  it('gives the one-based range under the table', () => {
    expect(getVisibleRange(25, 0, 10)).toEqual({ totalPages: 3, visibleStart: 1, visibleEnd: 10 });
    expect(getVisibleRange(25, 2, 10)).toEqual({ totalPages: 3, visibleStart: 21, visibleEnd: 25 });
    expect(getVisibleRange(0, 0, 10)).toEqual({ totalPages: 0, visibleStart: 0, visibleEnd: 0 });
  });

  it('counts divergences', () => {
    expect(
      summarizeDivergences([
        divergenceItem({ type: 'regular', strategy_type: 'BULLISH_CONFIRMED', grade: 'oversold' }),
        divergenceItem({ type: 'hidden', strategy_type: 'BULLISH_AGGRESSIVE', is_invalidated: true }),
        divergenceItem({ type: 'regular', strategy_type: 'BULLISH_EMERGING' }),
      ]),
    ).toEqual({ regular: 2, hidden: 1, aggressive: 1, confirmed: 1, emerging: 1, invalidated: 1, oversold: 1 });
  });

  it('counts triangles', () => {
    expect(
      summarizeTriangles([
        triangleItem({ state: 'potential', breakout_direction: null, confidence_level: 'high' }),
        triangleItem({ breakout_direction: 'bullish' }),
        triangleItem({ breakout_direction: 'bearish', confidence_level: 'high' }),
      ]),
    ).toEqual({ potential: 1, breakout: 2, bullish: 1, bearish: 1, highConfidence: 2 });
  });
});

describe('liquidityPresets (#148)', () => {
  it('has presets per listing currency and falls back to IDR', () => {
    expect(liquidityPresets('IDR').map((p) => p.label)).toEqual(['500M', '1B', '5B']);
    expect(liquidityPresets('usd').map((p) => p.value)).toEqual([1_000_000, 10_000_000, 50_000_000]);
    expect(liquidityPresets('XYZ')).toBe(liquidityPresets('IDR'));
  });

  it('accepts a currency prefix on the typed amount', () => {
    expect(parseLiquidityInput('USD 10M')).toEqual({ status: 'valid', value: 10_000_000 });
    expect(parseLiquidityInput('US$1M')).toEqual({ status: 'valid', value: 1_000_000 });
    expect(parseLiquidityInput('Rp 500M')).toEqual({ status: 'valid', value: 500_000_000 });
  });
});

describe('parseLiquidityInput', () => {
  it('parses shorthand, comma-grouped, scientific, and prefixed IDR amounts', () => {
    expect(parseLiquidityInput('500M')).toEqual({ status: 'valid', value: 500_000_000 });
    expect(parseLiquidityInput('1b')).toEqual({ status: 'valid', value: 1_000_000_000 });
    expect(parseLiquidityInput('1.5 B')).toEqual({ status: 'valid', value: 1_500_000_000 });
    expect(parseLiquidityInput('250k')).toEqual({ status: 'valid', value: 250_000 });
    expect(parseLiquidityInput('1.2T')).toEqual({ status: 'valid', value: 1_200_000_000_000 });
    expect(parseLiquidityInput('1,000,000,000')).toEqual({ status: 'valid', value: 1_000_000_000 });
    expect(parseLiquidityInput('IDR 500M')).toEqual({ status: 'valid', value: 500_000_000 });
    expect(parseLiquidityInput('Rp 1,500,000')).toEqual({ status: 'valid', value: 1_500_000 });
    expect(parseLiquidityInput('5e8')).toEqual({ status: 'valid', value: 500_000_000 });
    expect(parseMinTradedValue('500M')).toBe(500_000_000);
  });

  it('distinguishes empty, partial, capped, and invalid input', () => {
    expect(parseLiquidityInput('')).toEqual({ status: 'empty', value: null });
    expect(parseLiquidityInput('   ')).toEqual({ status: 'empty', value: null });
    expect(parseLiquidityInput('0.')).toEqual({ status: 'partial', value: null });
    expect(parseLiquidityInput('1e')).toEqual({ status: 'partial', value: null });
    expect(parseLiquidityInput('500.')).toEqual({ status: 'partial', value: null });
    expect(parseLiquidityInput('2e18')).toEqual({ status: 'capped', value: 1e18 });
    expect(parseLiquidityInput('abc')).toEqual({ status: 'invalid', value: null });
    expect(parseLiquidityInput('-500M')).toEqual({ status: 'invalid', value: null });
    expect(parseLiquidityInput('500X')).toEqual({ status: 'invalid', value: null });
    expect(parseLiquidityInput('1,2')).toEqual({ status: 'invalid', value: null });
    expect(parseMinTradedValue('abc')).toBeNull();
  });
});

describe('isTriangleResultTruncated (#362)', () => {
  it('flags responses that reach the 500-row API cap', () => {
    expect(isTriangleResultTruncated(0)).toBe(false);
    expect(isTriangleResultTruncated(280)).toBe(false);
    expect(isTriangleResultTruncated(499)).toBe(false);
    expect(isTriangleResultTruncated(500)).toBe(true);
    expect(isTriangleResultTruncated(501)).toBe(true);
  });
});

describe('formatSignalAge (#362)', () => {
  const now = new Date(2026, 11, 22, 9);
  const day = (iso: string) => Date.parse(`${iso}T00:00:00Z`) / 1000;

  it('counts whole calendar days in plain words', () => {
    expect(formatSignalAge(day('2026-12-22'), now)).toBe('today');
    expect(formatSignalAge(day('2026-12-21'), now)).toBe('1 day ago');
    expect(formatSignalAge(day('2026-12-18'), now)).toBe('4 days ago');
  });

  it('never reports a future age', () => {
    expect(formatSignalAge(day('2026-12-23'), now)).toBe('today');
  });
});

describe('countActiveScreenerFilters (#362)', () => {
  const none = { strategy: 'all', signal: 'all', grade: 'all' } as const;
  const count = (query: string, divergence: Parameters<typeof countActiveScreenerFilters>[1] = none) =>
    countActiveScreenerFilters(fromQuery(query), divergence);

  it('is zero for the defaults, whatever the mode, page and page size', () => {
    expect(count('')).toBe(0);
    expect(count('mode=triangle&page=2&page_size=50')).toBe(0);
  });

  it('counts filters in the URL and the ones that filter in the browser', () => {
    expect(count('actionable=1&exchange=NASDAQ')).toBe(2);
    expect(count('actionable=1', { ...none, grade: 'oversold' })).toBe(2);
  });

  it('leaves the divergence-only filters out of the triangle count', () => {
    expect(count('mode=triangle&actionable=1', { ...none, grade: 'oversold' })).toBe(1);
  });
});
