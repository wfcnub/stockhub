'use client';

import type { ReactNode } from 'react';
import { Badge } from '@/components/ui/badge';
import { Card } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import { formatInteger, formatPercent } from '@/lib/format';
import { toneOf, type Tone } from '@/lib/journal';
import { cn } from '@/lib/utils';
import type { JournalSummary } from '@/types';
import { formatR, formatSigned, formatSignedPercent } from './JournalTradeDialog';

/** A 0-1 rate as a percentage in the id-ID style used across the journal: 33,3%. */
function formatRate(rate: number | null): string {
  return rate === null ? '—' : formatPercent(rate * 100, 1);
}

const TONE_CLASS: Record<Tone, string> = {
  positive: 'text-positive',
  negative: 'text-negative',
  neutral: 'text-foreground',
};

function Stat({
  label,
  value,
  detail,
  tone = 'neutral',
}: {
  label: string;
  value: ReactNode;
  detail?: ReactNode;
  tone?: Tone;
}) {
  return (
    <div className="min-w-0 space-y-1 p-4">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className={cn('text-2xl font-bold tabular-nums', TONE_CLASS[tone])}>{value}</div>
      {detail ? <div className="text-xs text-muted-foreground tabular-nums">{detail}</div> : null}
    </div>
  );
}

/** Journal totals over closed trades (GET /journal/summary). */
export function JournalSummaryCards({ summary, isLoading }: { summary?: JournalSummary; isLoading: boolean }) {
  if (isLoading && !summary) {
    return <Skeleton className="h-28 w-full rounded-xl" aria-label="Loading journal summary" />;
  }
  if (!summary) return null;

  const breakEven = summary.closed_trades - summary.wins - summary.losses;

  return (
    <section aria-labelledby="journal-summary-title" className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="journal-summary-title" className="text-sm font-semibold">
          Results over closed trades
        </h2>
        {summary.low_sample ? (
          <Badge
            variant="outline"
            className="text-[11px]"
            title="Fewer than 30 closed trades: treat the rates as anecdotes, not evidence."
          >
            Low sample
          </Badge>
        ) : null}
      </div>
      <Card className="grid grid-cols-2 gap-0 divide-border p-0 sm:grid-cols-3 lg:grid-cols-6 lg:divide-x">
        <Stat
          label="Closed trades"
          value={formatInteger(summary.closed_trades)}
          detail={`${formatInteger(summary.open_trades)} open`}
        />
        <Stat
          label="Win rate"
          value={formatRate(summary.win_rate)}
          detail={`${summary.wins} won · ${summary.losses} lost${breakEven > 0 ? ` · ${breakEven} flat` : ''}`}
        />
        <Stat
          label="Average R"
          value={summary.avg_r !== null ? formatR(summary.avg_r) : '—'}
          tone={toneOf(summary.avg_r)}
          detail={`over ${summary.r_trades} trade${summary.r_trades === 1 ? '' : 's'} with a stop`}
        />
        <Stat
          label="Average net return"
          value={summary.avg_net_return_pct !== null ? formatSignedPercent(summary.avg_net_return_pct) : '—'}
          tone={toneOf(summary.avg_net_return_pct)}
          detail="after fees"
        />
        <Stat
          label="Total net P&L"
          value={summary.closed_trades > 0 ? formatSigned(summary.total_net_pnl) : '—'}
          tone={toneOf(summary.total_net_pnl)}
          detail="in quote currency"
        />
        <Stat
          label="Signal agreement"
          value={formatRate(summary.signal_agreement_rate)}
          detail={`${summary.linked_closed_trades} closed trade${summary.linked_closed_trades === 1 ? '' : 's'} linked`}
        />
      </Card>
      {summary.by_detector.length > 0 ? (
        <ul aria-label="Results by detector" className="flex flex-wrap gap-2 text-xs">
          {summary.by_detector.map((row) => (
            <li key={row.detector_id} className="rounded-full border px-3 py-1 tabular-nums">
              <span className="font-semibold">{row.detector_id}</span>
              <span className="text-muted-foreground">
                {' '}
                · {row.closed_trades} closed · win {formatRate(row.win_rate)} · avg{' '}
                {row.avg_r !== null ? formatR(row.avg_r) : '—'}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
