/**
 * Trade journal helpers (#191, API_CONTRACT §15).
 *
 * The journal is manual bookkeeping: every trade is typed in by the user. There is no broker
 * connection and no order execution anywhere in this module or the pages that use it.
 *
 * The form keeps raw strings so a half-typed number is never lost; `validateJournalForm` turns them
 * into a request body with the backend's rules, and `previewJournalTrade` mirrors the backend's P&L
 * and R formulas so the dialog can show the result before saving.
 */
import type {
  JournalLinkedSignal,
  JournalSide,
  JournalStatus,
  JournalTrade,
  JournalTradeCreate,
  JournalTradesParams,
  JournalTradeUpdate,
  SignalHistoryEvent,
} from '@/types';

export const JOURNAL_PATH = '/journal';
export const JOURNAL_PAGE_SIZE = 25;
export const JOURNAL_TEXT_MAX = 2000;
export const JOURNAL_SIDES: readonly JournalSide[] = ['long', 'short'];

export type JournalStatusFilter = 'all' | JournalStatus;
export const JOURNAL_STATUS_FILTERS: readonly JournalStatusFilter[] = ['all', 'open', 'closed'];

// ============ Numbers and dates ============

const GROUPED_THOUSANDS = /^\d{1,3}(\.\d{3})+$/;

/**
 * Parses a typed amount. Accepts `1000`, `1000.5`, the id-ID forms `1.000` and `1.000,5`, and `0,5`.
 * Returns `null` for an empty field and `undefined` when the text is not a number.
 */
export function parseAmount(raw: string): number | null | undefined {
  const text = raw.trim().replace(/\s+/g, '');
  if (!text) return null;
  let normalized = text;
  if (text.includes(',')) {
    normalized = text.replace(/\./g, '').replace(',', '.');
  } else if (GROUPED_THOUSANDS.test(text)) {
    normalized = text.replace(/\./g, '');
  }
  if (!/^-?\d+(\.\d+)?$/.test(normalized)) return undefined;
  const value = Number(normalized);
  return Number.isFinite(value) ? value : undefined;
}

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

export function isIsoDate(value: string): boolean {
  if (!ISO_DATE.test(value)) return false;
  const date = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

/** Today's date in the browser's time zone, as YYYY-MM-DD. */
export function todayIso(now: Date = new Date()): string {
  const month = String(now.getMonth() + 1).padStart(2, '0');
  const day = String(now.getDate()).padStart(2, '0');
  return `${now.getFullYear()}-${month}-${day}`;
}

function daysBetween(from: string, to: string): number {
  return Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000);
}

function toInput(value: number | null | undefined): string {
  return value === null || value === undefined ? '' : String(value);
}

// ============ Form ============

export interface JournalFormValues {
  symbol: string;
  side: JournalSide;
  entryDate: string;
  entryPrice: string;
  quantity: string;
  entryFees: string;
  exitDate: string;
  exitPrice: string;
  exitFees: string;
  stopPrice: string;
  targetPrice: string;
  signalEventId: string;
  thesis: string;
  exitNote: string;
}

export type JournalFormField = keyof JournalFormValues;
export type JournalFormErrors = Partial<Record<JournalFormField, string>>;

export function emptyJournalForm(today: string): JournalFormValues {
  return {
    symbol: '',
    side: 'long',
    entryDate: today,
    entryPrice: '',
    quantity: '',
    entryFees: '',
    exitDate: '',
    exitPrice: '',
    exitFees: '',
    stopPrice: '',
    targetPrice: '',
    signalEventId: '',
    thesis: '',
    exitNote: '',
  };
}

