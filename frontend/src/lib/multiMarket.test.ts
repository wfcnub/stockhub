import { describe, expect, it } from 'vitest';
import {
  chartPriceFormat,
  currencyPrefix,
  formatMoneyCompact,
  formatPrice,
  formatRupiahCompact,
  pricePrecision,
} from './format';
import { parseTickerParam, splitTickerRef, tickerHref, tickerRef } from './symbols';

describe('currency-aware formatting (#147)', () => {
  it('keeps rupiah output unchanged when no currency is given', () => {
    expect(formatPrice(9875)).toBe('9.875');
    expect(formatPrice(11573.05)).toBe('11.573,05');
    expect(formatPrice(9875, 'IDR')).toBe('9.875');
    expect(formatRupiahCompact(1.12e15)).toBe('Rp 1.120,00 T');
  });

  it('shows two decimals for currencies with cents, even on whole prices', () => {
    expect(formatPrice(189, 'USD')).toBe('189,00');
    expect(formatPrice(189.5, 'usd')).toBe('189,50');
    expect(formatPrice(42, 'SGD')).toBe('42,00');
  });

  it('drops decimals on whole yen prices', () => {
    expect(formatPrice(2450, 'JPY')).toBe('2.450');
  });

  it('shows four decimals for FX and crypto', () => {
    expect(formatPrice(1.0842, 'USD', 'fx')).toBe('1,0842');
    expect(formatPrice(0.5, 'USD', 'crypto')).toBe('0,5000');
    expect(pricePrecision('USD', 'FX')).toEqual({ digits: 4, minMove: 0.0001 });
    expect(pricePrecision('IDR', 'equity')).toEqual({ digits: 2, minMove: 0.01 });
  });

  it('prefixes amounts with the currency sign, or the ISO code when it has none here', () => {
    expect(currencyPrefix(null)).toBe('Rp');
    expect(currencyPrefix('usd')).toBe('US$');
    expect(currencyPrefix('EUR')).toBe('EUR');
    expect(formatMoneyCompact(3.4e12, 'USD')).toBe('US$ 3,40 T');
    expect(formatMoneyCompact(null, 'USD')).toBe('-');
  });

  it('builds chart price formats per quote', () => {
    const usd = chartPriceFormat('USD', 'equity');
    expect(usd.minMove).toBe(0.01);
    expect(usd.formatter(189)).toBe('189,00');
    expect(chartPriceFormat('IDR').formatter(9875)).toBe('9.875');
  });
});

describe('ticker references (#147)', () => {
  it('links IDX tickers by bare symbol and others by canonical id', () => {
    expect(tickerRef({ symbol: 'BBCA', exchange: 'IDX', canonical_id: 'IDX:BBCA' })).toBe('BBCA');
    expect(tickerRef({ symbol: 'BBCA' })).toBe('BBCA');
    expect(tickerRef({ symbol: 'AAPL', exchange: 'NASDAQ', canonical_id: 'NASDAQ:AAPL' })).toBe('NASDAQ:AAPL');
    expect(tickerRef({ symbol: 'AAPL', exchange: 'nasdaq' })).toBe('NASDAQ:AAPL');
  });

  it('percent-encodes the colon in hrefs and keeps query strings', () => {
    expect(tickerHref({ symbol: 'BBCA', exchange: 'IDX' })).toBe('/tickers/BBCA');
    expect(tickerHref({ symbol: 'AAPL', exchange: 'NASDAQ', canonical_id: 'NASDAQ:AAPL' })).toBe(
      '/tickers/NASDAQ%3AAAPL',
    );
    expect(tickerHref('NASDAQ:AAPL', 'mode=triangle')).toBe('/tickers/NASDAQ%3AAAPL?mode=triangle');
    expect(tickerHref('BBCA', new URLSearchParams())).toBe('/tickers/BBCA');
  });

  it('reads route params whether or not they arrive encoded', () => {
    expect(parseTickerParam('NASDAQ%3AAAPL')).toBe('NASDAQ:AAPL');
    expect(parseTickerParam('nasdaq:aapl')).toBe('NASDAQ:AAPL');
    expect(parseTickerParam('bbca')).toBe('BBCA');
    expect(parseTickerParam(['BBRI'])).toBe('BBRI');
    expect(parseTickerParam(undefined)).toBe('');
    expect(parseTickerParam('100%')).toBe('100%');
  });

  it('splits a reference into exchange and symbol', () => {
    expect(splitTickerRef('NASDAQ:AAPL')).toEqual({ exchange: 'NASDAQ', symbol: 'AAPL' });
    expect(splitTickerRef('BBCA')).toEqual({ exchange: null, symbol: 'BBCA' });
  });
});
