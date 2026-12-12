'use client';

import { useId, useState, type FormEvent, type ReactNode } from 'react';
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
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { formatDecimal, formatNumber, formatPrice } from '@/lib/format';
import {
  JOURNAL_TEXT_MAX,
  PAPER_TRADE_NOTE,
  previewJournalTrade,
  toneOf,
  validateJournalForm,
  type JournalFormErrors,
  type JournalFormField,
  type JournalFormValues,
  type NormalizedJournalTrade,
  type Tone,
} from '@/lib/journal';
import { cn } from '@/lib/utils';

export type JournalDialogMode = 'create' | 'edit' | 'close';

const TITLES: Record<JournalDialogMode, string> = {
  create: 'Log a trade',
  edit: 'Edit trade',
  close: 'Close trade',
};

const DESCRIPTIONS: Record<JournalDialogMode, string> = {
  create: 'Record a trade you made with your broker. StockHub never places orders.',
  edit: 'Change any field. Clear both exit fields to reopen the trade.',
  close: 'Enter the exit to record the result.',
};

const TONE_CLASS: Record<Tone, string> = {
  positive: 'text-positive',
  negative: 'text-negative',
  neutral: 'text-foreground',
};

export interface JournalTradeDialogProps {
  open: boolean;
  mode: JournalDialogMode;
  initialValues: JournalFormValues;
  /**
   * A paper trade from "Log as paper trade" (#305): its own title and a notice that nothing reaches a
   * broker. `entryFound` is false when the next open after the signal is not stored yet.
   */
  paper?: { entryFound: boolean };
  /** Saves the trade; a rejected promise shows its message in the dialog. */
  onSubmit: (trade: NormalizedJournalTrade) => Promise<void>;
  onOpenChange: (open: boolean) => void;
}

export function JournalTradeDialog({
  open,
  mode,
  initialValues,
  paper,
  onSubmit,
  onOpenChange,
}: JournalTradeDialogProps) {
  const isPaper = mode === 'create' && paper !== undefined;
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>
            {isPaper ? 'Log a paper trade' : TITLES[mode]}
            {mode !== 'create' && initialValues.symbol ? ` · ${initialValues.symbol}` : ''}
          </DialogTitle>
          <DialogDescription>{isPaper ? PAPER_TRADE_NOTE : DESCRIPTIONS[mode]}</DialogDescription>
        </DialogHeader>
        {isPaper && !paper.entryFound ? (
          <p className="text-muted-foreground rounded-md border px-3 py-2 text-sm" data-testid="paper-entry-pending">
            The next open after the signal is not stored yet. Enter it after the next session, or log your own price.
          </p>
        ) : null}
        {/* Remounting on open resets the form to the new initial values. */}
        {open ? (
          <JournalTradeForm
            mode={mode}
            initialValues={initialValues}
            onSubmit={onSubmit}
            onCancel={() => onOpenChange(false)}
          />
        ) : null}
      </DialogContent>
    </Dialog>
  );
}

function JournalTradeForm({
  mode,
  initialValues,
  onSubmit,
  onCancel,
}: {
  mode: JournalDialogMode;
  initialValues: JournalFormValues;
  onSubmit: (trade: NormalizedJournalTrade) => Promise<void>;
  onCancel: () => void;
}) {
  const [values, setValues] = useState(initialValues);
  const [errors, setErrors] = useState<JournalFormErrors>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const preview = previewJournalTrade(values);

  const set = (field: JournalFormField) => (value: string) => {
    setValues((current) => ({ ...current, [field]: value }));
    if (errors[field]) setErrors((current) => ({ ...current, [field]: undefined }));
  };

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const result = validateJournalForm(values);
    setErrors(result.errors);
    if (!result.trade) return;
    setServerError(null);
    setSaving(true);
    try {
      await onSubmit(result.trade);
    } catch (error) {
      setServerError(error instanceof Error ? error.message : 'Could not save the trade.');
    } finally {
      setSaving(false);
    }
  };

  const field = (name: JournalFormField, label: string, props: Partial<FieldProps> = {}) => (
    <Field
      name={name}
      label={label}
      value={values[name] as string}
      error={errors[name]}
      onChange={set(name)}
      {...props}
    />
  );

  return (
    <form className="space-y-5" aria-label={TITLES[mode]} onSubmit={submit} noValidate>
      <Section title="Entry">
        {field('symbol', 'Ticker', {
          disabled: mode !== 'create',
          hint: mode !== 'create' ? 'To change the ticker, delete the entry and log it again.' : undefined,
          autoFocus: mode === 'create' && !values.symbol,
          placeholder: 'BBCA',
          autoCapitalize: 'characters',
        })}
        <div className="space-y-1.5">
          <Label htmlFor="journal-side">Side</Label>
          <Select value={values.side} onValueChange={(side) => set('side')(side)}>
            <SelectTrigger id="journal-side" className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="long">Long</SelectItem>
              <SelectItem value="short">Short</SelectItem>
            </SelectContent>
          </Select>
        </div>
        {field('entryDate', 'Entry date', { type: 'date' })}
        {field('entryPrice', 'Entry price', {
          numeric: true,
          autoFocus: mode === 'create' && !!values.symbol && !values.entryPrice,
        })}
        {field('quantity', 'Quantity (shares)', {
          numeric: true,
          hint: '1 lot = 100 shares.',
          autoFocus: mode === 'create' && !!values.entryPrice,
        })}
        {field('entryFees', 'Entry fees', { numeric: true, placeholder: '0' })}
      </Section>

      <Section title="Plan">
        {field('stopPrice', 'Stop', { numeric: true, placeholder: 'Optional' })}
        {field('targetPrice', 'Target', { numeric: true, placeholder: 'Optional' })}
        {field('signalEventId', 'Signal event', {
          numeric: true,
          placeholder: 'Optional',
          hint: 'Filled in by "Log as paper trade" on a signal.',
        })}
      </Section>

      <Section title="Exit">
        {field('exitDate', 'Exit date', { type: 'date' })}
        {field('exitPrice', 'Exit price', { numeric: true, autoFocus: mode === 'close' })}
        {field('exitFees', 'Exit fees', { numeric: true, placeholder: '0' })}
      </Section>

      <div className="grid gap-4 sm:grid-cols-2">
        <TextField name="thesis" label="Thesis" value={values.thesis} error={errors.thesis} onChange={set('thesis')} />
        <TextField
          name="exitNote"
          label="Exit note"
          value={values.exitNote}
          error={errors.exitNote}
          onChange={set('exitNote')}
        />
      </div>

      <div
        className="grid grid-cols-2 gap-3 rounded-lg border bg-muted/30 p-3 text-xs tabular-nums sm:grid-cols-4"
        aria-live="polite"
        data-testid="journal-preview"
      >
        <PreviewStat label="Status" value={preview ? (preview.status === 'open' ? 'Open' : 'Closed') : '—'} />
        <PreviewStat
          label="Net P&L"
          value={preview?.netPnl !== null && preview?.netPnl !== undefined ? formatSigned(preview.netPnl) : '—'}
          tone={toneOf(preview?.netPnl)}
        />
        <PreviewStat
          label="Initial risk"
          value={preview?.initialRisk ? formatPrice(preview.initialRisk) : '—'}
          title="|entry − stop| × quantity, when the stop is on the losing side of entry"
        />
        <PreviewStat
          label="R multiple"
          value={preview?.rMultiple !== null && preview?.rMultiple !== undefined ? formatR(preview.rMultiple) : '—'}
          tone={toneOf(preview?.rMultiple)}
        />
      </div>

      {serverError ? (
        <p
          role="alert"
          className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive"
        >
          {serverError}
        </p>
      ) : null}

      <DialogFooter>
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" disabled={saving}>
          {saving ? 'Saving…' : mode === 'create' ? 'Log trade' : mode === 'close' ? 'Close trade' : 'Save changes'}
        </Button>
      </DialogFooter>
    </form>
  );
}