export function journalFormFromTrade(trade: JournalTrade): JournalFormValues {
  return {
    symbol: trade.symbol,
    side: trade.side,
    entryDate: trade.entry_date,
    entryPrice: toInput(trade.entry_price),
    quantity: toInput(trade.quantity),
    entryFees: trade.entry_fees ? toInput(trade.entry_fees) : '',
    exitDate: trade.exit_date ?? '',
    exitPrice: toInput(trade.exit_price),
    exitFees: trade.exit_fees ? toInput(trade.exit_fees) : '',
    stopPrice: toInput(trade.stop_price),
    targetPrice: toInput(trade.target_price),
    signalEventId: toInput(trade.signal_event_id),
    thesis: trade.thesis ?? '',
    exitNote: trade.exit_note ?? '',
  };
}

/** Same as `journalFormFromTrade`, with today's exit date filled in so the user only types the price. */
export function journalCloseForm(trade: JournalTrade, today: string): JournalFormValues {
  const values = journalFormFromTrade(trade);
  return { ...values, exitDate: values.exitDate || (today >= trade.entry_date ? today : trade.entry_date) };
}

/** URL params written by `buildLogTradeHref`; read by the journal page to prefill a new entry. */
export const LOG_TRADE_PARAMS = {
  open: 'new',
  symbol: 'symbol',
  side: 'side',
  entryPrice: 'entry_price',
  stopPrice: 'stop_price',
  targetPrice: 'target_price',
  signalEventId: 'signal_event_id',
  // Paper trade (#305): the journal page fills the entry from the next open after the signal.
  paper: 'paper',
  detector: 'detector',
  subType: 'sub_type',
  signalDate: 'signal_date',
  horizon: 'horizon',
} as const;

export function hasLogTradePrefill(get: (key: string) => string | null): boolean {
  return get(LOG_TRADE_PARAMS.open) === '1';
}

/** A new-entry form prefilled from the "Log trade" link. Unknown or malformed values are ignored. */
export function journalFormFromPrefill(get: (key: string) => string | null, today: string): JournalFormValues {
  const values = emptyJournalForm(today);
  const symbol = get(LOG_TRADE_PARAMS.symbol);
  if (symbol && /^[A-Za-z0-9.^=-]{1,20}$/.test(symbol)) values.symbol = symbol.toUpperCase();
  const side = get(LOG_TRADE_PARAMS.side);
  if (side === 'long' || side === 'short') values.side = side;
  const positive = (key: string) => {
    const raw = get(key);
    const parsed = raw === null ? null : parseAmount(raw);
    return typeof parsed === 'number' && parsed > 0 ? String(parsed) : '';
  };
  values.entryPrice = positive(LOG_TRADE_PARAMS.entryPrice);
  values.stopPrice = positive(LOG_TRADE_PARAMS.stopPrice);
  values.targetPrice = positive(LOG_TRADE_PARAMS.targetPrice);
  const eventId = get(LOG_TRADE_PARAMS.signalEventId);
  if (eventId && /^[1-9]\d{0,15}$/.test(eventId)) values.signalEventId = eventId;
  return values;
}

/** Every field of a trade, parsed. Optional fields are `null` when empty. */
export interface NormalizedJournalTrade {
  symbol: string;
  side: JournalSide;
  entry_date: string;
  entry_price: number;
  quantity: number;
  entry_fees: number;
  exit_date: string | null;
  exit_price: number | null;
  exit_fees: number;
  stop_price: number | null;
  target_price: number | null;
  signal_event_id: number | null;
  thesis: string | null;
  exit_note: string | null;
}

export interface JournalFormResult {
  errors: JournalFormErrors;
  trade: NormalizedJournalTrade | null;
}

