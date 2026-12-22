'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { ExternalLink, NotebookPen } from 'lucide-react';
import type { AuditStats, DetectorMaturity, EdgeStatus, SignalMarketRating, SignalSummaryParams } from '@/types';
import { SIGNAL_AUDIT_HORIZONS, type SignalAuditHorizon } from '@/lib/chartPageState';
import { JOURNAL_WRITES_ENABLED } from '@/lib/api';
import { PAPER_TRADE_NOTE, buildPaperTradeHref, type PaperTradeSignal } from '@/lib/journal';
import { signalSummaryQuery } from '@/lib/queries';
import {
  EDGE_ALL_MARKETS_LABEL,
  HOME_INDEX_SCOPE,
  describeTrackRecordEdge,
  formatRatePct,
  formatSignedPct,
  formatWinRateDisplay,
  statsScopeFromApi,
} from '@/lib/signalAudit';
import { EdgeStatusBadge } from '@/components/common/EdgeStatusBadge';
import { StatsScopeTag } from '@/components/common/StatsScopeTag';
import { MaturityBadge } from '@/components/common/MaturityBadge';
import { AddToWatchlist } from '@/components/watchlists/AddToWatchlist';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { cn } from '@/lib/utils';

export interface ScreenerRowAuditPanelProps {
  symbol: string;
  detectorId: string;
  strategyLabel: string;
  maturity: DetectorMaturity;
  /** Edge-gate verdict of this row (#186); null when the backend has not reported one. */
  edgeStatus?: EdgeStatus | null;
  /** Per-market, per-direction calendar-block rating (#351, #352, #353). */
  rating?: SignalMarketRating | null;
  /** Signal direction (`bullish` | `bearish`), used to display stock average move on bearish signals. */
  direction?: string | null;
  /** The row's own net expectancy, from the same home-index stats as `edgeStatus` (#324); null hides the avg. */
  expectancyPct?: number | null;
  strategyTrackRecord: AuditStats | null;
  summaryParams: Omit<SignalSummaryParams, 'horizon'>;
  auditHref: string;
  /**
   * The row's signal for "Log as paper trade" (#305); the horizon comes from the panel toggle. Omit it
   * when the row has no direction yet (a triangle before its breakout).
   */
  paperTrade?: Omit<PaperTradeSignal, 'horizon'> | null;
}

function verdictClass(verdict: ReturnType<typeof describeTrackRecordEdge>['verdict'], allowPositive = false): string {
  switch (verdict) {
    case 'positive':
      return allowPositive ? 'text-positive' : 'text-foreground';
    case 'negative':
      return 'text-negative';
    default:
      return 'text-muted-foreground';
  }
}

