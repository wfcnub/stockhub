"""Pre-registered walk-forward / out-of-sample evaluation of divergence v1.1.0 (#187).

Implements the plan posted on issue #187 before any v1.1.0 result was computed:

- Dev (in-sample): signals dated <= ``dev_end`` whose ``purge_bars``-bar outcome window
  also ends <= ``dev_end`` (purged, so no dev score uses test-period prices).
- Test (out-of-sample): signals dated >= ``test_start``; touched once with the frozen config.
- Grid (dev only): ``atr_k`` x trend filter x min 20-bar median traded value.
- Selection: highest dev lower 95% CI bound of baseline excess at ``select_horizon``,
  among configs with >= ``min_dev_n`` resolved dev signals; ties go to the simpler config
  (fewer filters, then ``atr_k`` closest to the default, then grid order).
- Baseline: the same ticker's random-entry forward return over the same horizon, using
  only entries inside the same period, net of the same fee.
- CI: ``(symbol, ISO week)`` cluster bootstrap (same helper as the evaluator and the
  persisted bucket stats).

Pattern detection runs once per ticker (v1.0.0 logic, identical for every variant);
each variant only changes the invalidation level and which signals pass the filters,
so the whole grid costs one scan plus a few gradings per signal.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

import numpy as np

from app.detectors.base import MarketBar
from app.detectors.divergence import DivergenceDetectorPlugin
from app.detectors.features import median_traded_value, sma_close, wilder_atr
from app.detectors.loader import TickerBarsBatch
from app.evaluation.evaluator import _cluster_bootstrap
from app.signals.grader import get_market_fee_bps, grade_signal_horizons

logger = logging.getLogger(__name__)

STRATEGIES: tuple[str, ...] = ("BULLISH_CONFIRMED", "BULLISH_AGGRESSIVE", "BULLISH_EMERGING")
_STATUS_CODE = {"pending": 0, "hit": 1, "miss": 2, "invalidated": 3}
_NA = -1
_DEV, _TEST, _NONE = 0, 1, -1


@dataclass(frozen=True)
class WalkForwardConfig:
    dev_end: date = date(2023, 12, 31)
    test_start: date = date(2024, 1, 1)
    purge_bars: int = 60
    horizons: tuple[int, ...] = (5, 10, 20, 60)
    select_horizon: int = 20
    k_grid: tuple[float, ...] = (1.0, 1.5, 2.0, 2.5, 3.0)
    trend_grid: tuple[str, ...] = ("none", "sma200")
    traded_value_grid: tuple[float | None, ...] = (None, 1e9, 5e9)
    default_k: float = 1.5
    min_dev_n: int = 300
    n_bootstrap: int = 1000
    seed: int = 42
    atr_period: int = 14
    sma_period: int = 200
    traded_value_window: int = 20

    def __post_init__(self) -> None:
        if self.test_start <= self.dev_end:
            raise ValueError("test_start must be after dev_end")
        if self.select_horizon not in self.horizons:
            raise ValueError("select_horizon must be one of horizons")
        if self.default_k not in self.k_grid:
            raise ValueError("default_k must be in k_grid")


@dataclass(frozen=True)
class GridConfig:
    atr_k: float
    trend_filter: str
    min_traded_value: float | None

    def label(self) -> str:
        tv = "none" if self.min_traded_value is None else f"{self.min_traded_value / 1e9:g}bn"
        return f"k={self.atr_k:g} trend={self.trend_filter} tv={tv}"


def grid_configs(cfg: WalkForwardConfig) -> list[GridConfig]:
    """The pre-registered grid in its fixed order (k, then trend, then liquidity)."""
    return [
        GridConfig(k, trend, tv)
        for k in cfg.k_grid
        for trend in cfg.trend_grid
        for tv in cfg.traded_value_grid
    ]


@dataclass
class _Collected:
    """Dense per-signal arrays; variant 0 is v1.0.0, variant j>0 is k_grid[j-1]."""

    symbol_ids: list[int] = field(default_factory=list)
    signal_dates: list[date] = field(default_factory=list)
    strategy: list[int] = field(default_factory=list)
    period: list[int] = field(default_factory=list)
    above_sma: list[int] = field(default_factory=list)  # 1 / 0 / -1 unknown
    traded_value: list[float] = field(default_factory=list)  # nan unknown
    status: list[np.ndarray] = field(default_factory=list)  # int8 [n_variants, n_h]
    exit_ret: list[np.ndarray] = field(default_factory=list)  # float [n_variants, n_h]
    base_ret: list[np.ndarray] = field(default_factory=list)  # float [n_h]
    symbols: list[str] = field(default_factory=list)
    tickers: int = 0
    raw_signals: int = 0


def _period_of(bars: Sequence[MarketBar], i: int, cfg: WalkForwardConfig) -> int:
    d = bars[i].date
    if d >= cfg.test_start:
        return _TEST
    if d <= cfg.dev_end:
        j = i + cfg.purge_bars
        if j < len(bars) and bars[j].date <= cfg.dev_end:
            return _DEV
    return _NONE


def _period_baselines(
    bars: Sequence[MarketBar], cfg: WalkForwardConfig, fee_pct: float
) -> dict[tuple[int, int], float]:
    """Mean bullish h-bar random-entry return per (period, h), net of fee, period-local."""
    closes = np.asarray([b.close for b in bars], dtype=np.float64)
    dates = np.asarray([b.date for b in bars], dtype=object)
    out: dict[tuple[int, int], float] = {}
    n = len(closes)
    for h in cfg.horizons:
        if n <= h:
            continue
        entry, exit_ = closes[:-h], closes[h:]
        valid = entry > 0
        rets = np.where(valid, (exit_ - entry) / np.where(valid, entry, 1.0) * 100.0, np.nan)
        d_entry, d_exit = dates[:-h], dates[h:]
        dev_mask = np.asarray([de <= cfg.dev_end for de in d_exit]) & valid
        test_mask = np.asarray([dn >= cfg.test_start for dn in d_entry]) & valid
        for period, mask in ((_DEV, dev_mask), (_TEST, test_mask)):
            if mask.any():
                out[(period, h)] = float(np.mean(rets[mask])) - fee_pct
    return out


def collect_signals(
    batches: Iterable[TickerBarsBatch],
    cfg: WalkForwardConfig,
    *,
    progress_every: int = 25,
) -> _Collected:
    """Scan every ticker once and grade all variants for every signal."""
    base_det = DivergenceDetectorPlugin()
    inv_rule = base_det.grading_config.invalidation_rule
    n_h = len(cfg.horizons)
    n_v = 1 + len(cfg.k_grid)
    col = _Collected()
    strat_idx = {s: i for i, s in enumerate(STRATEGIES)}

    for batch in batches:
        col.tickers += 1
        bars = batch.bars
        if len(bars) < base_det.min_bars:
            continue
        signals = base_det.scan(bars)
        col.raw_signals += len(signals)
        if not signals:
            continue
        fee_bps = get_market_fee_bps(batch.index_code)
        atr = wilder_atr(bars, cfg.atr_period)
        sma = sma_close(bars, cfg.sma_period)
        tv = median_traded_value(bars, cfg.traded_value_window)
        baselines = _period_baselines(bars, cfg, fee_bps / 100.0)
        sym_id = len(col.symbols)
        col.symbols.append(batch.symbol)

        for sig in signals:
            i = sig.signal_index
            period = _period_of(bars, i, cfg)
            if period == _NONE:
                continue
            strategy = str(sig.context.get("strategy_type", ""))
            if strategy not in strat_idx:
                continue
            status = np.full((n_v, n_h), _NA, dtype=np.int8)
            exit_ret = np.full((n_v, n_h), np.nan, dtype=np.float64)
            levels: list[float | None] = [sig.invalidation_level]
            atr_i = atr[i]
            levels += [
                (sig.entry_price - k * atr_i) if atr_i is not None else None for k in cfg.k_grid
            ]
            for v, level in enumerate(levels):
                if v > 0 and level is None:
                    continue  # no ATR yet: v1.1.0 drops the signal
                graded = grade_signal_horizons(
                    bars=bars,
                    signal_index=i,
                    direction=sig.direction,
                    entry_price=sig.entry_price,
                    invalidation_level=level,
                    target_level=None,
                    horizons=cfg.horizons,
                    fee_bps=fee_bps,
                    invalidation_rule=inv_rule,
                )
                for hi, g in enumerate(graded):
                    status[v, hi] = _STATUS_CODE[g.status]
                    if g.exit_return_pct is not None:
                        exit_ret[v, hi] = g.exit_return_pct
            sma_i = sma[i]
            col.symbol_ids.append(sym_id)
            col.signal_dates.append(sig.signal_date)
            col.strategy.append(strat_idx[strategy])
            col.period.append(period)
            col.above_sma.append(-1 if sma_i is None else int(bars[i].close > sma_i))
            tv_i = tv[i]
            col.traded_value.append(np.nan if tv_i is None else float(tv_i))
            col.status.append(status)
            col.exit_ret.append(exit_ret)
            col.base_ret.append(
                np.asarray(
                    [baselines.get((period, h), np.nan) for h in cfg.horizons], dtype=np.float64
                )
            )

        if progress_every and col.tickers % progress_every == 0:
            logger.info(
                "walkforward: tickers=%d raw_signals=%d kept=%d",
                col.tickers,
                col.raw_signals,
                len(col.status),
            )
    return col


def _edge_label(low_sample: bool, lo: float | None, hi: float | None) -> str:
    """Same rule as the #186 edge gate."""
    if low_sample or lo is None or hi is None:
        return "unproven"
    if lo > 0:
        return "edge"
    if hi < 0:
        return "no_edge"
    return "unproven"


