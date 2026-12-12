import { describe, expect, it } from 'vitest';
import { ApiError } from '@/lib/api';
import {
  LAB_DISCLAIMER,
  REALISED_DRAWDOWN_LABEL,
  capacitySkipShare,
  defaultDetector,
  defaultDraft,
  describeRule,
  edgeStatsParams,
  labErrorMessage,
  monthlyGrid,
  newRule,
  rulesHeadingNote,
  toLabRequest,
  validateDraft,
} from './strategyLab';

const divergence = { id: 'divergence', name: 'Divergence', directions: ['bullish'], horizons: [5, 10, 20, 60] };
const triangle = { id: 'triangle', name: 'Triangle', directions: ['bullish', 'bearish'], horizons: [5, 10, 20] };
const bearOnly = { id: 'bear', name: 'Bear', directions: ['bearish'], horizons: [20] };

describe('strategy lab copy', () => {
  it('keeps the wording the quant review asked for', () => {
    expect(LAB_DISCLAIMER).toBe(
      'Historical, in-sample, not validated. Entry at signal-day close (not executable after the evening sync; real fills are next open).',
    );
    expect(REALISED_DRAWDOWN_LABEL).toBe('Realised drawdown (understates intra-trade)');
  });
});

describe('defaultDraft and newRule', () => {
  it('starts on JCI, bullish only, +20 days, invalidation exits, 10 slots', () => {
    const draft = defaultDraft([divergence, triangle]);
    expect(draft.index).toBe('JCI');
    expect(draft.rules).toHaveLength(1);
    expect(draft.rules[0]).toMatchObject({ detectorId: 'divergence', direction: 'bullish', subTypes: [] });
    expect(draft).toMatchObject({ horizon: 20, exit: 'invalidation', maxPositions: 10, onePerTicker: true });
  });

  it('defaults to bullish when offered and to both directions otherwise', () => {
    expect(newRule(triangle).direction).toBe('bullish');
    expect(newRule(bearOnly).direction).toBeNull();
    expect(newRule(triangle).key).not.toBe(newRule(triangle).key);
  });

  it('has no rule without detectors', () => {
    expect(defaultDraft([]).rules).toEqual([]);
  });
});

describe('toLabRequest', () => {
  it('maps the draft to the API body, sending null for empty choices', () => {
    const draft = defaultDraft([triangle]);
    draft.rules[0].subTypes = ['ascending'];
    expect(toLabRequest(draft)).toEqual({
      rules: [{ detector_id: 'triangle', sub_types: ['ascending'], direction: 'bullish' }],
      index_code: 'JCI',
      liquidity_tiers: null,
      start: null,
      end: null,
      horizon: 20,
      exit: 'invalidation',
      max_positions: 10,
      one_per_ticker: true,
      seed: 0,
      split: false,
    });
    expect(toLabRequest({ ...draft, liquidityTiers: ['high'], start: '2024-01-01' })).toMatchObject({
      liquidity_tiers: ['high'],
      start: '2024-01-01',
    });
    expect(toLabRequest({ ...draft, split: true })).toMatchObject({ split: true });
  });
});

describe('validateDraft', () => {
  it('accepts the default', () => {
    expect(validateDraft(defaultDraft([divergence]), [divergence])).toEqual([]);
  });

  it('flags no rules, too many rules, reversed dates, bad positions and ungraded horizons', () => {
    const base = defaultDraft([divergence]);
    expect(validateDraft({ ...base, rules: [] }, [divergence])).toEqual(['Add at least one rule.']);
    const nine = Array.from({ length: 9 }, () => newRule(divergence));
    expect(validateDraft({ ...base, rules: nine }, [divergence])).toEqual(['Use at most 8 rules.']);
    expect(validateDraft({ ...base, start: '2025-02-01', end: '2025-01-01' }, [divergence])).toEqual([
      'The start date is after the end date.',
    ]);
    expect(validateDraft({ ...base, maxPositions: 0 }, [divergence])).toHaveLength(1);
    expect(validateDraft({ ...base, maxPositions: Number.NaN }, [divergence])).toHaveLength(1);
    expect(validateDraft({ ...base, seed: -1 }, [divergence])).toEqual([
      'The seed must be a whole number from 0 to 2147483647.',
    ]);
    const tri = defaultDraft([triangle, triangle]);
    tri.rules.push(newRule(triangle));
    expect(validateDraft({ ...tri, horizon: 60 }, [triangle])).toEqual(['Triangle is not graded at +60 days.']);
  });
});

