import { Skeleton } from '@/components/ui/skeleton';

/** A row of counts; each may carry a colour dot from the signal tokens. Items grow to fill each line. */
export function StatStrip({
  items,
  isLoading = false,
}: {
  isLoading?: boolean;
  items: Array<{ label: string; value: number; color?: string; note?: string }>;
}) {
  return (
    <dl className="flex flex-wrap gap-px overflow-hidden rounded-xl border bg-border">
      {items.map((item) => (
        <div key={item.label} className="min-h-[5.5rem] min-w-[9.5rem] flex-1 bg-card px-4 py-3">
          <dt className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
            {item.color ? (
              <span aria-hidden="true" className="size-2 rounded-full" style={{ backgroundColor: item.color }} />
            ) : null}
            {item.label}
          </dt>
          <dd className="mt-1 h-8 text-2xl font-bold tabular-nums">
            {isLoading ? <Skeleton className="mt-1 h-6 w-10" /> : item.value}
          </dd>
          <dd className="min-h-4 text-xs text-muted-foreground">{item.note ?? ''}</dd>
        </div>
      ))}
    </dl>
  );
}
