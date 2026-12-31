"""Printed context resolves row dates/order; controls never invent cash movements."""

import re
from bisect import bisect_left
from dataclasses import replace
from datetime import datetime
from decimal import Decimal

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.document_period import unique_document_period
from app.application.parsers.pdf.row_geometry import baseline
from app.application.parsers.pdf.statement_review import financial_mismatch
from app.application.parsers.pdf.verified_statements import DATE, day, fail

_RANGE = rf"({DATE})\s*(?:(?:A|ATE|[-–])\s*)?({DATE})\b"
_PERIOD = re.compile(rf"PERIODOS?(?: DO EXTRATO)?\s*:?\s*(?:DE\s+)?{_RANGE}")
_LABEL = re.compile(r"^PERIODOS?\b")
_TABLE = re.compile(r"^(?:DATA(?:$| (?:DOCUMENTO|HISTORICO)\b)|VALOR(?: \(R\$\))?$|LANCAMENTO \(R\$\)$|RESUMO$|TOTALIZADORES$)")
_ADMIN = re.compile(r"^(?:DATA (?:DE )?)?(?:EMISSAO|EMITIDO|IMPRESSAO|IMPRESSO|VENCIMENTO|PAGINA|AGENDAMENTO)\b")
_ISSUE_FIELD = re.compile(
    rf"(?:DATA (?:DE )?)?(?:EMISSAO|EMITIDO|IMPRESSAO|IMPRESSO)(?: EM)? *:? *{DATE}(?:,? \d{{2}}:\d{{2}}(?::\d{{2}})?)?"
)


def labelled_row_period(text):
    # OCR may omit the range's dash, but both complete dates and the label must
    # remain readable. Issue dates and credit-limit expiries are not coverage.
    matches = re.findall(rf"\bPERIODO\s*:?\s*{_RANGE}", upper(text))
    return unique_document_period(matches, parse_date=day) if matches else (None, None)


def _range_field(label, lines):
    """A separate administrative field ends the range, even on the same baseline."""
    top = label.bbox["top"]
    bottom = top + label.bbox["height"]
    # An unrelated off-page footer has no role in assembling this field.
    # Only vertically overlapping boxes can share its baseline.
    row = sorted(((other, text) for other, text in lines
                  if other.bbox["top"] <= bottom and other.bbox["top"] + other.bbox["height"] >= top
                  and abs(baseline(label) - baseline(other)) <= min(label.bbox["height"], other.bbox["height"]) / 2),
                 key=lambda pair: pair[0].bbox["left"])
    if len({line.bbox["left"] for line, _ in row}) != len(row):
        return None
    parts = []
    for line, text in row:
        if line is not label and _ADMIN.match(text):
            if parts:
                break
            continue
        if not parts and line is not label:
            # A leading narrative like "CONTRATO" changes the label's meaning.
            return None
        parts.append(text)
    field = " ".join(parts)
    # A single text object may contain two complete, separately labelled fields.
    match = _PERIOD.match(field)
    if match:
        tail = field[match.end():].strip()
        return match if not tail or _ISSUE_FIELD.fullmatch(tail) else None
    # A wrapped label owns only a unique, aligned range on the next line.
    # Do not jump over a stamp or borrow a range from another column.
    if len(row) == 1 and re.fullmatch(r"PERIODOS?(?: DO EXTRATO)? *:?", field):
        below = [(line, text) for line, text in lines if bottom <= line.bbox["top"] <= bottom + label.bbox["height"]]
        if len(below) == 1:
            line, text = below[0]
            if abs(line.bbox["left"] - label.bbox["left"]) <= label.bbox["height"]:
                return _PERIOD.fullmatch(field + " " + text)
    return None


def first_cash_row(lines, *, date_right, value_left):
    # On a continued page the first posting can precede all headings, even
    # the only printed summary. The dates *inside* a split range are not day
    # column anchors. Use the same column bounds as the financial reader.
    boundary = float("inf")
    amounts = sorted(baseline(line) for line, text in lines
                     if line.bbox["left"] >= value_left and re.search(r"\d,\d{2}", text))
    for line, text in lines:
        if line.bbox["left"] >= date_right or not re.fullmatch(r"\d{2}/\d{2}(?:/\d{4})?", text):
            continue
        y = baseline(line)
        index = bisect_left(amounts, y - line.bbox["height"])
        if index < len(amounts) and amounts[index] <= y + line.bbox["height"]:
            boundary = min(boundary, y)
    return boundary


