import { Badge } from '@/components/ui/badge';
import { cn } from '@/lib/utils';

/** A neutral badge with a coloured dot; the colour is a CSS variable such as `var(--signal-confirmed)`. */
export function SignalBadge({
  color,
  children,
  className,
}: {
  color?: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <Badge variant="secondary" className={cn('gap-1.5 capitalize', className)}>
      {color ? <span aria-hidden="true" className="size-1.5 rounded-full" style={{ backgroundColor: color }} /> : null}
      {children}
    </Badge>
  );
}
