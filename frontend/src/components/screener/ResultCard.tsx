'use client';

import type { ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ChevronDown } from 'lucide-react';
import { EdgeStatusBadge } from '@/components/common/EdgeStatusBadge';
import { Amount } from '@/components/screener/AmountCurrency';
import { SymbolCell } from '@/components/screener/ScreenerControls';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { formatPrice } from '@/lib/format';
import { latestPriceQuery } from '@/lib/queries';
import { formatSignalAge, formatTimestamp } from '@/lib/screenerLogic';
import { HOME_INDEX_SCOPE, formatSignedPct, resolveTickerEdgeStatus } from '@/lib/signalAudit';
import { tickerRef } from '@/lib/symbols';
import { cn } from '@/lib/utils';
import type { DivergenceScreenerItem, TriangleScreenerItem } from '@/types';

export interface CardField {
  label: string;
  value: ReactNode;
}

function Fields({ fields }: { fields: CardField[] }) {
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-2">
      {fields.map((field) => (
        <div key={field.label} className="min-w-0">
          <dt className="text-xs text-muted-foreground">{field.label}</dt>
          <dd className="break-words tabular-nums">{field.value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** One screener result on a phone (#362): the main figures, and the rest after a tap on "Details". */
export function ResultCard({
  symbol,
  name,
  exchange,
  href,
  price,
  signal,
  fields,
  rating,
  details,
  expanded,
  onToggle,
  children,
}: {
  symbol: string;
  name: string | null;
  exchange?: string | null;
  href: string;
  /** The last close, already formatted. */
  price: ReactNode;
  signal?: ReactNode;
  fields: CardField[];
  rating?: ReactNode;
  details: CardField[];
  expanded: boolean;
  onToggle: () => void;
  /** Shown under the details while expanded. */
  children?: ReactNode;
}) {
  return (
    <Card className="gap-3 px-4 pt-2 pb-1">
      <div className="flex items-start justify-between gap-3">
        <SymbolCell
          symbol={symbol}
          name={name}
          exchange={exchange}
          href={href}
          linkClassName="flex min-h-11 min-w-11 items-center text-base"
        />
        <div className="shrink-0 pt-2.5 text-right">
          <p className="font-semibold tabular-nums">{price}</p>
          <p className="text-xs text-muted-foreground">Last close</p>
        </div>
      </div>
      {signal ? <div className="flex flex-wrap items-center gap-1.5">{signal}</div> : null}
      {rating}
      <Fields fields={fields} />
      {expanded ? (
        <div className="space-y-3 border-t pt-3">
          <Fields fields={details} />
          {children}
        </div>
      ) : null}
      <Button
        type="button"
        variant="ghost"
        className="w-full border-t text-muted-foreground"
        aria-expanded={expanded}
        onClick={onToggle}
      >
        {expanded ? 'Hide details' : 'Details'}
        <span className="sr-only"> for {symbol}</span>
        <ChevronDown data-icon="inline-end" className={cn(expanded && 'rotate-180')} aria-hidden="true" />
      </Button>
    </Card>
  );
}

/** The screener rows carry no price, so each card on screen reads the ticker's last stored close. */
function LastClose({ item }: { item: DivergenceScreenerItem | TriangleScreenerItem }) {
  const latest = useQuery(latestPriceQuery(tickerRef(item)));
  if (latest.data) return <>{formatPrice(latest.data.data.close, item.currency, item.asset_class)}</>;
  return (
    <>
      <span aria-hidden="true">{latest.isPending ? '…' : '—'}</span>
      <span className="sr-only">{latest.isPending ? 'Loading price' : 'Price unavailable'}</span>
    </>
  );
}

/** A divergence or triangle row: symbol, price, signal, age, rating (#351) and average net return. */
export function SignalResultCard({
  item,
  href,
  direction,
  signal,
  details,
  expanded,
  onToggle,
  children,
}: {
  item: DivergenceScreenerItem | TriangleScreenerItem;
  href: string;
  direction: string | null;
  signal: ReactNode;
  details: CardField[];
  expanded: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  // The same figure the desktop row shows: the rating's own average when actionable, else the row expectancy.
  const averageNet = item.actionable && !item.info_only ? item.market_avg_net_return_pct : item.expectancy_pct;
  return (
    <ResultCard
      symbol={item.symbol}
      name={item.name}
      exchange={item.exchange}
      href={href}
      price={<LastClose item={item} />}
      signal={signal}
      rating={
        <div className="flex min-w-0">
          <EdgeStatusBadge
            status={resolveTickerEdgeStatus(item.edge_status)}
            rating={item}
            direction={direction}
            scope={HOME_INDEX_SCOPE}
          />
        </div>
      }
      fields={[
        { label: 'Signal age', value: formatSignalAge(item.signal_timestamp) },
        {
          label: 'Avg net return (+20d)',
          value: typeof averageNet === 'number' ? formatSignedPct(averageNet) : 'Not measured yet',
        },
      ]}
      details={[
        { label: 'Signal date', value: formatTimestamp(item.signal_timestamp) },
        ...details,
        { label: '20d avg value', value: <Amount value={item.avg_traded_value_20d} currency={item.currency} /> },
      ]}
      expanded={expanded}
      onToggle={onToggle}
    >
      {children}
    </ResultCard>
  );
}
