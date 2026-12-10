/**
 * Trade ticket and position sizer (#152).
 *
 * Pure, manual planning math only: no broker connection and no order execution. Long trades only,
 * matching the bullish detectors. All prices are in the ticker's quote currency.
 */

import type { ChartDataPoint } from '@/types';

/** Indonesian Stock Exchange board lot. */
export const IDX_LOT_SIZE = 100;
/** Round-trip cost assumed by the signal history evaluation (SIGNAL_HISTORY.md), in basis points. */
export const DEFAULT_ROUND_TRIP_FEE_BPS = 40;
export const DEFAULT_RISK_PCT = 1;
export const RISK_PCT_PRESETS = [0.25, 0.5, 1, 2] as const;
export const DEFAULT_ATR_PERIOD = 14;
export const DEFAULT_ATR_MULTIPLE = 2;
export const DEFAULT_STRUCTURE_LOOKBACK = 20;
export const DEFAULT_R_MULTIPLES = [1, 2, 3] as const;
export const MAX_RISK_PCT = 10;

/** IDX price fractions (tick sizes) by price band. */
export function idxTickSize(price: number): number {
  if (price < 200) return 1;
  if (price < 500) return 2;
  if (price < 2000) return 5;
  if (price < 5000) return 10;
  return 25;
}

/** Rounds a price to its tick: `down` for stops (never tighter than asked), `nearest` otherwise. */
export function roundToTick(price: number, mode: 'down' | 'nearest' = 'nearest', tickSize = idxTickSize): number {
  if (!Number.isFinite(price) || price <= 0) return price;
  const tick = tickSize(price);
  const steps = price / tick;
  const rounded = mode === 'down' ? Math.floor(steps + 1e-9) : Math.round(steps);
  return Math.max(tick, rounded * tick);
}

/**
 * Average True Range with Wilder smoothing over the last bars of the series.
 * Returns null when there are fewer than `period + 1` bars with a full high/low/close.
 */
export function computeAtr(points: readonly ChartDataPoint[], period = DEFAULT_ATR_PERIOD): number | null {
  const bars = points.filter(
    (point) => point.price.high !== null && point.price.low !== null && Number.isFinite(point.price.close),
  );
  if (bars.length < period + 1) return null;

  const trueRanges: number[] = [];
  for (let i = 1; i < bars.length; i += 1) {
    const high = bars[i].price.high as number;
    const low = bars[i].price.low as number;
    const prevClose = bars[i - 1].price.close;
    trueRanges.push(Math.max(high - low, Math.abs(high - prevClose), Math.abs(low - prevClose)));
  }

  let atr = trueRanges.slice(0, period).reduce((sum, value) => sum + value, 0) / period;
  for (let i = period; i < trueRanges.length; i += 1) {
    atr = (atr * (period - 1) + trueRanges[i]) / period;
  }
  return atr;
}

/** Lowest low of the last `lookback` bars (a structural stop sits just below it). */
export function structuralLow(points: readonly ChartDataPoint[], lookback = DEFAULT_STRUCTURE_LOOKBACK): number | null {
  const lows = points
    .slice(-lookback)
    .map((point) => point.price.low)
    .filter((low): low is number => low !== null && Number.isFinite(low));
  return lows.length > 0 ? Math.min(...lows) : null;
}

export type StopMethod = 'atr' | 'structure' | 'signal' | 'manual';

export interface StopInputs {
  method: StopMethod;
  entry: number;
  atr?: number | null;
  atrMultiple?: number;
  structureLow?: number | null;
  signalStop?: number | null;
  manualStop?: number | null;
}

/** The stop price for a method, rounded down to the tick; null when the method has no input. */
export function resolveStop(inputs: StopInputs): number | null {
  let raw: number | null | undefined;
  switch (inputs.method) {
    case 'atr':
      raw =
        inputs.atr !== null && inputs.atr !== undefined
          ? inputs.entry - (inputs.atrMultiple ?? DEFAULT_ATR_MULTIPLE) * inputs.atr
          : null;
      break;
    case 'structure':
      // One tick under the swing low, so the low itself does not trigger the stop.
      raw =
        inputs.structureLow !== null && inputs.structureLow !== undefined
          ? inputs.structureLow - idxTickSize(inputs.structureLow)
          : null;
      break;
    case 'signal':
      raw = inputs.signalStop;
      break;
    case 'manual':
      raw = inputs.manualStop;
      break;
  }
  if (raw === null || raw === undefined || !Number.isFinite(raw) || raw <= 0) return null;
  return roundToTick(raw, 'down');
}

export interface TradeTicketInputs {
  accountSize: number;
  riskPct: number;
  entry: number;
  stop: number;
  /** Target prices; an explicit signal target can be added next to the R-multiple targets. */
  targets: readonly { label: string; price: number }[];
  roundTripFeeBps?: number;
  lotSize?: number;
}

export interface TradeTarget {
  label: string;
  price: number;
  /** Net profit for the whole position after the round-trip cost. */
  netProfit: number;
  /** Net reward-to-risk, both legs after costs. */
  netRewardRisk: number;
  /** Move from entry in percent. */
  movePct: number;
}

