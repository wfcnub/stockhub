'use client';

import { useCallback, useMemo } from 'react';
import { ArrowDownRight, ArrowUpRight } from 'lucide-react';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import { EdgeCell } from '@/components/screener/EdgeCell';
import { PhoneFilterSection } from '@/components/screener/PhoneFilters';
import { SignalResultCard } from '@/components/screener/ResultCard';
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
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Separator } from '@/components/ui/separator';
import { CHART_DETECTOR_REGISTRY, type DetectorRegistryEntry } from '@/lib/chartPageState';
import { Amount } from '@/components/screener/AmountCurrency';
import { isoDateFromUnix } from '@/lib/journal';
import { formatDecimal, formatInteger, formatNumber } from '@/lib/format';
import {
  NOTHING_ACTIONABLE_DETAIL,
  NO_ACTIONABLE_TRIANGLE_HEADING,
  getTriangleConfidenceTier,
  getTriangleVolumeTier,
  resolveTickerEdgeStatus,
  resolveStrategyMaturity,
  resolveStrategyTrackRecord,
} from '@/lib/signalAudit';
import {
  TRIANGLE_SCREENER_LIMIT,
  formatBreakoutDirection,
  formatTimestamp,
  formatTriangleType,
  normalizeIndexCode,
  toTriangleDirectionFilter,
  toTriangleStateFilter,
  toTriangleTypeFilter,
  triangleStrategyId,
  type ScreenerTicker,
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
  actionableOnly?: boolean;
  isLoading: boolean;
  isRefreshing: boolean;
  /** On a phone the counts and filters show only while the Filters button is on (#362). */
  filtersOpen?: boolean;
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
  /** Currency of the min traded value input for the selected market (#148). */
  liquidity?: { currency: string; mixed: boolean };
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
  /** True when the API returned `TRIANGLE_SCREENER_LIMIT` rows and results may be truncated (#362). */
  isTruncated?: boolean;
  onReset: () => void;
  onApply: () => void;
  getTickerHref: (ticker: ScreenerTicker) => string;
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
  actionableOnly = false,
  isLoading,
  isRefreshing,
  filtersOpen = false,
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
  liquidity,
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
  isTruncated = false,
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
          <SymbolCell
            symbol={row.original.symbol}
            name={row.original.name}
            exchange={row.original.exchange}
            href={getTickerHref(row.original)}
          />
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
          <span className="text-muted-foreground tabular-nums">
            <Amount value={row.original.avg_traded_value_20d} currency={row.original.currency} />
          </span>
        ),
      },
      {
        id: 'edge',
        header: 'Edge (+20d)',
        cell: ({ row }) => {
          const strategyId = triangleStrategyId(row.original);
          return (
            <EdgeCell
              symbol={row.original.symbol}
              stats={resolveStrategyTrackRecord(detectors, 'triangle', strategyId, 20)}
              edgeStatus={resolveTickerEdgeStatus(row.original.edge_status)}
              rating={row.original}
              direction={row.original.breakout_direction}
              expectancyPct={row.original.expectancy_pct ?? null}
              expanded={row.getIsExpanded()}
              onToggle={row.getToggleExpandedHandler()}
            />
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
      const strategyId = triangleStrategyId(item);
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
          edgeStatus={resolveTickerEdgeStatus(item.edge_status)}
          rating={item}
          direction={item.breakout_direction}
          expectancyPct={item.expectancy_pct ?? null}
          strategyTrackRecord={trackRecord}
          summaryParams={{
            detector_id: 'triangle',
            direction: item.breakout_direction ?? undefined,
            confidence_tier: getTriangleConfidenceTier(item.confidence_score),
            volume_tier: getTriangleVolumeTier(item.volume_ratio),
          }}
          auditHref={`${baseHref}${sep}hist=triangle&horizon=20`}
          paperTrade={
            item.breakout_direction
              ? {
                  symbol: item.symbol,
                  detector: 'Triangle',
                  subType: `${formatTriangleType(item.triangle_type)} ${item.state}`,
                  signalDate: isoDateFromUnix(item.signal_timestamp),
                  direction: item.breakout_direction,
                  stopPrice: item.invalidation_level,
                }
              : null
          }
        />
      );
    },
    [detectors, getTickerHref],
  );

  const renderCard = useCallback(
    (item: TriangleScreenerItem, card: { expanded: boolean; onToggle: () => void }) => (
      <SignalResultCard
        {...card}
        item={item}
        href={getTickerHref(item)}
        direction={item.breakout_direction}
        signal={
          <>
            <SignalBadge>{formatTriangleType(item.triangle_type)}</SignalBadge>
            <SignalBadge color={item.state === 'potential' ? 'var(--signal-pending)' : undefined}>
              {item.state}
            </SignalBadge>
            {item.breakout_direction ? <DirectionCell direction={item.breakout_direction} /> : null}
          </>
        }
        details={[
          {
            label: 'Confidence',
            value: `${formatNumber(item.confidence_score, 1)} ${item.confidence_level}`,
          },
          {
            label: 'Touches U/L/T',
            value: `${item.upper_touch_count} / ${item.lower_touch_count} / ${item.total_touch_count}`,
          },
          { label: 'Breakout closes', value: item.breakout_close_count },
          { label: 'Volume ratio', value: item.volume_ratio !== null ? formatDecimal(item.volume_ratio) : '-' },
          { label: 'Action', value: item.action },
        ]}
      >
        {renderExpandedRow(item)}
      </SignalResultCard>
    ),
    [getTickerHref, renderExpandedRow],
  );

  return (
    <>
      <PhoneFilterSection id="screener-mode-filters" open={filtersOpen}>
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

          <LiquidityField
            value={minTradedValue}
            onChange={onMinTradedValueChange}
            currency={liquidity?.currency}
            mixed={liquidity?.mixed}
          />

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
            <div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-5">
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
              <ApplyButtons onReset={onReset} onApply={onApply} isRefreshing={isRefreshing} />
            </div>
          </fieldset>
        </Card>
      </PhoneFilterSection>

      {error ? <ErrorNotice title="Failed to load signals" message={error} /> : null}

      {actionableOnly && !isLoading && !error && rows.length === 0 ? (
        <div
          role="status"
          data-testid="screener-nothing-actionable"
          className="rounded-lg border border-dashed bg-muted/20 p-4 text-sm"
        >
          <p className="font-semibold text-foreground">{NO_ACTIONABLE_TRIANGLE_HEADING}</p>
          <p className="mt-1 text-xs text-muted-foreground">{NOTHING_ACTIONABLE_DETAIL}</p>
        </div>
      ) : null}

      {!error && isTruncated ? (
        <p
          role="status"
          data-testid="triangle-limit-notice"
          className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-sm text-amber-900 dark:text-amber-200"
        >
          The search stopped at {formatInteger(TRIANGLE_SCREENER_LIMIT)} triangle results. Narrow the market, index,
          lookback, or signal filters to see the rest.
        </p>
      ) : null}

      <ResultsTable
        columns={columns}
        rows={rows}
        getRowId={(item) =>
          `${item.symbol}-${item.triangle_type}-${item.state}-${item.signal_timestamp}-${item.confidence_score}`
        }
        isLoading={isLoading}
        loadingLabel="Loading triangle signals..."
        emptyMessage={actionableOnly ? NO_ACTIONABLE_TRIANGLE_HEADING : 'No triangle signals match this filter.'}
        renderExpandedRow={renderExpandedRow}
        renderCard={renderCard}
      />
    </>
  );
}
