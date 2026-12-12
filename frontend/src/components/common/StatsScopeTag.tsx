import type { StatsScope } from '@/lib/signalAudit';
import { describeStatsScope } from '@/lib/signalAudit';
import { cn } from '@/lib/utils';

export interface StatsScopeTagProps {
  scope: StatsScope | null | undefined;
  className?: string;
}

/** Small tag saying where a stats number comes from (#323): all markets pooled, one index, or this ticker. */
export function StatsScopeTag({ scope, className }: StatsScopeTagProps) {
  if (!scope) return null;
  const copy = describeStatsScope(scope);
  return (
    <span
      className={cn(
        'inline-flex h-4 items-center rounded-full border border-border px-1.5 text-[10px] font-normal leading-none text-muted-foreground',
        className,
      )}
      title={copy.hint}
      data-stats-scope={scope.kind}
    >
      {copy.label}
    </span>
  );
}
