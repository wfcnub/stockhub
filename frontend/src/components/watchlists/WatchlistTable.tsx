'use client';

import Link from 'next/link';
import { X } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { formatDate, formatPercent, formatPrice, formatRupiahCompact } from '@/lib/format';
import { activeSignalLabel, detectorLabel, trackRecordLabel } from '@/lib/watchlists';
import type { WatchlistItemRow } from '@/types';

export interface WatchlistTableProps {
  items: readonly WatchlistItemRow[];
  canEdit: boolean;
  /** The symbol being removed, to disable its button while the request runs. */
  removingSymbol: string | null;
  onRemove: (symbol: string) => void;
}

/** Colour by the value as shown (one decimal), so "0,0%" stays neutral. */
function returnTone(value: number): string {
  const shown = Math.round(value * 10);
  return shown > 0 ? 'text-positive' : shown < 0 ? 'text-negative' : 'text-muted-foreground';
}

function ChangeCell({ value }: { value: number | null }) {
  if (value === null) return <span className="text-muted-foreground">-</span>;
  const tone = value > 0 ? 'text-positive' : value < 0 ? 'text-negative' : 'text-muted-foreground';
  return (
    <span className={`tabular-nums ${tone}`}>
      {value > 0 ? '+' : ''}
      {formatPercent(value)}
    </span>
  );
}

function ActiveSignals({ row }: { row: WatchlistItemRow }) {
  if (row.active_signals.length === 0) return <span className="text-muted-foreground">None open</span>;
  return (
    <ul className="flex flex-wrap gap-1">
      {row.active_signals.map((signal) => (
        <li key={signal.event_id}>
          <Link
            href={`/tickers/${encodeURIComponent(row.symbol)}?hist=${encodeURIComponent(signal.detector_id)}&sig=hist-${signal.event_id}`}
            className="rounded-full outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <Badge
              variant="secondary"
              className="gap-1.5 font-normal capitalize hover:bg-secondary/70"
              data-direction={signal.direction}
            >
              <span
                aria-hidden="true"
                className={`size-1.5 rounded-full ${signal.direction === 'bearish' ? 'bg-negative' : 'bg-positive'}`}
              />
              {activeSignalLabel(signal)}
              <span className="text-muted-foreground normal-case">{formatDate(signal.signal_date)}</span>
            </Badge>
          </Link>
        </li>
      ))}
    </ul>
  );
}

function TrackRecord({ row }: { row: WatchlistItemRow }) {
  if (row.track_record.length === 0) return <span className="text-muted-foreground">No resolved signals</span>;
  return (
    <ul className="space-y-0.5 text-xs">
      {row.track_record.map((record) => (
        <li key={record.detector_id} className="flex flex-wrap items-baseline gap-x-1.5 tabular-nums">
          <span className="font-medium">{detectorLabel(record.detector_id)}</span>
          <span>{trackRecordLabel(record)}</span>
          {record.avg_net_return_pct !== null ? (
            <span className={returnTone(record.avg_net_return_pct)}>
              avg {Math.round(record.avg_net_return_pct * 10) > 0 ? '+' : ''}
              {formatPercent(record.avg_net_return_pct, 1)}
            </span>
          ) : null}
          {record.low_sample ? (
            <Tooltip>
              <TooltipTrigger asChild>
                <button type="button" className="cursor-help text-muted-foreground underline decoration-dotted">
                  low sample
                </button>
              </TooltipTrigger>
              <TooltipContent className="max-w-60">
                Fewer than 30 resolved signals for this ticker at +{record.horizon} bars. Read it as anecdotal, not as
                an edge.
              </TooltipContent>
            </Tooltip>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

/** Watchlist rows: price, change, liquidity, open signals and this ticker's own track record. */
export function WatchlistTable({ items, canEdit, removingSymbol, onRemove }: WatchlistTableProps) {
  return (
    <Table data-testid="watchlist-table">
      <TableHeader>
        <TableRow className="hover:bg-transparent">
          <TableHead className="pl-5">Ticker</TableHead>
          <TableHead className="text-right">Last</TableHead>
          <TableHead className="text-right">Change</TableHead>
          <TableHead className="hidden text-right md:table-cell">Liquidity (20d)</TableHead>
          <TableHead>Open signals</TableHead>
          <TableHead className="hidden lg:table-cell">Track record (+20d)</TableHead>
          {canEdit ? (
            <TableHead className="w-12 pr-5">
              <span className="sr-only">Remove</span>
            </TableHead>
          ) : null}
        </TableRow>
      </TableHeader>
      <TableBody>
        {items.map((row) => (
          <TableRow key={row.symbol} className="align-top" data-symbol={row.symbol}>
            <TableCell className="pl-5">
              <Link
                href={`/tickers/${encodeURIComponent(row.symbol)}`}
                className="font-mono font-semibold hover:underline focus-visible:underline focus-visible:outline-none"
              >
                {row.symbol}
              </Link>
              <p className="max-w-[14rem] truncate text-xs text-muted-foreground">{row.name ?? row.sector ?? ''}</p>
            </TableCell>
            <TableCell className="text-right tabular-nums">
              {formatPrice(row.last_close)}
              <p className="text-xs text-muted-foreground">{row.last_date ? formatDate(row.last_date) : 'No prices'}</p>
            </TableCell>
            <TableCell className="text-right">
              <ChangeCell value={row.change_pct} />
            </TableCell>
            <TableCell className="hidden text-right tabular-nums md:table-cell">
              {formatRupiahCompact(row.avg_traded_value_20d)}
            </TableCell>
            <TableCell>
              <ActiveSignals row={row} />
            </TableCell>
            <TableCell className="hidden lg:table-cell">
              <TrackRecord row={row} />
            </TableCell>
            {canEdit ? (
              <TableCell className="pr-5 text-right">
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  aria-label={`Remove ${row.symbol}`}
                  disabled={removingSymbol === row.symbol}
                  onClick={() => onRemove(row.symbol)}
                >
                  <X aria-hidden="true" />
                </Button>
              </TableCell>
            ) : null}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
