/**
 * Mock StockHub API for the Playwright smoke tests and the screenshot script.
 *
 * Deterministic synthetic data (15 IDX tickers, 420 daily bars, a few divergences and triangles), NOT real
 * market data. It answers the read endpoints the pages use, under /api/v1, with the response shapes of
 * API_CONTRACT.md. `GET /sync/progress` without `sync_id` answers 200 `{ status: 'idle' }` when no sync runs.
 * Watchlists (#190) and the trade journal (#191) are writable: in-memory stores seeded with one list
 * and four trades, reset on restart.
 *
 * Run: `PORT=4010 node e2e/mock-api/server.mjs` (scripts/serve.mjs starts it together with the app).
 */
import http from 'node:http';

const PORT = Number(process.env.PORT || 4010);

let seed = 42;
const rand = () => {
  seed = (seed * 1664525 + 1013904223) % 4294967296;
  return seed / 4294967296;
};

const TICKERS = [
  ['BBCA', 'Bank Central Asia Tbk', 'Financials', 'Banks'],
  ['BBRI', 'Bank Rakyat Indonesia Tbk', 'Financials', 'Banks'],
  ['BMRI', 'Bank Mandiri Tbk', 'Financials', 'Banks'],
  ['TLKM', 'Telkom Indonesia Tbk', 'Infrastructures', 'Telecommunication'],
  ['ASII', 'Astra International Tbk', 'Industrials', 'Automotive'],
  ['UNVR', 'Unilever Indonesia Tbk', 'Consumer Non-Cyclicals', 'Household Products'],
  ['ICBP', 'Indofood CBP Sukses Makmur Tbk', 'Consumer Non-Cyclicals', 'Processed Foods'],
  ['ADRO', 'Adaro Energy Indonesia Tbk', 'Energy', 'Coal'],
  ['ANTM', 'Aneka Tambang Tbk', 'Basic Materials', 'Metals & Minerals'],
  ['GOTO', 'GoTo Gojek Tokopedia Tbk', 'Technology', 'Internet Services'],
  ['KLBF', 'Kalbe Farma Tbk', 'Healthcare', 'Pharmaceuticals'],
  ['PGAS', 'Perusahaan Gas Negara Tbk', 'Energy', 'Gas Utilities'],
  ['SMGR', 'Semen Indonesia Tbk', 'Basic Materials', 'Construction Materials'],
  ['INDF', 'Indofood Sukses Makmur Tbk', 'Consumer Non-Cyclicals', 'Processed Foods'],
  ['MDKA', 'Merdeka Copper Gold Tbk', 'Basic Materials', 'Metals & Minerals'],
].map(([symbol, name, sector, industry], i) => ({
  symbol,
  name,
  sector,
  industry,
  index: i % 3 === 2 ? 'IDX30' : 'LQ45',
  // Multi-market fields (#140, API 1.9.0).
  exchange: 'IDX',
  currency: 'IDR',
  asset_class: 'equity',
  timezone: 'Asia/Jakarta',
  canonical_id: `IDX:${symbol}`,
}));

// One listing outside IDX, for EXCHANGE:SYMBOL routing and currency formatting (#147). It stays out of
// TICKERS so IDX counts and screeners are unchanged, and GET /tickers lists it only for ?exchange=NASDAQ.
const FOREIGN_TICKERS = [
  {
    symbol: 'AAPL',
    name: 'Apple Inc.',
    sector: 'Technology',
    industry: 'Consumer Electronics',
    index: null,
    exchange: 'NASDAQ',
    currency: 'USD',
    asset_class: 'equity',
    timezone: 'America/New_York',
    canonical_id: 'NASDAQ:AAPL',
  },
];

/** Resolves `BBCA`, `IDX:BBCA` or `NASDAQ%3AAAPL` the way the API does: a bare symbol prefers IDX. */
function resolveTicker(raw) {
  const ref = decodeURIComponent(raw).trim().toUpperCase();
  const colon = ref.indexOf(':');
  if (colon > 0) {
    const exchange = ref.slice(0, colon);
    const symbol = ref.slice(colon + 1);
    return [...TICKERS, ...FOREIGN_TICKERS].find((x) => x.exchange === exchange && x.symbol === symbol);
  }
  return TICKERS.find((x) => x.symbol === ref) ?? FOREIGN_TICKERS.find((x) => x.symbol === ref);
}

const DAY = 86400;
function buildSeries() {
  const out = [];
  let price = 9000;
  const start = Date.UTC(2025, 0, 2) / 1000;
  let t = start;
  while (out.length < 420) {
    const d = new Date(t * 1000);
    if (d.getUTCDay() !== 0 && d.getUTCDay() !== 6) {
      const drift = Math.sin(out.length / 40) * 25;
      const open = price;
      const close = Math.max(1000, open + drift + (rand() - 0.5) * 220);
      const high = Math.max(open, close) + rand() * 90;
      const low = Math.min(open, close) - rand() * 90;
      out.push({
        date: d.toISOString().slice(0, 10),
        t,
        open,
        high,
        low,
        close,
        volume: Math.round(2e7 + rand() * 6e7),
      });
      price = close;
    }
    t += DAY;
  }
  const closes = out.map((p) => p.close);
  const sma = (i, n) => (i + 1 < n ? undefined : closes.slice(i + 1 - n, i + 1).reduce((a, b) => a + b, 0) / n);
  const emaArr = (vals, n) => {
    const k = 2 / (n + 1);
    const r = [];
    vals.forEach((v, i) => r.push(i === 0 ? v : v * k + r[i - 1] * (1 - k)));
    return r;
  };
  const e12 = emaArr(closes, 12);
  const e26 = emaArr(closes, 26);
  const macdV = closes.map((_, i) => e12[i] - e26[i]);
  const sig = emaArr(macdV, 9);
  let gain = 0;
  let loss = 0;
  return out.map((p, i) => {
    if (i > 0) {
      const ch = closes[i] - closes[i - 1];
      gain = (gain * 13 + Math.max(ch, 0)) / 14;
      loss = (loss * 13 + Math.max(-ch, 0)) / 14;
    }
    const rsi = i < 14 ? undefined : 100 - 100 / (1 + gain / (loss || 1e-9));
    const macd = { value: macdV[i], signal: sig[i], histogram: macdV[i] - sig[i] };
    const indicators = {
      rsi_14: rsi,
      macd,
      macd_modes: { sma: { ...macd, ma_type: 'sma' }, ema: { ...macd, ma_type: 'ema' } },
    };
    for (const n of [10, 15, 20, 50, 100, 200]) indicators[`ma_${n}`] = sma(i, n);
    return {
      date: p.date,
      t: p.t,
      price: { open: p.open, high: p.high, low: p.low, close: p.close, volume: p.volume },
      indicators,
    };
  });
}
const SERIES = buildSeries();
const last = SERIES.length - 1;
const at = (i) => SERIES[i];

const divergenceEvents = [
  ['BULLISH_CONFIRMED', 'regular', 'dashed', 'oversold', last - 40, last - 12],
  ['BULLISH_AGGRESSIVE', 'regular', 'dotted', 'neutral', last - 25, last - 3],
  ['BULLISH_EMERGING', 'hidden', 'dotted', 'neutral', last - 30, last - 6],
].map(([strategy_type, type, line_style, grade, a, b], k) => ({
  strategy_type,
  type,
  logic_type: type,
  line_style,
  color_hex: '#000000',
  grade,
  confirmation_degree: 3 - k,
  p1: { timestamp: at(a).t, low: at(a).price.low, rsi_14: at(a).indicators.rsi_14 ?? 30 },
  p2: { timestamp: at(b).t, low: at(b).price.low, rsi_14: at(b).indicators.rsi_14 ?? 35 },
  trough_timestamp: at(b).t,
  confirmation_timestamp: at(Math.min(last, b + 2)).t,
  signal_timestamp: at(Math.min(last, b + 2)).t,
  invalidation_level: strategy_type === 'BULLISH_AGGRESSIVE' ? at(b).price.low * 0.98 : null,
  is_invalidated: false,
  action: strategy_type === 'BULLISH_AGGRESSIVE' ? 'Potential bottom, monitor for entry' : 'Confirmed divergence setup',
}));

function triangle(state, dir, level, score, a, b) {
  const hi = at(a).price.high;
  const lo = at(a).price.low;
  return {
    triangle_type: ['symmetrical', 'ascending', 'descending'][score % 3],
    state,
    breakout_direction: dir,
    line_style: state === 'potential' ? 'dashed' : 'solid',
    color_hex: '#000000',
    confidence_level: level,
    confidence_score: score,
    upper_touch_count: 3,
    lower_touch_count: 2 + (score % 2),
    total_touch_count: 5 + (score % 2),
    breakout_close_count: state === 'breakout' ? 2 : 0,
    volume_ratio: state === 'breakout' ? 1.4 + (score % 7) / 10 : null,
    upper_line: { start_timestamp: at(a).t, start_price: hi + 150, end_timestamp: at(b).t, end_price: hi - 60 },
    lower_line: { start_timestamp: at(a).t, start_price: lo - 200, end_timestamp: at(b).t, end_price: lo + 40 },
    formation_start_timestamp: at(a).t,
    apex_timestamp: at(b).t + 10 * DAY,
    signal_timestamp: at(b).t,
    invalidation_level: lo - 200,
    action:
      state === 'potential'
        ? 'Watch for a close outside the lines'
        : dir === 'bullish'
          ? 'Breakout up, watch the retest'
          : 'Breakdown, avoid new longs',
  };
}
const triangleEvents = [
  triangle('breakout', 'bullish', 'high', 82, last - 60, last - 8),
  triangle('potential', null, 'medium', 61, last - 35, last - 1),
];

// Edge gate (#186, contract v1.4.0): per-strategy verdicts mirroring the JCI backfill.
const DIVERGENCE_EDGE_STATUS = {
  BULLISH_CONFIRMED: 'unproven',
  BULLISH_AGGRESSIVE: 'no_edge',
  BULLISH_EMERGING: 'no_edge',
};
// Row expectancy (#324, contract v1.28.0): from the same home-index row as edge_status; null without one.
const DIVERGENCE_ROW_EXPECTANCY = {
  BULLISH_CONFIRMED: 0.42,
  BULLISH_AGGRESSIVE: -0.9,
  BULLISH_EMERGING: null,
};
const screenerDiv = TICKERS.slice(0, 12).map((tk, i) => ({
  ...divergenceEvents[i % 3],
  edge_status: DIVERGENCE_EDGE_STATUS[divergenceEvents[i % 3].strategy_type],
  market_edge_status: DIVERGENCE_EDGE_STATUS[divergenceEvents[i % 3].strategy_type],
  profit_status: 'unproven',
  actionable: false,
  info_only: false,
  rating_market: 'IDX',
  rating_market_label: 'IDX',
  block_count: 70,
  block_unit: 'month',
  net_ci_low: null,
  net_ci_high: null,
  stock_avg_return_pct: null,
  expectancy_pct: DIVERGENCE_ROW_EXPECTANCY[divergenceEvents[i % 3].strategy_type],
  symbol: tk.symbol,
  name: tk.name,
  grade: i % 4 === 0 ? 'oversold' : 'neutral',
  signal_timestamp: at(last - (i % 6)).t,
  avg_traded_value_20d: (TICKERS.length - i) * 500_000_000,
  exchange: tk.exchange,
  currency: tk.currency,
  asset_class: tk.asset_class,
}));
const screenerTri = TICKERS.slice(2, 13).map((tk, i) => {
  const isPotential = i % 3 === 0;
  const isBearish = i % 3 === 2;
  return {
    ...triangle(
      isPotential ? 'potential' : 'breakout',
      isPotential ? null : isBearish ? 'bearish' : 'bullish',
      ['high', 'medium', 'low'][i % 3],
      90 - i * 6,
      last - 60,
      last - (i % 5),
    ),
    symbol: tk.symbol,
    name: tk.name,
    avg_traded_value_20d: (TICKERS.length - (i + 2)) * 500_000_000,
    edge_status: 'unproven',
    market_edge_status: isBearish ? 'edge' : 'unproven',
    profit_status: isBearish ? 'losing' : 'unproven',
    actionable: false,
    info_only: false,
    rating_market: 'IDX',
    rating_market_label: 'IDX',
    block_count: isPotential ? null : 70,
    block_unit: isPotential ? null : 'month',
    net_ci_low: isBearish ? -1.93 : null,
    net_ci_high: isBearish ? -0.12 : null,
    stock_avg_return_pct: isBearish ? 0.77 : null,
    // Potential triangles are not graded, so they carry no expectancy.
    expectancy_pct: isPotential ? null : isBearish ? -0.83 : 0.31,
    exchange: tk.exchange,
    currency: tk.currency,
    asset_class: tk.asset_class,
  };
});

