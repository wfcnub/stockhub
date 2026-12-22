import type {
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesApi,
  ISeriesPrimitive,
  SeriesAttachedParameter,
  SeriesMarker,
  SeriesType,
  Time,
} from 'lightweight-charts';
import type {
  AuditStats,
  DetectorMaturity,
  EdgeStatus,
  MarketRatingItem,
  ProfitStatus,
  SignalHistoryEvent,
  SignalMarketRating,
  SignalOutcome,
  SignalOutcomeStatus,
} from '@/types';
import { EDGE_STATUSES, PROFIT_STATUSES } from '@/types';
import type { DetectorRegistryEntry, SignalAuditHorizon } from '@/lib/chartPageState';
import type { ChartThemeColors } from '@/lib/chartTheme';

export const LOW_SAMPLE_THRESHOLD = 30;

export const EXPERIMENTAL_TOOLTIP_TEXT =
  'Experimental signal: historical evaluation showed weak or negative excess return vs random days. Shown for transparency.';

export function getOutcomeAtHorizon(event: SignalHistoryEvent, horizon: SignalAuditHorizon): SignalOutcome | null {
  return event.outcomes[String(horizon)] ?? null;
}

/**
 * Statistics on the Lab and Versions pages use one number locale, en (#303): `20,556` and `44.9%`.
 * The percentage helpers below already write "." decimals without grouping.
 */
export const STATS_NUMBER_LOCALE = 'en-US';
const statsCountFormat = new Intl.NumberFormat(STATS_NUMBER_LOCALE, { maximumFractionDigits: 0 });

/** A whole count in the stats locale: 20,556. */
export function formatStatCount(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return '—';
  }
  return statsCountFormat.format(Math.round(value));
}

export function formatSignedPct(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return '—';
  }
  const sign = value > 0 ? '+' : '';
  return `${sign}${value.toFixed(digits)}%`;
}

export function formatRatePct(rate: number | null | undefined, digits = 1): string {
  if (rate === null || rate === undefined || !Number.isFinite(rate)) {
    return '—';
  }
  return `${(rate * 100).toFixed(digits)}%`;
}

export function isLowSample(stats: Pick<AuditStats, 'n' | 'low_sample'>): boolean {
  return stats.low_sample || stats.n < LOW_SAMPLE_THRESHOLD;
}

export interface WinRateDisplay {
  /** Primary readout: raw counts (`hits/n`) when low sample, percentage when n >= 30. */
  primary: string;
  /** Secondary caption (e.g. `n=42` or `Low sample`). */
  secondary: string;
  lowSample: boolean;
}

export function formatWinRateDisplay(stats: AuditStats): WinRateDisplay {
  if (stats.n === 0) {
    return {
      primary: '0 / 0',
      secondary: stats.pending > 0 ? `${stats.pending} pending` : 'No resolved signals',
      lowSample: true,
    };
  }

  const low = isLowSample(stats);
  if (low) {
    return {
      primary: `${stats.hits} / ${stats.n}`,
      secondary: `hits (${stats.misses} miss · ${stats.invalidated} inv)`,
      lowSample: true,
    };
  }

  return {
    primary: formatRatePct(stats.win_rate, 1),
    secondary: `${stats.hits}/${stats.n} resolved`,
    lowSample: false,
  };
}

export type TrackRecordVerdict = 'positive' | 'neutral' | 'negative' | 'empty';

export interface TrackRecordDescription {
  verdict: TrackRecordVerdict;
  /**
   * Honest plain-English label: "No measurable edge", "Worse than random days", "Outperforms random days",
   * "Loses less than random", "Beats random entries, profit not proven" or "No resolved sample yet".
   */
  label: string;
  /** Formatted excess + 95% CI + n string when stats exist. */
  detail: string | null;
}

