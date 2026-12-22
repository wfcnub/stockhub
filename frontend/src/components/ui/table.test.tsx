import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Table, TableBody, TableCell, TableRow } from './table';

function renderTable(scrollWidth: number) {
  vi.stubGlobal(
    'ResizeObserver',
    class {
      constructor(private readonly callback: () => void) {}
      observe() {
        this.callback();
      }
      disconnect() {}
    },
  );
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(358);
  vi.spyOn(HTMLElement.prototype, 'scrollWidth', 'get').mockReturnValue(scrollWidth);
  render(
    <Table aria-label="Prices">
      <TableBody>
        <TableRow>
          <TableCell>BBCA</TableCell>
        </TableRow>
      </TableBody>
    </Table>,
  );
}

describe('Table keyboard scrolling (#362)', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('is a named tab stop when it is wider than its container', () => {
    renderTable(1286);
    expect(screen.getByRole('group', { name: 'Prices, scrolls sideways' })).toHaveAttribute('tabindex', '0');
  });

  it('adds no tab stop when it fits', () => {
    renderTable(358);
    expect(screen.queryByRole('group')).not.toBeInTheDocument();
  });
});