class _Arrays:
    def __init__(self, col: _Collected) -> None:
        n = len(col.status)
        self.n = n
        self.symbol_ids = np.asarray(col.symbol_ids, dtype=np.int64)
        self.strategy = np.asarray(col.strategy, dtype=np.int8)
        self.period = np.asarray(col.period, dtype=np.int8)
        self.above_sma = np.asarray(col.above_sma, dtype=np.int8)
        self.traded_value = np.asarray(col.traded_value, dtype=np.float64)
        self.year = np.asarray([d.year for d in col.signal_dates], dtype=np.int32)
        iso = [d.isocalendar() for d in col.signal_dates]
        self.week_key = np.asarray([y * 100 + w for y, w, _ in iso], dtype=np.int64)
        self.status = np.stack(col.status) if n else np.zeros((0, 1, 1), dtype=np.int8)
        self.exit_ret = np.stack(col.exit_ret) if n else np.zeros((0, 1, 1))
        self.base_ret = np.stack(col.base_ret) if n else np.zeros((0, 1))


def _aggregate(
    arr: _Arrays, sel: np.ndarray, variant: int, hi: int, cfg: WalkForwardConfig
) -> dict[str, Any]:
    st = arr.status[:, variant, hi]
    resolved = sel & (st > 0) & ~np.isnan(arr.base_ret[:, hi])
    n = int(resolved.sum())
    if n == 0:
        return {
            "n": 0,
            "win_rate": None,
            "expectancy_pct": None,
            "baseline_excess_pct": None,
            "baseline_excess_ci_low": None,
            "baseline_excess_ci_high": None,
            "invalidation_rate": None,
            "low_sample": True,
            "edge_status": "unproven",
        }
    ex = arr.exit_ret[resolved, variant, hi]
    ex = np.where(np.isnan(ex), 0.0, ex)
    bs = arr.base_ret[resolved, hi]
    hits = (st[resolved] == _STATUS_CODE["hit"]).astype(np.float64)
    keys = list(zip(arr.symbol_ids[resolved].tolist(), arr.week_key[resolved].tolist()))
    rng = np.random.default_rng(cfg.seed)
    _, _, _, exc_ci, _ = _cluster_bootstrap(
        cluster_keys=keys,
        sig_rets=ex,
        sig_hits=hits,
        base_rets=bs,
        base_hits=np.zeros_like(hits),
        n_bootstrap=cfg.n_bootstrap,
        rng=rng,
    )
    lo, hi_ci = exc_ci if exc_ci is not None else (None, None)
    low_sample = n < 30
    return {
        "n": n,
        "win_rate": float(hits.mean()),
        "expectancy_pct": float(ex.mean()),
        "baseline_excess_pct": float((ex - bs).mean()),
        "baseline_excess_ci_low": lo,
        "baseline_excess_ci_high": hi_ci,
        "invalidation_rate": float((st[resolved] == _STATUS_CODE["invalidated"]).mean()),
        "low_sample": low_sample,
        "edge_status": _edge_label(low_sample, lo, hi_ci),
    }


