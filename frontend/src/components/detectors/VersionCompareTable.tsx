import type { ReactNode } from 'react';
import { Badge } from '@/components/ui/badge';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import {
  EDGE_EXPECTANCY_HINT,
  EDGE_STATUS_COPY,
  describeMarketRating,
  formatActionableSummary,
  formatEdgeExpectancy,
  formatRatePct,
  formatSignedPct,
  formatStatCount,
  isLowSample,
  toEdgeStatus,
} from '@/lib/signalAudit';
import { compareVerdict, formatCiRange, formatPctDiff, formatPpDiff, type CompareVerdict } from '@/lib/versionCompare';
import { cn } from '@/lib/utils';
import type { AuditStats, VersionCompareHorizon } from '@/types';

const diffOf = (a: number | null | undefined, b: number | null | undefined): number | null =>
  a === null || a === undefined || b === null || b === undefined ? null : b - a;

const pct = (value: number) => formatSignedPct(value, 2);
const rate = (value: number) => formatRatePct(value, 1);

interface MetricRow {
  label: string;
  hint?: string;
  value: (stats: AuditStats) => string;
  ci?: (stats: AuditStats) => string | null;
  diff: (row: VersionCompareHorizon) => string;
}

const METRICS: MetricRow[] = [
  {
    label: 'Win rate',
    hint: 'Share of resolved signals that hit their target first.',
    value: (s) => formatRatePct(s.win_rate),
    ci: (s) => formatCiRange(s.win_rate_ci_low, s.win_rate_ci_high, rate),
    diff: (row) => formatPpDiff(row.win_rate_diff),
  },
  {
    label: 'Expectancy',
    hint: 'Average net return per signal after costs.',
    value: (s) => formatSignedPct(s.expectancy_pct),
    ci: (s) => formatCiRange(s.ci_low, s.ci_high, pct),
    diff: (row) => formatPctDiff(diffOf(row.a.expectancy_pct, row.b.expectancy_pct)),
  },
  {
    label: 'Excess vs random entry',
    hint: 'Net return above a random entry on the same tickers (bootstrap 95% CI).',
    value: (s) => formatSignedPct(s.baseline_excess_pct),
    ci: (s) => formatCiRange(s.baseline_excess_ci_low, s.baseline_excess_ci_high, pct),
    diff: (row) => formatPctDiff(row.baseline_excess_diff_pct),
  },
  {
    label: 'Invalidation rate',
    hint: 'Share of signals stopped out by their invalidation level. Lower is better.',
    value: (s) => formatRatePct(s.invalidation_rate),
    diff: (row) => formatPpDiff(diffOf(row.a.invalidation_rate, row.b.invalidation_rate)),
  },
  {
    label: 'Avg best move (MFE)',
    hint: 'Average maximum favourable excursion while the signal was open.',
    value: (s) => formatSignedPct(s.avg_mfe_pct),
    diff: (row) => formatPctDiff(diffOf(row.a.avg_mfe_pct, row.b.avg_mfe_pct)),
  },
  {
    label: 'Avg worst move (MAE)',
    hint: 'Average maximum adverse excursion while the signal was open.',
    value: (s) => formatSignedPct(s.avg_mae_pct),
    diff: (row) => formatPctDiff(diffOf(row.a.avg_mae_pct, row.b.avg_mae_pct)),
  },
];

const VERDICT_STYLE: Record<CompareVerdict, string> = {
  b_better: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300',
  a_better: 'border-amber-500/40 bg-amber-500/10 text-amber-800 dark:text-amber-300',
  overlap: 'border-border bg-muted/40 text-muted-foreground',
  low_sample: 'border-border bg-muted/40 text-muted-foreground',
  empty: 'border-dashed border-border bg-muted/20 text-muted-foreground',
  no_ci: 'border-border bg-muted/40 text-muted-foreground',
};

function SampleCell({ stats }: { stats: AuditStats }) {
  const low = isLowSample(stats);
  return (
    <div className="flex flex-wrap items-center justify-end gap-1.5">
      <span className="tabular-nums">{formatStatCount(stats.n)}</span>
      {low ? (
        <Badge variant="secondary" className="text-[10px]">
          Low sample
        </Badge>
      ) : null}
      {stats.pending > 0 ? (
        <span className="w-full text-[11px] text-muted-foreground">{formatStatCount(stats.pending)} pending</span>
      ) : null}
    </div>
  );
}

