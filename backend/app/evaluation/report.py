"""Markdown and JSON formatters for signal evaluation reports."""

from __future__ import annotations

import json

from app.evaluation.evaluator import EvaluationReport, HorizonStats


def _fmt_pct(value: float | None, *, signed: bool = True) -> str:
    if value is None:
        return "—"
    pct = value * 100.0
    if signed:
        return f"{pct:+.2f}%"
    return f"{pct:.1f}%"


def _fmt_ci(ci: tuple[float, float] | None, *, signed: bool = True) -> str:
    if ci is None:
        return "—"
    lo, hi = ci
    if signed:
        return f"[{lo * 100.0:+.2f}%, {hi * 100.0:+.2f}%]"
    return f"[{lo * 100.0:.1f}%, {hi * 100.0:.1f}%]"


def _format_return_row(group: str, stats: HorizonStats) -> str:
    return (
        f"| `{group}` | {stats.horizon}d | {stats.n} | "
        f"{_fmt_pct(stats.mean_return)} {_fmt_ci(stats.mean_return_ci)} | "
        f"{_fmt_pct(stats.baseline_mean_return)} | "
        f"{_fmt_pct(stats.excess_mean_return)} {_fmt_ci(stats.excess_mean_return_ci)} | "
        f"{_fmt_pct(stats.hit_rate, signed=False)} {_fmt_ci(stats.hit_rate_ci, signed=False)} | "
        f"{_fmt_pct(stats.baseline_hit_rate, signed=False)} | "
        f"{_fmt_pct(stats.mean_mfe)} / {_fmt_pct(stats.mean_mae)} |"
    )


def _format_invalidation_row(group: str, stats: HorizonStats) -> str:
    return (
        f"| `{group}` | {stats.horizon}d | {stats.n} | "
        f"{_fmt_pct(stats.invalidation_rate, signed=False)} | "
        f"{stats.surviving_n} | {_fmt_pct(stats.surviving_mean_return)} | "
        f"{_fmt_pct(stats.surviving_hit_rate, signed=False)} | "
        f"{stats.invalidated_n} | {_fmt_pct(stats.invalidated_mean_return)} | "
        f"{_fmt_pct(stats.invalidated_hit_rate, signed=False)} |"
    )


def format_markdown_report(report: EvaluationReport) -> str:
    """Render an `EvaluationReport` as a scannable Markdown report."""
    source_label = (
        f"{report.data_source} (SYNTHETIC DATA — not live market results)"
        if report.is_synthetic
        else report.data_source
    )
    date_span = (
        f"{report.date_start} to {report.date_end}"
        if report.date_start and report.date_end
        else "—"
    )
    horizons_str = ", ".join(f"{h}d" for h in report.horizons)

    lines: list[str] = [
        "# StockHub Signal Evaluation Report",
        "",
        f"- **Data source:** {source_label}",
        (
            f"- **Tickers / bars:** {report.ticker_count} tickers, "
            f"{report.total_bars:,} bars ({date_span})"
        ),
        f"- **Signals evaluated:** {report.total_signals:,}",
        f"- **Horizons:** {horizons_str}",
        f"- **Seed / bootstrap:** seed={report.seed}, resamples={report.bootstrap_samples}",
        "",
        "## 1) Forward Returns & Hit Rates vs Ticker-Matched Random Baseline",
        "",
        (
            "| Group | Horizon | N | Mean Return (95% CI) | Baseline | "
            "Excess Return (95% CI) | Hit Rate (95% CI) | Baseline Hit | MFE / MAE |"
        ),
        "|---|---:|---:|---|---:|---|---|---:|---|",
    ]

    for grp in report.groups:
        for h_stat in grp.horizons:
            lines.append(_format_return_row(grp.group, h_stat))

    lines.extend(
        [
            "",
            "## 2) Invalidation Impact (Diagnostic)",
            "",
            (
                "| Group | Horizon | N | Inv. Rate | Surviving N | Surviving Mean | "
                "Surviving Hit | Invalidated N | Invalidated Mean | Invalidated Hit |"
            ),
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )

    for grp in report.groups:
        for h_stat in grp.horizons:
            if h_stat.n == 0:
                continue
            lines.append(_format_invalidation_row(grp.group, h_stat))

    lines.extend(["", "## 3) Methodological Notes", ""])
    for note in report.notes:
        lines.append(f"- {note}")
    lines.append("")

    return "\n".join(lines)


def format_json_report(report: EvaluationReport) -> str:
    """Render an `EvaluationReport` as indented JSON."""
    return json.dumps(report.to_dict(), indent=2, sort_keys=False)
