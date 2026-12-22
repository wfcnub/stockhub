'use client';

import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { useQuery } from '@tanstack/react-query';
import { ArrowDown, ArrowUp, ArrowUpDown, RotateCcw } from 'lucide-react';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import { FilterField, LiquidityField, ScreenerPagination, SymbolCell } from '@/components/screener/ScreenerControls';
import { PhoneFilterSection } from '@/components/screener/PhoneFilters';
import { ResultCard } from '@/components/screener/ResultCard';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Separator } from '@/components/ui/separator';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import type { DetectorRegistryEntry } from '@/lib/chartPageState';
import { liquidityCurrency, marketQueryParams, type MarketFilter } from '@/lib/markets';
import { tickerHref } from '@/lib/symbols';
import { Amount } from '@/components/screener/AmountCurrency';
import { formatDate, formatDecimal, formatInteger, formatPercent, formatPrice } from '@/lib/format';
import {
  DEFAULT_FUNDAMENTALS_FILTERS,
  FIELD_LABELS,
  FUNDAMENTALS_PAGE_SIZES,
  RANGE_FIELDS,
  YAHOO_SECTORS,
  activeFilterCount,
  buildFundamentalsSearchParams,
  missingLabel,
  nextSort,
  parseFundamentalsUrlState,
  parseRangeInput,
  rangeProblem,
  toFundamentalsQueryParams,
  type FundamentalsFilters,
  type FundamentalsUrlState,
  type RangeKey,
  type Ranges,
  type SignalPresence,
} from '@/lib/fundamentalsScreener';
import { getMaxPage, getVisibleRange, normalizeIndexCode } from '@/lib/screenerLogic';
import { fundamentalsCoverageQuery, fundamentalsScreenerQuery, indexesQuery } from '@/lib/queries';
import { useIsMobile } from '@/hooks/use-mobile';
import { cn } from '@/lib/utils';
import type { FundamentalsCoverageResponse, FundamentalsRow, FundamentalsSort } from '@/types';

const ALL = '__all';

type RangeDraft = Record<RangeKey, { min: string; max: string }>;

function rangeDraft(ranges: Ranges): RangeDraft {
  const draft = {} as RangeDraft;
  for (const field of RANGE_FIELDS) {
    const { min, max } = ranges[field.key];
    draft[field.key] = { min: min === null ? '' : String(min), max: max === null ? '' : String(max) };
  }
  return draft;
}

/** The URL state, plus the setter that writes it back to the address bar. */
function useFundamentalsUrlState(): [FundamentalsUrlState, (next: FundamentalsUrlState) => void] {
  const searchParams = useSearchParams();
  const router = useRouter();
  const state = useMemo(() => parseFundamentalsUrlState((key) => searchParams.get(key)), [searchParams]);
  const setState = (next: FundamentalsUrlState) => {
    const query = buildFundamentalsSearchParams(next).toString();
    if (query !== searchParams.toString()) router.replace(`/screener?${query}`, { scroll: false });
  };
  return [state, setState];
}

