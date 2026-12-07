'use client';

import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { ArrowRight } from 'lucide-react';
import { statsQuery } from '@/lib/queries';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import { formatInteger } from '@/lib/format';

function formatSyncDate(dateString: string | null | undefined): string {
  if (!dateString) return 'not yet';
  const date = new Date(dateString);
  if (Number.isNaN(date.getTime())) return 'not yet';
  return date.toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short' });
}

/** Dashboard hero: what StockHub covers, from live stats, and the two ways in. */
export function HeroSection() {
  const query = useQuery(statsQuery());
  const stats = query.data ?? null;
  const isLoading = query.isPending;
  const error = query.error ? query.error.message : null;

  return (
    <section
      aria-labelledby="hero-title"
      data-enter
      className="relative overflow-hidden rounded-xl bg-linear-to-b from-secondary to-card px-6 py-10 animate-in fade-in slide-in-from-bottom-2 duration-500 md:px-10 md:py-14"
    >
      <div className="grid items-end gap-10 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="max-w-2xl">
          <p className="text-sm font-semibold text-muted-foreground">IDX market data</p>
          <h2
            id="hero-title"
            className="mt-2 text-4xl leading-[1.05] font-extrabold tracking-tight text-balance md:text-6xl"
          >
            Charts and signal screens for Indonesian stocks
          </h2>

          {isLoading ? (
            <div className="mt-5 space-y-2" aria-hidden="true">
              <Skeleton className="h-5 w-full max-w-lg" />
              <Skeleton className="h-5 w-2/3 max-w-sm" />
            </div>
          ) : error ? (
            <ErrorNotice className="mt-5 max-w-lg" title="Failed to refresh stats" message={error} />
          ) : (
            <p className="mt-5 max-w-xl text-base text-pretty text-muted-foreground md:text-lg">
              Daily prices for{' '}
              <span className="font-semibold text-foreground tabular-nums">
                {stats ? formatInteger(stats.total_tickers) : '—'}
              </span>{' '}
              tickers in{' '}
              <span className="font-semibold text-foreground tabular-nums">{stats?.total_indexes ?? '—'}</span> indexes,
              screened for RSI divergences and triangle patterns.
            </p>
          )}

          <div className="mt-8 flex flex-col gap-3 sm:flex-row">
            <Button asChild size="lg">
              <Link href="/screener">
                Open the screener
                <ArrowRight data-icon="inline-end" />
              </Link>
            </Button>
            <Button asChild size="lg" variant="outline">
              <Link href="/tickers">Browse tickers</Link>
            </Button>
          </div>
        </div>

        <dl className="grid gap-px overflow-hidden rounded-lg border bg-border text-sm">
          <div className="bg-card px-4 py-3">
            <dt className="text-muted-foreground">Last sync</dt>
            <dd className="mt-0.5 font-semibold tabular-nums">
              {isLoading ? (
                <Skeleton className="h-5 w-40" />
              ) : error ? (
                'Failed'
              ) : (
                formatSyncDate(stats?.last_global_sync)
              )}
            </dd>
          </div>
          <div className="bg-card px-4 py-3">
            <dt className="text-muted-foreground">Tracked indexes</dt>
            <dd className="mt-2">
              {isLoading ? (
                <Skeleton className="h-5 w-48" />
              ) : error ? (
                <span className="text-muted-foreground">Unable to load index details</span>
              ) : stats?.indexes && stats.indexes.length > 0 ? (
                <ul className="space-y-1.5">
                  {stats.indexes.map((index) => (
                    <li key={index.code} className="flex items-baseline justify-between gap-3">
                      <span className="truncate font-medium">{index.name}</span>
                      <span className="shrink-0 text-muted-foreground tabular-nums">
                        {formatInteger(index.ticker_count)} tickers
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <span className="text-muted-foreground">None yet</span>
              )}
            </dd>
          </div>
        </dl>
      </div>
    </section>
  );
}
