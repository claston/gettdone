"""Native posting grids with separate history, detail, amount and position objects."""
import re
from collections import defaultdict
from dataclasses import replace
from decimal import Decimal

from app.application.bank_identity import resolve_statement_issuer
from app.application.normalization.amount import parse_amount
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.cash_section import unsettled_heading, unsettled_posting
from app.application.parsers.pdf.document_period import unique_document_period
from app.application.parsers.pdf.followup_ocr import _source
from app.application.parsers.pdf.native_table_source import read_native_table_source
from app.application.parsers.pdf.positioned_statement import _bands
from app.application.parsers.pdf.statement_review import financial_mismatch
from app.application.parsers.pdf.verified_statements import DATE, VerifiedStatement, _row, day, fail

_UNIT = r"(?: ?(?:R\$|BRL|\((?:R\$|BRL)\)))?"
_HEADER = re.compile(r"DATA ?(?:DO )?LANC(?:AMENTO|\.) HISTORICO (?:DESCRICAO(?: ?/ ?DETALHE)?|DETALHE) "
                     rf"VALOR(?P<unit>{_UNIT}) SALDO{_UNIT}")
# Recognition survives lost spaces and unsupported unit labels. It gives
# no permission to extract a value without the word and object checks.
_GRID = re.compile(r"DATA(?:DO)?LANC(?:AMENTO|\.)HISTORICO(?:DESCRICAO(?:/DETALHE)?|DETALHE)VALOR.*SALDO.*")
_PERIOD = re.compile(rf"PERIODO:?\s+(?:DE )?({DATE})\s*(?:A|ATE|[-–])\s*({DATE})")
_ACCOUNT = re.compile(r"CONTA:?\s+\d+(?:\.\d+)*(?:-[\dX]{1,2})?")
_BRANCH = re.compile(r"AGENCIA:?\s+\d+(?:-[\dX])?")
_ISSUED = re.compile(rf"EMISSAO:?\s+{DATE}(?: \d{{2}}:\d{{2}}(?::\d{{2}})?)?")
_FOOTER = re.compile(r"(?:PAG(?:INA)?\.?|FOLHA)\s*:?\s*\d+\s*(?:/|DE)\s*\d+|CONSULTE A CENTRAL DE ATENDIMENTO")
_TITLE = re.compile(r"EXTRATO (?:D[AE] )?CONTA[ -]CORRENTE")
_VALUE = re.compile(r"(?:(?:[+-]\s*)?(?:R\$\s*)?|R\$\s*[+-]\s*)"
                    r"(?:\d+(?:,\d{1,2}0*)?|\d{1,3}(?:\.\d{3})+,\d{1,2}0*)")
_NON_POSTING = re.compile(r"^(?:SALDO|TOTAL|SUBTOTAL|RESUMO|LIMITE)\b|\b(?:PENDENTES?|AGENDAD[OA]S?)\b")


def _left(c):
    return c.bbox["left"]


def _right(c):
    return _left(c) + c.bbox["width"]


def _monetary_fields(cells, mid):
    # Join contiguous glyphs *before* assigning roles. A single amount
    # drawn across the divider is not evidence for a second figure.
    groups = [[cells[0]]]
    for a, b in zip(cells, cells[1:]):
        gap = _left(b) - _right(a)
        width = b.bbox["width"] / len(b.text)
        if -width / 4 <= gap <= width * (.8 if a.text.endswith("$") else .25):
            groups[-1].append(b)
        elif gap >= width and _left(b) > mid and len(groups) == 1:
            groups.append([b])
        else:
            fail()
    if len(groups) == 1 and _right(cells[-1]) > mid:
        fail()
    return groups[0], groups[1] if len(groups) == 2 else []


def _amount(cells):
    value = "".join(c.text for c in cells).replace("−", "-")
    if not _VALUE.fullmatch(value):
        fail("Não foi possível confirmar o valor e o saldo de uma linha. Confira as duas colunas no extrato.")
    return parse_amount(value)


def _columns(cells, words):
    # A label can span multiple drawing operations. Only the word boxes
    # establish the column boundaries, never the flattened header string.
    labels = sorted((words[key] for cell in cells for key in cell.word_ids), key=_left)
    if not _HEADER.fullmatch(upper(" ".join(w.text for w in labels))):
        fail()
    if any(_right(a) > _left(b) for a, b in zip(labels, labels[1:])):
        fail()
    columns = [labels[0]]
    for key in (r"HISTORICO", r"DESCRICAO|DETALHE", r"VALOR", r"SALDO"):
        anchor = next((w for w in labels if re.match(key, upper(w.text))), None)
        if anchor is None:
            fail()
        columns.append(anchor)
    if any(_left(a) >= _left(b) for a, b in zip(columns, columns[1:])):
        fail()
    return columns


