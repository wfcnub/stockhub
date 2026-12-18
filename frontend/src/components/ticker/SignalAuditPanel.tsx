'use client';

import { useState } from 'react';
import Link from 'next/link';
import { NotebookPen, X } from 'lucide-react';
import type {
  AuditStats,
  SignalHistoryEvent,
  SignalOutcomeStatus,
  SimilarAuditStats,
  SimilarSignalsResponse,
  TickerSignalHistoryResponse,
} from '@/types';
import {
  CHART_DETECTOR_REGISTRY,
  SIGNAL_AUDIT_HORIZONS,
  type DetectorId,
  type DetectorRegistryEntry,
  type SignalAuditHorizon,
  toggleDetector,
} from '@/lib/chartPageState';
import {
  ALL_MARKETS_SCOPE,
  EDGE_ALL_MARKETS_LABEL,
  THIS_TICKER_SCOPE,
  collectDetectorMarketRatings,
  CURRENT_LISTINGS_ONLY_HINT,
  describeTrackRecordCoverage,
  describeTrackRecordEdge,
  formatRatePct,
  formatSignedPct,
  formatStrategyLabel,
  formatWinRateDisplay,
  getOutcomeAtHorizon,
  getStatusLabel,
  hasMarketRating,
  isLowSample,
  marketRatingItemToSignalRating,
  statsScopeFromApi,
  toEdgeStatus,
} from '@/lib/signalAudit';
import type { StatsScope } from '@/lib/signalAudit';
import { formatPrice } from '@/lib/format';
import { JOURNAL_WRITES_ENABLED } from '@/lib/api';
import { PAPER_TRADE_NOTE, buildPaperTradeHref } from '@/lib/journal';
import { EdgeStatusBadge } from '@/components/common/EdgeStatusBadge';
import { MaturityBadge } from '@/components/common/MaturityBadge';
import { StatsScopeTag } from '@/components/common/StatsScopeTag';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Separator } from '@/components/ui/separator';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { cn } from '@/lib/utils';

export interface SignalAuditPanelProps {
  symbol: string;
  /** The ticker's home index (e.g. `JCI`), the scope of its similar-setup stats (#323). */
  homeIndex?: string | null;
  detectors?: readonly DetectorRegistryEntry[];
  histLayers: DetectorId[];
  horizon: SignalAuditHorizon;
  selectedSignalId: string | null;
  history?: TickerSignalHistoryResponse;
  historyLoading?: boolean;
  historyError?: string | null;
  selectedEvent?: SignalHistoryEvent | null;
  similarSignals?: SimilarSignalsResponse;
  similarLoading?: boolean;
  onHistLayersChange: (next: DetectorId[]) => void;
  onHorizonChange: (horizon: SignalAuditHorizon) => void;
  onSelectSignal?: (signalId: string | null) => void;
  onClearSelectedSignal: () => void;
  onClose?: () => void;
}

function statusBadgeClass(status: SignalOutcomeStatus): string {
  switch (status) {
    case 'hit':
      return 'border-positive/40 bg-positive/10 text-positive';
    case 'miss':
      return 'border-negative/40 bg-negative/10 text-negative';
    case 'invalidated':
      return 'border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300';
    case 'pending':
      return 'border-border bg-muted text-muted-foreground';
  }
}

function verdictTextClass(
  verdict: ReturnType<typeof describeTrackRecordEdge>['verdict'],
  allowPositive = false,
): string {
  switch (verdict) {
    case 'positive':
      return allowPositive ? 'text-positive' : 'text-foreground';
    case 'negative':
      return 'text-negative';
    default:
      return 'text-muted-foreground';
  }
}

