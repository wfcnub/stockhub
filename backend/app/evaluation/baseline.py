"""Past-only random-entry baseline shared by the edge gate (#302) and the eval CLI (#312).

Self-contained (numpy and pandas only) so both ``app.signals.stats`` and
``app.evaluation.evaluator`` can import it without an import cycle.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import numpy as np
import pandas as pd

# Past-only random-entry baseline (#302). For a signal on day D the baseline is the arithmetic
# mean of the ticker's H-bar simple close-to-close returns whose *end* bar is dated before D,
# over the last BASELINE_WINDOW_BARS such returns. It is a mean, like the signal leg
# (expectancy_pct): a median sits below the mean for right-skewed returns and would hand every
# long a free excess and every short a penalty (Mirabel, #302 reopen).
BASELINE_WINDOW_BARS: int = 504  # about two trading years
BASELINE_MIN_RETURNS: int = 60  # fewer past returns -> no baseline for that signal


class PastBaseline:
    """Per-(ticker, horizon) rolling means of past H-bar returns, looked up by signal date.

    Holds one int32 date array per ticker and one float32 mean array per (ticker, horizon),
    so a full IDX universe is a few tens of MB. ``get`` uses no bar dated on or after the
    signal date.
    """

    __slots__ = ("_dates", "_means")

    def __init__(self) -> None:
        self._dates: dict[int, np.ndarray] = {}
        self._means: dict[tuple[int, int], np.ndarray] = {}

    def add_ticker(
        self,
        ticker_id: int,
        dates: Sequence[date],
        closes: Sequence[float],
        horizons: Sequence[int],
    ) -> None:
        """Index one ticker's ascending ``dates`` / positive ``closes`` for ``horizons``."""
        n = len(closes)
        if n < 2:
            return
        self._dates[ticker_id] = np.fromiter((d.toordinal() for d in dates), np.int32, n)
        arr = np.asarray(closes, dtype=np.float64)
        for h in sorted(set(horizons)):
            if n <= h:
                continue
            avg = np.full(n, np.nan, dtype=np.float32)
            rets = pd.Series(((arr[h:] - arr[:-h]) / arr[:-h]) * 100.0)
            # avg[j] = mean of the returns ending at bars j-W+1..j (return ending at j uses
            # closes j-h..j).
            avg[h:] = (
                rets.rolling(BASELINE_WINDOW_BARS, min_periods=BASELINE_MIN_RETURNS)
                .mean()
                .to_numpy(dtype=np.float32)
            )
            self._means[(ticker_id, h)] = avg

    def get(self, ticker_id: int, horizon: int, signal_date: date) -> float | None:
        """Raw bullish baseline in percent for a signal on ``signal_date``, or None."""
        avg = self._means.get((ticker_id, horizon))
        if avg is None:
            return None
        dates = self._dates[ticker_id]
        # Index of the last bar strictly before the signal date.
        last = int(np.searchsorted(dates, signal_date.toordinal(), side="left")) - 1
        if last < 0:
            return None
        value = avg[last]
        return None if np.isnan(value) else float(value)

    def __len__(self) -> int:
        return len(self._means)


def signed_baseline(
    baseline: PastBaseline,
    ticker_id: int,
    horizon: int,
    signal_date: date,
    direction: str,
    fee_bps: float,
) -> float | None:
    """Fee-adjusted baseline in the signal's direction (bearish negates), or None."""
    raw = baseline.get(ticker_id, horizon, signal_date)
    if raw is None:
        return None
    return (raw if direction == "bullish" else -raw) - fee_bps / 100.0
