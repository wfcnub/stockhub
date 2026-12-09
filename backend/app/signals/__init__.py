"""Persisted signal outcome grading, bucket statistics, and backfill pipeline (#132)."""

from app.signals.grader import (
    ALL_BUCKET_HASH,
    DEFAULT_FEE_BPS,
    MARKET_FEE_BPS,
    GradedOutcome,
    OutcomeStatus,
    compute_bucket_hash,
    get_market_fee_bps,
    grade_signal_horizon,
    grade_signal_horizons,
)
from app.signals.pipeline import (
    PipelineSummary,
    backfill_signals,
    run_incremental_signal_update,
)
from app.signals.stats import (
    DEFAULT_BOOTSTRAP_SAMPLES,
    DEFAULT_BOOTSTRAP_SEED,
    LOW_SAMPLE_THRESHOLD,
    SCOPE_ALL,
    rebuild_bucket_stats,
)

__all__ = [
    "ALL_BUCKET_HASH",
    "DEFAULT_BOOTSTRAP_SAMPLES",
    "DEFAULT_BOOTSTRAP_SEED",
    "DEFAULT_FEE_BPS",
    "LOW_SAMPLE_THRESHOLD",
    "MARKET_FEE_BPS",
    "SCOPE_ALL",
    "GradedOutcome",
    "OutcomeStatus",
    "PipelineSummary",
    "backfill_signals",
    "compute_bucket_hash",
    "get_market_fee_bps",
    "grade_signal_horizon",
    "grade_signal_horizons",
    "rebuild_bucket_stats",
    "run_incremental_signal_update",
]
