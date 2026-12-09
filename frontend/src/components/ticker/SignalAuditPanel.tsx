'use client';

import { X } from 'lucide-react';
import {
  CHART_DETECTOR_REGISTRY,
  SIGNAL_AUDIT_HORIZONS,
  type DetectorId,
  type SignalAuditHorizon,
  toggleDetector,
} from '@/lib/chartPageState';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Separator } from '@/components/ui/separator';
import { Switch } from '@/components/ui/switch';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';

export interface SignalAuditPanelProps {
  symbol: string;
  histLayers: DetectorId[];
  horizon: SignalAuditHorizon;
  selectedSignalId: string | null;
  onHistLayersChange: (next: DetectorId[]) => void;
  onHorizonChange: (horizon: SignalAuditHorizon) => void;
  onClearSelectedSignal: () => void;
  onClose?: () => void;
}

export function SignalAuditPanel({
  symbol,
  histLayers,
  horizon,
  selectedSignalId,
  onHistLayersChange,
  onHorizonChange,
  onClearSelectedSignal,
  onClose,
}: SignalAuditPanelProps) {
  return (
    <div className="flex h-full flex-col gap-4">
      <div className="flex items-start justify-between gap-2">
        <div className="space-y-0.5">
          <h3 className="text-sm font-semibold">Signal Audit</h3>
          <p className="text-xs text-muted-foreground">Historical layers and forward outcomes for {symbol}.</p>
        </div>
        {onClose ? (
          <Button type="button" variant="ghost" size="icon-sm" onClick={onClose} aria-label="Close Signal Audit panel">
            <X className="size-4" />
          </Button>
        ) : null}
      </div>

      <Separator />

      <div className="space-y-3">
        <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">
          Historical signal layers
        </div>
        {CHART_DETECTOR_REGISTRY.map((detector) => {
          const checked = histLayers.includes(detector.id);
          return (
            <div key={detector.id} className="flex items-start justify-between gap-3">
              <div className="space-y-0.5">
                <Label htmlFor={`audit-hist-${detector.id}`} className="text-xs font-medium">
                  {detector.label}
                </Label>
                <p className="text-[11px] text-muted-foreground leading-snug">{detector.description}</p>
              </div>
              <Switch
                id={`audit-hist-${detector.id}`}
                checked={checked}
                onCheckedChange={() => onHistLayersChange(toggleDetector(histLayers, detector.id))}
              />
            </div>
          );
        })}
      </div>

      <Separator />

      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <span
            id="audit-horizon-label"
            className="text-xs font-semibold text-muted-foreground uppercase tracking-wide"
          >
            Outcome horizon
          </span>
          <Badge variant="outline" className="text-[10px] tabular-nums">
            +{horizon}d
          </Badge>
        </div>
        <ToggleGroup
          type="single"
          spacing={1}
          value={String(horizon)}
          onValueChange={(value) => {
            if (!value) return;
            const parsed = Number(value) as SignalAuditHorizon;
            if (SIGNAL_AUDIT_HORIZONS.includes(parsed)) {
              onHorizonChange(parsed);
            }
          }}
          aria-labelledby="audit-horizon-label"
          className="w-full"
        >
          {SIGNAL_AUDIT_HORIZONS.map((days) => (
            <ToggleGroupItem key={days} value={String(days)} className="h-8 flex-1 text-xs font-semibold tabular-nums">
              +{days}d
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      </div>

      <Separator />

      <div className="space-y-2 rounded-lg border border-dashed bg-muted/20 p-3 text-xs text-muted-foreground">
        <div className="flex items-center justify-between gap-2">
          <span className="font-medium text-foreground">Win rate &amp; outcomes</span>
          <Badge variant="secondary" className="text-[10px]">
            Pending API
          </Badge>
        </div>
        {histLayers.length === 0 ? (
          <p className="leading-relaxed">
            Toggle a detector above to inspect past occurrences, hit/miss/invalidated outcomes, and net vs raw returns
            at +{horizon}d once signal history data is connected.
          </p>
        ) : (
          <p className="leading-relaxed">
            {histLayers.length} {histLayers.length === 1 ? 'layer' : 'layers'} armed at +{horizon}d. Historical markers
            and win-rate stats will populate automatically when the signal history API connects.
          </p>
        )}
        {selectedSignalId ? (
          <div className="flex items-center justify-between pt-1">
            <span className="truncate font-mono text-[11px]">Pinned: {selectedSignalId}</span>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="h-6 px-2 text-[11px]"
              onClick={onClearSelectedSignal}
            >
              Clear
            </Button>
          </div>
        ) : null}
      </div>
    </div>
  );
}
