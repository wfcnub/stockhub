import { describe, expect, it } from 'vitest';
import type { ChartDataPoint } from '@/types';
import {
  computeAtr,
  computeTradeTicket,
  idxTickSize,
  resolveStop,
  rMultipleTargets,
  roundToTick,
  structuralLow,
} from './positionSizer';

function bar(high: number, low: number, close: number, i = 0): ChartDataPoint {
  return {
    date: `2026-01-${String(i + 1).padStart(2, '0')}`,
    price: { open: close, high, low, close, volume: 1000 },
    indicators: {},
  } as ChartDataPoint;
}

describe('IDX tick sizes', () => {
  it('uses the IDX price bands', () => {
    expect(idxTickSize(150)).toBe(1);
    expect(idxTickSize(200)).toBe(2);
    expect(idxTickSize(1995)).toBe(5);
    expect(idxTickSize(2000)).toBe(10);
    expect(idxTickSize(9000)).toBe(25);
  });

  it('rounds stops down and targets to the nearest tick', () => {
    expect(roundToTick(1003, 'down')).toBe(1000);
    expect(roundToTick(1003)).toBe(1005);
    expect(roundToTick(9012)).toBe(9000);
  });
});

describe('computeAtr', () => {
  it('equals the constant true range of a flat series', () => {
    const points = Array.from({ length: 30 }, (_, i) => bar(110, 100, 105, i));
    expect(computeAtr(points, 14)).toBeCloseTo(10, 6);
  });

  it('counts gaps through the previous close', () => {
    const points = [bar(110, 100, 105, 0), ...Array.from({ length: 3 }, (_, i) => bar(130, 125, 128, i + 1))];
    // First TR spans the gap from 105 to 130 (25); then 5, 5.
    expect(computeAtr(points, 3)).toBeCloseTo((25 + 5 + 5) / 3, 6);
  });

  it('needs period + 1 bars', () => {
    expect(computeAtr([bar(1, 1, 1)], 14)).toBeNull();
  });
});

describe('stops', () => {
  const points = Array.from({ length: 30 }, (_, i) => bar(1050, 960 + i, 1000, i));

  it('finds the structural low over the lookback', () => {
    expect(structuralLow(points, 20)).toBe(970);
  });

  it('resolves each stop method and rounds down to the tick', () => {
    expect(resolveStop({ method: 'atr', entry: 1000, atr: 21, atrMultiple: 2 })).toBe(955);
    expect(resolveStop({ method: 'structure', entry: 1000, structureLow: 970 })).toBe(965);
    expect(resolveStop({ method: 'signal', entry: 1000, signalStop: 951 })).toBe(950);
    expect(resolveStop({ method: 'manual', entry: 1000, manualStop: 940 })).toBe(940);
    expect(resolveStop({ method: 'atr', entry: 1000, atr: null })).toBeNull();
    expect(resolveStop({ method: 'signal', entry: 1000, signalStop: null })).toBeNull();
  });
});

describe('computeTradeTicket', () => {
  it('sizes whole lots from the risk budget, after round-trip costs', () => {
    const ticket = computeTradeTicket({
      accountSize: 100_000_000,
      riskPct: 1,
      entry: 1000,
      stop: 950,
      targets: [{ label: '2R', price: 1100 }],
      roundTripFeeBps: 40,
    });

    // Risk per share = 50 + (1000 + 950) * 0.002 = 53.9; 1,000,000 / (53.9 * 100) = 185 lots.
    expect(ticket.issues).toEqual([]);
    expect(ticket.riskPerShare).toBeCloseTo(53.9, 6);
    expect(ticket.lots).toBe(185);
    expect(ticket.shares).toBe(18_500);
    expect(ticket.positionValue).toBe(18_500_000);
    expect(ticket.positionPctOfAccount).toBeCloseTo(18.5, 6);
    expect(ticket.maxLoss).toBeCloseTo(997_150, 4);
    expect(ticket.maxLoss).toBeLessThanOrEqual(ticket.riskBudget);
    expect(ticket.stopDistancePct).toBeCloseTo(5, 6);

    // Net reward per share = 100 - (1000 + 1100) * 0.002 = 95.8 -> net R:R 95.8 / 53.9.
    expect(ticket.targets).toHaveLength(1);
    expect(ticket.targets[0].netProfit).toBeCloseTo(1_772_300, 4);
    expect(ticket.targets[0].netRewardRisk).toBeCloseTo(95.8 / 53.9, 6);
    expect(ticket.targets[0].movePct).toBeCloseTo(10, 6);
  });

  it('caps the size by account cash and says so', () => {
    const ticket = computeTradeTicket({
      accountSize: 10_000_000,
      riskPct: 2,
      entry: 1000,
      stop: 995,
      targets: [],
      roundTripFeeBps: 0,
    });
    // Risk allows 400 lots, cash only 100.
    expect(ticket.lots).toBe(100);
    expect(ticket.issues).toEqual(['capped_by_account']);
  });

  it('returns no size when one lot exceeds the risk budget', () => {
    const ticket = computeTradeTicket({ accountSize: 1_000_000, riskPct: 0.25, entry: 9000, stop: 8000, targets: [] });
    expect(ticket.lots).toBe(0);
    expect(ticket.issues).toEqual(['risk_too_small']);
  });

  it('rejects invalid inputs', () => {
    expect(computeTradeTicket({ accountSize: 0, riskPct: 1, entry: 1000, stop: 900, targets: [] }).issues).toContain(
      'invalid_account',
    );
    expect(computeTradeTicket({ accountSize: 1e8, riskPct: 11, entry: 1000, stop: 900, targets: [] }).issues).toEqual([
      'invalid_risk',
    ]);
    expect(computeTradeTicket({ accountSize: 1e8, riskPct: 1, entry: 1000, stop: 1000, targets: [] }).issues).toEqual([
      'stop_not_below_entry',
    ]);
  });

  it('drops targets at or below the entry', () => {
    const ticket = computeTradeTicket({
      accountSize: 1e8,
      riskPct: 1,
      entry: 1000,
      stop: 950,
      targets: [
        { label: 'below', price: 990 },
        { label: '1R', price: 1050 },
      ],
    });
    expect(ticket.targets.map((target) => target.label)).toEqual(['1R']);
  });
});

describe('rMultipleTargets', () => {
  it('builds tick-rounded 1R/2R/3R targets', () => {
    expect(rMultipleTargets(1000, 952)).toEqual([
      { label: '1R', price: 1050 },
      { label: '2R', price: 1095 },
      { label: '3R', price: 1145 },
    ]);
    expect(rMultipleTargets(1000, 1000)).toEqual([]);
  });
});