export type TradeTicketIssue =
  | 'invalid_account'
  | 'invalid_risk'
  | 'invalid_entry'
  | 'stop_not_below_entry'
  | 'risk_too_small'
  | 'capped_by_account';

export interface TradeTicket {
  shares: number;
  lots: number;
  positionValue: number;
  positionPctOfAccount: number;
  riskBudget: number;
  /** Loss if the stop fills exactly, including the round-trip cost. */
  maxLoss: number;
  maxLossPctOfAccount: number;
  riskPerShare: number;
  stopDistancePct: number;
  targets: TradeTarget[];
  /** Blocking issues produce no size; `capped_by_account` is a warning on a valid ticket. */
  issues: TradeTicketIssue[];
}

const EMPTY_TICKET: Omit<TradeTicket, 'issues'> = {
  shares: 0,
  lots: 0,
  positionValue: 0,
  positionPctOfAccount: 0,
  riskBudget: 0,
  maxLoss: 0,
  maxLossPctOfAccount: 0,
  riskPerShare: 0,
  stopDistancePct: 0,
  targets: [],
};

/** Per-share cost of a buy at `entry` and a sell at `exit`, half the round-trip rate on each leg. */
function costPerShare(entry: number, exit: number, feeBps: number): number {
  return ((entry + exit) * feeBps) / 2 / 10_000;
}

export function computeTradeTicket(inputs: TradeTicketInputs): TradeTicket {
  const feeBps = Math.max(0, inputs.roundTripFeeBps ?? DEFAULT_ROUND_TRIP_FEE_BPS);
  const lotSize = Math.max(1, Math.floor(inputs.lotSize ?? IDX_LOT_SIZE));
  const { accountSize, riskPct, entry, stop } = inputs;

  const issues: TradeTicketIssue[] = [];
  if (!Number.isFinite(accountSize) || accountSize <= 0) issues.push('invalid_account');
  if (!Number.isFinite(riskPct) || riskPct <= 0 || riskPct > MAX_RISK_PCT) issues.push('invalid_risk');
  if (!Number.isFinite(entry) || entry <= 0) issues.push('invalid_entry');
  else if (!Number.isFinite(stop) || stop <= 0 || stop >= entry) issues.push('stop_not_below_entry');
  if (issues.length > 0) return { ...EMPTY_TICKET, issues };

  const riskBudget = (accountSize * riskPct) / 100;
  const riskPerShare = entry - stop + costPerShare(entry, stop, feeBps);
  const buyCostPerShare = entry * (1 + feeBps / 2 / 10_000);

  const lotsByRisk = Math.floor(riskBudget / (riskPerShare * lotSize));
  const lotsByCash = Math.floor(accountSize / (buyCostPerShare * lotSize));
  const lots = Math.max(0, Math.min(lotsByRisk, lotsByCash));
  if (lots === 0) {
    return {
      ...EMPTY_TICKET,
      riskBudget,
      riskPerShare,
      stopDistancePct: ((entry - stop) / entry) * 100,
      issues: ['risk_too_small'],
    };
  }
  if (lotsByCash < lotsByRisk) issues.push('capped_by_account');

  const shares = lots * lotSize;
  const positionValue = shares * entry;
  const maxLoss = shares * riskPerShare;

  const targets = inputs.targets
    .filter((target) => Number.isFinite(target.price) && target.price > entry)
    .map((target) => {
      const netRewardPerShare = target.price - entry - costPerShare(entry, target.price, feeBps);
      return {
        label: target.label,
        price: target.price,
        netProfit: shares * netRewardPerShare,
        netRewardRisk: netRewardPerShare / riskPerShare,
        movePct: ((target.price - entry) / entry) * 100,
      };
    });

  return {
    shares,
    lots,
    positionValue,
    positionPctOfAccount: (positionValue / accountSize) * 100,
    riskBudget,
    maxLoss,
    maxLossPctOfAccount: (maxLoss / accountSize) * 100,
    riskPerShare,
    stopDistancePct: ((entry - stop) / entry) * 100,
    targets,
    issues,
  };
}

/** R-multiple targets (gross, before costs) rounded to the tick. */
export function rMultipleTargets(
  entry: number,
  stop: number,
  multiples: readonly number[] = DEFAULT_R_MULTIPLES,
): { label: string; price: number }[] {
  if (!(entry > 0) || !(stop > 0) || stop >= entry) return [];
  return multiples.map((multiple) => ({
    label: `${multiple}R`,
    price: roundToTick(entry + multiple * (entry - stop)),
  }));
}

export const TRADE_TICKET_ISSUE_COPY: Record<TradeTicketIssue, string> = {
  invalid_account: 'Enter an account size above 0.',
  invalid_risk: `Risk per trade must be above 0% and at most ${MAX_RISK_PCT}%.`,
  invalid_entry: 'Enter an entry price above 0.',
  stop_not_below_entry: 'The stop must be below the entry for a long trade.',
  risk_too_small: 'The risk budget is too small for one lot at this stop. Widen the risk or tighten the stop.',
  capped_by_account: 'Size capped by account cash: the full risk budget would need more money than the account holds.',
};
