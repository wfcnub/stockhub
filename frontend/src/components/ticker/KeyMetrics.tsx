'use client';

import type { KeyMetrics as KeyMetricsType } from '@/types';
import { Badge } from '@/components/ui/badge';
import { Card } from '@/components/ui/card';

interface KeyMetricsProps {
  symbol: string;
  name: string;
  sector: string | null;
  metrics: KeyMetricsType | null;
}

function formatNumber(value: number | null | undefined, prefix = '', suffix = ''): string {
  if (value === null || value === undefined) return '-';

  // Format large numbers (market cap)
  if (Math.abs(value) >= 1e12) {
    return `${prefix}${(value / 1e12).toFixed(2)}T${suffix}`;
  }
  if (Math.abs(value) >= 1e9) {
    return `${prefix}${(value / 1e9).toFixed(2)}B${suffix}`;
  }
  if (Math.abs(value) >= 1e6) {
    return `${prefix}${(value / 1e6).toFixed(2)}M${suffix}`;
  }

  return `${prefix}${value.toLocaleString('en-US', { maximumFractionDigits: 2 })}${suffix}`;
}

function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined) return '-';
  return `${value.toFixed(2)}%`;
}

export function KeyMetrics({ symbol, name, sector, metrics }: KeyMetricsProps) {
  const metricsData = [
    { label: 'Market cap', value: formatNumber(metrics?.market_cap, '$') },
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
            {sector ? <Badge variant="secondary">{sector}</Badge> : null}
          </div>
          <p className="mt-1 truncate text-base text-muted-foreground md:text-lg">{name}</p>
        </div>
        {metrics?.observation_date ? (
          <p className="text-xs text-subtle-foreground">
            Data as of{' '}
            {new Date(metrics.observation_date).toLocaleDateString('en-US', {
              year: 'numeric',
              month: 'long',
              day: 'numeric',
            })}
          </p>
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
