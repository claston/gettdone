"""Native account grids with a separate agency-of-origin cell and a position per posting."""
import re
from bisect import bisect_left
from dataclasses import replace
from decimal import Decimal

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.cash_section import unsettled_heading
from app.application.parsers.pdf.statement_review import financial_mismatch
from app.application.parsers.pdf.verified_statements import DATE, NUMBER, VerifiedStatement, _row, day, fail, money

_COLUMNS = ("DATA", "LANCAMENTOS", "AG/ORIGEM", "VALOR(R$)", "SALDO(R$)")
_SIGNED = rf"[+-]?\s*{NUMBER}"


def is_origin_column_statement(text):
    chars = re.sub(r"\s+", "", upper(text))
    return all(key in chars for key in ("EXTRATODODIA:", "SALDOEMCONTA:", "AG/ORIGEM",
                                        "LANCAMENTOS", "VALOR(R$)", "SALDO(R$)", "SALDOANTERIOR"))


def _require(condition):
    if not condition:
        fail()


def _x(cell):
    return cell.bbox["left"]


def _y(cell):
    return cell.bbox["top"]


def _right(cell):
    return _x(cell) + cell.bbox["width"]


def _value(cell):
    _require(re.fullmatch(_SIGNED, cell.text))
    return money(re.sub(r"\s+", "", cell.text))


def _header(lines):
    titles = [c for c in lines if upper(c.text) == "AG/ORIGEM"]
    _require(len(titles) == 1)
    y = _y(titles[0])
    columns = sorted((c for c in lines if abs(_y(c)-y) < .004), key=_x)
    _require(tuple(upper(c.text).replace(" ", "") for c in columns) == _COLUMNS)
    _require(all(_right(a) <= _x(b) for a,b in zip(columns, columns[1:])))
    top = [c for c in lines if _y(c) < y-.004]
    _require(not any(unsettled_heading(c.text) for c in top))
    periods = [m for c in top if (m := re.fullmatch(rf"EXTRATO DO DIA:\s*({DATE}) ATE ({DATE})", upper(c.text)))]
    _require(len(periods) == 1)
    period = tuple(map(day, periods[0].groups()))
    _require(period[0] <= period[1])
    labels = [c for c in top if upper(c.text) == "SALDO EM CONTA:"]
    amounts = [c for c in top if re.search(r"\d,\d", c.text)]
    _require(len(labels) == len(amounts) == 1 and abs(_y(labels[0])-_y(amounts[0])) < .004
             and _right(labels[0]) <= _x(amounts[0]))
    _require(re.fullmatch(rf"R\$\s*{_SIGNED}", amounts[0].text))
    _require(not any(re.fullmatch(DATE, c.text) or re.fullmatch(r"[+-]", c.text) for c in top))
    return columns, period, money(re.sub(r"R\$|\s+", "", amounts[0].text)), y


def _partition(lines, columns):
    fields = [[] for _ in columns]
    for cell in lines:
        matching = [i for i,header in enumerate(columns) if abs(_x(cell)-_x(header)) < .005]
        _require(len(matching) == 1)
        i = matching[0]
        _require(i == len(columns)-1 or _right(cell) <= _x(columns[i+1]))
        fields[i].append(cell)
    return fields


def _history(cells, anchor):
    ordered = sorted(cells, key=_y)
    _require(len(ordered) in (1,2))
    if len(ordered) == 1:
        _require(abs(_y(ordered[0])-_y(anchor)) < .004)
    else:
        low, high = map(_y, ordered)
        _require(.008 < high-low < .035 and abs((high+low)/2-_y(anchor)) < .003)
    _require(all(not re.fullmatch(r"[+-]|[+-]?\s*[\d.]+\.\d{1,2}", c.text)
                 and not upper(c.text).startswith("SALDO ") for c in ordered))
    label = " ".join(c.text for c in ordered)
    _require(any(c.isalpha() for c in label) and not re.search(r"\d,\d", label)
             and not upper(label).startswith("SALDO ") and not any(re.fullmatch(DATE, c.text) for c in ordered))
    return label


