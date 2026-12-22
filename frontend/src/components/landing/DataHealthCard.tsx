'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { Activity } from 'lucide-react';
import type { DataHealthJob, DataHealthStatus } from '@/types';
import { ApiError } from '@/lib/api';
import { dataHealthQuery, indexesQuery } from '@/lib/queries';
import {
  DATA_HEALTH_STATUS_CLASSES,
  DATA_HEALTH_STATUS_LABEL,
  dataHealthCheckCopy,
  dataHealthJobRows,
  dataHealthSampleKind,
  describeCount,
  hiddenSampleCount,
  sortDataHealthChecks,
  visibleDataHealthChecks,
} from '@/lib/dataHealth';
import { formatDateTimeWib, formatInteger } from '@/lib/format';
import { Badge } from '@/components/ui/badge';
import { Card } from '@/components/ui/card';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import { cn } from '@/lib/utils';

const ALL_INDEXES = '__all__';

function StatusBadge({ status, className }: { status: DataHealthStatus; className?: string }) {
  return (
    <Badge
      variant="outline"
      className={cn('font-semibold', DATA_HEALTH_STATUS_CLASSES[status], className)}
      data-health-status={status}
    >
      {DATA_HEALTH_STATUS_LABEL[status] ?? status}
    </Badge>
  );
}

/** One line per scheduled job (#360), such as "Backup: ok, 22 Dec 2026, 00:41 WIB". */
function JobList({ jobs }: { jobs: readonly DataHealthJob[] }) {
  return (
    <ul className="grid gap-x-8 gap-y-2 text-xs sm:grid-cols-2" aria-label="Scheduled jobs">
      {dataHealthJobRows(jobs).map((row) => (
        <li key={row.key} className="flex flex-wrap items-center gap-x-2 gap-y-0.5" data-testid="data-health-job">
          <span className="font-medium">{row.label}:</span>
          <Badge
            variant="outline"
            className={row.tone === 'neutral' ? undefined : DATA_HEALTH_STATUS_CLASSES[row.tone]}
            data-job-tone={row.tone}
          >
            {row.state}
          </Badge>
          {row.time ? <span className="text-muted-foreground tabular-nums">{row.time}</span> : null}
        </li>
      ))}
    </ul>
  );
}

/**
 * Dashboard admin card for the post-sync data checks (#193): stale prices, missing sessions, zero or
 * empty OHLC and provider history rewrites, and the result of the scheduled jobs (#360). Read-only; the checks run on the backend after each sync.
 */
export function DataHealthCard() {
  const indexesResult = useQuery(indexesQuery(true));
  const [indexChoice, setIndexChoice] = useState(ALL_INDEXES);
  const index = indexChoice === ALL_INDEXES ? null : indexChoice;
  const health = useQuery(dataHealthQuery(index));
  const notDeployed = health.error instanceof ApiError && health.error.status === 404;
  const data = health.data;

  return (
    <Card role="region" className="gap-5 px-6 py-6" aria-labelledby="data-health-title">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 id="data-health-title" className="flex items-center gap-2 text-lg font-bold">
            <Activity className="size-4 text-muted-foreground" aria-hidden="true" />
            Data health
          </h3>
          <p className="text-sm text-muted-foreground">Checks on the stored prices after each sync.</p>
        </div>
        {data ? <StatusBadge status={data.status} className="text-sm" /> : null}
      </div>

      <div className="max-w-xs space-y-1.5">
        <Label htmlFor="data-health-index">Index</Label>
        <Select value={indexChoice} onValueChange={setIndexChoice}>
          <SelectTrigger id="data-health-index" className="w-full">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL_INDEXES}>All active indexes</SelectItem>
            {(indexesResult.data ?? []).map((idx) => (
              <SelectItem key={idx.code} value={idx.code}>
                {idx.code}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {health.isPending ? (
        <div className="space-y-2" aria-hidden="true">
          <Skeleton className="h-14 rounded-lg" />
          <Skeleton className="h-14 rounded-lg" />
          <Skeleton className="h-14 rounded-lg" />
          <Skeleton className="h-14 rounded-lg" />
        </div>
      ) : notDeployed ? (
        <p className="rounded-lg border border-dashed p-4 text-sm text-muted-foreground">
          This backend does not run data checks yet. They appear here once it serves <code>/health/data</code>.
        </p>
      ) : health.error ? (
        <ErrorNotice title="Failed to load data health" message={health.error.message} />
      ) : data ? (
        <>
          <p className="text-xs text-subtle-foreground">
            Checked {formatDateTimeWib(data.generated_at)} · last sync {formatDateTimeWib(data.last_run_at, 'not yet')}
          </p>
          <ul className="divide-y rounded-lg border" aria-label="Data checks">
            {sortDataHealthChecks(visibleDataHealthChecks(data.checks)).map((check) => {
              const copy = dataHealthCheckCopy(check.id);
              const hidden = hiddenSampleCount(check);
              return (
                <li key={check.id} className="space-y-2 px-4 py-3" data-testid="data-health-check">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="min-w-0">
                      <p className="font-semibold first-letter:uppercase">{copy.label}</p>
                      {copy.description ? <p className="text-xs text-muted-foreground">{copy.description}</p> : null}
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="text-right tabular-nums">
                        <span className="text-lg font-bold">{formatInteger(check.count)}</span>
                        <span className="block text-[11px] text-subtle-foreground">{describeCount(check)}</span>
                      </span>
                      <StatusBadge status={check.status} />
                    </div>
                  </div>
                  {check.jobs?.length ? <JobList jobs={check.jobs} /> : null}
                  {check.detail && check.id !== 'jobs' ? (
                    <p className="text-xs text-muted-foreground">{check.detail}</p>
                  ) : null}
                  {check.sample_tickers.length ? (
                    <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
                      <span className="text-muted-foreground">Examples:</span>
                      {check.sample_tickers.map((symbol) =>
                        dataHealthSampleKind(check.id) === 'index' ? (
                          <span key={symbol} className="font-mono font-semibold">
                            {symbol}
                          </span>
                        ) : (
                          <Link
                            key={symbol}
                            href={`/tickers/${encodeURIComponent(symbol)}`}
                            className="font-mono font-semibold hover:underline focus-visible:underline focus-visible:outline-none"
                          >
                            {symbol}
                          </Link>
                        ),
                      )}
                      {hidden > 0 ? <span className="text-muted-foreground">+{formatInteger(hidden)} more</span> : null}
                    </p>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </>
      ) : null}
    </Card>
  );
}
