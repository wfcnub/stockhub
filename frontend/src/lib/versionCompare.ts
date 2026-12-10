import type { VersionCompareHorizon, VersionCompareParams } from '@/types';
import { isLowSample } from './signalAudit';

/** Route of the detector version A/B page (#188). */
export const VERSION_COMPARE_PATH = '/detectors/compare';

export interface VersionCompareUrlState {
  detector: string | null;
  versionA: string | null;
  versionB: string | null;
  index: string | null;
}

const clean = (value: string | null): string | null => {
  const trimmed = value?.trim();
  return trimmed ? trimmed : null;
};

export function parseVersionCompareUrlState(get: (key: string) => string | null): VersionCompareUrlState {
  return {
    detector: clean(get('detector')),
    versionA: clean(get('a')),
    versionB: clean(get('b')),
    index: clean(get('index'))?.toUpperCase() ?? null,
  };
}

export function buildVersionCompareSearchParams(state: VersionCompareUrlState): string {
  const params = new URLSearchParams();
  if (state.detector) params.set('detector', state.detector);
  if (state.versionA) params.set('a', state.versionA);
  if (state.versionB) params.set('b', state.versionB);
  if (state.index) params.set('index', state.index);
  return params.toString();
}

/** API params; versions left out let the backend pick its defaults (default version vs newest other). */
export function toVersionCompareParams(detector: string, state: VersionCompareUrlState): VersionCompareParams {
  const params: VersionCompareParams = { detector_id: detector };
  if (state.versionA) params.version_a = state.versionA;
  if (state.versionB) params.version_b = state.versionB;
  if (state.index) params.index_code = state.index;
  return params;
}

/** A difference of two rates (0..1) in percentage points, e.g. `+3.2 pp`. */
export function formatPpDiff(diff: number | null | undefined, digits = 1): string {
  if (diff === null || diff === undefined || !Number.isFinite(diff)) return '—';
  const pp = diff * 100;
  const rounded = Number(pp.toFixed(digits));
  const sign = rounded > 0 ? '+' : rounded < 0 ? '−' : '';
  return `${sign}${Math.abs(rounded).toFixed(digits)} pp`;
}

/** A difference of two percentages, e.g. `+0.42%`, with a real minus sign. */
export function formatPctDiff(diff: number | null | undefined, digits = 2): string {
  if (diff === null || diff === undefined || !Number.isFinite(diff)) return '—';
  const rounded = Number(diff.toFixed(digits));
  const sign = rounded > 0 ? '+' : rounded < 0 ? '−' : '';
  return `${sign}${Math.abs(rounded).toFixed(digits)}%`;
}

export type CompareVerdict = 'empty' | 'low_sample' | 'b_better' | 'a_better' | 'overlap' | 'no_ci';

export interface CompareVerdictCopy {
  verdict: CompareVerdict;
  label: string;
}

/**
 * Plain reading of the baseline-excess difference at one horizon. A version only "beats" the other
 * when both samples are large enough and the two bootstrap 95% CIs do not overlap.
 */
export function compareVerdict(row: Pick<VersionCompareHorizon, 'a' | 'b'>): CompareVerdictCopy {
  const { a, b } = row;
  if (a.n === 0 || b.n === 0) {
    return { verdict: 'empty', label: 'Not comparable yet: one version has no resolved signals' };
  }
  if (isLowSample(a) || isLowSample(b)) {
    return { verdict: 'low_sample', label: 'Too few resolved signals to tell the versions apart' };
  }
  const aLow = a.baseline_excess_ci_low ?? null;
  const aHigh = a.baseline_excess_ci_high ?? null;
  const bLow = b.baseline_excess_ci_low ?? null;
  const bHigh = b.baseline_excess_ci_high ?? null;
  if (aLow === null || aHigh === null || bLow === null || bHigh === null) {
    return { verdict: 'no_ci', label: 'No confidence interval yet, so the difference is not tested' };
  }
  if (bLow > aHigh) return { verdict: 'b_better', label: 'Version B beat version A: the 95% CIs do not overlap' };
  if (aLow > bHigh) return { verdict: 'a_better', label: 'Version A beat version B: the 95% CIs do not overlap' };
  return { verdict: 'overlap', label: 'No clear difference: the 95% CIs overlap' };
}

/** `-0.92% to +0.82%`, or null when either bound is missing. */
export function formatCiRange(
  low: number | null | undefined,
  high: number | null | undefined,
  format: (value: number) => string,
): string | null {
  if (low === null || low === undefined || high === null || high === undefined) return null;
  return `${format(low)} to ${format(high)}`;
}
