"""Asia large-cap index constituents from Wikipedia (#142).

Mirabel's sign-off on #142 approves large-cap lists only (no full-exchange lists):
- ``STI``: Straits Times Index (SGX, 30 constituents, Yahoo suffix ``.SI``)
- ``HSI``: Hang Seng Index (HKEX, ~85 constituents, 4-digit zero-padded, Yahoo suffix ``.HK``)
- ``N225``: Nikkei 225 (TSE, 225 constituents, 4-char alphanumeric, Yahoo suffix ``.T``)
- ``KLCI``: FTSE Bursa Malaysia KLCI (KLSE, 30 constituents, 4-digit numeric, Yahoo suffix ``.KL``)

When a live Wikipedia read fails or the page layout changes, ``DataSyncService`` falls back to
the bundled snapshot in ``data/<code>.txt``.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Callable, List, Optional

from curl_cffi import requests

from .base import TickerListFetcher

_SGX_CODE = re.compile(r"^(?:SGX:\s*)?([A-Z0-9]{2,5})$")
_HKEX_CODE = re.compile(r"(?:SEHK:\s*)?(\d{1,5})$")
_KLSE_CODE = re.compile(r"^(\d{4})$")
_TYO_CODE = re.compile(r"\bTYO\s*:\s*([0-9A-Z]{4})\b")
_HTML_TAG = re.compile(r"<[^>]+>")


class _HeaderTableColumnParser(HTMLParser):
    """Collect cells from one column of the first table matching ``table_id`` or ``column``."""

    def __init__(self, column: str, table_id: Optional[str] = None) -> None:
        super().__init__(convert_charrefs=True)
        self.column = column.strip().lower()
        self.table_id = table_id
        self.values: List[str] = []
        self.found = False
        self._depth = 0
        self._in_candidate = False
        self._row: List[str] = []
        self._cell: Optional[List[str]] = None
        self._col_index: Optional[int] = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag == "table":
            if self._depth:
                self._depth += 1
            elif not self.found:
                tid = dict(attrs).get("id")
                if self.table_id is None or tid == self.table_id:
                    self._in_candidate = True
                    self._col_index = None
                    self._depth = 1
            return
        if not self._in_candidate or self._depth != 1:
            return
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "table" and self._depth:
            self._depth -= 1
            if self._depth == 0:
                if self._col_index is not None:
                    self.found = True
                self._in_candidate = False
            return
        if not self._in_candidate or self._depth != 1:
            return
        if tag in ("td", "th") and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr":
            self._finish_row()

    def handle_data(self, data: str) -> None:
        if self._in_candidate and self._depth == 1 and self._cell is not None:
            self._cell.append(data)

    def _finish_row(self) -> None:
        row, self._row = self._row, []
        if not row:
            return
        if self._col_index is None:
            names = [cell.lower() for cell in row]
            if self.column in names:
                self._col_index = names.index(self.column)
            return
        if self._col_index < len(row):
            self.values.append(row[self._col_index])


def parse_table_column(
    html: str,
    column: str,
    normalize: Callable[[str], Optional[str]],
    *,
    table_id: Optional[str] = None,
) -> List[str]:
    """Extract and normalize unique symbols from a table column on a Wikipedia page."""
    parser = _HeaderTableColumnParser(column, table_id=table_id)
    parser.feed(html)
    parser.close()
    if not parser.found:
        target = f"table id={table_id!r}" if table_id else "any table"
        raise ValueError(f"column {column!r} not found in {target}")
    symbols: List[str] = []
    for raw in parser.values:
        sym = normalize(raw.strip().upper())
        if sym and sym not in symbols:
            symbols.append(sym)
    return symbols


def parse_sti_symbols(html: str) -> List[str]:
    """Parse Straits Times Index (SGX) symbols from Wikipedia's ``Stock symbol`` column."""

    def _norm(raw: str) -> Optional[str]:
        m = _SGX_CODE.fullmatch(raw)
        return m.group(1) if m else None

    return parse_table_column(html, "Stock symbol", _norm)


def parse_hsi_symbols(html: str) -> List[str]:
    """Parse Hang Seng Index (HKEX) symbols as 4-digit zero-padded codes (Yahoo ``XXXX.HK``)."""

    def _norm(raw: str) -> Optional[str]:
        m = _HKEX_CODE.search(raw)
        if not m:
            return None
        digits = m.group(1)
        return digits.zfill(4) if len(digits) < 4 else digits

    return parse_table_column(html, "Ticker", _norm, table_id="constituents")


def parse_klci_symbols(html: str) -> List[str]:
    """Parse FTSE Bursa Malaysia KLCI (KLSE) 4-digit stock codes."""

    def _norm(raw: str) -> Optional[str]:
        m = _KLSE_CODE.fullmatch(raw)
        return m.group(1) if m else None

    return parse_table_column(html, "Stock Code", _norm)


def parse_n225_symbols(html: str) -> List[str]:
    """Parse Nikkei 225 (TSE) 4-character ``TYO: XXXX`` codes from the Wikipedia page."""
    text = _HTML_TAG.sub(" ", html)
    symbols: List[str] = []
    for code in _TYO_CODE.findall(text.upper()):
        if code not in symbols:
            symbols.append(code)
    if not symbols:
        raise ValueError("no TYO: constituent codes found on page")
    return symbols


class _AsiaWikipediaFetcher(TickerListFetcher):
    url: str = ""
    min_count: int = 1

    def __init__(self, timeout: int = 30) -> None:
        self.timeout = timeout

    def _parse(self, html: str) -> List[str]:
        raise NotImplementedError

    def fetch_tickers(self) -> List[str]:
        try:
            resp = requests.get(self.url, impersonate="chrome", timeout=self.timeout)
            resp.raise_for_status()
            symbols = self._parse(resp.text)
        except Exception as exc:
            raise RuntimeError(f"Failed to read constituents from {self.url}: {exc}") from exc
        if len(symbols) < self.min_count:
            raise RuntimeError(
                f"Only {len(symbols)} symbols parsed from {self.url}; expected at least "
                f"{self.min_count}. The page layout may have changed."
            )
        return symbols


class StiTickerListFetcher(_AsiaWikipediaFetcher):
    """Straits Times Index (SGX, 30 large-cap constituents)."""

    url = "https://en.wikipedia.org/wiki/Straits_Times_Index"
    min_count = 25

    def _parse(self, html: str) -> List[str]:
        return parse_sti_symbols(html)


class HsiTickerListFetcher(_AsiaWikipediaFetcher):
    """Hang Seng Index (HKEX, ~85 large-cap constituents)."""

    url = "https://en.wikipedia.org/wiki/Hang_Seng_Index"
    min_count = 70

    def _parse(self, html: str) -> List[str]:
        return parse_hsi_symbols(html)


class N225TickerListFetcher(_AsiaWikipediaFetcher):
    """Nikkei 225 (TSE, 225 large-cap constituents)."""

    url = "https://en.wikipedia.org/wiki/Nikkei_225"
    min_count = 200

    def _parse(self, html: str) -> List[str]:
        return parse_n225_symbols(html)


class KlciTickerListFetcher(_AsiaWikipediaFetcher):
    """FTSE Bursa Malaysia KLCI (KLSE, 30 large-cap constituents)."""

    url = "https://en.wikipedia.org/wiki/FTSE_Bursa_Malaysia_KLCI"
    min_count = 25

    def _parse(self, html: str) -> List[str]:
        return parse_klci_symbols(html)
