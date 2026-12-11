'use client';

import { History, Layers, SlidersHorizontal } from 'lucide-react';
import type { MACDMovingAverageType, TimeRangeValue } from '@/types';
import { MA_PERIOD_OPTIONS, TIME_RANGES } from '@/types';
import {
  CHART_DETECTOR_REGISTRY,
  DEFAULT_MA_PERIODS,
  type DetectorId,
  type DetectorRegistryEntry,
  toggleDetector,
  toggleMaPeriod,
} from '@/lib/chartPageState';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { Separator } from '@/components/ui/separator';
import { Switch } from '@/components/ui/switch';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';

export interface DivergenceOverlayOptions {
  showEmerging: boolean;
  showHistorical: boolean;
  showInvalidated: boolean;
}

export interface ChartToolbarProps {
  detectors?: readonly DetectorRegistryEntry[];
  selectedRange: TimeRangeValue;
  selectedMA: number[];
  showRsi: boolean;
  showMacd: boolean;
  macdType: MACDMovingAverageType;
  overlays: DetectorId[];
  /** Dividend and split markers (#149); the switch shows only with `onShowEventsChange`. */
  showEvents?: boolean;
  /** Earnings and central-bank meeting markers (#283); the switch shows only with `onShowCalendarChange`. */
  showCalendar?: boolean;
  histLayers: DetectorId[];
  auditOpen: boolean;
  divergenceOptions: DivergenceOverlayOptions;
  onRangeChange: (range: TimeRangeValue) => void;
  onMAChange: (periods: number[]) => void;
  onShowRsiChange: (checked: boolean) => void;
  onShowMacdChange: (checked: boolean) => void;
  onMacdTypeChange: (mode: MACDMovingAverageType) => void;
  onOverlaysChange: (next: DetectorId[]) => void;
  onShowEventsChange?: (checked: boolean) => void;
  onShowCalendarChange?: (checked: boolean) => void;
  onDivergenceOptionsChange: (next: DivergenceOverlayOptions) => void;
  onAuditOpenChange: (open: boolean) => void;
}

