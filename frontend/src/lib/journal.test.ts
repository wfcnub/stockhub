import { describe, expect, it } from 'vitest';

import type { JournalLinkedSignal, JournalTrade } from '@/types';

import {
  buildJournalSearchParams,
  buildLogTradeHref,
  buildPaperTradeHref,
  chartRangeSince,
  isoDateFromUnix,
  nextOpenAfter,
  paperTradeThesis,
  readPaperTradeInfo,
  computeJournalMath,
  describeSignalAgreement,
  emptyJournalForm,
  hasLogTradePrefill,
  initialRisk,
  isIsoDate,
  journalCloseForm,
  journalFormFromPrefill,
  journalFormFromTrade,
  JOURNAL_TEXT_MAX,
  parseAmount,
  parseJournalUrlState,
  previewJournalTrade,
  todayIso,
  toCreateBody,
  toJournalTradesParams,
  toneOf,
  toUpdateBody,
  validateJournalForm,
  type JournalFormValues,
} from './journal';

const getter = (query: string) => {
  const params = new URLSearchParams(query);
  return (key: string) => params.get(key);
};

function form(overrides: Partial<JournalFormValues> = {}): JournalFormValues {
  return {
    ...emptyJournalForm('2026-03-03'),
    symbol: 'bbca',
    entryPrice: '1000',
    quantity: '100',
    ...overrides,
  };
}

const SIGNAL: JournalLinkedSignal = {
  event_id: 123,
  detector_id: 'divergence',
  detector_version: '1.0.0',
  direction: 'bullish',
  sub_type: 'regular',
  signal_date: '2026-03-02',
  entry_price: 1000,
  side_matches: true,
  horizon: 20,
  outcome_status: 'hit',
  outcome_net_return_pct: 5,
  agrees: true,
};

const TRADE: JournalTrade = {
  id: 7,
  symbol: 'BBCA',
  side: 'long',
  status: 'closed',
  entry_date: '2026-03-03',
  entry_price: 1000,
  quantity: 100,
  entry_fees: 150,
  exit_date: '2026-03-20',
  exit_price: 1100,
  exit_fees: 250,
  stop_price: 950,
  target_price: 1200,
  thesis: 'Bullish divergence at support',
  exit_note: null,
  gross_pnl: 10000,
  net_pnl: 9600,
  net_return_pct: 9.6,
  initial_risk: 5000,
  r_multiple: 1.92,
  holding_days: 17,
  signal_event_id: 123,
  signal: SIGNAL,
  created_at: '2026-03-03T00:00:00Z',
  updated_at: '2026-03-20T00:00:00Z',
};

describe('parseAmount', () => {
  it.each([
    ['1000', 1000],
    ['1000.5', 1000.5],
    ['1.000', 1000],
    ['1.250.000', 1250000],
    ['1.000,5', 1000.5],
    ['0,5', 0.5],
    [' 9 800 ', 9800],
    ['-3', -3],
  ])('reads %j as %d', (raw, expected) => {
    expect(parseAmount(raw)).toBe(expected);
  });

  it('returns null for an empty field and undefined for text', () => {
    expect(parseAmount('   ')).toBeNull();
    expect(parseAmount('abc')).toBeUndefined();
    expect(parseAmount('1e5')).toBeUndefined();
    expect(parseAmount('1,2,3')).toBeUndefined();
  });
});

describe('dates', () => {
  it('accepts real ISO dates only', () => {
    expect(isIsoDate('2026-02-28')).toBe(true);
    expect(isIsoDate('2026-02-30')).toBe(false);
    expect(isIsoDate('03/03/2026')).toBe(false);
  });

  it('formats today in local time', () => {
    expect(todayIso(new Date(2026, 0, 5, 23, 30))).toBe('2026-01-05');
  });
});