export function describeTrackRecordEdge(stats: AuditStats | null | undefined): TrackRecordDescription {
  if (!stats || stats.n === 0 || stats.baseline_excess_pct === null) {
    return {
      verdict: 'empty',
      label: 'No resolved sample yet',
      detail: null,
    };
  }

  // `baseline_excess_ci_*` is the range of this excess; `ci_low`/`ci_high` belong to the net return (#351).
  const low = stats.baseline_excess_ci_low ?? null;
  const high = stats.baseline_excess_ci_high ?? null;
  const excess = formatSignedPct(stats.baseline_excess_pct, 2);
  const hasRange = low !== null && high !== null;
  const detail = hasRange
    ? `${excess} vs random (95% CI ${formatSignedPct(low, 2)} to ${formatSignedPct(high, 2)}, n=${stats.n})`
    : `${excess} vs random (n=${stats.n})`;

  if (hasRange && high < 0) {
    return { verdict: 'negative', label: 'Worse than random days', detail };
  }
  if (hasRange && low > 0) {
    // Beating random is not making money: only a net range above zero reads as positive (#351).
    if (stats.ci_high !== null && stats.ci_high < 0) {
      return { verdict: 'neutral', label: LOSES_LESS_THAN_RANDOM_LABEL, detail };
    }
    if (stats.ci_low !== null && stats.ci_low > 0) {
      return { verdict: 'positive', label: 'Outperforms random days', detail };
    }
    return { verdict: 'neutral', label: EDGE_UNPROVEN_PROFIT_LABEL, detail };
  }
  return { verdict: 'neutral', label: 'No measurable edge', detail };
}

// ============ Edge gate (#186) ============

const VALID_EDGE_STATUSES = new Set<string>(EDGE_STATUSES);

/** Narrows an untrusted API value to a known edge status (unknown values count as "not reported"). */
export function toEdgeStatus(value: unknown): EdgeStatus | null {
  return typeof value === 'string' && VALID_EDGE_STATUSES.has(value) ? (value as EdgeStatus) : null;
}

/**
 * Edge label of one ticker's row (screener, confluence): the backend reads only the ticker's home index scope
 * and sends `unproven` when that scope has no stats (API_CONTRACT v1.27.3, #318). The pooled detector and
 * strategy labels from `GET /detectors` mix every market, so they never stand in for a row (#323).
 * Returns null when the row carries no status (older backends), which never hides a row.
 */
export function resolveTickerEdgeStatus(rowStatus: unknown): EdgeStatus | null {
  return toEdgeStatus(rowStatus);
}

// ============ Stats scope (#323) ============

/** `GET /detectors` labels and stats read the pooled `scope="ALL"`, which mixes IDX and US ETF outcomes. */
export const EDGE_ALL_MARKETS_LABEL = 'all markets';
export const EDGE_ALL_MARKETS_HINT =
  "Pooled across all markets (IDX and US ETFs), not measured on this ticker's home index alone.";

/** Where a stats number comes from: every market pooled, one index scope, or the ticker's own signals. */
export type StatsScope = { kind: 'all' } | { kind: 'index'; code: string | null } | { kind: 'ticker' };

export const ALL_MARKETS_SCOPE: StatsScope = { kind: 'all' };
/** A ticker's row label: its home index scope, code not known to the row. */
export const HOME_INDEX_SCOPE: StatsScope = { kind: 'index', code: null };
export const THIS_TICKER_SCOPE: StatsScope = { kind: 'ticker' };

export interface StatsScopeCopy {
  label: string;
  hint: string;
}

/** Maps an API `scope` field (`ALL` or an index code such as `JCI`) to a stats scope; null when absent. */
export function statsScopeFromApi(scope: string | null | undefined): StatsScope | null {
  const code = scope?.trim().toUpperCase();
  if (!code) return null;
  return code === 'ALL' ? { kind: 'all' } : { kind: 'index', code };
}

export function describeStatsScope(scope: StatsScope): StatsScopeCopy {
  switch (scope.kind) {
    case 'all':
      return { label: 'All markets', hint: EDGE_ALL_MARKETS_HINT };
    case 'index':
      return scope.code
        ? { label: `${scope.code} only`, hint: `Only signals from tickers in the ${scope.code} index scope.` }
        : { label: 'Home index', hint: "Only signals from tickers in this ticker's home index." };
    case 'ticker':
      return { label: 'This ticker', hint: "Only this ticker's own signals." };
  }
}

/** Whether the edge gate hides a row by default: only a proven `no_edge` verdict does. */
export function isEdgeGated(status: EdgeStatus | null): boolean {
  return status === 'no_edge';
}

export interface EdgeGateResult<T> {
  visible: T[];
  /** Rows hidden because their status is `no_edge` and experimental signals are off. */
  hiddenCount: number;
}

