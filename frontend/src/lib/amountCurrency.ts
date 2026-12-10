/**
 * The screener's amount currency (#148): show traded value and market cap in each listing's own
 * currency ("native"), or converted to one base currency with `GET /fx/rates` (#143), so a mixed
 * IDX + NASDAQ list can be compared. Prices stay native: they are read against the chart.
 */
import { currencyPrefix, formatDecimal, formatMoneyCompact } from '@/lib/format';
import type { FxRatesResponse } from '@/types';

export const AMOUNT_CURRENCIES = ['native', 'USD', 'IDR'] as const;
export type AmountCurrency = (typeof AMOUNT_CURRENCIES)[number];

export const AMOUNT_CURRENCY_LABELS: Record<AmountCurrency, string> = {
  native: 'Native',
  USD: 'USD',
  IDR: 'IDR',
};

/** A display preference like the theme, so it is kept per browser rather than in the URL. */
export const AMOUNT_CURRENCY_STORAGE_KEY = 'stockhub.amountCurrency';

export function parseAmountCurrency(raw: string | null | undefined): AmountCurrency {
  return (AMOUNT_CURRENCIES as readonly string[]).includes(raw ?? '') ? (raw as AmountCurrency) : 'native';
}

/** Units of `currency` for one US dollar, from a USD-based `/fx/rates` answer; null if unknown. */
function perUsd(rates: Pick<FxRatesResponse, 'base' | 'rates'>, currency: string): number | null {
  const code = currency.toUpperCase();
  if (code === rates.base.toUpperCase()) return 1;
  const rate = rates.rates[code];
  return typeof rate === 'number' && Number.isFinite(rate) && rate > 0 ? rate : null;
}

/**
 * `value` in `from` converted to `to`, going through USD like the API's cross rates. Null when a
 * rate is missing, so the caller can fall back to the native amount instead of showing a guess.
 */
export function convertAmount(
  value: number,
  from: string,
  to: string,
  rates: Pick<FxRatesResponse, 'base' | 'rates'>,
): number | null {
  if (from.toUpperCase() === to.toUpperCase()) return value;
  const fromRate = perUsd(rates, from);
  const toRate = perUsd(rates, to);
  if (fromRate === null || toRate === null) return null;
  return (value / fromRate) * toRate;
}

/**
 * A converted amount, shortened. Rupiah amounts turn into thousands of dollars, so unlike the
 * native cells this also shortens thousands: US$ 457,32 K rather than US$ 457.317,07.
 */
export function formatConvertedAmount(value: number, currency: string): string {
  if (Math.abs(value) >= 1e3 && Math.abs(value) < 1e6) {
    return `${currencyPrefix(currency)} ${formatDecimal(value / 1e3, 2)} K`;
  }
  return formatMoneyCompact(value, currency);
}
