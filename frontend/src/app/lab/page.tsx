'use client';

import { useMemo, useState, type FormEvent } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Loader2, Play, Plus } from 'lucide-react';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import { LabResults } from '@/components/lab/LabResults';
import { LabRuleEditor } from '@/components/lab/LabRuleEditor';
import { ControlShell } from '@/components/layout/ControlShell';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { runLabAudit } from '@/lib/api';
import { detectorsQuery, indexesQuery } from '@/lib/queries';
import {
  LAB_DISCLAIMER,
  LAB_HORIZONS,
  LAB_TIERS,
  MAX_RULES,
  defaultDraft,
  labErrorMessage,
  defaultDetector,
  newRule,
  rulesHeadingNote,
  toLabRequest,
  validateDraft,
  type LabDraft,
  type LabHorizon,
} from '@/lib/strategyLab';
import type { LabAuditResponse, LabTier } from '@/types';

const TITLE = 'Strategy lab';
const SUBTITLE = 'Combine detector rules and see how a capped portfolio of their past signals would have done.';
const ALL = '__all__';
const TIER_LABELS: Record<LabTier, string> = { low: 'Low', mid: 'Mid', high: 'High', unknown: 'Unknown' };

interface RunResult {
  draft: LabDraft;
  result: LabAuditResponse;
}