def _config_mask(arr: _Arrays, gc: GridConfig) -> np.ndarray:
    mask = np.ones(arr.n, dtype=bool)
    if gc.trend_filter == "sma200":
        mask &= arr.above_sma == 1
    if gc.min_traded_value is not None:
        mask &= ~np.isnan(arr.traded_value) & (arr.traded_value >= gc.min_traded_value)
    return mask


def _n_filters(gc: GridConfig) -> int:
    return int(gc.trend_filter != "none") + int(gc.min_traded_value is not None)


def evaluate(col: _Collected, cfg: WalkForwardConfig) -> dict[str, Any]:
    """Dev grid + selection, then the frozen comparison on test (plus yearly walk-forward)."""
    arr = _Arrays(col)
    h_sel = cfg.horizons.index(cfg.select_horizon)
    dev = arr.period == _DEV
    test = arr.period == _TEST
    k_variant = {k: j + 1 for j, k in enumerate(cfg.k_grid)}

    dev_grid: list[dict[str, Any]] = []
    best: tuple[float, tuple[int, float, int]] | None = None
    configs = grid_configs(cfg)
    for gi, gc in enumerate(configs):
        stats = _aggregate(arr, dev & _config_mask(arr, gc), k_variant[gc.atr_k], h_sel, cfg)
        eligible = stats["n"] >= cfg.min_dev_n and stats["baseline_excess_ci_low"] is not None
        dev_grid.append({"config": asdict(gc), "label": gc.label(), "eligible": eligible, **stats})
        if eligible:
            score = float(stats["baseline_excess_ci_low"])
            simplicity = (_n_filters(gc), abs(gc.atr_k - cfg.default_k), gi)
            if best is None or score > best[0] or (score == best[0] and simplicity < best[1]):
                best = (score, simplicity)

    selected = configs[best[1][2]] if best is not None else None
    default_cfg = GridConfig(cfg.default_k, "none", None)

    variants: list[tuple[str, int, GridConfig | None]] = [("v1.0.0", 0, None)]
    variants.append(
        ("v1.1.0 default " + default_cfg.label(), k_variant[cfg.default_k], default_cfg)
    )
    if selected is not None:
        variants.append(
            ("v1.1.0 selected " + selected.label(), k_variant[selected.atr_k], selected)
        )

    def _variant_mask(gc: GridConfig | None, variant: int) -> np.ndarray:
        base = np.ones(arr.n, dtype=bool) if gc is None else _config_mask(arr, gc)
        # v1.1.0 drops signals without ATR (status stays _NA for k variants)
        return base & (arr.status[:, variant, 0] != _NA)

    strategy_sets: list[tuple[str, np.ndarray]] = [("ALL", np.ones(arr.n, dtype=bool))]
    strategy_sets += [(s, arr.strategy == i) for i, s in enumerate(STRATEGIES)]

    def _table(period_mask: np.ndarray) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for name, v, vgc in variants:
            vm = _variant_mask(vgc, v) & period_mask
            for strat, sm in strategy_sets:
                for hi, h in enumerate(cfg.horizons):
                    rows.append(
                        {"variant": name, "strategy": strat, "horizon": h}
                        | _aggregate(arr, vm & sm, v, hi, cfg)
                    )
        return rows

    years = sorted({int(y) for y in arr.year[test]}) if arr.n else []
    yearly: list[dict[str, Any]] = []
    for name, v, vgc in variants:
        vm = _variant_mask(vgc, v) & test
        for y in years:
            yearly.append(
                {"variant": name, "year": y, "horizon": cfg.select_horizon}
                | _aggregate(arr, vm & (arr.year == y), v, h_sel, cfg)
            )

    test_selected = None
    test_v100 = None
    if selected is not None:
        test_selected = _aggregate(
            arr,
            _variant_mask(selected, k_variant[selected.atr_k]) & test,
            k_variant[selected.atr_k],
            h_sel,
            cfg,
        )
        test_v100 = _aggregate(arr, _variant_mask(None, 0) & test, 0, h_sel, cfg)
    recommend = bool(
        test_selected is not None
        and test_v100 is not None
        and test_selected["edge_status"] == "edge"
        and test_v100["baseline_excess_pct"] is not None
        and test_selected["baseline_excess_pct"] > test_v100["baseline_excess_pct"]
    )

    return {
        "plan": {
            **{k: (v.isoformat() if isinstance(v, date) else v) for k, v in asdict(cfg).items()},
            "selection": "max dev baseline_excess_ci_low at select_horizon, n >= min_dev_n",
        },
        "universe": {
            "tickers_scanned": col.tickers,
            "tickers_with_signals": len(col.symbols),
            "raw_signals": col.raw_signals,
            "dev_signals": int(dev.sum()),
            "test_signals": int(test.sum()),
        },
        "dev_grid": dev_grid,
        "selected": None if selected is None else {**asdict(selected), "label": selected.label()},
        "dev": _table(dev),
        "test": _table(test),
        "test_yearly": yearly,
        "decision": {
            "rule": (
                "recommend default only if the selected config's test baseline-excess CI low > 0 "
                "at select_horizon and its point estimate beats v1.0.0 on the same period"
            ),
            "recommend_v1_1_0_as_default": recommend,
        },
    }


