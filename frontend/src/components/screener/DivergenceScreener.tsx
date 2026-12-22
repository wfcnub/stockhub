'use client';

import { useCallback, useMemo } from 'react';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import { MaturityBadge } from '@/components/common/MaturityBadge';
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
  STRATEGY_COLORS,
  SwitchField,
  SymbolCell,
} from '@/components/screener/ScreenerControls';
import { SignalBadge } from '@/components/screener/SignalBadge';
import { StatStrip } from '@/components/screener/StatStrip';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Separator } from '@/components/ui/separator';
import { CHART_DETECTOR_REGISTRY, type DetectorRegistryEntry } from '@/lib/chartPageState';
import { Amount } from '@/components/screener/AmountCurrency';
import { isoDateFromUnix } from '@/lib/journal';
import { formatDecimal, formatPrice } from '@/lib/format';
import {
  NOTHING_ACTIONABLE_DETAIL,
  NO_ACTIONABLE_DIVERGENCE_HEADING,
  resolveTickerEdgeStatus,
  resolveStrategyMaturity,
  resolveStrategyTrackRecord,
} from '@/lib/signalAudit';
import {
  MAX_PIVOT_LEFT_WINDOW,
  MAX_RIGHT_WINDOW,
  MIN_CONFIRMED_RIGHT,
  MIN_PIVOT_LEFT_WINDOW,
  formatTimestamp,
  normalizeGrade,
  toGradeFilter,
  toSignalFilter,
  toStrategyFilter,
  type DivergenceSummary,
  type GradeFilter,
  type ScreenerTicker,
  type SignalFilter,
  type StrategyFilter,
} from '@/lib/screenerLogic';
import type { DivergenceScreenerItem } from '@/types';

export interface DivergenceScreenerProps {
  detectors?: readonly DetectorRegistryEntry[];
  counts: DivergenceSummary;
  rows: DivergenceScreenerItem[];
  actionableOnly?: boolean;
  isLoading: boolean;
  isRefreshing: boolean;
  /** On a phone the counts and filters show only while the Filters button is on (#362). */
  filtersOpen?: boolean;
  error: string | null;
  strategyFilter: StrategyFilter;
  onStrategyFilterChange: (value: StrategyFilter) => void;
  signalFilter: SignalFilter;
  onSignalFilterChange: (value: SignalFilter) => void;
  gradeFilter: GradeFilter;
  onGradeFilterChange: (value: GradeFilter) => void;
  lookbackDays: number;
  onLookbackDaysChange: (value: number) => void;
  minTradedValue: number | null;
  onMinTradedValueChange: (value: number | null) => void;
  /** Currency of the min traded value input for the selected market (#148). */
  liquidity?: { currency: string; mixed: boolean };
  itemsPerPage: number;
  onItemsPerPageChange: (value: number) => void;
  includeInvalidated: boolean;
  onIncludeInvalidatedChange: (checked: boolean) => void;
  pivotLeftWindow: number;
  onPivotLeftWindowChange: (value: number) => void;
  confirmedRightMin: number;
  onConfirmedRightMinChange: (value: number) => void;
  confirmedRightMax: number;
  onConfirmedRightMaxChange: (value: number) => void;
  aggressiveRightMin: number;
  onAggressiveRightMinChange: (value: number) => void;
  aggressiveRightMax: number;
  onAggressiveRightMaxChange: (value: number) => void;
  onReset: () => void;
  onApply: () => void;
  getTickerHref: (ticker: ScreenerTicker) => string;
}

/** The row's strategy, with its maturity and an "Invalidated" mark when they apply. */
function StrategyBadges({
  item,
  detectors,
}: {
  item: DivergenceScreenerItem;
  detectors: readonly DetectorRegistryEntry[];
}) {
  const strategy = item.strategy_type;
  return (
    <>
      <SignalBadge color={STRATEGY_COLORS[strategy] ?? STRATEGY_COLORS.BULLISH_CONFIRMED}>
        {strategy === 'BULLISH_AGGRESSIVE' ? 'Aggressive' : strategy === 'BULLISH_EMERGING' ? 'Emerging' : 'Confirmed'}
      </SignalBadge>
      <MaturityBadge maturity={resolveStrategyMaturity(detectors, 'divergence', strategy)} />
      {item.is_invalidated ? (
        <Badge variant="outline" className="border-destructive/40 text-destructive">
          Invalidated
        </Badge>
      ) : null}
    </>
  );
}

