import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { ResultsTable, type ResultsTableColumnDef } from './ResultsTable';

interface SampleRow {
  id: string;
  symbol: string;
  score: number;
}

const columns: ResultsTableColumnDef<SampleRow>[] = [
  {
    id: 'symbol',
    header: 'Symbol',
    cell: ({ row }) => <span>{row.original.symbol}</span>,
  },
  {
    id: 'score',
    header: 'Score',
    cell: ({ row }) => <span>{row.original.score}</span>,
  },
];

describe('ResultsTable', () => {
  it('renders headers and cells for rows using TanStack Table v9', () => {
    render(
      <ResultsTable
        columns={columns}
        rows={[
          { id: '1', symbol: 'BBCA', score: 92 },
          { id: '2', symbol: 'BBRI', score: 85 },
        ]}
        getRowId={(row) => row.id}
        isLoading={false}
        emptyMessage="Nothing here"
        loadingLabel="Loading..."
      />,
    );

    expect(screen.getByRole('columnheader', { name: 'Symbol' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Score' })).toBeInTheDocument();
    expect(screen.getByText('BBCA')).toBeInTheDocument();
    expect(screen.getByText('92')).toBeInTheDocument();
    expect(screen.getByText('BBRI')).toBeInTheDocument();
    expect(screen.getByText('85')).toBeInTheDocument();
  });

  it('shows the empty message when there are no rows', () => {
    render(
      <ResultsTable
        columns={columns}
        rows={[]}
        getRowId={(row) => row.id}
        isLoading={false}
        emptyMessage="No signals match."
        loadingLabel="Loading..."
      />,
    );

    expect(screen.getByText('No signals match.')).toBeInTheDocument();
  });

  it('expands and collapses sub-rows via TanStack Table v9 rowExpandingFeature', async () => {
    const user = userEvent.setup();
    const expandableCols: ResultsTableColumnDef<SampleRow>[] = [
      ...columns,
      {
        id: 'expand',
        header: 'Audit',
        cell: ({ row }) => (
          <button type="button" onClick={row.getToggleExpandedHandler()}>
            Toggle {row.original.symbol}
          </button>
        ),
      },
    ];

    render(
      <ResultsTable
        columns={expandableCols}
        rows={[{ id: '1', symbol: 'BBCA', score: 92 }]}
        getRowId={(row) => row.id}
        isLoading={false}
        emptyMessage="Empty"
        loadingLabel="Loading..."
        renderExpandedRow={(row) => <div>Expanded detail for {row.symbol}</div>}
      />,
    );

    expect(screen.queryByText('Expanded detail for BBCA')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Toggle BBCA' }));
    expect(screen.getByText('Expanded detail for BBCA')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Toggle BBCA' }));
    expect(screen.queryByText('Expanded detail for BBCA')).not.toBeInTheDocument();
  });
});
