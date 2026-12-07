import { Lock } from 'lucide-react';
import { ADMIN_ACTIONS_DISABLED_MESSAGE, ADMIN_ACTIONS_ENABLED } from '@/lib/api';
import { cn } from '@/lib/utils';

/** Shown next to write actions (sync, index management) when the deployment is read-only. */
export function AdminActionsNotice({ className = '' }: { className?: string }) {
  if (ADMIN_ACTIONS_ENABLED) {
    return null;
  }

  return (
    <p
      role="status"
      className={cn(
        'flex items-start gap-2 rounded-lg border border-warning/35 bg-warning/10 px-3 py-2 text-xs text-muted-foreground',
        className,
      )}
    >
      <Lock aria-hidden="true" className="mt-px size-3.5 shrink-0 text-warning" />
      <span>{ADMIN_ACTIONS_DISABLED_MESSAGE}</span>
    </p>
  );
}