/** Hides `no_edge` rows unless the user opted into experimental signals. Actionable rows are never hidden (#351). */
export function applyEdgeGate<T>(
  items: readonly T[],
  showExperimental: boolean,
  getStatus: (item: T) => EdgeStatus | null,
  isActionable?: (item: T) => boolean,
): EdgeGateResult<T> {
  if (showExperimental) {
    return { visible: [...items], hiddenCount: 0 };
  }
  const visible = items.filter((item) => Boolean(isActionable?.(item)) || !isEdgeGated(getStatus(item)));
  return { visible, hiddenCount: items.length - visible.length };
}

/**
 * Screener rating filter (#351): when "Actionable only" is on, keep every row with `actionable === true`
 * even when its legacy pooled `edge_status` is `no_edge`. Otherwise delegate to the legacy edge gate while
 * still never hiding an `actionable` row.
 */
export function applyScreenerRatingFilter<T>(
  items: readonly T[],
  options: { actionableOnly: boolean; showExperimental: boolean },
  accessors: {
    getLegacyEdgeStatus: (item: T) => EdgeStatus | null;
    isActionable: (item: T) => boolean;
  },
): EdgeGateResult<T> {
  if (options.actionableOnly) {
    return { visible: items.filter(accessors.isActionable), hiddenCount: 0 };
  }
  return applyEdgeGate(items, options.showExperimental, accessors.getLegacyEdgeStatus, accessors.isActionable);
}

// ============ Per-market, per-direction calendar-block ratings (#351, #352, #353) ============

const VALID_PROFIT_STATUSES = new Set<string>(PROFIT_STATUSES);

/** Narrows an untrusted API value to a known profit status. */
export function toProfitStatus(value: unknown): ProfitStatus | null {
  return typeof value === 'string' && VALID_PROFIT_STATUSES.has(value) ? (value as ProfitStatus) : null;
}

export type MarketRatingTone = 'positive' | 'neutral' | 'warning';

export interface MarketRatingPresentation {
  label: string;
  description: string;
  tone: MarketRatingTone;
  /** True only for 20-bar `edge` + `profitable` (`!info_only`); the only state rendered in green. */
  actionable: boolean;
  /** True for 60-bar info-only ratings (never positive/green, never actionable). */
  infoOnly: boolean;
  /** Human-readable market name from the API (e.g. "US stocks", "IDX", "US ETFs"). */
  marketLabel: string | null;
  edgeStatus: EdgeStatus | null;
  profitStatus: ProfitStatus | null;
}

export const ACTIONABLE_BADGE_LABEL = 'Beats random and profitable';
export const ACTIONABLE_FILTER_LABEL = 'Actionable only';
export const LOSES_LESS_THAN_RANDOM_LABEL = 'Loses less than random';
export const EDGE_UNPROVEN_PROFIT_LABEL = 'Beats random entries, profit not proven';
export const NOTHING_ACTIONABLE_HEADING = 'Nothing actionable today';
export const NO_ACTIONABLE_DIVERGENCE_HEADING = 'No actionable divergence signals today';
export const NO_ACTIONABLE_TRIANGLE_HEADING = 'No actionable triangle signals today';
export const NOTHING_ACTIONABLE_DETAIL =
  'No signals in this view beat a random entry and are profitable after costs at the 20-bar horizon. An empty list is a normal result.';

/**
 * True only when the API attached a real per-market rating (`rating_market` is non-empty).
 * Endpoints without market ratings (such as `/signals/summary` and `/signals/compare`) send the default
 * `market_edge_status: "unproven"` with `rating_market: null`; those must fall back to the legacy `edge_status`.
 */
export function hasMarketRating(rating: Pick<SignalMarketRating, 'rating_market'> | null | undefined): boolean {
  return typeof rating?.rating_market === 'string' && rating.rating_market.trim().length > 0;
}

function formatRatedOnSuffix(
  rating: Pick<SignalMarketRating, 'rating_market_label' | 'block_count' | 'block_unit'>,
): string {
  const label = rating.rating_market_label?.trim() || null;
  const blocks =
    typeof rating.block_count === 'number' &&
    Number.isFinite(rating.block_count) &&
    rating.block_count > 0 &&
    rating.block_unit
      ? `${rating.block_count} ${rating.block_unit}${rating.block_count === 1 ? '' : 's'}`
      : null;
  if (label && blocks) return ` Rated on ${label} (${blocks}).`;
  if (label) return ` Rated on ${label}.`;
  if (blocks) return ` Rated over ${blocks}.`;
  return '';
}

