/**
 * Exchanges and asset classes the API accepts (API_CONTRACT.md, `POST /indexes` and `GET /tickers`).
 * The filters on /tickers offer these; unknown values from a URL are dropped rather than sent,
 * because the API answers 400 for them.
 */

export interface MarketOption {
  value: string;
  label: string;
}

export const EXCHANGE_OPTIONS: readonly MarketOption[] = [
  { value: 'IDX', label: 'IDX (Indonesia)' },
  { value: 'NYSE', label: 'NYSE' },
  { value: 'NASDAQ', label: 'NASDAQ' },
  { value: 'NYSEARCA', label: 'NYSE Arca' },
  { value: 'BATS', label: 'Cboe BZX' },
  { value: 'AMEX', label: 'NYSE American' },
  { value: 'US', label: 'US (other)' },
  { value: 'SGX', label: 'SGX (Singapore)' },
  { value: 'KLSE', label: 'Bursa Malaysia' },
  { value: 'HKEX', label: 'HKEX (Hong Kong)' },
  { value: 'TSE', label: 'TSE (Tokyo)' },
];

export const ASSET_CLASS_OPTIONS: readonly MarketOption[] = [
  { value: 'equity', label: 'Stocks' },
  { value: 'etf', label: 'ETFs' },
  { value: 'index', label: 'Indexes' },
  { value: 'fx', label: 'Currencies' },
  { value: 'crypto', label: 'Crypto' },
  { value: 'rate', label: 'Rates' },
  { value: 'commodity', label: 'Commodities' },
];

/** Uppercased exchange code if the API knows it, else `''` (no filter). */
export function parseExchange(raw: string | null | undefined): string {
  const value = (raw ?? '').trim().toUpperCase();
  return EXCHANGE_OPTIONS.some((option) => option.value === value) ? value : '';
}

/** Lowercased asset class if the API knows it, else `''` (no filter). */
export function parseAssetClass(raw: string | null | undefined): string {
  const value = (raw ?? '').trim().toLowerCase();
  return ASSET_CLASS_OPTIONS.some((option) => option.value === value) ? value : '';
}

/** The exchange and asset-class filters shared by /tickers and every /screener tab; `''` means any. */
export interface MarketFilter {
  exchange: string;
  assetClass: string;
}

export const ANY_MARKET: MarketFilter = { exchange: '', assetClass: '' };

/** The market filter from URL parameters `exchange` and `asset_class`; unknown values are dropped. */
export function parseMarketFilter(get: (key: string) => string | null): MarketFilter {
  return { exchange: parseExchange(get('exchange')), assetClass: parseAssetClass(get('asset_class')) };
}

/** Sets (or removes) `exchange` and `asset_class`; the same names are used in the URL and the API. */
export function applyMarketParams(params: URLSearchParams, market: MarketFilter): URLSearchParams {
  if (market.exchange) params.set('exchange', market.exchange);
  else params.delete('exchange');
  if (market.assetClass) params.set('asset_class', market.assetClass);
  else params.delete('asset_class');
  return params;
}

/** The market filter as API query parameters, leaving out "any". */
export function marketQueryParams(market: MarketFilter): { exchange?: string; asset_class?: string } {
  return {
    ...(market.exchange ? { exchange: market.exchange } : {}),
    ...(market.assetClass ? { asset_class: market.assetClass } : {}),
  };
}

/** The quote currency of each exchange's listings (what the API's traded value is measured in). */
export const EXCHANGE_CURRENCY: Readonly<Record<string, string>> = {
  IDX: 'IDR',
  NYSE: 'USD',
  NASDAQ: 'USD',
  NYSEARCA: 'USD',
  BATS: 'USD',
  AMEX: 'USD',
  US: 'USD',
  SGX: 'SGD',
  KLSE: 'MYR',
  HKEX: 'HKD',
  TSE: 'JPY',
};

/**
 * The currency of the min traded value filter. The API compares it with close × volume in each
 * listing's own currency, so with one exchange selected the input is in that exchange's currency;
 * with any exchange it stays IDR and the UI says the threshold is applied per listing (`mixed`).
 */
export function liquidityCurrency(market: MarketFilter): { currency: string; mixed: boolean } {
  const currency = market.exchange ? EXCHANGE_CURRENCY[market.exchange] : undefined;
  return currency ? { currency, mixed: false } : { currency: 'IDR', mixed: true };
}

export function hasMarketFilter(market: MarketFilter): boolean {
  return Boolean(market.exchange || market.assetClass);
}
