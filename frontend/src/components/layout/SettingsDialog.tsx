'use client';

import { useMemo, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Pencil, RefreshCw, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { ADMIN_ACTIONS_ENABLED, addIndex, deleteIndex, updateIndex } from '@/lib/api';
import { indexesQuery, queryKeys } from '@/lib/queries';
import type { Index } from '@/types';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import { AdminActionsNotice } from './AdminActionsNotice';

// Stable reference for the "no data yet" list.
const EMPTY_INDEXES: Index[] = [];

const CODE_PATTERN = /^[A-Z0-9._-]+$/;

/** Returns an error message, or null when the fields are valid. */
function validateIndexFields(
  code: string,
  name: string,
  suffix: string,
  indexes: Index[],
  editingId: number | null,
): string | null {
  if (!code || !name) {
    return 'Index code and name are required.';
  }
  if (!CODE_PATTERN.test(code)) {
    return 'Index code can only contain letters, numbers, dot, underscore, and dash.';
  }
  if (suffix && !CODE_PATTERN.test(suffix)) {
    return 'Suffix can only contain letters, numbers, dot, underscore, and dash.';
  }
  if (indexes.some((idx) => idx.id !== editingId && idx.code.toUpperCase() === code)) {
    return `Index ${code} already exists.`;
  }
  return null;
}

interface SettingsDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function SettingsDialog({ open, onOpenChange }: SettingsDialogProps) {
  const [settingsError, setSettingsError] = useState<string | null>(null);
  const [codeInput, setCodeInput] = useState('');
  const [nameInput, setNameInput] = useState('');
  const [suffixInput, setSuffixInput] = useState('');
  const [editingIndex, setEditingIndex] = useState<Index | null>(null);
  const [editCodeInput, setEditCodeInput] = useState('');
  const [editNameInput, setEditNameInput] = useState('');
  const [editSuffixInput, setEditSuffixInput] = useState('');
  const [editIsActive, setEditIsActive] = useState(true);
  const [pendingDelete, setPendingDelete] = useState<Index | null>(null);

  const queryClient = useQueryClient();
  // The settings dialog always shows the full list (active and inactive); refetch each time it opens.
  const indexesResult = useQuery({ ...indexesQuery(), staleTime: 0, enabled: open });
  const indexes = indexesResult.data ?? EMPTY_INDEXES;
  const isIndexesLoading = indexesResult.isFetching;
  const settingsLoadError = indexesResult.error ? indexesResult.error.message : null;

  const addMutation = useMutation({ mutationFn: addIndex });
  const updateMutation = useMutation({
    mutationFn: ({ id, payload }: { id: number; payload: Parameters<typeof updateIndex>[1] }) =>
      updateIndex(id, payload),
  });
  const deleteMutation = useMutation({ mutationFn: (id: number) => deleteIndex(id, true) });
  const isAdding = addMutation.isPending;
  const isUpdating = updateMutation.isPending;
  const isDeleting = deleteMutation.isPending;
  const isBusy = isAdding || isUpdating || isDeleting;
  const writesDisabled = !ADMIN_ACTIONS_ENABLED || isBusy;

  // Every index list (active-only in the ticker filters and sync selector, full in settings) is stale
  // after a change.
  const reloadIndexes = () => queryClient.invalidateQueries({ queryKey: queryKeys.indexesAll() });

  const handleOpenChange = (nextOpen: boolean) => {
    // Keep the dialog open while a change is being saved.
    if (!nextOpen && isBusy) {
      return;
    }
    if (nextOpen) {
      setSettingsError(null);
    }
    setPendingDelete(null);
    setEditingIndex(null);
    onOpenChange(nextOpen);
  };

  const handleAddIndex = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    const code = codeInput.trim().toUpperCase();
    const name = nameInput.trim();
    const suffix = suffixInput.trim().toUpperCase();
    const validationError = validateIndexFields(code, name, suffix, indexes, null);
    if (validationError) {
      setSettingsError(validationError);
      return;
    }

    setSettingsError(null);

    try {
      const createdIndex = await addMutation.mutateAsync({ code, name, yfinance_suffix: suffix });
      await reloadIndexes();
      setCodeInput('');
      setNameInput('');
      setSuffixInput('');
      toast.success(`Index ${createdIndex.code} added.`);
    } catch (err) {
      setSettingsError(err instanceof Error ? err.message : 'Failed to add index');
    }
  };

  const openEditIndex = (index: Index) => {
    setPendingDelete(null);
    setEditingIndex(index);
    setEditCodeInput(index.code);
    setEditNameInput(index.name);
    setEditSuffixInput((index.yfinance_suffix || '').toUpperCase());
    setEditIsActive(index.is_active);
    setSettingsError(null);
  };

  const handleUpdateIndex = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    if (!editingIndex) {
      return;
    }

    const code = editCodeInput.trim().toUpperCase();
    const name = editNameInput.trim();
    const suffix = editSuffixInput.trim().toUpperCase();
    const validationError = validateIndexFields(code, name, suffix, indexes, editingIndex.id);
    if (validationError) {
      setSettingsError(validationError);
      return;
    }

    setSettingsError(null);

    try {
      const updatedIndex = await updateMutation.mutateAsync({
        id: editingIndex.id,
        payload: { code, name, yfinance_suffix: suffix, is_active: editIsActive },
      });

      await reloadIndexes();
      setEditingIndex(null);
      toast.success(`Index ${updatedIndex.code} updated.`);
    } catch (err) {
      setSettingsError(err instanceof Error ? err.message : 'Failed to update index');
    }
  };

  const handleConfirmDelete = async () => {
    if (!pendingDelete) {
      return;
    }

    setSettingsError(null);

    try {
      const deleteResult = await deleteMutation.mutateAsync(pendingDelete.id);
      await reloadIndexes();
      toast.success(deleteResult.message || `Index ${pendingDelete.code} deleted.`);
      setPendingDelete(null);
    } catch (err) {
      setSettingsError(err instanceof Error ? err.message : 'Failed to delete index');
      setPendingDelete(null);
    }
  };

  const sortedIndexes = useMemo(() => {
    return [...indexes].sort((left, right) => {
      if (left.is_active !== right.is_active) {
        return left.is_active ? -1 : 1;
      }

      return left.code.localeCompare(right.code);
    });
  }, [indexes]);

  const shownError = settingsError ?? settingsLoadError;

  return (
    <>
      <Dialog open={open} onOpenChange={handleOpenChange}>
        <DialogContent className="flex max-h-[90vh] flex-col gap-0 p-0 sm:max-w-3xl">
          <DialogHeader className="border-b px-6 py-5">
            <DialogTitle className="text-xl font-bold">Settings</DialogTitle>
            <DialogDescription>Manage the stock indexes that StockHub syncs.</DialogDescription>
          </DialogHeader>

          <div className="flex-1 space-y-8 overflow-y-auto px-6 py-6">
            {shownError ? <ErrorNotice message={shownError} onDismiss={() => setSettingsError(null)} /> : null}

            <section className="space-y-4" aria-labelledby="add-index-title">
              <div>
                <h3 id="add-index-title" className="text-base font-bold">
                  Add an index
                </h3>
                <p className="text-sm text-muted-foreground">
                  The code and suffix are what Yahoo Finance uses, for example .JK for IDX; US listings have no suffix.
                </p>
              </div>
              <AdminActionsNotice />

              <form
                onSubmit={handleAddIndex}
                className="grid items-end gap-3 md:grid-cols-[120px_minmax(0,1fr)_140px_auto]"
              >
                <div className="space-y-1.5">
                  <Label htmlFor="index-code">Code</Label>
                  <Input
                    id="index-code"
                    value={codeInput}
                    onChange={(event) => setCodeInput(event.target.value.toUpperCase())}
                    placeholder="LQ45"
                    maxLength={12}
                    disabled={writesDisabled}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="index-name">Name</Label>
                  <Input
                    id="index-name"
                    value={nameInput}
                    onChange={(event) => setNameInput(event.target.value)}
                    placeholder="LQ45 Index"
                    disabled={writesDisabled}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="index-suffix">Suffix</Label>
                  <Input
                    id="index-suffix"
                    value={suffixInput}
                    onChange={(event) => setSuffixInput(event.target.value.toUpperCase())}
                    placeholder=".JK"
                    maxLength={12}
                    disabled={writesDisabled}
                  />
                </div>
                <Button type="submit" disabled={writesDisabled}>
                  {isAdding ? 'Adding...' : 'Add Index'}
                </Button>
              </form>
            </section>

            <section className="space-y-4" aria-labelledby="current-indexes-title">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <h3 id="current-indexes-title" className="text-base font-bold">
                    Current indexes
                  </h3>
                  <p className="text-sm text-muted-foreground">Active indexes are listed first.</p>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => void indexesResult.refetch()}
                  disabled={isIndexesLoading || isBusy}
                >
                  <RefreshCw data-icon="inline-start" className={isIndexesLoading ? 'animate-spin' : ''} />
                  Refresh
                </Button>
              </div>

              {isIndexesLoading ? (
                <div className="space-y-2">
                  <Skeleton className="h-16 rounded-lg" />
                  <Skeleton className="h-16 rounded-lg" />
                </div>
              ) : sortedIndexes.length === 0 ? (
                <p className="rounded-lg border border-dashed p-4 text-sm text-muted-foreground">
                  No indexes yet. Add one above.
                </p>
              ) : (
                <ul className="divide-y rounded-lg border">
                  {sortedIndexes.map((idx) => (
                    <li key={idx.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-sm font-semibold">{idx.code}</span>
                          <Badge variant={idx.is_active ? 'secondary' : 'outline'}>
                            {idx.is_active ? 'Active' : 'Inactive'}
                          </Badge>
                        </div>
                        <p className="mt-1 truncate text-sm text-muted-foreground">
                          {idx.name} · Suffix {idx.yfinance_suffix || 'none'}
                        </p>
                      </div>

                      <div className="flex flex-wrap justify-end gap-2">
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => openEditIndex(idx)}
                          aria-label={`Edit index ${idx.code}`}
                          disabled={writesDisabled}
                        >
                          <Pencil data-icon="inline-start" />
                          Edit
                        </Button>
                        <Button
                          variant="destructive"
                          size="sm"
                          onClick={() => setPendingDelete(idx)}
                          aria-label={`Delete index ${idx.code}`}
                          disabled={writesDisabled}
                        >
                          <Trash2 data-icon="inline-start" />
                          Delete
                        </Button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        </DialogContent>
      </Dialog>

      <Dialog
        open={editingIndex !== null}
        onOpenChange={(nextOpen) => {
          if (!nextOpen && !isUpdating) {
            setEditingIndex(null);
          }
        }}
      >
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Edit {editingIndex?.code}</DialogTitle>
            <DialogDescription>Change the code, name, suffix or whether StockHub syncs it.</DialogDescription>
          </DialogHeader>

          <form onSubmit={handleUpdateIndex} className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="edit-index-code">Code</Label>
                <Input
                  id="edit-index-code"
                  value={editCodeInput}
                  onChange={(event) => setEditCodeInput(event.target.value.toUpperCase())}
                  maxLength={12}
                  disabled={isUpdating}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="edit-index-suffix">Suffix</Label>
                <Input
                  id="edit-index-suffix"
                  value={editSuffixInput}
                  onChange={(event) => setEditSuffixInput(event.target.value.toUpperCase())}
                  placeholder=".JK"
                  maxLength={12}
                  disabled={isUpdating}
                />
              </div>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="edit-index-name">Name</Label>
              <Input
                id="edit-index-name"
                value={editNameInput}
                onChange={(event) => setEditNameInput(event.target.value)}
                disabled={isUpdating}
              />
            </div>
            <div className="flex items-center justify-between rounded-lg border px-4 py-3">
              <Label htmlFor="edit-index-active">Sync this index</Label>
              <Switch
                id="edit-index-active"
                checked={editIsActive}
                onCheckedChange={setEditIsActive}
                disabled={isUpdating}
              />
            </div>

            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setEditingIndex(null)} disabled={isUpdating}>
                Cancel
              </Button>
              <Button type="submit" disabled={isUpdating}>
                {isUpdating ? 'Saving...' : 'Save Changes'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <AlertDialog
        open={pendingDelete !== null}
        onOpenChange={(nextOpen) => {
          if (!nextOpen && !isDeleting) {
            setPendingDelete(null);
          }
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete {pendingDelete?.code}?</AlertDialogTitle>
            <AlertDialogDescription>
              This removes {pendingDelete?.code} from the index list. You cannot undo it.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={isDeleting}>Cancel</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={(event) => {
                // Keep the dialog open until the request finishes.
                event.preventDefault();
                void handleConfirmDelete();
              }}
              disabled={isDeleting}
            >
              {isDeleting ? 'Deleting...' : 'Delete Index'}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}