/**
 * Turns a row/signal/stats market-rating payload into honest plain-English badge copy and colour tone (#351):
 * - Only 20-bar `actionable === true` (`!info_only`) gets `tone: 'positive'` (green) and "Beats random and profitable".
 * - `edge` + `losing` reads "Loses less than random" in a neutral colour, never green.
 * - 60-bar (`info_only === true`) is information only and never gets a positive badge.
 */
export function describeMarketRating(rating: SignalMarketRating | null | undefined): MarketRatingPresentation | null {
  if (!rating || !hasMarketRating(rating)) return null;
  const edgeStatus = toEdgeStatus(rating.market_edge_status);
  if (!edgeStatus) return null;

  const profitStatus = toProfitStatus(rating.profit_status);
  const infoOnly = Boolean(rating.info_only);
  const actionable = Boolean(rating.actionable) && !infoOnly;
  const marketLabel = rating.rating_market_label?.trim() || null;
  const ratedOn = formatRatedOnSuffix(rating);

  if (actionable) {
    return {
      label: ACTIONABLE_BADGE_LABEL,
      description: `Beat a random entry and was profitable after costs at the 20-bar horizon (95% calendar-block CIs above zero).${ratedOn}`,
      tone: 'positive',
      actionable: true,
      infoOnly: false,
      marketLabel,
      edgeStatus,
      profitStatus: profitStatus ?? 'profitable',
    };
  }

  if (infoOnly) {
    let label = 'Unproven (info only)';
    let tone: MarketRatingTone = 'neutral';
    if (edgeStatus === 'edge' && profitStatus === 'losing') {
      label = `${LOSES_LESS_THAN_RANDOM_LABEL} (info only)`;
    } else if (edgeStatus === 'edge' && profitStatus === 'profitable') {
      label = 'Beats random · profitable (info only)';
    } else if (edgeStatus === 'edge') {
      label = 'Beats random (info only)';
    } else if (edgeStatus === 'no_edge') {
      label = 'No edge (info only)';
      tone = 'warning';
    }
    return {
      label,
      description: `60-bar rating is information only and never marked actionable.${ratedOn}`,
      tone,
      actionable: false,
      infoOnly: true,
      marketLabel,
      edgeStatus,
      profitStatus,
    };
  }

  if (edgeStatus === 'edge' && profitStatus === 'losing') {
    return {
      label: LOSES_LESS_THAN_RANDOM_LABEL,
      description: `Beat a random entry after costs, but average net return was negative (95% CI below zero).${ratedOn}`,
      tone: 'neutral',
      actionable: false,
      infoOnly: false,
      marketLabel,
      edgeStatus,
      profitStatus,
    };
  }

  if (edgeStatus === 'edge') {
    return {
      label: EDGE_UNPROVEN_PROFIT_LABEL,
      description: `Beat a random entry after costs, but profitability is not proven yet (net return 95% CI crosses zero).${ratedOn}`,
      tone: 'neutral',
      actionable: false,
      infoOnly: false,
      marketLabel,
      edgeStatus,
      profitStatus,
    };
  }

  if (edgeStatus === 'no_edge') {
    return {
      label: 'No edge',
      description: `Did worse than a random entry after costs (95% CI of excess return below zero).${ratedOn}`,
      tone: 'warning',
      actionable: false,
      infoOnly: false,
      marketLabel,
      edgeStatus,
      profitStatus,
    };
  }

  return {
    label: 'Unproven',
    description: `Not enough evidence yet: the 95% CI crosses zero or the sample/block count is too small.${ratedOn}`,
    tone: 'neutral',
    actionable: false,
    infoOnly: false,
    marketLabel,
    edgeStatus,
    profitStatus,
  };
}

/**
 * Un-flipped stock average move for bearish signals on long-only markets (#351 req 5):
 * `stock avg +0.77%` when `direction === 'bearish'` and `stockAvgReturnPct` is finite, else null.
 */
export function formatStockAvgMove(
  stockAvgReturnPct: number | null | undefined,
  direction?: string | null,
): string | null {
  if (direction !== 'bearish') return null;
  if (stockAvgReturnPct === null || stockAvgReturnPct === undefined || !Number.isFinite(stockAvgReturnPct)) {
    return null;
  }
  return `stock avg ${formatSignedPct(stockAvgReturnPct)}`;
}

export const STOCK_AVG_MOVE_HINT =
  "The stock's own average price move over the horizon (un-flipped). Positive means the stock rose on average after this bearish signal.";

