"""Single-date ledgers with an optional document cell and a position on every posting."""
import re
from dataclasses import replace
from datetime import date

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.bradesco_monthly import _HEADER as _SPLIT_HEADER
from app.application.parsers.pdf.bradesco_monthly import _UNSETTLED
from app.application.parsers.pdf.bradesco_monthly import SIGNED_GRID as _HEADER
from app.application.parsers.pdf.cash_section import explicit_completion, unsettled_heading, unsettled_posting
from app.application.parsers.pdf.native_table_source import read_native_table_source
from app.application.parsers.pdf.statement_review import document_period_unavailable, financial_mismatch
from app.application.parsers.pdf.statement_year import _period, posting_date
from app.application.parsers.pdf.sweep_native_statements import signed_cell, signed_ledger_fields
from app.application.parsers.pdf.verified_statements import DATE, NUMBER, VerifiedStatement, _row, day, fail, money
from app.application.sweep_statement_detection import SICREDI, identify_sweep_statement, sicredi_columns

_PAGE = re.compile(r"(?:PAG(?:INA)?\.?|FOLHA)\s*:?\s*\d+\s*(?:/|DE)\s*\d+")
_PHONE = r"(?:\(\d{2}\) )?\d{4}[ -]?(?:\d{3}[ -]?)?\d{4}"
_AREA = r"(?:DEMAIS LOCALIDADES|CAPITAIS(?: E REGIOES METROPOLITANAS)?)"
_CONTACT = re.compile(
    rf"(SICREDI ?FONE|SAC|OUVIDORIA) *:?(?: *{_PHONE}(?: (?:OU|/) (?:{_AREA} )?{_PHONE})?"
    rf"(?: RAMAL \d+| \(ATENDIMENTO\)| - {_AREA})?)?"
)
_CONTROL = re.compile(r"S\s*A\s*L\s*D\s*O(?: FINAL)?")
_PERIOD = re.compile(rf"\bPERIODO\s*:?\s*(?:DE\s+)?({DATE})\s+(?:A|ATE)\s+({DATE})\b")
_CD = re.compile(rf"({NUMBER})\s*([CD])")
_POSTED = r"\d{2}/\d{2}(?:/\d{4})?"
_PAIR = re.compile(rf"^({_POSTED})\s+(.+?)\s+(\d+(?:\.\d+)+)\s+({NUMBER}\s*[CD])\s+({NUMBER}\s*[CD])$")
_POSITION = re.compile(rf"^({DATE})\s+(.+?)\s+({NUMBER}\s*[CD])$")
_SCOPE = re.compile(r"^(?:CONTA|AGENCIA|COOPERATIVA|BANCO|MOEDA|VALORES EM|PERIODO|COMPETENCIA|"
                    r"EXTRATO|LANCAMENTOS|TOTAL|SALDO|FOLHA|SAC|OUVIDORIA|CENTRAL DE ATENDIMENTO)\b")
_FUTURE = re.compile(r"(?:LANCAMENTOS FUTUROS|AGENDAMENTOS)(?:\s*\(PROXIMOS \d+ DIAS\))?:?")


def _bands(page):
    # The native source already split baselines into fragments. Reunite
    # neighbouring fragments only within a fraction of their own line height.
    band = []
    for cell in page.lines:
        if band and abs(cell.bbox["top"] - band[0].bbox["top"]) > min(
                cell.bbox["height"], band[0].bbox["height"]) / 3:
            yield band
            band = []
        band.append(cell)
    if band:
        yield band


def _text(cells):
    return " ".join(c.text for c in cells)


def _contact_footer(lines):
    """Only a trailing, issuer-anchored block can own standalone phone numbers."""
    start = len(lines)
    for index in reversed(range(len(lines))):
        label = upper(_text(lines[index]))
        if _PAGE.fullmatch(label):
            continue
        contact = _CONTACT.fullmatch(label)
        if not contact or (not contact[1].startswith("SICREDI") and not re.search(r"\d", label)):
            break
        if contact[1].startswith("SICREDI"):
            start = index
    return start


def _anchors(band):
    if len(band) != 5 or not _HEADER.fullmatch(upper(_text(band))):
        return None
    return [(c.bbox["left"], c.bbox["left"] + c.bbox["width"]) for c in band]


