"""Read-only signal evaluation package (issue #56).

Evaluates forward returns, hit rates, MAE/MFE, and invalidation impact for
StockHub divergence signals and triangle breakouts against a ticker-matched
random-date baseline with bootstrap confidence intervals.

Run via `uv run python -m app.evaluation --help`.
"""