describe('validateJournalForm', () => {
  it('normalizes a minimal open trade', () => {
    const { errors, trade } = validateJournalForm(form());
    expect(errors).toEqual({});
    expect(trade).toEqual({
      symbol: 'BBCA',
      side: 'long',
      entry_date: '2026-03-03',
      entry_price: 1000,
      quantity: 100,
      entry_fees: 0,
      exit_date: null,
      exit_price: null,
      exit_fees: 0,
      stop_price: null,
      target_price: null,
      signal_event_id: null,
      thesis: null,
      exit_note: null,
    });
  });

  it('flags missing and non-positive required fields', () => {
    const { errors, trade } = validateJournalForm(form({ symbol: '', entryDate: '', entryPrice: '', quantity: '0' }));
    expect(trade).toBeNull();
    expect(errors).toEqual({
      symbol: 'Enter a ticker symbol.',
      entryDate: 'Enter the entry date.',
      entryPrice: 'Enter the entry price.',
      quantity: 'Must be more than 0.',
    });
  });

  it('rejects bad numbers, negative fees, and a stop of zero', () => {
    const { errors } = validateJournalForm(form({ entryPrice: 'ten', entryFees: '-1', stopPrice: '0' }));
    expect(errors.entryPrice).toBe('Enter a number.');
    expect(errors.entryFees).toBe('Fees cannot be negative.');
    expect(errors.stopPrice).toBe('Must be more than 0.');
  });

  it('needs the exit date and price together, and in order', () => {
    expect(validateJournalForm(form({ exitDate: '2026-03-10' })).errors.exitPrice).toMatch(/exit price/);
    expect(validateJournalForm(form({ exitPrice: '1100' })).errors.exitDate).toMatch(/exit date/);
    expect(validateJournalForm(form({ exitDate: '2026-03-01', exitPrice: '1100' })).errors.exitDate).toBe(
      'The exit date cannot be before the entry date.',
    );
  });

  it('checks the signal id, ticker shape and note length', () => {
    const { errors } = validateJournalForm(
      form({ symbol: 'BB CA', signalEventId: '0', thesis: 'x'.repeat(JOURNAL_TEXT_MAX + 1) }),
    );
    expect(errors.symbol).toMatch(/ticker symbol/);
    expect(errors.signalEventId).toMatch(/signal event/);
    expect(errors.thesis).toMatch(/2000/);
  });

  it('trims notes and keeps a full closed trade', () => {
    const { trade } = validateJournalForm(form(journalFormFromTrade(TRADE)));
    expect(trade).toMatchObject({
      exit_date: '2026-03-20',
      exit_price: 1100,
      entry_fees: 150,
      signal_event_id: 123,
      thesis: 'Bullish divergence at support',
    });
  });
});

describe('request bodies', () => {
  it('leaves empty optionals out of a create body', () => {
    const { trade } = validateJournalForm(form());
    expect(toCreateBody(trade!)).toEqual({
      symbol: 'BBCA',
      side: 'long',
      entry_date: '2026-03-03',
      entry_price: 1000,
      quantity: 100,
      entry_fees: 0,
      exit_fees: 0,
    });
  });

  it('sends nulls in an update body so cleared fields are cleared, and never the symbol', () => {
    const { trade } = validateJournalForm(form());
    const body = toUpdateBody(trade!);
    expect(body).not.toHaveProperty('symbol');
    expect(body.exit_date).toBeNull();
    expect(body.exit_price).toBeNull();
    expect(body.stop_price).toBeNull();
    expect(body.thesis).toBeNull();
  });
});

describe('computeJournalMath (§15 formulas)', () => {
  it('matches the contract example', () => {
    const { trade } = validateJournalForm(form(journalFormFromTrade(TRADE)));
    expect(computeJournalMath(trade!)).toEqual({
      status: 'closed',
      grossPnl: 10000,
      netPnl: 9600,
      netReturnPct: 9.6,
      initialRisk: 5000,
      rMultiple: 1.92,
      holdingDays: 17,
    });
  });

  it('flips the sign for a short and keeps risk on the losing side only', () => {
    const { trade } = validateJournalForm(
      form({ side: 'short', stopPrice: '1050', exitDate: '2026-03-05', exitPrice: '900' }),
    );
    const math = computeJournalMath(trade!);
    expect(math.grossPnl).toBe(10000);
    expect(math.initialRisk).toBe(5000);
    expect(math.rMultiple).toBe(2);
    expect(initialRisk('long', 1000, 1050, 100)).toBeNull();
    expect(initialRisk('short', 1000, 950, 100)).toBeNull();
  });

  it('has no P&L for an open trade', () => {
    expect(previewJournalTrade(form({ stopPrice: '950' }))).toEqual({
      status: 'open',
      grossPnl: null,
      netPnl: null,
      netReturnPct: null,
      initialRisk: 5000,
      rMultiple: null,
      holdingDays: null,
    });
    expect(previewJournalTrade(form({ quantity: '' }))).toBeNull();
  });
});