export function FundamentalsScreener({
  detectors,
  filtersOpen = false,
  onFiltersApplied,
}: {
  detectors: readonly DetectorRegistryEntry[];
  /** On a phone the coverage and filters show only while the Filters button is on (#362). */
  filtersOpen?: boolean;
  onFiltersApplied?: () => void;
}) {
  const isMobile = useIsMobile();
  const [state, setState] = useFundamentalsUrlState();
  const params = useMemo(() => toFundamentalsQueryParams(state), [state]);
  const screener = useQuery(fundamentalsScreenerQuery(params));
  const coverage = useQuery(
    fundamentalsCoverageQuery({
      ...(state.filters.indexCode ? { index_code: state.filters.indexCode } : {}),
      ...marketQueryParams(state.market),
    }),
  );

  const data = screener.data;
  const total = data?.total ?? 0;
  const rows = data?.results ?? [];
  const isInitialLoad = screener.isPending;
  const isUpdating = screener.isFetching && !isInitialLoad;

  // Keep the page inside the result count once the server has answered (e.g. after a narrower filter).
  const maxPage = getMaxPage(total, state.pageSize);
  const pageOutOfRange = Boolean(data) && !screener.isPlaceholderData && state.page > maxPage;
  useEffect(() => {
    if (pageOutOfRange) setState({ ...state, page: maxPage });
  });

  const { totalPages, visibleStart, visibleEnd } = getVisibleRange(total, state.page, state.pageSize);
  const formKey = buildFundamentalsSearchParams({ ...state, page: 0 }).toString();

  // Above the filters on a wide screen; on a phone below the results, so those come first (#362).
  const coverageCard = (
    <CoverageCard coverage={coverage.data} isLoading={coverage.isPending} error={coverage.error?.message ?? null} />
  );

  return (
    <>
      <PhoneFilterSection id="screener-mode-filters" open={filtersOpen}>
        {isMobile ? null : coverageCard}

        <FundamentalsFilterForm
          key={formKey}
          filters={state.filters}
          market={state.market}
          pageSize={state.pageSize}
          detectors={detectors}
          isUpdating={isUpdating}
          resultSectors={rows.map((row) => row.sector).filter((sector): sector is string => Boolean(sector))}
          onApply={(filters, pageSize) => {
            setState({ ...state, filters, pageSize, page: 0 });
            onFiltersApplied?.();
          }}
          onReset={() => setState({ ...state, filters: DEFAULT_FUNDAMENTALS_FILTERS, page: 0 })}
        />
      </PhoneFilterSection>

      {screener.error ? <ErrorNotice title="Failed to load fundamentals" message={screener.error.message} /> : null}

      <Card className="gap-0 py-0">
        <p className="border-b px-4 py-2.5 text-xs text-muted-foreground">
          Market cap and traded value in each ticker&apos;s quote currency, rupiah for IDX (T trillion, B billion);
          yield and ROE in percent. A dash means Yahoo Finance reported no value.
        </p>
        {isMobile ? (
          <FundamentalsSortBar
            sort={state.sort}
            order={state.order}
            onSort={(column) => setState({ ...state, ...nextSort(state, column), page: 0 })}
          />
        ) : (
          <FundamentalsTable
            rows={rows}
            sort={state.sort}
            order={state.order}
            isLoading={isInitialLoad}
            isUpdating={isUpdating}
            staleAfterDays={data?.stale_after_days ?? null}
            onSort={(column) => setState({ ...state, ...nextSort(state, column), page: 0 })}
          />
        )}
      </Card>
      {isMobile ? <FundamentalsCards rows={rows} isLoading={isInitialLoad} isUpdating={isUpdating} /> : null}

      <ScreenerPagination
        activeFilteredCount={total}
        visibleStart={visibleStart}
        visibleEnd={visibleEnd}
        page={state.page}
        totalPages={totalPages}
        onPageChange={(page) => setState({ ...state, page })}
        noun="tickers"
      />
      {isMobile ? coverageCard : null}
    </>
  );
}

