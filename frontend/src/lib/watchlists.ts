/**
 * Watchlist helpers (#190). The rules mirror API_CONTRACT.md section 13 so the UI can explain a
 * problem before the request, while the backend stays the source of truth.
 */
import { ApiError } from '@/lib/api';
import type { WatchlistActiveSignal, WatchlistTrackRecord } from '@/types';

export const WATCHLIST_NAME_MAX = 80;
export const WATCHLIST_LIMIT = 50;
export const WATCHLIST_ITEM_LIMIT = 200;
export const WATCHLIST_PARAM = 'list';

/** Trims and collapses inner whitespace, as the backend does. */
export function normalizeWatchlistName(raw: string): string {
  return raw.trim().replace(/\s+/g, ' ');
}

/** A short reason the name is not valid, or null. Duplicate checks are case-insensitive. */
export function watchlistNameProblem(
  raw: string,
  existingNames: readonly string[],
  currentName?: string,
): string | null {
  const name = normalizeWatchlistName(raw);
  if (!name) return 'Enter a name.';
  if (name.length > WATCHLIST_NAME_MAX) return `Use at most ${WATCHLIST_NAME_MAX} characters.`;
  const lower = name.toLowerCase();
  if (currentName !== undefined && lower === normalizeWatchlistName(currentName).toLowerCase()) return null;
  if (existingNames.some((existing) => existing.toLowerCase() === lower)) return 'A watchlist with this name exists.';
  return null;
}

/** Ticker symbols are upper case letters and digits (IDX), optionally with a dot or dash suffix. */
export function normalizeSymbol(raw: string): string {
  return raw.trim().toUpperCase();
}

export function isPlausibleSymbol(symbol: string): boolean {
  return /^[A-Z0-9][A-Z0-9.\-]{0,19}$/.test(symbol);
}

/** `?list=<id>`; null when absent or not a positive integer. */
export function parseWatchlistParam(raw: string | null): number | null {
  if (raw === null || !/^\d+$/.test(raw)) return null;
  const id = Number(raw);
  return Number.isSafeInteger(id) && id > 0 ? id : null;
}

/** The list to show: the requested one when it exists, else the first. */
export function pickWatchlistId(requested: number | null, available: readonly { id: number }[]): number | null {
  if (requested !== null && available.some((list) => list.id === requested)) return requested;
  return available[0]?.id ?? null;
}

const DETECTOR_LABELS: Record<string, string> = {
  divergence: 'Divergence',
  triangle: 'Triangle',
};

export function detectorLabel(detectorId: string): string {
  return DETECTOR_LABELS[detectorId] ?? detectorId.charAt(0).toUpperCase() + detectorId.slice(1).replace(/_/g, ' ');
}

/** "Triangle · symmetrical", "Divergence · regular". */
export function activeSignalLabel(signal: WatchlistActiveSignal): string {
  const subType = signal.sub_type ? signal.sub_type.replace(/_/g, ' ').toLowerCase() : '';
  return subType ? `${detectorLabel(signal.detector_id)} · ${subType}` : detectorLabel(signal.detector_id);
}

/** "3/7 hits" plus the win rate; low samples are flagged by the caller. */
export function trackRecordLabel(record: WatchlistTrackRecord): string {
  return `${record.hits}/${record.n} hits`;
}

/**
 * Plain copy for a failed watchlist write. 409s carry the backend's own reason (duplicate name,
 * already on the list, a limit), which is clearer than a generic message.
 */
export function watchlistErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    if (error.kind === 'admin-disabled' || error.status === 405) {
      return 'Watchlists are read-only on this deployment.';
    }
    if (error.status === 409 || error.status === 404 || error.status === 422) {
      return error.message.replace(/\s*\(HTTP \d+\)$/, '');
    }
    return error.message;
  }
  return error instanceof Error ? error.message : fallback;
}