// Screener rows outside IDX (#148). Like FOREIGN_TICKERS they appear only when ?exchange= asks for
// their market, so the default IDX screeners and their counts stay as they are.
const [AAPL] = FOREIGN_TICKERS;
const foreignMarket = { exchange: AAPL.exchange, currency: AAPL.currency, asset_class: AAPL.asset_class };
const foreignScreenerDiv = [
  {
    ...divergenceEvents[0],
    edge_status: 'unproven',
    symbol: AAPL.symbol,
    name: AAPL.name,
    grade: 'neutral',
    p1: { ...divergenceEvents[0].p1, low: 182.4 },
    p2: { ...divergenceEvents[0].p2, low: 179.85 },
    signal_timestamp: at(last - 1).t,
    avg_traded_value_20d: 12_400_000_000,
    ...foreignMarket,
  },
];

/**
 * GET /screener/* market filters (#148): comma-separated, case-insensitive, `400` on an unknown value,
 * like GET /tickers. `foreign` rows join only when an exchange filter names their market.
 */
const KNOWN_EXCHANGES = ['IDX', 'NYSE', 'NASDAQ', 'NYSEARCA', 'BATS', 'AMEX', 'US', 'SGX', 'KLSE', 'HKEX', 'TSE'];
const KNOWN_ASSET_CLASSES = ['equity', 'etf', 'index', 'fx', 'crypto', 'rate', 'commodity'];
function filterByMarket(items, q, foreign = []) {
  const csv = (name) =>
    (q.get(name) || '')
      .split(',')
      .map((x) => x.trim())
      .filter(Boolean);
  const exchanges = csv('exchange').map((x) => x.toUpperCase());
  const assetClasses = csv('asset_class').map((x) => x.toLowerCase());
  const badExchange = exchanges.find((x) => !KNOWN_EXCHANGES.includes(x));
  if (badExchange) return { error: `Unknown exchange: ${badExchange}`, results: [] };
  const badClass = assetClasses.find((x) => !KNOWN_ASSET_CLASSES.includes(x));
  if (badClass) return { error: `Unknown asset_class: ${badClass}`, results: [] };
  let results = exchanges.length ? [...items, ...foreign].filter((x) => exchanges.includes(x.exchange)) : items;
  if (assetClasses.length) results = results.filter((x) => assetClasses.includes(x.asset_class));
  return { error: null, results };
}

const stats = {
  total_tickers: 845,
  total_indexes: 2,
  last_global_sync: new Date(Date.UTC(2026, 11, 5, 10, 30)).toISOString(),
  indexes: [
    { code: 'LQ45', name: 'LQ45', ticker_count: 45, last_sync: '2026-12-05T10:30:00Z' },
    { code: 'JCI', name: 'Jakarta Composite Index', ticker_count: 800, last_sync: '2026-12-05T10:30:00Z' },
  ],
};
const indexes = [
  { id: 1, code: 'JCI', name: 'Jakarta Composite Index', yfinance_suffix: '.JK', ticker_count: 800, is_active: true },
  { id: 2, code: 'LQ45', name: 'LQ45', yfinance_suffix: '.JK', ticker_count: 45, is_active: true },
  { id: 3, code: 'IDX30', name: 'IDX30', yfinance_suffix: '.JK', ticker_count: 30, is_active: false },
];

const RANGE_BARS = { '1M': 22, '3M': 66, '6M': 130, '1Y': 252, '5Y': 1260, ALL: 100000 };

const DETECTORS_FIXTURE = {
  detectors: [
    {
      id: 'divergence',
      name: 'Bullish RSI divergence',
      version: '1.0.0',
      description: 'Detects bullish regular and hidden RSI(14) divergences stamped at the confirming bar.',
      maturity: 'stable',
      edge_status: 'no_edge',
      directions: ['bullish'],
      sub_types: ['regular', 'hidden'],
      horizons: [5, 10, 20, 60],
      default_horizon: 20,
      bucket_keys: ['sub_type', 'grade'],
      overlay_kind: 'lines',
      default_params: {},
      track_record: {
        source: 'signal_bucket_stats',
        detector_version: '1.0.0',
        evaluated_at: '2026-12-09T10:00:00+00:00',
        horizons: {
          20: {
            horizon: 20,
            n: 142,
            hits: 71,
            misses: 53,
            invalidated: 18,
            pending: 4,
            win_rate: 0.5,
            win_rate_ci_low: 0.418,
            win_rate_ci_high: 0.582,
            expectancy_pct: 0.15,
            baseline_excess_pct: -0.05,
            ci_low: -0.92,
            ci_high: 0.82,
            invalidation_rate: 0.127,
            avg_mfe_pct: 4.1,
            avg_mae_pct: -3.4,
            low_sample: false,
          },
        },
      },
      strategies: [
        { id: 'BULLISH_CONFIRMED', maturity: 'stable', edge_status: 'unproven', track_record: null },
        {
          id: 'BULLISH_AGGRESSIVE',
          maturity: 'experimental',
          edge_status: 'no_edge',
          track_record: {
            source: 'signal_bucket_stats',
            detector_version: '1.0.0',
            evaluated_at: '2026-12-09T10:00:00+00:00',
            horizons: {
              20: {
                horizon: 20,
                n: 210,
                hits: 88,
                misses: 92,
                invalidated: 30,
                pending: 2,
                win_rate: 0.419,
                win_rate_ci_low: 0.354,
                win_rate_ci_high: 0.487,
                expectancy_pct: -1.1,
                baseline_excess_pct: -1.35,
                ci_low: -2.1,
                ci_high: -0.6,
                invalidation_rate: 0.143,
                avg_mfe_pct: 3.1,
                avg_mae_pct: -4.2,
                low_sample: false,
              },
            },
          },
        },
        {
          id: 'BULLISH_EMERGING',
          maturity: 'experimental',
          edge_status: 'no_edge',
          track_record: {
            source: 'signal_bucket_stats',
            detector_version: '1.0.0',
            evaluated_at: '2026-12-09T10:00:00+00:00',
            horizons: {
              20: {
                horizon: 20,
                n: 185,
                hits: 76,
                misses: 84,
                invalidated: 25,
                pending: 3,
                win_rate: 0.411,
                win_rate_ci_low: 0.342,
                win_rate_ci_high: 0.483,
                expectancy_pct: -1.25,
                baseline_excess_pct: -1.42,
                ci_low: -2.25,
                ci_high: -0.58,
                invalidation_rate: 0.135,
                avg_mfe_pct: 2.9,
                avg_mae_pct: -4.5,
                low_sample: false,
              },
            },
          },
        },
      ],
    },
    {
      id: 'triangle',
      name: 'Triangle patterns',
      version: '1.0.0',
      description: 'Converging trendlines and breakout markers.',
      maturity: 'stable',
      edge_status: 'unproven',
      directions: ['bullish', 'bearish'],
      sub_types: ['ascending', 'descending', 'symmetrical'],
      horizons: [5, 10, 20, 60],
      default_horizon: 20,
      bucket_keys: ['direction', 'confidence_tier', 'volume_tier'],
      overlay_kind: 'lines',
      default_params: {},
      track_record: {
        source: 'signal_bucket_stats',
        detector_version: '1.0.0',
        evaluated_at: '2026-12-09T10:00:00+00:00',
        horizons: {
          20: {
            horizon: 20,
            n: 96,
            hits: 51,
            misses: 35,
            invalidated: 10,
            pending: 2,
            win_rate: 0.531,
            win_rate_ci_low: 0.432,
            win_rate_ci_high: 0.628,
            expectancy_pct: 0.65,
            baseline_excess_pct: 0.25,
            ci_low: -0.8,
            ci_high: 1.3,
            invalidation_rate: 0.104,
            avg_mfe_pct: 5.4,
            avg_mae_pct: -2.8,
            low_sample: false,
          },
        },
      },
      strategies: [
        {
          id: 'BREAKOUT_BULLISH',
          maturity: 'stable',
          edge_status: 'unproven',
          track_record: null,
          market_ratings: [
            {
              rating_market: 'IDX',
              rating_market_label: 'IDX',
              direction: 'bullish',
              horizon_bars: 20,
              sample_count: 12692,
              block_count: 70,
              block_unit: 'month',
              avg_net_return_pct: 1.26,
              net_ci_low: -0.07,
              net_ci_high: 2.59,
              avg_excess_return_pct: -0.76,
              excess_ci_low: -2.13,
              excess_ci_high: 0.61,
              stock_avg_return_pct: 1.88,
              market_edge_status: 'unproven',
              profit_status: 'unproven',
              actionable: false,
              info_only: false,
            },
          ],
        },
        {
          id: 'BREAKOUT_BEARISH',
          maturity: 'stable',
          edge_status: 'unproven',
          track_record: null,
          market_ratings: [
            {
              rating_market: 'IDX',
              rating_market_label: 'IDX',
              direction: 'bearish',
              horizon_bars: 20,
              sample_count: 12023,
              block_count: 70,
              block_unit: 'month',
              avg_net_return_pct: -0.83,
              net_ci_low: -1.93,
              net_ci_high: -0.12,
              avg_excess_return_pct: 2.38,
              excess_ci_low: 1.09,
              excess_ci_high: 3.67,
              stock_avg_return_pct: 0.77,
              market_edge_status: 'edge',
              profit_status: 'losing',
              actionable: false,
              info_only: false,
            },
          ],
        },
      ],
    },
  ],
};