/** Checks the form with the backend's rules (§15 POST/PATCH) so most mistakes never reach the server. */
export function validateJournalForm(values: JournalFormValues): JournalFormResult {
  const errors: JournalFormErrors = {};

  const symbol = values.symbol.trim().toUpperCase();
  if (!symbol) errors.symbol = 'Enter a ticker symbol.';
  else if (!/^[A-Z0-9.^=-]{1,20}$/.test(symbol)) errors.symbol = 'Use the ticker symbol, e.g. BBCA.';

  const entryDate = values.entryDate.trim();
  if (!entryDate) errors.entryDate = 'Enter the entry date.';
  else if (!isIsoDate(entryDate)) errors.entryDate = 'Use a valid date.';

  const required = (field: JournalFormField, label: string): number | null => {
    const parsed = parseAmount(values[field] as string);
    if (parsed === null) errors[field] = `Enter the ${label}.`;
    else if (parsed === undefined) errors[field] = 'Enter a number.';
    else if (parsed <= 0) errors[field] = 'Must be more than 0.';
    else return parsed;
    return null;
  };
  const positiveOptional = (field: JournalFormField): number | null => {
    const parsed = parseAmount(values[field] as string);
    if (parsed === undefined) errors[field] = 'Enter a number.';
    else if (parsed !== null && parsed <= 0) errors[field] = 'Must be more than 0.';
    else return parsed;
    return null;
  };
  const fee = (field: JournalFormField): number => {
    const parsed = parseAmount(values[field] as string);
    if (parsed === undefined) errors[field] = 'Enter a number.';
    else if (parsed !== null && parsed < 0) errors[field] = 'Fees cannot be negative.';
    else return parsed ?? 0;
    return 0;
  };

  const entryPrice = required('entryPrice', 'entry price');
  const quantity = required('quantity', 'quantity');
  const entryFees = fee('entryFees');
  const exitFees = fee('exitFees');
  const stopPrice = positiveOptional('stopPrice');
  const targetPrice = positiveOptional('targetPrice');

  const exitDate = values.exitDate.trim();
  const exitPrice = positiveOptional('exitPrice');
  const exitPriceTyped = values.exitPrice.trim() !== '';
  if (exitDate && !isIsoDate(exitDate)) errors.exitDate = 'Use a valid date.';
  if (exitDate && !exitPriceTyped) errors.exitPrice = 'Enter the exit price, or clear the exit date.';
  if (!exitDate && exitPriceTyped) errors.exitDate = 'Enter the exit date, or clear the exit price.';
  if (exitDate && isIsoDate(exitDate) && isIsoDate(entryDate) && exitDate < entryDate) {
    errors.exitDate = 'The exit date cannot be before the entry date.';
  }

  let signalEventId: number | null = null;
  const signalText = values.signalEventId.trim();
  if (signalText) {
    if (/^[1-9]\d{0,15}$/.test(signalText)) signalEventId = Number(signalText);
    else errors.signalEventId = 'Use the signal event number.';
  }

  const thesis = values.thesis.trim();
  const exitNote = values.exitNote.trim();
  if (thesis.length > JOURNAL_TEXT_MAX) errors.thesis = `Keep it under ${JOURNAL_TEXT_MAX} characters.`;
  if (exitNote.length > JOURNAL_TEXT_MAX) errors.exitNote = `Keep it under ${JOURNAL_TEXT_MAX} characters.`;

  if (Object.keys(errors).length > 0 || entryPrice === null || quantity === null) {
    return { errors, trade: null };
  }

  return {
    errors,
    trade: {
      symbol,
      side: values.side,
      entry_date: entryDate,
      entry_price: entryPrice,
      quantity,
      entry_fees: entryFees,
      exit_date: exitDate || null,
      exit_price: exitDate ? exitPrice : null,
      exit_fees: exitFees,
      stop_price: stopPrice,
      target_price: targetPrice,
      signal_event_id: signalEventId,
      thesis: thesis || null,
      exit_note: exitNote || null,
    },
  };
}

/** `POST /journal/trades` body: empty optional fields are left out. */
export function toCreateBody(trade: NormalizedJournalTrade): JournalTradeCreate {
  const body: JournalTradeCreate = {
    symbol: trade.symbol,
    side: trade.side,
    entry_date: trade.entry_date,
    entry_price: trade.entry_price,
    quantity: trade.quantity,
    entry_fees: trade.entry_fees,
    exit_fees: trade.exit_fees,
  };
  if (trade.exit_date !== null && trade.exit_price !== null) {
    body.exit_date = trade.exit_date;
    body.exit_price = trade.exit_price;
  }
  if (trade.stop_price !== null) body.stop_price = trade.stop_price;
  if (trade.target_price !== null) body.target_price = trade.target_price;
  if (trade.signal_event_id !== null) body.signal_event_id = trade.signal_event_id;
  if (trade.thesis !== null) body.thesis = trade.thesis;
  if (trade.exit_note !== null) body.exit_note = trade.exit_note;
  return body;
}

