"""Parsers for the official central-bank calendars (#282).

Sources and terms:

* Fed (FOMC): https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm. The Board's site
  is in the public domain (https://www.federalreserve.gov/disclaimer.htm); the Board asks to
  be cited.
* Bank of Japan (monetary policy meetings): https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm.
  The BoJ allows copying with credit to the Bank of Japan, except commercial use
  (https://www.boj.or.jp/en/copyright.htm). Meeting dates are facts; the source is credited
  in every row (``source_url``) and in the API contract.
* Bank Indonesia (RDG): bi.go.id does not answer from the server, so the monthly Board of
  Governors meeting dates are kept in :data:`BI_RDG_DATES` from BI's yearly announcement.

Every parser returns ``(starts_on, event_date)`` pairs, ``event_date`` being the decision day
(the last day of a two-day meeting).
"""

from __future__ import annotations

import re
from calendar import monthrange
from datetime import date

FOMC_URL = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
BOJ_URL = "https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm"
BI_URL = "https://www.bi.go.id/en/"

Meeting = tuple[date, date]  # (starts_on, event_date)

_MONTHS = {
    m: i
    for i, m in enumerate(
        [
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ],
        start=1,
    )
}


def _month(name: str) -> int | None:
    key = name.strip().rstrip(".").lower()
    if key in _MONTHS:
        return _MONTHS[key]
    short = {k[:3]: v for k, v in _MONTHS.items()}
    short["sept"] = 9
    return short.get(key[:4] if key.startswith("sept") else key[:3])


def _span(year: int, month: int, first: int, last: int | None) -> Meeting | None:
    """``first``-``last`` of a month; ``last < first`` runs into the next month (31-1)."""
    try:
        start = date(year, month, first)
        if last is None:
            return start, start
        if last >= first:
            return start, date(year, month, last)
        nxt_year, nxt_month = (year + 1, 1) if month == 12 else (year, month + 1)
        return start, date(nxt_year, nxt_month, last)
    except ValueError:
        return None


_FOMC_ROW = re.compile(
    r"fomc-meeting__month[^>]*>\s*<strong>([A-Za-z/]+)</strong>.*?"
    r"fomc-meeting__date[^>]*>\s*([^<]+?)\s*</div>",
    re.S,
)
_FOMC_YEAR = re.compile(r"(\d{4}) FOMC Meetings")


def parse_fomc(html: str) -> list[Meeting]:
    """Scheduled FOMC meetings from the Fed's calendar page."""
    out: list[Meeting] = []
    heads = list(_FOMC_YEAR.finditer(html))
    for n, head in enumerate(heads):
        year = int(head.group(1))
        end = heads[n + 1].start() if n + 1 < len(heads) else len(html)
        for row in _FOMC_ROW.finditer(html[head.end() : end]):
            month_text, day_text = row.group(1), row.group(2)
            if "notation" in day_text.lower() or "unscheduled" in day_text.lower():
                continue
            m = re.match(r"(\d{1,2})(?:\s*-\s*(\d{1,2}))?", day_text.replace("*", "").strip())
            month = _month(month_text.split("/")[0])
            if not m or month is None:
                continue
            span = _span(year, month, int(m.group(1)), int(m.group(2)) if m.group(2) else None)
            if span:
                out.append(span)
    return sorted(set(out))


_BOJ_YEAR = re.compile(r'<h2 id="p(\d{4})">')
_BOJ_ROW = re.compile(r"<tr>\s*<td>(?:<a[^>]*>)?([^<]*)", re.S)
_BOJ_DATE = re.compile(
    r"^([A-Za-z]+\.?)\s+(\d{1,2})\s*\([A-Za-z.]+\)(?:,\s*(?:([A-Za-z]+\.?)\s+)?(\d{1,2})\s*\([A-Za-z.]+\))?"
)


def parse_boj(html: str) -> list[Meeting]:
    """Monetary policy meetings (first column of each year's table) from the BoJ schedule page."""
    out: list[Meeting] = []
    heads = list(_BOJ_YEAR.finditer(html))
    for n, head in enumerate(heads):
        year = int(head.group(1))
        end = heads[n + 1].start() if n + 1 < len(heads) else len(html)
        for row in _BOJ_ROW.finditer(html[head.end() : end]):
            m = _BOJ_DATE.match(row.group(1).strip())
            if not m:
                continue
            month = _month(m.group(1))
            if month is None:
                continue
            first = int(m.group(2))
            if m.group(4) is None:
                span = _span(year, month, first, None)
            else:
                last_month = _month(m.group(3)) if m.group(3) else month
                if last_month is None:
                    continue
                try:
                    span = (date(year, month, first), date(year, last_month, int(m.group(4))))
                except ValueError:
                    span = None
            if span:
                out.append(span)
    return sorted(set(out))


# Bank Indonesia Board of Governors Meetings (RDG), 2026, as announced on 22-23 Dec 2025 and
# printed by ANTARA (https://riau.antaranews.com/berita/432631/...). Decision on the second day.
# Add each year's list when BI publishes it (December of the year before).
BI_RDG_DATES: dict[int, list[tuple[int, int, int]]] = {
    2026: [
        (1, 20, 21),
        (2, 18, 19),
        (3, 16, 17),
        (4, 21, 22),
        (5, 19, 20),
        (6, 17, 18),
        (7, 21, 22),
        (8, 18, 19),
        (9, 22, 23),
        (10, 20, 21),
        (11, 17, 18),
        (12, 15, 16),
    ],
}


def bi_rdg_meetings() -> list[Meeting]:
    out: list[Meeting] = []
    for year, rows in BI_RDG_DATES.items():
        for month, first, last in rows:
            assert 1 <= first <= last <= monthrange(year, month)[1]
            out.append((date(year, month, first), date(year, month, last)))
    return sorted(out)