function makeSignalHistoryEvents() {
  return [
    {
      id: 101,
      detector_id: 'divergence',
      detector_version: '1.0.0',
      signal_date: at(last - 70).date,
      direction: 'bullish',
      sub_type: 'regular',
      entry_price: Number(at(last - 70).price.close.toFixed(1)),
      invalidation_level: Number((at(last - 70).price.low * 0.96).toFixed(1)),
      target_level: Number((at(last - 70).price.close * 1.06).toFixed(1)),
      bucket: { sub_type: 'regular', grade: 'oversold' },
      geometry: {},
      context: { strategy_type: 'BULLISH_CONFIRMED' },
      maturity: 'stable',
      outcomes: {
        5: {
          status: 'hit',
          raw_return_pct: 2.1,
          net_return_pct: 1.7,
          exit_return_pct: 1.7,
          exit_bar: 5,
          fee_bps: 40,
          mfe_pct: 2.8,
          mae_pct: -0.4,
          bars_to_invalidation: null,
          target_hit: false,
          bars_to_target: null,
        },
        10: {
          status: 'hit',
          raw_return_pct: 3.4,
          net_return_pct: 3.0,
          exit_return_pct: 3.0,
          exit_bar: 10,
          fee_bps: 40,
          mfe_pct: 4.1,
          mae_pct: -0.4,
          bars_to_invalidation: null,
          target_hit: false,
          bars_to_target: null,
        },
        20: {
          status: 'hit',
          raw_return_pct: 4.8,
          net_return_pct: 4.4,
          exit_return_pct: 4.4,
          exit_bar: 20,
          fee_bps: 40,
          mfe_pct: 6.2,
          mae_pct: -0.4,
          bars_to_invalidation: null,
          target_hit: true,
          bars_to_target: 14,
        },
        60: {
          status: 'hit',
          raw_return_pct: 6.4,
          net_return_pct: 6.0,
          exit_return_pct: 6.0,
          exit_bar: 60,
          fee_bps: 40,
          mfe_pct: 8.1,
          mae_pct: -1.1,
          bars_to_invalidation: null,
          target_hit: true,
          bars_to_target: 14,
        },
      },
    },
    {
      id: 102,
      detector_id: 'divergence',
      detector_version: '1.0.0',
      signal_date: at(last - 45).date,
      direction: 'bullish',
      sub_type: 'hidden',
      entry_price: Number(at(last - 45).price.close.toFixed(1)),
      invalidation_level: Number((at(last - 45).price.low * 0.97).toFixed(1)),
      target_level: null,
      bucket: { sub_type: 'hidden', grade: 'neutral' },
      geometry: {},
      context: { strategy_type: 'BULLISH_AGGRESSIVE' },
      maturity: 'experimental',
      outcomes: {
        5: {
          status: 'invalidated',
          raw_return_pct: -2.4,
          net_return_pct: -2.8,
          exit_return_pct: -2.8,
          exit_bar: 5,
          fee_bps: 40,
          mfe_pct: 0.5,
          mae_pct: -3.2,
          bars_to_invalidation: 3,
          target_hit: null,
          bars_to_target: null,
        },
        10: {
          status: 'invalidated',
          raw_return_pct: -3.1,
          net_return_pct: -3.5,
          exit_return_pct: -3.5,
          exit_bar: 10,
          fee_bps: 40,
          mfe_pct: 0.5,
          mae_pct: -4.1,
          bars_to_invalidation: 3,
          target_hit: null,
          bars_to_target: null,
        },
        20: {
          status: 'invalidated',
          raw_return_pct: -2.9,
          net_return_pct: -3.3,
          exit_return_pct: -3.3,
          exit_bar: 20,
          fee_bps: 40,
          mfe_pct: 0.9,
          mae_pct: -4.5,
          bars_to_invalidation: 3,
          target_hit: null,
          bars_to_target: null,
        },
        60: {
          status: 'pending',
          raw_return_pct: null,
          net_return_pct: null,
          exit_return_pct: null,
          exit_bar: null,
          fee_bps: 40,
          mfe_pct: null,
          mae_pct: null,
          bars_to_invalidation: 3,
          target_hit: null,
          bars_to_target: null,
        },
      },
    },
    {
      id: 201,
      detector_id: 'triangle',
      detector_version: '1.0.0',
      signal_date: at(last - 55).date,
      direction: 'bullish',
      sub_type: 'symmetrical',
      entry_price: Number(at(last - 55).price.close.toFixed(1)),
      invalidation_level: Number((at(last - 55).price.low * 0.96).toFixed(1)),
      target_level: Number((at(last - 55).price.close * 1.08).toFixed(1)),
      bucket: { direction: 'bullish', confidence_tier: 'high', volume_tier: 'high' },
      geometry: {},
      context: {},
      maturity: 'stable',
      outcomes: {
        5: {
          status: 'hit',
          raw_return_pct: 1.9,
          net_return_pct: 1.5,
          exit_return_pct: 1.5,
          exit_bar: 5,
          fee_bps: 40,
          mfe_pct: 2.3,
          mae_pct: -0.5,
          bars_to_invalidation: null,
          target_hit: false,
          bars_to_target: null,
        },
        10: {
          status: 'miss',
          raw_return_pct: -0.2,
          net_return_pct: -0.6,
          exit_return_pct: -0.6,
          exit_bar: 10,
          fee_bps: 40,
          mfe_pct: 2.3,
          mae_pct: -1.4,
          bars_to_invalidation: null,
          target_hit: false,
          bars_to_target: null,
        },
        20: {
          status: 'hit',
          raw_return_pct: 4.4,
          net_return_pct: 4.0,
          exit_return_pct: 4.0,
          exit_bar: 20,
          fee_bps: 40,
          mfe_pct: 5.2,
          mae_pct: -1.4,
          bars_to_invalidation: null,
          target_hit: true,
          bars_to_target: 16,
        },
        60: {
          status: 'pending',
          raw_return_pct: null,
          net_return_pct: null,
          exit_return_pct: null,
          exit_bar: null,
          fee_bps: 40,
          mfe_pct: null,
          mae_pct: null,
          bars_to_invalidation: null,
          target_hit: null,
          bars_to_target: null,
        },
      },
    },
  ];
}
const SIGNAL_HISTORY_EVENTS = makeSignalHistoryEvents();

function buildAuditStats(horizon, hits, misses, invalidated, pending, expectancyPct, excessPct, ciLow, ciHigh) {
  const n = hits + misses + invalidated;
  return {
    horizon,
    n,
    hits,
    misses,
    invalidated,
    pending,
    win_rate: n > 0 ? hits / n : null,
    win_rate_ci_low: n > 0 ? Math.max(0, hits / n - 0.15) : null,
    win_rate_ci_high: n > 0 ? Math.min(1, hits / n + 0.15) : null,
    expectancy_pct: n > 0 ? expectancyPct : null,
    baseline_excess_pct: n > 0 ? excessPct : null,
    ci_low: n > 0 ? ciLow : null,
    ci_high: n > 0 ? ciHigh : null,
    invalidation_rate: n > 0 ? invalidated / n : null,
    avg_mfe_pct: n > 0 ? 4.2 : null,
    avg_mae_pct: n > 0 ? -2.3 : null,
    low_sample: n < 30,
  };
}

// ============ Trade journal (#191): in-memory, seeded with four trades ============
// Manual bookkeeping only, like the real API: no broker, no orders.
const JOURNAL_TEXT_MAX = 2000;
const journal = new Map();
let nextTradeId = 1;
const journalNow = () => new Date().toISOString();
const JOURNAL_FIELDS = [
  'side',
  'entry_date',
  'entry_price',
  'quantity',
  'entry_fees',
  'exit_date',
  'exit_price',
  'exit_fees',
  'stop_price',
  'target_price',
  'signal_event_id',
  'thesis',
  'exit_note',
];

function journalSignal(trade) {
  if (trade.signal_event_id === null) return null;
  const ev = SIGNAL_HISTORY_EVENTS.find((e) => e.id === trade.signal_event_id);
  if (!ev) return null;
  const outcome = ev.outcomes['20'] ?? null;
  const status = outcome?.status ?? null;
  const closed = trade.exit_date !== null;
  const net = closed ? journalMath(trade).net_pnl : null;
  const resolved = status !== null && status !== 'pending';
  return {
    event_id: ev.id,
    detector_id: ev.detector_id,
    detector_version: ev.detector_version,
    direction: ev.direction,
    sub_type: ev.sub_type,
    signal_date: ev.signal_date,
    entry_price: ev.entry_price,
    side_matches: (trade.side === 'long') === (ev.direction === 'bullish'),
    horizon: 20,
    outcome_status: status,
    outcome_net_return_pct: outcome?.net_return_pct ?? null,
    agrees: closed && resolved ? net > 0 === (status === 'hit') : null,
  };
}

function journalMath(t) {
  const stopLosing =
    t.stop_price !== null && (t.side === 'long' ? t.stop_price < t.entry_price : t.stop_price > t.entry_price);
  const initial_risk = stopLosing ? Math.abs(t.entry_price - t.stop_price) * t.quantity : null;
  if (t.exit_date === null) {
    return { gross_pnl: null, net_pnl: null, net_return_pct: null, initial_risk, r_multiple: null, holding_days: null };
  }
  const gross_pnl = (t.exit_price - t.entry_price) * t.quantity * (t.side === 'long' ? 1 : -1);
  const net_pnl = gross_pnl - t.entry_fees - t.exit_fees;
  return {
    gross_pnl,
    net_pnl,
    net_return_pct: Number(((net_pnl / (t.entry_price * t.quantity)) * 100).toFixed(4)),
    initial_risk,
    r_multiple: initial_risk ? Number((net_pnl / initial_risk).toFixed(4)) : null,
    holding_days: Math.round((Date.parse(t.exit_date) - Date.parse(t.entry_date)) / 86400000),
  };
}

function journalRow(t) {
  return {
    ...t,
    status: t.exit_date !== null ? 'closed' : 'open',
    ...journalMath(t),
    signal: journalSignal(t),
  };
}

/** Applies a create or patch body; returns an error tuple or null. Same rules as §15. */
function applyJournalBody(target, body, creating) {
  if (!body || typeof body !== 'object' || Array.isArray(body)) return [422, { detail: 'Body must be an object' }];
  if (creating) {
    const symbol = String(body.symbol ?? '').toUpperCase();
    if (!TICKERS.some((tk) => tk.symbol === symbol)) return [404, { detail: `Ticker ${symbol} not found` }];
    target.symbol = symbol;
  } else if ('symbol' in body) {
    return [422, { detail: 'symbol cannot change' }];
  }
  for (const key of JOURNAL_FIELDS) if (key in body) target[key] = body[key];
  const t = target;
  for (const key of ['entry_date', 'entry_price', 'quantity']) {
    if (t[key] === null || t[key] === undefined) return [creating ? 422 : 400, { detail: `${key} is required` }];
  }
  for (const key of ['entry_price', 'quantity', 'exit_price', 'stop_price', 'target_price']) {
    if (t[key] !== null && !(typeof t[key] === 'number' && t[key] > 0)) {
      return [creating ? 422 : 400, { detail: `${key} must be positive` }];
    }
  }
  if ((t.exit_date === null) !== (t.exit_price === null)) {
    return [creating ? 422 : 400, { detail: 'exit_date and exit_price go together' }];
  }
  if (t.exit_date !== null && t.exit_date < t.entry_date) {
    return [creating ? 422 : 400, { detail: 'exit_date cannot be before entry_date' }];
  }
  for (const key of ['thesis', 'exit_note']) {
    if (t[key] !== null && String(t[key]).length > JOURNAL_TEXT_MAX) return [422, { detail: `${key} is too long` }];
  }
  if (t.signal_event_id !== null && !SIGNAL_HISTORY_EVENTS.some((e) => e.id === t.signal_event_id)) {
    return [404, { detail: `Signal event ${t.signal_event_id} not found` }];
  }
  return null;
}

function addJournalTrade(fields) {
  const now = journalNow();
  const trade = {
    id: nextTradeId++,
    symbol: fields.symbol,
    side: 'long',
    entry_fees: 0,
    exit_date: null,
    exit_price: null,
    exit_fees: 0,
    stop_price: null,
    target_price: null,
    signal_event_id: null,
    thesis: null,
    exit_note: null,
    created_at: now,
    updated_at: now,
    ...fields,
  };
  journal.set(trade.id, trade);
  return trade;
}

addJournalTrade({
  symbol: 'TLKM',
  entry_date: '2026-10-06',
  entry_price: 3200,
  quantity: 1000,
  entry_fees: 4800,
  exit_date: '2026-10-20',
  exit_price: 3050,
  exit_fees: 7600,
  stop_price: 3080,
  thesis: 'Support retest',
  exit_note: 'Stopped out below support',
});
addJournalTrade({
  symbol: 'BBCA',
  entry_date: '2026-10-13',
  entry_price: 9800,
  quantity: 500,
  entry_fees: 7350,
  exit_date: '2026-11-03',
  exit_price: 10450,
  exit_fees: 12250,
  stop_price: 9500,
  target_price: 10600,
  signal_event_id: 101,
  thesis: 'Bullish divergence at support',
});
addJournalTrade({
  symbol: 'ASII',
  side: 'short',
  entry_date: '2026-11-10',
  entry_price: 5200,
  quantity: 300,
  exit_date: '2026-11-17',
  exit_price: 5200,
});
addJournalTrade({
  symbol: 'BBRI',
  entry_date: '2026-12-01',
  entry_price: 4150,
  quantity: 2000,
  entry_fees: 12450,
  stop_price: 3990,
  target_price: 4500,
  thesis: 'Breakout from the triangle',
});

function journalTrades(q) {
  const symbol = (q.get('symbol') || '').toUpperCase();
  const status = q.get('status');
  if (status && status !== 'open' && status !== 'closed') return [422, { detail: 'status must be open or closed' }];
  const limit = Number(q.get('limit') ?? 100);
  const offset = Number(q.get('offset') ?? 0);
  const rows = [...journal.values()]
    .map(journalRow)
    .filter((r) => (!symbol || r.symbol === symbol) && (!status || r.status === status))
    .sort((a, b) => b.entry_date.localeCompare(a.entry_date) || b.id - a.id);
  return { total: rows.length, trades: rows.slice(offset, offset + limit) };
}

