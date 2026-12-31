"""Separate cash from the signed account summary, future instructions and investments."""
import re
from itertools import pairwise

from app.application.normalization.explicit_signed_money import parse_parenthesized_signed_money
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.verified_statements import DATE, NUMBER, day, fail

INFO = "INFORMACOES ADICIONAIS"
FUTURE = "LANCAMENTOS FUTUROS"
INVESTMENTS = "APLICACOES FINANCEIRAS"
_SECTIONS = {INFO, FUTURE, INVESTMENTS}
_SIGNED = re.compile(rf"({NUMBER})\s*\(([+-])\)")


def _require(valid):
    if not valid:
        fail("Não foi possível separar o saldo da conta, as aplicações e os lançamentos futuros. "
             "Confira as tabelas após o fechamento do extrato.")


def heading_background(source, bounds, color):
    left, top, right, bottom = bounds
    if not (left < .1 and right > .9 and 0 < bottom-top < .035
            and color[3] == 255 and min(color[:3]) >= 200):
        return False
    covered = [line for line in source.lines if line.bbox["top"] < bottom
               and line.bbox["top"] + line.bbox["height"] > top]
    return len(covered) == 1 and upper(covered[0].text) in _SECTIONS


def _center(item):
    return item.bbox["top"] + item.bbox["height"]/2


def _aligned(row):
    return all(abs(_center(v)-_center(row[0])) < row[0].bbox["height"]*.35
               and u.bbox["left"] + u.bbox["width"] < v.bbox["left"] for u, v in pairwise(row))


def cash_schedule(lines):
    """Separate a self-contained future grid before forming dated cash groups.

    Every cell must belong to a typed column. The caller must still establish
    a dated closing position immediately before this section.
    """
    headings = [line for line in lines if upper(line.text) == FUTURE]
    if not headings:
        return lines, ()
    _require(len(headings) == 1)
    title = headings[0]
    ledger = [line for line in lines if _center(line) < _center(title)]
    tail = [line for line in lines if line is not title and _center(line) >= _center(title)]
    _require(tail and all(abs(_center(line) - _center(title)) > title.bbox["height"] * .6
                          for line in ledger + tail))
    groups = []
    for line in sorted(tail, key=_center):
        if not groups or _center(line) - _center(groups[-1][0]) > line.bbox["height"] * .35:
            groups.append([])
        groups[-1].append(line)
    for group in groups:
        group.sort(key=lambda v: v.bbox["left"])
        _require(_aligned(group))
    header = groups[0]
    names = [upper(v.text) for v in header]
    _require(len(groups) > 1 and len(names) == 3 and names[0] in {"DIA", "DATA"}
             and names[1] == "HISTORICO" and names[2] in {"VALOR", "VALOR R$"})
    dates = []
    for cells in groups[1:]:
        _require(len(cells) == 3)
        anchor, history, value = cells
        _require(all(abs(cell.bbox["left"] - label.bbox["left"]) < label.bbox["height"] * 2
                     for cell, label in zip(cells[:2], header[:2])))
        _require(value.bbox["left"] + value.bbox["width"] >= header[2].bbox["left"]
                 and re.fullmatch(rf"{NUMBER}\s*[CD]", upper(value.text)))
        label = upper(history.text)
        _require(re.fullmatch(DATE, anchor.text) and re.search("[A-Z]", label)
                 and not re.search(r"\b(?:EFETIVAD[OA]|REALIZAD[OA]|LIQUIDAD[OA])\b", label)
                 and not re.search(rf"{NUMBER}|{DATE}", label)
                 and not re.match(r"^(?:\d+\s+)?(?:SALDO|TOTAL|LANCAMENTOS|EXTRATO|AGENCIA|CONTA|RESUMO)\b",
                                  label))
        dates.append(day(anchor.text))
    return ledger, tuple(dates)


def check_cash_close(lines, anchor, columns):
    """The space before a future grid must contain only the dated close."""
    band = [item for item in lines if _center(item) >= _center(anchor) - anchor.bbox["height"] * .4]
    positions = []
    for item in band:
        text = upper(item.text)
        x = item.bbox["left"]
        if item.id == anchor.id:
            continue
        _require(abs(_center(item) - _center(anchor)) <= anchor.bbox["height"] * 1.25)
        if x < columns["HISTORICO"] - .02:
            _require(re.fullmatch(r"0{4,5}(?: 0{5})?", text))
        elif x < columns["DOCUMENTO"] - .07:
            _require(re.fullmatch(r"(?:999|(?:999)?SALDO)", text.replace(" ", "")))
        else:
            _require(x + item.bbox["width"] >= columns["SALDO"] - .005)
            positions.append(text)
    _require(re.fullmatch(rf"{NUMBER}\s*[CD]", " ".join(positions)))


