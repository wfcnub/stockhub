'use client';

import { createContext, useContext, useSyncExternalStore, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import {
  AMOUNT_CURRENCIES,
  AMOUNT_CURRENCY_LABELS,
  AMOUNT_CURRENCY_STORAGE_KEY,
  convertAmount,
  formatConvertedAmount,
  parseAmountCurrency,
  type AmountCurrency,
} from '@/lib/amountCurrency';
import { DEFAULT_CURRENCY, formatAmountCompact, formatDate, formatMoneyCompact } from '@/lib/format';
import { fxRatesQuery } from '@/lib/queries';
import type { FxRatesResponse } from '@/types';

interface AmountCurrencyState {
  target: AmountCurrency;
  setTarget: (next: AmountCurrency) => void;
  rates: FxRatesResponse | undefined;
  ratesFailed: boolean;
}

const AmountCurrencyContext = createContext<AmountCurrencyState>({
  target: 'native',
  setTarget: () => {},
  rates: undefined,
  ratesFailed: false,
});

/** Holds the amount currency for the screener tables and loads rates only when one is chosen. */
const listeners = new Set<() => void>();

/** Used when storage is blocked, so the toggle still works for this visit. */
let fallback: AmountCurrency = 'native';

/** The stored choice; the in-memory fallback only when storage is blocked. */
function readStoredCurrency(): AmountCurrency {
  try {
    return parseAmountCurrency(window.localStorage.getItem(AMOUNT_CURRENCY_STORAGE_KEY));
  } catch {
    return fallback;
  }
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  window.addEventListener('storage', listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener('storage', listener);
  };
}

function storeCurrency(next: AmountCurrency) {
  try {
    window.localStorage.setItem(AMOUNT_CURRENCY_STORAGE_KEY, next);
  } catch {
    // Not remembered; the screen still follows the in-memory fallback below.
  }
  fallback = next;
  listeners.forEach((listener) => listener());
}

/** Holds the amount currency for the screener tables and loads rates only when one is chosen. */
export function AmountCurrencyProvider({ children }: { children: ReactNode }) {
  // The server render has no storage: it renders native, then the client applies the stored choice.
  const target = useSyncExternalStore(subscribe, readStoredCurrency, () => 'native' as AmountCurrency);
  const setTarget = storeCurrency;

  const fx = useQuery({ ...fxRatesQuery(), enabled: target !== 'native' });

  return (
    <AmountCurrencyContext.Provider value={{ target, setTarget, rates: fx.data, ratesFailed: fx.isError }}>
      {children}
    </AmountCurrencyContext.Provider>
  );
}

export function useAmountCurrency(): AmountCurrencyState {
  return useContext(AmountCurrencyContext);
}

/**
 * An amount (traded value, market cap) in the chosen currency. Converted amounts carry "≈" and a
 * title with the native amount; without a rate the native amount is shown unchanged.
 */
export function Amount({ value, currency }: { value: number | null | undefined; currency?: string | null }) {
  const { target, rates } = useAmountCurrency();
  const native = (currency || DEFAULT_CURRENCY).toUpperCase();
  if (value === null || value === undefined || target === 'native' || target === native || !rates) {
    return <>{formatAmountCompact(value, native)}</>;
  }
  const converted = convertAmount(value, native, target, rates);
  if (converted === null) return <>{formatAmountCompact(value, native)}</>;
  return (
    <span title={`${formatMoneyCompact(value, native)} at ${formatDate(rates.as_of ?? null)} rates`}>
      ≈ {formatConvertedAmount(converted, target)}
    </span>
  );
}

/** Native / USD / IDR switch, with a line on which rates are used. */
export function AmountCurrencyToggle() {
  const { target, setTarget, rates, ratesFailed } = useAmountCurrency();
  return (
    <div className="flex flex-col items-end gap-1">
      <div className="flex items-center gap-2">
        <span id="amount-currency-label" className="text-sm font-medium text-muted-foreground">
          Amounts in
        </span>
        <ToggleGroup
          type="single"
          variant="outline"
          value={target}
          onValueChange={(value) => {
            if (value) setTarget(value as AmountCurrency);
          }}
          aria-labelledby="amount-currency-label"
        >
          {AMOUNT_CURRENCIES.map((code) => (
            <ToggleGroupItem key={code} value={code} className="h-9 px-3 text-sm">
              {AMOUNT_CURRENCY_LABELS[code]}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      </div>
      {target === 'native' ? null : ratesFailed ? (
        <p role="status" className="text-xs text-destructive">
          Exchange rates are unavailable; amounts stay in each listing&apos;s currency.
        </p>
      ) : rates ? (
        <p className="text-xs text-subtle-foreground">
          ≈ converted at daily closes of {formatDate(rates.as_of ?? null)} (
          {rates.source === 'yahoo' ? 'Yahoo' : rates.source})
        </p>
      ) : null}
    </div>
  );
}