function journalSummary() {
  const rows = [...journal.values()].map(journalRow);
  const closed = rows.filter((r) => r.status === 'closed');
  const mean = (xs) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null);
  const withR = closed.filter((r) => r.r_multiple !== null);
  const linked = closed.filter((r) => r.signal);
  const agreeing = linked.filter((r) => r.signal.agrees !== null);
  const byDetector = new Map();
  for (const r of linked) {
    const list = byDetector.get(r.signal.detector_id) ?? [];
    list.push(r);
    byDetector.set(r.signal.detector_id, list);
  }
  const wins = closed.filter((r) => r.net_pnl > 0).length;
  return {
    open_trades: rows.length - closed.length,
    closed_trades: closed.length,
    wins,
    losses: closed.filter((r) => r.net_pnl < 0).length,
    win_rate: closed.length ? wins / closed.length : null,
    avg_r: mean(withR.map((r) => r.r_multiple)),
    r_trades: withR.length,
    avg_net_return_pct: mean(closed.map((r) => r.net_return_pct)),
    total_net_pnl: closed.reduce((a, r) => a + r.net_pnl, 0),
    linked_closed_trades: linked.length,
    signal_agreement_rate: agreeing.length ? agreeing.filter((r) => r.signal.agrees).length / agreeing.length : null,
    low_sample: closed.length < 30,
    by_detector: [...byDetector.entries()].map(([detector_id, list]) => {
      const w = list.filter((r) => r.net_pnl > 0).length;
      const rs = list.filter((r) => r.r_multiple !== null).map((r) => r.r_multiple);
      return { detector_id, closed_trades: list.length, wins: w, win_rate: w / list.length, avg_r: mean(rs) };
    }),
  };
}

// Fundamentals screener (#194, API_CONTRACT §14). Fixed per-ticker values; MDKA and GOTO miss some fields,
// ADRO has no metrics row at all, and PGAS is stale (older than the 30-day window).
const FUNDAMENTALS_STALE_AFTER_DAYS = 30;
const FUNDAMENTAL_FIELDS = ['pe_ratio', 'pbv', 'dividend_yield', 'roe', 'eps', 'market_cap'];
const FUNDAMENTALS_FIXTURE = {
  BBCA: [22.4, 4.6, 2.85, 21.3, 412.5, 1.12e15],
  BBRI: [11.2, 2.3, 7.1, 19.4, 402.1, 6.1e14],
  BMRI: [10.4, 2.1, 5.9, 21.8, 594.3, 5.4e14],
  TLKM: [12.8, 2.4, 6.2, 16.1, 233.5, 3.0e14],
  ASII: [6.9, 1.0, 9.4, 14.8, 830.2, 2.1e14],
  UNVR: [24.6, 32.1, 5.4, 131.2, 92.4, 7.6e13],
  ICBP: [14.2, 2.9, 2.4, 20.6, 790.1, 1.3e14],
  GOTO: [null, 1.6, null, -4.2, -2.1, 8.3e13],
  KLBF: [18.9, 2.7, 3.1, 14.5, 66.8, 6.6e13],
  PGAS: [7.2, 0.8, 11.3, 11.9, 216.4, 3.6e13],
  ANTM: [9.8, 1.2, 4.6, 12.7, 158.3, 3.9e13],
  SMGR: [15.3, 0.6, 3.8, 3.9, 211.7, 2.2e13],
  INDF: [5.8, 0.9, 4.2, 15.4, 1220.6, 6.0e13],
  MDKA: [null, 2.2, null, null, -12.4, 4.1e13],
};
const activeSignalsBySymbol = (detector) => {
  const counts = new Map();
  const add = (symbol) => counts.set(symbol, (counts.get(symbol) || 0) + 1);
  if (!detector || detector === 'divergence') screenerDiv.forEach((x) => add(x.symbol));
  if (!detector || detector === 'triangle') screenerTri.forEach((x) => add(x.symbol));
  return counts;
};
const fundamentalsRows = TICKERS.filter((tk) => FUNDAMENTALS_FIXTURE[tk.symbol]).map((tk, i) => {
  const values = FUNDAMENTALS_FIXTURE[tk.symbol];
  const metrics = Object.fromEntries(FUNDAMENTAL_FIELDS.map((field, j) => [field, values[j]]));
  const stale = tk.symbol === 'PGAS';
  return {
    symbol: tk.symbol,
    name: tk.name,
    sector: tk.sector,
    index_code: tk.index,
    as_of: stale ? '2026-10-31' : '2026-12-05',
    stale,
    ...metrics,
    missing: FUNDAMENTAL_FIELDS.filter((field) => metrics[field] === null),
    last_date: at(last).date,
    last_close: Math.round(SERIES[last].price.close * (1 + i / 10)),
    avg_traded_value_20d: Math.max(1, TICKERS.length - TICKERS.indexOf(tk)) * 500_000_000,
    active_signals: 0,
    exchange: tk.exchange,
    currency: tk.currency,
    asset_class: tk.asset_class,
  };
});
const foreignFundamentalsRows = [
  {
    symbol: AAPL.symbol,
    name: AAPL.name,
    sector: AAPL.sector,
    index_code: null,
    as_of: '2026-12-05',
    stale: false,
    pe_ratio: 31.2,
    pbv: 48.6,
    dividend_yield: 0.44,
    roe: 151.3,
    eps: 6.08,
    market_cap: 3.4e12,
    missing: [],
    last_date: at(last).date,
    last_close: 189.5,
    avg_traded_value_20d: 12_400_000_000,
    active_signals: 1,
    ...foreignMarket,
  },
];

function fundamentalsScreener(q) {
  const num = (key) => (q.get(key) === null || q.get(key) === '' ? null : Number(q.get(key)));
  const ranges = [
    ['pe', 'pe_ratio'],
    ['pbv', 'pbv'],
    ['dividend_yield', 'dividend_yield'],
    ['roe', 'roe'],
    ['market_cap', 'market_cap'],
  ];
  for (const [key] of ranges) {
    const lo = num(`min_${key}`);
    const hi = num(`max_${key}`);
    if (lo !== null && hi !== null && lo > hi) return [400, { detail: `min_${key} cannot be greater than max_${key}` }];
  }
  const limit = num('limit') ?? 50;
  const offset = num('offset') ?? 0;
  if (limit < 1 || limit > 500 || offset < 0) return [422, { detail: 'limit must be 1-500 and offset >= 0' }];
  const detector = q.get('signal_detector');
  const signals = activeSignalsBySymbol(detector);
  const market = filterByMarket(fundamentalsRows, q, foreignFundamentalsRows);
  if (market.error) return [400, { detail: market.error }];
  let rows = market.results.map((row) => ({ ...row, active_signals: signals.get(row.symbol) || row.active_signals }));
  if (q.get('index_code')) rows = rows.filter((row) => row.index_code === q.get('index_code').toUpperCase());
  if (q.get('sector')) rows = rows.filter((row) => row.sector.toLowerCase() === q.get('sector').toLowerCase());
  for (const [key, field] of ranges) {
    const lo = num(`min_${key}`);
    const hi = num(`max_${key}`);
    if (lo !== null) rows = rows.filter((row) => row[field] !== null && row[field] >= lo);
    if (hi !== null) rows = rows.filter((row) => row[field] !== null && row[field] <= hi);
  }
  const minTraded = num('min_traded_value');
  if (minTraded !== null) rows = rows.filter((row) => row.avg_traded_value_20d >= minTraded);
  if (q.get('has_active_signal') === 'true') rows = rows.filter((row) => row.active_signals > 0);
  if (q.get('has_active_signal') === 'false') rows = rows.filter((row) => row.active_signals === 0);
  if (detector && q.get('has_active_signal') === null) rows = rows.filter((row) => row.active_signals > 0);
  if (q.get('exclude_stale') === 'true') rows = rows.filter((row) => !row.stale);
  const sort = q.get('sort') || 'market_cap';
  const dir = q.get('order') === 'asc' ? 1 : -1;
  rows.sort((a, b) => {
    const x = a[sort];
    const y = b[sort];
    // Missing values sort last in either direction, like the backend's NULLS LAST.
    if (x === null || y === null) return x === y ? a.symbol.localeCompare(b.symbol) : x === null ? 1 : -1;
    const cmp = typeof x === 'string' ? x.localeCompare(y) : x - y;
    return cmp === 0 ? a.symbol.localeCompare(b.symbol) : cmp * dir;
  });
  return {
    total: rows.length,
    newest_as_of: rows.length
      ? rows
          .map((row) => row.as_of)
          .sort()
          .at(-1)
      : null,
    stale_after_days: FUNDAMENTALS_STALE_AFTER_DAYS,
    results: rows.slice(offset, offset + limit),
  };
}

function fundamentalsCoverage(q) {
  const indexCode = q.get('index_code') ? q.get('index_code').toUpperCase() : null;
  const tickers = filterByMarket(TICKERS, q, FOREIGN_TICKERS);
  if (tickers.error) return [400, { detail: tickers.error }];
  const active = tickers.results.filter((tk) => !indexCode || tk.index === indexCode);
  const rows = filterByMarket(fundamentalsRows, q, foreignFundamentalsRows).results.filter(
    (row) => !indexCode || row.index_code === indexCode,
  );
  const dates = rows.map((row) => row.as_of).sort();
  return {
    index_code: indexCode,
    active_tickers: active.length,
    with_metrics: rows.length,
    stale: rows.filter((row) => row.stale).length,
    newest_as_of: dates.at(-1) ?? null,
    oldest_as_of: dates[0] ?? null,
    stale_after_days: FUNDAMENTALS_STALE_AFTER_DAYS,
    fields: FUNDAMENTAL_FIELDS.map((field) => {
      const available = rows.filter((row) => row[field] !== null).length;
      return {
        field,
        available,
        coverage_pct: active.length ? Math.round((available / active.length) * 1000) / 10 : null,
      };
    }),
  };
}