/**
 * `PATCH /journal/trades/{id}` body: every editable field, with `null` clearing an emptied optional
 * one (clearing both exit fields reopens the trade). The symbol cannot change, so it is not sent.
 */
export function toUpdateBody(trade: NormalizedJournalTrade): JournalTradeUpdate {
  return {
    side: trade.side,
    entry_date: trade.entry_date,
    entry_price: trade.entry_price,
    quantity: trade.quantity,
    entry_fees: trade.entry_fees,
    exit_date: trade.exit_date,
    exit_price: trade.exit_price,
    exit_fees: trade.exit_fees,
    stop_price: trade.stop_price,
    target_price: trade.target_price,
    signal_event_id: trade.signal_event_id,
    thesis: trade.thesis,
    exit_note: trade.exit_note,
  };
}

// ============ P&L preview (same formulas as the backend, §15 "Trade row") ============

export interface JournalTradeMath {
  status: JournalStatus;
  grossPnl: number | null;
  netPnl: number | null;
  netReturnPct: number | null;
  initialRisk: number | null;
  rMultiple: number | null;
  holdingDays: number | null;
}

/** Initial risk when the stop sits on the losing side of entry, else null. */
export function initialRisk(side: JournalSide, entryPrice: number, stopPrice: number | null, quantity: number) {
  if (stopPrice === null) return null;
  const losingSide = side === 'long' ? stopPrice < entryPrice : stopPrice > entryPrice;
  return losingSide ? Math.abs(entryPrice - stopPrice) * quantity : null;
}

export function computeJournalMath(trade: NormalizedJournalTrade): JournalTradeMath {
  const risk = initialRisk(trade.side, trade.entry_price, trade.stop_price, trade.quantity);
  if (trade.exit_date === null || trade.exit_price === null) {
    return {
      status: 'open',
      grossPnl: null,
      netPnl: null,
      netReturnPct: null,
      initialRisk: risk,
      rMultiple: null,
      holdingDays: null,
    };
  }
  const direction = trade.side === 'long' ? 1 : -1;
  const grossPnl = (trade.exit_price - trade.entry_price) * trade.quantity * direction;
  const netPnl = grossPnl - trade.entry_fees - trade.exit_fees;
  const cost = trade.entry_price * trade.quantity;
  return {
    status: 'closed',
    grossPnl,
    netPnl,
    netReturnPct: cost > 0 ? (netPnl / cost) * 100 : null,
    initialRisk: risk,
    rMultiple: risk ? netPnl / risk : null,
    holdingDays: daysBetween(trade.entry_date, trade.exit_date),
  };
}

/** Live preview for the dialog; null until the form is valid. */
export function previewJournalTrade(values: JournalFormValues): JournalTradeMath | null {
  const { trade } = validateJournalForm(values);
  return trade ? computeJournalMath(trade) : null;
}

// ============ Linked signal ============

export type Tone = 'positive' | 'negative' | 'neutral';

/** How the trade compares with its linked signal's graded outcome (§15 `agrees`). */
export function describeSignalAgreement(
  signal: JournalLinkedSignal | null,
  status: JournalStatus,
): { label: string; detail: string; tone: Tone } | null {
  if (!signal) return null;
  const outcome = signal.outcome_status ?? 'not graded';
  const detail = `Signal +${signal.horizon}d outcome: ${outcome}`;
  if (signal.agrees === true) return { label: 'Agrees', detail, tone: 'positive' };
  if (signal.agrees === false) return { label: 'Disagrees', detail, tone: 'negative' };
  if (!signal.side_matches) return { label: 'Opposite side', detail, tone: 'neutral' };
  if (status === 'open') return { label: 'Trade open', detail, tone: 'neutral' };
  return { label: 'Signal pending', detail, tone: 'neutral' };
}

