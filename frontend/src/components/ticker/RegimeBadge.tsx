'use client';

import { useQuery } from '@tanstack/react-query';
import { Activity } from 'lucide-react';
import type { RegimeState } from '@/types';
import { ApiError } from '@/lib/api';
import { marketRegimeQuery } from '@/lib/queries';
import { REGIME_DESCRIPTIONS, REGIME_LABELS, formatRegimeSince, summarizeRegime } from '@/lib/chartEvents';
import { formatDate, formatDecimal, formatPercent } from '@/lib/format';
import { Badge } from '@/components/ui/badge';
import { Skeleton } from '@/components/ui/skeleton';
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';

const STATE_CLASSES: Record<RegimeState, string> = {
  bull: 'border-positive/40 bg-positive/10 text-teal-800 dark:text-positive',
  bull_volatile: 'border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300',
  neutral: 'border-border bg-muted/40 text-muted-foreground',
  bear: 'border-negative/40 bg-negative/10 text-red-700 dark:text-negative',
  crisis: 'border-negative bg-negative/20 text-red-800 dark:text-negative',
};

export interface RegimeBadgeProps {
  /** Index with a regime for this ticker (see `regimeIndexFor`); nothing renders without one. */
  indexCode: string | null | undefined;
}

/**
 * Market regime of the ticker's broad index (#149). A display badge only: until the quant sign-off
 * (`validated`) it is no filter or signal key. Hidden when the index has no regime yet (404).
 */
export function RegimeBadge({ indexCode }: RegimeBadgeProps) {
  const code = indexCode?.trim().toUpperCase() || null;
  const regimeResult = useQuery({ ...marketRegimeQuery({ index_code: code ?? '' }), enabled: code !== null });

  if (!code) return null;
  if (regimeResult.isPending) return <Skeleton className="h-6 w-40 rounded-full" />;
  if (regimeResult.error) {
    if (regimeResult.error instanceof ApiError && regimeResult.error.status === 404) return null;
    return (
      <span className="text-xs text-muted-foreground" data-testid="regime-badge-error">
        {code} regime unavailable
      </span>
    );
  }

  const summary = summarizeRegime(regimeResult.data);
  if (!summary) return null;

  const label = REGIME_LABELS[summary.state];
  const since = formatRegimeSince(summary);
  const { latest } = summary;

  return (
    <TooltipProvider delayDuration={200}>
      <Tooltip>
        <TooltipTrigger asChild>
          <button
            type="button"
            className="inline-flex items-center gap-2 rounded-full text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            aria-label={`${summary.indexCode} · ${label} ${since}. Market regime.${summary.validated ? '' : ' Display only, not validated.'}`}
            data-testid="regime-badge"
            data-regime={summary.state}
          >
            <Badge variant="outline" className={cn('gap-1 text-[11px] font-semibold', STATE_CLASSES[summary.state])}>
              <Activity className="size-3 shrink-0" aria-hidden="true" />
              {summary.indexCode} · {label}
            </Badge>
            <span className="hidden text-muted-foreground sm:inline">{since}</span>
          </button>
        </TooltipTrigger>
        <TooltipContent side="bottom" className="max-w-xs space-y-1.5 text-xs leading-relaxed">
          <p>{REGIME_DESCRIPTIONS[summary.state]}</p>
          <ul className="tabular-nums">
            <li>As of {formatDate(summary.asOf)}</li>
            {latest.sma200 !== null ? (
              <li>
                Close {formatDecimal(latest.close)} vs 200-day average {formatDecimal(latest.sma200)}
              </li>
            ) : null}
            {latest.vol_pct !== null ? <li>Volatility percentile {formatDecimal(latest.vol_pct, 0)}</li> : null}
            {latest.breadth !== null ? (
              <li>Members above their 50-day average {formatPercent(latest.breadth * 100, 0)}</li>
            ) : null}
          </ul>
          <p>
            {summary.validated
              ? `Regime model v${summary.version}.`
              : `Display only: regime model v${summary.version} is not validated yet, so it filters nothing.`}
          </p>
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}