def parse_origin_column_statement(source):
    columns, period, summary, top = _header(source.pages[0].lines)
    rows = []
    opening = previous = None
    discrepancies = 0
    totals = {"TOTAL DE ENTRADAS": Decimal(0), "TOTAL DE SAIDAS": Decimal(0)}
    confirmed_totals = set()
    for page in source.pages:
        lines = page.lines
        _require(all(0 <= _x(c) < _right(c) <= 1 and 0 <= _y(c) < 1 for c in lines))
        if page.page_number == 1:
            lines = [c for c in lines if _y(c) >= top+.004]
        footers = [c for c in lines if _x(c) > .9 and _y(c) > .91 and c.text.isdecimal()]
        _require(len(footers) == 1 and footers[0].text == str(page.page_number))
        lines = [c for c in lines if c is not footers[0]]
        _require(all(_y(c) < _y(footers[0]) for c in lines))
        if page.page_number == 1:
            old = [c for c in lines if upper(c.text) == "SALDO ANTERIOR"]
            _require(len(old) == 1 and abs(_x(old[0])-_x(columns[1])) < .005)
            group = [c for c in lines if _y(c) <= _y(old[0])+.004]
            balances = [c for c in group if abs(_x(c)-_x(columns[-1])) < .005]
            _require(len(group) == 2 and len(balances) == 1 and abs(_y(balances[0])-_y(old[0])) < .004)
            opening = previous = _value(balances[0])
            lines = [c for c in lines if _y(c) > _y(old[0])+.004]
        dates, histories, origins, amounts, positions = _partition(lines, columns)
        dates.sort(key=_y)
        _require(dates and all(_y(b)-_y(a) > .018 for a,b in zip(dates, dates[1:])))
        heights = [_y(anchor) for anchor in dates]
        grouped = [[[], [], [], []] for _ in dates]
        for column,cells in enumerate((histories, origins, amounts, positions)):
            for cell in cells:
                j = bisect_left(heights, _y(cell))
                distances = sorted((abs(_y(cell)-heights[i]), i) for i in (j-1, j) if 0 <= i < len(dates))
                distance, index = distances[0]
                _require(distance < (.019 if column == 0 else .004))
                _require(len(distances) == 1 or distances[1][0]-distance > .004)
                grouped[index][column].append(cell)
        for anchor,(history,origin,amount,position) in zip(dates, grouped):
            _require(re.fullmatch(DATE, anchor.text))
            current = day(anchor.text)
            _require(period[0] <= current <= period[1] and (not rows or rows[-1].transaction.date <= current))
            _require(len(amount) == len(position) == 1 and len(origin) <= 1)
            label = _history(history, anchor)
            value, balance = _value(amount[0]), _value(position[0])
            key = upper(label).rstrip(":")
            # Only an independently verified terminal aggregate may be
            # separated. A balance mismatch never supplies a missing role.
            if key in totals:
                _require(page.page_number == len(source.pages) and current == period[1] and rows
                         and not origin and key not in confirmed_totals and not discrepancies
                         and balance == previous and value == totals[key])
                confirmed_totals.add(key)
                continue
            _require(not confirmed_totals and not unsettled_heading(key)
                     and not re.match(r"^(?:SALDO|SUBTOTAL|TOTAIS)\b|^TOTAL(?:$| (?:D[AO]S?|DE|GERAL|ENTRADAS|SAIDAS)\b)", key))
            totals["TOTAL DE ENTRADAS" if value > 0 else "TOTAL DE SAIDAS"] += value
            if origin:
                _require(re.fullmatch(r"\d{4}", origin[0].text))
                label += " AG/ORIGEM " + origin[0].text
            row = _row(page.page_number, anchor.line_index, current, label, value, balance)
            refs = [anchor, *history, *origin, *amount, *position]
            if previous + value != balance:
                financial_mismatch()
                discrepancies += 1
                row = replace(row, warnings=[*row.warnings, "balance_consistency_failed"])
            previous = balance
            rows.append(replace(row, source_line_refs=tuple((page.page_number, c.line_index) for c in refs)))
    # The header is a current position, not a dated closing. Never substitute it.
    _require(previous == summary)
    return VerifiedStatement(rows, "native_statement_origin_column_v1", opening, previous,
        printed_balance_checks=len(rows), document_period=period, balances_are_printed=True,
        posting_currency="BRL", closing_from_posting=True, validation_failed=bool(discrepancies),
        printed_interval_discrepancies=discrepancies)