/**
 * Formats the net return range, excess return range, and signal count shown next to every positive
 * (`actionable === true`) badge (#351 Mirabel sign-off). Reads only `market_*` fields, never legacy pooled counts.
 */
export function formatActionableSummary(rating: SignalMarketRating | null | undefined): string | null {
  if (!rating || !hasMarketRating(rating) || !rating.actionable || rating.info_only) return null;
  const parts: string[] = [];

  if (typeof rating.market_avg_net_return_pct === 'number' && Number.isFinite(rating.market_avg_net_return_pct)) {
    const netRange =
      typeof rating.net_ci_low === 'number' &&
      Number.isFinite(rating.net_ci_low) &&
      typeof rating.net_ci_high === 'number' &&
      Number.isFinite(rating.net_ci_high)
        ? ` (range ${formatSignedPct(rating.net_ci_low, 1)} to ${formatSignedPct(rating.net_ci_high, 1)})`
        : '';
    parts.push(`${formatSignedPct(rating.market_avg_net_return_pct, 1)} after costs${netRange}`);
  }

  if (typeof rating.market_avg_excess_return_pct === 'number' && Number.isFinite(rating.market_avg_excess_return_pct)) {
    const excessRange =
      typeof rating.market_excess_ci_low === 'number' &&
      Number.isFinite(rating.market_excess_ci_low) &&
      typeof rating.market_excess_ci_high === 'number' &&
      Number.isFinite(rating.market_excess_ci_high)
        ? ` (range ${formatSignedPct(rating.market_excess_ci_low, 1)} to ${formatSignedPct(rating.market_excess_ci_high, 1)})`
        : '';
    parts.push(`${formatSignedPct(rating.market_avg_excess_return_pct, 1)} vs random entries${excessRange}`);
  }

  if (
    typeof rating.market_sample_count === 'number' &&
    Number.isFinite(rating.market_sample_count) &&
    rating.market_sample_count > 0
  ) {
    const n = Math.round(rating.market_sample_count);
    parts.push(`${formatStatCount(n)} ${n === 1 ? 'signal' : 'signals'}`);
  }

  return parts.length > 0 ? parts.join(', ') : null;
}

/** Adapts a `MarketRatingItemResponse` from `GET /detectors` into `SignalMarketRating` for badge rendering. */
export function marketRatingItemToSignalRating(item: MarketRatingItem): SignalMarketRating {
  return {
    rating_market: item.rating_market,
    rating_market_label: item.rating_market_label,
    market_edge_status: item.market_edge_status,
    profit_status: item.profit_status,
    actionable: item.actionable,
    info_only: item.info_only,
    block_count: item.block_count,
    block_unit: item.block_unit,
    net_ci_low: item.net_ci_low,
    net_ci_high: item.net_ci_high,
    market_sample_count: item.sample_count,
    market_avg_net_return_pct: item.avg_net_return_pct,
    market_avg_excess_return_pct: item.avg_excess_return_pct,
    market_excess_ci_low: item.excess_ci_low,
    market_excess_ci_high: item.excess_ci_high,
    stock_avg_return_pct: item.stock_avg_return_pct,
  };
}

export interface DetectorMarketRatingRow {
  strategyId: string;
  strategyLabel: string;
  rating: MarketRatingItem;
}

/**
 * Collects per-market, per-direction ratings from a detector's strategies at the chosen horizon (#353),
 * keeping bullish and bearish separate for two-way detectors.
 */
export function collectDetectorMarketRatings(
  detector: Pick<DetectorRegistryEntry, 'strategies'>,
  horizon: SignalAuditHorizon = 20,
): DetectorMarketRatingRow[] {
  const rows: DetectorMarketRatingRow[] = [];
  for (const strategy of detector.strategies) {
    const marketRatings = strategy.market_ratings ?? [];
    for (const rating of marketRatings) {
      if (rating.horizon_bars !== horizon) continue;
      rows.push({
        strategyId: strategy.id,
        strategyLabel: formatStrategyLabel(strategy.id),
        rating,
      });
    }
  }
  return rows.sort(
    (a, b) =>
      a.rating.rating_market_label.localeCompare(b.rating.rating_market_label) ||
      a.strategyLabel.localeCompare(b.strategyLabel) ||
      a.rating.direction.localeCompare(b.rating.direction),
  );
}