function FundamentalsFilterForm({
  filters,
  market,
  pageSize,
  detectors,
  isUpdating,
  resultSectors,
  onApply,
  onReset,
}: {
  filters: FundamentalsFilters;
  market: MarketFilter;
  pageSize: number;
  detectors: readonly DetectorRegistryEntry[];
  isUpdating: boolean;
  resultSectors: string[];
  onApply: (filters: FundamentalsFilters, pageSize: number) => void;
  onReset: () => void;
}) {
  // The form edits a draft; the table only follows the URL, which changes on Apply.
  const [indexCode, setIndexCode] = useState(filters.indexCode);
  const [sector, setSector] = useState(filters.sector);
  const [ranges, setRanges] = useState<RangeDraft>(() => rangeDraft(filters.ranges));
  const [minTradedValue, setMinTradedValue] = useState(filters.minTradedValue);
  const [signal, setSignal] = useState<SignalPresence>(filters.signal);
  const [detector, setDetector] = useState(filters.detector);
  const [excludeStale, setExcludeStale] = useState(filters.excludeStale);
  const [size, setSize] = useState(pageSize);
  const [problem, setProblem] = useState<string | null>(null);

  const indexes = useQuery(indexesQuery(true));
  const indexCodes = (indexes.data ?? []).map((index) => index.code);
  // Keep a code from a shared link selectable even if it is not (or no longer) an active index.
  if (indexCode && !indexCodes.includes(indexCode)) indexCodes.push(indexCode);

  const sectorSuggestions = Array.from(new Set([...YAHOO_SECTORS, ...resultSectors])).sort();
  const filterCount = activeFilterCount(filters);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const parsed = {} as Ranges;
    for (const field of RANGE_FIELDS) {
      const min = parseRangeInput(ranges[field.key].min, field.kind);
      const max = parseRangeInput(ranges[field.key].max, field.kind);
      if (min === undefined || max === undefined) {
        setProblem(
          `${field.label}: enter a number${field.kind === 'idr' ? ' in IDR (e.g. 500B or 10T)' : ''}, or leave it empty.`,
        );
        return;
      }
      parsed[field.key] = { min, max };
    }
    const rangeError = rangeProblem(parsed);
    if (rangeError) {
      setProblem(rangeError);
      return;
    }
    setProblem(null);
    onApply(
      {
        indexCode: normalizeIndexCode(indexCode),
        sector: sector.trim(),
        ranges: parsed,
        minTradedValue,
        signal,
        detector: signal === 'without' ? '' : detector,
        excludeStale,
      },
      size,
    );
  };

  return (
    <Card className="gap-6 px-5 py-5 animate-in fade-in-0 duration-150 ease-out">
      <form onSubmit={handleSubmit} className="space-y-6" aria-label="Fundamentals filters" noValidate>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <FilterField label="Index" htmlFor="fundamentalsIndex">
            <Select value={indexCode || ALL} onValueChange={(value) => setIndexCode(value === ALL ? '' : value)}>
              <SelectTrigger id="fundamentalsIndex" className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>All active tickers</SelectItem>
                {indexCodes.map((code) => (
                  <SelectItem key={code} value={code}>
                    {code}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </FilterField>
          <FilterField label="Sector" htmlFor="fundamentalsSector">
            <Input
              id="fundamentalsSector"
              list="fundamentalsSectorOptions"
              value={sector}
              maxLength={100}
              placeholder="Any sector"
              onChange={(event) => setSector(event.target.value)}
            />
            <datalist id="fundamentalsSectorOptions">
              {sectorSuggestions.map((name) => (
                <option key={name} value={name} />
              ))}
            </datalist>
          </FilterField>
          <FilterField label="Active signal" htmlFor="fundamentalsSignal">
            <Select value={signal} onValueChange={(value) => setSignal(value as SignalPresence)}>
              <SelectTrigger id="fundamentalsSignal" className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="any">Any</SelectItem>
                <SelectItem value="with">With an active signal</SelectItem>
                <SelectItem value="without">Without active signals</SelectItem>
              </SelectContent>
            </Select>
          </FilterField>
          <FilterField label="Signal detector" htmlFor="fundamentalsDetector">
            <Select
              value={detector || ALL}
              onValueChange={(value) => setDetector(value === ALL ? '' : value)}
              disabled={signal === 'without'}
            >
              <SelectTrigger id="fundamentalsDetector" className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>Any detector</SelectItem>
                {detectors.map((entry) => (
                  <SelectItem key={entry.id} value={entry.id}>
                    {entry.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </FilterField>
        </div>

        <fieldset className="space-y-3">
          <legend className="text-sm font-semibold">Metric ranges</legend>
          <p className="text-xs text-muted-foreground">
            Both ends are inclusive. Tickers missing a metric drop out when you filter on it. Market cap accepts 500B or
            10T.
          </p>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            {RANGE_FIELDS.map((field) => (
              <div key={field.key} className="min-w-0 space-y-1.5" role="group" aria-label={`${field.label} range`}>
                <p className="text-xs text-muted-foreground">
                  {field.label} ({field.unit})
                </p>
                <div className="flex items-center gap-1.5">
                  <Label htmlFor={`fundamentals-${field.key}-min`} className="sr-only">
                    {field.label} minimum
                  </Label>
                  <Input
                    id={`fundamentals-${field.key}-min`}
                    inputMode={field.kind === 'idr' ? 'text' : 'decimal'}
                    placeholder="Min"
                    value={ranges[field.key].min}
                    onChange={(event) =>
                      setRanges((current) => ({
                        ...current,
                        [field.key]: { ...current[field.key], min: event.target.value },
                      }))
                    }
                    className="tabular-nums"
                  />
                  <span aria-hidden="true" className="text-muted-foreground">
                    –
                  </span>
                  <Label htmlFor={`fundamentals-${field.key}-max`} className="sr-only">
                    {field.label} maximum
                  </Label>
                  <Input
                    id={`fundamentals-${field.key}-max`}
                    inputMode={field.kind === 'idr' ? 'text' : 'decimal'}
                    placeholder="Max"
                    value={ranges[field.key].max}
                    onChange={(event) =>
                      setRanges((current) => ({
                        ...current,
                        [field.key]: { ...current[field.key], max: event.target.value },
                      }))
                    }
                    className="tabular-nums"
                  />
                </div>
              </div>
            ))}
          </div>
        </fieldset>

        <LiquidityField value={minTradedValue} onChange={setMinTradedValue} {...liquidityCurrency(market)} />

        <Separator />

        <div className="flex flex-col gap-4 sm:flex-row sm:flex-wrap sm:items-end sm:justify-between">
          <div className="flex flex-wrap items-end gap-x-8 gap-y-4">
            <div className="flex items-center gap-3">
              <Switch id="fundamentalsExcludeStale" checked={excludeStale} onCheckedChange={setExcludeStale} />
              <Label htmlFor="fundamentalsExcludeStale" className="text-sm font-medium">
                Hide stale fundamentals
              </Label>
            </div>
            <FilterField label="Rows per page" htmlFor="fundamentalsPageSize">
              <Select value={String(size)} onValueChange={(value) => setSize(Number(value))}>
                <SelectTrigger id="fundamentalsPageSize" className="w-32">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {FUNDAMENTALS_PAGE_SIZES.map((option) => (
                    <SelectItem key={option} value={String(option)}>
                      {option} / page
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FilterField>
          </div>
          <div className="flex items-center gap-2">
            {filterCount > 0 ? (
              <span className="mr-1 text-xs text-muted-foreground tabular-nums">
                {filterCount === 1 ? '1 filter applied' : `${filterCount} filters applied`}
              </span>
            ) : null}
            <Button type="button" variant="outline" onClick={onReset}>
              <RotateCcw data-icon="inline-start" />
              Reset
            </Button>
            <Button type="submit" disabled={isUpdating}>
              {isUpdating ? 'Applying...' : 'Apply'}
            </Button>
          </div>
        </div>

        {problem ? (
          <p role="alert" className="text-sm text-destructive">
            {problem}
          </p>
        ) : null}
      </form>
    </Card>
  );
}

interface Column {
  key: string;
  label: string;
  sort?: FundamentalsSort;
  align?: 'right';
  render: (row: FundamentalsRow) => React.ReactNode;
}

/** A metric, or a dash that says the source had no value. */
function Metric({ row, field, children }: { row: FundamentalsRow; field: string; children: React.ReactNode }) {
  if (!row.missing.includes(field)) return <>{children}</>;
  return (
    <span title="Missing from Yahoo Finance" className="text-muted-foreground">
      <span aria-hidden="true">—</span>
      <span className="sr-only">{FIELD_LABELS[field] ?? field} missing from Yahoo Finance</span>
    </span>
  );
}

const COLUMNS: Column[] = [
  {
    key: 'symbol',
    label: 'Ticker',
    sort: 'symbol',
    render: (row) => (
      <div className="min-w-0 [&_p]:max-w-[9rem]">
        <SymbolCell symbol={row.symbol} name={row.name} exchange={row.exchange} href={tickerHref(row)} />
        {row.sector ? <p className="max-w-[11rem] truncate text-xs text-muted-foreground">{row.sector}</p> : null}
      </div>
    ),
  },
  {
    key: 'market_cap',
    label: 'Mkt cap',
    sort: 'market_cap',
    align: 'right',
    render: (row) => (
      <Metric row={row} field="market_cap">
        <Amount value={row.market_cap} currency={row.currency} />
      </Metric>
    ),
  },
  {
    key: 'pe_ratio',
    label: 'P/E',
    sort: 'pe_ratio',
    align: 'right',
    render: (row) => (
      <Metric row={row} field="pe_ratio">
        {formatDecimal(row.pe_ratio, 1)}
      </Metric>
    ),
  },
  {
    key: 'pbv',
    label: 'P/BV',
    sort: 'pbv',
    align: 'right',
    render: (row) => (
      <Metric row={row} field="pbv">
        {formatDecimal(row.pbv, 2)}
      </Metric>
    ),
  },
  {
    key: 'dividend_yield',
    label: 'Yield',
    sort: 'dividend_yield',
    align: 'right',
    render: (row) => (
      <Metric row={row} field="dividend_yield">
        {formatPercent(row.dividend_yield, 2)}
      </Metric>
    ),
  },
  {
    key: 'roe',
    label: 'ROE',
    sort: 'roe',
    align: 'right',
    render: (row) => (
      <Metric row={row} field="roe">
        <span className={cn(row.roe !== null && row.roe < 0 && 'text-negative')}>{formatPercent(row.roe, 1)}</span>
      </Metric>
    ),
  },
  {
    key: 'eps',
    label: 'EPS',
    sort: 'eps',
    align: 'right',
    render: (row) => (
      <Metric row={row} field="eps">
        {formatDecimal(row.eps, 2)}
      </Metric>
    ),
  },
  {
    key: 'avg_traded_value_20d',
    label: 'Traded 20d',
    sort: 'avg_traded_value_20d',
    align: 'right',
    render: (row) => <Amount value={row.avg_traded_value_20d} currency={row.currency} />,
  },
  {
    key: 'active_signals',
    label: 'Signals',
    align: 'right',
    render: (row) =>
      row.active_signals > 0 ? (
        <Badge variant="secondary" className="tabular-nums">
          {formatInteger(row.active_signals)}
        </Badge>
      ) : (
        <span className="text-muted-foreground">0</span>
      ),
  },
];

const NO_TICKERS_MATCH = 'No tickers match these filters. Widen a range or clear a filter.';

/** Sorting on a phone, where the cards have no column headers (#362). */
function FundamentalsSortBar({
  sort,
  order,
  onSort,
}: {
  sort: FundamentalsSort;
  order: 'asc' | 'desc';
  onSort: (column: FundamentalsSort) => void;
}) {
  const Icon = order === 'asc' ? ArrowUp : ArrowDown;
  const orderLabel = order === 'asc' ? 'Low to high' : 'High to low';
  return (
    <div className="flex items-center gap-2 px-4 py-2.5">
      <Select value={sort} onValueChange={(value) => onSort(value as FundamentalsSort)}>
        <SelectTrigger className="min-w-0 flex-1" aria-label="Sort by">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {COLUMNS.map((column) =>
            column.sort ? (
              <SelectItem key={column.key} value={column.sort}>
                Sort by {column.label}
              </SelectItem>
            ) : null,
          )}
          <SelectItem value="as_of">Sort by As of</SelectItem>
        </SelectContent>
      </Select>
      <Button type="button" variant="outline" onClick={() => onSort(sort)} aria-label={`Order: ${orderLabel}`}>
        <Icon aria-hidden="true" />
      </Button>
    </div>
  );
}

const CARD_SUMMARY = ['market_cap', 'pe_ratio', 'dividend_yield', 'active_signals'];

/** The fundamentals rows as compact cards on a phone (#362): a few figures, the rest on tap. */
function FundamentalsCards({
  rows,
  isLoading,
  isUpdating,
}: {
  rows: FundamentalsRow[];
  isLoading: boolean;
  isUpdating: boolean;
}) {
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(new Set());
  const toggle = (id: string) =>
    setExpanded((current) => {
      const next = new Set(current);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  const fields = (row: FundamentalsRow, summary: boolean) =>
    COLUMNS.filter((column) => column.key !== 'symbol' && CARD_SUMMARY.includes(column.key) === summary).map(
      (column) => ({ label: column.label, value: column.render(row) }),
    );

  if (!isLoading && rows.length === 0) {
    return <Card className="px-4 py-10 text-center text-sm text-muted-foreground">{NO_TICKERS_MATCH}</Card>;
  }
  return (
    <ul
      className={cn('space-y-3', isUpdating && 'opacity-60 transition-opacity')}
      aria-label="Fundamentals results"
      aria-busy={isLoading || isUpdating || undefined}
    >
      {isLoading
        ? Array.from({ length: 6 }, (_, index) => (
            <li key={index}>
              {index === 0 ? <span className="sr-only">Loading fundamentals...</span> : null}
              <Skeleton className="h-48 w-full rounded-xl" />
            </li>
          ))
        : rows.map((row) => {
            const id = `${row.exchange}:${row.symbol}`;
            return (
              <li key={id} data-testid="fundamentals-row">
                <ResultCard
                  symbol={row.symbol}
                  name={row.name}
                  exchange={row.exchange}
                  href={tickerHref(row)}
                  price={formatPrice(row.last_close, row.currency, row.asset_class)}
                  signal={
                    row.stale ? (
                      <Badge variant="outline" className="border-warning/50 text-warning">
                        Stale
                      </Badge>
                    ) : null
                  }
                  fields={fields(row, true)}
                  details={[
                    ...fields(row, false),
                    { label: 'Sector', value: row.sector ?? '-' },
                    { label: 'As of', value: formatDate(row.as_of) },
                    ...(row.missing.length > 0
                      ? [{ label: 'Missing from Yahoo Finance', value: missingLabel(row) }]
                      : []),
                  ]}
                  expanded={expanded.has(id)}
                  onToggle={() => toggle(id)}
                />
              </li>
            );
          })}
    </ul>
  );
}

function FundamentalsTable({
  rows,
  sort,
  order,
  isLoading,
  isUpdating,
  staleAfterDays,
  onSort,
}: {
  rows: FundamentalsRow[];
  sort: FundamentalsSort;
  order: 'asc' | 'desc';
  isLoading: boolean;
  isUpdating: boolean;
  staleAfterDays: number | null;
  onSort: (column: FundamentalsSort) => void;
}) {
  const staleHint = staleAfterDays === null ? 'Stale' : `Older than ${staleAfterDays} days`;
  const columnCount = COLUMNS.length + 1;

  const header = (label: string, column: FundamentalsSort | undefined, align?: 'right') => {
    if (!column) return label;
    const active = sort === column;
    const Icon = !active ? ArrowUpDown : order === 'asc' ? ArrowUp : ArrowDown;
    return (
      <Button
        type="button"
        variant="ghost"
        size="sm"
        onClick={() => onSort(column)}
        className={cn('-mx-2 h-8 gap-1 px-2 font-medium', align === 'right' && 'ml-auto flex')}
      >
        {label}
        <Icon data-icon="inline-end" className={cn('size-3', !active && 'opacity-40')} aria-hidden="true" />
      </Button>
    );
  };

  const ariaSort = (column: FundamentalsSort | undefined) => {
    if (!column) return undefined;
    if (sort !== column) return 'none' as const;
    return order === 'asc' ? ('ascending' as const) : ('descending' as const);
  };

  return (
    <Table aria-busy={isLoading || isUpdating || undefined} aria-label="Fundamentals results">
      <TableHeader>
        <TableRow className="hover:bg-transparent">
          {COLUMNS.map((column) => (
            <TableHead
              key={column.key}
              aria-sort={ariaSort(column.sort)}
              className={cn('px-3', column.align === 'right' && 'text-right')}
            >
              {header(column.label, column.sort, column.align)}
            </TableHead>
          ))}
          <TableHead aria-sort={ariaSort('as_of')} className="px-3">
            {header('As of', 'as_of')}
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody className={cn(isUpdating && 'opacity-60 transition-opacity')}>
        {isLoading ? (
          Array.from({ length: 6 }, (_, index) => (
            <TableRow key={index}>
              <TableCell colSpan={columnCount} className="px-4">
                <Skeleton className="h-8 w-full" />
                {index === 0 ? <span className="sr-only">Loading fundamentals...</span> : null}
              </TableCell>
            </TableRow>
          ))
        ) : rows.length === 0 ? (
          <TableRow className="hover:bg-transparent">
            <TableCell colSpan={columnCount} className="px-4 py-10 text-center text-sm text-muted-foreground">
              {NO_TICKERS_MATCH}
            </TableCell>
          </TableRow>
        ) : (
          rows.map((row) => (
            <TableRow key={row.symbol} data-testid="fundamentals-row">
              {COLUMNS.map((column) => (
                <TableCell
                  key={column.key}
                  className={cn('px-3 py-2.5', column.align === 'right' && 'text-right tabular-nums')}
                >
                  {column.render(row)}
                </TableCell>
              ))}
              <TableCell className="px-3 py-2.5 whitespace-nowrap tabular-nums">
                <span className="block text-sm">{formatDate(row.as_of)}</span>
                {row.stale ? (
                  <Badge variant="outline" className="mt-0.5 border-warning/50 text-warning" title={staleHint}>
                    Stale
                  </Badge>
                ) : null}
                {row.missing.length > 0 ? (
                  <p
                    className="text-xs text-muted-foreground"
                    title={`Missing from Yahoo Finance: ${missingLabel(row)}`}
                  >
                    {row.missing.length} missing
                  </p>
                ) : null}
              </TableCell>
            </TableRow>
          ))
        )}
      </TableBody>
    </Table>
  );
}

function CoverageCard({
  coverage,
  isLoading,
  error,
}: {
  coverage: FundamentalsCoverageResponse | undefined;
  isLoading: boolean;
  error: string | null;
}) {
  if (error) return <ErrorNotice title="Failed to load fundamentals coverage" message={error} />;

  return (
    <Card className="gap-4 px-5 py-4" aria-labelledby="fundamentals-coverage-title">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="fundamentals-coverage-title" className="text-sm font-semibold">
          Data coverage{coverage?.index_code ? ` · ${coverage.index_code}` : ''}
        </h2>
        {coverage ? (
          <p className="text-xs text-muted-foreground tabular-nums">
            Yahoo Finance, as of {formatDate(coverage.oldest_as_of)} to {formatDate(coverage.newest_as_of)}; stale after{' '}
            {coverage.stale_after_days} days
          </p>
        ) : null}
      </div>
      {isLoading || !coverage ? (
        <Skeleton className="h-16 w-full" />
      ) : (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,14rem)_minmax(0,1fr)]">
          <dl className="grid grid-cols-2 gap-3 lg:grid-cols-1">
            <div>
              <dt className="text-xs text-muted-foreground">Tickers with metrics</dt>
              <dd className="text-lg font-semibold tabular-nums">
                {formatInteger(coverage.with_metrics)}{' '}
                <span className="text-sm font-normal text-muted-foreground">
                  of {formatInteger(coverage.active_tickers)}
                </span>
              </dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">Stale</dt>
              <dd
                className={cn('text-lg font-semibold tabular-nums', coverage.stale > 0 && 'text-warning')}
                data-testid="fundamentals-stale-count"
              >
                {formatInteger(coverage.stale)}
              </dd>
            </div>
          </dl>
          <ul className="grid gap-x-6 gap-y-2 sm:grid-cols-2 xl:grid-cols-3" aria-label="Coverage by field">
            {coverage.fields.map((field) => {
              const pct = field.coverage_pct;
              return (
                <li key={field.field} className="space-y-1">
                  <div className="flex items-baseline justify-between gap-2 text-xs">
                    <span className="font-medium">{FIELD_LABELS[field.field] ?? field.field}</span>
                    <span className="text-muted-foreground tabular-nums">
                      {pct === null ? '—' : formatPercent(pct, 0)} ({formatInteger(field.available)})
                    </span>
                  </div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden="true">
                    <div
                      className={cn('h-full rounded-full', pct !== null && pct < 50 ? 'bg-warning' : 'bg-primary')}
                      style={{ width: `${Math.max(0, Math.min(100, pct ?? 0))}%` }}
                    />
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </Card>
  );
}
