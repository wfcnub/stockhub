import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { SyncSection } from './SyncSection';

const getIndexesMock = vi.fn();
const getSyncProgressMock = vi.fn();

vi.mock('@/lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/api')>();
  return {
    ...actual,
    ADMIN_ACTIONS_ENABLED: false,
    getIndexes: (...args: unknown[]) => getIndexesMock(...args),
    getSyncProgress: (...args: unknown[]) => getSyncProgressMock(...args),
    startSync: vi.fn(),
    stopSync: vi.fn(),
  };
});

function renderSyncSection() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <SyncSection />
    </QueryClientProvider>,
  );
}

describe('SyncSection', () => {
  beforeEach(() => {
    localStorage.clear();
    getIndexesMock.mockResolvedValue([
      {
        id: 1,
        code: 'JCI',
        name: 'Jakarta Composite Index',
        ticker_suffix: '.JK',
        is_active: true,
        ticker_count: 900,
      },
    ]);
    getSyncProgressMock.mockReset();
  });

  it('treats 200 { status: "idle" } as no active sync', async () => {
    getSyncProgressMock.mockResolvedValue({ status: 'idle' });

    renderSyncSection();

    await waitFor(() => {
      expect(getSyncProgressMock).toHaveBeenCalledTimes(1);
    });
    expect(screen.queryByText(/Processed:/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Sync failed/i)).not.toBeInTheDocument();
    expect(localStorage.getItem('stockhub.active-sync-id')).toBeNull();
  });

  it('still tolerates legacy 404 from /sync/progress without showing an error', async () => {
    getSyncProgressMock.mockRejectedValue(new Error('Request failed with status code 404'));

    renderSyncSection();

    await waitFor(() => {
      expect(getSyncProgressMock).toHaveBeenCalledTimes(1);
    });
    expect(screen.queryByText(/Request failed/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Processed:/i)).not.toBeInTheDocument();
  });

  it('restores an active in_progress sync job from the server', async () => {
    getSyncProgressMock.mockResolvedValue({
      sync_id: 'sync_42',
      status: 'in_progress',
      progress: {
        total_tickers: 100,
        processed_tickers: 25,
        failed_tickers: 0,
        percent_complete: 25,
        current_ticker: 'BBCA',
        estimated_remaining_seconds: 150,
      },
    });

    renderSyncSection();

    await waitFor(() => {
      expect(screen.getByText('in progress')).toBeInTheDocument();
    });
    expect(screen.getByText('BBCA')).toBeInTheDocument();
    expect(localStorage.getItem('stockhub.active-sync-id')).toBe('sync_42');
  });
});
