import type {
  DetectorMaturity,
  DetectorRegistryItem,
  DetectorStrategy,
  EdgeStatus,
  MACDMovingAverageType,
  StrategyTrackRecord,
  TimeRangeValue,
} from '@/types';
import { MA_PERIOD_OPTIONS, TIME_RANGES } from '@/types';
import { parseBooleanParam } from '@/lib/urlParams';

export type DetectorId = string;

export interface DetectorRegistryEntry {
  id: DetectorId;
  /** Legacy/long aliases accepted in URL query strings. */
  aliases: readonly string[];
  label: string;
  description: string;
  defaultHorizonDays: SignalAuditHorizon;
  maturity: DetectorMaturity;
  /** Edge-gate verdict for the live detector version (#186); null until the backend reports one. */
  edgeStatus: EdgeStatus | null;
  strategies: readonly DetectorStrategy[];
  trackRecord: StrategyTrackRecord | null;
  horizons: readonly SignalAuditHorizon[];
  overlayKind?: string;
}

export const SIGNAL_AUDIT_HORIZONS = [5, 10, 20, 60] as const;
export type SignalAuditHorizon = (typeof SIGNAL_AUDIT_HORIZONS)[number];

export const DEFAULT_SIGNAL_AUDIT_HORIZON: SignalAuditHorizon = 20;
export const DEFAULT_TIME_RANGE: TimeRangeValue = 'ALL';
export const DEFAULT_MA_PERIODS: readonly number[] = [10, 15, 20, 50, 100, 200];
export const DEFAULT_MACD_TYPE: MACDMovingAverageType = 'sma';

/**
 * Fallback detector registry used before `/api/v1/detectors` responds.
 * `hydrateDetectorRegistry()` merges live API metadata (maturity, strategies, track records,
 * and any newly registered backend detectors) without one-off UI wiring.
 */
export const CHART_DETECTOR_REGISTRY: readonly DetectorRegistryEntry[] = [
  {
    id: 'divergence',
    aliases: ['bullish_divergence'],
    label: 'Bullish RSI divergence',
    description: 'Price lower lows with RSI higher lows and optional RSI-14 sub-pane.',
    defaultHorizonDays: 20,
    maturity: 'stable',
    edgeStatus: null,
    strategies: [],
    trackRecord: null,
    horizons: SIGNAL_AUDIT_HORIZONS,
    overlayKind: 'lines',
  },
  {
    id: 'triangle',
    aliases: ['triangle_patterns'],
    label: 'Triangle patterns',
    description: 'Converging trendlines and breakout markers.',
    defaultHorizonDays: 20,
    maturity: 'stable',
    edgeStatus: null,
    strategies: [],
    trackRecord: null,
    horizons: SIGNAL_AUDIT_HORIZONS,
    overlayKind: 'lines',
  },
];

const BUILTIN_DETECTOR_MAP = new Map<string, DetectorRegistryEntry>(
  CHART_DETECTOR_REGISTRY.map((entry) => [entry.id, entry]),
);

function normalizeHorizons(raw?: readonly number[]): readonly SignalAuditHorizon[] {
  if (!raw || raw.length === 0) return SIGNAL_AUDIT_HORIZONS;
  const filtered = raw.filter((h): h is SignalAuditHorizon => VALID_HORIZONS.has(h));
  return filtered.length > 0 ? filtered : SIGNAL_AUDIT_HORIZONS;
}

/**
 * Hydrates the UI detector registry from `GET /api/v1/detectors`.
 * Preserves URL aliases for built-in detectors and automatically surfaces any new backend detector.
 */
export function hydrateDetectorRegistry(
  apiDetectors?: readonly DetectorRegistryItem[],
): readonly DetectorRegistryEntry[] {
  if (!apiDetectors || apiDetectors.length === 0) {
    return CHART_DETECTOR_REGISTRY;
  }

  return apiDetectors.map((item) => {
    const builtin = BUILTIN_DETECTOR_MAP.get(item.id);
    const defaultHorizon = VALID_HORIZONS.has(item.default_horizon)
      ? (item.default_horizon as SignalAuditHorizon)
      : (builtin?.defaultHorizonDays ?? DEFAULT_SIGNAL_AUDIT_HORIZON);
    return {
      id: item.id,
      aliases: builtin?.aliases ?? [],
      label: item.name || builtin?.label || item.id,
      description: item.description || builtin?.description || '',
      defaultHorizonDays: defaultHorizon,
      maturity: item.maturity,
      edgeStatus: item.edge_status ?? null,
      strategies: item.strategies ?? [],
      trackRecord: item.track_record ?? null,
      horizons: normalizeHorizons(item.horizons),
      overlayKind: item.overlay_kind || builtin?.overlayKind,
    };
  });
}

