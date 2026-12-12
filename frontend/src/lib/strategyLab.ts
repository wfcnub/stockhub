import { ApiError } from '@/lib/api';
import type {
  DetectorRegistryItem,
  LabAuditRequest,
  LabAuditResponse,
  LabMonth,
  LabTier,
  SignalSummaryParams,
} from '@/types';

/** Route of the strategy lab (#153). */
export const STRATEGY_LAB_PATH = '/lab';

/** Required wording (quant review of #153): shown above every lab result. */
export const LAB_DISCLAIMER =
  'Historical, in-sample, not validated. Entry at signal-day close (not executable after the evening sync; real fills are next open).';
/** Required wording: equity only moves on exits, so the drawdown is a floor of the real one. */
export const REALISED_DRAWDOWN_LABEL = 'Realised drawdown (understates intra-trade)';

export const MAX_RULES = 8;
export const LAB_HORIZONS = [5, 10, 20, 60] as const;
export type LabHorizon = (typeof LAB_HORIZONS)[number];
export const LAB_TIERS: readonly LabTier[] = ['low', 'mid', 'high'];
export const DEFAULT_INDEX = 'JCI';
/** Warn when more than this share of resolved signals could not be taken because every slot was busy. */
export const CAPACITY_WARNING_SHARE = 0.2;
export const MAX_SEED = 2147483647;

export type LabDirection = 'bullish' | 'bearish';

export interface LabRuleDraft {
  /** Stable React key; not sent. */
  key: number;
  detectorId: string;
  subTypes: string[];
  direction: LabDirection | null;
}

export interface LabDraft {
  rules: LabRuleDraft[];
  index: string | null;
  start: string;
  end: string;
  horizon: LabHorizon;
  exit: LabAuditRequest['exit'];
  maxPositions: number;
  onePerTicker: boolean;
  liquidityTiers: LabTier[];
  /** Seed of the same-day tie-break (#272); another seed shows how much the result leans on it. */
  seed: number;
  /** Also run the dev and test halves separately (#284, #289). */
  split: boolean;
}

let nextKey = 1;
const newKey = () => nextKey++;

/**
 * A new rule for a detector. Bullish only by default (quant review of #153): most IDX names cannot be
 * shorted by retail accounts, so bearish signals simulated as shorts would flatter or distort JCI results.
 */
export function newRule(detector: Pick<DetectorRegistryItem, 'id' | 'directions'>): LabRuleDraft {
  return {
    key: newKey(),
    detectorId: detector.id,
    subTypes: [],
    direction: detector.directions.includes('bullish') ? 'bullish' : null,
  };
}

/**
 * The detector a new rule starts with (#303): the first one that has bullish signals, so a fresh Lab
 * runs a long-only audit, else the first detector.
 */
export function defaultDetector<T extends Pick<DetectorRegistryItem, 'directions'>>(
  detectors: readonly T[],
): T | undefined {
  return detectors.find((d) => d.directions.includes('bullish')) ?? detectors[0];
}

/**
 * The note next to the Rules heading (#303): what a signal does follows the direction setting. A rule
 * on "both directions" counts as bearish when its detector has bearish signals.
 */
export function rulesHeadingNote(
  rules: readonly Pick<LabRuleDraft, 'detectorId' | 'direction'>[],
  detectors: readonly Pick<DetectorRegistryItem, 'id' | 'directions'>[],
): string {
  let long = false;
  let short = false;
  for (const rule of rules) {
    const directions = detectors.find((d) => d.id === rule.detectorId)?.directions ?? [];
    if (rule.direction === 'bullish') long = true;
    else if (rule.direction === 'bearish') short = true;
    else {
      if (directions.includes('bullish') || directions.length === 0) long = true;
      if (directions.includes('bearish')) short = true;
    }
  }
  if (short && long) return 'a bullish signal from any rule is a buy, a bearish one is a short sale';
  if (short) return 'a signal from any rule is a short sale';
  return 'a signal from any rule is a buy';
}

export function defaultDraft(detectors: readonly Pick<DetectorRegistryItem, 'id' | 'directions'>[]): LabDraft {
  const first = defaultDetector(detectors);
  return {
    rules: first ? [newRule(first)] : [],
    index: DEFAULT_INDEX,
    start: '',
    end: '',
    horizon: 20,
    exit: 'invalidation',
    maxPositions: 10,
    onePerTicker: true,
    liquidityTiers: [],
    seed: 0,
    split: false,
  };
}

