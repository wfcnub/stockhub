'use client';

import Link from 'next/link';
import { LogOut, Pencil, Trash2 } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { formatDate, formatInteger, formatNumber, formatPrice } from '@/lib/format';
import { describeSignalAgreement, toneOf, type Tone } from '@/lib/journal';
import { cn } from '@/lib/utils';
import type { JournalTrade } from '@/types';
import { formatR, formatSigned, formatSignedPercent } from './JournalTradeDialog';

const TONE_CLASS: Record<Tone, string> = {
  positive: 'text-positive',
  negative: 'text-negative',
  neutral: 'text-muted-foreground',
};

const BADGE_TONE: Record<Tone, string> = {
  positive: 'border-positive/40 text-positive',
  negative: 'border-negative/40 text-negative',
  neutral: 'text-muted-foreground',
};

export interface JournalTradeTableProps {
  trades: readonly JournalTrade[];
  writesEnabled: boolean;
  onEdit: (trade: JournalTrade) => void;
  onClose: (trade: JournalTrade) => void;
  onDelete: (trade: JournalTrade) => void;
}

function signalHref(trade: JournalTrade): string | null {
  if (!trade.signal) return null;
  const params = new URLSearchParams({
    hist: trade.signal.detector_id,
    horizon: String(trade.signal.horizon),
    sig: String(trade.signal.event_id),
  });
  return `/tickers/${encodeURIComponent(trade.symbol)}?${params.toString()}`;
}

export function JournalTradeTable({ trades, writesEnabled, onEdit, onClose, onDelete }: JournalTradeTableProps) {
  return (
    <div className="overflow-x-auto rounded-xl border">
      <Table className="tabular-nums" data-testid="journal-table">
        <TableHeader>
          <TableRow>
            <TableHead className="px-3">Ticker</TableHead>
            <TableHead className="px-3">Entry</TableHead>
            <TableHead className="px-3">Exit</TableHead>
            <TableHead className="px-3 text-right">Net P&amp;L</TableHead>
            <TableHead className="px-3 text-right">R</TableHead>
            <TableHead className="px-3 text-right">Days</TableHead>
            <TableHead className="px-3">Signal</TableHead>
            {writesEnabled ? (
              <TableHead className="px-3 text-right">
                <span className="sr-only">Actions</span>
              </TableHead>
            ) : null}
          </TableRow>
        </TableHeader>
        <TableBody>
          {trades.map((trade) => {
            const agreement = describeSignalAgreement(trade.signal, trade.status);
            const href = signalHref(trade);
            const label = `${trade.symbol} ${trade.side} from ${formatDate(trade.entry_date)}`;
            return (
              <TableRow key={trade.id} data-testid="journal-row">
                <TableCell className="px-3 align-top">
                  <Link
                    href={`/tickers/${encodeURIComponent(trade.symbol)}`}
                    className="font-mono font-semibold hover:underline focus-visible:underline focus-visible:outline-none"
                  >
                    {trade.symbol}
                  </Link>
                  <div className="mt-0.5 flex items-center gap-1">
                    <Badge variant="outline" className="h-5 px-1.5 text-[10px] capitalize">
                      {trade.side}
                    </Badge>
                    {trade.thesis ? (
                      <span className="max-w-[8rem] truncate text-xs text-muted-foreground" title={trade.thesis}>
                        {trade.thesis}
                      </span>
                    ) : null}
                  </div>
                </TableCell>
                <TableCell className="px-3 align-top">
                  <div>{formatDate(trade.entry_date)}</div>
                  <div className="text-xs text-muted-foreground">
                    {formatPrice(trade.entry_price)} × {formatNumber(trade.quantity, 4)}
                  </div>
                </TableCell>
                <TableCell className="px-3 align-top">
                  {trade.status === 'closed' ? (
                    <>
                      <div>{formatDate(trade.exit_date)}</div>
                      <div className="text-xs text-muted-foreground">{formatPrice(trade.exit_price)}</div>
                    </>
                  ) : (
                    <Badge variant="secondary" className="text-[11px]">
                      Open
                    </Badge>
                  )}
                </TableCell>
                <TableCell className="px-3 text-right align-top">
                  {trade.net_pnl !== null ? (
                    <>
                      <div className={cn('font-semibold', TONE_CLASS[toneOf(trade.net_pnl)])}>
                        {formatSigned(trade.net_pnl)}
                      </div>
                      <div className="text-xs text-muted-foreground">
                        {trade.net_return_pct !== null ? formatSignedPercent(trade.net_return_pct) : '—'}
                      </div>
                    </>
                  ) : (
                    <span className="text-muted-foreground">—</span>
                  )}
                </TableCell>
                <TableCell className="px-3 text-right align-top">
                  {trade.r_multiple !== null ? (
                    <span className={cn('font-semibold', TONE_CLASS[toneOf(trade.r_multiple)])}>
                      {formatR(trade.r_multiple)}
                    </span>
                  ) : (
                    <span
                      className="text-muted-foreground"
                      title={trade.status === 'open' ? 'Open trade' : 'No stop on the losing side of entry'}
                    >
                      —
                    </span>
                  )}
                </TableCell>
                <TableCell className="px-3 text-right align-top">
                  {trade.holding_days === null ? (
                    <span className="text-muted-foreground">—</span>
                  ) : (
                    formatInteger(trade.holding_days)
                  )}
                </TableCell>
                <TableCell className="px-3 align-top">
                  {trade.signal && agreement ? (
                    <div className="space-y-0.5">
                      <Badge
                        variant="outline"
                        className={cn('text-[11px]', BADGE_TONE[agreement.tone])}
                        title={agreement.detail}
                      >
                        {agreement.label}
                      </Badge>
                      <div className="text-xs">
                        {href ? (
                          <Link
                            href={href}
                            className="block leading-tight text-muted-foreground hover:text-foreground hover:underline"
                          >
                            {trade.signal.detector_id}{' '}
                            <span className="block">{formatDate(trade.signal.signal_date)}</span>
                          </Link>
                        ) : null}
                      </div>
                    </div>
                  ) : trade.signal_event_id !== null ? (
                    <span className="text-xs text-muted-foreground" title="The linked signal event was deleted.">
                      Signal removed
                    </span>
                  ) : (
                    <span className="text-muted-foreground">—</span>
                  )}
                </TableCell>
                {writesEnabled ? (
                  <TableCell className="px-3 text-right align-top">
                    <div className="flex justify-end gap-1">
                      {trade.status === 'open' ? (
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          className="h-7 gap-1 px-2 text-xs"
                          onClick={() => onClose(trade)}
                          aria-label={`Close ${label}`}
                        >
                          <LogOut className="size-3.5" aria-hidden="true" />
                          Close
                        </Button>
                      ) : null}
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon-sm"
                        onClick={() => onEdit(trade)}
                        aria-label={`Edit ${label}`}
                      >
                        <Pencil className="size-3.5" />
                      </Button>
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon-sm"
                        onClick={() => onDelete(trade)}
                        aria-label={`Delete ${label}`}
                      >
                        <Trash2 className="size-3.5" />
                      </Button>
                    </div>
                  </TableCell>
                ) : null}
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}
