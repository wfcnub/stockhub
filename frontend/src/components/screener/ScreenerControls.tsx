'use client';

import Link from 'next/link';
import { HOME_EXCHANGE } from '@/lib/symbols';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, RotateCcw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';
import { cn } from '@/lib/utils';
import {
  ITEMS_PER_PAGE_OPTIONS,
  liquidityPresets,
  type LiquidityPreset,
  LOOKBACK_DAYS_OPTIONS,
  parseLiquidityInput,
} from '@/lib/screenerLogic';

export const STRATEGY_COLORS: Record<string, string> = {
  BULLISH_CONFIRMED: 'var(--signal-confirmed)',
  BULLISH_AGGRESSIVE: 'var(--signal-aggressive)',
  BULLISH_EMERGING: 'var(--signal-pending)',
};

export function FilterField({
  label,
  htmlFor,
  children,
}: {
  label: string;
  htmlFor: string;
  children: React.ReactNode;
}) {
  return (
    <div className="min-w-0 space-y-1.5">
      <Label htmlFor={htmlFor} className="text-xs text-muted-foreground">
        {label}
      </Label>
      {children}
    </div>
  );
}

export function NumberField({
  id,
  label,
  min,
  max,
  value,
  onChange,
}: {
  id: string;
  label: string;
  min: number;
  max: number;
  value: number;
  onChange: (value: number) => void;
}) {
  return (
    <FilterField label={label} htmlFor={id}>
      <Input
        id={id}
        type="number"
        inputMode="numeric"
        min={min}
        max={max}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="tabular-nums"
      />
    </FilterField>
  );
}

export function SwitchField({
  id,
  label,
  checked,
  onCheckedChange,
}: {
  id: string;
  label: string;
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
}) {
  return (
    <div className="flex items-center gap-3 max-md:min-h-11">
      <Switch id={id} checked={checked} onCheckedChange={onCheckedChange} />
      <Label htmlFor={id} className="text-sm font-medium">
        {label}
      </Label>
    </div>
  );
}

export function SymbolCell({
  symbol,
  name,
  href,
  exchange,
  linkClassName,
}: {
  symbol: string;
  name: string | null;
  href: string;
  /** Shown before the name for markets other than IDX (#148), so a mixed list says where each row trades. */
  exchange?: string | null;
  linkClassName?: string;
}) {
  const market = exchange && exchange.toUpperCase() !== HOME_EXCHANGE ? exchange.toUpperCase() : null;
  return (
    <div className="min-w-0">
      <Link
        href={href}
        className={cn(
          'font-mono font-semibold hover:underline focus-visible:underline focus-visible:outline-none',
          linkClassName,
        )}
      >
        {symbol}
      </Link>
      <p className="max-w-[14rem] truncate text-xs text-muted-foreground">
        {market ? <span className="font-medium">{market}</span> : null}
        {market && name ? ' · ' : null}
        {name}
      </p>
    </div>
  );
}