/** POST /lab/audit (API_CONTRACT §20, 1.24.0): a fixed, deterministic portfolio with the backend's 400/404 checks. */
function labAudit(body) {
  const rules = Array.isArray(body?.rules) ? body.rules : [];
  if (rules.length < 1 || rules.length > 8) return [422, { detail: 'rules must have 1 to 8 items' }];
  for (const rule of rules) {
    if (!['divergence', 'triangle'].includes(rule.detector_id)) {
      return [404, { detail: `Unknown detector: ${rule.detector_id}` }];
    }
  }
  if (body.index_code && !['JCI', 'LQ45', 'IDX30'].includes(body.index_code)) {
    return [404, { detail: `Unknown index: ${body.index_code}` }];
  }
  if (body.start && body.end && body.start > body.end) return [400, { detail: 'start is after end' }];
  const horizon = body.horizon ?? 20;
  const maxPositions = body.max_positions ?? 10;
  const symbols = ['BBCA', 'BBRI', 'TLKM', 'ASII', 'BMRI', 'UNVR', 'ICBP', 'ADRO'];
  const trades = [];
  const equity = [];
  const monthly = new Map();
  let value = 100;
  let peak = 100;
  let maxDd = 0;
  const start = Date.UTC(2024, 0, 2);
  for (let i = 0; i < 60; i++) {
    const ruleIndex = i % rules.length;
    const rule = rules[ruleIndex];
    const entry = new Date(start + i * 9 * 86400000);
    const exitBar = 3 + (i % 5) * 4;
    const exit = new Date(entry.getTime() + exitBar * 1.4 * 86400000);
    const ret = Math.round((Math.sin(i * 1.7) * 6 + 0.6) * 100) / 100;
    const iso = (d) => d.toISOString().slice(0, 10);
    trades.push({
      event_id: 9000 + i,
      rule_index: ruleIndex,
      detector_id: rule.detector_id,
      symbol: symbols[i % symbols.length],
      sub_type: rule.sub_types?.[0] ?? (rule.detector_id === 'divergence' ? 'regular' : 'ascending'),
      direction: rule.direction ?? 'bullish',
      entry_date: iso(entry),
      exit_date: iso(exit),
      exit_bar: exitBar,
      return_pct: ret,
    });
    value *= 1 + ret / 100 / maxPositions;
    peak = Math.max(peak, value);
    const dd = (value / peak - 1) * 100;
    maxDd = Math.min(maxDd, dd);
    equity.push({ date: iso(exit), equity: Math.round(value * 100) / 100, drawdown_pct: Math.round(dd * 100) / 100 });
    const key = `${exit.getUTCFullYear()}-${exit.getUTCMonth() + 1}`;
    const m = monthly.get(key) ?? { year: exit.getUTCFullYear(), month: exit.getUTCMonth() + 1, factor: 1, trades: 0 };
    m.factor *= 1 + ret / 100 / maxPositions;
    m.trades += 1;
    monthly.set(key, m);
  }
  const stats = (rows) => {
    const n = rows.length;
    const wins = rows.filter((t) => t.return_pct > 0);
    const gain = wins.reduce((a, t) => a + t.return_pct, 0);
    const loss = -rows.filter((t) => t.return_pct <= 0).reduce((a, t) => a + t.return_pct, 0);
    const sorted = rows.map((t) => t.return_pct).sort((a, b) => a - b);
    return {
      n,
      win_rate: n ? wins.length / n : null,
      avg_return_pct: n ? Math.round((rows.reduce((a, t) => a + t.return_pct, 0) / n) * 100) / 100 : null,
      median_return_pct: n ? sorted[Math.floor(n / 2)] : null,
      profit_factor: loss > 0 ? Math.round((gain / loss) * 100) / 100 : null,
      avg_hold_bars: n ? rows.reduce((a, t) => a + t.exit_bar, 0) / n : null,
    };
  };
  const total = (value / 100 - 1) * 100;
  // JCI buy and hold on the same dates (the mock has no level series for other scopes, like the backend for some).
  const benchmark =
    (body.index_code ?? 'JCI') === 'JCI'
      ? {
          index_code: 'JCI',
          series: 'JKSE',
          start: trades[0].entry_date,
          end: trades.at(-1).exit_date,
          total_return_pct: 4.1,
          cagr_pct: 2.7,
          equity: equity.map((p, i) => ({
            date: p.date,
            equity: Math.round((100 + (4.1 * (i + 1)) / equity.length) * 100) / 100,
          })),
        }
      : null;
  const core = {
    horizon,
    exit: body.exit ?? 'invalidation',
    matched: 140,
    pending: 4,
    // Resolved = matched - pending; most of them were skipped for full slots or a held ticker.
    all_signals: { ...stats(trades), n: 136 },
    taken: stats(trades),
    portfolio: {
      start_equity: 100,
      final_equity: Math.round(value * 100) / 100,
      total_return_pct: Math.round(total * 100) / 100,
      cagr_pct: Math.round((Math.pow(value / 100, 1 / 1.5) - 1) * 10000) / 100,
      max_drawdown_pct: Math.round(maxDd * 100) / 100,
      first_entry: trades[0].entry_date,
      last_exit: trades.at(-1).exit_date,
      skipped_capacity: 52,
      skipped_same_ticker: 24,
      excess_total_return_pct: benchmark ? Math.round((total - benchmark.total_return_pct) * 100) / 100 : null,
      capped_trades: rules.some((r) => r.direction === 'bearish') ? 1 : 0,
    },
    benchmark,
    seed: body.seed ?? 0,
    rules: rules.map((rule, i) => {
      const own = trades.filter((t) => t.rule_index === i);
      return {
        rule_index: i,
        detector_id: rule.detector_id,
        detector_version: '1.0.0',
        matched: Math.round(140 / rules.length),
        skipped_capacity: Math.round(52 / rules.length),
        taken: stats(own),
      };
    }),
    equity,
    monthly: [...monthly.values()].map((m) => ({
      year: m.year,
      month: m.month,
      return_pct: Math.round((m.factor - 1) * 10000) / 100,
      trades: m.trades,
    })),
    trades,
    trades_truncated: false,
  };
  if (!body.split) return { ...core, split: null };
  // Fixed halves (#284): the dev half looks strong, the held-out half gives most of it back.
  const half = (totalPct, indexPct, n, winRate) => ({
    ...core,
    matched: n * 2,
    taken: { ...core.taken, n, win_rate: winRate },
    portfolio: {
      ...core.portfolio,
      total_return_pct: totalPct,
      final_equity: 100 + totalPct,
      excess_total_return_pct: core.benchmark ? Math.round((totalPct - indexPct) * 100) / 100 : null,
    },
    benchmark: core.benchmark ? { ...core.benchmark, total_return_pct: indexPct } : null,
  });
  return {
    ...core,
    split: {
      dev_end: '2023-12-31',
      test_start: '2024-01-01',
      dev: body.start && body.start > '2023-12-31' ? null : half(18.4, 9.2, 41, 0.585),
      test: body.end && body.end < '2024-01-01' ? null : half(1.2, 4.1, 19, 0.474),
    },
  };
}

function writeJournal(method, p, body) {
  if (p === '/journal/trades' && method === 'POST') {
    const draft = { symbol: '', entry_date: null, entry_price: null, quantity: null };
    const fields = {
      side: 'long',
      entry_fees: 0,
      exit_date: null,
      exit_price: null,
      exit_fees: 0,
      stop_price: null,
      target_price: null,
      signal_event_id: null,
      thesis: null,
      exit_note: null,
      ...draft,
    };
    const err = applyJournalBody(fields, body, true);
    if (err) return err;
    if (journal.size >= 10000) return [409, { detail: 'The journal is full (10,000 trades)' }];
    return [201, journalRow(addJournalTrade(fields))];
  }
  const match = p.match(/^\/journal\/trades\/(\d+)$/);
  if (!match) return [405, { detail: 'Method not allowed' }];
  const trade = journal.get(Number(match[1]));
  if (!trade) return [404, { detail: 'Trade not found' }];
  if (method === 'DELETE') {
    journal.delete(trade.id);
    return [204, null];
  }
  if (method === 'PATCH') {
    const next = { ...trade };
    const err = applyJournalBody(next, body, false);
    if (err) return err;
    next.updated_at = journalNow();
    journal.set(trade.id, next);
    return journalRow(next);
  }
  return [405, { detail: 'Method not allowed' }];
}

function validateDivergenceParams(q) {
  const pivotLeft = Number(q.get('pivot_left_window') ?? 5);
  const confMin = Number(q.get('confirmed_right_min') ?? 2);
  const confMax = Number(q.get('confirmed_right_max') ?? 4);
  const aggMin = Number(q.get('aggressive_right_min') ?? 0);
  const aggMax = Number(q.get('aggressive_right_max') ?? 1);
  if (confMin > confMax) return 'confirmed_right_min cannot be greater than confirmed_right_max';
  if (aggMin > aggMax) return 'aggressive_right_min cannot be greater than aggressive_right_max';
  if (confMin <= aggMax) return 'confirmed_right_min must be greater than aggressive_right_max (no overlap)';
  if (confMax >= pivotLeft) return 'confirmed_right_max must be less than pivot_left_window';
  return null;
}

function filterByMinTradedValue(items, q) {
  const raw = q.get('min_traded_value');
  if (raw === null || raw === '') return { error: null, results: items };
  const minVal = Number(raw);
  if (!Number.isFinite(minVal) || minVal < 0 || minVal > 1e18) {
    return { error: 'min_traded_value must be between 0 and 1e18', results: [] };
  }
  const results = items.filter((item) => {
    const idx = TICKERS.findIndex((tk) => tk.symbol === item.symbol);
    const medianValue = Math.max(1, TICKERS.length - (idx >= 0 ? idx : 0)) * 500_000_000;
    return medianValue >= minVal;
  });
  return { error: null, results };
}

// ============ Watchlists (#190): in-memory, seeded with one list ============
const WATCHLIST_NAME_MAX = 80;
const WATCHLIST_LIMIT = 50;
const WATCHLIST_ITEM_LIMIT = 200;
const nowIso = () => new Date().toISOString();
const watchlists = new Map();
let nextWatchlistId = 1;

function createWatchlistRecord(name, symbols = []) {
  const created = nowIso();
  const list = { id: nextWatchlistId++, name, created_at: created, updated_at: created, items: [] };
  for (const symbol of symbols) list.items.push({ symbol, note: null, added_at: created });
  watchlists.set(list.id, list);
  return list;
}
createWatchlistRecord('Core banks', ['BBCA', 'BBRI', 'TLKM']);

const summarizeWatchlist = (list) => ({
  id: list.id,
  name: list.name,
  item_count: list.items.length,
  created_at: list.created_at,
  updated_at: list.updated_at,
});

function watchlistRow(item) {
  const i = TICKERS.findIndex((tk) => tk.symbol === item.symbol);
  const tk = TICKERS[i];
  const scale = 1 + i * 0.35;
  const lastBar = at(last).price;
  const prevBar = at(last - 1).price;
  const lastClose = Number((lastBar.close * scale).toFixed(0));
  const prevClose = Number((prevBar.close * scale).toFixed(0));
  const open = SIGNAL_HISTORY_EVENTS.filter((ev) => ev.direction === 'bullish').slice(0, i % 3 === 0 ? 1 : 0);
  return {
    symbol: tk.symbol,
    name: tk.name,
    sector: tk.sector,
    note: item.note,
    added_at: item.added_at,
    last_close: lastClose,
    last_date: at(last).date,
    prev_close: prevClose,
    change_pct: Number((((lastClose - prevClose) / prevClose) * 100).toFixed(2)),
    avg_traded_value_20d: (TICKERS.length - i) * 500_000_000,
    active_signals: open.map((ev) => ({
      event_id: ev.id,
      detector_id: ev.detector_id,
      detector_version: ev.detector_version,
      signal_date: ev.signal_date,
      direction: ev.direction,
      sub_type: ev.sub_type,
      entry_price: ev.entry_price,
      invalidation_level: ev.invalidation_level,
      target_level: ev.target_level,
    })),
    track_record: [
      {
        detector_id: 'divergence',
        horizon: 20,
        n: 3 + i,
        hits: 1 + (i % 4),
        win_rate: (1 + (i % 4)) / (3 + i),
        avg_net_return_pct: Number((1.2 - i * 0.4).toFixed(2)),
        low_sample: 3 + i < 10,
      },
    ],
  };
}

const watchlistDetail = (list) => ({
  id: list.id,
  name: list.name,
  created_at: list.created_at,
  updated_at: list.updated_at,
  items: list.items.map(watchlistRow),
});

function validWatchlistName(body) {
  const name = typeof body?.name === 'string' ? body.name.trim() : '';
  if (!name || name.length > WATCHLIST_NAME_MAX) return [422, { detail: 'name must be 1-80 characters' }];
  return name;
}

const nameTaken = (name, exceptId) =>
  [...watchlists.values()].some((list) => list.id !== exceptId && list.name.toLowerCase() === name.toLowerCase());

/** GET /watchlists and /watchlists/{id}; null when the path is not a watchlist path. */
function readWatchlists(p) {
  if (p === '/watchlists') return { watchlists: [...watchlists.values()].map(summarizeWatchlist) };
  const m = p.match(/^\/watchlists\/(\d+)$/);
  if (!m) return null;
  const list = watchlists.get(Number(m[1]));
  return list ? watchlistDetail(list) : [404, { detail: `Watchlist ${m[1]} not found` }];
}

