"""Markdown and JSON formatters for signal evaluation reports."""

from __future__ import annotations

import json

from app.evaluation.evaluator import EvaluationReport, GroupReport, HorizonStats, SurvivorshipDelta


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
        f"{stats.n_ticker_clusters}/{stats.n_week_clusters} | "
        f"{_fmt_pct(stats.mean_return)} | "
        f"{_fmt_pct(stats.baseline_mean_return)} | "
        f"{_fmt_pct(stats.excess_mean_return)} | "
        f"{_fmt_ci(stats.excess_mean_return_ci_ticker)} | "
        f"{_fmt_ci(stats.excess_mean_return_ci_week)} | "
        f"{_fmt_pct(stats.hit_rate, signed=False)} | "
        f"{_fmt_pct(stats.baseline_hit_rate, signed=False)} | "
        f"{_fmt_pct(stats.mean_mfe)} / {_fmt_pct(stats.mean_mae)} |"
    )


def _format_return_table(groups: tuple[GroupReport, ...]) -> list[str]:
    lines = [
        (
            "| Group | Horizon | N | Clusters (T/W) | Mean Ret | Baseline | Excess Ret | "
            "Excess 95% CI (Ticker) | Excess 95% CI (Week) | Hit Rate | Base Hit | MFE / MAE |"
        ),
        "|---|---:|---:|---:|---:|---:|---:|---|---|---:|---:|---|",
    ]
    for grp in groups:
        for h_stat in grp.horizons:
            lines.append(_format_return_row(grp.group, h_stat))
    return lines


def _format_invalidation_row(group: str, stats: HorizonStats) -> str:
    return (
        f"| `{group}` | {stats.horizon}d | {stats.n} | "
        f"{_fmt_pct(stats.invalidation_rate, signed=False)} | "
        f"{stats.surviving_n} | {_fmt_pct(stats.surviving_mean_return)} | "
        f"{_fmt_pct(stats.surviving_hit_rate, signed=False)} | "
        f"{stats.invalidated_n} | {_fmt_pct(stats.invalidated_mean_return)} | "
        f"{_fmt_pct(stats.invalidated_hit_rate, signed=False)} |"
    )


def _format_survivorship_row(delta: SurvivorshipDelta) -> str:
    return (
        f"| `{delta.group}` | {delta.horizon}d | {delta.active_n} | {delta.all_n} | "
        f"{_fmt_pct(delta.active_mean_return)} | {_fmt_pct(delta.all_mean_return)} | "
        f"{_fmt_pct(delta.signal_return_delta)} | "
        f"{_fmt_pct(delta.active_baseline_return)} | {_fmt_pct(delta.all_baseline_return)} | "
        f"{_fmt_pct(delta.baseline_return_delta)} |"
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
        (
            f"- **Round-trip cost:** {report.cost_bps:.1f} bps "
            f"({report.cost_bps / 100.0:.2f}% per trade)"
        ),
        "",
        "## 1) Forward Returns & Hit Rates vs Ticker-Matched Random Baseline (All Signals)",
        "",
    ]
    lines.extend(_format_return_table(report.groups))

    lines.extend(
        [
            "",
            "## 2) Per-Ticker Deduplicated Within Horizon (Non-Overlapping First Signal)",
            "",
        ]
    )
    lines.extend(_format_return_table(report.dedup_groups))

    lines.extend(
        [
            "",
            "## 3) Invalidation Impact (Diagnostic)",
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

    section_num = 4
    if report.survivorship is not None:
        surv = report.survivorship
        lines.extend(
            [
                "",
                f"## {section_num}) Survivorship Check (`--include-inactive`)",
                "",
                f"- **Active tickers with bars:** {surv.active_tickers_with_bars}",
                f"- **Inactive tickers with bars:** {surv.inactive_tickers_with_bars}",
                f"- **Inactive tickers without bars:** {surv.inactive_tickers_without_bars}",
                f"- **Summary:** {surv.note}",
            ]
        )
        if surv.deltas:
            lines.extend(
                [
                    "",
                    (
                        "| Group | Horizon | Active N | All N | Active Mean | All Mean | "
                        "Signal Delta | Active Base | All Base | Base Delta |"
                    ),
                    "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
                ]
            )
            for delta in surv.deltas:
                lines.append(_format_survivorship_row(delta))
        section_num += 1

    lines.extend(["", f"## {section_num}) Methodological Notes", ""])
    for note in report.notes:
        lines.append(f"- {note}")
    lines.append("")

    return "\n".join(lines)


def format_json_report(report: EvaluationReport) -> str:
    """Render an `EvaluationReport` as indented JSON."""
    return json.dumps(report.to_dict(), indent=2, sort_keys=False)