function ValueCell({ stats, value, ci }: { stats: AuditStats; value: string; ci: string | null }) {
  const muted = stats.n === 0 || isLowSample(stats);
  return (
    <div className={cn('text-right tabular-nums', muted && 'text-muted-foreground')}>
      <div>{value}</div>
      {ci ? <div className="text-[11px] text-muted-foreground">95% CI {ci}</div> : null}
    </div>
  );
}

function EdgeCell({ stats }: { stats: AuditStats }) {
  const presentation = stats.market_edge_status ? describeMarketRating(stats) : null;
  const legacyStatus = toEdgeStatus(stats.edge_status);
  const label = presentation ? presentation.label : legacyStatus ? EDGE_STATUS_COPY[legacyStatus].label : null;
  const description = presentation
    ? presentation.description
    : legacyStatus
      ? EDGE_STATUS_COPY[legacyStatus].description
      : undefined;
  const actionableSummary = presentation ? formatActionableSummary(stats) : null;
  return (
    <div className="text-right">
      {label ? <span title={description}>{label}</span> : '—'}
      {actionableSummary ? (
        <div className="text-[11px] tabular-nums text-muted-foreground">{actionableSummary}</div>
      ) : label && formatEdgeExpectancy(stats.expectancy_pct) ? (
        <div className="text-[11px] tabular-nums text-muted-foreground" title={EDGE_EXPECTANCY_HINT}>
          {formatEdgeExpectancy(stats.expectancy_pct)}
        </div>
      ) : null}
    </div>
  );
}

function HorizonCard({ row, versionA, versionB }: { row: VersionCompareHorizon; versionA: string; versionB: string }) {
  const verdict = compareVerdict(row);
  const headingId = `compare-horizon-${row.horizon}`;
  const rows: Array<{ key: string; label: ReactNode; a: ReactNode; b: ReactNode; diff: ReactNode }> = [
    {
      key: 'n',
      label: 'Resolved signals',
      a: <SampleCell stats={row.a} />,
      b: <SampleCell stats={row.b} />,
      diff: <span className="tabular-nums">{formatSignedCount(row.b.n - row.a.n)}</span>,
    },
    ...METRICS.map((metric) => ({
      key: metric.label,
      label: (
        <span title={metric.hint} className={metric.hint ? 'cursor-help underline decoration-dotted' : undefined}>
          {metric.label}
        </span>
      ),
      a: <ValueCell stats={row.a} value={metric.value(row.a)} ci={metric.ci?.(row.a) ?? null} />,
      b: <ValueCell stats={row.b} value={metric.value(row.b)} ci={metric.ci?.(row.b) ?? null} />,
      diff: <span className="tabular-nums">{metric.diff(row)}</span>,
    })),
    {
      key: 'edge',
      label: 'Edge status',
      a: <EdgeCell stats={row.a} />,
      b: <EdgeCell stats={row.b} />,
      diff: null,
    },
  ];

  return (
    <section aria-labelledby={headingId} className="space-y-3 rounded-lg border bg-card p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 id={headingId} className="text-sm font-semibold">
          +{row.horizon} trading days
        </h3>
        <p
          className={cn('rounded-md border px-2 py-0.5 text-xs', VERDICT_STYLE[verdict.verdict])}
          data-verdict={verdict.verdict}
        >
          {verdict.label}
        </p>
      </div>
      <Table className="text-xs">
        <TableHeader>
          <TableRow>
            <TableHead scope="col">Metric</TableHead>
            <TableHead scope="col" className="text-right">
              A · {versionA}
            </TableHead>
            <TableHead scope="col" className="text-right">
              B · {versionB}
            </TableHead>
            <TableHead scope="col" className="text-right">
              B − A
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((r) => (
            <TableRow key={r.key}>
              <TableHead scope="row" className="font-medium text-foreground">
                {r.label}
              </TableHead>
              <TableCell>{r.a}</TableCell>
              <TableCell>{r.b}</TableCell>
              <TableCell className="text-right">{r.diff}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </section>
  );
}

function formatSignedCount(value: number): string {
  if (value === 0) return '0';
  return `${value > 0 ? '+' : '−'}${formatStatCount(Math.abs(value))}`;
}

export function VersionCompareTable({
  horizons,
  versionA,
  versionB,
}: {
  horizons: VersionCompareHorizon[];
  versionA: string;
  versionB: string;
}) {
  return (
    <div className="grid gap-4 2xl:grid-cols-2">
      {horizons.map((row) => (
        <HorizonCard key={row.horizon} row={row} versionA={versionA} versionB={versionB} />
      ))}
    </div>
  );
}
