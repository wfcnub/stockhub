'use client';

import Link from 'next/link';
import { EdgeStatusBadge } from '@/components/common/EdgeStatusBadge';
import { HOME_INDEX_SCOPE } from '@/lib/signalAudit';
import { Badge } from '@/components/ui/badge';
import { Card } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import {
  CONFLUENCE_COMPONENTS,
  ZERO_FRESHNESS_NOTE,
  describeMissing,
  describeSignalTiming,
  hasZeroFreshnessOnly,
  strategyLabel,
} from '@/lib/confluence';
import { formatDecimal, formatInteger, formatRupiahCompact } from '@/lib/format';
import { tickerHref } from '@/lib/symbols';
import { cn } from '@/lib/utils';
import type { ConfluenceComponents, ConfluenceItem } from '@/types';

function Bar({ value, className }: { value: number; className?: string }) {
  const pct = Math.max(0, Math.min(1, value)) * 100;
  return (
    <div className={cn('h-1.5 w-full overflow-hidden rounded-full bg-muted', className)} aria-hidden="true">
      <div className="h-full rounded-full bg-foreground/70" style={{ width: `${pct}%` }} />
    </div>
  );
}

function ComponentBars({ components }: { components: ConfluenceComponents }) {
  return (
    <dl className="grid min-w-52 gap-1">
      {CONFLUENCE_COMPONENTS.map(({ key, label, description }) => (
        <div key={key} className="grid grid-cols-[5.5rem_1fr_2.5rem] items-center gap-2 text-xs">
          <dt className="text-muted-foreground" title={description}>
            {label}
          </dt>
          <Bar value={components[key]} />
          <dd className="text-right tabular-nums">{formatInteger(Math.round(components[key] * 100))}%</dd>
        </div>
      ))}
    </dl>
  );
}

function SignalList({ item, direction }: { item: ConfluenceItem; direction: string }) {
  if (item.signals.length === 0) {
    return <span className="text-xs text-muted-foreground">No live signals</span>;
  }
  return (
    <ul className="grid gap-1.5" aria-label={`Live signals for ${item.symbol}`}>
      {item.signals.map((signal) => (
        <li key={signal.event_id} className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
          <span className="font-medium">
            {signal.detector_id} · {strategyLabel(signal.strategy_id)}
          </span>
          {signal.direction !== direction ? (
            <Badge variant="outline" className="text-[10px]">
              opposite, {signal.direction}
            </Badge>
          ) : null}
          <EdgeStatusBadge status={signal.edge_status} scope={HOME_INDEX_SCOPE} />
          <span className="text-muted-foreground">{describeSignalTiming(signal)}</span>
        </li>
      ))}
    </ul>
  );
}

function RowNotes({ item }: { item: ConfluenceItem }) {
  const missing = describeMissing(item.missing);
  if (!item.low_sample && missing.length === 0) return null;
  return (
    <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
      {item.low_sample ? (
        <span data-testid="confluence-low-sample">
          <strong className="font-semibold text-amber-700 dark:text-amber-300">Low sample:</strong> too few past signals
          like these to trust their stats.
        </span>
      ) : null}
      {missing.length > 0 ? (
        <span data-testid="confluence-missing">
          <strong className="font-semibold text-foreground">Missing:</strong> {missing.join(', ')}
        </span>
      ) : null}
    </div>
  );
}

export interface ConfluenceTableProps {
  items: ConfluenceItem[];
  /** Direction the page ranks; signals in the other direction are marked as opposite. */
  direction: string;
  /** Zero-based rank of the first row on this page. */
  rankOffset: number;
  isLoading: boolean;
}

export function ConfluenceTable({ items, direction, rankOffset, isLoading }: ConfluenceTableProps) {
  return (
    <Card className="gap-0 py-0">
      <Table aria-label="Confluence ranking">
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            <TableHead className="w-12 pl-5">Rank</TableHead>
            <TableHead>Ticker</TableHead>
            <TableHead className="text-right">Score</TableHead>
            <TableHead>Score parts</TableHead>
            <TableHead className="text-right">20-day median traded value</TableHead>
            <TableHead className="pr-5">Live signals</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {isLoading && items.length === 0 ? (
            Array.from({ length: 4 }, (_, i) => (
              <TableRow key={i}>
                {Array.from({ length: 6 }, (_, j) => (
                  <TableCell key={j} className={j === 0 ? 'pl-5' : j === 5 ? 'pr-5' : undefined}>
                    <Skeleton className="h-4 w-full" />
                  </TableCell>
                ))}
              </TableRow>
            ))
          ) : items.length === 0 ? (
            <TableRow className="hover:bg-transparent">
              <TableCell colSpan={6} className="py-10 text-center text-sm text-muted-foreground">
                No ticker has a live signal in this direction with these filters.
              </TableCell>
            </TableRow>
          ) : (
            items.map((item, i) => (
              <TableRow key={item.symbol} data-testid="confluence-row" className="align-top">
                <TableCell className="pl-5 tabular-nums text-muted-foreground">{rankOffset + i + 1}</TableCell>
                <TableCell>
                  <Link
                    href={tickerHref(item.symbol)}
                    className="font-mono font-semibold hover:underline focus-visible:underline"
                  >
                    {item.symbol}
                  </Link>
                  <div className="text-xs text-muted-foreground">
                    {[item.sector, item.index_code].filter(Boolean).join(' · ')}
                  </div>
                </TableCell>
                <TableCell className="text-right whitespace-normal">
                  {item.score === null ? (
                    <>
                      <div
                        data-testid="confluence-score"
                        className="text-base font-semibold tabular-nums text-muted-foreground"
                      >
                        —
                      </div>
                      {item.score_reason ? (
                        <div data-testid="confluence-score-reason" className="text-xs text-muted-foreground">
                          {item.score_reason}
                        </div>
                      ) : null}
                    </>
                  ) : (
                    <>
                      <div data-testid="confluence-score" className="text-base font-semibold tabular-nums">
                        {formatDecimal(item.score, 1)}
                      </div>
                      <Bar value={item.score / 100} className="ml-auto w-16" />
                    </>
                  )}
                </TableCell>
                <TableCell className="whitespace-normal">
                  <ComponentBars components={item.components} />
                  {hasZeroFreshnessOnly(item, direction) ? (
                    <p
                      data-testid="confluence-freshness-note"
                      className="mt-1.5 max-w-64 text-[11px] leading-snug text-muted-foreground"
                    >
                      {ZERO_FRESHNESS_NOTE}
                    </p>
                  ) : null}
                </TableCell>
                <TableCell className="text-right tabular-nums">
                  {item.median_traded_value_20d === null ? '-' : formatRupiahCompact(item.median_traded_value_20d)}
                </TableCell>
                <TableCell className="pr-5 whitespace-normal">
                  <SignalList item={item} direction={direction} />
                  <RowNotes item={item} />
                </TableCell>
              </TableRow>
            ))
          )}
        </TableBody>
      </Table>
    </Card>
  );
}