export function LookbackSelect({ value, onChange }: { value: number; onChange: (value: number) => void }) {
  return (
    <FilterField label="Lookback" htmlFor="lookbackDays">
      <Select value={String(value)} onValueChange={(next) => onChange(Number(next))}>
        <SelectTrigger id="lookbackDays" className="w-full">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {LOOKBACK_DAYS_OPTIONS.map((option) => (
            <SelectItem key={option} value={String(option)}>
              {option === 1 ? '1 day' : `${option} days`}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </FilterField>
  );
}

export function PageSizeSelect({ value, onChange }: { value: number; onChange: (value: number) => void }) {
  return (
    <FilterField label="Rows per page" htmlFor="itemsPerPage">
      <Select value={String(value)} onValueChange={(next) => onChange(Number(next))}>
        <SelectTrigger id="itemsPerPage" className="w-full" aria-label="Items per page">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {ITEMS_PER_PAGE_OPTIONS.map((size) => (
            <SelectItem key={size} value={String(size)}>
              {size} / page
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </FilterField>
  );
}

const LIQUIDITY_DEBOUNCE_MS = 400;
function liquidityInvalidHint(currency: string): string {
  const [a, b] = liquidityPresets(currency);
  return `Enter a positive ${currency} value (e.g. ${a.label}, ${b.label}, or 1,000,000,000).`;
}
const LIQUIDITY_CAPPED_HINT = 'Maximum is 1e18 (capped at limit).';

export function LiquidityField({
  value,
  onChange,
  currency = 'IDR',
  mixed = false,
}: {
  value: number | null;
  onChange: (value: number | null) => void;
  /** The currency the threshold is typed in (#148): the selected exchange's, else IDR. */
  currency?: string;
  /** No single exchange selected: the API applies the number in each listing's own currency. */
  mixed?: boolean;
}) {
  const presets = liquidityPresets(currency);
  const invalidHint = liquidityInvalidHint(currency);
  const [raw, setRaw] = useState(value === null ? '' : String(value));
  const [lastSyncedValue, setLastSyncedValue] = useState<number | null>(value);
  const [hint, setHint] = useState<string | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  if (value !== lastSyncedValue) {
    setLastSyncedValue(value);
    setRaw(value === null ? '' : String(value));
    setHint(null);
  }

  const clearTimer = useCallback(() => {
    if (timerRef.current !== null) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  useEffect(() => clearTimer, [clearTimer]);

  const commit = useCallback(
    (input: string, mode: 'debounce' | 'explicit') => {
      clearTimer();
      const result = parseLiquidityInput(input);

      if (result.status === 'empty') {
        setHint(null);
        if (lastSyncedValue !== null) {
          setLastSyncedValue(null);
          onChange(null);
        }
        return;
      }

      if (result.status === 'partial') {
        if (mode === 'explicit') {
          setHint(invalidHint);
        } else {
          setHint(null);
        }
        return;
      }

      if (result.status === 'invalid') {
        setHint(invalidHint);
        return;
      }

      if (result.status === 'capped') {
        setHint(LIQUIDITY_CAPPED_HINT);
        if (lastSyncedValue !== result.value) {
          setLastSyncedValue(result.value);
          onChange(result.value);
        }
        return;
      }

      setHint(null);
      if (result.value !== lastSyncedValue) {
        setLastSyncedValue(result.value);
        onChange(result.value);
      }
    },
    [clearTimer, invalidHint, lastSyncedValue, onChange],
  );

  const handleChange = (nextRaw: string) => {
    setRaw(nextRaw);
    clearTimer();

    const result = parseLiquidityInput(nextRaw);
    if (result.status === 'capped') {
      setHint(LIQUIDITY_CAPPED_HINT);
    } else if (result.status !== 'invalid') {
      setHint(null);
    }

    timerRef.current = setTimeout(() => {
      timerRef.current = null;
      commit(nextRaw, 'debounce');
    }, LIQUIDITY_DEBOUNCE_MS);
  };

  const handlePresetClick = (preset: LiquidityPreset) => {
    clearTimer();
    setHint(null);
    if (lastSyncedValue === preset.value) {
      setRaw('');
      setLastSyncedValue(null);
      onChange(null);
      return;
    }
    setRaw(preset.label);
    setLastSyncedValue(preset.value);
    onChange(preset.value);
  };

  return (
    <FilterField label="Min traded value (20d)" htmlFor="minTradedValue">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-[14rem] flex-1 sm:max-w-xs">
          <span
            aria-hidden="true"
            className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-xs font-medium text-muted-foreground"
          >
            {currency}
          </span>
          <Input
            id="minTradedValue"
            type="text"
            inputMode="text"
            placeholder={`Any (e.g. ${presets[0].label}, ${presets[1].label})`}
            value={raw}
            aria-invalid={hint !== null ? true : undefined}
            aria-describedby={hint !== null ? 'minTradedValue-hint' : 'minTradedValue-unit'}
            onChange={(e) => handleChange(e.target.value)}
            onBlur={() => commit(raw, 'explicit')}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                commit(raw, 'explicit');
              }
            }}
            className="pl-11 tabular-nums"
          />
        </div>
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Min traded value presets">
          {presets.map((preset) => {
            const active = value === preset.value;
            return (
              <Button
                key={preset.label}
                type="button"
                variant={active ? 'secondary' : 'outline'}
                size="sm"
                aria-pressed={active}
                className="h-9 px-2.5 text-xs tabular-nums"
                onClick={() => handlePresetClick(preset)}
              >
                {preset.label}
              </Button>
            );
          })}
        </div>
      </div>
      {hint !== null ? (
        <p id="minTradedValue-hint" role="alert" className="text-xs text-destructive">
          {hint}
        </p>
      ) : (
        <p id="minTradedValue-unit" className="text-xs text-muted-foreground">
          {mixed
            ? `20-day median daily traded value, applied in each listing's own currency (IDR on IDX). Accepts ${presets[0].label}, ${presets[1].label}, or 1,000,000,000.`
            : `20-day median daily traded value in ${currency}. Accepts ${presets[0].label}, ${presets[1].label}, or 1,000,000,000.`}
        </p>
      )}
    </FilterField>
  );
}

export function ApplyButtons({
  onReset,
  onApply,
  isRefreshing,
}: {
  onReset: () => void;
  onApply: () => void;
  isRefreshing: boolean;
}) {
  return (
    <div className="flex gap-2 sm:col-span-2 sm:justify-end lg:col-span-1 lg:self-end">
      <Button variant="outline" onClick={onReset}>
        <RotateCcw data-icon="inline-start" />
        Reset
      </Button>
      <Button onClick={onApply} disabled={isRefreshing}>
        {isRefreshing ? 'Applying...' : 'Apply'}
      </Button>
    </div>
  );
}

export function ScreenerPagination({
  activeFilteredCount,
  visibleStart,
  visibleEnd,
  page,
  totalPages,
  onPageChange,
  noun = 'signals',
}: {
  /** What the rows are, for the "Showing 1 to 10 of 42 signals" line. */
  noun?: string;
  activeFilteredCount: number;
  visibleStart: number;
  visibleEnd: number;
  page: number;
  totalPages: number;
  onPageChange: (page: number) => void;
}) {
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <p className="text-sm text-muted-foreground tabular-nums" aria-live="polite">
        {activeFilteredCount === 0
          ? `0 ${noun} shown`
          : `Showing ${visibleStart} to ${visibleEnd} of ${activeFilteredCount} ${noun}`}
      </p>
      {totalPages > 1 ? (
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => onPageChange(Math.max(0, page - 1))} disabled={page === 0}>
            <ChevronLeft data-icon="inline-start" />
            Previous
          </Button>
          <Button
            variant="outline"
            onClick={() => onPageChange(Math.min(totalPages - 1, page + 1))}
            disabled={page >= totalPages - 1}
          >
            Next
            <ChevronRight data-icon="inline-end" />
          </Button>
        </div>
      ) : null}
    </div>
  );
}
