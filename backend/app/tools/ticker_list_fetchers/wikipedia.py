"""US index constituents from Wikipedia list pages (#142).

Wikipedia keeps the S&P 500 and Nasdaq-100 member lists in a table with id ``constituents``.
The fetchers read the symbol column of that table; when the page cannot be reached or the table
changes shape, ``DataSyncService`` falls back to the bundled snapshot in ``data/<code>.txt``.
US_ETF has no live source: its curated file is the list.

Symbols are kept in the exchange form (``BRK.B``); the sync maps them to Yahoo's form
(``BRK-B``) when it downloads prices.
"""

import re
from html.parser import HTMLParser
from typing import List, Optional

from curl_cffi import requests

from .base import TickerListFetcher
from .snapshot import load_snapshot_tickers

_SYMBOL = re.compile(r"[A-Z][A-Z0-9]{0,5}(?:[.\-][A-Z0-9]{1,2})?")


class _TableColumnParser(HTMLParser):
    """Collect the text of one column of the table with a given id."""

    def __init__(self, table_id: str, column: str) -> None:
        super().__init__(convert_charrefs=True)
        self.table_id = table_id
        self.column = column.strip().lower()
        self.values: List[str] = []
        self.found_table = False
        self._depth = 0  # table nesting depth inside the target table; 0 = outside
        self._row: List[str] = []
        self._header: List[str] = []
        self._cell: Optional[List[str]] = None
        self._col_index: Optional[int] = None

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag == "table":
            if self._depth:
                self._depth += 1
            elif dict(attrs).get("id") == self.table_id and not self.found_table:
                self.found_table = True
                self._depth = 1
            return
        if self._depth != 1:
            return
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "table" and self._depth:
            self._depth -= 1
            return
        if self._depth != 1:
            return
        if tag in ("td", "th") and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr":
            self._finish_row()

    def handle_data(self, data: str) -> None:
        if self._depth == 1 and self._cell is not None:
            self._cell.append(data)

    def _finish_row(self) -> None:
        row, self._row = self._row, []
        if not row:
            return
        if self._col_index is None:
            names = [cell.lower() for cell in row]
            if self.column in names:
                self._header = names
                self._col_index = names.index(self.column)
            return
        if self._col_index < len(row):
            self.values.append(row[self._col_index])


def parse_constituent_symbols(html: str, column: str, table_id: str = "constituents") -> List[str]:
    """Return the unique, valid symbols from ``column`` of the table ``table_id``.

    Raises ValueError when the table or column is missing, so callers fall back to the snapshot
    instead of syncing an empty or garbled list.
    """
    parser = _TableColumnParser(table_id, column)
    parser.feed(html)
    parser.close()
    if not parser.found_table:
        raise ValueError(f"table id={table_id!r} not found")
    if parser._col_index is None:
        raise ValueError(f"column {column!r} not found in table {table_id!r}")
    symbols: List[str] = []
    for raw in parser.values:
        symbol = raw.strip().upper()
        if _SYMBOL.fullmatch(symbol) and symbol not in symbols:
            symbols.append(symbol)
    return symbols


class WikipediaConstituentsFetcher(TickerListFetcher):
    """Base fetcher: subclasses set ``url``, ``column`` and ``min_count``."""

    url: str = ""
    column: str = "Symbol"
    min_count: int = 1

    def __init__(self, timeout: int = 30):
        self.timeout = timeout

    def fetch_tickers(self) -> List[str]:
        try:
            resp = requests.get(self.url, impersonate="chrome", timeout=self.timeout)
            resp.raise_for_status()
            symbols = parse_constituent_symbols(resp.text, self.column)
        except Exception as e:
            raise RuntimeError(f"Failed to read constituents from {self.url}: {e}") from e
        if len(symbols) < self.min_count:
            raise RuntimeError(
                f"Only {len(symbols)} symbols parsed from {self.url}; expected at least "
                f"{self.min_count}. The page layout may have changed."
            )
        return symbols


class Sp500TickerListFetcher(WikipediaConstituentsFetcher):
    """S&P 500 members (about 503 share classes)."""

    url = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
    column = "Symbol"
    min_count = 450


class Ndx100TickerListFetcher(WikipediaConstituentsFetcher):
    """Nasdaq-100 members (about 101 share classes)."""

    url = "https://en.wikipedia.org/wiki/List_of_NASDAQ-100_companies"
    column = "Ticker"
    min_count = 90


class UsEtfTickerListFetcher(TickerListFetcher):
    """Curated US ETF list with no live source: the bundled ``data/us_etf.txt`` is the source.

    It is returned as the live list, so removing a line from the file deactivates that ETF on
    the next sync (a snapshot fallback never deactivates).
    """

    index_code = "US_ETF"

    def fetch_tickers(self) -> List[str]:
        tickers = load_snapshot_tickers(self.index_code)
        if not tickers:
            raise RuntimeError(
                f"Bundled list data/{self.index_code.lower()}.txt is missing or empty"
            )
        return tickers
