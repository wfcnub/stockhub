'use client';

import { FlaskConical } from 'lucide-react';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';

export interface EdgeGateToggleProps {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  /** Rows on the active tab hidden by the gate (0 when experimental signals are shown). */
  hiddenCount: number;
  isLoading?: boolean;
}

function describeHidden(hiddenCount: number, checked: boolean, isLoading: boolean): string {
  if (checked) return 'Including signals with no measured edge';
  if (isLoading) return 'Signals with no measured edge are hidden';
  if (hiddenCount === 0) return 'No signals hidden';
  return `${hiddenCount} ${hiddenCount === 1 ? 'signal' : 'signals'} with no measured edge hidden`;
}

/**
 * Edge gate switch (#186): `no_edge` signals did worse than a random entry, so they are hidden by default.
 * The caption has a fixed height so toggling or loading causes no layout shift.
 */
export function EdgeGateToggle({ checked, onCheckedChange, hiddenCount, isLoading = false }: EdgeGateToggleProps) {
  return (
    <div className="flex items-center gap-3 max-md:min-h-11" data-testid="edge-gate">
      <Switch id="showExperimental" checked={checked} onCheckedChange={onCheckedChange} />
      <div className="flex flex-col leading-tight">
        <Label htmlFor="showExperimental" className="gap-1.5 text-sm font-medium">
          <FlaskConical className="size-3.5 text-amber-600 dark:text-amber-300" aria-hidden="true" />
          Show experimental signals
        </Label>
        <span className="h-4 text-xs text-muted-foreground tabular-nums" aria-live="polite">
          {describeHidden(hiddenCount, checked, isLoading)}
        </span>
      </div>
    </div>
  );
}