export function ChartToolbar({
  detectors = CHART_DETECTOR_REGISTRY,
  selectedRange,
  selectedMA,
  showRsi,
  showMacd,
  macdType,
  overlays,
  showEvents = false,
  showCalendar = false,
  histLayers,
  auditOpen,
  divergenceOptions,
  onRangeChange,
  onMAChange,
  onShowRsiChange,
  onShowMacdChange,
  onMacdTypeChange,
  onOverlaysChange,
  onShowEventsChange,
  onShowCalendarChange,
  onDivergenceOptionsChange,
  onAuditOpenChange,
}: ChartToolbarProps) {
  const activeIndicatorCount = selectedMA.length + (showRsi ? 1 : 0) + (showMacd ? 1 : 0);
  const hasDivergenceOverlay = overlays.includes('divergence');
  const activeOverlayCount = overlays.length + (showEvents ? 1 : 0) + (showCalendar ? 1 : 0);

  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <ToggleGroup
        type="single"
        spacing={1}
        value={selectedRange}
        onValueChange={(value) => value && onRangeChange(value as TimeRangeValue)}
        aria-label="Time range"
      >
        {TIME_RANGES.map((range) => (
          <ToggleGroupItem key={range.value} value={range.value} className="h-8 px-2.5 text-xs font-semibold">
            {range.label}
          </ToggleGroupItem>
        ))}
      </ToggleGroup>

      <div className="flex flex-wrap items-center gap-2">
        <Popover>
          <PopoverTrigger asChild>
            <Button variant="outline" size="sm" className="h-8 gap-1.5 px-2.5 text-xs font-semibold">
              <SlidersHorizontal className="size-3.5" aria-hidden="true" />
              Indicators
              <Badge
                variant={activeIndicatorCount > 0 ? 'secondary' : 'outline'}
                className="h-4.5 min-w-5 justify-center px-1 text-[10px] tabular-nums"
              >
                {activeIndicatorCount}
              </Badge>
            </Button>
          </PopoverTrigger>
          <PopoverContent align="end" className="w-80 space-y-4">
            <div className="space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">
                  Moving averages
                </span>
                <div className="flex items-center gap-2 text-xs">
                  <button
                    type="button"
                    className="text-muted-foreground hover:text-foreground transition-colors"
                    onClick={() => onMAChange([...DEFAULT_MA_PERIODS])}
                  >
                    All
                  </button>
                  <span className="text-border">/</span>
                  <button
                    type="button"
                    className="text-muted-foreground hover:text-foreground transition-colors"
                    onClick={() => onMAChange([])}
                  >
                    None
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-1.5">
                {MA_PERIOD_OPTIONS.map((ma) => {
                  const active = selectedMA.includes(ma.value);
                  return (
                    <Button
                      key={ma.value}
                      type="button"
                      variant={active ? 'secondary' : 'outline'}
                      size="sm"
                      aria-pressed={active}
                      className="h-8 justify-start gap-1.5 px-2.5 text-xs font-medium"
                      onClick={() => onMAChange(toggleMaPeriod(selectedMA, ma.value))}
                    >
                      <span
                        aria-hidden="true"
                        className="size-2 shrink-0 rounded-full"
                        style={{ backgroundColor: `var(--ma-${ma.value})` }}
                      />
                      {ma.label}
                    </Button>
                  );
                })}
              </div>
            </div>

            <Separator />

            <div className="space-y-3">
              <div className="flex items-center justify-between gap-3">
                <Label htmlFor="indicator-rsi" className="text-xs font-medium">
                  RSI 14 pane
                </Label>
                <Switch id="indicator-rsi" checked={showRsi} onCheckedChange={onShowRsiChange} />
              </div>

              <div className="flex items-center justify-between gap-3">
                <Label htmlFor="indicator-macd" className="text-xs font-medium">
                  MACD momentum pane
                </Label>
                <Switch id="indicator-macd" checked={showMacd} onCheckedChange={onShowMacdChange} />
              </div>

              {showMacd ? (
                <div className="flex items-center justify-between gap-3 pt-0.5">
                  <span id="toolbar-macd-mode" className="text-xs text-muted-foreground">
                    MACD average
                  </span>
                  <ToggleGroup
                    type="single"
                    spacing={1}
                    value={macdType}
                    onValueChange={(value) => value && onMacdTypeChange(value as MACDMovingAverageType)}
                    aria-labelledby="toolbar-macd-mode"
                  >
                    {(['sma', 'ema'] as const).map((mode) => (
                      <ToggleGroupItem key={mode} value={mode} className="h-7 px-2.5 text-xs font-semibold uppercase">
                        {mode}
                      </ToggleGroupItem>
                    ))}
                  </ToggleGroup>
                </div>
              ) : null}
            </div>
          </PopoverContent>
        </Popover>

        <Popover>
          <PopoverTrigger asChild>
            <Button variant="outline" size="sm" className="h-8 gap-1.5 px-2.5 text-xs font-semibold">
              <Layers className="size-3.5" aria-hidden="true" />
              Overlays
              <Badge
                variant={activeOverlayCount > 0 ? 'secondary' : 'outline'}
                className="h-4.5 min-w-5 justify-center px-1 text-[10px] tabular-nums"
              >
                {activeOverlayCount}
              </Badge>
            </Button>
          </PopoverTrigger>
          <PopoverContent align="end" className="w-80 space-y-4">
            <div className="space-y-3">
              <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">
                Live signal overlays
              </div>
              {detectors.map((detector) => {
                const checked = overlays.includes(detector.id);
                return (
                  <div key={detector.id} className="flex items-start justify-between gap-3">
                    <div className="space-y-0.5">
                      <Label htmlFor={`overlay-${detector.id}`} className="text-xs font-medium">
                        {detector.label}
                      </Label>
                      <p className="text-[11px] text-muted-foreground leading-snug">{detector.description}</p>
                    </div>
                    <Switch
                      id={`overlay-${detector.id}`}
                      checked={checked}
                      onCheckedChange={() => onOverlaysChange(toggleDetector(overlays, detector.id, detectors))}
                    />
                  </div>
                );
              })}
            </div>

            {onShowEventsChange || onShowCalendarChange ? (
              <>
                <Separator />
                <div className="space-y-3">
                  <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">
                    Chart events
                  </div>
                  {onShowEventsChange ? (
                    <div className="flex items-start justify-between gap-3">
                      <div className="space-y-0.5">
                        <Label htmlFor="overlay-events" className="text-xs font-medium">
                          Dividends and splits
                        </Label>
                        <p className="text-[11px] text-muted-foreground leading-snug">
                          D marks an ex-dividend date, S a stock split.
                        </p>
                      </div>
                      <Switch id="overlay-events" checked={showEvents} onCheckedChange={onShowEventsChange} />
                    </div>
                  ) : null}
                  {onShowCalendarChange ? (
                    <div className="flex items-start justify-between gap-3">
                      <div className="space-y-0.5">
                        <Label htmlFor="overlay-calendar" className="text-xs font-medium">
                          Earnings and central bank meetings
                        </Label>
                        <p className="text-[11px] text-muted-foreground leading-snug">
                          E marks an earnings date; F, J and B the decision day of a Fed (FOMC), Bank of Japan or Bank
                          Indonesia meeting. Display only.
                        </p>
                      </div>
                      <Switch id="overlay-calendar" checked={showCalendar} onCheckedChange={onShowCalendarChange} />
                    </div>
                  ) : null}
                </div>
              </>
            ) : null}

            {hasDivergenceOverlay ? (
              <>
                <Separator />
                <div className="space-y-2.5">
                  <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">
                    Divergence filters
                  </div>
                  <div className="flex items-center justify-between gap-3">
                    <Label htmlFor="div-emerging" className="text-xs">
                      Show emerging
                    </Label>
                    <Switch
                      id="div-emerging"
                      checked={divergenceOptions.showEmerging}
                      onCheckedChange={(checked) =>
                        onDivergenceOptionsChange({ ...divergenceOptions, showEmerging: checked })
                      }
                    />
                  </div>
                  <div className="flex items-center justify-between gap-3">
                    <Label htmlFor="div-historical" className="text-xs">
                      Show historical (60+ bars)
                    </Label>
                    <Switch
                      id="div-historical"
                      checked={divergenceOptions.showHistorical}
                      onCheckedChange={(checked) =>
                        onDivergenceOptionsChange({ ...divergenceOptions, showHistorical: checked })
                      }
                    />
                  </div>
                  <div className="flex items-center justify-between gap-3">
                    <Label htmlFor="div-invalidated" className="text-xs">
                      Show invalidated
                    </Label>
                    <Switch
                      id="div-invalidated"
                      checked={divergenceOptions.showInvalidated}
                      onCheckedChange={(checked) =>
                        onDivergenceOptionsChange({ ...divergenceOptions, showInvalidated: checked })
                      }
                    />
                  </div>
                </div>
              </>
            ) : null}
          </PopoverContent>
        </Popover>

        <Button
          type="button"
          variant={auditOpen ? 'secondary' : 'outline'}
          size="sm"
          aria-expanded={auditOpen}
          className="h-8 gap-1.5 px-2.5 text-xs font-semibold"
          onClick={() => onAuditOpenChange(!auditOpen)}
        >
          <History className="size-3.5" aria-hidden="true" />
          Audit
          <Badge
            variant={histLayers.length > 0 ? 'secondary' : 'outline'}
            className="h-4.5 min-w-5 justify-center px-1 text-[10px] tabular-nums"
          >
            {histLayers.length}
          </Badge>
        </Button>
      </div>
    </div>
  );
}
