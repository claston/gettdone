"""A native six-column ledger. Reference, signed value and signed balance have separate owners."""
import re
from dataclasses import replace

from app.application.bank_identity import resolve_statement_issuer
from app.application.normalization.money import money_float
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.bb_cash_controls import signed_balance_role
from app.application.parsers.pdf.cash_section import counterparty_context, unposted_status, unsettled_heading
from app.application.parsers.pdf.document_period import unique_document_period
from app.application.parsers.pdf.followup_ocr import _source
from app.application.parsers.pdf.native_table_source import read_native_table_source
from app.application.parsers.pdf.positioned_statement import _bands, _text, _value
from app.application.parsers.pdf.statement_review import financial_mismatch
from app.application.parsers.pdf.verified_statements import DATE, VerifiedStatement, _row, day, fail

_ID = re.compile(r"(?:\d+|\d{1,3}(?:\.\d{3})+)(?:-[\dX])?")
_PAGE = re.compile(r"PAG(?:INA)?\.? *:? *\d+(?: *(?:/|DE) *\d+)?")
_CONTACT = re.compile(r"^(?:CENTRAL DE ATENDIMENTO BB|SERVICO DE ATENDIMENTO|OUVIDORIA|DEFICIENTES AUDITIVOS)\b")
_SCOPE = re.compile(r"^(?:AGENCIA|CONTA|C/C|BANCO|MOEDA|SALDO|EXTRATO|PERIODO|TOTAL|RESUMO|LANCAMENTOS)\b")
_CONFLICT = re.compile(r"\b(?:AGENCIA|C/C|CONTA|MOEDA|VALORES EM|USD|EUR|GBP)\b")
_PERIOD = re.compile(rf"PERIODO(?: DO EXTRATO)? *:? *(?:DE )?({DATE}) (?:A|ATE) ({DATE})")
_ORIGIN = re.compile(r"(?:AG\.?|AGENCIA|DEP\.?|DEPENDENCIA)(?: ORIGEM)?")
_ISSUER_LINE = re.compile(r"(?:BANCO DO BRASIL(?: EXTRATO DE CONTA CORRENTE)?|EXTRATO DE CONTA CORRENTE BANCO DO BRASIL)")


def _left(cell):
    return cell.bbox["left"]


def _right(cell):
    return _left(cell) + cell.bbox["width"]


def _heading(page, band):
    if len(band) not in (5, 6) or upper(band[0].text) not in ("DATA", "DATA MOV.", "DATA MOVIMENTO"):
        return None
    if len(band) == 5 and upper(band[1].text).endswith(" HISTORICO"):
        # A wide origin label may touch the next heading. The underlying
        # words still carry their own positions in the native extraction.
        words = [w for w in page.words if w.id in band[1].word_ids]
        if len(words) != 2:
            return None
        band = [band[0], *words, *band[2:]]
    titles = [upper(c.text).removesuffix(" (R$)") for c in band[2:]]
    return band if titles == ["HISTORICO", "DOCUMENTO", "VALOR", "SALDO"] else None


def _identity(headers, previous, periods):
    identity = previous
    issuer = resolve_statement_issuer("\n".join(_text(band) for band in headers))
    if issuer and issuer.bank_name != "Banco do Brasil":
        fail()
    for i, cells in enumerate(headers):
        label = upper(_text(cells))
        if match := _PERIOD.fullmatch(label):
            periods.add(match.groups())
        elif label == "AGENCIA CONTA":
            if counterparty_context(" ".join(_text(band) for band in headers[:i])):
                fail("Não foi possível confirmar a conta do extrato. Confira se a agência e a conta são do titular.")
            if len(cells) != 2 or i+1 == len(headers) or len(headers[i+1]) != 2:
                fail()
            values = headers[i+1]
            if any(not _ID.fullmatch(upper(v.text)) or not _left(v) < _right(h) or _right(v) <= _left(h)
                   for h, v in zip(cells, values, strict=True)):
                fail()
            pair = tuple(v.text for v in values)
            if identity and identity != pair:
                fail()
            identity = pair
        elif (label != "EXTRATO DE CONTA CORRENTE" and not _ISSUER_LINE.fullmatch(label)
              and (_SCOPE.match(label) or unsettled_heading(label) or re.search(rf"{DATE}|\d,\d", label)
                   or _CONFLICT.search(label))):
            fail()
    return identity


def _footer(label):
    if _CONFLICT.search(label) or re.search(r"\d,\d|(?:^| )(?:SALDO|PIX|TED)\b", label):
        return False
    if _PAGE.fullmatch(label):
        return True
    if label.startswith("IMPRESSO "):
        return bool(re.fullmatch(r"IMPRESSO (?:EM )?\d{2}[./-]\d{2}[./-]\d{2,4} (?:AS |-|– )?\d\d:\d\d(?::\d\d)?", label))
    if re.search(DATE, label):
        return False
    return bool(_CONTACT.match(label) or re.match(r"^(?:MOD\.|(?:WWW\.)?BB\.COM\.BR\b)", label)
                and "CENTRAL DE ATENDIMENTO BB" in label)


def _aligned(cell, header):
    return _left(cell) < _right(header) and _right(cell) > _left(header)


def _signed(cell):
    value = _value(cell.text, True)
    money_float(value)
    return value


