import { describe, expect, it } from 'vitest';
import type { CorporateActionItem, MarketRegimeResponse, RegimeDay } from '@/types';
import {
  buildEventMarkers,
  describeChartEvent,
  formatRegimeSince,
  formatSplitRatio,
  mergeMarkers,
  placeChartEvents,
  regimeIndexFor,
  summarizeRegime,
} from './chartEvents';

const BARS = ['2026-06-15', '2026-06-16', '2026-06-18', '2026-06-19'];

function action(overrides: Partial<CorporateActionItem>): CorporateActionItem {
  return { ex_date: '2026-06-16', action_type: 'dividend', value: 20, history: null, ...overrides };
}

function day(date: string, state: RegimeDay['state']): RegimeDay {
  return { date, state, raw_state: state, close: 7000, sma200: 6800, sma50_slope: 1, vol_pct: 40, breadth: 0.55 };
}

describe('placeChartEvents', () => {
  it('keeps actions on visible bars and moves a non-trading ex-date to the next bar', () => {
    const placed = placeChartEvents(
      [
        action({ ex_date: '2021-10-13', action_type: 'split', value: 5 }),
        action({ ex_date: '2026-06-17' }),
        action({ ex_date: '2026-06-15', action_type: 'split', value: 2 }),
        action({ ex_date: '2026-07-01' }),
      ],
      BARS,
    );
    expect(placed.map((event) => [event.barDate, event.action.ex_date])).toEqual([
      ['2026-06-15', '2026-06-15'],
      ['2026-06-18', '2026-06-17'],
    ]);
  });

  it('returns nothing without bars', () => {
    expect(placeChartEvents([action({})], [])).toEqual([]);
  });
});

describe('describing actions', () => {
  it('writes split ratios as old:new shares', () => {
    expect(formatSplitRatio(5)).toBe('1:5');
    expect(formatSplitRatio(0.1)).toBe('10:1');
    expect(formatSplitRatio(0)).toBe('-');
  });

  it('describes dividends with the currency and flags unadjusted splits', () => {
    expect(describeChartEvent(action({ value: 20 }), 'IDR')).toBe('Ex-dividend Rp 20 per share');
    expect(describeChartEvent(action({ value: 0.25 }), 'USD')).toBe('Ex-dividend US$ 0,25 per share');
    expect(describeChartEvent(action({ action_type: 'split', value: 5, history: 'consistent' }))).toBe('Split 1:5');
    expect(describeChartEvent(action({ action_type: 'split', value: 5, history: 'unadjusted' }))).toBe(
      'Split 1:5 · older prices not rescaled yet',
    );
  });
});

describe('markers', () => {
  it('builds D and S markers with ids that never parse as signal ids', () => {
    const markers = buildEventMarkers(
      placeChartEvents([action({}), action({ ex_date: '2026-06-18', action_type: 'split', value: 2 })], BARS),
      { macd: 'blue', signalAggressive: 'orange' },
    );
    expect(markers).toEqual([
      expect.objectContaining({ id: 'ev-0', time: '2026-06-16', text: 'D', color: 'blue', shape: 'circle' }),
      expect.objectContaining({ id: 'ev-1', time: '2026-06-18', text: 'S', color: 'orange', shape: 'square' }),
    ]);
  });

  it('merges marker groups in time order', () => {
    const merged = mergeMarkers(
      [{ time: '2026-06-18', position: 'aboveBar', shape: 'circle', color: 'a' }],
      [{ time: '2026-06-15', position: 'aboveBar', shape: 'circle', color: 'b' }],
    );
    expect(merged.map((marker) => marker.time)).toEqual(['2026-06-15', '2026-06-18']);
  });
});

describe('summarizeRegime', () => {
  const base: MarketRegimeResponse = {
    index_code: 'JCI',
    regime_version: '1.0.0',
    validated: false,
    latest: null,
    history: [],
  };

  it('finds the first day of the current state', () => {
    const history = [day('2026-12-01', 'neutral'), day('2026-12-02', 'bull'), day('2026-12-03', 'bull')];
    const summary = summarizeRegime({ ...base, history, latest: history[2] });
    expect(summary).toMatchObject({ state: 'bull', since: '2026-12-02', asOf: '2026-12-03', sinceIsLowerBound: false });
    expect(formatRegimeSince(summary!)).toBe('since 02 Dec 2026');
  });

  it('says "since before" when the state covers the whole window', () => {
    const history = [day('2026-12-01', 'bear'), day('2026-12-02', 'bear')];
    const summary = summarizeRegime({ ...base, history, latest: history[1] });
    expect(formatRegimeSince(summary!)).toBe('since before 01 Dec 2026');
  });

  it('returns null without any tagged day', () => {
    expect(summarizeRegime(undefined)).toBeNull();
    expect(summarizeRegime({ ...base, history: [day('2026-12-01', null)] })).toBeNull();
  });
});

describe('regimeIndexFor', () => {
  it('uses the home index when it has a regime, else the exchange broad index', () => {
    expect(regimeIndexFor({ index: 'JCI', exchange: 'IDX' })).toBe('JCI');
    expect(regimeIndexFor({ index: 'LQ45', exchange: 'IDX' })).toBe('JCI');
    expect(regimeIndexFor({ index: 'NDX', exchange: 'NASDAQ' })).toBe('NDX');
    expect(regimeIndexFor({ index: null, exchange: 'NASDAQ' })).toBe('SP500');
    expect(regimeIndexFor({ index: null, exchange: 'HKEX' })).toBeNull();
    expect(regimeIndexFor(null)).toBeNull();
  });
});
