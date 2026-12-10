import { describe, expect, it } from 'vitest';
import { ASSET_CLASS_OPTIONS, EXCHANGE_OPTIONS, parseAssetClass, parseExchange } from './markets';

describe('market filter options', () => {
  it('match the values the API accepts', () => {
    expect(EXCHANGE_OPTIONS.map((o) => o.value)).toEqual([
      'IDX',
      'NYSE',
      'NASDAQ',
      'NYSEARCA',
      'BATS',
      'AMEX',
      'US',
      'SGX',
      'KLSE',
      'HKEX',
      'TSE',
    ]);
    expect(ASSET_CLASS_OPTIONS.map((o) => o.value)).toEqual([
      'equity',
      'etf',
      'index',
      'fx',
      'crypto',
      'rate',
      'commodity',
    ]);
  });

  it('normalise case from a URL', () => {
    expect(parseExchange(' nasdaq ')).toBe('NASDAQ');
    expect(parseAssetClass('ETF')).toBe('etf');
  });

  it('drop unknown or missing values instead of sending them', () => {
    expect(parseExchange('LSE')).toBe('');
    expect(parseExchange(null)).toBe('');
    expect(parseAssetClass('bond')).toBe('');
    expect(parseAssetClass(undefined)).toBe('');
  });
});