describe('forms from a trade', () => {
  it('fills today as the exit date when closing, but never before entry', () => {
    const open = { ...TRADE, exit_date: null, exit_price: null };
    expect(journalCloseForm(open, '2026-03-25').exitDate).toBe('2026-03-25');
    expect(journalCloseForm(open, '2026-03-01').exitDate).toBe('2026-03-03');
    expect(journalCloseForm(TRADE, '2026-03-25').exitDate).toBe('2026-03-20');
  });

  it('shows zero fees as empty fields', () => {
    const values = journalFormFromTrade({ ...TRADE, entry_fees: 0, exit_fees: 0 });
    expect(values.entryFees).toBe('');
    expect(values.exitFees).toBe('');
  });
});

describe('"Log trade" link', () => {
  const event = {
    id: 101,
    direction: 'bearish' as const,
    entry_price: 4150,
    invalidation_level: 4300,
    target_level: null,
  };

  it('maps a bearish signal to a short and round-trips through the prefill', () => {
    const href = buildLogTradeHref('TLKM', event);
    expect(href).toBe('/journal?new=1&symbol=TLKM&side=short&entry_price=4150&stop_price=4300&signal_event_id=101');
    const get = getter(href.split('?')[1]);
    expect(hasLogTradePrefill(get)).toBe(true);
    expect(journalFormFromPrefill(get, '2026-12-10')).toMatchObject({
      symbol: 'TLKM',
      side: 'short',
      entryDate: '2026-12-10',
      entryPrice: '4150',
      stopPrice: '4300',
      targetPrice: '',
      signalEventId: '101',
    });
  });

  it('ignores malformed prefill values', () => {
    const values = journalFormFromPrefill(
      getter('new=1&symbol=<script>&side=sideways&entry_price=-5&signal_event_id=abc'),
      '2026-12-10',
    );
    expect(values).toEqual(emptyJournalForm('2026-12-10'));
    expect(hasLogTradePrefill(getter('new=0'))).toBe(false);
  });
});

