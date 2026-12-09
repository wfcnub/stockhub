'use client';

import { useCallback, useMemo } from 'react';
import { ArrowDownRight, ArrowUpRight, ChevronDown, ChevronRight } from 'lucide-react';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import { ResultsTable, type ResultsTableColumnDef } from '@/components/screener/ResultsTable';
import { ScreenerRowAuditPanel } from '@/components/screener/ScreenerRowAuditPanel';
import {
  ApplyButtons,
  FilterField,
  LiquidityField,
  LookbackSelect,
  NumberField,
  PageSizeSelect,
  SwitchField,
  SymbolCell,
} from '@/components/screener/ScreenerControls';
import { SignalBadge } from '@/components/screener/SignalBadge';
import { StatStrip } from '@/components/screener/StatStrip';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Separator } from '@/components/ui/separator';
import { CHART_DETECTOR_REGISTRY, type DetectorRegistryEntry } from '@/lib/chartPageState';
import { formatCompact, formatDecimal, formatNumber } from '@/lib/format';
import {
  formatCompactEdgeCell,
  getTriangleConfidenceTier,
  getTriangleVolumeTier,
  resolveStrategyMaturity,
  resolveStrategyTrackRecord,
} from '@/lib/signalAudit';
import {
  formatBreakoutDirection,
  formatTimestamp,
  formatTriangleType,
  normalizeIndexCode,
  toTriangleDirectionFilter,
  toTriangleStateFilter,
  toTriangleTypeFilter,
  type TriangleDirectionFilter,
  type TriangleStateFilter,
  type TriangleSummary,
  type TriangleTypeFilter,
} from '@/lib/screenerLogic';
import type { BreakoutDirection, TriangleScreenerItem } from '@/types';

export interface TriangleScreenerProps {
  detectors?: readonly DetectorRegistryEntry[];
  counts: TriangleSummary;
  rows: TriangleScreenerItem[];
  isLoading: boolean;
  isRefreshing: boolean;
  error: string | null;
  typeFilter: TriangleTypeFilter;
  onTypeFilterChange: (value: TriangleTypeFilter) => void;
  stateFilter: TriangleStateFilter;
  onStateFilterChange: (value: TriangleStateFilter) => void;
  directionFilter: TriangleDirectionFilter;
  onDirectionFilterChange: (value: TriangleDirectionFilter) => void;
  minConfidence: number;
  onMinConfidenceChange: (value: number) => void;
  lookbackDays: number;
  onLookbackDaysChange: (value: number) => void;
  minTradedValue: number | null;
  onMinTradedValueChange: (value: number | null) => void;
  itemsPerPage: number;
  onItemsPerPageChange: (value: number) => void;
  includePotential: boolean;
  onIncludePotentialChange: (checked: boolean) => void;
  includeBreakouts: boolean;
  onIncludeBreakoutsChange: (checked: boolean) => void;
  breakoutRelaxed: boolean;
  onBreakoutRelaxedChange: (checked: boolean) => void;
  lookbackBars: number;
  onLookbackBarsChange: (value: number) => void;
  pivotLeftWindow: number;
  onPivotLeftWindowChange: (value: number) => void;
  pivotRightWindow: number;
  onPivotRightWindowChange: (value: number) => void;
  indexCode: string;
  onIndexCodeChange: (value: string) => void;
  onReset: () => void;
  onApply: () => void;
  getTickerHref: (symbol: string) => string;
}

function DirectionCell({ direction }: { direction: BreakoutDirection | null }) {
  if (!direction) {
    return <span className="text-muted-foreground">-</span>;
  }

  const isBullish = direction === 'bullish';
  const Icon = isBullish ? ArrowUpRight : ArrowDownRight;
  return (
    <span className={`inline-flex items-center gap-1 font-medium ${isBullish ? 'text-positive' : 'text-negative'}`}>
      <Icon className="size-4" aria-hidden="true" />
      {formatBreakoutDirection(direction)}
    </span>
  );
}

