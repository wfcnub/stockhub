import { CircleAlert, X } from 'lucide-react';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';

interface ErrorNoticeProps {
  /** Short, plain summary shown in bold, e.g. "Failed to load chart data". */
  title?: string;
  /** The error message from the API client (it already says what to do for sign-in problems). */
  message?: string | null;
  onDismiss?: () => void;
  className?: string;
}

/** The one error look for the app: a destructive Alert with an icon and an optional dismiss button. */
export function ErrorNotice({ title, message, onDismiss, className }: ErrorNoticeProps) {
  return (
    <Alert variant="destructive" className={cn('border-destructive/40 bg-destructive/10 px-4 py-3', className)}>
      <CircleAlert />
      {title ? <AlertTitle className="font-semibold">{title}</AlertTitle> : null}
      {message ? (
        <AlertDescription className={title ? '' : 'col-start-2 text-destructive'}>{message}</AlertDescription>
      ) : null}
      {onDismiss ? (
        <Button
          variant="ghost"
          size="icon-xs"
          onClick={onDismiss}
          aria-label="Dismiss error"
          className="absolute top-2.5 right-2.5 text-destructive hover:bg-destructive/15 hover:text-destructive"
        >
          <X />
        </Button>
      ) : null}
    </Alert>
  );
}
