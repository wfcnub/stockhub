import { describe, expect, it } from 'vitest';
import type { CalendarEventItem, CorporateActionItem, MarketRegimeResponse, RegimeDay } from '@/types';
import {
  buildCalendarMarkers,
  buildEventMarkers,
  describeCalendarEvent,
  placeCalendarEvents,
  upcomingCalendarEvents,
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
    expect(regimeIndexFor({ index: 'US_ETF', exchange: 'US' })).toBe('SP500');
    expect(regimeIndexFor({ index: 'STI', exchange: 'SGX' })).toBe('STI');
    expect(regimeIndexFor({ index: null, exchange: 'HKEX' })).toBe('HSI');
    expect(regimeIndexFor({ index: null, exchange: 'TSE' })).toBe('N225');
    expect(regimeIndexFor({ index: null, exchange: 'KLSE' })).toBe('KLCI');
    expect(regimeIndexFor({ index: null, exchange: 'LSE' })).toBeNull();
    expect(regimeIndexFor(null)).toBeNull();
  });
});

function calendar(overrides: Partial<CalendarEventItem>): CalendarEventItem {
  return {
    kind: 'earnings',
    symbol: 'BBCA',
    event_date: '2026-06-16',
    starts_on: null,
    status: 'scheduled',
    source: 'yahoo',
    source_url: null,
    first_seen_at: '2026-12-11T03:00:00+00:00',
    superseded_at: null,
    ...overrides,
  };
}

describe('calendar events (#283)', () => {
  it('moves a date without trading to the next bar and leaves out dates outside the bars', () => {
    const placed = placeCalendarEvents(
      [
        calendar({ kind: 'fomc', symbol: null, event_date: '2026-06-17', source: 'fed' }),
        calendar({ event_date: '2026-06-16' }),
        calendar({ event_date: '2026-06-01' }),
        calendar({ event_date: '2026-06-20' }),
      ],
      BARS,
    );
    expect(placed.map((p) => [p.barDate, p.event.kind])).toEqual([
      ['2026-06-16', 'earnings'],
      ['2026-06-18', 'fomc'],
    ]);
  });

  it('describes earnings by status and meetings with their days', () => {
    expect(describeCalendarEvent(calendar({ status: 'reported' }))).toBe('Earnings (reported)');
    expect(describeCalendarEvent(calendar({}))).toBe('Earnings (scheduled)');
    expect(
      describeCalendarEvent(
        calendar({ kind: 'boj', symbol: null, event_date: '2026-06-16', starts_on: '2026-06-15', source: 'boj' }),
      ),
    ).toBe('BoJ policy decision (meeting 15 Jun 2026 to 16 Jun 2026)');
    expect(describeCalendarEvent(calendar({ kind: 'bi_rdg', symbol: null, source: 'bi' }))).toBe('BI board decision');
  });

  it('draws earnings as circles and meetings as squares below the bar, with event ids', () => {
    const markers = buildCalendarMarkers(
      placeCalendarEvents([calendar({}), calendar({ kind: 'bi_rdg', symbol: null, source: 'bi' })], BARS),
      { macdSignal: 'orange', muted: 'grey' },
    );
    expect(markers).toEqual([
      expect.objectContaining({ id: 'ev-cal-0', text: 'B', shape: 'square', color: 'grey', position: 'belowBar' }),
      expect.objectContaining({ id: 'ev-cal-1', text: 'E', shape: 'circle', color: 'orange', position: 'belowBar' }),
    ]);
  });

  it('lists the next earnings date and the next meeting after the last bar', () => {
    const events = [
      calendar({ event_date: '2026-06-16', status: 'reported' }),
      calendar({ kind: 'fomc', symbol: null, event_date: '2026-07-29', source: 'fed' }),
      calendar({ event_date: '2026-07-28' }),
      calendar({ kind: 'bi_rdg', symbol: null, event_date: '2026-07-22', source: 'bi' }),
      calendar({ event_date: '2026-10-27' }),
    ];
    expect(upcomingCalendarEvents(events, '2026-06-19').map((e) => [e.kind, e.event_date])).toEqual([
      ['earnings', '2026-07-28'],
      ['bi_rdg', '2026-07-22'],
    ]);
    expect(upcomingCalendarEvents(events, undefined)).toEqual([]);
  });
});
