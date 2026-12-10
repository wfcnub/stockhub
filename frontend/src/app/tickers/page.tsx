'use client';

import { useState, useEffect } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense } from 'react';
import { indexesQuery, tickersQuery } from '@/lib/queries';
import Link from 'next/link';
import { ArrowDown, ArrowUp, ArrowUpDown, ChevronLeft, ChevronRight, Search } from 'lucide-react';
import { ControlShell } from '@/components/layout/ControlShell';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { formatInteger } from '@/lib/format';
import { HOME_EXCHANGE, tickerHref } from '@/lib/symbols';
import { ASSET_CLASS_OPTIONS, EXCHANGE_OPTIONS, parseAssetClass, parseExchange } from '@/lib/markets';

const DEFAULT_ITEMS_PER_PAGE = 10;
const ITEMS_PER_PAGE_OPTIONS = [10, 20, 50] as const;
// Radix Select items cannot have an empty value, so the "all" options use a sentinel.
const ALL = '__all__';

type SortField = 'symbol' | 'name';
type SortOrder = 'asc' | 'desc';

function SortIcon({ active, order }: { active: boolean; order: SortOrder }) {
  if (!active) {
    return <ArrowUpDown className="size-3.5 opacity-50" aria-hidden="true" />;
  }
  return order === 'asc' ? (
    <ArrowUp className="size-3.5" aria-hidden="true" />
  ) : (
    <ArrowDown className="size-3.5" aria-hidden="true" />
  );
}

