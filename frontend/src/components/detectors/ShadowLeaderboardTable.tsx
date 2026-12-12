import { Badge } from '@/components/ui/badge';
import { TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { formatInteger } from '@/lib/format';
import { formatRatePct, formatSignedPct } from '@/lib/signalAudit';
import { detectionLag, formatLagBars, lagCostPct, shadowStatusCopy, sparklinePoints } from '@/lib/shadowLeaderboard';
import { cn } from '@/lib/utils';
import type { ShadowDetectorRow, ShadowPaper, ShadowStatus } from '@/types';

const STATUS_STYLE: Record<ShadowStatus, string> = {
  // Neutral colours on purpose: a sign over a short paper window is not a verdict on the detector.
  below_zero: 'border-amber-500/40 bg-amber-500/10 text-amber-800 dark:text-amber-300',
  above_zero: 'border-border bg-muted/40 text-foreground',
  low_sample: 'border-border bg-muted/40 text-muted-foreground',
  no_live_data: 'border-dashed border-border bg-muted/20 text-muted-foreground',
};

const SPARK_W = 72;
const SPARK_H = 22;

function EquitySparkline({ paper, label }: { paper: ShadowPaper; label: string }) {
  const values = [100, ...paper.equity.map((p) => p.equity)];
  if (paper.equity.length === 0) return null;
  const up = paper.final_equity >= 100;
  return (
    <svg
      role="img"
      aria-label={label}
      width={SPARK_W}
      height={SPARK_H}
      viewBox={`0 0 ${SPARK_W} ${SPARK_H}`}
      className={cn('shrink-0', up ? 'text-emerald-600 dark:text-emerald-400' : 'text-red-600 dark:text-red-400')}
      data-testid="shadow-sparkline"
    >
      <polyline
        points={sparklinePoints(values, SPARK_W, SPARK_H, 2)}
        fill="none"
        stroke="currentColor"
        strokeWidth={1.5}
      />
    </svg>
  );
}

function PaperCell({ row, name }: { row: ShadowDetectorRow; name: string }) {
  const { paper } = row;
  if (paper.trades === 0) return <span className="text-muted-foreground">No trades yet</span>;
  const summary = `${formatSignedPct(paper.total_return_pct)} over ${formatInteger(paper.trades)} trades`;
  return (
    <div className="flex items-center justify-end gap-3">
      <EquitySparkline paper={paper} label={`${name} paper equity, ${summary}`} />
      <div className="text-right tabular-nums">
        <div>{formatSignedPct(paper.total_return_pct)}</div>
        <div className="text-[11px] text-muted-foreground">
          {formatInteger(paper.trades)} trades · max DD {formatSignedPct(paper.max_drawdown_pct, 1)}
        </div>
      </div>
    </div>
  );
}

interface ShadowLeaderboardTableProps {
  rows: ShadowDetectorRow[];
  minTrades: number;
  detectorName: (id: string) => string;
}

export function ShadowLeaderboardTable({ rows, minTrades, detectorName }: ShadowLeaderboardTableProps) {
  return (
    // A focusable scroll region: the table is wider than a phone screen, and keyboard users must be able to scroll it.
    <div
      role="region"
      aria-label="Live leaderboard table"
      tabIndex={0}
      className="overflow-x-auto rounded-lg border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <table className="w-full caption-bottom text-sm">
        <TableHeader>
          <TableRow>
            <TableHead>Detector</TableHead>
            <TableHead>Status</TableHead>
            <TableHead className="text-right" title="Live trades whose exit is in the window, plus open ones.">
              Live trades
            </TableHead>
            <TableHead
              className="text-right"
              title="Average net return of live trades, entered at the next open after the scan saw them."
            >
              Live expectancy
            </TableHead>
            <TableHead className="text-right" title="The same trades entered at the signal close, as graded.">
              Graded
            </TableHead>
            <TableHead className="text-right" title="Graded minus live expectancy. What seeing the signal late costs.">
              Lag cost
            </TableHead>
            <TableHead
              className="text-right"
              title="Average return of the ticker's home index over the same holding periods."
            >
              Index
            </TableHead>
            <TableHead
              className="text-right"
              title="Average of each trade's return minus the index over the same days (signed by direction)."
            >
              Excess
            </TableHead>
            <TableHead className="text-right">Win rate</TableHead>
            <TableHead
              className="text-right"
              title="Share of live signals that hit their exit before the live entry bar (no trade was possible), and the average bars from the signal bar to the live entry."
            >
              Detection lag
            </TableHead>
            <TableHead className="text-right">Paper portfolio</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row) => {
            const copy = shadowStatusCopy(row.status, minTrades);
            const name = detectorName(row.detector_id);
            const thin = row.status === 'low_sample' || row.status === 'no_live_data';
            const lag = lagCostPct(row);
            const detection = detectionLag(row);
            return (
              <TableRow
                key={row.detector_id}
                data-testid="shadow-row"
                data-status={row.status}
                className={cn(row.status === 'below_zero' && 'bg-amber-500/5')}
              >
                <TableCell>
                  <div className="font-medium">{name}</div>
                  <div className="text-[11px] text-muted-foreground">v{row.detector_version}</div>
                </TableCell>
                <TableCell>
                  <Badge
                    variant="outline"
                    className={cn('text-[11px]', STATUS_STYLE[row.status])}
                    title={copy.description}
                  >
                    {copy.label}
                  </Badge>
                </TableCell>
                <TableCell className="text-right tabular-nums">
                  <div>{formatInteger(row.window_trades)}</div>
                  {row.pending > 0 ? (
                    <div className="text-[11px] text-muted-foreground">{formatInteger(row.pending)} open</div>
                  ) : null}
                </TableCell>
                <TableCell
                  className={cn(
                    'text-right font-medium tabular-nums',
                    thin && 'text-muted-foreground',
                    row.status === 'below_zero' && 'text-amber-800 dark:text-amber-300',
                  )}
                >
                  {formatSignedPct(row.window_expectancy_pct)}
                </TableCell>
                <TableCell className="text-right tabular-nums text-muted-foreground">
                  {formatSignedPct(row.window_graded_expectancy_pct)}
                </TableCell>
                <TableCell className="text-right tabular-nums">{formatSignedPct(lag)}</TableCell>
                <TableCell
                  className="text-right tabular-nums text-muted-foreground"
                  title={
                    row.window_index_trades < row.window_trades
                      ? `${formatInteger(row.window_index_trades)} of ${formatInteger(row.window_trades)} trades have an index level.`
                      : undefined
                  }
                >
                  {row.window_index_return_pct === null && row.window_trades > 0 ? (
                    <span
                      className="text-[11px]"
                      title="This scope's index has no level series, so there is nothing to compare with."
                    >
                      No benchmark
                    </span>
                  ) : (
                    formatSignedPct(row.window_index_return_pct)
                  )}
                </TableCell>
                <TableCell className={cn('text-right tabular-nums', thin && 'text-muted-foreground')}>
                  {formatSignedPct(row.window_excess_pct)}
                </TableCell>
                <TableCell className={cn('text-right tabular-nums', thin && 'text-muted-foreground')}>
                  {formatRatePct(row.window_win_rate)}
                </TableCell>
                <TableCell
                  className="text-right tabular-nums"
                  data-testid="shadow-detection-lag"
                  data-late={detection.late}
                >
                  {detection.goneShare === null ? (
                    <div className="text-muted-foreground">—</div>
                  ) : (
                    <div
                      className={cn(detection.late && 'font-medium text-amber-800 dark:text-amber-300')}
                      title={`${formatInteger(row.resolved_before_entry)} of ${formatInteger(row.live_signals)} live signals resolved before the live entry.`}
                    >
                      {formatRatePct(detection.goneShare, 0)} gone before entry
                    </div>
                  )}
                  <div className="text-[11px] text-muted-foreground">{formatLagBars(row.avg_lag_bars)}</div>
                  {detection.late ? (
                    <Badge
                      variant="outline"
                      className={cn('mt-1 text-[11px]', STATUS_STYLE.below_zero)}
                      title="Most live signals resolved before they could be entered, so the graded results are hard to trade."
                    >
                      Mostly too late
                    </Badge>
                  ) : null}
                </TableCell>
                <TableCell className="text-right">
                  <PaperCell row={row} name={name} />
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </table>
    </div>
  );
}