export interface EdgeStatusCopy {
  label: string;
  description: string;
}

export const EDGE_STATUS_COPY: Record<EdgeStatus, EdgeStatusCopy> = {
  edge: {
    // #302: says what the gate measures, the excess over a random entry, not a promise of profit.
    label: 'Beats random entry',
    description:
      'Beat a random entry on the same tickers after costs: the 95% CI of the excess return is above zero at the default horizon. The average return shown next to it is the absolute expectancy, which can still be small or negative.',
  },
  no_edge: {
    label: 'No edge',
    description:
      'Experimental: did worse than a random entry after costs (95% CI of the excess return below zero). Hidden by default.',
  },
  unproven: {
    label: 'Unproven',
    description: 'Not enough evidence either way yet: the 95% CI crosses zero or the sample is too small.',
  },
};

/** Absolute expectancy shown next to an edge label (#302): `avg +0.84%`. */
export function formatEdgeExpectancy(expectancyPct: number | null | undefined): string | null {
  if (expectancyPct === null || expectancyPct === undefined || !Number.isFinite(expectancyPct)) return null;
  return `avg ${formatSignedPct(expectancyPct)}`;
}

export const EDGE_EXPECTANCY_HINT = 'Absolute expectancy: average net return per signal at this horizon, after costs.';

/**
 * Resolves a strategy's maturity from the hydrated detector registry (never hardcoded).
 */
export function resolveStrategyMaturity(
  registry: readonly DetectorRegistryEntry[],
  detectorId: string,
  strategyId?: string | null,
): DetectorMaturity {
  const detector = registry.find((item) => item.id === detectorId);
  if (!detector) return 'stable';
  if (strategyId) {
    const strategy = detector.strategies.find((item) => item.id === strategyId);
    if (strategy) return strategy.maturity;
  }
  return detector.maturity;
}

/**
 * Resolves measured track-record stats for a strategy (falling back to the detector rollup).
 */
export function resolveStrategyTrackRecord(
  registry: readonly DetectorRegistryEntry[],
  detectorId: string,
  strategyId?: string | null,
  horizon: SignalAuditHorizon = 20,
): AuditStats | null {
  const detector = registry.find((item) => item.id === detectorId);
  if (!detector) return null;
  if (strategyId) {
    const strategy = detector.strategies.find((item) => item.id === strategyId);
    const stratStats = strategy?.track_record?.horizons[String(horizon)];
    if (stratStats) return stratStats;
  }
  return detector.trackRecord?.horizons[String(horizon)] ?? null;
}

export interface CompactEdgeCell {
  primary: string;
  secondary: string;
  verdict: TrackRecordVerdict;
}

export function formatCompactEdgeCell(stats: AuditStats | null | undefined): CompactEdgeCell {
  if (!stats || stats.n === 0) {
    return { primary: 'Low n', secondary: 'No sample yet', verdict: 'empty' };
  }
  const edge = describeTrackRecordEdge(stats);
  if (isLowSample(stats)) {
    return {
      primary: `Low n (${stats.n})`,
      secondary: edge.label,
      verdict: edge.verdict,
    };
  }
  const winPct = stats.win_rate !== null ? `${Math.round(stats.win_rate * 100)}%` : '—';
  const excess = formatSignedPct(stats.baseline_excess_pct, 1);
  return {
    primary: `${winPct} / ${excess} (n=${stats.n})`,
    secondary: edge.label,
    verdict: edge.verdict,
  };
}

export function getTriangleConfidenceTier(score: number): 'high' | 'medium' | 'low' {
  if (score >= 75) return 'high';
  if (score >= 50) return 'medium';
  return 'low';
}

export function getTriangleVolumeTier(ratio: number | null | undefined): 'high' | 'normal' | 'low' | undefined {
  if (ratio === null || ratio === undefined || !Number.isFinite(ratio)) return undefined;
  if (ratio >= 1.2) return 'high';
  if (ratio >= 0.7) return 'normal';
  return 'low';
}

export function formatStrategyLabel(strategyId: string): string {
  return strategyId
    .toLowerCase()
    .split('_')
    .map((word) => (word.length > 0 ? word[0].toUpperCase() + word.slice(1) : ''))
    .join(' ');
}

export function getStatusLabel(status: SignalOutcomeStatus): string {
  switch (status) {
    case 'hit':
      return 'Hit';
    case 'miss':
      return 'Miss';
    case 'invalidated':
      return 'Invalidated';
    case 'pending':
      return 'Pending';
  }
}

