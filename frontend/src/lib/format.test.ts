import { describe, expect, it } from 'vitest';
import {
  formatCompact,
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
});