const VALID_RANGES = new Set<string>(TIME_RANGES.map((item) => item.value));
const VALID_MA_PERIODS = new Set<number>(MA_PERIOD_OPTIONS.map((item) => item.value));
const VALID_HORIZONS = new Set<number>(SIGNAL_AUDIT_HORIZONS);

function buildDetectorAliasMap(registry: readonly DetectorRegistryEntry[]): Map<string, DetectorId> {
  return new Map<string, DetectorId>(
    registry.flatMap((entry) => [
      [entry.id.toLowerCase(), entry.id] as const,
      ...entry.aliases.map((alias) => [alias.toLowerCase(), entry.id] as const),
    ]),
  );
}

export interface ChartPageState {
  range: TimeRangeValue;
  ma: number[];
  showRsi: boolean;
  showMacd: boolean;
  macdType: MACDMovingAverageType;
  overlays: DetectorId[];
  /** Dividend and split markers on the candles (#149), `events=1`. */
  events: boolean;
  /** Earnings and central-bank meeting markers (#283), `cal=1`. */
  cal: boolean;
  hist: DetectorId[];
  horizon: SignalAuditHorizon;
  sig: string | null;
}

export interface SearchParamReader {
  get(name: string): string | null;
}

function parseDetectorList(raw: string | null, registry: readonly DetectorRegistryEntry[]): DetectorId[] {
  if (!raw) return [];
  const aliasMap = buildDetectorAliasMap(registry);
  const seen = new Set<DetectorId>();
  const ordered: DetectorId[] = [];
  for (const token of raw.split(',')) {
    const id = aliasMap.get(token.trim().toLowerCase());
    if (id && !seen.has(id)) {
      seen.add(id);
      ordered.push(id);
    }
  }
  return ordered;
}

function parseMaList(raw: string | null): number[] {
  if (raw === null) return [...DEFAULT_MA_PERIODS];
  const trimmed = raw.trim().toLowerCase();
  if (trimmed === '' || trimmed === 'none') return [];

  const picked = new Set<number>();
  for (const token of trimmed.split(',')) {
    const num = Number(token.trim());
    if (Number.isInteger(num) && VALID_MA_PERIODS.has(num)) {
      picked.add(num);
    }
  }
  return MA_PERIOD_OPTIONS.map((option) => option.value).filter((period) => picked.has(period));
}

function parseRange(raw: string | null): TimeRangeValue {
  if (!raw) return DEFAULT_TIME_RANGE;
  const upper = raw.trim().toUpperCase();
  return VALID_RANGES.has(upper) ? (upper as TimeRangeValue) : DEFAULT_TIME_RANGE;
}

function parseMacdType(raw: string | null): MACDMovingAverageType {
  if (!raw) return DEFAULT_MACD_TYPE;
  const lower = raw.trim().toLowerCase();
  return lower === 'ema' ? 'ema' : 'sma';
}

function parseHorizon(raw: string | null): SignalAuditHorizon {
  if (!raw) return DEFAULT_SIGNAL_AUDIT_HORIZON;
  const num = Number(raw.trim());
  return Number.isInteger(num) && VALID_HORIZONS.has(num) ? (num as SignalAuditHorizon) : DEFAULT_SIGNAL_AUDIT_HORIZON;
}

