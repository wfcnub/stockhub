'use client';

import type { ReactNode, Ref } from 'react';
import { ChevronDown, SlidersHorizontal } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';

/**
 * Phone layout of the screener (#362): below the md breakpoint every filter sits behind one button.
 * Hiding is plain CSS, so wider screens keep their layout and an unapplied draft survives a close.
 */

/** Makes the controls inside an element at least 44 px on a phone. A switch keeps its size; its tap area grows. */
export const PHONE_TOUCH_TARGETS = cn(
  'max-md:[&_button:not([role=switch])]:min-h-11 max-md:[&_button:not([role=switch])]:min-w-11',
  'max-md:[&_a[data-slot=button]]:min-h-11 max-md:[&_input]:min-h-11',
  'max-md:[&_[role=switch]]:after:-inset-y-3.5',
);

export function PhoneFiltersButton({
  ref,
  open,
  onToggle,
  activeCount,
  hiddenCount,
}: {
  ref?: Ref<HTMLButtonElement>;
  open: boolean;
  onToggle: () => void;
  /** Filters that differ from their defaults. */
  activeCount: number;
  /** Rows the edge gate hides; said here because its switch is out of sight while the filters are closed. */
  hiddenCount: number;
}) {
  return (
    <div className="flex w-full items-center justify-between gap-3 md:hidden">
      <Button
        ref={ref}
        type="button"
        variant="outline"
        aria-expanded={open}
        onClick={onToggle}
        data-testid="phone-filters-button"
      >
        <SlidersHorizontal data-icon="inline-start" aria-hidden="true" />
        Filters
        <span className="text-muted-foreground tabular-nums">{activeCount} active</span>
        <ChevronDown data-icon="inline-end" className={cn(open && 'rotate-180')} aria-hidden="true" />
      </Button>
      {hiddenCount > 0 && !open ? (
        <span className="text-right text-xs text-muted-foreground tabular-nums">
          {hiddenCount} with no measured edge hidden
        </span>
      ) : null}
    </div>
  );
}

export function PhoneFilterSection({ id, open, children }: { id: string; open: boolean; children: ReactNode }) {
  return (
    <div id={id} className={cn('space-y-6', !open && 'max-md:hidden')}>
      {children}
    </div>
  );
}
