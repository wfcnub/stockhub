import { describe, expect, it } from 'vitest';
import { ApiError } from '@/lib/api';
import {
  activeSignalLabel,
  detectorLabel,
  isPlausibleSymbol,
  normalizeSymbol,
  normalizeWatchlistName,
  parseWatchlistParam,
  pickWatchlistId,
  trackRecordLabel,
  watchlistErrorMessage,
  watchlistNameProblem,
} from './watchlists';

describe('watchlist names', () => {
  it('trims and collapses spaces', () => {
    expect(normalizeWatchlistName('  Core   banks ')).toBe('Core banks');
  });

  it('rejects empty, too long and duplicate names (ignoring case)', () => {
    expect(watchlistNameProblem('   ', [])).toBe('Enter a name.');
    expect(watchlistNameProblem('x'.repeat(81), [])).toBe('Use at most 80 characters.');
    expect(watchlistNameProblem('x'.repeat(80), [])).toBeNull();
    expect(watchlistNameProblem('core BANKS', ['Core banks'])).toBe('A watchlist with this name exists.');
  });

  it('lets a rename keep its own name in another case', () => {
    expect(watchlistNameProblem('CORE BANKS', ['Core banks'], 'Core banks')).toBeNull();
    expect(watchlistNameProblem('Energy', ['Core banks', 'Energy'], 'Core banks')).toBe(
      'A watchlist with this name exists.',
    );
  });
});

describe('symbols', () => {
  it('upper-cases and checks the IDX shape', () => {
    expect(normalizeSymbol(' bbca ')).toBe('BBCA');
    expect(isPlausibleSymbol('BBCA')).toBe(true);
    expect(isPlausibleSymbol('BBCA-W')).toBe(true);
    expect(isPlausibleSymbol('')).toBe(false);
    expect(isPlausibleSymbol('BB CA')).toBe(false);
    expect(isPlausibleSymbol('-BBCA')).toBe(false);
  });
});

describe('?list= selection', () => {
  it('parses positive integers only', () => {
    expect(parseWatchlistParam('7')).toBe(7);
    expect(parseWatchlistParam(null)).toBeNull();
    expect(parseWatchlistParam('0')).toBeNull();
    expect(parseWatchlistParam('-2')).toBeNull();
    expect(parseWatchlistParam('1e3')).toBeNull();
    expect(parseWatchlistParam('99999999999999999999')).toBeNull();
  });

  it('keeps an existing id and falls back to the first list', () => {
    const lists = [{ id: 3 }, { id: 9 }];
    expect(pickWatchlistId(9, lists)).toBe(9);
    expect(pickWatchlistId(4, lists)).toBe(3);
    expect(pickWatchlistId(null, lists)).toBe(3);
    expect(pickWatchlistId(null, [])).toBeNull();
  });
});

describe('labels', () => {
  it('names detectors and signals', () => {
    expect(detectorLabel('divergence')).toBe('Divergence');
    expect(detectorLabel('volume_breakout')).toBe('Volume breakout');
    expect(
      activeSignalLabel({
        event_id: 1,
        detector_id: 'triangle',
        detector_version: '1.0.0',
        signal_date: '2026-12-01',
        direction: 'bullish',
        sub_type: 'SYMMETRICAL',
        entry_price: 100,
        invalidation_level: null,
        target_level: null,
      }),
    ).toBe('Triangle · symmetrical');
    expect(
      trackRecordLabel({
        detector_id: 'divergence',
        horizon: 20,
        n: 7,
        hits: 3,
        win_rate: 3 / 7,
        avg_net_return_pct: 1.1,
        low_sample: true,
      }),
    ).toBe('3/7 hits');
  });
});

describe('watchlistErrorMessage', () => {
  it("shows the backend's reason for 404, 409 and 422 without the status suffix", () => {
    expect(watchlistErrorMessage(new ApiError("Watchlist 'X' already exists (HTTP 409)", 409), 'f')).toBe(
      "Watchlist 'X' already exists",
    );
    expect(watchlistErrorMessage(new ApiError("Ticker 'ZZZZ' not found (HTTP 404)", 404), 'f')).toBe(
      "Ticker 'ZZZZ' not found",
    );
  });

  it('explains read-only deployments', () => {
    expect(watchlistErrorMessage(new ApiError('Method not allowed (HTTP 405)', 405), 'f')).toBe(
      'Watchlists are read-only on this deployment.',
    );
    expect(watchlistErrorMessage(new ApiError('Admin disabled', 403, 'admin-disabled'), 'f')).toBe(
      'Watchlists are read-only on this deployment.',
    );
  });

  it('keeps other messages and falls back for non-errors', () => {
    expect(watchlistErrorMessage(new ApiError('Server error (HTTP 500)', 500), 'f')).toBe('Server error (HTTP 500)');
    expect(watchlistErrorMessage('boom', 'Could not save.')).toBe('Could not save.');
  });
});
