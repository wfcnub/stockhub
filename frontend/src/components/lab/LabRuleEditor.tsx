'use client';

import { Trash2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { formatStrategyLabel } from '@/lib/signalAudit';
import type { LabDirection, LabRuleDraft } from '@/lib/strategyLab';
import type { DetectorRegistryItem } from '@/types';

const ANY = '__any__';

interface LabRuleEditorProps {
  index: number;
  rule: LabRuleDraft;
  detectors: readonly DetectorRegistryItem[];
  canRemove: boolean;
  onChange: (rule: LabRuleDraft) => void;
  onRemove: () => void;
}

export function LabRuleEditor({ index, rule, detectors, canRemove, onChange, onRemove }: LabRuleEditorProps) {
  const detector = detectors.find((d) => d.id === rule.detectorId);
  const subTypes = detector?.sub_types ?? [];
  const directions = detector?.directions ?? [];
  const prefix = `lab-rule-${rule.key}`;

  return (
    <div
      role="group"
      aria-labelledby={`${prefix}-title`}
      className="space-y-3 rounded-lg border p-4"
      data-testid="lab-rule"
    >
      <div className="flex items-center justify-between gap-2">
        <h3 id={`${prefix}-title`} className="text-sm font-semibold">
          Rule {index + 1}
        </h3>
        {canRemove ? (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="size-8"
            aria-label={`Remove rule ${index + 1}`}
            onClick={onRemove}
          >
            <Trash2 aria-hidden="true" />
          </Button>
        ) : null}
      </div>

      <div className="flex flex-wrap items-end gap-4">
        <div className="space-y-1.5">
          <Label htmlFor={`${prefix}-detector`}>Detector</Label>
          <Select
            value={rule.detectorId}
            onValueChange={(value) => {
              const next = detectors.find((d) => d.id === value);
              onChange({
                ...rule,
                detectorId: value,
                subTypes: [],
                direction: next?.directions.includes('bullish') ? 'bullish' : null,
              });
            }}
          >
            <SelectTrigger id={`${prefix}-detector`} className="w-56">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {detectors.map((d) => (
                <SelectItem key={d.id} value={d.id}>
                  {d.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor={`${prefix}-direction`}>Direction</Label>
          <Select
            value={rule.direction ?? ANY}
            onValueChange={(value) => onChange({ ...rule, direction: value === ANY ? null : (value as LabDirection) })}
          >
            <SelectTrigger id={`${prefix}-direction`} className="w-44">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {directions.includes('bullish') ? <SelectItem value="bullish">Bullish only</SelectItem> : null}
              {directions.includes('bearish') ? <SelectItem value="bearish">Bearish only (short)</SelectItem> : null}
              <SelectItem value={ANY}>Both directions</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>

      {subTypes.length > 1 ? (
        <div className="space-y-1.5">
          <span id={`${prefix}-subtypes`} className="text-sm font-medium">
            Sub-types <span className="font-normal text-muted-foreground">(none picked means all)</span>
          </span>
          <ToggleGroup
            type="multiple"
            variant="outline"
            value={rule.subTypes}
            onValueChange={(value) => onChange({ ...rule, subTypes: value })}
            aria-labelledby={`${prefix}-subtypes`}
            className="flex-wrap"
          >
            {subTypes.map((subType) => (
              <ToggleGroupItem key={subType} value={subType} className="h-8 px-3 text-xs">
                {formatStrategyLabel(subType)}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
        </div>
      ) : null}

      {rule.direction === 'bearish' || (rule.direction === null && directions.includes('bearish')) ? (
        <p className="text-xs text-muted-foreground">
          Bearish signals are simulated as shorts. Most IDX names cannot be shorted by retail accounts.
        </p>
      ) : null}
    </div>
  );
}
