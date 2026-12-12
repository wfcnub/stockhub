/**
 * Shared number and date formats for the whole UI.
 *
 * StockHub started with IDX stocks priced in rupiah, and every number keeps one convention, the
 * Indonesian one (id-ID): "." groups thousands and "," marks decimals (11.573,05), whatever the
 * market. Prices and amounts take the ticker's quote `currency` (#147): rupiah and yen prices drop
 * decimals when whole, other currencies keep two, and FX and crypto keep four. Dates stay in English
 * (en-GB) so month names match the rest of the UI (02 Mar 2026). Use these helpers in tables, metrics,
 * tooltips and charts instead of calling toLocaleString, toLocaleDateString or toFixed directly.
 * Exception (#303): the Lab and detector Versions pages write statistics in en (20,556 / 44.9%) with
 * the helpers in signalAudit.ts.
 */

export const NUMBER_LOCALE = 'id-ID';
export const DATE_LOCALE = 'en-GB';

const EMPTY = '-';

type Maybe = number | null | undefined;

const formatterCache = new Map<string, Intl.NumberFormat>();

function getFormatter(minimumFractionDigits: number, maximumFractionDigits: number): Intl.NumberFormat {
  const key = `${minimumFractionDigits}:${maximumFractionDigits}`;
  let formatter = formatterCache.get(key);
  if (!formatter) {
    formatter = new Intl.NumberFormat(NUMBER_LOCALE, { minimumFractionDigits, maximumFractionDigits });
    formatterCache.set(key, formatter);
  }
  return formatter;
}

function isMissing(value: Maybe): value is null | undefined {
  return value === null || value === undefined || Number.isNaN(value);
}

/** A plain number with up to `maxDigits` decimals, trailing zeros dropped: 25,5 or 1.234. */
export function formatNumber(value: Maybe, maxDigits = 2): string {
  if (isMissing(value)) return EMPTY;
  return getFormatter(0, maxDigits).format(value);
}

/** A number with exactly `digits` decimals: 48,92. */
export function formatDecimal(value: Maybe, digits = 2): string {
  if (isMissing(value)) return EMPTY;
  return getFormatter(digits, digits).format(value);
}

/** A whole count: 1.234. */
export function formatInteger(value: Maybe): string {
  if (isMissing(value)) return EMPTY;
  return getFormatter(0, 0).format(Math.round(value));
}

/** The default quote currency: IDX tickers and rows that carry no currency are in rupiah. */
export const DEFAULT_CURRENCY = 'IDR';

/** Currencies quoted in whole units, so whole prices drop their decimals. */
const WHOLE_UNIT_CURRENCIES = new Set(['IDR', 'JPY', 'KRW', 'VND']);

/** Asset classes quoted to four decimals (EUR/USD 1,0842, small coins). */
const FINE_ASSET_CLASSES = new Set(['fx', 'crypto']);

const CURRENCY_PREFIXES: Record<string, string> = {
  IDR: 'Rp',
  USD: 'US$',
  SGD: 'S$',
  HKD: 'HK$',
  MYR: 'RM',
  JPY: '¥',
};

/** How amounts in a currency are written: Rp, US$, S$, HK$, RM, ¥, else the ISO code. */
export function currencyPrefix(currency?: string | null): string {
  const code = (currency || DEFAULT_CURRENCY).toUpperCase();
  return CURRENCY_PREFIXES[code] ?? code;
}

/** Price precision for a quote: decimals to show and the chart's smallest price step. */
export function pricePrecision(
  currency?: string | null,
  assetClass?: string | null,
): { digits: number; minMove: number } {
  if (assetClass && FINE_ASSET_CLASSES.has(assetClass.toLowerCase())) return { digits: 4, minMove: 0.0001 };
  return { digits: 2, minMove: 0.01 };
}

function isWholeUnit(currency?: string | null): boolean {
  return WHOLE_UNIT_CURRENCIES.has((currency || DEFAULT_CURRENCY).toUpperCase());
}

/**
 * A price without the currency sign. Rupiah (the default) and other whole-unit currencies show whole
 * prices without decimals (9.875) and others with two (11.573,05); other currencies always show two
 * (189,50), and FX and crypto four (1,0842).
 */
export function formatPrice(value: Maybe, currency?: string | null, assetClass?: string | null): string {
  if (isMissing(value)) return EMPTY;
  const { digits } = pricePrecision(currency, assetClass);
  if (isWholeUnit(currency) && Number.isInteger(value)) return formatInteger(value);
  return formatDecimal(value, digits);
}

/** A percentage with two decimals: 2,85%. */
export function formatPercent(value: Maybe, digits = 2): string {
  if (isMissing(value)) return EMPTY;
  return `${formatDecimal(value, digits)}%`;
}