export function formatSigned(value: number): string {
  const text = formatPrice(Math.abs(value));
  return value > 0 ? `+${text}` : value < 0 ? `−${text}` : text;
}

export function formatR(value: number): string {
  const text = `${formatDecimal(Math.abs(value), 2)}R`;
  return value > 0 ? `+${text}` : value < 0 ? `−${text}` : text;
}

export function formatSignedPercent(value: number): string {
  const text = `${formatNumber(Math.abs(value), 2)}%`;
  return value > 0 ? `+${text}` : value < 0 ? `−${text}` : text;
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <fieldset className="space-y-3">
      <legend className="mb-2 text-xs font-semibold tracking-wide text-muted-foreground uppercase">{title}</legend>
      <div className="grid gap-4 sm:grid-cols-3">{children}</div>
    </fieldset>
  );
}

interface FieldProps {
  name: JournalFormField;
  label: string;
  value: string;
  error?: string;
  hint?: string;
  type?: 'text' | 'date';
  numeric?: boolean;
  disabled?: boolean;
  autoFocus?: boolean;
  placeholder?: string;
  autoCapitalize?: string;
  onChange: (value: string) => void;
}

function Field({
  name,
  label,
  value,
  error,
  hint,
  type = 'text',
  numeric,
  disabled,
  autoFocus,
  placeholder,
  autoCapitalize,
  onChange,
}: FieldProps) {
  const id = `journal-${name}`;
  const noteId = `${id}-note`;
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        name={name}
        type={type}
        inputMode={numeric ? 'decimal' : undefined}
        value={value}
        disabled={disabled}
        autoFocus={autoFocus}
        placeholder={placeholder}
        autoCapitalize={autoCapitalize}
        autoComplete="off"
        aria-invalid={error ? true : undefined}
        aria-describedby={error || hint ? noteId : undefined}
        onChange={(event) => onChange(event.target.value)}
        className="tabular-nums"
      />
      {error ? (
        <p id={noteId} className="text-xs text-destructive">
          {error}
        </p>
      ) : hint ? (
        <p id={noteId} className="text-xs text-muted-foreground">
          {hint}
        </p>
      ) : null}
    </div>
  );
}

function TextField({
  name,
  label,
  value,
  error,
  onChange,
}: {
  name: JournalFormField;
  label: string;
  value: string;
  error?: string;
  onChange: (value: string) => void;
}) {
  const id = `journal-${name}`;
  const noteId = useId();
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <textarea
        id={id}
        name={name}
        rows={3}
        maxLength={JOURNAL_TEXT_MAX + 1}
        value={value}
        placeholder="Optional"
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? noteId : undefined}
        onChange={(event) => onChange(event.target.value)}
        className="w-full rounded-xl border border-input bg-transparent px-4 py-2 text-sm outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 aria-invalid:border-destructive dark:bg-input/30"
      />
      {error ? (
        <p id={noteId} className="text-xs text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}

function PreviewStat({
  label,
  value,
  tone = 'neutral',
  title,
}: {
  label: string;
  value: string;
  tone?: Tone;
  title?: string;
}) {
  return (
    <div title={title}>
      <div className="text-[10px] text-muted-foreground">{label}</div>
      <div className={cn('font-semibold', TONE_CLASS[tone])}>{value}</div>
    </div>
  );
}