/** "Log trade" link for a signal from the ticker page's inspector: prefills symbol, side, entry, stop, target. */
export function buildLogTradeHref(
  symbol: string,
  event: Pick<SignalHistoryEvent, 'id' | 'direction' | 'entry_price' | 'invalidation_level' | 'target_level'>,
): string {
  const params = new URLSearchParams();
  params.set(LOG_TRADE_PARAMS.open, '1');
  params.set(LOG_TRADE_PARAMS.symbol, symbol);
  params.set(LOG_TRADE_PARAMS.side, event.direction === 'bearish' ? 'short' : 'long');
  params.set(LOG_TRADE_PARAMS.entryPrice, String(event.entry_price));
  if (event.invalidation_level !== null) params.set(LOG_TRADE_PARAMS.stopPrice, String(event.invalidation_level));
  if (event.target_level !== null) params.set(LOG_TRADE_PARAMS.targetPrice, String(event.target_level));
  params.set(LOG_TRADE_PARAMS.signalEventId, String(event.id));
  return `${JOURNAL_PATH}?${params.toString()}`;
}

// ============ Paper trade (#305) ============

/** Shown wherever a paper trade is logged: no broker connection, no order, no real-money path. */
export const PAPER_TRADE_NOTE =
  'Paper trade: nothing goes to a broker and no order is placed. It only fills the journal so live results can be compared with the graded expectancy.';

/** What a signal or screener row hands to the journal for a paper trade. */
export interface PaperTradeSignal {
  symbol: string;
  /** Human detector name, e.g. "RSI divergence". */
  detector: string;
  subType?: string | null;
  /** YYYY-MM-DD of the signal bar. */
  signalDate: string;
  direction: 'bullish' | 'bearish';
  horizon: number;
  stopPrice?: number | null;
  targetPrice?: number | null;
  signalEventId?: number | null;
}

export interface PaperTradeInfo {
  detector: string;
  subType: string | null;
  signalDate: string;
  horizon: number;
}

/**
 * "Log as paper trade" link: prefills symbol, side, invalidation stop, target, signal event and a
 * thesis with the detector, signal date and horizon. The entry is left to the journal page, which
 * takes the next open after the signal (the first executable fill after the evening scan).
 */
export function buildPaperTradeHref(signal: PaperTradeSignal): string {
  const params = new URLSearchParams();
  params.set(LOG_TRADE_PARAMS.open, '1');
  params.set(LOG_TRADE_PARAMS.paper, '1');
  params.set(LOG_TRADE_PARAMS.symbol, signal.symbol);
  params.set(LOG_TRADE_PARAMS.side, signal.direction === 'bearish' ? 'short' : 'long');
  if (signal.stopPrice !== null && signal.stopPrice !== undefined) {
    params.set(LOG_TRADE_PARAMS.stopPrice, String(signal.stopPrice));
  }
  if (signal.targetPrice !== null && signal.targetPrice !== undefined) {
    params.set(LOG_TRADE_PARAMS.targetPrice, String(signal.targetPrice));
  }
  if (signal.signalEventId) params.set(LOG_TRADE_PARAMS.signalEventId, String(signal.signalEventId));
  params.set(LOG_TRADE_PARAMS.detector, signal.detector);
  if (signal.subType) params.set(LOG_TRADE_PARAMS.subType, signal.subType);
  params.set(LOG_TRADE_PARAMS.signalDate, signal.signalDate);
  params.set(LOG_TRADE_PARAMS.horizon, String(signal.horizon));
  return `${JOURNAL_PATH}?${params.toString()}`;
}