describe('"Log as paper trade" (#305)', () => {
  const signal = {
    symbol: 'TLKM',
    detector: 'Triangle',
    subType: 'Ascending breakout',
    signalDate: '2026-03-02',
    direction: 'bearish' as const,
    horizon: 10,
    stopPrice: 4300,
    targetPrice: null,
    signalEventId: 55,
  };

  it('links to the journal with the signal and no entry price', () => {
    const href = new URL(buildPaperTradeHref(signal), 'http://x');
    expect(href.pathname).toBe('/journal');
    const get = (k: string) => href.searchParams.get(k);
    expect(get('paper')).toBe('1');
    expect(get('side')).toBe('short');
    expect(get('stop_price')).toBe('4300');
    expect(get('target_price')).toBeNull();
    expect(get('entry_price')).toBeNull();
    expect(get('signal_event_id')).toBe('55');
    expect(readPaperTradeInfo(get)).toEqual({
      detector: 'Triangle',
      subType: 'Ascending breakout',
      signalDate: '2026-03-02',
      horizon: 10,
    });
  });

  it('ignores malformed or non-paper links', () => {
    const from = (q: string) => {
      const params = new URLSearchParams(q);
      return readPaperTradeInfo((k) => params.get(k));
    };
    expect(from('new=1&symbol=TLKM')).toBeNull();
    expect(from('paper=1&detector=X&signal_date=2026-02-30&horizon=10')).toBeNull();
    expect(from('paper=1&detector=X&signal_date=2026-03-02&horizon=0')).toBeNull();
    expect(from('paper=1&signal_date=2026-03-02&horizon=5')).toBeNull();
  });

  it('writes a thesis with detector, date and horizon', () => {
    expect(
      paperTradeThesis({ detector: 'Divergence', subType: null, signalDate: '2026-03-02', horizon: 20 }, (d) => d),
    ).toBe('Paper trade, no real money. Divergence signal on 2026-03-02, +20d horizon, entry at the next open.');
  });

  it('takes the next open after the signal, or the close when the open is missing', () => {
    const points = [
      { date: '2026-03-04', open: null, close: 4080 },
      { date: '2026-03-02', open: 4000, close: 4050 },
      { date: '2026-03-03', open: 4060, close: 4100 },
    ];
    expect(nextOpenAfter(points, '2026-03-02')).toEqual({ date: '2026-03-03', price: 4060 });
    expect(nextOpenAfter(points, '2026-03-03')).toEqual({ date: '2026-03-04', price: 4080 });
    expect(nextOpenAfter(points, '2026-03-04')).toBeNull();
  });

  it('picks the shortest chart range that reaches the signal', () => {
    expect(chartRangeSince('2026-03-01', '2026-03-20')).toBe('3M');
    expect(chartRangeSince('2025-06-01', '2026-03-20')).toBe('1Y');
    expect(chartRangeSince('2023-01-01', '2026-03-20')).toBe('5Y');
    expect(chartRangeSince('2018-01-01', '2026-03-20')).toBe('ALL');
  });

  it('reads a screener timestamp as the UTC bar date', () => {
    expect(isoDateFromUnix(Date.UTC(2026, 2, 2) / 1000)).toBe('2026-03-02');
  });
});

describe('describeSignalAgreement', () => {
  it('labels each case', () => {
    expect(describeSignalAgreement(null, 'closed')).toBeNull();
    expect(describeSignalAgreement(SIGNAL, 'closed')).toEqual({
      label: 'Agrees',
      detail: 'Signal +20d outcome: hit',
      tone: 'positive',
    });
    expect(describeSignalAgreement({ ...SIGNAL, agrees: false }, 'closed')?.label).toBe('Disagrees');
    expect(describeSignalAgreement({ ...SIGNAL, agrees: null, side_matches: false }, 'open')?.label).toBe(
      'Opposite side',
    );
    expect(describeSignalAgreement({ ...SIGNAL, agrees: null }, 'open')?.label).toBe('Trade open');
    expect(describeSignalAgreement({ ...SIGNAL, agrees: null, outcome_status: null }, 'closed')?.detail).toBe(
      'Signal +20d outcome: not graded',
    );
  });
});

describe('list URL state', () => {
  it('parses and rebuilds filters with a one-based page', () => {
    const state = parseJournalUrlState(getter('status=closed&ticker=bbca&page=3'));
    expect(state).toEqual({ status: 'closed', symbol: 'BBCA', page: 2 });
    expect(buildJournalSearchParams(state)).toBe('status=closed&ticker=BBCA&page=3');
    expect(toJournalTradesParams(state, 25)).toEqual({ limit: 25, offset: 50, status: 'closed', symbol: 'BBCA' });
  });

  it('falls back to defaults for junk', () => {
    const state = parseJournalUrlState(getter('status=won&ticker=%3Cb%3E&page=-2'));
    expect(state).toEqual({ status: 'all', symbol: '', page: 0 });
    expect(buildJournalSearchParams(state)).toBe('');
    expect(toJournalTradesParams(state)).toEqual({ limit: 25, offset: 0 });
  });
});

describe('toneOf', () => {
  it('maps signs to tones', () => {
    expect(toneOf(5)).toBe('positive');
    expect(toneOf(-1)).toBe('negative');
    expect(toneOf(0)).toBe('neutral');
    expect(toneOf(null)).toBe('neutral');
  });
});
