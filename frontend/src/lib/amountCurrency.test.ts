import { describe, expect, it } from 'vitest';
import { convertAmount, formatConvertedAmount, parseAmountCurrency } from './amountCurrency';

const RATES = { base: 'USD', rates: { IDR: 16_400, SGD: 1.34, JPY: 150 } };

describe('amount currency (#148)', () => {
  it('parses the stored choice and falls back to native', () => {
    expect(parseAmountCurrency('USD')).toBe('USD');
    expect(parseAmountCurrency('IDR')).toBe('IDR');
    expect(parseAmountCurrency('usd')).toBe('native');
    expect(parseAmountCurrency(null)).toBe('native');
  });

  it('converts through USD like the API cross rates', () => {
    expect(convertAmount(12.4e9, 'USD', 'IDR', RATES)).toBeCloseTo(203.36e12);
    expect(convertAmount(16_400_000_000, 'IDR', 'USD', RATES)).toBeCloseTo(1_000_000);
    expect(convertAmount(1_340, 'SGD', 'IDR', RATES)).toBeCloseTo(16_400_000);
    expect(convertAmount(5, 'idr', 'IDR', RATES)).toBe(5);
  });

  it('returns null instead of guessing when a rate is missing', () => {
    expect(convertAmount(1, 'HKD', 'USD', RATES)).toBeNull();
    expect(convertAmount(1, 'USD', 'MYR', RATES)).toBeNull();
    expect(convertAmount(1, 'USD', 'IDR', { base: 'USD', rates: { IDR: 0 } })).toBeNull();
  });

  it('shortens converted thousands too', () => {
    expect(formatConvertedAmount(457_317.07, 'USD')).toBe('US$ 457,32 K');
    expect(formatConvertedAmount(1_000_000_000, 'USD')).toBe('US$ 1,00 B');
    expect(formatConvertedAmount(203.36e12, 'IDR')).toBe('Rp 203,36 T');
    expect(formatConvertedAmount(950, 'USD')).toBe('US$ 950');
  });
});