/** POST, PATCH and DELETE under /watchlists, with the backend's 404, 409 and 422 details. */
function writeWatchlists(method, p, body) {
  if (method === 'POST' && p === '/watchlists') {
    const name = validWatchlistName(body);
    if (Array.isArray(name)) return name;
    if (watchlists.size >= WATCHLIST_LIMIT) return [409, { detail: `At most ${WATCHLIST_LIMIT} watchlists` }];
    if (nameTaken(name)) return [409, { detail: `Watchlist '${name}' already exists` }];
    return [201, summarizeWatchlist(createWatchlistRecord(name))];
  }
  const m = p.match(/^\/watchlists\/(\d+)(?:\/items(?:\/([^/]+))?)?$/);
  if (!m) return [405, { detail: 'Method not allowed' }];
  const list = watchlists.get(Number(m[1]));
  if (!list) return [404, { detail: `Watchlist ${m[1]} not found` }];
  const isItems = p.includes('/items');
  const symbol = m[2] ? decodeURIComponent(m[2]).toUpperCase() : null;

  if (!isItems && method === 'PATCH') {
    const name = validWatchlistName(body);
    if (Array.isArray(name)) return name;
    if (nameTaken(name, list.id)) return [409, { detail: `Watchlist '${name}' already exists` }];
    list.name = name;
    list.updated_at = nowIso();
    return summarizeWatchlist(list);
  }
  if (!isItems && method === 'DELETE') {
    watchlists.delete(list.id);
    return [204, null];
  }
  if (isItems && !symbol && method === 'POST') {
    const wanted = typeof body?.symbol === 'string' ? body.symbol.trim().toUpperCase() : '';
    if (!wanted) return [422, { detail: 'symbol is required' }];
    if (!TICKERS.some((tk) => tk.symbol === wanted)) return [404, { detail: `Ticker '${wanted}' not found` }];
    if (list.items.some((item) => item.symbol === wanted)) {
      return [409, { detail: `${wanted} is already on watchlist '${list.name}'` }];
    }
    if (list.items.length >= WATCHLIST_ITEM_LIMIT) {
      return [409, { detail: `At most ${WATCHLIST_ITEM_LIMIT} tickers per watchlist` }];
    }
    list.items.push({ symbol: wanted, note: body.note ?? null, added_at: nowIso() });
    list.updated_at = nowIso();
    return [201, summarizeWatchlist(list)];
  }
  if (isItems && symbol && method === 'DELETE') {
    const index = list.items.findIndex((item) => item.symbol === symbol);
    if (index === -1) return [404, { detail: `${symbol} is not on watchlist '${list.name}'` }];
    list.items.splice(index, 1);
    list.updated_at = nowIso();
    return [204, null];
  }
  return [405, { detail: 'Method not allowed' }];
}

/** Confluence ranking (#151, #220). Bullish rows have no proven edge (the usual state, #187); one bearish row does. */
const CONFLUENCE_WEIGHTS = { edge: 0.4, agreement: 0.2, freshness: 0.2, liquidity: 0.1, fundamentals: 0.1 };

function confluenceSignal(eventId, detectorId, strategyId, direction, signalDate, ageBars, edgeStatus, edgeWindow) {
  return {
    event_id: eventId,
    detector_id: detectorId,
    detector_version: '1.0.0',
    strategy_id: strategyId,
    direction,
    sub_type: 'regular',
    signal_date: signalDate,
    age_bars: ageBars,
    edge_status: edgeStatus,
    market_edge_status: edgeStatus,
    profit_status: edgeStatus === 'edge' && direction === 'bearish' ? 'losing' : 'unproven',
    actionable: false,
    info_only: false,
    rating_market: 'IDX',
    rating_market_label: 'IDX',
    block_count: 70,
    block_unit: 'month',
    net_ci_low: edgeStatus === 'edge' && direction === 'bearish' ? -2.62 : null,
    net_ci_high: edgeStatus === 'edge' && direction === 'bearish' ? -0.26 : null,
    stock_avg_return_pct: direction === 'bearish' ? 2.2 : null,
    edge_window_bars: edgeWindow,
    half_edge_bars: edgeWindow === null ? null : edgeWindow / 2,
    same_day_count: 1,
    same_day_share: 0.001,
    market_wide: false,
  };
}

/** A signal that is part of a market-wide move (#354). */
function marketWide(signal) {
  return { ...signal, same_day_count: 57, same_day_share: 0.0611, market_wide: true };
}

function confluenceItem(
  symbol,
  indexCode,
  sector,
  components,
  medianTradedValue,
  signals,
  missing,
  lowSample,
  experimental,
  direction = 'bullish',
) {
  const nonNoEdge = signals.filter((s) => s.edge_status !== 'no_edge');
  const sameDetectors = new Set(nonNoEdge.filter((s) => s.direction === direction).map((s) => s.detector_id)).size;
  const oppDetectors = new Set(nonNoEdge.filter((s) => s.direction !== direction).map((s) => s.detector_id)).size;
  const agreementCount = Math.max(0, sameDetectors - oppDetectors);
  const hasRankedSignal = signals.some((s) => s.direction === direction && s.edge_status !== 'no_edge');
  const actionable = signals.some((s) => s.direction === direction && s.actionable);
  return {
    symbol,
    index_code: indexCode,
    sector,
    rating_market: 'IDX',
    rating_market_label: 'IDX',
    actionable,
    score: null,
    score_reason: hasRankedSignal ? 'ranking not validated' : 'no proven signal',
    agreement_count: agreementCount,
    components,
    median_traded_value_20d: medianTradedValue,
    market_wide_move: marketWideMove(signals, direction),
    signals,
    missing,
    low_sample: lowSample,
    experimental,
  };
}

function marketWideMove(signals, direction) {
  const s = signals.find((x) => x.market_wide && x.direction === direction);
  if (!s) return null;
  const { detector_id, signal_date, same_day_count, same_day_share } = s;
  return { detector_id, direction, signal_date, same_day_count, same_day_share };
}

const CONFLUENCE_ITEMS = {
  bullish: [
    confluenceItem(
      'BBCA',
      'LQ45',
      'Financials',
      { edge: 0, agreement: 1, freshness: 0, liquidity: 1, fundamentals: 0.62 },
      1.25e12,
      [
        marketWide(
          confluenceSignal(9001, 'divergence', 'BULLISH_CONFIRMED', 'bullish', '2026-12-08', 2, 'unproven', null),
        ),
        confluenceSignal(9002, 'triangle', 'BREAKOUT_UP', 'bullish', '2026-12-04', 4, 'unproven', null),
      ],
      [],
      false,
      false,
    ),
    confluenceItem(
      'ADRO',
      'LQ45',
      'Energy',
      { edge: 0, agreement: 0.5, freshness: 0, liquidity: 0.8, fundamentals: 0.5 },
      3.1e11,
      [
        marketWide(
          confluenceSignal(9003, 'divergence', 'BULLISH_AGGRESSIVE', 'bullish', '2026-12-08', 1, 'unproven', null),
        ),
      ],
      ['roe', 'pbv'],
      true,
      false,
    ),
    confluenceItem(
      'ANTM',
      'JCI',
      'Basic Materials',
      { edge: 0, agreement: 0, freshness: 0, liquidity: 0, fundamentals: 0.41 },
      null,
      [
        confluenceSignal(9004, 'triangle', 'BREAKOUT_UP', 'bullish', '2026-12-01', 7, 'unproven', null),
        confluenceSignal(9005, 'divergence', 'BEARISH_CONFIRMED', 'bearish', '2026-12-03', 5, 'unproven', null),
      ],
      ['liquidity'],
      false,
      false,
    ),
    confluenceItem(
      'GOTO',
      'LQ45',
      'Technology',
      { edge: 0, agreement: 0.5, freshness: 0, liquidity: 1, fundamentals: 0.2 },
      6.4e11,
      [confluenceSignal(9006, 'divergence', 'BULLISH_HIDDEN', 'bullish', '2026-12-05', 3, 'no_edge', null)],
      [],
      false,
      true,
    ),
  ],
  bearish: [
    confluenceItem(
      'TLKM',
      'LQ45',
      'Communication Services',
      { edge: 1, agreement: 0.5, freshness: 0.85, liquidity: 1, fundamentals: 0.55 },
      4.2e11,
      [confluenceSignal(9101, 'divergence', 'BEARISH_CONFIRMED', 'bearish', '2026-12-07', 3, 'edge', 20)],
      [],
      false,
      false,
      'bearish',
    ),
  ],
};

function confluence(q) {
  const direction = q.get('direction') || 'bullish';
  if (direction !== 'bullish' && direction !== 'bearish')
    return [422, { detail: 'direction must be bullish or bearish' }];
  const indexCode = (q.get('index_code') || '').toUpperCase();
  if (indexCode && !indexes.some((x) => x.code === indexCode))
    return [404, { detail: `Index '${indexCode}' not found` }];
  const minTraded = Number(q.get('min_traded_value') || 0);
  const experimental = ['1', 'true'].includes((q.get('include_experimental') || '').toLowerCase());
  const actionableOnly = ['1', 'true'].includes((q.get('actionable_only') || '').toLowerCase());
  const limit = Number(q.get('limit') || 50);
  const offset = Number(q.get('offset') || 0);
  const rows = CONFLUENCE_ITEMS[direction]
    .filter((x) => actionableOnly || experimental || !x.experimental)
    .filter((x) => !actionableOnly || Boolean(x.actionable))
    .filter((x) => !indexCode || indexCode === 'JCI' || x.index_code === indexCode)
    .filter((x) => !minTraded || (x.median_traded_value_20d ?? 0) >= minTraded)
    .sort((a, b) => {
      const aNoProven = a.score_reason === 'no proven signal' ? 1 : 0;
      const bNoProven = b.score_reason === 'no proven signal' ? 1 : 0;
      return (
        aNoProven - bNoProven ||
        b.agreement_count - a.agreement_count ||
        b.components.freshness - a.components.freshness ||
        a.symbol.localeCompare(b.symbol)
      );
    })
    .map(({ experimental: _experimental, ...rest }) => rest);
  return {
    as_of: '2026-12-10',
    direction,
    horizon_bars: 20,
    weights: CONFLUENCE_WEIGHTS,
    total: rows.length,
    limit,
    offset,
    items: rows.slice(offset, offset + limit),
  };
}

// GET /signals/compare (#188): divergence has 1.0.0 (default) and 1.1.0; other detectors have one version.
const COMPARE_VERSIONS = { divergence: ['1.0.0', '1.1.0'] };
function compareStats(horizon, n, winRate, excess, ciHalf) {
  const hits = Math.round(n * winRate);
  const invalidated = Math.round(n * 0.12);
  return {
    horizon,
    n,
    hits,
    misses: n - hits - invalidated,
    invalidated,
    pending: 3,
    win_rate: winRate,
    win_rate_ci_low: Math.max(0, winRate - 0.08),
    win_rate_ci_high: Math.min(1, winRate + 0.08),
    expectancy_pct: excess + 0.2,
    ci_low: excess + 0.2 - ciHalf,
    ci_high: excess + 0.2 + ciHalf,
    avg_mfe_pct: 4.1 + excess,
    avg_mae_pct: -3.4 + excess / 2,
    invalidation_rate: n ? invalidated / n : null,
    baseline_excess_pct: excess,
    baseline_excess_ci_low: excess - ciHalf,
    baseline_excess_ci_high: excess + ciHalf,
    low_sample: n < 30,
    edge_status: n < 30 || excess - ciHalf <= 0 ? (excess + ciHalf < 0 ? 'no_edge' : 'unproven') : 'edge',
  };
}
const COMPARE_ROWS = {
  '1.0.0': {
    5: [180, 0.48, -0.1, 0.5],
    10: [165, 0.49, -0.05, 0.6],
    20: [142, 0.5, -0.05, 0.4],
    60: [96, 0.52, 0.1, 1.2],
  },
  '1.1.0': { 5: [150, 0.51, 0.1, 0.5], 10: [140, 0.53, 0.3, 0.6], 20: [120, 0.57, 0.9, 0.4], 60: [18, 0.61, 1.5, 2.5] },
};
function versionCompare(q) {
  const detectorId = q.get('detector_id') || '';
  if (!DETECTORS_FIXTURE.detectors.some((d) => d.id === detectorId))
    return [404, { detail: `Unknown detector: ${detectorId}` }];
  const indexCode = (q.get('index_code') || '').toUpperCase();
  if (indexCode && !indexes.some((x) => x.code === indexCode))
    return [404, { detail: `Index '${indexCode}' not found` }];
  const versions = COMPARE_VERSIONS[detectorId] || ['1.0.0'];
  const a = q.get('version_a') || '1.0.0';
  const b = q.get('version_b') || versions.filter((v) => v !== a).at(-1);
  if (!b) return [400, { detail: `${detectorId} has only one version (${a}); nothing to compare` }];
  const unknown = [a, b].filter((v) => !versions.includes(v));
  if (unknown.length)
    return [
      404,
      { detail: `Unknown version for ${detectorId}: ${unknown.join(', ')} (known: ${versions.join(', ')})` },
    ];
  if (a === b) return [400, { detail: 'version_a and version_b must differ' }];
  const diff = (x, y) => (x === null || y === null ? null : Math.round((y - x) * 1e6) / 1e6);
  return {
    detector_id: detectorId,
    scope: indexCode || 'ALL',
    version_a: a,
    version_b: b,
    default_version: '1.0.0',
    versions,
    horizons: [5, 10, 20, 60].map((h) => {
      const sa = compareStats(h, ...COMPARE_ROWS[a][h]);
      const sb = compareStats(h, ...COMPARE_ROWS[b][h]);
      return {
        horizon: h,
        a: sa,
        b: sb,
        baseline_excess_diff_pct: diff(sa.baseline_excess_pct, sb.baseline_excess_pct),
        win_rate_diff: diff(sa.win_rate, sb.win_rate),
      };
    }),
    computed_at: '2026-12-09T10:00:00+00:00',
  };
}

