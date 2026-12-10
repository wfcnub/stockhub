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
