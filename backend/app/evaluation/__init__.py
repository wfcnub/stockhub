"""Read-only signal evaluation package (issue #56).

Evaluates forward returns, hit rates, MAE/MFE, and invalidation impact for
StockHub divergence signals and triangle breakouts against a ticker-matched
past-only random-date baseline (the edge-gate baseline, #302 / #312) with bootstrap
confidence intervals.

Run via `uv run python -m app.evaluation --help`.
"""