function AuditStatsCard({
  title,
  stats,
  horizon,
  matchedKeys,
  direction = null,
  maturity,
  scope,
}: {
  title: string;
  stats: AuditStats | SimilarAuditStats | undefined;
  horizon: SignalAuditHorizon;
  matchedKeys?: Record<string, string>;
  direction?: string | null;
  maturity?: DetectorRegistryEntry['maturity'];
  /** Where the numbers come from (#323). */
  scope?: StatsScope;
}) {
  if (!stats || (stats.n === 0 && stats.pending === 0)) {
    return (
      <div className="space-y-1.5 rounded-lg border border-dashed bg-muted/20 p-3 text-xs">
        <div className="flex items-center justify-between gap-2">
          <span className="flex items-center gap-1.5">
            <span className="font-medium text-foreground">{title}</span>
            <StatsScopeTag scope={scope} />
          </span>
          <Badge variant="outline" className="text-[10px]">
            Low sample
          </Badge>
        </div>
        <p className="text-muted-foreground leading-relaxed">
          No historical signals recorded yet at +{horizon}d. Stats populate after the backfill completes.
        </p>
      </div>
    );
  }

  const winDisplay = formatWinRateDisplay(stats);
  const edge = describeTrackRecordEdge(stats);
  const keyEntries = matchedKeys ? Object.entries(matchedKeys) : [];

  return (
    <div className="space-y-2.5 rounded-lg border bg-card p-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex items-center gap-1.5">
          <span className="font-semibold text-foreground">{title}</span>
          <MaturityBadge maturity={maturity} />
          <StatsScopeTag scope={scope} />
        </div>
        {winDisplay.lowSample ? (
          <Badge variant="secondary" className="text-[10px]">
            Low sample (n={stats.n})
          </Badge>
        ) : (
          <Badge variant="outline" className="text-[10px] tabular-nums">
            n={stats.n}
          </Badge>
        )}
      </div>

      {keyEntries.length > 0 ? (
        <div className="flex flex-wrap gap-1">
          {keyEntries.map(([key, value]) => (
            <Badge key={key} variant="outline" className="h-5 px-1.5 text-[10px] font-normal">
              {key}: {value}
            </Badge>
          ))}
        </div>
      ) : null}

      <div className="grid grid-cols-2 gap-2 tabular-nums">
        <div className="rounded-md bg-muted/40 p-2">
          <div className="text-[10px] text-muted-foreground">{winDisplay.lowSample ? 'Resolved hits' : 'Win rate'}</div>
          <div className="text-sm font-semibold text-foreground">{winDisplay.primary}</div>
          <div className="text-[10px] text-muted-foreground">{winDisplay.secondary}</div>
        </div>
        <div className="rounded-md bg-muted/40 p-2">
          <div className="text-[10px] text-muted-foreground">Expectancy (net)</div>
          <div
            className={cn(
              'text-sm font-semibold',
              stats.expectancy_pct !== null && stats.expectancy_pct > 0
                ? 'text-positive'
                : stats.expectancy_pct !== null && stats.expectancy_pct < 0
                  ? 'text-negative'
                  : 'text-foreground',
            )}
          >
            {formatSignedPct(stats.expectancy_pct)}
          </div>
          <div className="text-[10px] text-muted-foreground">
            Inv {formatRatePct(stats.invalidation_rate)}
            {stats.pending > 0 ? ` · ${stats.pending} pend` : ''}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-2 text-[11px] text-muted-foreground tabular-nums">
        <div>Avg MFE: {formatSignedPct(stats.avg_mfe_pct)}</div>
        <div>Avg MAE: {formatSignedPct(stats.avg_mae_pct)}</div>
      </div>

      <div className="space-y-1 border-t pt-2">
        <div
          className={cn(
            'text-[11px] font-medium',
            verdictTextClass(edge.verdict, Boolean(stats.actionable && !stats.info_only)),
          )}
        >
          {edge.label}
        </div>
        {edge.detail ? <div className="text-[10px] text-muted-foreground tabular-nums">{edge.detail}</div> : null}
        <TrackRecordCoverage inactive={stats.inactive_ticker_count} testId="track-record-coverage" />
        {matchedKeys && hasMarketRating(stats) ? (
          <div className="flex flex-wrap items-center gap-1.5 pt-1" data-testid="similar-strategy-rating">
            <span className="text-[10px] text-muted-foreground">
              Strategy rating{stats.rating_market_label ? ` (${stats.rating_market_label})` : ''}:
            </span>
            <EdgeStatusBadge rating={stats} direction={direction} />
          </div>
        ) : null}
      </div>
    </div>
  );
}

