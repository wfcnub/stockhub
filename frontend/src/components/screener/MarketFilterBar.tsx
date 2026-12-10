'use client';

import { Button } from '@/components/ui/button';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { ASSET_CLASS_OPTIONS, EXCHANGE_OPTIONS, hasMarketFilter } from '@/lib/markets';
import type { MarketFilter } from '@/lib/markets';

const ALL = '__all__';

/**
 * Exchange and asset-class filters (#148) for every screener tab. The server applies them, so the
 * counts, edge gate and pagination all work on the narrowed list.
 */
export function MarketFilterBar({ value, onChange }: { value: MarketFilter; onChange: (next: MarketFilter) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-2" role="group" aria-labelledby="screener-market-label">
      <span id="screener-market-label" className="mr-1 text-sm font-medium text-muted-foreground">
        Market
      </span>
      <Select
        value={value.exchange || ALL}
        onValueChange={(next) => onChange({ ...value, exchange: next === ALL ? '' : next })}
      >
        <SelectTrigger className="w-44" aria-label="Exchange">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={ALL}>All exchanges</SelectItem>
          {EXCHANGE_OPTIONS.map((option) => (
            <SelectItem key={option.value} value={option.value}>
              {option.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Select
        value={value.assetClass || ALL}
        onValueChange={(next) => onChange({ ...value, assetClass: next === ALL ? '' : next })}
      >
        <SelectTrigger className="w-40" aria-label="Asset class">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={ALL}>All asset classes</SelectItem>
          {ASSET_CLASS_OPTIONS.map((option) => (
            <SelectItem key={option.value} value={option.value}>
              {option.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      {hasMarketFilter(value) ? (
        <Button variant="link" size="sm" onClick={() => onChange({ exchange: '', assetClass: '' })}>
          Any market
        </Button>
      ) : null}
    </div>
  );
}