export function ScreenerRowAuditPanel({
  symbol,
  strategyLabel,
  maturity,
  edgeStatus = null,
  rating = null,
  direction = null,
  expectancyPct = null,
  strategyTrackRecord,
  summaryParams,
  auditHref,
  paperTrade = null,
}: ScreenerRowAuditPanelProps) {
  const [horizon, setHorizon] = useState<SignalAuditHorizon>(20);

  const summaryResult = useQuery(signalSummaryQuery({ ...summaryParams, horizon }));
  const bucketStats = summaryResult.data?.stats;
  const bucketKeys = summaryResult.data?.bucket ?? {};
  const bucketEdge = describeTrackRecordEdge(bucketStats);
  const strategyEdge = describeTrackRecordEdge(strategyTrackRecord);

  return (
    <div
      className="space-y-3 rounded-lg border bg-card p-4 text-xs animate-in fade-in-0 duration-150 ease-out"
      data-testid={`screener-audit-row-${symbol}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-semibold text-foreground">Similar setups · {strategyLabel}</span>
          <StatsScopeTag scope={statsScopeFromApi(summaryResult.data?.scope)} />
          <MaturityBadge maturity={maturity} />
          <EdgeStatusBadge
            status={edgeStatus}
            rating={rating}
            direction={direction}
            scope={HOME_INDEX_SCOPE}
            expectancyPct={expectancyPct}
          />
          {rating?.rating_market_label ? (
            <span className="text-[10px] text-muted-foreground">Strategy rating · {rating.rating_market_label}</span>
          ) : null}
          {Object.entries(bucketKeys).map(([k, v]) => (
            <Badge key={k} variant="outline" className="h-5 px-1.5 text-[10px] font-normal">
              {k}: {v}
            </Badge>
          ))}
        </div>

        <div className="flex items-center gap-2 max-md:flex-wrap">
          <ToggleGroup
            type="single"
            spacing={1}
            value={String(horizon)}
            onValueChange={(value) => {
              if (!value) return;
              const parsed = Number(value) as SignalAuditHorizon;
              if (SIGNAL_AUDIT_HORIZONS.includes(parsed)) {
                setHorizon(parsed);
              }
            }}
            aria-label="Audit horizon"
          >
            {SIGNAL_AUDIT_HORIZONS.map((days) => (
              <ToggleGroupItem
                key={days}
                value={String(days)}
                className="h-7 px-2 text-[11px] font-semibold tabular-nums"
              >
                +{days}d
              </ToggleGroupItem>
            ))}
          </ToggleGroup>

          <Button asChild variant="outline" size="sm" className="h-7 gap-1 px-2.5 text-[11px]">
            <Link href={auditHref}>
              Chart audit
              <ExternalLink className="size-3" aria-hidden="true" />
            </Link>
          </Button>

          {paperTrade && JOURNAL_WRITES_ENABLED ? (
            <Button asChild variant="outline" size="sm" className="h-7 gap-1 px-2.5 text-[11px]">
              <Link
                href={buildPaperTradeHref({ ...paperTrade, horizon })}
                title={PAPER_TRADE_NOTE}
                data-testid={`log-paper-trade-${symbol}`}
              >
                <NotebookPen className="size-3" aria-hidden="true" />
                Log as paper trade
              </Link>
            </Button>
          ) : null}

          <AddToWatchlist symbol={symbol} variant="compact" />
        </div>
      </div>

      {summaryResult.isPending ? (
        <div className="grid gap-3 sm:grid-cols-4" aria-busy="true">
          <Skeleton className="h-14 w-full" />
          <Skeleton className="h-14 w-full" />
          <Skeleton className="h-14 w-full" />
          <Skeleton className="h-14 w-full" />
        </div>
      ) : summaryResult.error ? (
        <p className="text-destructive">Could not load similar-setup stats: {summaryResult.error.message}</p>
      ) : !bucketStats || (bucketStats.n === 0 && bucketStats.pending === 0) ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-dashed bg-muted/20 p-3 text-muted-foreground">
          <span>
            No resolved historical signals in this similarity bucket at +{horizon}d yet. Stats populate after backfill.
          </span>
          <Badge variant="outline" className="text-[10px]">
            Low sample
          </Badge>
        </div>
      ) : (
        (() => {
          const win = formatWinRateDisplay(bucketStats);
          return (
            <div className="grid gap-3 sm:grid-cols-4 tabular-nums">
              <div className="rounded-md bg-muted/40 p-2.5">
                <div className="flex items-center justify-between gap-1 text-[10px] text-muted-foreground">
                  <span>{win.lowSample ? 'Resolved hits' : 'Win rate'}</span>
                  {win.lowSample ? (
                    <Badge variant="secondary" className="h-4 px-1 text-[9px]">
                      Low sample
                    </Badge>
                  ) : null}
                </div>
                <div className="mt-0.5 text-sm font-semibold text-foreground">{win.primary}</div>
                <div className="text-[10px] text-muted-foreground">{win.secondary}</div>
              </div>

              <div className="rounded-md bg-muted/40 p-2.5">
                <div className="text-[10px] text-muted-foreground">Net expectancy (+{horizon}d)</div>
                <div
                  className={cn(
                    'mt-0.5 text-sm font-semibold',
                    bucketStats.expectancy_pct !== null && bucketStats.expectancy_pct > 0
                      ? 'text-positive'
                      : bucketStats.expectancy_pct !== null && bucketStats.expectancy_pct < 0
                        ? 'text-negative'
                        : 'text-foreground',
                  )}
                >
                  {formatSignedPct(bucketStats.expectancy_pct)}
                </div>
                <div className="text-[10px] text-muted-foreground">
                  Inv {formatRatePct(bucketStats.invalidation_rate)}
                  {bucketStats.pending > 0 ? ` · ${bucketStats.pending} pend` : ''}
                </div>
              </div>

              <div className="rounded-md bg-muted/40 p-2.5">
                <div className="text-[10px] text-muted-foreground">Avg MFE / MAE</div>
                <div className="mt-0.5 text-sm font-semibold text-foreground">
                  {formatSignedPct(bucketStats.avg_mfe_pct, 1)} / {formatSignedPct(bucketStats.avg_mae_pct, 1)}
                </div>
                <div className="text-[10px] text-muted-foreground">Intraday range (net of fees)</div>
              </div>

              <div className="rounded-md bg-muted/40 p-2.5">
                <div className="text-[10px] text-muted-foreground">Bucket excess vs random</div>
                <div
                  className={cn(
                    'mt-0.5 text-xs font-semibold',
                    verdictClass(bucketEdge.verdict, Boolean(bucketStats.actionable && !bucketStats.info_only)),
                  )}
                >
                  {bucketEdge.label}
                </div>
                {bucketEdge.detail ? (
                  <div className="text-[10px] text-muted-foreground">{bucketEdge.detail}</div>
                ) : null}
              </div>
            </div>
          );
        })()
      )}

      {strategyEdge.verdict !== 'empty' ? (
        <div className="flex flex-wrap items-center gap-2 border-t pt-2 text-[11px] tabular-nums">
          <span className="font-medium text-foreground">Strategy track record (+20d, {EDGE_ALL_MARKETS_LABEL}):</span>
          <span className={cn('font-medium', verdictClass(strategyEdge.verdict))}>{strategyEdge.label}</span>
          {strategyEdge.detail ? <span className="text-muted-foreground">· {strategyEdge.detail}</span> : null}
        </div>
      ) : null}
    </div>
  );
}
