import { describe, expect, it } from 'vitest';
import {
  ANY_MARKET,
  ASSET_CLASS_OPTIONS,
  EXCHANGE_OPTIONS,
  applyMarketParams,
  hasMarketFilter,
  liquidityCurrency,
  marketQueryParams,
  parseAssetClass,
  parseExchange,
  parseMarketFilter,
} from './markets';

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

describe('market filter (#148)', () => {
  it('reads exchange and asset_class from the URL and drops unknown values', () => {
    const get = (search: string) => {
      const params = new URLSearchParams(search);
      return (key: string) => params.get(key);
    };
    expect(parseMarketFilter(get('exchange=nasdaq&asset_class=ETF'))).toEqual({
      exchange: 'NASDAQ',
      assetClass: 'etf',
    });
    expect(parseMarketFilter(get('exchange=LSE&asset_class=bond'))).toEqual(ANY_MARKET);
  });

  it('writes and clears the URL parameters, and leaves "any" out of API calls', () => {
    const params = new URLSearchParams('mode=fundamentals&exchange=IDX&page=2');
    expect(applyMarketParams(params, { exchange: '', assetClass: 'equity' }).toString()).toBe(
      'mode=fundamentals&page=2&asset_class=equity',
    );
    expect(marketQueryParams(ANY_MARKET)).toEqual({});
    expect(marketQueryParams({ exchange: 'SGX', assetClass: '' })).toEqual({ exchange: 'SGX' });
    expect(hasMarketFilter(ANY_MARKET)).toBe(false);
    expect(hasMarketFilter({ exchange: '', assetClass: 'fx' })).toBe(true);
  });
});

describe('liquidityCurrency (#148)', () => {
  it('uses the selected exchange currency, else IDR applied per listing', () => {
    expect(liquidityCurrency({ exchange: 'NASDAQ', assetClass: '' })).toEqual({ currency: 'USD', mixed: false });
    expect(liquidityCurrency({ exchange: 'IDX', assetClass: 'equity' })).toEqual({ currency: 'IDR', mixed: false });
    expect(liquidityCurrency({ exchange: 'TSE', assetClass: '' })).toEqual({ currency: 'JPY', mixed: false });
    expect(liquidityCurrency(ANY_MARKET)).toEqual({ currency: 'IDR', mixed: true });
    expect(liquidityCurrency({ exchange: '', assetClass: 'etf' })).toEqual({ currency: 'IDR', mixed: true });
  });

  it('knows a currency for every exchange option', () => {
    for (const option of EXCHANGE_OPTIONS) {
      expect(liquidityCurrency({ exchange: option.value, assetClass: '' }).mixed).toBe(false);
    }
  });
});
