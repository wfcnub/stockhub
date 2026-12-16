'use client';

import { useQueries } from '@tanstack/react-query';
import { AlertTriangle, Info } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { formatDate } from '@/lib/format';
import { signalSummaryQuery } from '@/lib/queries';
import {
  EDGE_EXPECTANCY_HINT,
  EDGE_STATUS_COPY,
  describeMarketRating,
  formatActionableSummary,
  formatEdgeExpectancy,
  formatRatePct,
  formatSignedPct,
  formatStatCount,
  toEdgeStatus,
  type MarketRatingTone,
} from '@/lib/signalAudit';
import {
  CAPACITY_WARNING_SHARE,
  LAB_DISCLAIMER,
  REALISED_DRAWDOWN_LABEL,
  capacitySkipShare,
  describeRule,
  edgeStatsParams,
  monthlyGrid,
  type LabDraft,
} from '@/lib/strategyLab';
import { cn } from '@/lib/utils';
import type { EdgeStatus, LabAuditResponse, LabTradeStats } from '@/types';
import { LabEquityChart } from './LabEquityChart';
import { LabSplitPanel } from './LabSplitPanel';

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const TRADES_SHOWN = 50;

/** Same dot decimals as the percentages next to it. */
const formatRatio = (value: number | null) => (value === null ? '—' : value.toFixed(2));

const EDGE_STYLE: Record<EdgeStatus, string> = {
  // #351: green is reserved exclusively for 20-bar `actionable`; legacy `edge` stays neutral.
  edge: 'border-border bg-muted/40 text-muted-foreground',
  no_edge: 'border-red-500/40 bg-red-500/10 text-red-800 dark:text-red-300',
  unproven: 'border-border bg-muted/40 text-muted-foreground',
};

const RATING_TONE_STYLE: Record<MarketRatingTone, string> = {
  positive: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300',
  warning: 'border-red-500/40 bg-red-500/10 text-red-800 dark:text-red-300',
  neutral: 'border-border bg-muted/40 text-muted-foreground',
};

/** A focusable, labelled scroll region around a wide table (keyboard users can scroll it). */
function ScrollTable({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div
      role="region"
      aria-label={label}
      tabIndex={0}
      className="overflow-x-auto rounded-lg border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <table className="w-full caption-bottom text-sm">{children}</table>
    </div>
  );
}

function Metric({ label, value, hint, testId }: { label: string; value: string; hint?: string; testId?: string }) {
  return (
    <div className="rounded-lg border p-3" data-testid={testId}>
      <div className="text-xs text-muted-foreground" title={hint}>
        {label}
      </div>
      <div className="mt-1 text-lg font-semibold tabular-nums">{value}</div>
    </div>
  );
}

function statsCells(stats: LabTradeStats) {
  return (
    <>
      <TableCell className="text-right tabular-nums">{formatStatCount(stats.n)}</TableCell>
      <TableCell className="text-right tabular-nums">{formatRatePct(stats.win_rate)}</TableCell>
      <TableCell className="text-right tabular-nums">{formatSignedPct(stats.avg_return_pct)}</TableCell>
      <TableCell className="text-right tabular-nums">{formatRatio(stats.profit_factor)}</TableCell>
      <TableCell className="text-right tabular-nums">
        {stats.avg_hold_bars === null ? '—' : stats.avg_hold_bars.toFixed(1)}
      </TableCell>
    </>
  );
}

interface LabResultsProps {
  result: LabAuditResponse;
  /** The strategy that produced `result` (not the one being edited). */
  draft: LabDraft;
  detectorName: (id: string) => string;
}

