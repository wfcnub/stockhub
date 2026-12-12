'use client';

import { ChevronDown, ChevronRight } from 'lucide-react';
import { EdgeStatusBadge } from '@/components/common/EdgeStatusBadge';
import { Button } from '@/components/ui/button';
import { formatCompactEdgeCell } from '@/lib/signalAudit';
import type { AuditStats, EdgeStatus } from '@/types';

export interface EdgeCellProps {
  symbol: string;
  stats: AuditStats | null;
  edgeStatus: EdgeStatus | null;
  /** The status is the pooled all-markets label, not this ticker's home index. */
  edgeAllMarkets?: boolean;
  expanded: boolean;
  onToggle: () => void;
}

/** Screener "Edge (+20d)" cell: compact excess return, edge-gate badge (#186) and the audit-row toggle. */
export function EdgeCell({ symbol, stats, edgeStatus, edgeAllMarkets = false, expanded, onToggle }: EdgeCellProps) {
  const edge = formatCompactEdgeCell(stats);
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
                : edge.verdict === 'positive'
                  ? 'text-xs font-medium text-positive'
                  : 'text-xs font-medium text-foreground'
            }
          >
            {edge.primary}
          </span>
          <span className="text-[10px] text-muted-foreground">{edge.secondary}</span>
        </span>
      </Button>
      <EdgeStatusBadge status={edgeStatus} allMarkets={edgeAllMarkets} expectancyPct={stats?.expectancy_pct} />
    </div>
  );
}
