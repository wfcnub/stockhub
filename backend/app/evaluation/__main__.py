"""Read-only CLI for StockHub signal evaluation.

Examples:
    cd backend && uv run python -m app.evaluation --synthetic
    cd backend && uv run python -m app.evaluation --index JCI --horizons 5,10,20 --seed 42
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path

# Allow `--synthetic` runs without requiring a live DATABASE_URL in the shell;
# `app.services.__init__` eagerly imports `app.config.settings`.
if "--synthetic" in sys.argv:
    os.environ.setdefault(
        "DATABASE_URL", "postgresql+psycopg://synthetic:synthetic@localhost:5432/synthetic"
    )

from app.evaluation.evaluator import (
    DEFAULT_BOOTSTRAP_SAMPLES,
    DEFAULT_COST_BPS,
    DEFAULT_HORIZONS,
    DEFAULT_SEED,
    evaluate_signals,
)
from app.evaluation.report import format_json_report, format_markdown_report
from app.evaluation.synthetic import generate_synthetic_dataset


def _parse_horizons(raw: str) -> tuple[int, ...]:
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    if not parts:
        raise argparse.ArgumentTypeError("horizons must not be empty")
    values: list[int] = []
    for part in parts:
        try:
            val = int(part)
        except ValueError as exc:
            raise argparse.ArgumentTypeError(f"invalid horizon integer: {part!r}") from exc
        if val <= 0:
            raise argparse.ArgumentTypeError(f"horizon must be > 0, got {val}")
        values.append(val)
    return tuple(sorted(set(values)))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.evaluation",
        description=(
            "Read-only evaluation of StockHub divergence and triangle breakout signals "
            "against a past-only, ticker-matched random-date baseline (same as the edge gate)."
        ),
    )
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="Evaluate a deterministic synthetic dataset instead of reading PostgreSQL.",
    )
    parser.add_argument(
        "--synthetic-tickers",
        type=int,
        default=12,
        help="Number of tickers to generate when --synthetic is set (default: 12).",
    )
    parser.add_argument(
        "--index",
        dest="index_code",
        default=None,
        help="Filter database tickers by index code (e.g. JCI).",
    )
    parser.add_argument(
        "--symbols",
        default=None,
        help=(
            "Comma-separated bare ticker symbols to include "
            "(e.g. BBCA,BBRI; trailing exchange suffix like .JK is stripped)."
        ),
    )
    parser.add_argument(
        "--include-inactive",
        action="store_true",
        help="Include inactive/suspended tickers when reading from PostgreSQL.",
    )
    parser.add_argument(
        "--horizons",
        type=_parse_horizons,
        default=DEFAULT_HORIZONS,
        help="Comma-separated forward return horizons in trading bars (default: 5,10,20).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"Deterministic RNG seed (default: {DEFAULT_SEED}).",
    )
    parser.add_argument(
        "--bootstrap",
        type=int,
        default=DEFAULT_BOOTSTRAP_SAMPLES,
        help=f"Number of bootstrap resamples for 95%% CIs (default: {DEFAULT_BOOTSTRAP_SAMPLES}).",
    )
    parser.add_argument(
        "--cost-bps",
        type=float,
        default=DEFAULT_COST_BPS,
        help=(
            "Optional round-trip transaction cost in basis points applied to both signal and "
            f"baseline returns (e.g. 45 for 0.45%%; default: {DEFAULT_COST_BPS:g})."
        ),
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format (default: markdown).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Write report to this file instead of stdout.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    active_symbols: set[str] | None = None
    inactive_without_bars = 0

    if args.synthetic:
        bars_by_symbol = generate_synthetic_dataset(
            num_tickers=args.synthetic_tickers,
            seed=args.seed,
        )
        data_source = f"synthetic ({args.synthetic_tickers} tickers, seed={args.seed})"
        is_synthetic = True
    else:
        # Lazy DB imports so --synthetic never requires a live PostgreSQL connection
        from app.db.database import SessionLocal  # noqa: PLC0415
        from app.evaluation.loader import load_bars_with_metadata  # noqa: PLC0415

        symbols = (
            [s.strip() for s in args.symbols.split(",") if s.strip()] if args.symbols else None
        )
        db = SessionLocal()
        try:
            loaded = load_bars_with_metadata(
                db,
                index_code=args.index_code,
                symbols=symbols,
                active_only=not args.include_inactive,
            )
        finally:
            db.close()

        bars_by_symbol = loaded.bars_by_symbol
        if args.include_inactive:
            active_symbols = loaded.active_symbols
            inactive_without_bars = loaded.inactive_without_bars

        if symbols and not bars_by_symbol:
            sys.stderr.write(
                f"Error: no tickers with price data matched --symbols {args.symbols!r}"
                + (f" in index {args.index_code.upper()}" if args.index_code else "")
                + ".\n"
            )
            return 2

        scope = f"index={args.index_code.upper()}" if args.index_code else "all indexes"
        if symbols:
            scope = f"symbols={','.join(symbols)}"
        if args.include_inactive:
            scope = f"{scope}, include-inactive"
        data_source = f"PostgreSQL (read-only, {scope})"
        is_synthetic = False

    report = evaluate_signals(
        bars_by_symbol,
        horizons=args.horizons,
        seed=args.seed,
        bootstrap_samples=args.bootstrap,
        cost_bps=args.cost_bps,
        data_source=data_source,
        is_synthetic=is_synthetic,
        active_symbols=active_symbols,
        inactive_without_bars=inactive_without_bars,
    )

    rendered = (
        format_json_report(report) if args.format == "json" else format_markdown_report(report)
    )
    if args.output is not None:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
        if not rendered.endswith("\n"):
            sys.stdout.write("\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
