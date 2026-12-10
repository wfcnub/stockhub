'use client';

import { useMemo, useState } from 'react';
import { Calculator } from 'lucide-react';
import type { ChartDataPoint, SignalHistoryEvent } from '@/types';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Separator } from '@/components/ui/separator';
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from '@/components/ui/sheet';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { formatDecimal, formatInteger, formatPrice } from '@/lib/format';
import {
  DEFAULT_ATR_MULTIPLE,
  DEFAULT_ATR_PERIOD,
  DEFAULT_RISK_PCT,
  DEFAULT_ROUND_TRIP_FEE_BPS,
  DEFAULT_STRUCTURE_LOOKBACK,
  IDX_LOT_SIZE,
  RISK_PCT_PRESETS,
  TRADE_TICKET_ISSUE_COPY,
  computeAtr,
  computeTradeTicket,
  rMultipleTargets,
  resolveStop,
  roundToTick,
  structuralLow,
  type StopMethod,
} from '@/lib/positionSizer';
import { parseLiquidityInput } from '@/lib/screenerLogic';

const STORAGE_KEY = 'stockhub.tradeTicket.v1';

interface StoredPrefs {
  account: string;
  riskPct: number;
  feeBps: number;
}

function readPrefs(): Partial<StoredPrefs> {
  if (typeof window === 'undefined') return {};
  try {
    const parsed = JSON.parse(window.localStorage.getItem(STORAGE_KEY) ?? '{}') as Partial<StoredPrefs>;
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch {
    return {};
  }
}

function parsePositive(raw: string): number | null {
  const value = Number(raw.replace(/,/g, '').trim());
  return raw.trim() !== '' && Number.isFinite(value) && value > 0 ? value : null;
}

function formatMoney(value: number): string {
  return formatInteger(Math.round(value));
}

export interface TradeTicketProps {
  symbol: string;
  data: readonly ChartDataPoint[];
  /** The pinned historical signal, used to prefill the entry, the invalidation stop and the target. */
  pinnedSignal?: SignalHistoryEvent | null;
}

/**
 * Trade ticket and position sizer (#152): a manual planning calculator. It never connects to a
 * broker and never places orders.
 */
export function TradeTicket({ symbol, data, pinnedSignal = null }: TradeTicketProps) {
  const lastClose = data.length > 0 ? data[data.length - 1].price.close : null;
  const atr = useMemo(() => computeAtr(data, DEFAULT_ATR_PERIOD), [data]);
  const swingLow = useMemo(() => structuralLow(data, DEFAULT_STRUCTURE_LOOKBACK), [data]);
  const signalStop = pinnedSignal?.invalidation_level ?? null;
  const signalTarget = pinnedSignal?.target_level ?? null;

  const [open, setOpen] = useState(false);
  const [account, setAccount] = useState('100M');
  const [riskPct, setRiskPct] = useState(DEFAULT_RISK_PCT);
  const [feeBps, setFeeBps] = useState(DEFAULT_ROUND_TRIP_FEE_BPS);
  const [entryText, setEntryText] = useState('');
  const [stopMethod, setStopMethod] = useState<StopMethod>('atr');
  const [atrMultiple, setAtrMultiple] = useState(DEFAULT_ATR_MULTIPLE);
  const [manualStopText, setManualStopText] = useState('');

  const savePrefs = (patch: Partial<StoredPrefs>) => {
    try {
      const next = { account, riskPct, feeBps, ...patch } satisfies StoredPrefs;
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch {
      // Private mode or a full quota: preferences simply do not persist.
    }
  };
  const updateAccount = (value: string) => {
    setAccount(value);
    savePrefs({ account: value });
  };
  const updateRiskPct = (value: number) => {
    setRiskPct(value);
    savePrefs({ riskPct: value });
  };
  const updateFeeBps = (value: number) => {
    setFeeBps(value);
    savePrefs({ feeBps: value });
  };

  // Each time the ticket opens, prefill from the pinned signal, else from the last close.
  const handleOpenChange = (next: boolean) => {
    if (next) {
      // Saved preferences load on open: the ticket only renders client side once opened.
      const prefs = readPrefs();
      if (typeof prefs.account === 'string') setAccount(prefs.account);
      if (typeof prefs.riskPct === 'number') setRiskPct(prefs.riskPct);
      if (typeof prefs.feeBps === 'number') setFeeBps(prefs.feeBps);
      const entry = pinnedSignal?.entry_price ?? lastClose;
      setEntryText(entry !== null && entry !== undefined ? String(roundToTick(entry)) : '');
      setStopMethod(signalStop !== null ? 'signal' : atr !== null ? 'atr' : 'manual');
    }
    setOpen(next);
  };

  const accountSize = parseLiquidityInput(account).value;
  const entry = parsePositive(entryText);
  const stop =
    entry !== null
      ? resolveStop({
          method: stopMethod,
          entry,
          atr,
          atrMultiple,
          structureLow: swingLow,
          signalStop,
          manualStop: parsePositive(manualStopText),
        })
      : null;

  const ticket = useMemo(() => {
    if (entry === null || stop === null) return null;
    const targets = rMultipleTargets(entry, stop);
    if (signalTarget !== null && stopMethod === 'signal') {
      targets.push({ label: 'Signal target', price: roundToTick(signalTarget) });
    }
    return computeTradeTicket({
      accountSize: accountSize ?? 0,
      riskPct,
      entry,
      stop,
      targets,
      roundTripFeeBps: feeBps,
      lotSize: IDX_LOT_SIZE,
    });
  }, [accountSize, entry, feeBps, riskPct, signalTarget, stop, stopMethod]);

  const blocking = ticket?.issues.filter((issue) => issue !== 'capped_by_account') ?? [];
  const stopHint =
    entry === null
      ? 'Enter an entry price.'
      : stop === null
        ? stopMethod === 'manual'
          ? 'Enter a stop price.'
          : 'Not enough data for this stop method.'
        : null;

  return (
    <Sheet open={open} onOpenChange={handleOpenChange}>
      <SheetTrigger asChild>
        <Button type="button" variant="outline" size="sm" className="gap-1.5">
          <Calculator className="size-4" aria-hidden="true" />
          Trade ticket
        </Button>
      </SheetTrigger>
      <SheetContent side="right" className="w-full overflow-y-auto sm:max-w-md" data-testid="trade-ticket">
        <SheetHeader>
          <SheetTitle>Trade ticket · {symbol}</SheetTitle>
          <SheetDescription>
            Position size from your risk per trade. A planning calculator only: StockHub does not place orders.
          </SheetDescription>
        </SheetHeader>

        <div className="space-y-4 px-4 pb-6">
          <div className="grid grid-cols-2 gap-3">
            <div className="col-span-2 space-y-1.5">
              <Label htmlFor="tt-account">Account size (IDR)</Label>
              <Input
                id="tt-account"
                inputMode="decimal"
                value={account}
                onChange={(event) => updateAccount(event.target.value)}
                aria-invalid={accountSize === null}
              />
              <p className="text-xs text-muted-foreground">Accepts 100M, 1.5B or 100,000,000.</p>
            </div>

            <div className="col-span-2 space-y-1.5">
              <Label id="tt-risk-label">Risk per trade</Label>
              <div className="flex items-center gap-2">
                <ToggleGroup
                  type="single"
                  spacing={1}
                  aria-labelledby="tt-risk-label"
                  value={RISK_PCT_PRESETS.some((preset) => preset === riskPct) ? String(riskPct) : ''}
                  onValueChange={(value) => value && updateRiskPct(Number(value))}
                >
                  {RISK_PCT_PRESETS.map((preset) => (
                    <ToggleGroupItem key={preset} value={String(preset)} className="h-8 px-2 text-xs tabular-nums">
                      {preset}%
                    </ToggleGroupItem>
                  ))}
                </ToggleGroup>
                <Input
                  aria-label="Risk per trade (%)"
                  type="number"
                  min={0.05}
                  max={10}
                  step={0.05}
                  className="h-8 w-20"
                  value={riskPct}
                  onChange={(event) => updateRiskPct(Number(event.target.value))}
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="tt-entry">Entry</Label>
              <Input
                id="tt-entry"
                inputMode="decimal"
                value={entryText}
                onChange={(event) => setEntryText(event.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="tt-fee">Round-trip cost (bps)</Label>
              <Input
                id="tt-fee"
                type="number"
                min={0}
                step={5}
                value={feeBps}
                onChange={(event) => updateFeeBps(Math.max(0, Number(event.target.value) || 0))}
              />
            </div>

            <div className="col-span-2 space-y-1.5">
              <Label htmlFor="tt-stop-method">Stop</Label>
              <Select value={stopMethod} onValueChange={(value) => setStopMethod(value as StopMethod)}>
                <SelectTrigger id="tt-stop-method" className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="atr" disabled={atr === null}>
                    ATR({DEFAULT_ATR_PERIOD}) × multiple{atr !== null ? ` · ATR ${formatPrice(atr)}` : ''}
                  </SelectItem>
                  <SelectItem value="structure" disabled={swingLow === null}>
                    Below {DEFAULT_STRUCTURE_LOOKBACK}-bar low{swingLow !== null ? ` · ${formatPrice(swingLow)}` : ''}
                  </SelectItem>
                  <SelectItem value="signal" disabled={signalStop === null}>
                    Pinned signal invalidation{signalStop !== null ? ` · ${formatPrice(signalStop)}` : ''}
                  </SelectItem>
                  <SelectItem value="manual">Manual price</SelectItem>
                </SelectContent>
              </Select>
            </div>

            {stopMethod === 'atr' ? (
              <div className="space-y-1.5">
                <Label htmlFor="tt-atr-multiple">ATR multiple</Label>
                <Input
                  id="tt-atr-multiple"
                  type="number"
                  min={0.5}
                  max={6}
                  step={0.5}
                  value={atrMultiple}
                  onChange={(event) => setAtrMultiple(Number(event.target.value) || DEFAULT_ATR_MULTIPLE)}
                />
              </div>
            ) : null}
            {stopMethod === 'manual' ? (
              <div className="space-y-1.5">
                <Label htmlFor="tt-manual-stop">Stop price</Label>
                <Input
                  id="tt-manual-stop"
                  inputMode="decimal"
                  value={manualStopText}
                  onChange={(event) => setManualStopText(event.target.value)}
                />
              </div>
            ) : null}
          </div>

          <Separator />

          <div aria-live="polite" className="space-y-3">
            {stopHint ? <p className="text-sm text-muted-foreground">{stopHint}</p> : null}
            {blocking.map((issue) => (
              <p key={issue} role="alert" className="text-sm text-destructive">
                {TRADE_TICKET_ISSUE_COPY[issue]}
              </p>
            ))}

            {ticket && blocking.length === 0 ? (
              <>
                <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm" data-testid="trade-ticket-summary">
                  <dt className="text-muted-foreground">Stop</dt>
                  <dd className="text-right tabular-nums">
                    {formatPrice(stop)} ({formatDecimal(-ticket.stopDistancePct)}%)
                  </dd>
                  <dt className="text-muted-foreground">Size</dt>
                  <dd className="text-right font-semibold tabular-nums">
                    {formatInteger(ticket.lots)} lots · {formatInteger(ticket.shares)} shares
                  </dd>
                  <dt className="text-muted-foreground">Position value</dt>
                  <dd className="text-right tabular-nums">
                    {formatMoney(ticket.positionValue)} ({formatDecimal(ticket.positionPctOfAccount)}% of account)
                  </dd>
                  <dt className="text-muted-foreground">Loss at stop, after costs</dt>
                  <dd className="text-right text-negative tabular-nums">
                    −{formatMoney(ticket.maxLoss)} ({formatDecimal(ticket.maxLossPctOfAccount)}%)
                  </dd>
                </dl>
                {ticket.issues.includes('capped_by_account') ? (
                  <p className="text-xs text-amber-700 dark:text-amber-300">
                    {TRADE_TICKET_ISSUE_COPY.capped_by_account}
                  </p>
                ) : null}

                {ticket.targets.length > 0 ? (
                  <table className="w-full text-sm" data-testid="trade-ticket-targets">
                    <caption className="sr-only">Targets with net reward to risk after costs</caption>
                    <thead>
                      <tr className="text-xs text-muted-foreground">
                        <th className="py-1 text-left font-medium">Target</th>
                        <th className="py-1 text-right font-medium">Price</th>
                        <th className="py-1 text-right font-medium">Net P/L</th>
                        <th className="py-1 text-right font-medium">Net R:R</th>
                      </tr>
                    </thead>
                    <tbody>
                      {ticket.targets.map((target) => (
                        <tr key={target.label} className="border-t">
                          <td className="py-1.5">{target.label}</td>
                          <td className="py-1.5 text-right tabular-nums">
                            {formatPrice(target.price)}{' '}
                            <span className="text-xs text-muted-foreground">+{formatDecimal(target.movePct, 1)}%</span>
                          </td>
                          <td className="py-1.5 text-right text-positive tabular-nums">
                            +{formatMoney(target.netProfit)}
                          </td>
                          <td className="py-1.5 text-right tabular-nums">{formatDecimal(target.netRewardRisk)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : null}
              </>
            ) : null}

            <p className="text-xs text-muted-foreground">
              Long only. Lots of {IDX_LOT_SIZE} shares; prices rounded to IDX ticks (stops down). Costs are split evenly
              between the buy and the sell. Not financial advice.
            </p>
          </div>
        </div>
      </SheetContent>
    </Sheet>
  );
}