def _check_right_alignment(pairs):
    # Two fragments on the Saldo side do not prove a posting. A short,
    # right-aligned value must share BOTH end stops with unambiguous pairs
    # in the same grid. Never use the balance arithmetic to assign a role.
    for (mid, balance, tolerance), rows in pairs.items():
        if not any(left >= mid for left, _, _, _ in rows):
            continue
        anchors = [(end, last) for left, end, start, last in rows if left < mid and start >= balance]
        limits = [(max(edges) - tolerance, min(edges) + tolerance) for edges in zip(*anchors)]
        for left, end, start, last in rows:
            if left >= mid and (start < balance or len(anchors) < 2 or any(
                    not low <= edge <= high for edge, (low, high) in zip((end, last), limits, strict=True))):
                fail("Não foi possível identificar o valor do lançamento separado do saldo. Confira as colunas do extrato.")


def _posting(page, cells, columns, pairs):
    # A long description can overprint a short amount. It must still be a
    # separate object starting in its own column. Never split a flat string
    # at a digit, or recover a missing amount by subtracting positions.
    if len(cells) < 3 or any(not 0 <= _left(c) < _right(c) <= 1 for c in cells):
        fail()
    x = list(map(_left, columns))
    # Break at the left edge of the monetary band before deciding how many
    # optional narrative fields are present. In particular, a detached minus
    # near Valor must never be consumed by an empty Descrição column.
    when = cells[0]
    left_edge = (x[2] + x[3]) / 2
    mid = (x[3] + x[4]) / 2
    memo = [c for c in cells[1:] if _left(c) < left_edge]
    figures = cells[1 + len(memo):]
    if len(memo) not in (1, 2) or not figures:
        fail()
    amount, position = _monetary_fields(figures, mid)
    if (not re.fullmatch(DATE, when.text) or _left(when) >= x[1] or _right(when) > _left(memo[0])
            or _left(amount[0]) >= x[4] or _right(amount[-1]) > x[4]):
        fail()
    if (_left(memo[0]) < x[1] - columns[1].bbox["width"] / 8
            or len(memo) == 2 and (_right(memo[0]) > _left(memo[1]) or not _left(memo[0]) < x[2] <= _left(memo[1])
                                   or re.fullmatch(r"[+\-−\d.,R$ ]+", memo[1].text))):
        fail()
    posted = day(when.text)
    label = upper(memo[0].text)
    description = " ".join(c.text for c in memo)
    if (not any(c.isalpha() for c in label) or _NON_POSTING.search(label) or unsettled_posting(description)
            or any(unsettled_heading(c.text) for c in memo)):
        fail()
    value, balance = _amount(amount), _amount(position) if position else None
    if position:
        pairs[mid, x[4], columns[3].bbox["width"] / 8].append(
            (_left(amount[0]), _right(amount[-1]), _left(position[0]), _right(position[-1])))
    row = _row(page.page_number, when.line_index, posted, description, value, balance)
    if _right(memo[-1]) > _left(amount[0]):
        row = replace(row, warnings=[*row.warnings, "manual_review_recommended", "native_amount_overlap"])
    return _source(row, page, cells)


def _interval_errors(rows):
    running, errors = None, 0
    for row in rows:
        if running is not None:
            running += Decimal(str(row.transaction.amount))
        if row.running_balance is not None:
            observed = Decimal(str(row.running_balance))
            errors += running is not None and running != observed
            running = observed
    return errors


def _continuation(row, page, cell, columns, previous):
    label = upper(cell.text)
    description = f"{row.transaction.description} {cell.text}"
    if (row.source_page != page.page_number or not _aligned_detail(cell, columns)
            or cell.bbox["top"] - previous.bbox["top"] > 2 * max(cell.bbox["height"], previous.bbox["height"])
            or not any(c.isalpha() for c in label) or re.search(r"\d|[+$]", label)
            or re.match(r"(?:CONTA|AGENCIA|PERIODO|EXTRATO|MOEDA|EMISSAO|BANCO|SALDO|TOTAL)\b", label)
            or _NON_POSTING.search(label) or unsettled_heading(label) or unsettled_posting(description)):
        fail()
    extra = _source(row, page, [cell])
    transaction = replace(row.transaction, description=description)
    return replace(row, transaction=transaction, source_line_refs=(*row.source_line_refs, *extra.source_line_refs),
                   source_regions=[*row.source_regions, *extra.source_regions])