def _fmt(x: Any, pct: bool = False) -> str:
    if x is None:
        return "—"
    if isinstance(x, float):
        return f"{x * 100:.1f}%" if pct else f"{x:+.2f}"
    return str(x)


def render_markdown(report: dict[str, Any]) -> str:
    """Compact Markdown rendering of a walk-forward report for the #187 issue comment."""
    p = report["plan"]
    u = report["universe"]
    lines = [
        "# Divergence v1.1.0 walk-forward report (#187)",
        "",
        f"- Dev: signals <= {p['dev_end']} (purged {p['purge_bars']} bars); "
        f"test: signals >= {p['test_start']}",
        f"- Tickers scanned {u['tickers_scanned']}, raw signals {u['raw_signals']}, "
        f"dev {u['dev_signals']}, test {u['test_signals']}",
        f"- Selection at {p['select_horizon']}d: {p['selection']}",
        "",
        f"## Dev grid ({p['select_horizon']}d, excess vs random entry, net of fees)",
        "",
        "| Config | n | Win | Expectancy | Excess | CI low | CI high | Edge | Eligible |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in report["dev_grid"]:
        lines.append(
            f"| {r['label']} | {r['n']} | {_fmt(r['win_rate'], True)} | "
            f"{_fmt(r['expectancy_pct'])} | {_fmt(r['baseline_excess_pct'])} | "
            f"{_fmt(r['baseline_excess_ci_low'])} | {_fmt(r['baseline_excess_ci_high'])} | "
            f"{r['edge_status']} | {'yes' if r['eligible'] else 'no'} |"
        )
    sel = report["selected"]
    lines += ["", f"**Selected on dev:** {sel['label'] if sel else 'none eligible'}", ""]
    for section in ("test", "dev"):
        title = "Test (out-of-sample)" if section == "test" else "Dev (in-sample, for context)"
        lines += [
            f"## {title}",
            "",
            "| Variant | Strategy | H | n | Win | Expectancy | Excess | CI | Inv. rate | Edge |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for r in report[section]:
            ci = f"[{_fmt(r['baseline_excess_ci_low'])}, {_fmt(r['baseline_excess_ci_high'])}]"
            lines.append(
                f"| {r['variant']} | {r['strategy']} | {r['horizon']} | {r['n']} | "
                f"{_fmt(r['win_rate'], True)} | {_fmt(r['expectancy_pct'])} | "
                f"{_fmt(r['baseline_excess_pct'])} | {ci} | "
                f"{_fmt(r['invalidation_rate'], True)} | {r['edge_status']} |"
            )
        lines.append("")
    lines += [
        f"## Test walk-forward by year ({p['select_horizon']}d)",
        "",
        "| Variant | Year | n | Excess | CI | Edge |",
        "|---|---|---|---|---|---|",
    ]
    for r in report["test_yearly"]:
        ci = f"[{_fmt(r['baseline_excess_ci_low'])}, {_fmt(r['baseline_excess_ci_high'])}]"
        lines.append(
            f"| {r['variant']} | {r['year']} | {r['n']} | {_fmt(r['baseline_excess_pct'])} | "
            f"{ci} | {r['edge_status']} |"
        )
    d = report["decision"]
    lines += [
        "",
        f"**Decision rule:** {d['rule']}.",
        f"**Recommend v1.1.0 as default:** {'yes' if d['recommend_v1_1_0_as_default'] else 'no'} "
        "(Mirabel signs off; the default does not change in code until then).",
        "",
    ]
    return "\n".join(lines)
