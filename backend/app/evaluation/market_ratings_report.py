"""Read-only before/after markdown report comparing legacy ``signal_bucket_stats``
against ``signal_market_ratings`` (#351, #352, #353).

Run only against a restored backup copy (never production):

    uv run python -m app.evaluation.market_ratings_report [--horizon 20]
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.detectors import list_detectors
from app.models.signal import SignalBucketStats, SignalMarketRating
from app.signals.edge import UNPROVEN, edge_status_of_row
from app.signals.grader import ALL_BUCKET_HASH
from app.signals.stats import SCOPE_ALL, compute_strategy_bucket_hash

TWO_WAY_DETECTORS: tuple[str, ...] = (
    "volatility_squeeze",
    "mtf_confluence",
    "mean_reversion",
    "triangle",
)

# Best-effort legacy scope mapping for before/after comparison only.
_MARKET_TO_LEGACY_SCOPES: dict[str, tuple[str, ...]] = {
    "IDX": ("JCI", SCOPE_ALL),
    "US_EQ": ("SP500", "NDX", SCOPE_ALL),
    "US_ETF": ("US_ETF", SCOPE_ALL),
    "SGX": ("STI", SCOPE_ALL),
    "HKEX": ("HSI", SCOPE_ALL),
    "TSE": ("N225", SCOPE_ALL),
    "KLSE": ("KLCI", SCOPE_ALL),
}


def _fmt_pct(val: float | None) -> str:
    return "n/a" if val is None else f"{val:+.2f}%"


def _fmt_ci(lo: float | None, hi: float | None) -> str:
    if lo is None or hi is None:
        return "n/a"
    return f"[{lo:+.2f}, {hi:+.2f}]"


def _legacy_label(
    legacy_by_key: dict[tuple[str, str, str, int, str], SignalBucketStats],
    row: SignalMarketRating,
) -> str:
    s_hash = compute_strategy_bucket_hash(row.strategy_id)
    for scope in _MARKET_TO_LEGACY_SCOPES.get(row.rating_market, (SCOPE_ALL,)):
        found = legacy_by_key.get(
            (row.detector_id, row.detector_version, s_hash, int(row.horizon_bars), scope)
        )
        if found is not None:
            return f"{edge_status_of_row(found)} ({scope})"
    return UNPROVEN


def build_report(db: Session, *, horizon: int = 20) -> str:
    """Build a markdown before/after report for ``horizon`` (20 or 60 bars)."""
    current_versions = {(d.id, d.version) for d in list_detectors()}
    mr_rows = [
        r
        for r in db.execute(
            select(SignalMarketRating).where(
                SignalMarketRating.bucket_key == ALL_BUCKET_HASH,
                SignalMarketRating.horizon_bars == horizon,
            )
        )
        .scalars()
        .all()
        if (r.detector_id, r.detector_version) in current_versions
    ]
    mr_rows.sort(key=lambda r: (r.rating_market, r.detector_id, r.strategy_id, r.direction))

    legacy_rows = (
        db.execute(select(SignalBucketStats).where(SignalBucketStats.horizon_bars == horizon))
        .scalars()
        .all()
    )
    legacy_by_key = {
        (r.detector_id, r.detector_version, r.bucket_hash, int(r.horizon_bars), r.scope): r
        for r in legacy_rows
    }

    lines: list[str] = [f"## Before/After Market Ratings Report (h={horizon})", ""]
    total = len(mr_rows)
    n_edge = sum(1 for r in mr_rows if r.edge_status == "edge")
    n_prof = sum(1 for r in mr_rows if r.profit_status == "profitable")
    n_act = sum(1 for r in mr_rows if r.actionable)
    lines.append(
        f"**Summary:** {total} `(market, strategy, direction)` groups rated | "
        f"`edge`: {n_edge} | `profitable`: {n_prof} | `actionable`: {n_act}"
    )
    lines.append("")

    by_market: dict[str, list[SignalMarketRating]] = defaultdict(list)
    for r in mr_rows:
        by_market[r.rating_market].append(r)

    lines.append("### Counts by Market")
    lines.append("")
    lines.append("| Market | Groups Rated | `edge` | `profitable` | `actionable` |")
    lines.append("|---|---:|---:|---:|---:|")
    for mkt in sorted(by_market):
        grp = by_market[mkt]
        lines.append(
            f"| {mkt} | {len(grp)} | {sum(1 for r in grp if r.edge_status == 'edge')} | "
            f"{sum(1 for r in grp if r.profit_status == 'profitable')} | "
            f"{sum(1 for r in grp if r.actionable)} |"
        )
    lines.append("")

    lines.append("### Full Before/After Table")
    lines.append("")
    lines.append(
        "| Market | Detector | Strategy | Dir | Signals | Blocks | Avg Net (CI) | "
        "Avg Excess (CI) | Week CI | Stock Avg | Old Label | New Label | Actionable |"
    )
    lines.append("|---|---|---|---|---:|---:|---|---|---|---|---|---|---|")
    for r in mr_rows:
        old_lbl = _legacy_label(legacy_by_key, r)
        new_lbl = f"{r.edge_status} / {r.profit_status}"
        lines.append(
            f"| {r.rating_market} | {r.detector_id} | {r.strategy_id} | {r.direction} | "
            f"{r.sample_count} | {r.block_count} {r.block_unit}s | "
            f"{_fmt_pct(r.avg_net_return_pct)} {_fmt_ci(r.net_ci_low, r.net_ci_high)} | "
            f"{_fmt_pct(r.avg_excess_return_pct)} {_fmt_ci(r.excess_ci_low, r.excess_ci_high)} | "
            f"{_fmt_ci(r.week_excess_ci_low, r.week_excess_ci_high)} | "
            f"{_fmt_pct(r.stock_avg_return_pct)} | {old_lbl} | {new_lbl} | "
            f"{'yes' if r.actionable else 'no'} |"
        )
    lines.append("")

    two_way = [r for r in mr_rows if r.detector_id in TWO_WAY_DETECTORS]
    lines.append("### Two-Way Detectors (#353)")
    lines.append("")
    lines.append(
        "| Market | Detector | Strategy | Dir | Signals | Blocks | Avg Net (CI) | "
        "Avg Excess (CI) | Old Label | New Label | Actionable |"
    )
    lines.append("|---|---|---|---|---:|---:|---|---|---|---|---|")
    for r in two_way:
        old_lbl = _legacy_label(legacy_by_key, r)
        new_lbl = f"{r.edge_status} / {r.profit_status}"
        lines.append(
            f"| {r.rating_market} | {r.detector_id} | {r.strategy_id} | {r.direction} | "
            f"{r.sample_count} | {r.block_count} {r.block_unit}s | "
            f"{_fmt_pct(r.avg_net_return_pct)} {_fmt_ci(r.net_ci_low, r.net_ci_high)} | "
            f"{_fmt_pct(r.avg_excess_return_pct)} {_fmt_ci(r.excess_ci_low, r.excess_ci_high)} | "
            f"{old_lbl} | {new_lbl} | {'yes' if r.actionable else 'no'} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Before/after market ratings report (#351–#353)")
    parser.add_argument("--horizon", type=int, default=20, choices=[5, 10, 20, 60])
    args = parser.parse_args(argv)
    from app.db.database import SessionLocal

    with SessionLocal() as db:
        print(build_report(db, horizon=args.horizon))
    return 0


if __name__ == "__main__":
    sys.exit(main())
