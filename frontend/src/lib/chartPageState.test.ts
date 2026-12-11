import { describe, expect, it } from 'vitest';
import {
  DEFAULT_MA_PERIODS,
  DEFAULT_SIGNAL_AUDIT_HORIZON,
  buildChartPageSearchParams,
  hydrateDetectorRegistry,
  parseChartPageState,
  toggleDetector,
  toggleMaPeriod,
} from './chartPageState';

describe('parseChartPageState', () => {
  it('returns clean defaults when query string is empty', () => {
    expect(parseChartPageState(new URLSearchParams())).toEqual({
      range: 'ALL',
      ma: [...DEFAULT_MA_PERIODS],
      showRsi: false,
      showMacd: true,
      macdType: 'sma',
      overlays: [],
      events: false,
      cal: false,
      hist: [],
      horizon: DEFAULT_SIGNAL_AUDIT_HORIZON,
      sig: null,
    });
  });

  it('maps legacy ?mode=triangle and ?mode=divergence aliases to overlays', () => {
    const tri = parseChartPageState(new URLSearchParams('mode=triangle&tri_dir=bullish'));
    expect(tri.overlays).toEqual(['triangle']);
    expect(tri.showRsi).toBe(false);

    const div = parseChartPageState(new URLSearchParams('mode=divergence'));
    expect(div.overlays).toEqual(['divergence']);
    expect(div.showRsi).toBe(true);
  });

  it('prefers explicit ?overlays= over ?mode= and parses all managed keys', () => {
    const state = parseChartPageState(
      new URLSearchParams(
        'mode=triangle&overlays=divergence,triangle&range=1Y&ma=20,50&macd=ema&rsi=0&events=1&cal=1&hist=triangle&horizon=60&sig=ev_42',
      ),
    );
    expect(state).toEqual({
      range: '1Y',
      ma: [20, 50],
      showRsi: false,
      showMacd: true,
      macdType: 'ema',
      overlays: ['divergence', 'triangle'],
      events: true,
      cal: true,
      hist: ['triangle'],
      horizon: 60,
      sig: 'ev_42',
    });
  });

  it('supports disabling all MAs (?ma=none) and hiding MACD (?macd=off)', () => {
    const state = parseChartPageState(new URLSearchParams('ma=none&macd=off&horizon=999&range=INVALID'));
    expect(state.ma).toEqual([]);
    expect(state.showMacd).toBe(false);
    expect(state.macdType).toBe('sma');
    expect(state.horizon).toBe(20);
    expect(state.range).toBe('ALL');
  });
});

describe('buildChartPageSearchParams', () => {
  it('omits defaults and preserves unrelated tri_* parameters', () => {
    const defaults = parseChartPageState(new URLSearchParams());
    const params = buildChartPageSearchParams(defaults, 'mode=triangle&tri_dir=bullish&tri_min_conf=50');
    expect(params.toString()).toBe('tri_dir=bullish&tri_min_conf=50');
  });

  it('serializes non-default state cleanly and round-trips', () => {
    const state = {
      range: '6M' as const,
      ma: [20, 200],
      showRsi: true,
      showMacd: true,
      macdType: 'ema' as const,
      overlays: ['triangle' as const],
      events: true,
      cal: true,
      hist: ['divergence' as const, 'triangle' as const],
      horizon: 10 as const,
      sig: 'sig-9',
    };
    const serialized = buildChartPageSearchParams(state);
    expect(serialized.toString()).toBe(
      'range=6M&ma=20%2C200&rsi=1&macd=ema&overlays=triangle&events=1&cal=1&hist=divergence%2Ctriangle&horizon=10&sig=sig-9',
    );
    expect(parseChartPageState(serialized)).toEqual(state);
  });
});

describe('toggle helpers', () => {
  it('toggles detectors in registry order', () => {
    expect(toggleDetector([], 'triangle')).toEqual(['triangle']);
    expect(toggleDetector(['triangle'], 'divergence')).toEqual(['divergence', 'triangle']);
    expect(toggleDetector(['divergence', 'triangle'], 'divergence')).toEqual(['triangle']);
  });

  it('toggles MA periods in canonical ascending order', () => {
    expect(toggleMaPeriod([20, 50], 10)).toEqual([10, 20, 50]);
    expect(toggleMaPeriod([10, 20, 50], 20)).toEqual([10, 50]);
  });
});

describe('hydrateDetectorRegistry', () => {
  it('merges GET /detectors metadata and surfaces new backend detectors automatically', () => {
    const hydrated = hydrateDetectorRegistry([
      {
        id: 'divergence',
        name: 'Bullish RSI divergence',
        version: '1.0.0',
        description: 'Live description',
        maturity: 'stable',
        edge_status: 'unproven',
        directions: ['bullish'],
        sub_types: ['regular', 'hidden'],
        horizons: [5, 10, 20, 60],
        default_horizon: 20,
        bucket_keys: ['sub_type', 'grade'],
        overlay_kind: 'lines',
        default_params: {},
        track_record: null,
        strategies: [
          { id: 'BULLISH_AGGRESSIVE', maturity: 'experimental', edge_status: 'unproven', track_record: null },
        ],
      },
      {
        id: 'breakout_v2',
        name: 'Channel Breakout',
        version: '1.0.0',
        description: 'New detector from backend',
        maturity: 'experimental',
        edge_status: 'unproven',
        directions: ['bullish'],
        sub_types: ['range'],
        horizons: [5, 20],
        default_horizon: 10,
        bucket_keys: ['direction'],
        overlay_kind: 'markers',
        default_params: {},
        track_record: null,
        strategies: [],
      },
    ]);

    expect(hydrated).toHaveLength(2);
    expect(hydrated[0].aliases).toEqual(['bullish_divergence']);
    expect(hydrated[0].strategies[0].maturity).toBe('experimental');
    expect(hydrated[1].id).toBe('breakout_v2');
    expect(hydrated[1].maturity).toBe('experimental');

    const parsed = parseChartPageState(new URLSearchParams('hist=breakout_v2&mode=bullish_divergence'), hydrated);
    expect(parsed.hist).toEqual(['breakout_v2']);
    expect(parsed.overlays).toEqual(['divergence']);
  });
});
