'use client';

import { Suspense } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { ArrowLeftRight, Info } from 'lucide-react';
import { ErrorNotice } from '@/components/common/ErrorNotice';
import { VersionCompareTable } from '@/components/detectors/VersionCompareTable';
import { ControlShell } from '@/components/layout/ControlShell';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';
import { ApiError } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { detectorsQuery, indexesQuery, versionCompareQuery } from '@/lib/queries';
import { LOW_SAMPLE_THRESHOLD } from '@/lib/signalAudit';
import {
  VERSION_COMPARE_PATH,
  buildVersionCompareSearchParams,
  parseVersionCompareUrlState,
  toVersionCompareParams,
  type VersionCompareUrlState,
} from '@/lib/versionCompare';

const TITLE = 'Detector versions';
const SUBTITLE = 'Compare how two versions of a detector graded on the same history, horizon by horizon.';
// Radix Select items cannot have an empty value, so "all markets" uses a sentinel.
const ALL = '__all__';

function VersionCompareContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const state = parseVersionCompareUrlState((key) => searchParams.get(key));
  const detectorsResult = useQuery(detectorsQuery());
  const detectors = detectorsResult.data?.detectors ?? [];
  const indexes = useQuery(indexesQuery(true)).data ?? [];

  const detectorId = state.detector ?? detectors.find((d) => d.id === 'divergence')?.id ?? detectors[0]?.id ?? null;
  const compare = useQuery({
    ...versionCompareQuery(toVersionCompareParams(detectorId ?? '', state)),
    enabled: detectorId !== null,
    placeholderData: keepPreviousData,
  });

  const navigate = (next: VersionCompareUrlState) => {
    const query = buildVersionCompareSearchParams(next);
    router.replace(query ? `${VERSION_COMPARE_PATH}?${query}` : VERSION_COMPARE_PATH, { scroll: false });
  };

  const data = compare.data && compare.data.detector_id === detectorId ? compare.data : undefined;
  const versions = data?.versions ?? [];
  const versionA = data?.version_a ?? state.versionA;
  const versionB = data?.version_b ?? state.versionB;
  const detectorName = (id: string) => detectors.find((d) => d.id === id)?.name ?? id;

  const pickVersion = (side: 'a' | 'b', value: string) => {
    // Picking the other side's version swaps the two instead of asking for an a = b compare.
    const a = side === 'a' ? value : value === versionA ? versionB : versionA;
    const b = side === 'b' ? value : value === versionB ? versionA : versionB;
    navigate({ ...state, detector: detectorId, versionA: a, versionB: b });
  };

  const error = compare.error;
  const errorTitle =
    error instanceof ApiError && error.status === 400
      ? 'Nothing to compare'
      : error instanceof ApiError && error.status === 404
        ? 'Version or scope not found'
        : 'Could not load the comparison';

  return (
    <ControlShell activeSection="versions" title={TITLE} subtitle={SUBTITLE}>
      <div role="note" className="flex gap-3 rounded-lg border bg-muted/30 p-4 text-sm">
        <Info className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        <p className="text-muted-foreground">
          A version only beats the other when both have at least {LOW_SAMPLE_THRESHOLD} resolved signals and the 95%
          confidence intervals of the excess over a random entry do not overlap. Smaller gaps are noise. This is a
          research view, not a trade recommendation.
        </p>
      </div>

      <section aria-labelledby="compare-pickers-title" className="flex flex-wrap items-end gap-4">
        <h2 id="compare-pickers-title" className="sr-only">
          Choose what to compare
        </h2>
        <div className="space-y-1.5">
          <Label htmlFor="compare-detector">Detector</Label>
          <Select
            value={detectorId ?? undefined}
            disabled={detectors.length === 0}
            onValueChange={(value) => navigate({ ...state, detector: value, versionA: null, versionB: null })}
          >
            <SelectTrigger id="compare-detector" className="w-60">
              <SelectValue placeholder="Loading detectors…" />
            </SelectTrigger>
            <SelectContent>
              {detectors.map((d) => (
                <SelectItem key={d.id} value={d.id}>
                  {d.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="compare-version-a">Version A (baseline)</Label>
          <Select
            value={versionA ?? undefined}
            disabled={versions.length < 2}
            onValueChange={(value) => pickVersion('a', value)}
          >
            <SelectTrigger id="compare-version-a" className="w-40">
              <SelectValue placeholder="—" />
            </SelectTrigger>
            <SelectContent>
              {versions.map((v) => (
                <SelectItem key={v} value={v}>
                  {v}
                  {v === data?.default_version ? ' (default)' : ''}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <Button
          variant="outline"
          size="icon"
          aria-label="Swap versions A and B"
          title="Swap versions A and B"
          disabled={!versionA || !versionB}
          onClick={() => navigate({ ...state, detector: detectorId, versionA: versionB, versionB: versionA })}
        >
          <ArrowLeftRight aria-hidden="true" />
        </Button>

        <div className="space-y-1.5">
          <Label htmlFor="compare-version-b">Version B (candidate)</Label>
          <Select
            value={versionB ?? undefined}
            disabled={versions.length < 2}
            onValueChange={(value) => pickVersion('b', value)}
          >
            <SelectTrigger id="compare-version-b" className="w-40">
              <SelectValue placeholder="—" />
            </SelectTrigger>
            <SelectContent>
              {versions.map((v) => (
                <SelectItem key={v} value={v}>
                  {v}
                  {v === data?.default_version ? ' (default)' : ''}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="compare-scope">Scope</Label>
          <Select
            value={state.index ?? ALL}
            onValueChange={(value) => navigate({ ...state, detector: detectorId, index: value === ALL ? null : value })}
          >
            <SelectTrigger id="compare-scope" className="w-44">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>All markets</SelectItem>
              {indexes.map((index) => (
                <SelectItem key={index.id} value={index.code}>
                  {index.code}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </section>

      {detectorsResult.error ? (
        <ErrorNotice title="Could not load detectors" message={detectorsResult.error.message} />
      ) : null}

      {error ? (
        <ErrorNotice title={errorTitle} message={error.message} />
      ) : data ? (
        <section aria-labelledby="compare-results-title" className="space-y-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 id="compare-results-title" className="text-base font-semibold">
              {detectorName(data.detector_id)}: {data.version_a} vs {data.version_b}
            </h2>
            <p className="text-xs text-muted-foreground">
              Scope {data.scope === 'ALL' ? 'all markets' : data.scope}
              {data.computed_at ? ` · stats from ${formatDate(data.computed_at)}` : ' · no stats computed yet'}
            </p>
          </div>
          <VersionCompareTable horizons={data.horizons} versionA={data.version_a} versionB={data.version_b} />
        </section>
      ) : detectorId !== null || detectorsResult.isPending ? (
        <div className="grid gap-4 2xl:grid-cols-2" aria-busy="true" aria-label="Loading comparison">
          {[0, 1].map((i) => (
            <Skeleton key={i} className="h-72 w-full" />
          ))}
        </div>
      ) : null}
    </ControlShell>
  );
}

export default function DetectorVersionComparePage() {
  return (
    <Suspense fallback={null}>
      <VersionCompareContent />
    </Suspense>
  );
}