def _fields(band, columns):
    fields = [""] * len(columns)
    for cell in band:
        left = cell.bbox["left"]
        right = left + cell.bbox["width"]
        # Either edge can be aligned, e.g. a right-justified balance.
        matches = [i for i, (start, end) in enumerate(columns) if left < end and right > start]
        if len(matches) != 1 or fields[matches[0]]:
            fail()
        fields[matches[0]] = cell.text
    return fields


def _sequential_fields(raw, cooperative, future):
    if cooperative:
        # No boundary witnesses the optional reference in a flat signed
        # row. Keep the complete printed narrative, including any suffix.
        if fields := signed_ledger_fields(raw):
            return fields[0], fields[1], "", fields[2], fields[3]
        if match := re.fullmatch(r"SALDO ANTERIOR (.+)", upper(raw)):
            return "", "SALDO ANTERIOR", "", "", match[1]
        if future and (match := re.fullmatch(rf"({DATE}) (.+?) ([+-]?{NUMBER})(?: [^\d]+)?", raw)):
            if re.search(NUMBER, match[2]):
                fail()
            return match[1], match[2], "", match[3], ""
        fail()
    # A single text object has no usable gutters. Only accept the complete
    # C/D grammar: a grouped document and *two* independently signed amounts.
    if match := _PAIR.fullmatch(raw):
        if re.search(r"\d,\d", match[2]):
            fail()
        return match.groups()
    if match := _POSITION.fullmatch(raw):
        return match[1], match[2], "", "", match[3]
    if not re.fullmatch(r"\d{2}/\d{2}\s+.+", raw) or re.search(r"\d,\d", raw):
        fail()
    return "", raw, "", "", ""


def _value(raw, cd):
    if cd:
        match = _CD.fullmatch(raw)
        if not match:
            fail()
        return money(match[1]) * (-1 if match[2] == "D" else 1)
    return money(signed_cell(raw))


def _bounds(headers):
    periods = set()
    for line in headers:
        if matches := _PERIOD.findall(line):
            periods.update((date.fromisoformat(day(a)), date.fromisoformat(day(b))) for a, b in matches)
        elif period := _period(line):
            periods.add(period)
        elif re.match(r"^(?:PERIODO|COMPETENCIA)\b", line) and not re.fullmatch(
                r"PERIODO(?: DO EXTRATO)?\s*:?", line):
            fail()
    if not periods:
        document_period_unavailable()
        return None
    if len(periods) != 1:
        fail()
    start, end = periods.pop()
    if start > end:
        fail()
    return start, end


def _continuation(rows, page, line, memo):
    if (not rows or not any(c.isalpha() for c in memo) or re.search(r"\d,\d", memo)
            or _SCOPE.match(upper(memo)) or unsettled_heading(memo)
            or rows[-1].source_page != page and not re.match(r"^\d{2}/\d{2}\s+", memo)):
        fail()
    last = rows[-1]
    description = f"{last.transaction.description} {memo}"
    if unsettled_posting(description):
        fail()
    rows[-1] = replace(last, transaction=replace(last.transaction, description=description),
                       source_line_refs=(*last.source_line_refs, (page, line)))