// GET /market/regime (#144, #149): JCI is neutral, then bull for the last 20 bars; SP500 and NDX are not
// onboarded (404), like production before their index rows exist.
function marketRegime(q) {
  const code = (q.get('index_code') || 'JCI').trim().toUpperCase();
  if (code === 'SP500' || code === 'NDX') return [404, { detail: `index ${code} is not onboarded yet` }];
  if (code !== 'JCI') return [404, { detail: `unknown index ${code}` }];
  const history = SERIES.slice(-250).map((bar, k, rows) => {
    const state = k >= rows.length - 20 ? 'bull' : 'neutral';
    return {
      date: bar.date,
      state,
      raw_state: state,
      close: Math.round(bar.price.close * 0.8 * 100) / 100,
      sma200: Math.round(bar.price.close * 0.78 * 100) / 100,
      sma50_slope: state === 'bull' ? 12.5 : -1.5,
      vol_pct: 42,
      breadth: state === 'bull' ? 0.58 : 0.47,
    };
  });
  return { index_code: code, regime_version: '1.0.0', validated: false, latest: history[history.length - 1], history };
}

// GET /tickers/{symbol}/actions (#192): every ticker shares SERIES, so the same dates fit all of them. One
// split predates the stored history; the second dividend has a Saturday ex-date (the marker moves to Monday).
function tickerActions(raw) {
  const tk = resolveTicker(raw);
  if (!tk) return [404, { detail: 'Ticker not found' }];
  const saturdayAfter = (i) => {
    const d = new Date(`${at(i).date}T00:00:00Z`);
    d.setUTCDate(d.getUTCDate() + ((6 - d.getUTCDay() + 7) % 7 || 7));
    return d.toISOString().slice(0, 10);
  };
  const usd = tk.currency === 'USD';
  return {
    symbol: tk.symbol,
    currency: tk.currency,
    source: 'yahoo',
    actions: [
      { ex_date: '2021-10-13', action_type: 'split', value: 5, history: null },
      { ex_date: at(last - 100).date, action_type: 'split', value: 2, history: 'consistent' },
      { ex_date: saturdayAfter(last - 60), action_type: 'dividend', value: usd ? 0.25 : 170, history: null },
      { ex_date: at(last - 30).date, action_type: 'dividend', value: usd ? 0.26 : 20.5, history: null },
    ],
  };
}

// GET /calendar/events (#282, contract 1.25.0): earnings of the ticker (two reported inside SERIES, one
// scheduled after the last bar, one on a Sunday that moves to Monday) and one meeting of each central bank
// (the FOMC one spans two days). Superseded rows are left out, like the default response.
function calendarEvents(q) {
  const kinds = (q.get('kinds') || 'earnings,fomc,boj,bi_rdg').split(',').map((k) => k.trim());
  const known = ['earnings', 'fomc', 'boj', 'bi_rdg'];
  const bad = kinds.find((k) => !known.includes(k));
  if (bad) return [400, { detail: `unknown kind: ${bad}` }];
  const from = q.get('from');
  const to = q.get('to');
  if (from && to && from > to) return [400, { detail: 'from is after to' }];
  const raw = q.get('symbol');
  const tk = raw ? resolveTicker(raw) : null;
  if (raw && !tk) return [404, { detail: 'Ticker not found' }];
  const day = (i, plus = 0) => {
    const d = new Date(`${at(i).date}T00:00:00Z`);
    d.setUTCDate(d.getUTCDate() + plus);
    return d.toISOString().slice(0, 10);
  };
  const sundayAfter = (i) => {
    const d = new Date(`${at(i).date}T00:00:00Z`);
    d.setUTCDate(d.getUTCDate() + ((7 - d.getUTCDay()) % 7 || 7));
    return d.toISOString().slice(0, 10);
  };
  const seen = '2026-12-11T03:00:00+00:00';
  const row = (kind, event_date, extra = {}) => ({
    kind,
    symbol: null,
    event_date,
    starts_on: null,
    status: 'scheduled',
    source: { earnings: 'yahoo', fomc: 'fed', boj: 'boj', bi_rdg: 'bi' }[kind],
    source_url: {
      earnings: null,
      fomc: 'https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm',
      boj: 'https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm',
      bi_rdg: 'https://www.bi.go.id/en/',
    }[kind],
    first_seen_at: seen,
    superseded_at: null,
    ...extra,
  });
  const rows = [
    row('fomc', at(last - 70).date, { starts_on: at(last - 71).date, status: 'reported' }),
    row('bi_rdg', at(last - 45).date, { starts_on: at(last - 46).date, status: 'reported' }),
    row('boj', at(last - 25).date, { starts_on: at(last - 26).date, status: 'reported' }),
    row('bi_rdg', day(last, 12), { starts_on: day(last, 11) }),
  ];
  if (tk) {
    const e = { symbol: tk.symbol };
    rows.push(
      row('earnings', at(last - 120).date, { ...e, status: 'reported' }),
      row('earnings', sundayAfter(last - 55), { ...e, status: 'reported' }),
      row('earnings', day(last, 40), e),
    );
  }
  const limit = Math.min(Math.max(Number(q.get('limit') || 500), 1), 2000);
  const data = rows
    .filter((r) => kinds.includes(r.kind) && (!from || r.event_date >= from) && (!to || r.event_date <= to))
    .sort((a, b) => a.event_date.localeCompare(b.event_date) || a.kind.localeCompare(b.kind))
    .slice(0, limit);
  return { total: data.length, data };
}

// GET /lab/shadow (#154, contract 1.23.0): divergence is above zero live, triangle below, pocket_pivot has a low sample.
function shadowLeaderboard(q) {
  const indexCode = (q.get('index_code') || '').toUpperCase();
  if (indexCode && !indexes.some((x) => x.code === indexCode))
    return [404, { detail: `Index '${indexCode}' not found` }];
  const asOf = q.get('as_of') || '2026-12-11';
  if (!/^\d{4}-\d{2}-\d{2}$/.test(asOf)) return [400, { detail: 'as_of must be YYYY-MM-DD' }];
  const windowDays = Number(q.get('window_days') || 90);
  if (!(windowDays >= 7 && windowDays <= 730)) return [400, { detail: 'window_days must be 7-730' }];
  const curve = (steps) => {
    let peak = 100;
    return steps.map(([date, equity]) => {
      peak = Math.max(peak, equity);
      return { date, equity, drawdown_pct: Math.round(((equity - peak) / peak) * 1e4) / 100 };
    });
  };
  const paper = (steps) => {
    const equity = curve(steps);
    const last = equity.at(-1)?.equity ?? 100;
    return {
      trades: steps.length * 3,
      final_equity: last,
      total_return_pct: Math.round((last - 100) * 100) / 100,
      max_drawdown_pct: Math.min(0, ...equity.map((p) => p.drawdown_pct)),
      first_entry: steps.length ? '2026-09-15' : null,
      equity,
    };
  };
  const row = (detectorId, fields, steps = []) => ({
    detector_id: detectorId,
    detector_version: '1.0.0',
    live_signals: 0,
    pending: 0,
    window_trades: 0,
    window_expectancy_pct: null,
    window_graded_expectancy_pct: null,
    window_index_return_pct: null,
    window_excess_pct: null,
    window_index_trades: 0,
    resolved_before_entry: 0,
    window_win_rate: null,
    avg_lag_bars: null,
    status: 'no_live_data',
    ...fields,
    paper: paper(steps),
  });
  return {
    as_of: asOf,
    window_days: windowDays,
    min_trades: Number(q.get('min_trades') || 30),
    live_lag_days: 5,
    index_code: indexCode || null,
    detectors: [
      row(
        'divergence',
        {
          live_signals: 40,
          pending: 6,
          window_trades: 34,
          window_expectancy_pct: 0.84,
          window_graded_expectancy_pct: 1.02,
          window_index_return_pct: 0.61,
          window_excess_pct: 0.23,
          window_index_trades: 34,
          resolved_before_entry: 2,
          window_win_rate: 0.55,
          avg_lag_bars: 1,
          status: 'above_zero',
        },
        [
          ['2026-10-01', 100.6],
          ['2026-10-20', 100.2],
          ['2026-11-10', 101.4],
          ['2026-12-05', 102.3],
        ],
      ),
      row('pocket_pivot', {
        live_signals: 5,
        pending: 2,
        window_trades: 3,
        window_expectancy_pct: 0.4,
        window_graded_expectancy_pct: 0.5,
        window_index_return_pct: 0.2,
        window_excess_pct: 0.2,
        window_index_trades: 3,
        window_win_rate: 0.67,
        avg_lag_bars: 1,
        status: 'low_sample',
      }),
      row(
        'triangle',
        {
          live_signals: 70,
          pending: 1,
          window_trades: 31,
          window_expectancy_pct: -0.6,
          window_graded_expectancy_pct: -0.2,
          window_index_return_pct: 0.3,
          window_excess_pct: -0.9,
          window_index_trades: 29,
          resolved_before_entry: 38,
          window_win_rate: 0.43,
          avg_lag_bars: 3.4,
          status: 'below_zero',
        },
        [
          ['2026-10-05', 99.5],
          ['2026-11-02', 99.8],
          ['2026-12-01', 98.9],
        ],
      ),
      row('rs_breakout', {}),
    ],
  };
}