export function TriangleScreener({
  detectors = CHART_DETECTOR_REGISTRY,
  counts,
  rows,
  isLoading,
  isRefreshing,
  error,
  typeFilter,
  onTypeFilterChange,
  stateFilter,
  onStateFilterChange,
  directionFilter,
  onDirectionFilterChange,
  minConfidence,
  onMinConfidenceChange,
  lookbackDays,
  onLookbackDaysChange,
  minTradedValue,
  onMinTradedValueChange,
  itemsPerPage,
  onItemsPerPageChange,
  includePotential,
  onIncludePotentialChange,
  includeBreakouts,
  onIncludeBreakoutsChange,
  breakoutRelaxed,
  onBreakoutRelaxedChange,
  lookbackBars,
  onLookbackBarsChange,
  pivotLeftWindow,
  onPivotLeftWindowChange,
  pivotRightWindow,
  onPivotRightWindowChange,
  indexCode,
  onIndexCodeChange,
  onReset,
  onApply,
  getTickerHref,
}: TriangleScreenerProps) {
  const columns = useMemo<ResultsTableColumnDef<TriangleScreenerItem>[]>(
    () => [
      {
        id: 'signal_date',
        header: 'Signal date',
        cell: ({ row }) => (
          <span className="text-muted-foreground tabular-nums">{formatTimestamp(row.original.signal_timestamp)}</span>
        ),
      },
      {
        id: 'symbol',
        header: 'Symbol',
        cell: ({ row }) => (
          <SymbolCell symbol={row.original.symbol} name={row.original.name} href={getTickerHref(row.original.symbol)} />
        ),
      },
      {
        id: 'triangle_type',
        header: 'Type',
        cell: ({ row }) => <SignalBadge>{formatTriangleType(row.original.triangle_type)}</SignalBadge>,
      },
      {
        id: 'state',
        header: 'State',
        cell: ({ row }) => (
          <SignalBadge color={row.original.state === 'potential' ? 'var(--signal-pending)' : undefined}>
            {row.original.state}
          </SignalBadge>
        ),
      },
      {
        id: 'direction',
        header: 'Direction',
        cell: ({ row }) => <DirectionCell direction={row.original.breakout_direction} />,
      },
      {
        id: 'confidence',
        header: 'Confidence',
        cell: ({ row }) => (
          <span className="tabular-nums">
            <span className="font-semibold tabular-nums">{formatNumber(row.original.confidence_score, 1)}</span>{' '}
            <span className="text-muted-foreground capitalize">{row.original.confidence_level}</span>
          </span>
        ),
      },
      {
        id: 'touches',
        header: 'Touches U/L/T',
        cell: ({ row }) => (
          <span className="text-muted-foreground tabular-nums">
            {row.original.upper_touch_count} / {row.original.lower_touch_count} / {row.original.total_touch_count}
          </span>
        ),
      },
      {
        id: 'breakout_closes',
        header: 'Breakout closes',
        cell: ({ row }) => <span className="tabular-nums">{row.original.breakout_close_count}</span>,
      },
      {
        id: 'volume_ratio',
        header: 'Volume ratio',
        cell: ({ row }) => (
          <span className="tabular-nums">
            {row.original.volume_ratio !== null ? formatDecimal(row.original.volume_ratio) : '-'}
          </span>
        ),
      },
      {
        id: 'avg_traded_value_20d',
        header: '20d avg value',
        cell: ({ row }) => (
          <span className="text-muted-foreground tabular-nums">{formatCompact(row.original.avg_traded_value_20d)}</span>
        ),
      },
      {
        id: 'edge',
        header: 'Edge (+20d)',
        cell: ({ row }) => {
          const strategyId = row.original.breakout_direction === 'bearish' ? 'BREAKOUT_BEARISH' : 'BREAKOUT_BULLISH';
          const stats = resolveStrategyTrackRecord(detectors, 'triangle', strategyId, 20);
          const edge = formatCompactEdgeCell(stats);
          const expanded = row.getIsExpanded();
          return (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="h-8 gap-1.5 px-2 text-left font-normal"
              aria-expanded={expanded}
              aria-label={`Inspect historical edge for ${row.original.symbol}`}
              onClick={row.getToggleExpandedHandler()}
            >
              {expanded ? (
                <ChevronDown className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
              ) : (
                <ChevronRight className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
              )}
              <span className="flex flex-col leading-tight tabular-nums">
                <span
                  className={
                    edge.verdict === 'negative'
                      ? 'text-xs font-medium text-negative'
                      : edge.verdict === 'positive'
                        ? 'text-xs font-medium text-positive'
                        : 'text-xs font-medium text-foreground'
                  }
                >
                  {edge.primary}
                </span>
                <span className="text-[10px] text-muted-foreground">{edge.secondary}</span>
              </span>
            </Button>
          );
        },
      },
      {
        id: 'action',
        header: 'Action',
        cell: ({ row }) => <span className="whitespace-normal text-muted-foreground">{row.original.action}</span>,
      },
    ],
    [detectors, getTickerHref],
  );

  const renderExpandedRow = useCallback(
    (item: TriangleScreenerItem) => {
      const strategyId = item.breakout_direction === 'bearish' ? 'BREAKOUT_BEARISH' : 'BREAKOUT_BULLISH';
      const maturity = resolveStrategyMaturity(detectors, 'triangle', strategyId);
      const trackRecord = resolveStrategyTrackRecord(detectors, 'triangle', strategyId, 20);
      const baseHref = getTickerHref(item.symbol);
      const sep = baseHref.includes('?') ? '&' : '?';
      return (
        <ScreenerRowAuditPanel
          symbol={item.symbol}
          detectorId="triangle"
          strategyLabel={`${formatTriangleType(item.triangle_type)} ${item.state}`}
          maturity={maturity}
          strategyTrackRecord={trackRecord}
          summaryParams={{
            detector_id: 'triangle',
            direction: item.breakout_direction ?? undefined,
            confidence_tier: getTriangleConfidenceTier(item.confidence_score),
            volume_tier: getTriangleVolumeTier(item.volume_ratio),
          }}
          auditHref={`${baseHref}${sep}hist=triangle&horizon=20`}
        />
      );
    },
    [detectors, getTickerHref],
  );

  return (
    <>
      <StatStrip
        isLoading={isLoading}
        items={[
          { label: 'Potential', value: counts.potential, color: 'var(--signal-pending)' },
          { label: 'Breakouts', value: counts.breakout },
          { label: 'Bullish breakouts', value: counts.bullish, color: 'var(--positive)' },
          { label: 'Bearish breakouts', value: counts.bearish, color: 'var(--negative)' },
          { label: 'High confidence', value: counts.highConfidence },
        ]}
      />

      <Card className="min-h-[16.5rem] gap-6 px-5 py-5 animate-in fade-in-0 duration-150 ease-out">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-6">
          <FilterField label="Triangle type" htmlFor="triangleTypeFilter">
            <Select value={typeFilter} onValueChange={(value) => onTypeFilterChange(toTriangleTypeFilter(value))}>
              <SelectTrigger id="triangleTypeFilter" className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All types</SelectItem>
                <SelectItem value="symmetrical">Symmetrical</SelectItem>
                <SelectItem value="ascending">Ascending</SelectItem>
                <SelectItem value="descending">Descending</SelectItem>
              </SelectContent>
            </Select>
          </FilterField>
          <FilterField label="State" htmlFor="triangleStateFilter">
            <Select value={stateFilter} onValueChange={(value) => onStateFilterChange(toTriangleStateFilter(value))}>
              <SelectTrigger id="triangleStateFilter" className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All states</SelectItem>
                <SelectItem value="potential">Potential</SelectItem>
                <SelectItem value="breakout">Breakout</SelectItem>
              </SelectContent>
            </Select>
          </FilterField>
          <FilterField label="Direction" htmlFor="triangleDirectionFilter">
            <Select
              value={directionFilter}
              onValueChange={(value) => onDirectionFilterChange(toTriangleDirectionFilter(value))}
            >
              <SelectTrigger id="triangleDirectionFilter" className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All directions</SelectItem>
                <SelectItem value="bullish">Bullish</SelectItem>
                <SelectItem value="bearish">Bearish</SelectItem>
              </SelectContent>
            </Select>
          </FilterField>
          <NumberField
            id="triangleMinConfidence"
            label="Min confidence"
            min={0}
            max={100}
            value={minConfidence}
            onChange={onMinConfidenceChange}
          />
          <LookbackSelect value={lookbackDays} onChange={onLookbackDaysChange} />
          <PageSizeSelect value={itemsPerPage} onChange={onItemsPerPageChange} />
        </div>

        <div className="flex flex-wrap gap-x-8 gap-y-3">
          <SwitchField
            id="triangleIncludePotential"
            label="Include potential"
            checked={includePotential}
            onCheckedChange={onIncludePotentialChange}
          />
          <SwitchField
            id="triangleIncludeBreakouts"
            label="Include breakouts"
            checked={includeBreakouts}
            onCheckedChange={onIncludeBreakoutsChange}
          />
          <SwitchField
            id="triangleBreakoutRelaxed"
            label="Relaxed breakout rule"
            checked={breakoutRelaxed}
            onCheckedChange={onBreakoutRelaxedChange}
          />
        </div>

        <Separator />

        <fieldset className="space-y-3">
          <legend className="text-sm font-semibold">Detection settings</legend>
          <p className="text-xs text-muted-foreground">
            Narrow windows find more triangles; wide windows are stricter.
          </p>
          <div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-6">
            <NumberField
              id="triangleLookback"
              label="Lookback bars"
              min={30}
              max={180}
              value={lookbackBars}
              onChange={onLookbackBarsChange}
            />
            <NumberField
              id="trianglePivotLeft"
              label="Pivot left"
              min={1}
              max={10}
              value={pivotLeftWindow}
              onChange={onPivotLeftWindowChange}
            />
            <NumberField
              id="trianglePivotRight"
              label="Pivot right"
              min={0}
              max={10}
              value={pivotRightWindow}
              onChange={onPivotRightWindowChange}
            />
            <FilterField label="Index code" htmlFor="triangleIndexCode">
              <Input
                id="triangleIndexCode"
                value={indexCode}
                onChange={(e) => onIndexCodeChange(normalizeIndexCode(e.target.value))}
                placeholder="Any"
                className="uppercase"
              />
            </FilterField>
            <LiquidityField value={minTradedValue} onChange={onMinTradedValueChange} />
            <ApplyButtons onReset={onReset} onApply={onApply} isRefreshing={isRefreshing} />
          </div>
        </fieldset>
      </Card>

      {error ? <ErrorNotice title="Failed to load signals" message={error} /> : null}

      <Card className="gap-0 py-0">
        <ResultsTable
          columns={columns}
          rows={rows}
          getRowId={(item) =>
            `${item.symbol}-${item.triangle_type}-${item.state}-${item.signal_timestamp}-${item.confidence_score}`
          }
          isLoading={isLoading}
          loadingLabel="Loading triangle signals..."
          emptyMessage="No triangle signals match this filter."
          renderExpandedRow={renderExpandedRow}
        />
      </Card>
    </>
  );
}
