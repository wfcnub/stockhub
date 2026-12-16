'use client';

import { CircleHelp, FlaskConical, Info, TrendingUp } from 'lucide-react';
import type { ReactNode } from 'react';
import type { EdgeStatus, SignalMarketRating } from '@/types';
import type { MarketRatingTone, StatsScope } from '@/lib/signalAudit';
import {
  EDGE_ALL_MARKETS_LABEL,
  EDGE_EXPECTANCY_HINT,
  EDGE_STATUS_COPY,
  STOCK_AVG_MOVE_HINT,
  describeMarketRating,
  describeStatsScope,
  formatActionableSummary,
  formatEdgeExpectancy,
  formatStockAvgMove,
} from '@/lib/signalAudit';
import { Badge } from '@/components/ui/badge';
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';

const STATUS_CLASSES: Record<EdgeStatus, string> = {
  // text-positive on its own 10% tint is 4.3:1 in the light theme; teal-800 keeps it above 4.5:1.
  edge: 'border-positive/40 bg-positive/10 text-teal-800 dark:text-positive',
  no_edge: 'border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300',
  unproven: 'border-border bg-muted/40 text-muted-foreground',
};

const TONE_CLASSES: Record<MarketRatingTone, string> = {
  positive: 'border-positive/40 bg-positive/10 text-teal-800 dark:text-positive',
  warning: 'border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300',
  neutral: 'border-border bg-muted/40 text-muted-foreground',
};

function BadgeIcon({
  tone,
  infoOnly,
  legacyStatus,
}: {
  tone?: MarketRatingTone;
  infoOnly?: boolean;
  legacyStatus?: EdgeStatus;
}) {
  if (tone === 'positive' || (!tone && legacyStatus === 'edge')) {
    return <TrendingUp className="size-2.5 shrink-0" aria-hidden="true" />;
  }
  if (tone === 'warning' || (!tone && legacyStatus === 'no_edge')) {
    return <FlaskConical className="size-2.5 shrink-0" aria-hidden="true" />;
  }
  if (infoOnly) {
    return <Info className="size-2.5 shrink-0" aria-hidden="true" />;
  }
  return <CircleHelp className="size-2.5 shrink-0" aria-hidden="true" />;
}

export interface EdgeStatusBadgeProps {
  /** Legacy edge_status (#186); used when `rating` is not supplied. */
  status?: EdgeStatus | null;
  /** Per-market, per-direction calendar-block rating (#351, #352, #353). Takes precedence over `status`. */
  rating?: SignalMarketRating | null;
  /** Signal direction (`bullish` | `bearish`); bearish rows also show `stock_avg_return_pct` when available. */
  direction?: string | null;
  /** Set to false inside another interactive element (a button or tab) to avoid nested-interactive a11y errors. */
  interactive?: boolean;
  className?: string;
  /** Absolute expectancy (average net return per signal, %) shown next to the label (#302). */
  expectancyPct?: number | null;
  /**
   * Where the label comes from (#323). `all` (the pooled `GET /detectors` label) adds "· all markets" to the
   * badge; other scopes only add a line to the description. Ignored when `rating` supplies `rating_market_label`.
   */
  scope?: StatsScope | null;
}

/**
 * Signal rating badge (#186, #351) for the screener, confluence, chart signal layers, and audit panels.
 * Only 20-bar `actionable` (`edge` + `profitable`) gets the green positive style; `edge` + `losing` reads
 * "Loses less than random" in a neutral colour, never green.
 */
export function EdgeStatusBadge({
  status,
  rating = null,
  direction = null,
  interactive = true,
  className,
  expectancyPct,
  scope = null,
}: EdgeStatusBadgeProps) {
  const presentation = describeMarketRating(rating);
  if (!presentation && !status) {
    return null;
  }

  const actionableSummary = formatActionableSummary(rating);
  const expectancy = actionableSummary ? null : formatEdgeExpectancy(expectancyPct);
  const stockAvgMove = formatStockAvgMove(rating?.stock_avg_return_pct, direction);
  const withFigures = (node: ReactNode) =>
    actionableSummary || expectancy || stockAvgMove ? (
      <span className="inline-flex flex-wrap items-center gap-1.5">
        {node}
        {actionableSummary ? (
          <span className="text-[10px] tabular-nums text-muted-foreground" data-testid="actionable-rating-summary">
            {actionableSummary}
          </span>
        ) : null}
        {expectancy ? (
          <span
            className="text-[10px] tabular-nums text-muted-foreground"
            title={EDGE_EXPECTANCY_HINT}
            data-testid="edge-expectancy"
          >
            {expectancy}
          </span>
        ) : null}
        {stockAvgMove ? (
          <span
            className="text-[10px] tabular-nums text-muted-foreground"
            title={STOCK_AVG_MOVE_HINT}
            data-testid="stock-avg-move"
          >
            {stockAvgMove}
          </span>
        ) : null}
      </span>
    ) : (
      node
    );

  let label: string;
  let description: string;
  let badgeClasses: string;
  let dataEdgeStatus: EdgeStatus | undefined;
  let dataScope: string | undefined;

  if (presentation) {
    label = presentation.label;
    description = presentation.description;
    badgeClasses = cn('gap-1 text-[10px] font-semibold', TONE_CLASSES[presentation.tone], className);
    dataEdgeStatus = rating?.edge_status ?? presentation.edgeStatus ?? undefined;
    dataScope = rating?.rating_market ?? scope?.kind;
  } else {
    const resolvedStatus = status as EdgeStatus;
    const baseCopy = EDGE_STATUS_COPY[resolvedStatus];
    const allMarkets = scope?.kind === 'all';
    label = scope && allMarkets ? `${baseCopy.label} · ${EDGE_ALL_MARKETS_LABEL}` : baseCopy.label;
    description = scope ? `${baseCopy.description} ${describeStatsScope(scope).hint}` : baseCopy.description;
    badgeClasses = cn('gap-1 text-[10px] font-semibold', STATUS_CLASSES[resolvedStatus], className);
    dataEdgeStatus = resolvedStatus;
    dataScope = scope?.kind;
  }

  const badge = (
    <Badge
      variant="outline"
      className={badgeClasses}
      data-edge-status={dataEdgeStatus}
      data-edge-scope={dataScope}
      data-market-edge-status={presentation?.edgeStatus ?? undefined}
      data-profit-status={presentation?.profitStatus ?? undefined}
      data-actionable={presentation ? (presentation.actionable ? 'true' : 'false') : undefined}
      data-rating-tone={presentation?.tone ?? undefined}
      data-info-only={presentation ? (presentation.infoOnly ? 'true' : 'false') : undefined}
    >
      <BadgeIcon
        tone={presentation?.tone}
        infoOnly={presentation?.infoOnly}
        legacyStatus={presentation ? undefined : (status as EdgeStatus)}
      />
      {label}
    </Badge>
  );

  if (!interactive) {
    return withFigures(
      <span title={description} className="inline-flex">
        {badge}
      </span>,
    );
  }

  return withFigures(
    <TooltipProvider delayDuration={200}>
      <Tooltip>
        <TooltipTrigger asChild>
          <button
            type="button"
            className="inline-flex items-center rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            aria-label={`${label}. ${description}`}
          >
            {badge}
          </button>
        </TooltipTrigger>
        <TooltipContent side="top" className="max-w-xs text-xs leading-relaxed">
          {description}
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>,
  );
}