export function formatMarkerId(eventId: number): string {
  return `sig-${eventId}`;
}

export function parseMarkerId(raw: unknown): number | null {
  if (typeof raw === 'number' && Number.isInteger(raw)) return raw;
  if (typeof raw !== 'string') return null;
  const trimmed = raw.trim();
  const match = trimmed.match(/^(?:sig-)?(\d+)$/);
  if (!match) return null;
  const parsed = Number(match[1]);
  return Number.isSafeInteger(parsed) ? parsed : null;
}

/**
 * Builds Lightweight Charts v5 `createSeriesMarkers` items from persisted signal history events.
 * - hit: green arrowUp below bar
 * - miss: red circle above bar
 * - invalidated: amber square with `✕` above bar
 * - pending: muted square above bar
 */
export function buildSignalMarkers(
  events: readonly SignalHistoryEvent[],
  horizon: SignalAuditHorizon,
  themeColors: Pick<ChartThemeColors, 'positive' | 'negative' | 'signalPending' | 'muted'>,
  selectedEventId: number | null = null,
): SeriesMarker<Time>[] {
  const sorted = [...events].sort((a, b) => a.signal_date.localeCompare(b.signal_date) || a.id - b.id);

  return sorted.map((event) => {
    const outcome = getOutcomeAtHorizon(event, horizon);
    const status: SignalOutcomeStatus = outcome?.status ?? 'pending';
    const isSelected = selectedEventId !== null && event.id === selectedEventId;
    const size = isSelected ? 2 : 1;

    switch (status) {
      case 'hit':
        return {
          id: formatMarkerId(event.id),
          time: event.signal_date as Time,
          position: 'belowBar',
          shape: 'arrowUp',
          color: themeColors.positive,
          size,
          text: isSelected ? 'HIT' : undefined,
        };
      case 'miss':
        return {
          id: formatMarkerId(event.id),
          time: event.signal_date as Time,
          position: 'aboveBar',
          shape: 'circle',
          color: themeColors.negative,
          size,
          text: isSelected ? 'MISS' : undefined,
        };
      case 'invalidated':
        return {
          id: formatMarkerId(event.id),
          time: event.signal_date as Time,
          position: 'aboveBar',
          shape: 'square',
          color: themeColors.signalPending,
          size,
          text: '✕',
        };
      case 'pending':
      default:
        return {
          id: formatMarkerId(event.id),
          time: event.signal_date as Time,
          position: 'aboveBar',
          shape: 'square',
          color: themeColors.muted,
          size,
          text: isSelected ? 'PEND' : undefined,
        };
    }
  });
}

/**
 * Finds the historical signal event targeted by a Lightweight Charts hover or click.
 * Prefers exact marker ID match (`hoveredObjectId`), falling back to matching the hovered bar date.
 */
export function findEventForChartInteraction(
  events: readonly SignalHistoryEvent[],
  hoveredObjectId: unknown,
  dateKey: string | null,
): SignalHistoryEvent | null {
  if (events.length === 0) return null;

  const markerEventId = parseMarkerId(hoveredObjectId);
  if (markerEventId !== null) {
    const exact = events.find((event) => event.id === markerEventId);
    if (exact) return exact;
  }

  if (dateKey) {
    const matching = events.filter((event) => event.signal_date === dateKey);
    if (matching.length > 0) {
      return matching[matching.length - 1];
    }
  }

  return null;
}

export interface SignalLevelsVisual {
  entryPrice: number;
  invalidationLevel: number | null;
  targetLevel: number | null;
  entryColor: string;
  invalidationColor: string;
  targetColor: string;
}

class SignalLevelsPaneRenderer implements IPrimitivePaneRenderer {
  constructor(private readonly levels: { y: number; color: string; label: string; dashed: boolean }[]) {}

  draw(target: Parameters<IPrimitivePaneRenderer['draw']>[0]): void {
    if (this.levels.length === 0) return;

    target.useMediaCoordinateSpace(({ context, mediaSize }) => {
      context.save();
      context.lineWidth = 1.25;
      context.font = '600 10px ui-monospace, SFMono-Regular, Menlo, monospace';
      context.textBaseline = 'bottom';

      for (const level of this.levels) {
        if (level.y < 0 || level.y > mediaSize.height) continue;
        context.strokeStyle = level.color;
        context.setLineDash(level.dashed ? [5, 4] : []);
        context.beginPath();
        context.moveTo(0, level.y);
        context.lineTo(mediaSize.width, level.y);
        context.stroke();

        context.setLineDash([]);
        context.fillStyle = level.color;
        context.fillText(level.label, 8, Math.max(12, level.y - 3));
      }

      context.restore();
    });
  }
}