function TickersContent() {
  const router = useRouter();
  const searchParams = useSearchParams();

  const initialSearch = searchParams.get('search') || '';
  const initialIndex = searchParams.get('index') || '';
  const initialExchange = parseExchange(searchParams.get('exchange'));
  const initialAssetClass = parseAssetClass(searchParams.get('asset_class'));
  const initialPageSizeValue = Number(searchParams.get('page_size'));
  const initialItemsPerPage = ITEMS_PER_PAGE_OPTIONS.some((size) => size === initialPageSizeValue)
    ? initialPageSizeValue
    : DEFAULT_ITEMS_PER_PAGE;
  const initialPageValue = Number(searchParams.get('page'));
  const initialPage = Number.isInteger(initialPageValue) && initialPageValue > 0 ? initialPageValue - 1 : 0;
  const initialSortBy: SortField = searchParams.get('sort_by') === 'name' ? 'name' : 'symbol';
  const initialSortOrder: SortOrder = searchParams.get('sort_order') === 'desc' ? 'desc' : 'asc';

  const [searchQuery, setSearchQuery] = useState(initialSearch);
  const [searchInput, setSearchInput] = useState(initialSearch);
  const [selectedIndex, setSelectedIndex] = useState(initialIndex);
  const [selectedExchange, setSelectedExchange] = useState(initialExchange);
  const [selectedAssetClass, setSelectedAssetClass] = useState(initialAssetClass);
  const [itemsPerPage, setItemsPerPage] = useState(initialItemsPerPage);
  const [sortBy, setSortBy] = useState<SortField>(initialSortBy);
  const [sortOrder, setSortOrder] = useState<SortOrder>(initialSortOrder);
  const [page, setPage] = useState(initialPage);

  const tickersResult = useQuery(
    tickersQuery({
      offset: page * itemsPerPage,
      limit: itemsPerPage,
      search: searchQuery || undefined,
      index: selectedIndex || undefined,
      exchange: selectedExchange || undefined,
      asset_class: selectedAssetClass || undefined,
      sort_by: sortBy,
      sort_order: sortOrder,
    }),
  );
  // Keep the index filter available with only the default option even if index loading fails.
  const indexes = useQuery(indexesQuery(true)).data ?? [];

  const tickers = tickersResult.data?.data ?? [];
  const total = tickersResult.data?.total ?? 0;
  const isLoading = tickersResult.isFetching;
  const error = tickersResult.error ? tickersResult.error.message : null;

  // Clamp the page once a result is in (e.g. the URL asked for a page beyond the last one). Adjusting
  // state while rendering is React's recommended alternative to an effect for derived state.
  if (tickersResult.isSuccess && !tickersResult.isFetching) {
    const maxPage = Math.max(0, Math.ceil(total / itemsPerPage) - 1);
    if (page > maxPage) {
      setPage(maxPage);
    }
  }

  // Update URL params when filters/pagination change.
  useEffect(() => {
    const params = new URLSearchParams();
    if (searchQuery) params.set('search', searchQuery);
    if (selectedIndex) params.set('index', selectedIndex);
    if (selectedExchange) params.set('exchange', selectedExchange);
    if (selectedAssetClass) params.set('asset_class', selectedAssetClass);
    if (itemsPerPage !== DEFAULT_ITEMS_PER_PAGE) params.set('page_size', String(itemsPerPage));
    if (page > 0) params.set('page', String(page + 1));
    if (sortBy !== 'symbol') params.set('sort_by', sortBy);
    if (sortOrder !== 'asc') params.set('sort_order', sortOrder);

    const currentQueryString = searchParams.toString();
    const queryString = params.toString();

    if (queryString === currentQueryString) {
      return;
    }

    router.replace(`/tickers${queryString ? `?${queryString}` : ''}`, { scroll: false });
  }, [
    searchQuery,
    selectedIndex,
    selectedExchange,
    selectedAssetClass,
    itemsPerPage,
    page,
    sortBy,
    sortOrder,
    router,
    searchParams,
  ]);

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    setSearchQuery(searchInput);
    setPage(0);
  };

  const handleIndexChange = (index: string) => {
    setSelectedIndex(index);
    setPage(0);
  };

  const handleExchangeChange = (exchange: string) => {
    setSelectedExchange(exchange);
    setPage(0);
  };

  const handleAssetClassChange = (assetClass: string) => {
    setSelectedAssetClass(assetClass);
    setPage(0);
  };

  const hasFilters = Boolean(searchQuery || selectedIndex || selectedExchange || selectedAssetClass);

  const clearFilters = () => {
    setSearchInput('');
    setSearchQuery('');
    setSelectedIndex('');
    setSelectedExchange('');
    setSelectedAssetClass('');
    setPage(0);
  };

  const handleItemsPerPageChange = (value: number) => {
    const nextItemsPerPage = ITEMS_PER_PAGE_OPTIONS.some((size) => size === value) ? value : DEFAULT_ITEMS_PER_PAGE;

    setItemsPerPage(nextItemsPerPage);
    setPage(0);
  };

  const handleSort = (field: SortField) => {
    setPage(0);
    if (sortBy === field) {
      setSortOrder((currentOrder) => (currentOrder === 'asc' ? 'desc' : 'asc'));
      return;
    }

    setSortBy(field);
    setSortOrder('asc');
  };

  const totalPages = Math.ceil(total / itemsPerPage);

  const sortLabel = (field: SortField) =>
    sortBy === field ? (sortOrder === 'asc' ? 'sorted A to Z' : 'sorted Z to A') : 'not sorted';

  return (
    <ControlShell
      activeSection="tickers"
      title="Tickers"
      subtitle="Search listed symbols and open one to see its chart."
      actionLabel="Open the screener"
      actionHref="/screener"
    >
      <div className="flex flex-col gap-3 2xl:flex-row 2xl:items-center">
        <form onSubmit={handleSearch} className="flex flex-1 gap-2" role="search">
          <div className="relative flex-1">
            <Search
              className="pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2 text-muted-foreground"
              aria-hidden="true"
            />
            <Input
              type="search"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search by symbol or name"
              aria-label="Search by symbol or name"
              className="pl-10"
            />
          </div>
          <Button type="submit">Search</Button>
        </form>

        <div className="grid grid-cols-2 gap-2 md:flex">
          <Select value={selectedExchange || ALL} onValueChange={(v) => handleExchangeChange(v === ALL ? '' : v)}>
            <SelectTrigger className="w-full md:w-44" aria-label="Exchange">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>All exchanges</SelectItem>
              {EXCHANGE_OPTIONS.map((option) => (
                <SelectItem key={option.value} value={option.value}>
                  {option.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select value={selectedAssetClass || ALL} onValueChange={(v) => handleAssetClassChange(v === ALL ? '' : v)}>
            <SelectTrigger className="w-full md:w-40" aria-label="Asset class">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>All asset classes</SelectItem>
              {ASSET_CLASS_OPTIONS.map((option) => (
                <SelectItem key={option.value} value={option.value}>
                  {option.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select value={selectedIndex || ALL} onValueChange={(v) => handleIndexChange(v === ALL ? '' : v)}>
            <SelectTrigger className="w-full md:w-44" aria-label="Index">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>All indexes</SelectItem>
              {indexes.map((index) => (
                <SelectItem key={index.id} value={index.code}>
                  {index.code}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select value={String(itemsPerPage)} onValueChange={(v) => handleItemsPerPageChange(Number(v))}>
            <SelectTrigger className="w-full md:w-32" aria-label="Items per page">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {ITEMS_PER_PAGE_OPTIONS.map((size) => (
                <SelectItem key={size} value={String(size)}>
                  {size} / page
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      <div className="flex items-center gap-3">
        <p className="text-sm text-muted-foreground" aria-live="polite">
          {isLoading ? 'Loading symbols...' : `${formatInteger(total)} ${total === 1 ? 'symbol' : 'symbols'}`}
        </p>
        {hasFilters ? (
          <Button type="button" variant="link" size="sm" className="h-auto px-0" onClick={clearFilters}>
            Clear filters
          </Button>
        ) : null}
      </div>

      {error ? <ErrorNotice title="Failed to load tickers" message={error} /> : null}

      {!error ? (
        <Card className="gap-0 py-0">
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead className="w-32 pl-5">
                  <button
                    type="button"
                    onClick={() => handleSort('symbol')}
                    className="inline-flex items-center gap-1.5 rounded-sm hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                    aria-label={`Symbol, ${sortLabel('symbol')}`}
                  >
                    Symbol
                    <SortIcon active={sortBy === 'symbol'} order={sortOrder} />
                  </button>
                </TableHead>
                <TableHead>
                  <button
                    type="button"
                    onClick={() => handleSort('name')}
                    className="inline-flex items-center gap-1.5 rounded-sm hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                    aria-label={`Name, ${sortLabel('name')}`}
                  >
                    Name
                    <SortIcon active={sortBy === 'name'} order={sortOrder} />
                  </button>
                </TableHead>
                <TableHead className="hidden md:table-cell">Sector</TableHead>
                <TableHead className="hidden lg:table-cell">Industry</TableHead>
                <TableHead className="pr-5 text-right">Index</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {isLoading ? (
                Array.from({ length: Math.min(itemsPerPage, 10) }, (_, row) => (
                  <TableRow key={row} className="hover:bg-transparent">
                    <TableCell className="pl-5">
                      <Skeleton className="h-4 w-14" />
                    </TableCell>
                    <TableCell>
                      <Skeleton className="h-4 w-48" />
                    </TableCell>
                    <TableCell className="hidden md:table-cell">
                      <Skeleton className="h-4 w-28" />
                    </TableCell>
                    <TableCell className="hidden lg:table-cell">
                      <Skeleton className="h-4 w-32" />
                    </TableCell>
                    <TableCell className="pr-5">
                      <Skeleton className="ml-auto h-4 w-12" />
                    </TableCell>
                  </TableRow>
                ))
              ) : tickers.length === 0 ? (
                <TableRow className="hover:bg-transparent">
                  <TableCell colSpan={5} className="py-12 text-center text-muted-foreground">
                    No tickers match these filters.
                  </TableCell>
                </TableRow>
              ) : (
                tickers.map((ticker) => (
                  <TableRow
                    key={ticker.canonical_id ?? ticker.symbol}
                    className="h-12 cursor-pointer"
                    onClick={() => router.push(tickerHref(ticker))}
                  >
                    <TableCell className="pl-5">
                      <Link
                        href={tickerHref(ticker)}
                        className="font-mono font-semibold hover:underline focus-visible:underline focus-visible:outline-none"
                        onClick={(event) => event.stopPropagation()}
                      >
                        {ticker.symbol}
                      </Link>
                      {ticker.exchange && ticker.exchange.toUpperCase() !== HOME_EXCHANGE ? (
                        <span className="ml-2 text-xs text-muted-foreground">{ticker.exchange.toUpperCase()}</span>
                      ) : null}
                    </TableCell>
                    <TableCell className="max-w-[16rem] truncate">{ticker.name}</TableCell>
                    <TableCell className="hidden text-muted-foreground md:table-cell">{ticker.sector || '-'}</TableCell>
                    <TableCell className="hidden text-muted-foreground lg:table-cell">
                      {ticker.industry || '-'}
                    </TableCell>
                    <TableCell className="pr-5 text-right">
                      {ticker.index ? (
                        <Badge variant="secondary">{ticker.index}</Badge>
                      ) : (
                        <span className="text-muted-foreground">-</span>
                      )}
                    </TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </Card>
      ) : null}

      {!isLoading && !error && totalPages > 1 ? (
        <div className="flex flex-col items-start justify-between gap-3 sm:flex-row sm:items-center">
          <p className="text-sm text-muted-foreground tabular-nums">
            Showing {page * itemsPerPage + 1} to {Math.min((page + 1) * itemsPerPage, total)} of {total} results
          </p>
          <div className="flex gap-2">
            <Button variant="outline" onClick={() => setPage(Math.max(0, page - 1))} disabled={page === 0}>
              <ChevronLeft data-icon="inline-start" />
              Previous
            </Button>
            <Button
              variant="outline"
              onClick={() => setPage(Math.min(totalPages - 1, page + 1))}
              disabled={page >= totalPages - 1}
            >
              Next
              <ChevronRight data-icon="inline-end" />
            </Button>
          </div>
        </div>
      ) : null}
    </ControlShell>
  );
}

function TickersLoading() {
  return (
    <ControlShell activeSection="tickers" title="Tickers" subtitle="Loading listed symbols...">
      <Skeleton className="h-9 w-full rounded-full" />
      <Skeleton className="h-96 w-full rounded-xl" />
    </ControlShell>
  );
}

export default function TickersPage() {
  return (
    <Suspense fallback={<TickersLoading />}>
      <TickersContent />
    </Suspense>
  );
}
