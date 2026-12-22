'use client';

import { Fragment, type ReactNode } from 'react';
import {
  flexRender,
  rowExpandingFeature,
  tableFeatures,
  useTable,
  type ColumnDef,
  type RowData,
} from '@tanstack/react-table';
import { Card } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { useIsMobile } from '@/hooks/use-mobile';

const resultsTableFeatures = tableFeatures({
  rowExpandingFeature,
});

export type ResultsTableColumnDef<T extends RowData> = ColumnDef<typeof resultsTableFeatures, T>;

interface ResultsTableProps<T extends RowData> {
  columns: ResultsTableColumnDef<T>[];
  /** The rows of the current page; paging and filtering happen in the page (they drive the URL). */
  rows: T[];
  getRowId: (row: T) => string;
  isLoading: boolean;
  emptyMessage: string;
  loadingLabel: string;
  /** Optional expandable sub-row renderer powered by TanStack Table v9 `rowExpandingFeature`. */
  renderExpandedRow?: (row: T) => ReactNode;
  /** The row as a compact card; below the md breakpoint a list of cards replaces the table (#362). */
  renderCard?: (row: T, card: { expanded: boolean; onToggle: () => void }) => ReactNode;
}

const SKELETON_ROWS = 6;

/** shadcn Table rendered through TanStack Table, or a list of cards on a phone; one look for both screener modes. */
export function ResultsTable<T extends RowData>({
  columns,
  rows,
  getRowId,
  isLoading,
  emptyMessage,
  loadingLabel,
  renderExpandedRow,
  renderCard,
}: ResultsTableProps<T>) {
  const isMobile = useIsMobile();
  const table = useTable({
    features: resultsTableFeatures,
    data: rows,
    columns,
    getRowId: (row) => getRowId(row),
    getRowCanExpand: renderExpandedRow || renderCard ? () => true : undefined,
  });

  if (isMobile && renderCard) {
    if (!isLoading && rows.length === 0) {
      return <Card className="px-4 py-10 text-center text-muted-foreground">{emptyMessage}</Card>;
    }
    return (
      <ul className="space-y-3" aria-label="Results" aria-busy={isLoading || undefined}>
        {isLoading
          ? Array.from({ length: SKELETON_ROWS }, (_, row) => (
              <li key={row}>
                {row === 0 ? <span className="sr-only">{loadingLabel}</span> : null}
                <Skeleton className="h-56 w-full rounded-xl" />
              </li>
            ))
          : table.getRowModel().rows.map((row) => (
              <li key={row.id} data-testid="screener-card">
                {renderCard(row.original, { expanded: row.getIsExpanded(), onToggle: () => row.toggleExpanded() })}
              </li>
            ))}
      </ul>
    );
  }

  const tableElement = (
    <Table aria-busy={isLoading || undefined}>
      <TableHeader>
        {table.getHeaderGroups().map((headerGroup) => (
          <TableRow key={headerGroup.id} className="hover:bg-transparent">
            {headerGroup.headers.map((header) => (
              <TableHead
                key={header.id}
                className="h-10 text-xs font-semibold text-muted-foreground first:pl-5 last:pr-5"
              >
                {header.isPlaceholder ? null : flexRender(header.column.columnDef.header, header.getContext())}
              </TableHead>
            ))}
          </TableRow>
        ))}
      </TableHeader>
      <TableBody>
        {isLoading ? (
          Array.from({ length: SKELETON_ROWS }, (_, row) => (
            <TableRow key={row} className="hover:bg-transparent">
              {columns.map((_, col) => (
                <TableCell key={col} className="h-14 first:pl-5 last:pr-5">
                  <Skeleton className="h-4 w-full max-w-24" />
                </TableCell>
              ))}
            </TableRow>
          ))
        ) : table.getRowModel().rows.length === 0 ? (
          <TableRow className="hover:bg-transparent">
            <TableCell colSpan={columns.length} className="py-14 text-center text-muted-foreground">
              {emptyMessage}
            </TableCell>
          </TableRow>
        ) : (
          table.getRowModel().rows.map((row) => (
            <Fragment key={row.id}>
              <TableRow className="h-14">
                {row.getAllCells().map((cell) => (
                  <TableCell key={cell.id} className="whitespace-nowrap first:pl-5 last:pr-5">
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </TableCell>
                ))}
              </TableRow>
              {renderExpandedRow && row.getIsExpanded() ? (
                <TableRow className="bg-muted/25 hover:bg-muted/25">
                  <TableCell colSpan={columns.length} className="whitespace-normal px-5 py-4">
                    {renderExpandedRow(row.original)}
                  </TableCell>
                </TableRow>
              ) : null}
            </Fragment>
          ))
        )}
      </TableBody>
      {isLoading ? <caption className="sr-only">{loadingLabel}</caption> : null}
    </Table>
  );

  return <Card className="gap-0 py-0">{tableElement}</Card>;
}
