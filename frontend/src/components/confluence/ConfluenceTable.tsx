'use client';

import Link from 'next/link';
import { EdgeStatusBadge } from '@/components/common/EdgeStatusBadge';
import { HOME_INDEX_SCOPE } from '@/lib/signalAudit';
import { Badge } from '@/components/ui/badge';
import { Card } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import {
  ZERO_FRESHNESS_NOTE,
  describeMissing,
  describeSignalTiming,
  groupByMarketWideMove,
  hasZeroFreshnessOnly,
  isNoProvenSignalRow,
  marketWideCount,
  marketWideNote,
  strategyLabel,
  type MarketWideGroup,
  type RankedConfluenceItem,
} from '@/lib/confluence';
import { formatDate, formatInteger, formatRupiahCompact } from '@/lib/format';
import { tickerHref } from '@/lib/symbols';
import { cn } from '@/lib/utils';
import type { ConfluenceItem } from '@/types';

function Bar({ value, className }: { value: number; className?: string }) {
  const pct = Math.max(0, Math.min(1, value)) * 100;
  return (
    <div className={cn('h-1.5 w-full overflow-hidden rounded-full bg-muted', className)} aria-hidden="true">
      <div className="h-full rounded-full bg-foreground/70" style={{ width: `${pct}%` }} />
    </div>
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
          <EdgeStatusBadge
            rating={signal}
            direction={signal.direction}
            status={signal.edge_status}
            scope={HOME_INDEX_SCOPE}
          />
          <span className="text-muted-foreground">{describeSignalTiming(signal)}</span>
          {signal.market_wide ? (
            <Badge variant="outline" data-testid="confluence-market-wide" className="whitespace-normal text-[10px]">
              {marketWideNote(signal.same_day_count, item.rating_market)}
            </Badge>
          ) : null}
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

const COLUMNS = 6;

/** One ticker; `rank` is its place in the server's order, also when rows are grouped. */
function ConfluenceRow({ item, rank, direction }: RankedConfluenceItem & { direction: string }) {
  return (
    <TableRow data-testid="confluence-row" className="align-top">
      <TableCell className="pl-5 tabular-nums text-muted-foreground">{rank}</TableCell>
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
        {item.rating_market_label ? (
          <div className="text-[11px] text-muted-foreground">Rated on {item.rating_market_label}</div>
        ) : null}
      </TableCell>
      <TableCell className="text-right whitespace-normal">
        <div
          data-testid="confluence-agreement"
          className={cn('text-base font-semibold tabular-nums', isNoProvenSignalRow(item) && 'text-muted-foreground')}
        >
          {formatInteger(item.agreement_count)}
        </div>
        {isNoProvenSignalRow(item) ? (
          <div data-testid="confluence-no-proven-signal" className="text-xs text-muted-foreground">
            {item.score_reason}
          </div>
        ) : null}
      </TableCell>
      <TableCell className="whitespace-normal">
        <div className="flex min-w-28 items-center gap-2">
          <Bar value={item.components.freshness} className="w-16 shrink-0" />
          <span data-testid="confluence-freshness" className="text-xs font-medium tabular-nums">
            {formatInteger(Math.round(item.components.freshness * 100))}%
          </span>
        </div>
        {hasZeroFreshnessOnly(item, direction) ? (
          <p
            data-testid="confluence-freshness-note"
            className="mt-1.5 max-w-56 text-[11px] leading-snug text-muted-foreground"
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
  );
}

function describeMove({ move, ratingMarket, marketLabel, rows }: MarketWideGroup): string {
  const where = marketLabel ? `${marketLabel} · ` : '';
  return `Market-wide move: ${where}${move.detector_id}, ${move.direction}, signal date ${formatDate(move.signal_date)} · ${marketWideCount(move.same_day_count, ratingMarket)} in the market, ${formatInteger(rows.length)} listed here`;
}

function GroupHeading({ testId, children }: { testId: string; children: string }) {
  return (
    <TableRow className="bg-muted/40 hover:bg-muted/40">
      <th scope="rowgroup" colSpan={COLUMNS} data-testid={testId} className="px-5 py-2 text-left text-xs font-semibold">
        {/* Stays in view when a narrow screen scrolls the table sideways. */}
        <span className="sticky left-5 block w-fit max-w-[70vw] whitespace-normal">{children}</span>
      </th>
    </TableRow>
  );
}

export interface ConfluenceTableProps {
  items: ConfluenceItem[];
  /** Direction the page ranks; signals in the other direction are marked as opposite. */
  direction: string;
  /** Zero-based rank of the first row on this page. */
  rankOffset: number;
  isLoading: boolean;
  /** Group this page's rows by market-wide move (#354). */
  groupMarketWide?: boolean;
}

export function ConfluenceTable({
  items,
  direction,
  rankOffset,
  isLoading,
  groupMarketWide = false,
}: ConfluenceTableProps) {
  const grouped = groupMarketWide ? groupByMarketWideMove(items, rankOffset) : null;
  return (
    <Card className="gap-0 py-0">
      <Table aria-label="Confluence ranking">
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            <TableHead className="w-12 pl-5">Rank</TableHead>
            <TableHead>Ticker</TableHead>
            <TableHead className="text-right">Agreement</TableHead>
            <TableHead>Freshness</TableHead>
            <TableHead className="text-right">20-day median traded value</TableHead>
            <TableHead className="pr-5">Live signals</TableHead>
          </TableRow>
        </TableHeader>
        {isLoading && items.length === 0 ? (
          <TableBody>
            {Array.from({ length: 4 }, (_, i) => (
              <TableRow key={i}>
                {Array.from({ length: COLUMNS }, (_, j) => (
                  <TableCell key={j} className={j === 0 ? 'pl-5' : j === COLUMNS - 1 ? 'pr-5' : undefined}>
                    <Skeleton className="h-4 w-full" />
                  </TableCell>
                ))}
              </TableRow>
            ))}
          </TableBody>
        ) : items.length === 0 ? (
          <TableBody>
            <TableRow className="hover:bg-transparent">
              <TableCell colSpan={COLUMNS} className="py-10 text-center text-sm text-muted-foreground">
                No ticker has a live signal in this direction with these filters.
              </TableCell>
            </TableRow>
          </TableBody>
        ) : grouped && grouped.groups.length > 0 ? (
          <>
            {grouped.groups.map((group) => (
              <TableBody key={group.key} className="border-b">
                <GroupHeading testId="confluence-move-group">{describeMove(group)}</GroupHeading>
                {group.rows.map((row) => (
                  <ConfluenceRow key={row.item.symbol} {...row} direction={direction} />
                ))}
              </TableBody>
            ))}
            {grouped.others.length > 0 ? (
              <TableBody>
                <GroupHeading testId="confluence-other-rows">Not part of a market-wide move</GroupHeading>
                {grouped.others.map((row) => (
                  <ConfluenceRow key={row.item.symbol} {...row} direction={direction} />
                ))}
              </TableBody>
            ) : null}
          </>
        ) : (
          <TableBody>
            {items.map((item, i) => (
              <ConfluenceRow key={item.symbol} item={item} rank={rankOffset + i + 1} direction={direction} />
            ))}
          </TableBody>
        )}
      </Table>
    </Card>
  );
}
