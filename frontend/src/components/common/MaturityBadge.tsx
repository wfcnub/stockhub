'use client';

import { FlaskConical } from 'lucide-react';
import type { DetectorMaturity } from '@/types';
import { EXPERIMENTAL_TOOLTIP_TEXT } from '@/lib/signalAudit';
import { Badge } from '@/components/ui/badge';
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';

export interface MaturityBadgeProps {
  maturity?: DetectorMaturity | null;
  /** Optional custom tooltip copy; defaults to the standard experimental explanation. */
  tooltip?: string;
  /** Set to false when rendered inside another interactive element (e.g. a tab button) to avoid nested-interactive a11y errors. */
  interactive?: boolean;
  className?: string;
}

export function MaturityBadge({
  maturity,
  tooltip = EXPERIMENTAL_TOOLTIP_TEXT,
  interactive = true,
  className,
}: MaturityBadgeProps) {
  if (maturity !== 'experimental') {
    return null;
  }

  const badgeClasses = cn(
    'gap-1 border-amber-500/40 bg-amber-500/10 text-[10px] font-semibold text-amber-700 dark:text-amber-300',
    className,
  );

  if (!interactive) {
    return (
      <Badge variant="outline" className={badgeClasses} title={tooltip}>
        <FlaskConical className="size-2.5 shrink-0" aria-hidden="true" />
        Experimental
      </Badge>
    );
  }

  return (
    <TooltipProvider delayDuration={200}>
      <Tooltip>
        <TooltipTrigger asChild>
          <button
            type="button"
            className="inline-flex items-center rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            aria-label={`Experimental. ${tooltip}`}
          >
            <Badge variant="outline" className={badgeClasses}>
              <FlaskConical className="size-2.5 shrink-0" aria-hidden="true" />
              Experimental
            </Badge>
          </button>
        </TooltipTrigger>
        <TooltipContent side="top" className="max-w-xs text-xs leading-relaxed">
          {tooltip}
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}
