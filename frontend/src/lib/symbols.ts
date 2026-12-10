/**
 * Ticker references in URLs (#147, API_CONTRACT 1.9.0).
 *
 * The API accepts a bare `SYMBOL` or the canonical `EXCHANGE:SYMBOL` (`IDX:BBCA`, `NASDAQ:AAPL`) in
 * every ticker path. IDX links keep the bare symbol, so `/tickers/BBCA` and older bookmarks stay as
 * they are; other markets link by canonical id, because a bare symbol can be listed on more than one
 * exchange. The colon is percent-encoded in hrefs (`/tickers/NASDAQ%3AAAPL`), and the route param is
 * decoded once, so a pasted `/tickers/NASDAQ:AAPL` works too.
 */

/** The exchange whose tickers link by bare symbol. */
export const HOME_EXCHANGE = 'IDX';

interface TickerLike {
  symbol: string;
  exchange?: string | null;
  canonical_id?: string | null;
}

/** The reference to put in a URL: the bare symbol on IDX or when the exchange is unknown, else `EXCHANGE:SYMBOL`. */
export function tickerRef(ticker: TickerLike): string {
  const exchange = ticker.exchange?.toUpperCase();
  if (!exchange || exchange === HOME_EXCHANGE) return ticker.symbol;
  return ticker.canonical_id || `${exchange}:${ticker.symbol}`;
}

/** The chart page path for a ticker or a reference, with an optional query string (no leading `?`). */
export function tickerHref(ticker: TickerLike | string, query?: string | URLSearchParams): string {
  const ref = typeof ticker === 'string' ? ticker : tickerRef(ticker);
  const search = query ? query.toString() : '';
  return `/tickers/${encodeURIComponent(ref)}${search ? `?${search}` : ''}`;
}

/** Reads the `[symbol]` route param, whether the router hands it over encoded (`IDX%3ABBCA`) or not. */
export function parseTickerParam(raw: string | string[] | undefined): string {
  const value = Array.isArray(raw) ? (raw[0] ?? '') : (raw ?? '');
  let decoded = value;
  try {
    decoded = decodeURIComponent(value);
  } catch {
    // A stray "%" that is not an escape: keep the text as typed.
  }
  return decoded.trim().toUpperCase();
}

/** Splits a reference into its exchange (null for a bare symbol) and symbol. */
export function splitTickerRef(ref: string): { exchange: string | null; symbol: string } {
  const colon = ref.indexOf(':');
  if (colon <= 0) return { exchange: null, symbol: ref };
  return { exchange: ref.slice(0, colon), symbol: ref.slice(colon + 1) };
}
