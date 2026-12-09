'use client';

import Link from 'next/link';
import { ChevronLeft, ChevronRight, RotateCcw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';
import { ITEMS_PER_PAGE_OPTIONS, LOOKBACK_DAYS_OPTIONS, parseMinTradedValue } from '@/lib/screenerLogic';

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
    <div className="flex items-center gap-3">
      <Switch id={id} checked={checked} onCheckedChange={onCheckedChange} />
      <Label htmlFor={id} className="text-sm font-medium">
        {label}
      </Label>
    </div>
  );
}

export function SymbolCell({ symbol, name, href }: { symbol: string; name: string | null; href: string }) {
  return (
    <div className="min-w-0">
      <Link
        href={href}
        className="font-mono font-semibold hover:underline focus-visible:underline focus-visible:outline-none"
      >
        {symbol}
      </Link>
      <p className="max-w-[14rem] truncate text-xs text-muted-foreground">{name}</p>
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

export function LiquidityField({
  value,
  onChange,
}: {
  value: number | null;
  onChange: (value: number | null) => void;
}) {
  return (
    <FilterField label="Min traded value (20d)" htmlFor="minTradedValue">
      <Input
        id="minTradedValue"
        type="number"
        inputMode="decimal"
        min={0}
        step="any"
        placeholder="Any"
        value={value ?? ''}
        onChange={(e) => onChange(parseMinTradedValue(e.target.value))}
        className="tabular-nums"
      />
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
}: {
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
          ? '0 signals shown'
          : `Showing ${visibleStart} to ${visibleEnd} of ${activeFilteredCount} signals`}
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