def check_cash_scope(frames, rows):
    """An appendix cannot strengthen a ledger containing unowned evidence."""
    from app.application.parsers.pdf.cash_section import unposted_status
    from app.application.parsers.pdf.row_geometry import nearest_row

    accounts, branches = set(), set()
    for _, columns, dates, lines, slope, financial in frames:
        for line in lines:
            label = upper(line.text)
            for field, owners in (("CONTA CORRENTE", accounts), ("AGENCIA", branches)):
                if match := re.match(rf"^{field}:?\s+([\d.X*-]+)(?=\s|$)", label):
                    _require(line.bbox["top"] < dates[0].bbox["top"] and "*" not in label)
                    owners.add(match[1])
        for cell in financial:
            _require(nearest_row(cell, dates, slope=slope, max_distance=cell.bbox["height"] * .6))
    _require(len(accounts) <= 1 and len(branches) <= 1)
    _require(not any(unposted_status(row.transaction.description) for row in rows))
    _, columns, dates, lines, _, _ = frames[-1]
    check_cash_close(lines, dates[-1], columns)


def appendix_entries(parts, end, closing):
    """Consume every cell after the dated close. A new page must repeat its section."""
    rows = []
    for lines in parts:
        _require(lines and upper(lines[0].text) == INFO)
        _require(all(_center(a) <= _center(b) + a.bbox["height"]*.35 for a, b in pairwise(lines)))
        rows.extend(lines[1:])
    _require(len(rows) >= 22)

    def pair(offset, label, pattern):
        a, b = rows[offset:offset + 2]
        _require(upper(a.text) == label and a.bbox["left"] < .1 and b.bbox["left"] > .72)
        _require(a.page_number == b.page_number and _aligned((a, b)) and re.fullmatch(pattern, b.text))
        return b.text

    sweep = parse_parenthesized_signed_money(pair(0, "INVEST. RESGATE AUTOM.", _SIGNED))
    combined = parse_parenthesized_signed_money(pair(2, "SALDO", _SIGNED))
    _require(sweep >= 0 and closing + sweep == combined)
    for start, label in ((4, "JUROS"), (8, "IOF")):
        caption = upper(rows[start].text)
        _require(caption in {label, label + " *"})
        pair(start, caption, NUMBER)
        _require(day(pair(start+2, "DATA DE DEBITO DE " + label, DATE)) >= end)
    _require(upper(rows[12].text) == FUTURE and upper(rows[-3].text) == INVESTMENTS)
    header = rows[13:16]
    _require([upper(v.text) for v in header] == ["DIA", "HISTORICO", "VALOR"] and _aligned(header))
    xs = [v.bbox["left"] for v in header]
    _require(xs[0] < .1 and .12 < xs[1] < .4 and xs[2] > .72)
    _require(all(v.page_number == rows[12].page_number for v in rows[12:]))
    pending = rows[16:-3]
    _require(pending and len(pending) % 3 == 0)
    previous = _center(header[0])
    for i in range(0, len(pending), 3):
        anchor, text, value = pending[i:i+3]
        _require(previous + .6 * anchor.bbox["height"] < _center(anchor) < _center(rows[-3]))
        previous = _center(anchor)
        _require(_aligned((anchor, text, value)) and abs(anchor.bbox["left"]-xs[0]) < .02
                 and abs(text.bbox["left"]-xs[1]) < .02 and value.bbox["left"] > .72)
        _require(re.fullmatch(DATE, anchor.text) and day(anchor.text) > end and _SIGNED.fullmatch(value.text))
        _require(re.search("[A-Z]", upper(text.text)) and not re.search(rf"{NUMBER}|{DATE}", text.text)
                 and not re.match(r"^(?:SALDO|TOTAL|LANCAMENTOS|EXTRATO|AGENCIA|CONTA|RESUMO)\b", upper(text.text)))
    # The investment's own snapshot is not the automatic redemption available in cash.
    pair(len(rows)-2, "BB RENDE FACIL", NUMBER)
    return len(pending)//3
