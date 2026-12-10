'use client';

import { useState, type FormEvent } from 'react';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { WATCHLIST_NAME_MAX, watchlistNameProblem } from '@/lib/watchlists';

export interface WatchlistNameDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  mode: 'create' | 'rename';
  /** The current name when renaming. */
  initialName?: string;
  existingNames: readonly string[];
  pending: boolean;
  /** A server error to show under the field, e.g. a 409 from a race with another tab. */
  serverError: string | null;
  onSubmit: (name: string) => void;
}

/** Create or rename a watchlist. Validates like the backend (trimmed, 1-80 chars, unique ignoring case). */
export function WatchlistNameDialog(props: WatchlistNameDialogProps) {
  // Remount the form each time the dialog opens so it starts from the current name.
  return (
    <Dialog open={props.open} onOpenChange={props.onOpenChange}>
      {props.open ? <NameForm key={props.initialName ?? ''} {...props} /> : null}
    </Dialog>
  );
}

function NameForm({ mode, initialName = '', existingNames, pending, serverError, onSubmit }: WatchlistNameDialogProps) {
  const [name, setName] = useState(initialName);
  const [touched, setTouched] = useState(false);
  const problem = watchlistNameProblem(name, existingNames, mode === 'rename' ? initialName : undefined);
  const shownProblem = touched ? problem : null;
  const message = shownProblem ?? serverError;

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    setTouched(true);
    if (!problem) onSubmit(name);
  };

  return (
    <DialogContent className="sm:max-w-sm">
      <form onSubmit={handleSubmit} className="grid gap-4" noValidate>
        <DialogHeader>
          <DialogTitle>{mode === 'create' ? 'New watchlist' : 'Rename watchlist'}</DialogTitle>
          <DialogDescription>
            {mode === 'create' ? 'Group tickers you want to follow.' : `Currently "${initialName}".`}
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-1.5">
          <Label htmlFor="watchlist-name">Name</Label>
          <Input
            id="watchlist-name"
            value={name}
            maxLength={WATCHLIST_NAME_MAX + 20}
            autoComplete="off"
            onChange={(event) => {
              setName(event.target.value);
              setTouched(true);
            }}
            aria-invalid={Boolean(message)}
            aria-describedby="watchlist-name-message"
          />
          <p id="watchlist-name-message" className="min-h-4 text-xs text-destructive" aria-live="polite">
            {message}
          </p>
        </div>
        <DialogFooter>
          <Button type="submit" disabled={pending || (touched && Boolean(problem))}>
            {pending ? 'Saving...' : mode === 'create' ? 'Create' : 'Rename'}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  );
}