export default function StrategyLabPage() {
  const detectorsResult = useQuery(detectorsQuery());
  const detectors = useMemo(() => detectorsResult.data?.detectors ?? [], [detectorsResult.data]);
  const indexes = useQuery(indexesQuery(true)).data ?? [];
  const [edited, setEdited] = useState<LabDraft | null>(null);
  const [showErrors, setShowErrors] = useState(false);
  // Memoised so the default rule keeps its key across renders.
  const initial = useMemo(() => (detectors.length ? defaultDraft(detectors) : null), [detectors]);
  const draft = edited ?? initial;

  const run = useMutation({
    mutationFn: async (submitted: LabDraft): Promise<RunResult> => ({
      draft: submitted,
      result: await runLabAudit(toLabRequest(submitted)),
    }),
  });

  const detectorName = (id: string) => detectors.find((d) => d.id === id)?.name ?? id;

  if (detectorsResult.isError) {
    return (
      <ControlShell activeSection="lab" title={TITLE} subtitle={SUBTITLE}>
        <ErrorNotice title="Failed to load the detectors" message={detectorsResult.error.message} />
      </ControlShell>
    );
  }

  if (!draft) {
    return (
      <ControlShell activeSection="lab" title={TITLE} subtitle={SUBTITLE}>
        <Skeleton className="h-64 w-full" />
      </ControlShell>
    );
  }

  const update = (patch: Partial<LabDraft>) => setEdited({ ...draft, ...patch });
  const errors = validateDraft(draft, detectors);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setShowErrors(true);
    if (errors.length === 0) run.mutate(draft);
  };

  return (
    <ControlShell activeSection="lab" title={TITLE} subtitle={SUBTITLE}>
      <div className="space-y-6">
        <p className="text-sm text-muted-foreground" data-testid="lab-intro">
          {LAB_DISCLAIMER} Bearish rules are simulated as shorts, which most IDX retail accounts cannot do.
        </p>

        <form onSubmit={submit} className="space-y-6" aria-label="Strategy" noValidate>
          <section aria-labelledby="lab-rules-title" className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 id="lab-rules-title" className="text-base font-semibold">
                Rules{' '}
                <span className="text-sm font-normal text-muted-foreground" data-testid="lab-rules-note">
                  ({rulesHeadingNote(draft.rules, detectors)})
                </span>
              </h2>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={draft.rules.length >= MAX_RULES || detectors.length === 0}
                onClick={() => {
                  const detector = defaultDetector(detectors);
                  if (detector) update({ rules: [...draft.rules, newRule(detector)] });
                }}
              >
                <Plus aria-hidden="true" /> Add rule
              </Button>
            </div>
            <div className="grid gap-3 lg:grid-cols-2">
              {draft.rules.map((rule, i) => (
                <LabRuleEditor
                  key={rule.key}
                  index={i}
                  rule={rule}
                  detectors={detectors}
                  canRemove={draft.rules.length > 1}
                  onChange={(next) => update({ rules: draft.rules.map((r) => (r.key === rule.key ? next : r)) })}
                  onRemove={() => update({ rules: draft.rules.filter((r) => r.key !== rule.key) })}
                />
              ))}
            </div>
          </section>

          <section aria-labelledby="lab-portfolio-title" className="space-y-3">
            <h2 id="lab-portfolio-title" className="text-base font-semibold">
              Universe and portfolio
            </h2>
            <div className="flex flex-wrap items-start gap-4">
              <div className="space-y-1.5">
                <Label htmlFor="lab-index">Universe</Label>
                <Select
                  value={draft.index ?? ALL}
                  onValueChange={(value) => update({ index: value === ALL ? null : value })}
                >
                  <SelectTrigger id="lab-index" className="w-40">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value={ALL}>All tickers</SelectItem>
                    {indexes.map((index) => (
                      <SelectItem key={index.id} value={index.code}>
                        {index.code}
                      </SelectItem>
                    ))}
                    {draft.index && !indexes.some((index) => index.code === draft.index) ? (
                      <SelectItem value={draft.index}>{draft.index}</SelectItem>
                    ) : null}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="lab-start">From</Label>
                <Input
                  id="lab-start"
                  type="date"
                  className="w-40"
                  value={draft.start}
                  onChange={(e) => update({ start: e.target.value })}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="lab-end">To</Label>
                <Input
                  id="lab-end"
                  type="date"
                  className="w-40"
                  value={draft.end}
                  onChange={(e) => update({ end: e.target.value })}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="lab-horizon">Horizon</Label>
                <Select
                  value={String(draft.horizon)}
                  onValueChange={(value) => update({ horizon: Number(value) as LabHorizon })}
                >
                  <SelectTrigger id="lab-horizon" className="w-32">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {LAB_HORIZONS.map((h) => (
                      <SelectItem key={h} value={String(h)}>
                        +{h} days
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="lab-exit">Exit</Label>
                <Select value={draft.exit} onValueChange={(value) => update({ exit: value as LabDraft['exit'] })}>
                  <SelectTrigger id="lab-exit" className="w-64">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="invalidation">At invalidation or the horizon</SelectItem>
                    <SelectItem value="horizon">At the horizon only</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="lab-positions">Max positions</Label>
                <Input
                  id="lab-positions"
                  type="number"
                  inputMode="numeric"
                  min={1}
                  max={100}
                  className="w-28"
                  value={Number.isNaN(draft.maxPositions) ? '' : draft.maxPositions}
                  onChange={(e) => update({ maxPositions: e.target.valueAsNumber })}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="lab-seed">Tie-break seed</Label>
                <Input
                  id="lab-seed"
                  type="number"
                  inputMode="numeric"
                  min={0}
                  className="w-28"
                  value={Number.isNaN(draft.seed) ? '' : draft.seed}
                  onChange={(e) => update({ seed: e.target.valueAsNumber })}
                  aria-describedby="lab-seed-hint"
                />
                <p id="lab-seed-hint" className="text-[11px] text-muted-foreground">
                  Orders same-day signals
                </p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-6">
              <div className="flex items-center gap-2">
                <Switch
                  id="lab-one-per-ticker"
                  checked={draft.onePerTicker}
                  onCheckedChange={(checked) => update({ onePerTicker: checked })}
                />
                <Label htmlFor="lab-one-per-ticker">One position per ticker</Label>
              </div>
              <div className="flex items-center gap-2">
                <Switch
                  id="lab-split"
                  checked={draft.split}
                  onCheckedChange={(checked) => update({ split: checked })}
                  aria-describedby="lab-split-hint"
                />
                <Label htmlFor="lab-split">Dev/test split</Label>
                <span id="lab-split-hint" className="text-xs text-muted-foreground">
                  Also run signals to 2023 and from 2024 separately
                </span>
              </div>
              <div className="flex items-center gap-2">
                <span id="lab-tiers-label" className="text-sm font-medium">
                  Liquidity
                </span>
                <ToggleGroup
                  type="multiple"
                  variant="outline"
                  size="sm"
                  aria-labelledby="lab-tiers-label"
                  value={draft.liquidityTiers}
                  onValueChange={(value) => update({ liquidityTiers: value as LabTier[] })}
                >
                  {LAB_TIERS.map((tier) => (
                    <ToggleGroupItem key={tier} value={tier} aria-label={`${TIER_LABELS[tier]} liquidity`}>
                      {TIER_LABELS[tier]}
                    </ToggleGroupItem>
                  ))}
                </ToggleGroup>
                <span className="text-xs text-muted-foreground">{draft.liquidityTiers.length ? '' : 'All tiers'}</span>
              </div>
            </div>
          </section>

          {showErrors && errors.length > 0 ? (
            <ul role="alert" className="list-disc space-y-1 pl-5 text-sm text-destructive" data-testid="lab-errors">
              {errors.map((error) => (
                <li key={error}>{error}</li>
              ))}
            </ul>
          ) : null}

          <Button type="submit" disabled={run.isPending}>
            {run.isPending ? <Loader2 className="animate-spin" aria-hidden="true" /> : <Play aria-hidden="true" />}
            {run.isPending ? 'Running…' : 'Run audit'}
          </Button>
        </form>

        {run.isError ? <ErrorNotice title="The audit failed" message={labErrorMessage(run.error)} /> : null}

        {run.data ? <LabResults result={run.data.result} draft={run.data.draft} detectorName={detectorName} /> : null}
      </div>
    </ControlShell>
  );
}
