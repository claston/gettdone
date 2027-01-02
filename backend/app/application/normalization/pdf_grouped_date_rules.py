from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from app.application.normalization.date import MONTH_PATTERN, build_iso_date, parse_statement_date
from app.application.normalization.text import normalize_upper_text

DATE_HEADER_PATTERN = re.compile(rf"^(?P<day>\d{{2}})\s+(?P<month>{MONTH_PATTERN}),?\s+(?P<year>\d{{4}})(?P<rest>.*)$")
MONTH_ONLY_DATE_PATTERN = re.compile(
    rf"^(?P<day>\d{{1,2}})\s+(?P<month>{MONTH_PATTERN})(?:\s+(?P<year>\d{{4}}))?(?P<rest>.*)$"
)
SLASH_DATE_PATTERN = re.compile(
    r"^(?P<day>\d{1,2})/(?P<month>\d{1,2})(?:/(?P<year>\d{2,4}))?(?P<rest>.*)$"
)
WEEKDAY_GROUP_DATE_PATTERN = re.compile(
    r"^(?:SEGUNDA|TERCA|QUARTA|QUINTA|SEXTA|SABADO|DOMINGO)(?:-FEIRA)?\s*,?\s*"
    r"(?P<day>\d{1,2})\s+DE\s+"
    r"(?P<month>JANEIRO|FEVEREIRO|MARCO|ABRIL|MAIO|JUNHO|JULHO|AGOSTO|SETEMBRO|OUTUBRO|NOVEMBRO|DEZEMBRO)"
    r"\s+DE\s+(?P<year>\d{4})(?P<rest>.*)$"
)
LEADING_FULL_MONTH_DATE_PATTERN = re.compile(
    r"^(?P<day>\d{1,2})\s+DE\s+"
    r"(?P<month>JANEIRO|FEVEREIRO|MARCO|ABRIL|MAIO|JUNHO|JULHO|AGOSTO|SETEMBRO|OUTUBRO|NOVEMBRO|DEZEMBRO)"
    r"\s+DE\s+(?P<year>\d{4})"
    r"(?:\s*,?\s*(?:SEGUNDA|TERCA|QUARTA|QUINTA|SEXTA|SABADO|DOMINGO)(?:-FEIRA)?)?(?P<rest>.*)$"
)
FULL_MONTH_TO_ABBREV = {
    "JANEIRO": "JAN",
    "FEVEREIRO": "FEV",
    "MARCO": "MAR",
    "ABRIL": "ABR",
    "MAIO": "MAI",
    "JUNHO": "JUN",
    "JULHO": "JUL",
    "AGOSTO": "AGO",
    "SETEMBRO": "SET",
    "OUTUBRO": "OUT",
    "NOVEMBRO": "NOV",
    "DEZEMBRO": "DEZ",
}


@dataclass(frozen=True)
class GroupedDateMatch:
    date: str
    rest: str


def parse_grouped_date_line(
    raw_line: str,
    *,
    inferred_year: int | None,
    allow_slash_date_rest: bool = False,
) -> GroupedDateMatch | None:
    # PDF icon fonts can emit private-use calendar glyphs before date headings.
    # Remove only that prefix; retain ordinary text and icons inside the content.
    date_line = raw_line.lstrip()
    while date_line and unicodedata.category(date_line[0]) == "Co":
        date_line = date_line[1:].lstrip()
    normalized_line = normalize_upper_text(date_line)

    slash_match = SLASH_DATE_PATTERN.match(normalized_line)
    if slash_match:
        rest_value = (slash_match.group("rest") or "").strip()
        if rest_value and not allow_slash_date_rest:
            return None
        token = normalized_line[:slash_match.start("rest")]
        return GroupedDateMatch(
            date=parse_statement_date(token, inferred_year),
            rest=rest_value,
        )

    weekday_match = WEEKDAY_GROUP_DATE_PATTERN.match(normalized_line)
    if weekday_match:
        month_abbrev = FULL_MONTH_TO_ABBREV.get(weekday_match.group("month"))
        if month_abbrev is None:
            return None
        return GroupedDateMatch(
            date=build_iso_date(
                year=weekday_match.group("year"),
                month_abbrev=month_abbrev,
                day=weekday_match.group("day"),
            ),
            rest=weekday_match.group("rest"),
        )

    leading_full_month_match = LEADING_FULL_MONTH_DATE_PATTERN.match(normalized_line)
    if leading_full_month_match:
        month_abbrev = FULL_MONTH_TO_ABBREV.get(leading_full_month_match.group("month"))
        if month_abbrev is None:
            return None
        return GroupedDateMatch(
            date=build_iso_date(
                year=leading_full_month_match.group("year"),
                month_abbrev=month_abbrev,
                day=leading_full_month_match.group("day"),
            ),
            rest=leading_full_month_match.group("rest"),
        )

    date_match = DATE_HEADER_PATTERN.match(normalized_line)
    if date_match:
        return GroupedDateMatch(
            date=build_iso_date(
                year=date_match.group("year"),
                month_abbrev=date_match.group("month"),
                day=date_match.group("day"),
            ),
            rest=date_match.group("rest"),
        )

    month_only_match = MONTH_ONLY_DATE_PATTERN.match(normalized_line)
    if not month_only_match:
        return None

    return GroupedDateMatch(
        date=parse_statement_date(normalized_line[:month_only_match.start("rest")], inferred_year),
        rest=month_only_match.group("rest"),
    )
