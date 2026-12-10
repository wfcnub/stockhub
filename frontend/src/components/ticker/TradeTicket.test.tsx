import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ChartDataPoint, SignalHistoryEvent } from '@/types';
import { TradeTicket } from './TradeTicket';

function bar(high: number, low: number, close: number, i: number): ChartDataPoint {
  return {
    date: `2026-01-${String(i + 1).padStart(2, '0')}`,
    price: { open: close, high, low, close, volume: 1000 },
    indicators: {},
  } as ChartDataPoint;
}

const DATA = Array.from({ length: 30 }, (_, i) => bar(1010, 990, 1000, i));

const SIGNAL = {
  id: 7,
  direction: 'bullish',
  entry_price: 1000,
  invalidation_level: 950,
  target_level: 1200,
} as SignalHistoryEvent;

async function openTicket(props: Partial<Parameters<typeof TradeTicket>[0]> = {}) {
  const user = userEvent.setup();
  render(<TradeTicket symbol="BBCA" data={DATA} {...props} />);
  await user.click(screen.getByRole('button', { name: /trade ticket/i }));
  return { user, sheet: await screen.findByTestId('trade-ticket') };
}

describe('TradeTicket', () => {
  beforeEach(() => window.localStorage.clear());
  afterEach(() => window.localStorage.clear());

  it('sizes a pinned signal from its entry and invalidation, net of costs', async () => {
    const { sheet } = await openTicket({ pinnedSignal: SIGNAL });

    expect(within(sheet).getByLabelText('Entry')).toHaveValue('1000');
    const summary = within(sheet).getByTestId('trade-ticket-summary');
    // 100M account, 1% risk, 50 stop + 40 bps round trip = 53.9 per share -> 185 lots.
    expect(summary).toHaveTextContent('185 lots');
    expect(summary).toHaveTextContent('18.500 shares');

    const targets = within(sheet).getByTestId('trade-ticket-targets');
    expect(within(targets).getByText('1R')).toBeInTheDocument();
    expect(within(targets).getByText('3R')).toBeInTheDocument();
    expect(within(targets).getByText('Signal target')).toBeInTheDocument();
    expect(sheet).toHaveTextContent(/does not place orders/i);
  });

  it('defaults to the last close and an ATR stop without a pinned signal', async () => {
    const { sheet } = await openTicket();

    expect(within(sheet).getByLabelText('Entry')).toHaveValue('1000');
    expect(within(sheet).getByLabelText('ATR multiple')).toHaveValue(2);
    expect(within(sheet).getByTestId('trade-ticket-summary')).toHaveTextContent(/lots/);
  });

  it('explains why no size is shown when the account is invalid', async () => {
    const { user, sheet } = await openTicket({ pinnedSignal: SIGNAL });

    const account = within(sheet).getByLabelText('Account size (IDR)');
    await user.clear(account);
    await user.type(account, '0');

    expect(within(sheet).getByRole('alert')).toHaveTextContent(/account size above 0/i);
    expect(within(sheet).queryByTestId('trade-ticket-summary')).not.toBeInTheDocument();
  });

  it('remembers the account size and risk preset', async () => {
    const { user, sheet } = await openTicket({ pinnedSignal: SIGNAL });

    const account = within(sheet).getByLabelText('Account size (IDR)');
    await user.clear(account);
    await user.type(account, '250M');
    await user.click(within(sheet).getByRole('radio', { name: '0.5%' }));

    expect(JSON.parse(window.localStorage.getItem('stockhub.tradeTicket.v1') ?? '{}')).toMatchObject({
      account: '250M',
      riskPct: 0.5,
    });
  });
});

describe('TradeTicket saved preferences', () => {
  afterEach(() => window.localStorage.clear());

  it('restores saved preferences instead of overwriting them', async () => {
    window.localStorage.setItem('stockhub.tradeTicket.v1', JSON.stringify({ account: '500M', riskPct: 2, feeBps: 30 }));
    const { sheet } = await openTicket({ pinnedSignal: SIGNAL });

    expect(within(sheet).getByLabelText('Account size (IDR)')).toHaveValue('500M');
    expect(within(sheet).getByLabelText('Round-trip cost (bps)')).toHaveValue(30);
    expect(JSON.parse(window.localStorage.getItem('stockhub.tradeTicket.v1') ?? '{}')).toMatchObject({
      account: '500M',
      riskPct: 2,
    });
  });
});
