'use client';

import type { KeyMetrics as KeyMetricsType } from '@/types';
import { Badge } from '@/components/ui/badge';
import { Card } from '@/components/ui/card';
import { DEFAULT_CURRENCY, formatDate, formatMoneyCompact, formatNumber, formatPercent } from '@/lib/format';
import { HOME_EXCHANGE } from '@/lib/symbols';

interface KeyMetricsProps {
  symbol: string;
  name: string | null;
  sector: string | null;
  metrics: KeyMetricsType | null;
  /** Listing exchange and quote currency (#147); a missing value means IDX and rupiah. */
  exchange?: string | null;
  currency?: string | null;
}

export function KeyMetrics({ symbol, name, sector, metrics, exchange, currency }: KeyMetricsProps) {
  const quoteCurrency = (currency || DEFAULT_CURRENCY).toUpperCase();
  const listing = (exchange || HOME_EXCHANGE).toUpperCase();
  const metricsData = [
    { label: `Market cap (${quoteCurrency})`, value: formatMoneyCompact(metrics?.market_cap, quoteCurrency) },
    { label: 'P/E ratio', value: formatNumber(metrics?.pe_ratio) },
    { label: 'PBV', value: formatNumber(metrics?.pbv) },
    { label: 'Dividend yield', value: formatPercent(metrics?.dividend_yield) },
    { label: 'EPS', value: formatNumber(metrics?.eps) },
    { label: 'ROE', value: formatPercent(metrics?.roe) },
  ];

  return (
    <Card className="gap-6 px-6 py-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-3">
            <h2 className="font-mono text-3xl font-bold tracking-tight md:text-4xl">{symbol}</h2>
            <Badge variant="outline" title={`Listed on ${listing}, quoted in ${quoteCurrency}`}>
              {listing} · {quoteCurrency}
            </Badge>
            {sector ? <Badge variant="secondary">{sector}</Badge> : null}
          </div>
          <p className="mt-1 truncate text-base text-muted-foreground md:text-lg">{name}</p>
        </div>
        {metrics?.observation_date ? (
          <p className="text-xs text-subtle-foreground">Data as of {formatDate(metrics.observation_date)}</p>
        ) : null}
      </div>

      <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border bg-border sm:grid-cols-3 lg:grid-cols-6">
        {metricsData.map((metric) => (
          <div key={metric.label} className="bg-card px-4 py-3">
            <dt className="text-xs font-medium text-muted-foreground">{metric.label}</dt>
            <dd className="mt-1 text-lg font-bold tabular-nums">{metric.value}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}