/** The paper-trade part of a prefill link, or null when it is not a paper trade or is malformed. */
export function readPaperTradeInfo(get: (key: string) => string | null): PaperTradeInfo | null {
  if (get(LOG_TRADE_PARAMS.paper) !== '1') return null;
  const signalDate = get(LOG_TRADE_PARAMS.signalDate) ?? '';
  const horizon = Number(get(LOG_TRADE_PARAMS.horizon));
  const detector = (get(LOG_TRADE_PARAMS.detector) ?? '').trim().slice(0, 80);
  if (!isIsoDate(signalDate) || !Number.isInteger(horizon) || horizon < 1 || horizon > 500 || !detector) return null;
  const subType = (get(LOG_TRADE_PARAMS.subType) ?? '').trim().slice(0, 40) || null;
  return { detector, subType, signalDate, horizon };
}

/** The thesis a paper trade starts with; the user can edit it. */
export function paperTradeThesis(info: PaperTradeInfo, formatDay: (iso: string) => string): string {
  const what = info.subType ? `${info.detector} (${info.subType})` : info.detector;
  return `Paper trade, no real money. ${what} signal on ${formatDay(info.signalDate)}, +${info.horizon}d horizon, entry at the next open.`;
}

/**
 * The next open after the signal bar: the first bar dated after `signalDate`, at its open (the close
 * when the open is missing, as the live leaderboard does). Null when that bar is not stored yet.
 */
export function nextOpenAfter(
  points: readonly { date: string; open?: number | null; close: number }[],
  signalDate: string,
): { date: string; price: number } | null {
  const next = points.filter((p) => p.date.slice(0, 10) > signalDate).sort((a, b) => a.date.localeCompare(b.date))[0];
  if (!next) return null;
  const price = next.open ?? next.close;
  return Number.isFinite(price) && price > 0
    ? { date: next.date.slice(0, 10), price: Math.round(price * 100) / 100 }
    : null;
}

/** The shortest chart range that still reaches back to the signal date. */
export function chartRangeSince(signalDate: string, today: string): '3M' | '1Y' | '5Y' | 'ALL' {
  const days = daysBetween(signalDate, today);
  if (days <= 80) return '3M';
  if (days <= 350) return '1Y';
  if (days <= 1800) return '5Y';
  return 'ALL';
}

/** Unix seconds of a screener row's signal bar as YYYY-MM-DD (UTC, like the stored bar dates). */
export function isoDateFromUnix(seconds: number): string {
  return new Date(seconds * 1000).toISOString().slice(0, 10);
}

// ============ List URL state ============

export interface JournalUrlState {
  status: JournalStatusFilter;
  symbol: string;
  /** Zero-based; the URL holds the one-based page. */
  page: number;
}

export function parseJournalUrlState(get: (key: string) => string | null): JournalUrlState {
  const status = get('status');
  const symbol = (get('ticker') ?? '').trim().toUpperCase();
  const page = Number(get('page'));
  return {
    status: status === 'open' || status === 'closed' ? status : 'all',
    symbol: /^[A-Z0-9.^=-]{1,20}$/.test(symbol) ? symbol : '',
    page: Number.isInteger(page) && page > 1 ? page - 1 : 0,
  };
}

/** Writes the list filters; the "Log trade" prefill params are dropped once the dialog has read them. */
export function buildJournalSearchParams(state: JournalUrlState): string {
  const params = new URLSearchParams();
  if (state.status !== 'all') params.set('status', state.status);
  if (state.symbol) params.set('ticker', state.symbol);
  if (state.page > 0) params.set('page', String(state.page + 1));
  return params.toString();
}

export function toJournalTradesParams(state: JournalUrlState, pageSize = JOURNAL_PAGE_SIZE): JournalTradesParams {
  const params: JournalTradesParams = { limit: pageSize, offset: state.page * pageSize };
  if (state.status !== 'all') params.status = state.status;
  if (state.symbol) params.symbol = state.symbol;
  return params;
}

export function toneOf(value: number | null | undefined): Tone {
  if (value === null || value === undefined || value === 0) return 'neutral';
  return value > 0 ? 'positive' : 'negative';
}