export function DivergenceScreener({
  detectors = CHART_DETECTOR_REGISTRY,
  counts,
  rows,
  actionableOnly = false,
  isLoading,
  isRefreshing,
  filtersOpen = false,
  error,
  strategyFilter,
  onStrategyFilterChange,
  signalFilter,
  onSignalFilterChange,
  gradeFilter,
  onGradeFilterChange,
  lookbackDays,
  onLookbackDaysChange,
  minTradedValue,
  onMinTradedValueChange,
  liquidity,
  itemsPerPage,
  onItemsPerPageChange,
  includeInvalidated,
  onIncludeInvalidatedChange,
  pivotLeftWindow,
  onPivotLeftWindowChange,
  confirmedRightMin,
  onConfirmedRightMinChange,
  confirmedRightMax,
  onConfirmedRightMaxChange,
  aggressiveRightMin,
  onAggressiveRightMinChange,
  aggressiveRightMax,
  onAggressiveRightMaxChange,
  onReset,
  onApply,
  getTickerHref,
}: DivergenceScreenerProps) {
  const columns = useMemo<ResultsTableColumnDef<DivergenceScreenerItem>[]>(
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
        id: 'strategy',
        header: 'Strategy',
        cell: ({ row }) => (
          <div className="flex items-center gap-1.5">
            <StrategyBadges item={row.original} detectors={detectors} />
          </div>
        ),
      },
      {
        id: 'type',
        header: 'Type',
        cell: ({ row }) => <SignalBadge>{row.original.type}</SignalBadge>,
      },
      {
        id: 'grade',
        header: 'Grade',
        cell: ({ row }) => {
          const grade = normalizeGrade(row.original.grade) ?? 'neutral';
          return <SignalBadge color={grade === 'oversold' ? 'var(--warning)' : undefined}>{grade}</SignalBadge>;
        },
      },
      {
        id: 'confirmation',
        header: 'Conf.',
        cell: ({ row }) => (
          <span className="tabular-nums">
            {(row.original as { confirmation_degree?: number }).confirmation_degree ?? '-'}
          </span>
        ),
      },
      {
        id: 'p1',
        header: 'P1 low / RSI',
        cell: ({ row }) => (
          <span className="text-muted-foreground tabular-nums">
            {formatPrice(row.original.p1.low, row.original.currency, row.original.asset_class)} /{' '}
            {formatDecimal(row.original.p1.rsi_14)}
          </span>
        ),
      },
      {
        id: 'p2',
        header: 'P2 low / RSI',
        cell: ({ row }) => (
          <span className="text-muted-foreground tabular-nums">
            {formatPrice(row.original.p2.low, row.original.currency, row.original.asset_class)} /{' '}
            {formatDecimal(row.original.p2.rsi_14)}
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
        cell: ({ row }) => (
          <EdgeCell
            symbol={row.original.symbol}
            stats={resolveStrategyTrackRecord(detectors, 'divergence', row.original.strategy_type, 20)}
            edgeStatus={resolveTickerEdgeStatus(row.original.edge_status)}
            rating={row.original}
            direction="bullish"
            expectancyPct={row.original.expectancy_pct ?? null}
            expanded={row.getIsExpanded()}
            onToggle={row.getToggleExpandedHandler()}
          />
        ),
      },
    ],
    [detectors, getTickerHref],
  );

  const renderExpandedRow = useCallback(
    (item: DivergenceScreenerItem) => {
      const grade = normalizeGrade(item.grade) ?? 'neutral';
      const maturity = resolveStrategyMaturity(detectors, 'divergence', item.strategy_type);
      const trackRecord = resolveStrategyTrackRecord(detectors, 'divergence', item.strategy_type, 20);
      const strategyLabel =
        item.strategy_type === 'BULLISH_AGGRESSIVE'
          ? 'Bullish aggressive'
          : item.strategy_type === 'BULLISH_EMERGING'
            ? 'Bullish emerging'
            : 'Bullish confirmed';
      const baseHref = getTickerHref(item);
      const sep = baseHref.includes('?') ? '&' : '?';
      return (
        <ScreenerRowAuditPanel
          symbol={item.symbol}
          detectorId="divergence"
          strategyLabel={strategyLabel}
          maturity={maturity}
          edgeStatus={resolveTickerEdgeStatus(item.edge_status)}
          rating={item}
          direction="bullish"
          expectancyPct={item.expectancy_pct ?? null}
          strategyTrackRecord={trackRecord}
          summaryParams={{
            detector_id: 'divergence',
            sub_type: item.type,
            grade,
          }}
          auditHref={`${baseHref}${sep}hist=divergence&horizon=20`}
          paperTrade={{
            symbol: item.symbol,
            detector: 'Divergence',
            subType: `${strategyLabel}, ${item.type}`,
            signalDate: isoDateFromUnix(item.signal_timestamp),
            direction: 'bullish',
            stopPrice: item.invalidation_level,
          }}
        />
      );
    },
    [detectors, getTickerHref],
  );

  const renderCard = useCallback(
    (item: DivergenceScreenerItem, card: { expanded: boolean; onToggle: () => void }) => (
      <SignalResultCard
        {...card}
        item={item}
        href={getTickerHref(item)}
        direction="bullish"
        signal={
          <>
            <StrategyBadges item={item} detectors={detectors} />
            <SignalBadge>{item.type}</SignalBadge>
          </>
        }
        details={[
          { label: 'Grade', value: <span className="capitalize">{normalizeGrade(item.grade) ?? 'neutral'}</span> },
          { label: 'Confirmation', value: item.confirmation_degree ?? '-' },
          {
            label: 'P1 low / RSI',
            value: `${formatPrice(item.p1.low, item.currency, item.asset_class)} / ${formatDecimal(item.p1.rsi_14)}`,
          },
          {
            label: 'P2 low / RSI',
            value: `${formatPrice(item.p2.low, item.currency, item.asset_class)} / ${formatDecimal(item.p2.rsi_14)}`,
          },
        ]}
      >
        {renderExpandedRow(item)}
      </SignalResultCard>
    ),
    [detectors, getTickerHref, renderExpandedRow],
  );

  const strategyQuickTabs: { value: StrategyFilter; label: string; strategyId?: string }[] = [
    { value: 'all', label: 'All' },
    { value: 'BULLISH_CONFIRMED', label: 'Confirmed', strategyId: 'BULLISH_CONFIRMED' },
    { value: 'BULLISH_AGGRESSIVE', label: 'Aggressive', strategyId: 'BULLISH_AGGRESSIVE' },
    { value: 'BULLISH_EMERGING', label: 'Emerging', strategyId: 'BULLISH_EMERGING' },
  ];

  return (
    <>
      <PhoneFilterSection id="screener-mode-filters" open={filtersOpen}>
        <StatStrip
          isLoading={isLoading}
          items={[
            { label: 'Regular bullish', value: counts.regular },
            { label: 'Hidden bullish', value: counts.hidden },
            { label: 'Confirmed', value: counts.confirmed, color: STRATEGY_COLORS.BULLISH_CONFIRMED },
            { label: 'Aggressive', value: counts.aggressive, color: STRATEGY_COLORS.BULLISH_AGGRESSIVE },
            {
              label: 'Emerging',
              value: counts.emerging,
              color: STRATEGY_COLORS.BULLISH_EMERGING,
              note: includeInvalidated ? `Invalidated: ${counts.invalidated}` : undefined,
            },
            { label: 'Oversold grade', value: counts.oversold, color: 'var(--warning)' },
          ]}
        />

        <Card className="min-h-[16.5rem] gap-6 px-5 py-5 animate-in fade-in-0 duration-150 ease-out">
          <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Quick strategy filter">
            {strategyQuickTabs.map((tab) => {
              const active = strategyFilter === tab.value;
              const maturity = tab.strategyId
                ? resolveStrategyMaturity(detectors, 'divergence', tab.strategyId)
                : 'stable';
              return (
                <Button
                  key={tab.value}
                  type="button"
                  variant={active ? 'secondary' : 'outline'}
                  size="sm"
                  aria-pressed={active}
                  className="h-8 gap-1.5 px-2.5 text-xs"
                  onClick={() => onStrategyFilterChange(tab.value)}
                >
                  <span>{tab.label}</span>
                  <MaturityBadge maturity={maturity} interactive={false} />
                </Button>
              );
            })}
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <FilterField label="Strategy" htmlFor="strategyFilter">
              <Select value={strategyFilter} onValueChange={(value) => onStrategyFilterChange(toStrategyFilter(value))}>
                <SelectTrigger id="strategyFilter" className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All strategies</SelectItem>
                  <SelectItem value="BULLISH_CONFIRMED">Bullish confirmed</SelectItem>
                  <SelectItem value="BULLISH_AGGRESSIVE">Bullish aggressive</SelectItem>
                  <SelectItem value="BULLISH_EMERGING">Bullish emerging</SelectItem>
                </SelectContent>
              </Select>
            </FilterField>
            <FilterField label="Signal type" htmlFor="signalFilter">
              <Select value={signalFilter} onValueChange={(value) => onSignalFilterChange(toSignalFilter(value))}>
                <SelectTrigger id="signalFilter" className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All signals</SelectItem>
                  <SelectItem value="regular">Regular bullish</SelectItem>
                  <SelectItem value="hidden">Hidden bullish</SelectItem>
                </SelectContent>
              </Select>
            </FilterField>
            <FilterField label="Grade" htmlFor="gradeFilter">
              <Select value={gradeFilter} onValueChange={(value) => onGradeFilterChange(toGradeFilter(value))}>
                <SelectTrigger id="gradeFilter" className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All grades</SelectItem>
                  <SelectItem value="oversold">Oversold</SelectItem>
                  <SelectItem value="neutral">Neutral</SelectItem>
                </SelectContent>
              </Select>
            </FilterField>
            <LookbackSelect value={lookbackDays} onChange={onLookbackDaysChange} />
            <PageSizeSelect value={itemsPerPage} onChange={onItemsPerPageChange} />
          </div>

          <LiquidityField
            value={minTradedValue}
            onChange={onMinTradedValueChange}
            currency={liquidity?.currency}
            mixed={liquidity?.mixed}
          />

          <SwitchField
            id="auditMode"
            label="Include invalidated signals"
            checked={includeInvalidated}
            onCheckedChange={onIncludeInvalidatedChange}
          />

          <Separator />

          <fieldset className="space-y-3">
            <legend className="text-sm font-semibold">Detection settings</legend>
            <p className="text-xs text-muted-foreground">
              Bars on each side of a pivot. Wider right windows confirm more but signal later.
            </p>
            <div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-6">
              <NumberField
                id="pivotLeftWindow"
                label="Pivot left"
                min={MIN_PIVOT_LEFT_WINDOW}
                max={MAX_PIVOT_LEFT_WINDOW}
                value={pivotLeftWindow}
                onChange={onPivotLeftWindowChange}
              />
              <NumberField
                id="confirmedRightMin"
                label="Confirmed min"
                min={MIN_CONFIRMED_RIGHT}
                max={Math.min(MAX_RIGHT_WINDOW, pivotLeftWindow - 1)}
                value={confirmedRightMin}
                onChange={onConfirmedRightMinChange}
              />
              <NumberField
                id="confirmedRightMax"
                label="Confirmed max"
                min={MIN_CONFIRMED_RIGHT}
                max={Math.min(MAX_RIGHT_WINDOW, pivotLeftWindow - 1)}
                value={confirmedRightMax}
                onChange={onConfirmedRightMaxChange}
              />
              <NumberField
                id="aggressiveRightMin"
                label="Aggressive min"
                min={0}
                max={Math.min(MAX_RIGHT_WINDOW, pivotLeftWindow - 2)}
                value={aggressiveRightMin}
                onChange={onAggressiveRightMinChange}
              />
              <NumberField
                id="aggressiveRightMax"
                label="Aggressive max"
                min={0}
                max={Math.min(MAX_RIGHT_WINDOW, pivotLeftWindow - 2)}
                value={aggressiveRightMax}
                onChange={onAggressiveRightMaxChange}
              />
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
          <p className="font-semibold text-foreground">{NO_ACTIONABLE_DIVERGENCE_HEADING}</p>
          <p className="mt-1 text-xs text-muted-foreground">{NOTHING_ACTIONABLE_DETAIL}</p>
        </div>
      ) : null}

      <ResultsTable
        columns={columns}
        rows={rows}
        getRowId={(item) =>
          `${item.symbol}-${item.strategy_type}-${item.type}-${item.p1.timestamp}-${item.p2.timestamp}-${item.signal_timestamp}`
        }
        isLoading={isLoading}
        loadingLabel="Loading divergence signals..."
        emptyMessage={actionableOnly ? NO_ACTIONABLE_DIVERGENCE_HEADING : 'No divergence signals match this filter.'}
        renderExpandedRow={renderExpandedRow}
        renderCard={renderCard}
      />
    </>
  );
}