def _aligned_detail(cell, columns):
    return (_right(cell) <= _left(columns[3])
            and any(abs(_left(cell) - _left(c)) <= c.bbox["width"] / 8 for c in columns[1:3]))


def _header_fields(headers):
    fields = []
    for text in headers:
        for h in re.split(r" (?=AGENCIA\b|EMISSAO\b|CONTA:?\s+\d)", text):
            if (_TITLE.fullmatch(h) or _PERIOD.fullmatch(h) or _ISSUED.fullmatch(h)
                    or _ACCOUNT.fullmatch(h) or _BRANCH.fullmatch(h)
                    or h.startswith("SALDO ") and _VALUE.fullmatch(h.removeprefix("SALDO "))
                    or h.startswith("BANCO ") and not re.search(r"\d", h) and resolve_statement_issuer(h)):
                fields.append(h)
            else:
                fail()
    for role in (_ACCOUNT, _BRANCH):
        if len({h for h in fields if role.fullmatch(h)}) > 1:
            fail()
    return fields


def parse_native_posting_columns(raw, pages):
    title = upper(pages[0]).replace(" ", "")
    if (not all(key in title for key in ("EXTRATO", "DATA", "LANC", "HISTORICO", "VALOR", "SALDO"))
            or not ("DESCRICAO" in title or "DETALHE" in title)):
        return None
    source = read_native_table_source(raw, preserve_text_objects=True)
    rows, headers = [], []
    pairs = defaultdict(list)
    columns = currency = None
    for page in source.pages:
        words = {w.id: w for w in page.words}
        bands = list(_bands(page))
        for index, band in enumerate(bands):
            cells = sorted(band, key=_left)
            label = upper(" ".join(c.text for c in cells))
            if _GRID.fullmatch(label.replace(" ", "")):
                header = _HEADER.fullmatch(label)
                if not header:
                    fail("Não foi possível confirmar as colunas de valor e saldo. Confira os títulos e a moeda no extrato.")
                columns = _columns(cells, words)
                if header["unit"]:
                    currency = "BRL"
                continue
            if columns is None:
                if page.page_number != 1:
                    return None
                headers.append(label)
                continue
            if page.page_number > 1 and label in headers:
                continue
            if index == len(bands) - 1 and _FOOTER.fullmatch(label):
                continue
            if len(cells) == 1 and index and rows:
                rows[-1] = _continuation(rows[-1], page, cells[0], columns, bands[index-1][0])
                continue
            rows.append(_posting(page, cells, columns, pairs))
    if columns is None:
        return None
    _check_right_alignment(pairs)
    headers = _header_fields(headers)
    if not rows or not any(_TITLE.fullmatch(h) for h in headers):
        fail()
    start, end = unique_document_period(m.groups() for h in headers if (m := _PERIOD.fullmatch(h)))
    if start and any(not start <= row.transaction.date <= end for row in rows):
        fail()
    ascending = all(a.transaction.date <= b.transaction.date for a, b in zip(rows, rows[1:]))
    descending = all(a.transaction.date >= b.transaction.date for a, b in zip(rows, rows[1:]))
    if not ascending and not descending:
        fail()
    # An intraday chain can determine comparison order only. Never reorder
    # the postings or turn an undated header into a period balance.
    reverse = descending and not ascending
    differences = _interval_errors(rows[::-1] if reverse else rows)
    if ascending and descending and differences and not _interval_errors(rows[::-1]):
        reverse, differences = True, 0
    if differences:
        financial_mismatch()
    checks = max(0, sum(r.running_balance is not None for r in rows) - 1)
    # Later pages can start with another party's agency in a detail cell.
    # Only the fields parsed before the first grid establish account scope.
    visual = ("\n".join(headers), *("" for _ in source.pages[1:]))
    statement = VerifiedStatement(rows, "native_posting_columns_v1", None, None,
        printed_balance_checks=checks, balance_bounds_unavailable=True,
        document_period=(start, end) if start else None,
        reverse_position_checks=reverse, printed_interval_discrepancies=differences,
        validation_failed=bool(differences), visual_text=visual[0], visual_pages=visual, posting_currency=currency)
    return statement, source