export function toLabRequest(draft: LabDraft): LabAuditRequest {
  return {
    rules: draft.rules.map((rule) => ({
      detector_id: rule.detectorId,
      sub_types: rule.subTypes.length ? rule.subTypes : null,
      direction: rule.direction,
    })),
    index_code: draft.index,
    liquidity_tiers: draft.liquidityTiers.length ? draft.liquidityTiers : null,
    start: draft.start || null,
    end: draft.end || null,
    horizon: draft.horizon,
    exit: draft.exit,
    max_positions: draft.maxPositions,
    one_per_ticker: draft.onePerTicker,
    seed: draft.seed,
    split: draft.split,
  };
}

/** Problems that would make the backend answer 400; shown before the request is sent. */
export function validateDraft(
  draft: LabDraft,
  detectors: readonly Pick<DetectorRegistryItem, 'id' | 'name' | 'horizons'>[],
): string[] {
  const errors: string[] = [];
  if (draft.rules.length === 0) errors.push('Add at least one rule.');
  if (draft.rules.length > MAX_RULES) errors.push(`Use at most ${MAX_RULES} rules.`);
  if (draft.start && draft.end && draft.start > draft.end) errors.push('The start date is after the end date.');
  if (!Number.isInteger(draft.maxPositions) || draft.maxPositions < 1 || draft.maxPositions > 100) {
    errors.push('Positions must be a whole number from 1 to 100.');
  }
  if (!Number.isInteger(draft.seed) || draft.seed < 0 || draft.seed > MAX_SEED) {
    errors.push(`The seed must be a whole number from 0 to ${MAX_SEED}.`);
  }
  for (const rule of draft.rules) {
    const detector = detectors.find((d) => d.id === rule.detectorId);
    if (detector && !detector.horizons.includes(draft.horizon)) {
      errors.push(`${detector.name} is not graded at +${draft.horizon} days.`);
    }
  }
  return [...new Set(errors)];
}

/**
 * Stats query for a rule's edge status. `/signals/summary` filters one sub-type at a time, so a rule
 * with several (or no) sub-types gets the detector-level verdict.
 */
export function edgeStatsParams(
  rule: Pick<LabRuleDraft, 'detectorId' | 'subTypes' | 'direction'>,
  horizon: LabHorizon,
  index: string | null,
): SignalSummaryParams {
  const params: SignalSummaryParams = { detector_id: rule.detectorId, horizon };
  if (index) params.index_code = index;
  if (rule.subTypes.length === 1) params.sub_type = rule.subTypes[0];
  if (rule.direction) params.direction = rule.direction;
  return params;
}

export interface MonthlyRow {
  year: number;
  months: Array<LabMonth | null>;
  /** Compounded return of the months shown. */
  total: number;
}

export function monthlyGrid(months: readonly LabMonth[]): MonthlyRow[] {
  const byYear = new Map<number, Array<LabMonth | null>>();
  for (const month of months) {
    const row = byYear.get(month.year) ?? Array<LabMonth | null>(12).fill(null);
    row[month.month - 1] = month;
    byYear.set(month.year, row);
  }
  return [...byYear.entries()]
    .sort(([a], [b]) => a - b)
    .map(([year, row]) => ({
      year,
      months: row,
      total: (row.reduce((acc, m) => acc * (1 + (m?.return_pct ?? 0) / 100), 1) - 1) * 100,
    }));
}

/** Share of resolved signals left out because every slot was busy, or null when nothing resolved. */
export function capacitySkipShare(result: Pick<LabAuditResponse, 'all_signals' | 'portfolio'>): number | null {
  const resolved = result.all_signals.n;
  return resolved > 0 ? result.portfolio.skipped_capacity / resolved : null;
}

export function describeRule(
  rule: Pick<LabRuleDraft, 'detectorId' | 'subTypes' | 'direction'>,
  detectorName: (id: string) => string,
): string {
  const parts = [detectorName(rule.detectorId)];
  if (rule.subTypes.length) parts.push(rule.subTypes.join(' or '));
  parts.push(rule.direction ?? 'both directions');
  return parts.join(' · ');
}

/** Plain copy for a failed audit run; 400/404 carry the backend's reason (too many signals, unknown index). */
export function labErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 400 || error.status === 404 || error.status === 422) {
      return error.message.replace(/\s*\(HTTP \d+\)$/, '');
    }
    return error.message;
  }
  return error instanceof Error ? error.message : 'The audit failed.';
}