function TrackRecordCoverage({
  inactive,
  provisional,
  testId,
}: {
  inactive?: number | null;
  provisional?: number | null;
  testId: string;
}) {
  const { note, text } = describeTrackRecordCoverage({ inactive, provisional });
  if (!note && !text) return null;
  return (
    <div
      className="text-[10px] text-muted-foreground"
      data-testid={testId}
      title={note ? CURRENT_LISTINGS_ONLY_HINT : undefined}
    >
      {note ? <span className="font-medium">{note}</span> : null}
      {note && text ? ' · ' : null}
      {text}
    </div>
  );
}

function PinnedSignalInspector({
  symbol,
  event,
  detectorLabel,
  horizon,
  similarSignals,
  similarLoading,
  onClear,
}: {
  symbol: string;
  event: SignalHistoryEvent;
  detectorLabel: string;
  horizon: SignalAuditHorizon;
  similarSignals?: SimilarSignalsResponse;
  similarLoading?: boolean;
  onClear: () => void;
}) {
  const activeOutcome = getOutcomeAtHorizon(event, horizon);
  const feeBps = activeOutcome?.fee_bps ?? 40;

  return (
    <div className="space-y-3 rounded-lg border bg-muted/20 p-3 text-xs" data-testid="signal-inspector">
      <div className="flex items-start justify-between gap-2">
        <div className="space-y-0.5">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-semibold text-foreground">{detectorLabel}</span>
            <MaturityBadge maturity={event.maturity} />
          </div>
          <div className="text-[11px] text-muted-foreground tabular-nums">
            {event.signal_date} · {event.direction} · {event.sub_type}
          </div>
          {hasMarketRating(event) ? (
            <div className="flex flex-wrap items-center gap-1.5 pt-1" data-testid="pinned-strategy-rating">
              <span className="text-[10px] text-muted-foreground">
                Strategy rating{event.rating_market_label ? ` (${event.rating_market_label})` : ''}:
              </span>
              <EdgeStatusBadge rating={event} direction={event.direction} />
            </div>
          ) : null}
        </div>
        <div className="flex shrink-0 items-center gap-1">
          {JOURNAL_WRITES_ENABLED ? (
            <Button asChild variant="outline" size="sm" className="h-7 gap-1 px-2 text-[11px]">
              <Link
                href={buildPaperTradeHref({
                  symbol,
                  detector: detectorLabel,
                  subType: event.sub_type,
                  signalDate: event.signal_date.slice(0, 10),
                  direction: event.direction,
                  horizon,
                  stopPrice: event.invalidation_level,
                  targetPrice: event.target_level,
                  signalEventId: event.id,
                })}
                title={PAPER_TRADE_NOTE}
                data-testid="log-paper-trade"
              >
                <NotebookPen className="size-3" aria-hidden="true" />
                Log as paper trade
              </Link>
            </Button>
          ) : null}
          <Button type="button" variant="ghost" size="icon-sm" onClick={onClear} aria-label="Clear pinned signal">
            <X className="size-3.5" />
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-3 gap-1.5 rounded-md bg-background/70 p-2 text-[11px] tabular-nums">
        <div>
          <div className="text-[10px] text-muted-foreground">Entry</div>
          <div className="font-medium text-foreground">{formatPrice(event.entry_price)}</div>
        </div>
        <div>
          <div className="text-[10px] text-muted-foreground">Invalidation</div>
          <div className="font-medium text-amber-700 dark:text-amber-300">
            {event.invalidation_level !== null ? formatPrice(event.invalidation_level) : '—'}
          </div>
        </div>
        <div>
          <div className="text-[10px] text-muted-foreground">Target</div>
          <div className="font-medium text-positive">
            {event.target_level !== null ? formatPrice(event.target_level) : '—'}
          </div>
        </div>
      </div>

      <div className="space-y-1.5">
        <div className="flex items-center justify-between text-[10px] text-muted-foreground">
          <span className="font-semibold uppercase tracking-wide">Forward outcomes</span>
          <span>Fee: {feeBps} bps round trip</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-[11px] tabular-nums">
            <thead>
              <tr className="border-b text-left text-[10px] text-muted-foreground">
                <th className="py-1 pr-1.5 font-medium">Bar</th>
                <th className="py-1 pr-1.5 font-medium">Status</th>
                <th className="py-1 pr-1.5 text-right font-medium">Net</th>
                <th className="py-1 pr-1.5 text-right font-medium">Raw</th>
                <th className="py-1 text-right font-medium">MFE/MAE</th>
              </tr>
            </thead>
            <tbody>
              {SIGNAL_AUDIT_HORIZONS.map((days) => {
                const outcome = getOutcomeAtHorizon(event, days);
                const isSelectedHorizon = days === horizon;
                return (
                  <tr
                    key={days}
                    className={cn('border-b last:border-b-0', isSelectedHorizon && 'bg-primary/5 font-medium')}
                  >
                    <td className="py-1 pr-1.5">+{days}d</td>
                    <td className="py-1 pr-1.5">
                      {outcome ? (
                        <Badge
                          variant="outline"
                          className={cn('h-4.5 px-1 text-[10px]', statusBadgeClass(outcome.status))}
                        >
                          {getStatusLabel(outcome.status)}
                        </Badge>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td className="py-1 pr-1.5 text-right">{formatSignedPct(outcome?.net_return_pct, 1)}</td>
                    <td className="py-1 pr-1.5 text-right text-muted-foreground">
                      {formatSignedPct(outcome?.raw_return_pct, 1)}
                    </td>
                    <td className="py-1 text-right text-[10px] text-muted-foreground">
                      {outcome
                        ? `${formatSignedPct(outcome.mfe_pct, 1)} / ${formatSignedPct(outcome.mae_pct, 1)}`
                        : '—'}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {activeOutcome?.bars_to_invalidation !== null && activeOutcome?.bars_to_invalidation !== undefined ? (
          <p className="text-[11px] text-amber-700 dark:text-amber-300">
            Invalidated on bar +{activeOutcome.bars_to_invalidation} (close beyond invalidation level).
          </p>
        ) : null}
      </div>

      {similarLoading ? (
        <Skeleton className="h-14 w-full" />
      ) : similarSignals ? (
        <div className="space-y-1.5 border-t pt-2">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
              Recent similar setups (+{similarSignals.horizon}d)
            </span>
            <StatsScopeTag scope={statsScopeFromApi(similarSignals.scope)} className="mr-auto" />
            {isLowSample(similarSignals.stats) ? (
              <Badge variant="secondary" className="text-[10px]">
                Low sample
              </Badge>
            ) : null}
          </div>
          {hasMarketRating(similarSignals.stats) ? (
            <div className="flex flex-wrap items-center gap-1.5" data-testid="similar-examples-strategy-rating">
              <span className="text-[10px] text-muted-foreground">
                Strategy rating
                {similarSignals.stats.rating_market_label ? ` (${similarSignals.stats.rating_market_label})` : ''}:
              </span>
              <EdgeStatusBadge rating={similarSignals.stats} direction={event.direction} />
            </div>
          ) : null}
          {similarSignals.recent_examples.length === 0 ? (
            <p className="text-[11px] text-muted-foreground">No other examples in this bucket yet.</p>
          ) : (
            <ul className="space-y-1">
              {similarSignals.recent_examples.slice(0, 5).map((ex) => (
                <li key={ex.event_id} className="flex items-center justify-between gap-2 text-[11px] tabular-nums">
                  <Link
                    href={`/tickers/${encodeURIComponent(ex.symbol)}?hist=${encodeURIComponent(similarSignals.detector_id)}&horizon=${similarSignals.horizon}&sig=${ex.event_id}`}
                    className="truncate font-medium text-primary hover:underline"
                  >
                    {ex.symbol} · {ex.signal_date}
                  </Link>
                  <span className="shrink-0">
                    {formatSignedPct(ex.net_return_pct, 1)} ({getStatusLabel(ex.status)})
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : null}
    </div>
  );
}

export function SignalAuditPanel({
  symbol,
  homeIndex = null,
  detectors = CHART_DETECTOR_REGISTRY,
  histLayers,
  horizon,
  selectedSignalId,
  history,
  historyLoading = false,
  historyError = null,
  selectedEvent = null,
  similarSignals,
  similarLoading = false,
  onHistLayersChange,
  onHorizonChange,
  onSelectSignal,
  onClearSelectedSignal,
  onClose,
}: SignalAuditPanelProps) {
  const [tickerScope, setTickerScope] = useState<'view' | 'full'>('view');

  const detectorById = new Map(detectors.map((d) => [d.id, d]));
  const events = history?.events ?? [];
  const activeDetectors = histLayers
    .map((id) => detectorById.get(id))
    .filter((d): d is DetectorRegistryEntry => Boolean(d));

  return (
    <div className="flex h-full max-h-[calc(100vh-8rem)] flex-col gap-4 overflow-y-auto pr-0.5">
      <div className="flex items-start justify-between gap-2">
        <div className="space-y-0.5">
          <h3 className="text-sm font-semibold">Signal Audit</h3>
          <p className="text-xs text-muted-foreground">Historical layers and forward outcomes for {symbol}.</p>
        </div>
        {onClose ? (
          <Button type="button" variant="ghost" size="icon-sm" onClick={onClose} aria-label="Close Signal Audit panel">
            <X className="size-4" />
          </Button>
        ) : null}
      </div>

      <Separator />

      <div className="space-y-3">
        <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">
          Historical signal layers
        </div>
        {detectors.map((detector) => {
          const checked = histLayers.includes(detector.id);
          const experimentalStrategies = detector.strategies.filter((s) => s.maturity === 'experimental');
          const noEdgeStrategies = detector.strategies.filter((s) => toEdgeStatus(s.edge_status) === 'no_edge');
          const ratingHorizon: SignalAuditHorizon = horizon === 60 ? 60 : 20;
          const marketRatings = collectDetectorMarketRatings(detector, ratingHorizon);
          const trackHorizonStats = detector.trackRecord?.horizons[String(horizon)];
          const trackEdge = trackHorizonStats ? describeTrackRecordEdge(trackHorizonStats) : null;

          return (
            <div key={detector.id} className="space-y-1.5">
              <div className="flex items-start justify-between gap-3">
                <div className="space-y-0.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Label htmlFor={`audit-hist-${detector.id}`} className="text-xs font-medium">
                      {detector.label}
                    </Label>
                    <MaturityBadge maturity={detector.maturity} />
                    {marketRatings.length === 0 ? (
                      <EdgeStatusBadge
                        status={detector.edgeStatus}
                        scope={ALL_MARKETS_SCOPE}
                        expectancyPct={trackHorizonStats?.expectancy_pct}
                      />
                    ) : null}
                  </div>
                  <p className="text-[11px] text-muted-foreground leading-snug">{detector.description}</p>
                </div>
                <Switch
                  id={`audit-hist-${detector.id}`}
                  checked={checked}
                  onCheckedChange={() => onHistLayersChange(toggleDetector(histLayers, detector.id, detectors))}
                />
              </div>

              {marketRatings.length > 0 ? (
                <div className="space-y-1 pl-0.5">
                  {horizon !== ratingHorizon ? (
                    <div
                      className="text-[10px] text-muted-foreground"
                      data-testid={`detector-rating-horizon-${detector.id}`}
                    >
                      20-bar rating
                    </div>
                  ) : null}
                  <ul
                    className="space-y-1"
                    aria-label={`${detector.label} market ratings`}
                    data-testid={`detector-market-ratings-${detector.id}`}
                  >
                    {marketRatings.map((row) => {
                      const signalRating = marketRatingItemToSignalRating(row.rating);
                      return (
                        <li
                          key={`${row.strategyId}-${row.rating.direction}-${row.rating.rating_market}-${row.rating.horizon_bars}`}
                          className="flex flex-wrap items-center gap-1.5 text-[10px]"
                        >
                          <span className="font-medium text-foreground">
                            {row.strategyLabel} · {row.rating.direction}
                          </span>
                          <span className="text-muted-foreground">{row.rating.rating_market_label}</span>
                          <EdgeStatusBadge
                            rating={signalRating}
                            direction={row.rating.direction}
                            expectancyPct={row.rating.avg_net_return_pct}
                          />
                          <TrackRecordCoverage
                            inactive={row.rating.inactive_ticker_count}
                            provisional={row.rating.provisional_close_count}
                            testId="market-rating-coverage"
                          />
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ) : null}

              {marketRatings.length === 0 && noEdgeStrategies.length > 0 ? (
                <div
                  className="flex flex-wrap items-center gap-1.5 pl-0.5"
                  data-testid={`audit-no-edge-${detector.id}`}
                >
                  <EdgeStatusBadge status="no_edge" scope={ALL_MARKETS_SCOPE} />
                  <span className="text-[10px] text-muted-foreground">
                    {noEdgeStrategies.map((s) => formatStrategyLabel(s.id)).join(', ')}
                  </span>
                </div>
              ) : null}

              {experimentalStrategies.length > 0 ? (
                <div className="flex flex-wrap items-center gap-1.5 pl-0.5">
                  <MaturityBadge maturity="experimental" />
                  <span className="text-[10px] text-muted-foreground">
                    {experimentalStrategies.map((s) => formatStrategyLabel(s.id)).join(', ')}
                  </span>
                </div>
              ) : null}

              {trackEdge && trackEdge.verdict !== 'empty' ? (
                <p
                  className={cn(
                    'text-[10px] leading-snug tabular-nums',
                    verdictTextClass(
                      trackEdge.verdict,
                      Boolean(trackHorizonStats?.actionable && !trackHorizonStats?.info_only),
                    ),
                  )}
                >
                  Track record (+{horizon}d, {EDGE_ALL_MARKETS_LABEL}): {trackEdge.label}
                  {trackEdge.detail ? ` · ${trackEdge.detail}` : ''}
                </p>
              ) : null}
            </div>
          );
        })}
      </div>

      <Separator />

      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <span
            id="audit-horizon-label"
            className="text-xs font-semibold text-muted-foreground uppercase tracking-wide"
          >
            Outcome horizon
          </span>
          <Badge variant="outline" className="text-[10px] tabular-nums">
            +{horizon}d
          </Badge>
        </div>
        <ToggleGroup
          type="single"
          spacing={1}
          value={String(horizon)}
          onValueChange={(value) => {
            if (!value) return;
            const parsed = Number(value) as SignalAuditHorizon;
            if (SIGNAL_AUDIT_HORIZONS.includes(parsed)) {
              onHorizonChange(parsed);
            }
          }}
          aria-labelledby="audit-horizon-label"
          className="w-full"
        >
          {SIGNAL_AUDIT_HORIZONS.map((days) => (
            <ToggleGroupItem key={days} value={String(days)} className="h-8 flex-1 text-xs font-semibold tabular-nums">
              +{days}d
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      </div>

      {selectedEvent ? (
        <>
          <Separator />
          <PinnedSignalInspector
            symbol={symbol}
            event={selectedEvent}
            detectorLabel={detectorById.get(selectedEvent.detector_id)?.label ?? selectedEvent.detector_id}
            horizon={horizon}
            similarSignals={similarSignals}
            similarLoading={similarLoading}
            onClear={onClearSelectedSignal}
          />
        </>
      ) : selectedSignalId ? (
        <>
          <Separator />
          <div className="flex items-center justify-between rounded-lg border border-dashed p-2.5 text-xs text-muted-foreground">
            <span className="truncate font-mono text-[11px]">Pinned: {selectedSignalId}</span>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="h-6 px-2 text-[11px]"
              onClick={onClearSelectedSignal}
            >
              Clear
            </Button>
          </div>
        </>
      ) : null}

      <Separator />

      {histLayers.length === 0 ? (
        <div className="space-y-1.5 rounded-lg border border-dashed bg-muted/20 p-3 text-xs text-muted-foreground">
          <span className="font-medium text-foreground">Win rate &amp; outcomes</span>
          <p className="leading-relaxed">
            Toggle a historical layer above to plot past signals on the chart and inspect win rates, net vs raw returns,
            and similar setups at +{horizon}d.
          </p>
        </div>
      ) : historyError ? (
        <div className="rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive">
          Could not load signal history: {historyError}
        </div>
      ) : historyLoading && !history ? (
        <div className="space-y-2" aria-busy="true">
          <Skeleton className="h-8 w-full" />
          <Skeleton className="h-28 w-full" />
        </div>
      ) : (
        <Tabs defaultValue="ticker" className="space-y-3">
          <TabsList className="grid w-full grid-cols-2">
            <TabsTrigger value="ticker" className="text-xs">
              This ticker
            </TabsTrigger>
            <TabsTrigger value="similar" className="text-xs">
              Similar setups
            </TabsTrigger>
          </TabsList>

          <TabsContent value="ticker" className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] text-muted-foreground">Sample window</span>
              <ToggleGroup
                type="single"
                spacing={1}
                value={tickerScope}
                onValueChange={(value) => {
                  if (value === 'view' || value === 'full') setTickerScope(value);
                }}
                aria-label="Ticker summary range"
              >
                <ToggleGroupItem value="view" className="h-6 px-2 text-[11px]">
                  View range
                </ToggleGroupItem>
                <ToggleGroupItem value="full" className="h-6 px-2 text-[11px]">
                  Full history
                </ToggleGroupItem>
              </ToggleGroup>
            </div>

            {activeDetectors.map((detector) => {
              const summaryMap = tickerScope === 'view' ? history?.view_summary : history?.ticker_summary;
              return (
                <AuditStatsCard
                  key={detector.id}
                  title={detector.label}
                  stats={summaryMap?.[detector.id]}
                  horizon={horizon}
                  maturity={detector.maturity}
                  scope={THIS_TICKER_SCOPE}
                />
              );
            })}

            {events.length > 0 && onSelectSignal ? (
              <div className="space-y-1.5">
                <div className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                  Occurrences in view ({events.length})
                </div>
                <ul className="max-h-40 space-y-1 overflow-y-auto pr-0.5" data-testid="signal-audit-occurrences">
                  {[...events]
                    .reverse()
                    .slice(0, 12)
                    .map((ev) => {
                      const outcome = getOutcomeAtHorizon(ev, horizon);
                      const isPinned = selectedEvent?.id === ev.id;
                      return (
                        <li key={ev.id}>
                          <button
                            type="button"
                            onClick={() => onSelectSignal(String(ev.id))}
                            className={cn(
                              'flex w-full items-center justify-between gap-2 rounded-md border px-2 py-1.5 text-left text-[11px] tabular-nums transition-colors hover:bg-muted/50',
                              isPinned ? 'border-primary bg-primary/5' : 'border-transparent bg-muted/20',
                            )}
                          >
                            <span className="truncate font-medium text-foreground">
                              {ev.signal_date} · {ev.sub_type}
                            </span>
                            <span className="shrink-0 text-muted-foreground">
                              {outcome
                                ? `${getStatusLabel(outcome.status)} ${formatSignedPct(outcome.net_return_pct, 1)}`
                                : 'Pending'}
                            </span>
                          </button>
                        </li>
                      );
                    })}
                </ul>
              </div>
            ) : null}
          </TabsContent>

          <TabsContent value="similar" className="space-y-3">
            {activeDetectors.map((detector) => {
              const similar = history?.similar_summary?.[detector.id];
              const latestEvent = [...events].reverse().find((ev) => ev.detector_id === detector.id);
              const similarDirection = similar?.matched_keys?.direction ?? latestEvent?.direction ?? null;
              return (
                <AuditStatsCard
                  key={detector.id}
                  title={detector.label}
                  stats={similar}
                  horizon={horizon}
                  matchedKeys={similar?.matched_keys}
                  direction={similarDirection}
                  maturity={detector.maturity}
                  scope={{ kind: 'index', code: homeIndex?.trim().toUpperCase() || null }}
                />
              );
            })}
          </TabsContent>
        </Tabs>
      )}
    </div>
  );
}