def parse_positioned_statement(raw, pages):
    """Bind a single-date table before interpreting any leading date as a posting."""
    from app.application.bank_identity import resolve_statement_issuer

    title = upper(pages[0])
    if not all(word in title for word in ("DOC", "VALOR", "SALDO")):
        return None
    text = "\n".join(pages)
    cooperative = identify_sweep_statement(text) == SICREDI
    issuer = resolve_statement_issuer(pages[0])
    if issuer and issuer.source == "header" and issuer.bank_name == "Sicredi":
        cooperative = cooperative or sicredi_columns(upper(text).replace(" ", ""))
    if not cooperative and not re.search(rf"{NUMBER}\s*[CD]\s+{NUMBER}\s*[CD]\b", text):
        return None
    if not cooperative and not (issuer and issuer.bank_name == "Banco do Brasil" and issuer.source == "header"):
        return None
    source = read_native_table_source(raw)
    bands = [list(_bands(p)) for p in source.pages]
    title_index = next((i for i, band in enumerate(bands[0]) if _HEADER.fullmatch(upper(_text(band)))), None)
    if title_index is None:
        return None
    # Spacing inside one PDF text object can mimic a five-cell header.
    # A date, opening label and amount in one fragment prove a flat ledger.
    flat_opening = any(len(b) == 1 and re.fullmatch(rf"{DATE} SALDO ANTERIOR {NUMBER}\s*[CD]", upper(_text(b)))
                       for b in bands[0][title_index+1:])
    positioned = not flat_opening and bool(_anchors(bands[0][title_index]))
    if not positioned and not cooperative and not any(_PAIR.fullmatch(s.strip()) for s in text.splitlines()):
        return None
    headers = [upper(_text(b)) for b in bands[0][:title_index]]
    if cooperative and issuer and issuer.bank_name != "Sicredi":
        fail()
    if any(unsettled_heading(h) or re.search(rf"\b{NUMBER}\b", h)
           or re.search(r"\b(?:MOEDA|VALORES EM)\b.*\b(?:USD|EUR)\b", h) for h in headers):
        fail()
    period = _bounds(headers)
    columns = None
    opening = running = closing = closing_date = opening_date = None
    rows = []
    future = appendix = False
    checks = excluded = 0
    for page, lines in enumerate(bands, 1):
        footer = _contact_footer(lines) if cooperative else len(lines)
        for line, band in enumerate(lines, 1):
            if (page == 1 and line <= title_index) or line > footer:
                continue
            label = upper(_text(band))
            if future and _SPLIT_HEADER.match(label):
                continue
            if _HEADER.fullmatch(label):
                columns = None if flat_opening else _anchors(band)
                if positioned != bool(columns):
                    fail()
                continue
            if _PAGE.fullmatch(label) or (page > 1 and label in headers):
                continue
            if closing is not None and label == "INFORMACOES ADICIONAIS":
                appendix = True
                continue
            if appendix and not re.search(r"\d,\d", label) and not _SCOPE.match(label):
                continue
            if _FUTURE.fullmatch(label):
                future = True
                continue
            fields = _fields(band, columns) if positioned else _sequential_fields(_text(band), cooperative, future)
            token, memo, reference, value, position = fields
            if future:
                # A second position or an unknown section might restart cash.
                if not re.fullmatch(DATE, token) or not memo or not value or position or explicit_completion(memo):
                    fail()
                day(token)
                _value(value, not cooperative)
                excluded += 1
                continue
            if not value and not reference and position:
                control = _value(position, not cooperative)
                if upper(memo) == "SALDO ANTERIOR" and opening is None:
                    opening = running = control
                    opening_date = day(token) if token else None
                elif _CONTROL.fullmatch(upper(memo)) and rows and closing is None:
                    closing = control
                    closing_date = day(token) if token else None
                    if closing_date and (closing_date < rows[-1].transaction.date
                                         or period and closing_date > period[1].isoformat()):
                        fail()
                    if running != closing:
                        financial_mismatch()
                    checks += 1
                else:
                    fail()
                continue
            if opening is None or closing is not None or not memo:
                fail()
            if not any((token, reference, value, position)):
                _continuation(rows, page, line, memo)
                continue
            if not re.fullmatch(_POSTED, token) or not value or not position:
                fail()
            if (reference and not any(c.isalnum() for c in reference) or unsettled_posting(memo)
                    or re.search(r"\d,\d", memo + " " + reference) or _UNSETTLED.search(upper(memo))
                    or re.match(r"^SALDO (?:ANTERIOR|DO DIA|INICIAL)\b", upper(memo))
                    or _CONTROL.fullmatch(upper(memo))):
                fail()
            posted = posting_date(token, period)
            if (opening_date and posted < opening_date) or (rows and posted < rows[-1].transaction.date):
                fail()
            delta, balance = _value(value, not cooperative), _value(position, not cooperative)
            if running + delta != balance:
                financial_mismatch()
            running = balance
            rows.append(_row(page, line, posted, memo, delta, balance, reference or None))
            checks += 1
    if not rows:
        fail()
    terminal = closing is None
    statement = VerifiedStatement(
        rows, SICREDI if cooperative else "bb_statement_ptbr", opening, running if terminal else closing,
        printed_balance_checks=checks, scheduled_entries_excluded=excluded, balances_are_printed=True,
        closing_date=rows[-1].transaction.date if terminal else closing_date, closing_from_posting=terminal,
        document_period=tuple(d.isoformat() for d in period) if period else None,
        posting_currency="BRL" if "R$" in _text(bands[0][title_index]) else None,
    )
    return statement, tuple("\n".join(_text(band) for band in lines) for lines in bands)