class SignalLevelsPaneView implements IPrimitivePaneView {
  private levels: { y: number; color: string; label: string; dashed: boolean }[] = [];

  update(series: ISeriesApi<SeriesType, Time> | null, visual: SignalLevelsVisual | null): void {
    if (!series || !visual) {
      this.levels = [];
      return;
    }

    const next: { y: number; color: string; label: string; dashed: boolean }[] = [];

    const entryY = series.priceToCoordinate(visual.entryPrice);
    if (entryY !== null && Number.isFinite(entryY)) {
      next.push({ y: entryY, color: visual.entryColor, label: 'Entry', dashed: false });
    }

    if (visual.invalidationLevel !== null && Number.isFinite(visual.invalidationLevel)) {
      const invY = series.priceToCoordinate(visual.invalidationLevel);
      if (invY !== null && Number.isFinite(invY)) {
        next.push({ y: invY, color: visual.invalidationColor, label: 'Invalidation', dashed: true });
      }
    }

    if (visual.targetLevel !== null && Number.isFinite(visual.targetLevel)) {
      const targetY = series.priceToCoordinate(visual.targetLevel);
      if (targetY !== null && Number.isFinite(targetY)) {
        next.push({ y: targetY, color: visual.targetColor, label: 'Target', dashed: true });
      }
    }

    this.levels = next;
  }

  renderer(): IPrimitivePaneRenderer {
    return new SignalLevelsPaneRenderer(this.levels);
  }
}

/**
 * Lightweight Charts v5 canvas primitive that renders the pinned signal's entry, invalidation,
 * and target reference lines directly on the chart canvas without DOM overlays.
 */
export class SignalLevelsPrimitive implements ISeriesPrimitive<Time> {
  private series: ISeriesApi<SeriesType, Time> | null = null;
  private requestUpdate: (() => void) | null = null;
  private visual: SignalLevelsVisual | null = null;
  private readonly view = new SignalLevelsPaneView();

  attached(param: SeriesAttachedParameter<Time>): void {
    this.series = param.series;
    this.requestUpdate = param.requestUpdate;
    this.updateAllViews();
  }

  detached(): void {
    this.series = null;
    this.requestUpdate = null;
  }

  setVisual(visual: SignalLevelsVisual | null): void {
    this.visual = visual;
    this.updateAllViews();
    this.requestUpdate?.();
  }

  updateAllViews(): void {
    this.view.update(this.series, this.visual);
  }

  paneViews(): readonly IPrimitivePaneView[] {
    return [this.view];
  }
}

export const CURRENT_LISTINGS_ONLY_NOTE = 'Current listings only';
export const CURRENT_LISTINGS_ONLY_HINT =
  'No stock that has left the market is in this track record yet, so it may look better than it was.';

/**
 * Coverage line of a track record (#355): inactive (departed) stocks it includes and open signals closed provisionally
 * because the stock stopped trading. `null` counts mean "not rebuilt yet" and show nothing. Information only.
 */
export function describeTrackRecordCoverage(counts: { inactive?: number | null; provisional?: number | null }): {
  note: string | null;
  text: string | null;
} {
  const inactive = typeof counts.inactive === 'number' && Number.isFinite(counts.inactive) ? counts.inactive : null;
  const provisional =
    typeof counts.provisional === 'number' && Number.isFinite(counts.provisional) ? counts.provisional : null;
  const parts: string[] = [];
  if (inactive !== null && inactive > 0) {
    parts.push(`Includes ${formatStatCount(inactive)} departed ${inactive === 1 ? 'stock' : 'stocks'}`);
  }
  if (provisional !== null && provisional > 0) {
    parts.push(
      `${formatStatCount(provisional)} open ${provisional === 1 ? 'signal' : 'signals'} closed provisionally because the stock stopped trading`,
    );
  }
  return {
    note: inactive === 0 ? CURRENT_LISTINGS_ONLY_NOTE : null,
    text: parts.length > 0 ? parts.join('; ') : null,
  };
}
