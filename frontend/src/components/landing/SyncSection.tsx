'use client';

import { useEffect, useState, useCallback } from 'react';
import { useQuery } from '@tanstack/react-query';
import type { Index, SyncIdleStatus, SyncProgress, SyncProgressResult } from '@/types';
import { ADMIN_ACTIONS_ENABLED, startSync, getSyncProgress, stopSync } from '@/lib/api';
import { indexesQuery } from '@/lib/queries';
import { AdminActionsNotice } from '@/components/layout/AdminActionsNotice';
import { CircleCheck, RefreshCw, Square, Upload } from 'lucide-react';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import { formatPercent } from '@/lib/format';

const ACTIVE_SYNC_STORAGE_KEY = 'stockhub.active-sync-id';

// Stable reference for the "no data yet" list.
const EMPTY_INDEXES: Index[] = [];

const isIdleStatus = (progress: SyncProgressResult): progress is SyncIdleStatus => {
  return progress.status === 'idle';
};

const isTerminalStatus = (status: SyncProgress['status']) => {
  return status === 'completed' || status === 'failed' || status === 'cancelled';
};

const isNotFoundError = (error: unknown) => {
  return error instanceof Error && error.message.includes('404');
};

export function SyncSection() {
  const indexesResult = useQuery(indexesQuery(true));
  const indexes = indexesResult.data ?? EMPTY_INDEXES;
  const isLoading = indexesResult.isPending;
  // The user's choice wins; until they pick one, the first active index is selected.
  const [chosenIndex, setSelectedIndex] = useState<string>('');
  const selectedIndex = chosenIndex || (indexes.find((idx) => idx.is_active)?.code ?? '');
  const [isSyncing, setIsSyncing] = useState(false);
  const [isStopping, setIsStopping] = useState(false);
  const [syncProgress, setSyncProgress] = useState<SyncProgress | null>(null);
  const [syncError, setError] = useState<string | null>(null);
  // Sync errors replace the index-loading error once an action has failed or been retried.
  const error = syncError ?? (indexesResult.error ? indexesResult.error.message : null);
  const [syncId, setSyncId] = useState<string | null>(null);

  // Poll for sync progress when syncing
  const pollProgress = useCallback(async (currentSyncId: string) => {
    try {
      const progress = await getSyncProgress(currentSyncId);
      if (isIdleStatus(progress)) {
        setSyncProgress(null);
        setIsSyncing(false);
        setSyncId(null);
        localStorage.removeItem(ACTIVE_SYNC_STORAGE_KEY);
        return false;
      }

      setSyncProgress(progress);

      if (isTerminalStatus(progress.status)) {
        setIsSyncing(false);
        setSyncId(null);
        localStorage.removeItem(ACTIVE_SYNC_STORAGE_KEY);

        if (progress.status === 'failed') {
          setError('Sync failed. Please try again.');
        } else {
          setError(null);
        }

        return false;
      }

      setIsSyncing(true);
      return true;
    } catch (err) {
      console.error('Error polling progress:', err);

      // Clean up stale sync id if backend no longer knows this job.
      if (isNotFoundError(err)) {
        setIsSyncing(false);
        setSyncId(null);
        localStorage.removeItem(ACTIVE_SYNC_STORAGE_KEY);
        return false;
      }

      return true;
    }
  }, []);

  const restoreActiveSyncFromServer = useCallback(async () => {
    try {
      const activeProgress = await getSyncProgress();

      if (isIdleStatus(activeProgress) || isTerminalStatus(activeProgress.status)) {
        return false;
      }

      setSyncId(activeProgress.sync_id);
      setSyncProgress(activeProgress);
      setIsSyncing(true);
      setError(null);
      localStorage.setItem(ACTIVE_SYNC_STORAGE_KEY, activeProgress.sync_id);
      return true;
    } catch (err) {
      if (!isNotFoundError(err)) {
        console.error('Error restoring active sync:', err);
      }

      return false;
    }
  }, []);

  useEffect(() => {
    const restoreSyncState = async () => {
      const activeSyncId = localStorage.getItem(ACTIVE_SYNC_STORAGE_KEY);

      if (activeSyncId) {
        setSyncId(activeSyncId);
        const restored = await pollProgress(activeSyncId);
        if (restored) {
          return;
        }
      }

      await restoreActiveSyncFromServer();
    };

    restoreSyncState();
  }, [pollProgress, restoreActiveSyncFromServer]);

  useEffect(() => {
    if (!isSyncing || !syncId) return;

    const interval = setInterval(() => {
      pollProgress(syncId);
    }, 1000);

    return () => clearInterval(interval);
  }, [isSyncing, syncId, pollProgress]);

  const handleStartSync = async () => {
    if (!selectedIndex) return;

    setIsSyncing(true);
    setError(null);
    setSyncProgress(null);

    try {
      const response = await startSync(selectedIndex);
      setSyncId(response.sync_id);
      localStorage.setItem(ACTIVE_SYNC_STORAGE_KEY, response.sync_id);

      // Immediately fetch progress after starting
      const progress = await getSyncProgress(response.sync_id);
      if (isIdleStatus(progress)) {
        setSyncProgress(null);
        setIsSyncing(false);
        setSyncId(null);
        localStorage.removeItem(ACTIVE_SYNC_STORAGE_KEY);
        return;
      }

      setSyncProgress(progress);

      if (isTerminalStatus(progress.status)) {
        setIsSyncing(false);
        setSyncId(null);
        localStorage.removeItem(ACTIVE_SYNC_STORAGE_KEY);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start sync');
      setIsSyncing(false);
      setSyncId(null);
      localStorage.removeItem(ACTIVE_SYNC_STORAGE_KEY);
    }
  };

  const handleStopSync = async () => {
    if (!syncId) return;

    setIsStopping(true);
    setError(null);

    try {
      const response = await stopSync(syncId);
      setIsSyncing(false);
      setSyncId(null);
      localStorage.removeItem(ACTIVE_SYNC_STORAGE_KEY);

      try {
        const progress = await getSyncProgress(response.sync_id);
        if (!isIdleStatus(progress)) {
          setSyncProgress(progress);
        }
      } catch {
        setSyncProgress((prev) => {
          if (!prev) return null;
          return {
            ...prev,
            status: 'cancelled',
            progress: {
              ...prev.progress,
              current_ticker: null,
              estimated_remaining_seconds: 0,
            },
          };
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to stop sync');
    } finally {
      setIsStopping(false);
    }
  };

  const formatTime = (seconds: number | null) => {
    if (seconds === null || seconds === undefined) return '--:--';
    const mins = Math.floor(seconds / 60);
    const secs = seconds % 60;
    return `${mins}:${secs.toString().padStart(2, '0')}`;
  };

  const progress = syncProgress?.progress;

  return (
    <Card role="region" className="gap-5 px-6 py-6" aria-labelledby="sync-title">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 id="sync-title" className="text-lg font-bold">
            Data sync
          </h3>
          <p className="text-sm text-muted-foreground">Pull the latest prices for one index.</p>
        </div>
        {isSyncing ? (
          <Badge variant="secondary" className="gap-1.5">
            <RefreshCw className="animate-spin" />
            Syncing
          </Badge>
        ) : null}
      </div>

      {error ? <ErrorNotice message={error} /> : null}

      {isLoading ? (
        <div className="space-y-3" aria-hidden="true">
          <Skeleton className="h-9 rounded-full" />
          <Skeleton className="h-9 rounded-full" />
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
          <div className="space-y-1.5">
            <Label htmlFor="index-select">Index</Label>
            <Select value={selectedIndex} onValueChange={setSelectedIndex} disabled={isSyncing}>
              <SelectTrigger id="index-select" className="w-full">
                <SelectValue placeholder="Select an index" />
              </SelectTrigger>
              <SelectContent>
                {indexes.map((idx) => (
                  <SelectItem key={idx.code} value={idx.code}>
                    {idx.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          {isSyncing ? (
            <Button
              variant="destructive"
              onClick={handleStopSync}
              disabled={!ADMIN_ACTIONS_ENABLED || isStopping || !syncId}
            >
              {isStopping ? (
                <RefreshCw data-icon="inline-start" className="animate-spin" />
              ) : (
                <Square data-icon="inline-start" />
              )}
              {isStopping ? 'Stopping...' : 'Stop Sync'}
            </Button>
          ) : (
            <Button onClick={handleStartSync} disabled={!ADMIN_ACTIONS_ENABLED || !selectedIndex}>
              <Upload data-icon="inline-start" />
              Start Sync
            </Button>
          )}
        </div>
      )}

      <AdminActionsNotice />

      {isSyncing && syncProgress && progress ? (
        <div className="space-y-4 border-t pt-4">
          <div>
            <div className="mb-2 flex justify-between text-sm">
              <span className="text-muted-foreground">Progress</span>
              <span className="font-semibold tabular-nums">{formatPercent(progress.percent_complete, 1)}</span>
            </div>
            <div
              className="h-1.5 overflow-hidden rounded-full bg-secondary"
              role="progressbar"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={Math.round(progress.percent_complete)}
              aria-label="Sync progress"
            >
              <div
                className="h-full rounded-full bg-foreground transition-[width] duration-300"
                style={{ width: `${progress.percent_complete}%` }}
              />
            </div>
          </div>

          <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border bg-border text-sm sm:grid-cols-4">
            <div className="bg-card p-3">
              <dt className="text-muted-foreground">Processing</dt>
              <dd className="mt-0.5 font-semibold">{progress.current_ticker || 'Starting...'}</dd>
            </div>
            <div className="bg-card p-3">
              <dt className="text-muted-foreground">Tickers</dt>
              <dd className="mt-0.5 font-semibold tabular-nums">
                {progress.processed_tickers} / {progress.total_tickers}
              </dd>
            </div>
            <div className="bg-card p-3">
              <dt className="text-muted-foreground">Status</dt>
              <dd className="mt-0.5 font-semibold capitalize">{syncProgress.status.replace('_', ' ')}</dd>
            </div>
            <div className="bg-card p-3">
              <dt className="text-muted-foreground">Time left</dt>
              <dd className="mt-0.5 font-semibold tabular-nums">{formatTime(progress.estimated_remaining_seconds)}</dd>
            </div>
          </dl>
        </div>
      ) : null}

      {syncProgress?.status === 'completed' ? (
        <Alert className="border-positive/35 bg-positive/10 px-4 py-3">
          <CircleCheck className="text-positive" />
          <AlertTitle className="font-semibold">Sync completed</AlertTitle>
          <AlertDescription>Processed {syncProgress.progress.total_tickers} tickers.</AlertDescription>
        </Alert>
      ) : null}

      {syncProgress?.status === 'cancelled' ? (
        <Alert className="border-warning/35 bg-warning/10 px-4 py-3">
          <Square className="text-warning" />
          <AlertTitle className="font-semibold">Sync stopped</AlertTitle>
          <AlertDescription>
            Processed {syncProgress.progress.processed_tickers} / {syncProgress.progress.total_tickers} tickers.
          </AlertDescription>
        </Alert>
      ) : null}
    </Card>
  );
}
