'use client';

import { CircleHelp, FlaskConical, TrendingUp } from 'lucide-react';
import type { ReactNode } from 'react';
import type { EdgeStatus } from '@/types';
import type { StatsScope } from '@/lib/signalAudit';
import {
  EDGE_ALL_MARKETS_LABEL,
  EDGE_EXPECTANCY_HINT,
  EDGE_STATUS_COPY,
  describeStatsScope,
  formatEdgeExpectancy,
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

const STATUS_ICONS: Record<EdgeStatus, typeof TrendingUp> = {
  edge: TrendingUp,
  no_edge: FlaskConical,
  unproven: CircleHelp,
};

export interface EdgeStatusBadgeProps {
  status?: EdgeStatus | null;
  /** Set to false inside another interactive element (a button or tab) to avoid nested-interactive a11y errors. */
  interactive?: boolean;
  className?: string;
  /** Absolute expectancy (average net return per signal, %) shown next to the label (#302). */
  expectancyPct?: number | null;
  /**
   * Where the label comes from (#323). `all` (the pooled `GET /detectors` label) adds "· all markets" to the
   * badge; other scopes only add a line to the description.
   */
  scope?: StatsScope | null;
}

/**
 * Edge-gate verdict badge (#186) for the screener edge column and chart signal layers.
 * Renders nothing when the backend has not reported a status.
 */
export function EdgeStatusBadge({
  status,
  interactive = true,
  className,
  expectancyPct,
  scope = null,
}: EdgeStatusBadgeProps) {
  if (!status) {
    return null;
  }
  const expectancy = formatEdgeExpectancy(expectancyPct);
  const withExpectancy = (node: ReactNode) =>
    expectancy ? (
      <span className="inline-flex items-center gap-1.5">
        {node}
        <span
          className="text-[10px] tabular-nums text-muted-foreground"
          title={EDGE_EXPECTANCY_HINT}
          data-testid="edge-expectancy"
        >
          {expectancy}
        </span>
      </span>
    ) : (
      node
    );

  const baseCopy = EDGE_STATUS_COPY[status];
  const allMarkets = scope?.kind === 'all';
  const copy = scope
    ? {
        label: allMarkets ? `${baseCopy.label} · ${EDGE_ALL_MARKETS_LABEL}` : baseCopy.label,
        description: `${baseCopy.description} ${describeStatsScope(scope).hint}`,
      }
    : baseCopy;
  const Icon = STATUS_ICONS[status];
  const badgeClasses = cn('gap-1 text-[10px] font-semibold', STATUS_CLASSES[status], className);
  const badge = (
    <Badge variant="outline" className={badgeClasses} data-edge-status={status} data-edge-scope={scope?.kind}>
      <Icon className="size-2.5 shrink-0" aria-hidden="true" />
      {copy.label}
    </Badge>
  );

  if (!interactive) {
    return withExpectancy(
      <span title={copy.description} className="inline-flex">
        {badge}
      </span>,
    );
  }

  return withExpectancy(
    <TooltipProvider delayDuration={200}>
      <Tooltip>
        <TooltipTrigger asChild>
          <button
            type="button"
            className="inline-flex items-center rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            aria-label={`${copy.label}. ${copy.description}`}
          >
            {badge}
          </button>
        </TooltipTrigger>
        <TooltipContent side="top" className="max-w-xs text-xs leading-relaxed">
          {copy.description}
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>,
  );
}
