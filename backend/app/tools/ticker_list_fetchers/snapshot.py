"""Bundled ticker-list snapshots, used when an index's live source cannot be reached."""

from importlib import resources
from typing import List, Optional


def _load_code_file(filename: str) -> Optional[List[str]]:
    path = resources.files(__package__).joinpath("data", filename)
    if not path.is_file():
        return None
    tickers: List[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        code = line.split("#", 1)[0].strip().upper()
        if code and code not in tickers:
            tickers.append(code)
    return tickers or None


def load_snapshot_tickers(index_code: str) -> Optional[List[str]]:
    """Return the bundled ticker list for an index, or None when no snapshot exists.

    Files live in ``data/<index code lowercased>.txt``: one code per line, ``#`` starts a comment.
    """
    return _load_code_file(f"{index_code.lower()}.txt")


def load_suspended_tickers(index_code: str) -> List[str]:
    """Return known suspended/delisted symbols excluded from daily sync for an index."""
    return _load_code_file(f"{index_code.lower()}_suspended.txt") or []
