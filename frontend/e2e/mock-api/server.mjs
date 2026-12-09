/**
 * Mock StockHub API for the Playwright smoke tests and the screenshot script.
 *
 * Deterministic synthetic data (15 IDX tickers, 420 daily bars, a few divergences and triangles), NOT real
 * market data. It answers the read endpoints the pages use, under /api/v1, with the response shapes of
 * API_CONTRACT.md. `GET /sync/progress` without `sync_id` answers 200 `{ status: 'idle' }` when no sync runs.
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
}));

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

const screenerDiv = TICKERS.slice(0, 12).map((tk, i) => ({
  ...divergenceEvents[i % 3],
  symbol: tk.symbol,
  name: tk.name,
  grade: i % 4 === 0 ? 'oversold' : 'neutral',
  signal_timestamp: at(last - (i % 6)).t,
}));
const screenerTri = TICKERS.slice(2, 13).map((tk, i) => ({
  ...triangle(
    i % 3 === 0 ? 'potential' : 'breakout',
    i % 3 === 0 ? null : i % 3 === 1 ? 'bullish' : 'bearish',
    ['high', 'medium', 'low'][i % 3],
    90 - i * 6,
    last - 60,
    last - (i % 5),
  ),
  symbol: tk.symbol,
  name: tk.name,
}));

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

function handle(url) {
  const p = url.pathname.replace(/^\/api\/v1/, '');
  const q = url.searchParams;
  if (p === '/stats') return stats;
  if (p === '/indexes')
    return {
      total: indexes.length,
      data: q.get('active_only') === 'true' ? indexes.filter((x) => x.is_active) : indexes,
    };
  if (p === '/sync/progress') {
    if (url.searchParams.get('sync_id')) return [404, { detail: 'Sync job not found' }];
    return [200, { status: 'idle' }];
  }
  if (p === '/tickers') {
    let list = TICKERS;
    const s = (q.get('search') || '').toLowerCase();
    if (s) list = list.filter((x) => x.symbol.toLowerCase().includes(s) || x.name.toLowerCase().includes(s));
    if (q.get('index')) list = list.filter((x) => x.index === q.get('index'));
    const key = q.get('sort_by') === 'name' ? 'name' : 'symbol';
    list = [...list].sort((a, b) => a[key].localeCompare(b[key]) * (q.get('sort_order') === 'desc' ? -1 : 1));
    const off = Number(q.get('offset') || q.get('skip') || 0);
    const lim = Number(q.get('limit') || 10);
    return { total: list.length, data: list.slice(off, off + lim) };
  }
  let m = p.match(/^\/tickers\/([^/]+)\/chart$/);
  if (m) {
    const n = RANGE_BARS[q.get('range') || 'ALL'] || 100000;
    return { symbol: m[1], range: q.get('range') || 'ALL', data: SERIES.slice(-n).map(({ t, ...rest }) => rest) };
  }
  m = p.match(/^\/tickers\/([^/]+)$/);
  if (m) {
    const tk = TICKERS.find((x) => x.symbol === decodeURIComponent(m[1]).toUpperCase());
    if (!tk) return [404, { detail: 'Ticker not found' }];
    return {
      ...tk,
      key_metrics: {
        market_cap: 1.12e15,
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
  if (p === '/screener/divergences') {
    const err = validateDivergenceParams(q);
    if (err) return [400, { detail: err }];
    const filtered = filterByMinTradedValue(screenerDiv, q);
    if (filtered.error) return [422, { detail: filtered.error }];
    return { lookback_days: Number(q.get('days') || 7), count: filtered.results.length, results: filtered.results };
  }
  if (p === '/screener/triangles') {
    const filtered = filterByMinTradedValue(screenerTri, q);
    if (filtered.error) return [422, { detail: filtered.error }];
    return { lookback_days: Number(q.get('days') || 7), count: filtered.results.length, results: filtered.results };
  }
  return [404, { detail: 'Not found' }];
}

http
  .createServer((req, res) => {
    const url = new URL(req.url, 'http://x');
    let out = handle(url);
    let status = 200;
    if (Array.isArray(out)) [status, out] = out;
    res.writeHead(status, { 'content-type': 'application/json', 'cache-control': 'no-store' });
    res.end(JSON.stringify(out));
  })
  .listen(PORT, '127.0.0.1', () => console.log(`mock API on http://127.0.0.1:${PORT}/api/v1`));