/** Parses chart toolbar & panel state from URL query params, keeping `?mode=triangle|divergence` as an alias. */
export function parseChartPageState(
  params: SearchParamReader,
  registry: readonly DetectorRegistryEntry[] = CHART_DETECTOR_REGISTRY,
): ChartPageState {
  const range = parseRange(params.get('range'));
  const ma = parseMaList(params.get('ma'));
  const macdRaw = params.get('macd');
  const showMacd = macdRaw?.trim().toLowerCase() !== 'off';
  const macdType = parseMacdType(macdRaw);

  const overlaysRaw = params.get('overlays');
  let overlays: DetectorId[];
  if (overlaysRaw !== null) {
    overlays = parseDetectorList(overlaysRaw, registry);
  } else {
    // Backward-compatible alias for screener links like `/tickers/BBNI?mode=triangle`.
    overlays = parseDetectorList(params.get('mode'), registry);
  }

  const rsiRaw = params.get('rsi');
  const showRsi = rsiRaw !== null ? parseBooleanParam(rsiRaw, false) : overlays.includes('divergence');

  const events = parseBooleanParam(params.get('events'), false);
  const cal = parseBooleanParam(params.get('cal'), false);
  const hist = parseDetectorList(params.get('hist'), registry);
  const horizon = parseHorizon(params.get('horizon'));
  const sigRaw = params.get('sig')?.trim() ?? '';
  const sig = sigRaw.length > 0 ? sigRaw : null;

  return {
    range,
    ma,
    showRsi,
    showMacd,
    macdType,
    overlays,
    events,
    cal,
    hist,
    horizon,
    sig,
  };
}

function isDefaultMa(ma: readonly number[]): boolean {
  if (ma.length !== DEFAULT_MA_PERIODS.length) return false;
  return DEFAULT_MA_PERIODS.every((period, idx) => ma[idx] === period);
}

function serializeDetectors(ids: readonly DetectorId[]): string {
  return ids.join(',');
}

/**
 * Serializes chart state into URLSearchParams, preserving unrelated params (e.g. `tri_*`)
 * and omitting default values so clean URLs stay short.
 */
export function buildChartPageSearchParams(
  state: ChartPageState,
  existing?: URLSearchParams | string,
): URLSearchParams {
  const next = new URLSearchParams(typeof existing === 'string' ? existing : existing?.toString());

  // Managed keys (also clear legacy `mode` once the user explicitly updates overlays).
  for (const key of ['range', 'ma', 'rsi', 'macd', 'overlays', 'mode', 'events', 'cal', 'hist', 'horizon', 'sig']) {
    next.delete(key);
  }

  if (state.range !== DEFAULT_TIME_RANGE) {
    next.set('range', state.range);
  }

  if (!isDefaultMa(state.ma)) {
    next.set('ma', state.ma.length > 0 ? state.ma.join(',') : 'none');
  }

  const defaultRsi = state.overlays.includes('divergence');
  if (state.showRsi !== defaultRsi) {
    next.set('rsi', state.showRsi ? '1' : '0');
  }

  if (!state.showMacd) {
    next.set('macd', 'off');
  } else if (state.macdType !== DEFAULT_MACD_TYPE) {
    next.set('macd', state.macdType);
  }

  if (state.overlays.length > 0) {
    next.set('overlays', serializeDetectors(state.overlays));
  }

  if (state.events) {
    next.set('events', '1');
  }

  if (state.cal) {
    next.set('cal', '1');
  }

  if (state.hist.length > 0) {
    next.set('hist', serializeDetectors(state.hist));
  }

  if (state.horizon !== DEFAULT_SIGNAL_AUDIT_HORIZON) {
    next.set('horizon', String(state.horizon));
  }

  if (state.sig) {
    next.set('sig', state.sig);
  }

  return next;
}

export function toggleDetector(
  list: readonly DetectorId[],
  id: DetectorId,
  registry: readonly DetectorRegistryEntry[] = CHART_DETECTOR_REGISTRY,
): DetectorId[] {
  if (list.includes(id)) {
    return list.filter((item) => item !== id);
  }
  const ordered = registry.map((entry) => entry.id).filter((entryId) => entryId === id || list.includes(entryId));
  return ordered.includes(id) ? ordered : [...ordered, id];
}

export function toggleMaPeriod(list: readonly number[], period: number): number[] {
  const next = new Set(list);
  if (next.has(period)) {
    next.delete(period);
  } else if (VALID_MA_PERIODS.has(period)) {
    next.add(period);
  }
  return MA_PERIOD_OPTIONS.map((option) => option.value).filter((value) => next.has(value));
}
