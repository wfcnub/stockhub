import { formatDate } from '@/lib/format';
import { formatRatePct, formatSignedPct, formatStatCount } from '@/lib/signalAudit';
import type { LabAuditCore, LabSplit } from '@/types';

/** Labels asked for in #289. */
export const SPLIT_DEV_LABEL = 'dev (in-sample)';
export const SPLIT_TEST_LABEL = 'test (held out)';

interface HalfProps {
  label: string;
  period: string;
  half: LabAuditCore | null | undefined;
  /** Why the half is null: the picked dates leave it out. */
  emptyReason: string;
  hasShortRule: boolean;
  testId: string;
}

function Row({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b py-1.5 last:border-b-0">
      <dt className="text-xs text-muted-foreground" title={hint}>
        {label}
      </dt>
      <dd className="text-sm font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

function Half({ label, period, half, emptyReason, hasShortRule, testId }: HalfProps) {
  const headingId = `${testId}-title`;
  return (
    <section aria-labelledby={headingId} className="rounded-lg border p-3" data-testid={testId}>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h4 id={headingId} className="text-sm font-semibold">
          {label}
        </h4>
        <span className="text-xs text-muted-foreground">{period}</span>
      </div>
      {half ? (
        <dl className="mt-2">
          <Row label="Total return" value={formatSignedPct(half.portfolio.total_return_pct)} />
          <Row
            label={half.benchmark ? `${half.benchmark.index_code} buy and hold` : 'Index buy and hold'}
            value={half.benchmark ? formatSignedPct(half.benchmark.total_return_pct) : '—'}
            hint={half.benchmark ? undefined : 'No index level series for this scope, so there is no benchmark.'}
          />
          <Row
            label={hasShortRule ? 'Excess vs long index' : 'Excess vs index'}
            value={formatSignedPct(half.portfolio.excess_total_return_pct)}
          />
          <Row label="Win rate (taken)" value={formatRatePct(half.taken.win_rate)} />
          <Row
            label="Trades taken"
            value={`${formatStatCount(half.taken.n)} of ${formatStatCount(half.matched)} matched`}
          />
        </dl>
      ) : (
        <p className="mt-2 text-sm text-muted-foreground">{emptyReason}</p>
      )}
    </section>
  );
}

/** Dev and test halves of a split lab audit, side by side (#289). */
export function LabSplitPanel({ split, hasShortRule }: { split: LabSplit; hasShortRule: boolean }) {
  return (
    <div className="space-y-2" data-testid="lab-split">
      <h3 className="text-sm font-semibold">Dev/test split</h3>
      <p className="text-xs text-muted-foreground">
        Each half runs its own portfolio from 100 against its own index window. A rule set that only works in the dev
        half is a fit, not an edge.
      </p>
      <div className="grid gap-3 md:grid-cols-2">
        <Half
          label={SPLIT_DEV_LABEL}
          period={`Signals to ${formatDate(split.dev_end)}`}
          half={split.dev}
          emptyReason={`No dev half: the start date is after ${formatDate(split.dev_end)}.`}
          hasShortRule={hasShortRule}
          testId="lab-split-dev"
        />
        <Half
          label={SPLIT_TEST_LABEL}
          period={`Signals from ${formatDate(split.test_start)}`}
          half={split.test}
          emptyReason={`No test half: the end date is before ${formatDate(split.test_start)}.`}
          hasShortRule={hasShortRule}
          testId="lab-split-test"
        />
      </div>
    </div>
  );
}
