'use client';

import { flexRender, getCoreRowModel, useReactTable, type ColumnDef } from '@tanstack/react-table';
import { Skeleton } from '@/components/ui/skeleton';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';

interface ResultsTableProps<T> {
  columns: ColumnDef<T>[];
  /** The rows of the current page; paging and filtering happen in the page (they drive the URL). */
  rows: T[];
  getRowId: (row: T) => string;
  isLoading: boolean;
  emptyMessage: string;
  loadingLabel: string;
}

const SKELETON_ROWS = 6;

/** shadcn Table rendered through TanStack Table; one look for both screener modes. */
export function ResultsTable<T>({
  columns,
  rows,
  getRowId,
  isLoading,
  emptyMessage,
  loadingLabel,
}: ResultsTableProps<T>) {
  // TanStack Table returns new function references on every render, which the React Compiler cannot
  // memoise; this component does not pass them to memoised children, so that is fine.
  // eslint-disable-next-line react-hooks/incompatible-library
  const table = useReactTable({
    data: rows,
    columns,
    getRowId: (row) => getRowId(row),
    getCoreRowModel: getCoreRowModel(),
    manualPagination: true,
  });

  return (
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
            <TableRow key={row.id} className="h-14">
              {row.getVisibleCells().map((cell) => (
                <TableCell key={cell.id} className="whitespace-nowrap first:pl-5 last:pr-5">
                  {flexRender(cell.column.columnDef.cell, cell.getContext())}
                </TableCell>
              ))}
            </TableRow>
          ))
        )}
      </TableBody>
      {isLoading ? <caption className="sr-only">{loadingLabel}</caption> : null}
    </Table>
  );
}