def cash_page_period(page, *, date_right, value_left):
    """None continues the block. An unresolved declaration stops year inheritance."""
    lines = [(line, upper(line.text)) for line in page.lines if line.bbox and line.text.strip()]
    labels = [line for line, text in lines if _LABEL.match(text)]
    if not labels:
        return None
    heading = min((baseline(line) for line, text in lines if _TABLE.match(text)), default=float("inf"))
    first = first_cash_row(lines, date_right=date_right, value_left=value_left)
    if min(first, heading) == float("inf"):
        return None
    summary = min((baseline(line) for line, text in lines if text in {"RESUMO", "TOTALIZADORES"}), default=None)
    matches, footer = [], []
    for label in labels:
        # A repeated title can precede a left-margin declaration. A period
        # quoted in the history column below the titles cannot reset the year.
        y = baseline(label)
        if (y < first and (y < heading or label.bbox["left"] < date_right)
                and (summary is None or y < summary)):
            match = _range_field(label, lines)
            if not match:
                return (None, None)
            matches.append(match.groups())
        elif summary is not None and baseline(label) > summary and (match := _range_field(label, lines)):
            footer.append(match.groups())
    if not matches:
        return None
    # A declaration after the summary can contradict a header, never supply it.
    return unique_document_period(matches + footer, parse_date=day)


def contextual_row_date(value, period):
    if len(value) == 10:
        return day(value)
    start, end = period
    if start is None or end is None:
        fail("Não há ano inequívoco para as datas abreviadas do extrato.")
    candidates = set()
    for year in range(int(start[:4]), int(end[:4]) + 1):
        try:
            candidate = datetime.strptime(f"{value}/{year}", "%d/%m/%Y").date().isoformat()
        except ValueError:
            continue
        if start <= candidate <= end:
            candidates.add(candidate)
    if len(candidates) != 1:
        fail("O período não confirma um ano único para a data do lançamento.")
    return candidates.pop()


def chronological_rows(rows, *, opening_position, first_row_position):
    ascending = all(a.transaction.date <= b.transaction.date for a, b in zip(rows, rows[1:]))
    descending = all(a.transaction.date >= b.transaction.date for a, b in zip(rows, rows[1:]))
    if not ascending and not descending:
        fail("A ordem de datas da tabela não pode ser confirmada.")
    # On a single date, the physical opening disambiguates the direction. Never
    # sort individual movements or pick a sequence that happens to reconcile.
    reverse = descending and (not ascending or opening_position is not None and opening_position > first_row_position)
    return list(reversed(rows)) if reverse else rows


def validate_idle_day_controls(rows, opening, controls):
    """A pending-only day still has a printed available-cash control to check."""
    cash_days = {row.transaction.date for row in rows}
    pending = iter(rows)
    current = next(pending, None)
    running, checked = opening, 0
    for date, values in sorted(controls.items()):
        if date in cash_days:
            continue
        while current is not None and current.transaction.date <= date:
            running += Decimal(str(current.transaction.amount))
            current = next(pending, None)
        if any(value != running for value in values):
            financial_mismatch()
        checked += len(values)
    return checked


def check_available_daily_intervals(rows, controls):
    """Check intervals after a printed control, without deriving an opening."""
    by_day = {}
    for index, row in enumerate(rows):
        by_day.setdefault(row.transaction.date, []).append(index)
    rows = list(rows)
    running, checked = None, 0
    for date in sorted(set(by_day) | set(controls)):
        indices = by_day.get(date, [])
        if running is not None:
            running += sum((Decimal(str(rows[i].transaction.amount)) for i in indices), Decimal(0))
        values = controls.get(date, [])
        if not values:
            continue
        if running is not None:
            if any(value != running for value in values):
                financial_mismatch()
            checked += len(values)
        if len(set(values)) > 1:
            financial_mismatch()
        running = values[0] if len(set(values)) == 1 else None
        if indices:
            rows[indices[-1]] = replace(rows[indices[-1]], running_balance=float(running) if running is not None else None)
    return rows, checked