describe('edgeStatsParams', () => {
  it('filters on the sub-type only when exactly one is picked', () => {
    const rule = { detectorId: 'triangle', subTypes: ['ascending'], direction: 'bullish' as const };
    expect(edgeStatsParams(rule, 20, 'JCI')).toEqual({
      detector_id: 'triangle',
      horizon: 20,
      index_code: 'JCI',
      sub_type: 'ascending',
      direction: 'bullish',
    });
    expect(edgeStatsParams({ ...rule, subTypes: ['ascending', 'symmetrical'], direction: null }, 5, null)).toEqual({
      detector_id: 'triangle',
      horizon: 5,
    });
  });
});

describe('monthlyGrid', () => {
  it('lays months into year rows and compounds the year', () => {
    const rows = monthlyGrid([
      { year: 2025, month: 2, return_pct: 10, trades: 3 },
      { year: 2024, month: 12, return_pct: -5, trades: 1 },
      { year: 2025, month: 3, return_pct: 10, trades: 2 },
    ]);
    expect(rows.map((r) => r.year)).toEqual([2024, 2025]);
    expect(rows[0].months[11]?.return_pct).toBe(-5);
    expect(rows[0].months.filter(Boolean)).toHaveLength(1);
    expect(rows[1].total).toBeCloseTo(21);
    expect(monthlyGrid([])).toEqual([]);
  });
});

describe('capacitySkipShare', () => {
  const stats = {
    n: 0,
    win_rate: null,
    avg_return_pct: null,
    median_return_pct: null,
    profit_factor: null,
    avg_hold_bars: null,
  };
  it('divides capacity skips by resolved signals', () => {
    const portfolio = { skipped_capacity: 25 } as never;
    expect(capacitySkipShare({ all_signals: { ...stats, n: 100 }, portfolio })).toBe(0.25);
    expect(capacitySkipShare({ all_signals: stats, portfolio })).toBeNull();
  });
});

describe('describeRule', () => {
  it('names the detector, sub-types and direction', () => {
    const name = (id: string) => (id === 'triangle' ? 'Triangle' : id);
    expect(
      describeRule({ detectorId: 'triangle', subTypes: ['ascending', 'symmetrical'], direction: 'bullish' }, name),
    ).toBe('Triangle · ascending or symmetrical · bullish');
    expect(describeRule({ detectorId: 'x', subTypes: [], direction: null }, name)).toBe('x · both directions');
  });
});

describe('labErrorMessage', () => {
  it('shows the backend reason for 400 and 404 without the status suffix', () => {
    expect(labErrorMessage(new ApiError('Too many signals (HTTP 400)', 400))).toBe('Too many signals');
    expect(labErrorMessage(new ApiError('Server error (HTTP 500)', 500))).toBe('Server error (HTTP 500)');
    expect(labErrorMessage(new Error('boom'))).toBe('boom');
    expect(labErrorMessage('x')).toBe('The audit failed.');
  });
});

describe('long-only defaults and the direction-aware heading (#303)', () => {
  it('starts on the first detector with bullish signals, long only, on the IDX composite', () => {
    const draft = defaultDraft([bearOnly, triangle, divergence]);
    expect(draft.rules).toHaveLength(1);
    expect(draft.rules[0]).toMatchObject({ detectorId: 'triangle', direction: 'bullish' });
    expect(draft.index).toBe('JCI');
    expect(toLabRequest(draft).rules[0].direction).toBe('bullish');
  });

  it('falls back to the first detector when none has bullish signals', () => {
    expect(defaultDetector([bearOnly])?.id).toBe('bear');
    expect(defaultDetector([])).toBeUndefined();
  });

  it('says a signal is a buy only when every rule is long', () => {
    const detectors = [divergence, triangle, bearOnly];
    expect(rulesHeadingNote([{ detectorId: 'triangle', direction: 'bullish' }], detectors)).toBe(
      'a signal from any rule is a buy',
    );
    expect(rulesHeadingNote([{ detectorId: 'divergence', direction: null }], detectors)).toBe(
      'a signal from any rule is a buy',
    );
    expect(rulesHeadingNote([{ detectorId: 'triangle', direction: 'bearish' }], detectors)).toBe(
      'a signal from any rule is a short sale',
    );
    expect(rulesHeadingNote([{ detectorId: 'bear', direction: null }], detectors)).toBe(
      'a signal from any rule is a short sale',
    );
    expect(rulesHeadingNote([{ detectorId: 'triangle', direction: null }], detectors)).toBe(
      'a bullish signal from any rule is a buy, a bearish one is a short sale',
    );
    expect(
      rulesHeadingNote(
        [
          { detectorId: 'divergence', direction: 'bullish' },
          { detectorId: 'triangle', direction: 'bearish' },
        ],
        detectors,
      ),
    ).toBe('a bullish signal from any rule is a buy, a bearish one is a short sale');
  });
});