const COMPACT_STEPS = [
  { size: 1e12, suffix: 'T' },
  { size: 1e9, suffix: 'B' },
  { size: 1e6, suffix: 'M' },
] as const;

/** A large number shortened with T (trillion), B (billion) or M (million): 1.120,00 T. */
export function formatCompact(value: Maybe): string {
  if (isMissing(value)) return EMPTY;
  const step = COMPACT_STEPS.find(({ size }) => Math.abs(value) >= size);
  return step ? `${formatDecimal(value / step.size, 2)} ${step.suffix}` : formatNumber(value, 2);
}

/** An amount in a currency, shortened: Rp 1.120,00 T or US$ 3,40 T. */
export function formatMoneyCompact(value: Maybe, currency?: string | null): string {
  if (isMissing(value)) return EMPTY;
  return `${currencyPrefix(currency)} ${formatCompact(value)}`;
}

/**
 * A shortened amount for a table that mixes markets: rupiah (and rows with no currency) stay bare,
 * as the column header already says rupiah, while other currencies get their sign: US$ 3,40 T.
 */
export function formatAmountCompact(value: Maybe, currency?: string | null): string {
  const code = (currency || DEFAULT_CURRENCY).toUpperCase();
  return code === DEFAULT_CURRENCY ? formatCompact(value) : formatMoneyCompact(value, code);
}

/** An amount in rupiah, shortened: Rp 1.120,00 T. */
export function formatRupiahCompact(value: Maybe): string {
  return formatMoneyCompact(value, DEFAULT_CURRENCY);
}

/** Lightweight Charts series formats built on the helpers above (axis, last-value and crosshair labels). */
export const CHART_PRICE_FORMAT = {
  type: 'custom',
  formatter: (value: number) => formatPrice(value),
  minMove: 0.01,
} as const;

/** The price-series format for one ticker's quote currency and asset class. */
export function chartPriceFormat(currency?: string | null, assetClass?: string | null) {
  const { minMove } = pricePrecision(currency, assetClass);
  return {
    type: 'custom' as const,
    formatter: (value: number) => formatPrice(value, currency, assetClass),
    minMove,
  };
}
export const CHART_DECIMAL_FORMAT = {
  type: 'custom',
  formatter: (value: number) => formatDecimal(value, 2),
  minMove: 0.01,
} as const;
export const CHART_VOLUME_FORMAT = {
  type: 'custom',
  formatter: (value: number) => formatCompact(value),
  minMove: 1,
} as const;

const DATE_ONLY_PATTERN = /^\d{4}-\d{2}-\d{2}$/;

const dateFormatter = new Intl.DateTimeFormat(DATE_LOCALE, {
  year: 'numeric',
  month: 'short',
  day: '2-digit',
});

const utcDateFormatter = new Intl.DateTimeFormat(DATE_LOCALE, {
  year: 'numeric',
  month: 'short',
  day: '2-digit',
  timeZone: 'UTC',
});

const dateTimeFormatter = new Intl.DateTimeFormat(DATE_LOCALE, {
  year: 'numeric',
  month: 'short',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});

const wibDateTimeFormatter = new Intl.DateTimeFormat(DATE_LOCALE, {
  year: 'numeric',
  month: 'short',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
  timeZone: 'Asia/Jakarta',
});

function toValidDate(value: string | Date | null | undefined): { date: Date; dateOnly: boolean } | null {
  if (value === null || value === undefined || value === '') return null;
  if (value instanceof Date) {
    return Number.isNaN(value.getTime()) ? null : { date: value, dateOnly: false };
  }
  const dateOnly = DATE_ONLY_PATTERN.test(value);
  const date = new Date(dateOnly ? `${value}T00:00:00Z` : value);
  return Number.isNaN(date.getTime()) ? null : { date, dateOnly };
}

/** A calendar date in one locale (en-GB): 02 Mar 2026. Date-only YYYY-MM-DD strings stay in UTC. */
export function formatDate(value: string | Date | null | undefined, fallback = EMPTY): string {
  const parsed = toValidDate(value);
  if (!parsed) return fallback;
  return (parsed.dateOnly ? utcDateFormatter : dateFormatter).format(parsed.date);
}

/** A date and 24-hour time in one locale (en-GB): 02 Mar 2026, 10:30. */
export function formatDateTime(value: string | Date | null | undefined, fallback = EMPTY): string {
  const parsed = toValidDate(value);
  if (!parsed) return fallback;
  return dateTimeFormatter.format(parsed.date);
}

/** A date and 24-hour time in Western Indonesian Time (Asia/Jakarta): 02 Mar 2026, 17:30 WIB. */
export function formatDateTimeWib(value: string | Date | null | undefined, fallback = EMPTY): string {
  const parsed = toValidDate(value);
  if (!parsed) return fallback;
  return `${wibDateTimeFormatter.format(parsed.date)} WIB`;
}