export function LabResults({ result, draft, detectorName }: LabResultsProps) {
  const edgeQueries = useQueries({
    queries: draft.rules.map((rule) => ({
      ...signalSummaryQuery(edgeStatsParams(rule, draft.horizon, draft.index)),
      retry: false,
    })),
  });
  const edgeOf = (i: number): EdgeStatus | null => toEdgeStatus(edgeQueries[i]?.data?.stats.edge_status);
  const noEdgeRules = draft.rules.filter((_, i) => edgeOf(i) === 'no_edge');
  const hasShortRule = draft.rules.some((rule) => rule.direction !== 'bullish');
  const { portfolio, benchmark } = result;
  const skipShare = capacitySkipShare(result);
  const months = monthlyGrid(result.monthly);
  const trades = [...result.trades].reverse().slice(0, TRADES_SHOWN);

  return (
    <section aria-labelledby="lab-results-title" className="space-y-6" data-testid="lab-results">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="lab-results-title" className="text-base font-semibold">
          Result: {formatStatCount(result.matched)} signals matched, {formatStatCount(result.taken.n)} taken
        </h2>
        <p className="text-xs text-muted-foreground">
          +{result.horizon} days · exit{' '}
          {result.exit === 'invalidation' ? 'at invalidation or the horizon' : 'at the horizon'}
          {result.pending ? ` · ${formatStatCount(result.pending)} still open, left out` : ''} · tie-break seed{' '}
          {result.seed}
        </p>
      </div>

      <div
        role="note"
        className="flex gap-3 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-sm text-amber-900 dark:text-amber-200"
        data-testid="lab-disclaimer"
      >
        <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <p>{LAB_DISCLAIMER}</p>
      </div>

      {noEdgeRules.length > 0 ? (
        <div
          role="note"
          className="flex gap-3 rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-sm text-red-800 dark:text-red-300"
          data-testid="lab-no-edge-note"
        >
          <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <p>
            No edge in the signal stats: {noEdgeRules.map((rule) => describeRule(rule, detectorName)).join('; ')}. These
            did worse than a random entry after costs, whatever this curve shows.
          </p>
        </div>
      ) : null}

      {skipShare !== null && skipShare > CAPACITY_WARNING_SHARE ? (
        <div
          role="note"
          className="flex gap-3 rounded-lg border bg-muted/30 p-3 text-sm"
          data-testid="lab-capacity-note"
        >
          <Info className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
          <p className="text-muted-foreground">
            {formatRatePct(skipShare, 0)} of resolved signals were skipped because all {draft.maxPositions} slots were
            busy. Which ones got in depends on the same-day tie-break (liquidity tier, then a seeded shuffle), so the
            result leans on chance. Try another seed or more positions.
          </p>
        </div>
      ) : null}

      {portfolio.capped_trades > 0 ? (
        <div role="note" className="flex gap-3 rounded-lg border bg-muted/30 p-3 text-sm" data-testid="lab-capped-note">
          <Info className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
          <p className="text-muted-foreground">
            {formatStatCount(portfolio.capped_trades)} short {portfolio.capped_trades === 1 ? 'trade' : 'trades'} lost
            more than the whole slot and {portfolio.capped_trades === 1 ? 'was' : 'were'} counted as a total loss. A
            real short could have lost more.
          </p>
        </div>
      ) : null}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Metric label="Total return" value={formatSignedPct(portfolio.total_return_pct)} testId="lab-total-return" />
        <Metric
          label={benchmark ? `${benchmark.index_code} buy and hold` : 'Index buy and hold'}
          value={benchmark ? formatSignedPct(benchmark.total_return_pct) : '—'}
          hint={
            benchmark
              ? `Holding the index (${benchmark.series}) from the first entry to the last exit.`
              : 'No index level series for this scope, so there is no benchmark.'
          }
          testId="lab-benchmark"
        />
        <Metric
          label={hasShortRule ? 'Excess vs long index' : 'Excess vs index'}
          value={formatSignedPct(portfolio.excess_total_return_pct)}
          hint={
            hasShortRule
              ? 'Total return minus a long index buy and hold over the same dates. Short rules are compared with holding the index long, not with shorting it.'
              : 'Total return minus the index buy and hold over the same dates.'
          }
          testId="lab-excess"
        />
        <Metric
          label="CAGR"
          value={formatSignedPct(portfolio.cagr_pct)}
          hint="Annualised return; empty for spans under 90 days."
        />
        <Metric
          label={REALISED_DRAWDOWN_LABEL}
          value={formatSignedPct(portfolio.max_drawdown_pct)}
          hint="Equity only moves on exit dates, so the real (mark-to-market) drawdown was at least this deep."
          testId="lab-drawdown"
        />
        <Metric label="Win rate (taken)" value={formatRatePct(result.taken.win_rate)} />
        <Metric label="Profit factor (taken)" value={formatRatio(result.taken.profit_factor)} />
        <Metric
          label="Skipped"
          value={`${formatStatCount(portfolio.skipped_capacity)} + ${formatStatCount(portfolio.skipped_same_ticker)}`}
          hint="Slots full + ticker already held."
        />
      </div>

      {result.split ? <LabSplitPanel split={result.split} hasShortRule={hasShortRule} /> : null}

      <div className="space-y-2">
        <h3 className="text-sm font-semibold">Realised equity</h3>
        <LabEquityChart
          points={result.equity}
          benchmark={benchmark}
          label={`Realised equity from 100 to ${portfolio.final_equity.toFixed(1)}, ${formatSignedPct(portfolio.total_return_pct)}; realised drawdown ${formatSignedPct(portfolio.max_drawdown_pct)}${benchmark ? `; ${benchmark.index_code} buy and hold ${formatSignedPct(benchmark.total_return_pct)}` : ''}.`}
        />
      </div>

      <div className="space-y-2">
        <h3 className="text-sm font-semibold">Per rule</h3>
        <ScrollTable label="Per-rule results">
          <TableHeader>
            <TableRow>
              <TableHead>Rule</TableHead>
              <TableHead title="From the detector's graded signal stats at this horizon and scope.">
                Edge status
              </TableHead>
              <TableHead className="text-right">Matched</TableHead>
              <TableHead className="text-right" title="Signals of this rule left out because every slot was busy.">
                Skipped (full)
              </TableHead>
              <TableHead className="text-right">Taken</TableHead>
              <TableHead className="text-right">Win rate</TableHead>
              <TableHead className="text-right">Avg return</TableHead>
              <TableHead className="text-right">Profit factor</TableHead>
              <TableHead className="text-right">Avg hold (bars)</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {result.rules.map((ruleStats) => {
              const rule = draft.rules[ruleStats.rule_index];
              const stats = edgeQueries[ruleStats.rule_index]?.data?.stats;
              const edge = edgeOf(ruleStats.rule_index);
              const presentation = describeMarketRating(stats);
              const actionableSummary = presentation ? formatActionableSummary(stats) : null;
              const pending = edgeQueries[ruleStats.rule_index]?.isPending;
              const badgeLabel = presentation ? presentation.label : edge ? EDGE_STATUS_COPY[edge].label : null;
              const badgeTitle = presentation
                ? presentation.description
                : edge
                  ? EDGE_STATUS_COPY[edge].description
                  : undefined;
              const badgeClass = presentation ? RATING_TONE_STYLE[presentation.tone] : edge ? EDGE_STYLE[edge] : '';
              return (
                <TableRow
                  key={ruleStats.rule_index}
                  data-testid="lab-rule-row"
                  data-edge={edge ?? 'unknown'}
                  className={cn(edge === 'no_edge' && 'bg-red-500/5')}
                >
                  <TableCell>
                    <div className="font-medium">
                      {rule ? describeRule(rule, detectorName) : detectorName(ruleStats.detector_id)}
                    </div>
                    <div className="text-[11px] text-muted-foreground">v{ruleStats.detector_version}</div>
                  </TableCell>
                  <TableCell>
                    {badgeLabel ? (
                      <Badge variant="outline" className={cn('text-[11px]', badgeClass)} title={badgeTitle}>
                        {badgeLabel}
                      </Badge>
                    ) : null}
                    {actionableSummary ? (
                      <div
                        className="mt-0.5 text-[11px] tabular-nums text-muted-foreground"
                        data-testid="actionable-rating-summary"
                      >
                        {actionableSummary}
                      </div>
                    ) : badgeLabel && formatEdgeExpectancy(stats?.expectancy_pct) ? (
                      <div
                        className="mt-0.5 text-[11px] tabular-nums text-muted-foreground"
                        title={EDGE_EXPECTANCY_HINT}
                        data-testid="edge-expectancy"
                      >
                        {formatEdgeExpectancy(stats?.expectancy_pct)}
                      </div>
                    ) : null}
                    {badgeLabel ? null : (
                      <span className="text-xs text-muted-foreground">{pending ? 'Loading…' : 'Not reported'}</span>
                    )}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{formatStatCount(ruleStats.matched)}</TableCell>
                  <TableCell
                    className={cn(
                      'text-right tabular-nums',
                      ruleStats.matched > 0 &&
                        ruleStats.skipped_capacity / ruleStats.matched > CAPACITY_WARNING_SHARE &&
                        'font-medium text-amber-800 dark:text-amber-300',
                    )}
                    data-testid="lab-rule-skipped"
                  >
                    {formatStatCount(ruleStats.skipped_capacity)}
                  </TableCell>
                  {statsCells(ruleStats.taken)}
                </TableRow>
              );
            })}
            <TableRow className="font-medium">
              <TableCell>All resolved signals</TableCell>
              <TableCell />
              <TableCell className="text-right tabular-nums">{formatStatCount(result.matched)}</TableCell>
              <TableCell className="text-right tabular-nums">{formatStatCount(portfolio.skipped_capacity)}</TableCell>
              {statsCells(result.all_signals)}
            </TableRow>
          </TableBody>
        </ScrollTable>
        <p className="text-xs text-muted-foreground">
          The last row counts every resolved matched signal, taken or not. Its trade count sits in the Taken column.
        </p>
      </div>

      {months.length > 0 ? (
        <div className="space-y-2">
          <h3 className="text-sm font-semibold">Monthly returns</h3>
          <ScrollTable label="Monthly returns">
            <TableHeader>
              <TableRow>
                <TableHead>Year</TableHead>
                {MONTHS.map((m) => (
                  <TableHead key={m} className="text-right">
                    {m}
                  </TableHead>
                ))}
                <TableHead className="text-right">Year</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {months.map((row) => (
                <TableRow key={row.year}>
                  <TableCell className="font-medium">{row.year}</TableCell>
                  {row.months.map((m, i) => (
                    <TableCell
                      key={i}
                      className={cn(
                        'text-right text-xs tabular-nums',
                        m === null && 'text-muted-foreground',
                        m !== null && m.return_pct > 0 && 'text-emerald-700 dark:text-emerald-400',
                        m !== null && m.return_pct < 0 && 'text-red-700 dark:text-red-400',
                      )}
                      title={m ? `${formatStatCount(m.trades)} exits` : undefined}
                    >
                      {m === null ? '·' : formatSignedPct(m.return_pct, 1)}
                    </TableCell>
                  ))}
                  <TableCell className="text-right text-xs font-medium tabular-nums">
                    {formatSignedPct(row.total, 1)}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </ScrollTable>
        </div>
      ) : null}

      {trades.length > 0 ? (
        <div className="space-y-2">
          <h3 className="text-sm font-semibold">Latest taken trades</h3>
          <ScrollTable label="Latest taken trades">
            <TableHeader>
              <TableRow>
                <TableHead>Ticker</TableHead>
                <TableHead>Rule</TableHead>
                <TableHead>Entry</TableHead>
                <TableHead>Exit</TableHead>
                <TableHead className="text-right">Bars</TableHead>
                <TableHead className="text-right">Return</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {trades.map((t) => (
                <TableRow key={t.event_id}>
                  <TableCell className="font-medium">{t.symbol}</TableCell>
                  <TableCell className="text-xs">
                    {t.rule_index + 1} · {t.sub_type} · {t.direction}
                  </TableCell>
                  <TableCell className="tabular-nums">{formatDate(t.entry_date)}</TableCell>
                  <TableCell className="tabular-nums">{formatDate(t.exit_date)}</TableCell>
                  <TableCell className="text-right tabular-nums">{formatStatCount(t.exit_bar)}</TableCell>
                  <TableCell
                    className={cn(
                      'text-right tabular-nums',
                      t.return_pct > 0 && 'text-emerald-700 dark:text-emerald-400',
                      t.return_pct < 0 && 'text-red-700 dark:text-red-400',
                    )}
                  >
                    {formatSignedPct(t.return_pct)}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </ScrollTable>
          <p className="text-xs text-muted-foreground">
            Showing the latest {formatStatCount(trades.length)} of {formatStatCount(result.taken.n)} taken trades
            {result.trades_truncated ? ' (the server returns the last 2,000)' : ''}.
          </p>
        </div>
      ) : null}
    </section>
  );
}
