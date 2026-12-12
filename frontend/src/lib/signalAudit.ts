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
  SignalHistoryEvent,
  SignalOutcome,
  SignalOutcomeStatus,
} from '@/types';
import { EDGE_STATUSES } from '@/types';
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
  /** Honest plain-English label: "No measurable edge", "Worse than random days", "Outperforms random days", or "No resolved sample yet". */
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

  const excess = formatSignedPct(stats.baseline_excess_pct, 2);
  const ciPart =
    stats.ci_low !== null && stats.ci_high !== null
      ? `95% CI ${formatSignedPct(stats.ci_low, 2)} to ${formatSignedPct(stats.ci_high, 2)}`
      : null;
  const detail = ciPart ? `${excess} vs random (${ciPart}, n=${stats.n})` : `${excess} vs random (n=${stats.n})`;

  if (stats.ci_low !== null && stats.ci_high !== null) {
    if (stats.ci_high < 0) {
      return { verdict: 'negative', label: 'Worse than random days', detail };
    }
    if (stats.ci_low > 0) {
      return { verdict: 'positive', label: 'Outperforms random days', detail };
    }
    return { verdict: 'neutral', label: 'No measurable edge', detail };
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

/** Hides `no_edge` rows unless the user opted into experimental signals. `edge`, `unproven` and unknown stay. */
export function applyEdgeGate<T>(
  items: readonly T[],
  showExperimental: boolean,
  getStatus: (item: T) => EdgeStatus | null,
): EdgeGateResult<T> {
  if (showExperimental) {
    return { visible: [...items], hiddenCount: 0 };
  }
  const visible = items.filter((item) => !isEdgeGated(getStatus(item)));
  return { visible, hiddenCount: items.length - visible.length };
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