function handle(url) {
  const p = url.pathname.replace(/^\/api\/v1/, '');
  const q = url.searchParams;
  if (p === '/stats') return stats;
  const watchlistResult = readWatchlists(p);
  if (watchlistResult !== null) return watchlistResult;
  if (p === '/detectors') return DETECTORS_FIXTURE;
  if (p === '/signals/confluence') return confluence(q);
  if (p === '/signals/compare') return versionCompare(q);
  if (p === '/lab/shadow') return shadowLeaderboard(q);
  if (p === '/market/regime') return marketRegime(q);
  if (p === '/calendar/events') return calendarEvents(q);
  if (p === '/signals/summary') {
    const detectorId = q.get('detector_id') || 'divergence';
    const horizon = Number(q.get('horizon') || 20);
    const isDiv = detectorId === 'divergence';
    return {
      detector_id: detectorId,
      detector_version: '1.0.0',
      scope: q.get('index_code') || 'ALL',
      bucket: isDiv ? { sub_type: q.get('sub_type') || 'regular' } : { direction: q.get('direction') || 'bullish' },
      computed_at: '2026-12-09T10:00:00+00:00',
      stats: isDiv
        ? { ...buildAuditStats(horizon, 71, 53, 18, 4, 0.15, -0.05, -0.92, 0.82), edge_status: 'no_edge' }
        : { ...buildAuditStats(horizon, 51, 35, 10, 2, 0.65, 0.25, -0.8, 1.3), edge_status: 'unproven' },
    };
  }
  let m = p.match(/^\/signals\/(\d+)\/similar$/);
  if (m) {
    const eventId = Number(m[1]);
    const horizon = Number(q.get('horizon') || 20);
    const ev = SIGNAL_HISTORY_EVENTS.find((item) => item.id === eventId) || SIGNAL_HISTORY_EVENTS[0];
    return {
      event_id: eventId,
      detector_id: ev.detector_id,
      detector_version: ev.detector_version,
      horizon,
      scope: q.get('index_code') || 'ALL',
      matched_keys: ev.bucket,
      stats: buildAuditStats(horizon, 12, 8, 2, 1, 1.4, 0.4, -0.7, 1.5),
      recent_examples: [
        {
          event_id: 901,
          symbol: 'BBRI',
          signal_date: at(last - 90).date,
          entry_price: 4950,
          net_return_pct: 3.4,
          exit_return_pct: 3.4,
          status: 'hit',
        },
        {
          event_id: 902,
          symbol: 'BMRI',
          signal_date: at(last - 110).date,
          entry_price: 6200,
          net_return_pct: -1.8,
          exit_return_pct: -1.8,
          status: 'miss',
        },
      ],
    };
  }
  m = p.match(/^\/tickers\/([^/]+)\/signals\/history$/);
  if (m) {
    const symbol = decodeURIComponent(m[1]).toUpperCase();
    const horizon = Number(q.get('horizon') || 20);
    const detFilter = q.get('detector_id')
      ? new Set(
          q
            .get('detector_id')
            .split(',')
            .map((s) => s.trim()),
        )
      : null;
    const events = SIGNAL_HISTORY_EVENTS.filter((ev) => !detFilter || detFilter.has(ev.detector_id));
    const divStats = buildAuditStats(horizon, 1, 0, 1, 0, 0.55, -0.15, -3.5, 3.2);
    const triStats = buildAuditStats(horizon, 1, 0, 0, 0, 4.0, 1.2, -1.0, 3.4);
    return {
      symbol,
      horizon,
      events,
      ticker_summary: { divergence: divStats, triangle: triStats },
      view_summary: { divergence: divStats, triangle: triStats },
      similar_summary: {
        divergence: {
          ...buildAuditStats(horizon, 14, 10, 4, 1, 0.2, -0.1, -1.1, 0.9),
          matched_keys: { sub_type: 'regular', grade: 'oversold' },
        },
        triangle: {
          ...buildAuditStats(horizon, 18, 9, 2, 1, 1.8, 0.5, -0.6, 1.6),
          matched_keys: { direction: 'bullish', confidence_tier: 'high', volume_tier: 'high' },
        },
      },
    };
  }
  if (p === '/indexes')
    return {
      total: indexes.length,
      data: q.get('active_only') === 'true' ? indexes.filter((x) => x.is_active) : indexes,
    };
  // Data health (#193, contract on the issue): warnings, healthy checks and the scheduled jobs. `?index=` narrows it.
  if (p === '/health/data') {
    const index = q.get('index') ? q.get('index').toUpperCase() : null;
    if (index && !indexes.some((x) => x.code === index)) return [404, { detail: 'Index not found' }];
    const job = (id, state, ended_at, extra = {}) => ({
      job: id,
      state,
      started_at: null,
      ended_at,
      last_ok_at: state === 'ok' ? ended_at : null,
      missed: false,
      ...extra,
    });
    const stale = index === 'LQ45' ? ['SMGR'] : ['SMGR', 'GOTO', 'MDKA'];
    const checks = [
      {
        id: 'stale_bars',
        status: 'warn',
        count: stale.length,
        threshold: { warn: 1, fail: 20 },
        sample_tickers: stale,
        detail: 'Last bar older than the last trading day (2026-12-09).',
      },
      {
        id: 'missing_sessions',
        status: 'ok',
        count: 0,
        threshold: { warn: 1, fail: 10 },
        sample_tickers: [],
        detail: null,
      },
      {
        id: 'zero_null_ohlc',
        status: 'ok',
        count: 0,
        threshold: { warn: 1, fail: 5 },
        sample_tickers: [],
        detail: null,
      },
      {
        id: 'history_rewrites',
        status: 'ok',
        count: 0,
        threshold: { warn: 1, fail: 10 },
        sample_tickers: [],
        detail: 'Closes changed by more than 2% after storage.',
      },
      {
        id: 'sync_missed',
        status: 'warn',
        count: 2,
        threshold: { warn: 1, fail: 3 },
        sample_tickers: [index || 'LQ45'],
        detail: 'No finished sync on 2026-12-08 and 2026-12-09.',
      },
      // Scheduled jobs (#360): one row per wording the card knows.
      {
        id: 'jobs',
        status: 'warn',
        count: 6,
        threshold: { warn: 1, fail: 999 },
        sample_tickers: [],
        detail: null,
        jobs: [
          job('sync-jci', 'ok', '2026-12-10T10:45:00Z'),
          job('sync-us', 'ok', '2026-12-08T22:52:00Z', { missed: true }),
          job('sync-hk', 'running', null, { started_at: '2026-12-10T10:58:00Z' }),
          job('sync-sg', 'timeout', '2026-12-10T10:30:00Z'),
          job('sync-my', 'killed', '2026-12-10T10:40:00Z'),
          job('sync-jp', 'ok', '2026-12-10T07:44:00Z'),
          job('backup', 'ok', '2026-12-09T17:41:00Z'),
          job('data-jobs', 'skipped_low_disk', '2026-12-10T00:15:00Z'),
          job('restore-test', 'unknown', null),
          job('deploy', 'ok', '2026-12-10T10:55:00Z'),
          job('disk-check', 'warn', '2026-12-10T10:50:00Z'),
        ],
      },
    ];
    return {
      generated_at: '2026-12-10T11:00:00Z',
      last_run_at: '2026-12-10T10:45:00Z',
      index,
      status: 'warn',
      checks,
    };
  }
  if (p === '/fx/rates') {
    // USD-based daily closes (#143); cross rates go through USD like the API.
    const perUsd = { USD: 1, IDR: 16400, SGD: 1.34, HKD: 7.8, MYR: 4.7, JPY: 150 };
    const base = (q.get('base') || 'USD').toUpperCase();
    if (!(base in perUsd)) return [400, { detail: `Unsupported currency: ${base}` }];
    const rates = {};
    const dates = {};
    for (const code of Object.keys(perUsd)) {
      if (code === base) continue;
      rates[code] = perUsd[code] / perUsd[base];
      dates[code] = '2026-12-09';
    }
    return { base, date: null, as_of: '2026-12-09', source: 'yahoo', rates, dates };
  }
  if (p === '/sync/progress') {
    if (url.searchParams.get('sync_id')) return [404, { detail: 'Sync job not found' }];
    return [200, { status: 'idle' }];
  }
  if (p === '/tickers') {
    const csv = (name) =>
      (q.get(name) || '')
        .split(',')
        .map((x) => x.trim().toUpperCase())
        .filter(Boolean);
    const exchanges = csv('exchange');
    const assetClasses = csv('asset_class').map((x) => x.toLowerCase());
    let list = exchanges.length
      ? [...TICKERS, ...FOREIGN_TICKERS].filter((x) => exchanges.includes(x.exchange))
      : TICKERS;
    if (assetClasses.length) list = list.filter((x) => assetClasses.includes(x.asset_class));
    const s = (q.get('search') || '').toLowerCase();
    if (s) list = list.filter((x) => x.symbol.toLowerCase().includes(s) || x.name.toLowerCase().includes(s));
    if (q.get('index')) list = list.filter((x) => x.index === q.get('index'));
    const key = q.get('sort_by') === 'name' ? 'name' : 'symbol';
    list = [...list].sort((a, b) => a[key].localeCompare(b[key]) * (q.get('sort_order') === 'desc' ? -1 : 1));
    const off = Number(q.get('offset') || q.get('skip') || 0);
    const lim = Number(q.get('limit') || 10);
    return { total: list.length, data: list.slice(off, off + lim) };
  }
  m = p.match(/^\/prices\/([^/]+)\/latest$/);
  if (m) {
    const tk = resolveTicker(m[1]);
    if (!tk) return [404, { detail: 'Ticker not found' }];
    const bar = SERIES[SERIES.length - 1].price;
    return {
      ticker: { symbol: tk.symbol, name: tk.name },
      data: {
        ...bar,
        adj_close: bar.close,
        date: new Date(SERIES[SERIES.length - 1].t * 1000).toISOString().slice(0, 10),
      },
    };
  }
  m = p.match(/^\/tickers\/([^/]+)\/actions$/);
  if (m) return tickerActions(m[1]);
  m = p.match(/^\/tickers\/([^/]+)\/chart$/);
  if (m) {
    const n = RANGE_BARS[q.get('range') || 'ALL'] || 100000;
    return { symbol: m[1], range: q.get('range') || 'ALL', data: SERIES.slice(-n).map(({ t, ...rest }) => rest) };
  }
  m = p.match(/^\/tickers\/([^/]+)$/);
  if (m) {
    const tk = resolveTicker(m[1]);
    if (!tk) return [404, { detail: 'Ticker not found' }];
    return {
      ...tk,
      key_metrics: {
        market_cap: tk.currency === 'USD' ? 3.4e12 : 1.12e15,
        pe_ratio: 22.4,
        pbv: 4.6,
        dividend_yield: 2.85,
        eps: 412.5,
        roe: 21.3,
        observation_date: '2026-12-05',
      },
    };
  }
  if (/^\/charts\/[^/]+\/divergences$/.test(p)) {
    const err = validateDivergenceParams(q);
    if (err) return [400, { detail: err }];
    return { symbol: 'X', include_invalidated: true, events: divergenceEvents };
  }
  if (/^\/charts\/[^/]+\/triangles$/.test(p)) return { symbol: 'X', events: triangleEvents };
  if (p === '/journal/trades') return journalTrades(q);
  if (p === '/journal/summary') return journalSummary();
  if (/^\/journal\/trades\/\d+$/.test(p)) {
    const trade = journal.get(Number(p.split('/').pop()));
    return trade ? journalRow(trade) : [404, { detail: 'Trade not found' }];
  }
  if (p === '/screener/divergences') {
    const err = validateDivergenceParams(q);
    if (err) return [400, { detail: err }];
    const market = filterByMarket(screenerDiv, q, foreignScreenerDiv);
    if (market.error) return [400, { detail: market.error }];
    const filtered = filterByMinTradedValue(market.results, q);
    if (filtered.error) return [422, { detail: filtered.error }];
    const minVal = q.get('min_traded_value');
    return {
      lookback_days: Number(q.get('days') || 7),
      min_traded_value: minVal !== null && minVal !== '' ? Number(minVal) : null,
      count: filtered.results.length,
      results: filtered.results,
    };
  }
  if (p === '/screener/fundamentals') return fundamentalsScreener(q);
  if (p === '/screener/fundamentals/coverage') return fundamentalsCoverage(q);
  if (p === '/screener/triangles') {
    const market = filterByMarket(screenerTri, q);
    if (market.error) return [400, { detail: market.error }];
    const filtered = filterByMinTradedValue(market.results, q);
    if (filtered.error) return [422, { detail: filtered.error }];
    const minVal = q.get('min_traded_value');
    return {
      lookback_days: Number(q.get('days') || 7),
      min_traded_value: minVal !== null && minVal !== '' ? Number(minVal) : null,
      count: filtered.results.length,
      results: filtered.results,
    };
  }
  return [404, { detail: 'Not found' }];
}

function send(res, status, out) {
  if (status === 204) {
    res.writeHead(204, { 'cache-control': 'no-store' });
    res.end();
    return;
  }
  res.writeHead(status, { 'content-type': 'application/json', 'cache-control': 'no-store' });
  res.end(JSON.stringify(out));
}

http
  .createServer((req, res) => {
    const url = new URL(req.url, 'http://x');
    if (req.method === 'GET' || req.method === 'HEAD') {
      let out = handle(url);
      let status = 200;
      if (Array.isArray(out)) [status, out] = out;
      send(res, status, out);
      return;
    }
    const chunks = [];
    req.on('data', (chunk) => chunks.push(chunk));
    req.on('end', () => {
      let body = null;
      try {
        body = chunks.length ? JSON.parse(Buffer.concat(chunks).toString('utf8')) : null;
      } catch {
        send(res, 400, { detail: 'Invalid JSON body' });
        return;
      }
      const p = url.pathname.replace(/^\/api\/v1/, '');
      let out = p.startsWith('/watchlists')
        ? writeWatchlists(req.method, p, body)
        : p.startsWith('/journal')
          ? writeJournal(req.method, p, body)
          : p === '/lab/audit' && req.method === 'POST'
            ? labAudit(body)
            : [405, { detail: 'Method not allowed' }];
      let status = 200;
      if (Array.isArray(out)) [status, out] = out;
      send(res, status, out);
    });
  })
  .listen(PORT, '127.0.0.1', () => console.log(`mock API on http://127.0.0.1:${PORT}/api/v1`));
