'use client';

import { ChevronDown, ChevronRight } from 'lucide-react';
import { EdgeStatusBadge } from '@/components/common/EdgeStatusBadge';
import { Button } from '@/components/ui/button';
import {
  EDGE_ALL_MARKETS_HINT,
  EDGE_ALL_MARKETS_LABEL,
  HOME_INDEX_SCOPE,
  formatCompactEdgeCell,
} from '@/lib/signalAudit';
import type { AuditStats, EdgeStatus, SignalMarketRating } from '@/types';

export interface EdgeCellProps {
  symbol: string;
  /** The strategy's pooled track record from `GET /detectors` (all markets), for the compact figure. */
  stats: AuditStats | null;
  /** The row's own edge label, from its home index (#318). */
  edgeStatus: EdgeStatus | null;
  /** Per-market, per-direction calendar-block rating (#351, #352, #353). */
  rating?: SignalMarketRating | null;
  /** Signal direction (`bullish` | `bearish`), used to show stock average move on bearish rows. */
  direction?: string | null;
  /** The row's own net expectancy, from the same home-index stats as `edgeStatus` (#324); null hides the avg. */
  expectancyPct?: number | null;
  expanded: boolean;
  onToggle: () => void;
}

/** Screener "Edge (+20d)" cell: compact excess return, market rating badge (#351) and the audit-row toggle. */
export function EdgeCell({
  symbol,
  stats,
  edgeStatus,
  rating = null,
  direction = null,
  expectancyPct = null,
  expanded,
  onToggle,
}: EdgeCellProps) {
  const edge = formatCompactEdgeCell(stats);
  const allowPositiveText = Boolean(rating?.actionable && !rating.info_only);
  return (
    <div className="flex items-center gap-1.5">
      <Button
        type="button"
        variant="ghost"
        size="sm"
        className="h-8 gap-1.5 px-2 text-left font-normal"
        aria-expanded={expanded}
        onClick={onToggle}
      >
        {/* Screen-reader prefix instead of aria-label, so the accessible name keeps the visible figures. */}
        <span className="sr-only">Inspect historical edge for {symbol}: </span>
        {expanded ? (
          <ChevronDown className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
        ) : (
          <ChevronRight className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
        )}
        <span className="flex flex-col leading-tight tabular-nums">
          <span
            className={
              edge.verdict === 'negative'
                ? 'text-xs font-medium text-negative'
                : edge.verdict === 'positive' && allowPositiveText
                  ? 'text-xs font-medium text-positive'
                  : 'text-xs font-medium text-foreground'
            }
          >
            {edge.primary}
          </span>
          <span className="text-[10px] text-muted-foreground" title={EDGE_ALL_MARKETS_HINT}>
            {edge.secondary} · {EDGE_ALL_MARKETS_LABEL}
          </span>
        </span>
      </Button>
      <EdgeStatusBadge
        status={edgeStatus}
        rating={rating}
        direction={direction}
        scope={HOME_INDEX_SCOPE}
        expectancyPct={expectancyPct}
      />
    </div>
  );
}