def _fields(cells, headings):
    if len(cells) not in (5, 6):
        fail()
    date, *origin, memo, ref, amount, position = cells
    # Numeric fields are right-justified. Their leading edge moves with
    # precision and grouped digits. Bound the right edge by the two headings.
    amount_right = (_right(headings[4]) + _left(headings[5])) / 2
    ref_right = (_right(headings[3]) + _left(headings[4])) / 2
    if not (_aligned(date, headings[0]) and _aligned(memo, headings[2])
            and _right(memo) < _left(ref) and _left(ref) > _left(headings[2])
            and _left(headings[3]) < _right(ref) < ref_right < _right(amount) < amount_right
            and _left(amount) > _right(ref)
            and _left(amount) < _right(headings[4]) and _right(amount) < _left(position)
            and _left(position) > _right(headings[4]) and _right(position) > amount_right):
        fail()
    if origin and not (_aligned(origin[0], headings[1]) and _ID.fullmatch(upper(origin[0].text))):
        fail()
    if not re.fullmatch(r"\d+(?:\.\d{3})*", ref.text):
        fail()
    return memo, ref, amount, position


def parse_bb_positioned_cash(raw, pages):
    compact = upper("\n".join(pages)).replace(" ", "")
    if (not all(k in compact for k in ("EXTRATO", "CONTA", "CORRENTE", "HISTORICO", "DOCUMENTO", "ORIGEM"))
            or not any(k in compact for k in ("BANCODOBRASIL", "CENTRALDEATENDIMENTOBB"))):
        return None
    source = read_native_table_source(raw)
    rows = []
    periods = set()
    identity = opening = running = closing = opening_date = closing_date = last_date = None
    changes = checks = 0
    issuer = None
    for page in source.pages:
        bands = list(_bands(page))
        titles = [(i, title) for i, band in enumerate(bands) if (title := _heading(page, band))]
        if not titles and page.page_number == 1:
            return None
        if len(titles) != 1:
            fail()
        index, heading = titles[0]
        origin = upper(heading[1].text)
        if not _ORIGIN.fullmatch(origin):
            fail()
        first = index+1
        if not origin.endswith(" ORIGEM"):
            if (first == len(bands) or upper(_text(bands[first])) != "ORIGEM"
                    or not _aligned(bands[first][0], heading[1])):
                fail()
            first += 1
        identity = _identity(bands[:index], identity, periods)
        if any(_ISSUER_LINE.fullmatch(upper(_text(b))) for b in bands[:index]):
            issuer = "Banco do Brasil"
        footer = False
        for cells in bands[first:]:
            label = upper(_text(cells))
            if _footer(label):
                # Check contact lines before discarding them. In the cash grid
                # the history and its attached detail own the status together.
                if unposted_status(label) or re.search(r"\b(?:LANCAMENTOS FUTUROS|AGENDAMENTOS)\b", label):
                    fail()
                if re.search(r"\b(?:WWW\.)?BB\.COM\.BR\s*[-–—]?\s*CENTRAL DE ATENDIMENTO BB\b", label):
                    issuer = "bb.com.br - Central de Atendimento BB"
                footer = True
                continue
            if footer or closing is not None:
                fail()
            anchor = cells[0]
            if not re.fullmatch(DATE, anchor.text):
                if (not rows or len(cells) != 1 or not _aligned(anchor, heading[2])
                        or rows[-1].source_page != page.page_number or _SCOPE.match(label) or unsettled_heading(label)
                        or not any(c.isalpha() for c in label) or re.search(r"\d,\d", label)):
                    fail()
                previous = rows[-1]
                description = f"{previous.transaction.description} {anchor.text}"
                if unposted_status(description):
                    fail()
                evidence = _source(previous, page, cells)
                rows[-1] = replace(previous, transaction=replace(previous.transaction, description=description),
                    source_regions=(*previous.source_regions, *evidence.source_regions),
                    source_line_refs=(*previous.source_line_refs, *evidence.source_line_refs))
                continue
            date = day(anchor.text)
            if last_date and date < last_date:
                fail()
            last_date = date
            if len(cells) == 3:
                if not all(_aligned(cell, heading[i]) for i, cell in zip((0, 2, 5), cells, strict=True)):
                    fail()
                role = signed_balance_role(cells[1].text)
                balance = _signed(cells[2])
                if role == "SALDOANTERIOR" and opening is None and not rows:
                    opening = running = balance
                    opening_date = date
                    continue
                if role != "SALDO" or not rows:
                    fail()
                closing, closing_date = balance, date
            else:
                memo, reference, amount, position = _fields(cells, heading)
                if (running is None or _SCOPE.match(upper(memo.text)) or unposted_status(memo.text)
                        or not any(c.isalpha() for c in memo.text) or re.search(r"\d,\d", memo.text)):
                    fail()
                value, balance = _signed(amount), _signed(position)
                row = _row(page.page_number, anchor.line_index, date, memo.text, value, balance, reference.text)
                rows.append(_source(row, page, cells))
                running += value
            checks += 1
            if balance != running:
                financial_mismatch()
                changes += 1
            running = balance
    if not issuer or not rows or closing is None:
        fail()
    start, end = unique_document_period(periods)
    mismatch = bool(start and (opening_date > start or closing_date != end or rows[0].transaction.date < start))
    if mismatch:
        financial_mismatch()
    header = f"Agência: {identity[0]} Conta: {identity[1]}" if identity else ""
    if periods:
        first, last = next(iter(periods))
        header += f"\nPeríodo: {first} a {last}"
    visual = ("Extrato de Conta Corrente\n" + header + "\n" + issuer, *("" for _ in source.pages[1:]))
    return VerifiedStatement(rows, "bb_statement_ptbr", opening, closing, balances_are_printed=True,
                             closing_date=closing_date, printed_balance_checks=checks, visual_text=visual[0],
                             visual_pages=visual, document_period=(start, end) if start else None,
                             printed_interval_discrepancies=changes, balance_period_mismatch=mismatch,
                             validation_failed=bool(changes or mismatch)), source
