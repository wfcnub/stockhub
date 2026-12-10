/**
 * Shared number and date formats for the whole UI.
 *
 * StockHub shows IDX stocks priced in rupiah, so numbers use the Indonesian convention (id-ID):
 * "." groups thousands and "," marks decimals (11.573,05). Dates stay in English (en-GB) so
 * month names match the rest of the UI (02 Mar 2026). Use these helpers in tables, metrics,
 * tooltips and charts instead of calling toLocaleString, toLocaleDateString or toFixed directly.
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

/** A price in rupiah without the symbol: whole prices show no decimals (9.875), others two (11.573,05). */
export function formatPrice(value: Maybe): string {
  if (isMissing(value)) return EMPTY;
  return Number.isInteger(value) ? formatInteger(value) : formatDecimal(value, 2);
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

/** An amount in rupiah, shortened: Rp 1.120,00 T. */
export function formatRupiahCompact(value: Maybe): string {
  if (isMissing(value)) return EMPTY;
  return `Rp ${formatCompact(value)}`;
}

/** Lightweight Charts series formats built on the helpers above (axis, last-value and crosshair labels). */
export const CHART_PRICE_FORMAT = {
  type: 'custom',
  formatter: (value: number) => formatPrice(value),
  minMove: 0.01,
} as const;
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
