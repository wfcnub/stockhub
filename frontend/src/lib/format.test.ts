import { describe, expect, it } from 'vitest';
import {
  formatCompact,
  formatDate,
  formatDateTime,
  formatDateTimeWib,
  formatDecimal,
  formatInteger,
  formatNumber,
  formatPercent,
  formatPrice,
  formatRupiahCompact,
} from './format';

describe('format', () => {
  it('uses the Indonesian separators for prices', () => {
    expect(formatPrice(11573.05)).toBe('11.573,05');
    expect(formatPrice(9875)).toBe('9.875');
    expect(formatPrice(11517.294)).toBe('11.517,29');
    expect(formatPrice(9258.1)).toBe('9.258,10');
  });

  it('keeps fixed decimals when asked', () => {
    expect(formatDecimal(48.9)).toBe('48,90');
    expect(formatDecimal(-0.5, 3)).toBe('-0,500');
    expect(formatNumber(25.5)).toBe('25,5');
  });

  it('formats counts and percentages', () => {
    expect(formatInteger(1234567)).toBe('1.234.567');
    expect(formatInteger(845.6)).toBe('846');
    expect(formatPercent(2.85)).toBe('2,85%');
  });

  it('shortens large amounts and prefixes rupiah', () => {
    expect(formatCompact(950_000_000_000_000)).toBe('950,00 T');
    expect(formatCompact(4_200_000_000)).toBe('4,20 B');
    expect(formatCompact(12_500_000)).toBe('12,50 M');
    expect(formatCompact(356)).toBe('356');
    expect(formatRupiahCompact(1.12e15)).toBe('Rp 1.120,00 T');
  });

  it('shows a dash for missing values', () => {
    for (const formatter of [formatPrice, formatDecimal, formatInteger, formatPercent, formatRupiahCompact]) {
      expect(formatter(null)).toBe('-');
      expect(formatter(undefined)).toBe('-');
      expect(formatter(Number.NaN)).toBe('-');
    }
  });

  it('formats dates consistently in en-GB', () => {
    expect(formatDate('2026-03-02')).toBe('02 Mar 2026');
    expect(formatDate('2026-04-01')).toBe('01 Apr 2026');
    expect(formatDate(new Date('2026-03-02T12:00:00Z'))).toBe('02 Mar 2026');
    expect(formatDate(null)).toBe('-');
    expect(formatDate(undefined)).toBe('-');
    expect(formatDate('not-a-date')).toBe('-');
    expect(formatDate('not-a-date', 'not-a-date')).toBe('not-a-date');
  });

  it('formats date-times consistently in en-GB with a fallback', () => {
    const formatted = formatDateTime('2026-04-01T10:30:00Z');
    expect(formatted).toMatch(/^\d{2} [A-Z][a-z]{2} 2026, \d{2}:\d{2}$/);
    expect(formatDateTime(null, 'not yet')).toBe('not yet');
    expect(formatDateTime('invalid', 'not yet')).toBe('not yet');
  });

  it('formats date-times in WIB (Asia/Jakarta) with a fallback', () => {
    expect(formatDateTimeWib('2026-04-01T10:30:00Z')).toBe('01 Apr 2026, 17:30 WIB');
    expect(formatDateTimeWib('2026-04-01T20:15:00+00:00')).toBe('02 Apr 2026, 03:15 WIB');
    expect(formatDateTimeWib(null, 'not yet')).toBe('not yet');
    expect(formatDateTimeWib('invalid', 'not yet')).toBe('not yet');
  });
});
