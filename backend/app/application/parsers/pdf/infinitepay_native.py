"""Native InfinitePay grids, including independently printed daily controls."""
import re
from dataclasses import replace
from decimal import Decimal

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.infinitepay_ocr import _DATE, _date, parse_infinitepay
from app.application.parsers.pdf.infinitepay_scope import STATUS_ERROR
from app.application.parsers.pdf.statement_completeness import validate_statement_completeness
from app.application.parsers.pdf.statement_review import financial_mismatch
from app.application.parsers.pdf.verified_statements import NUMBER, fail, money
from app.application.source_regions import evidence_regions
from app.application.statement_currency import CURRENCIES
from app.application.sweep_statement_detection import INFINITEPAY_DOMAIN

_SIGNED = re.compile(rf"([+-])\s*({NUMBER})")


def _control(page, anchor):
    cells = [line for line in page.lines if line.bbox["left"] > .8
             and abs(line.bbox["top"] - anchor.bbox["top"]) < .008
             and _SIGNED.fullmatch(line.text.strip())]
    if len(cells) != 1:
        fail("Não foi possível conferir um saldo ou total InfinitePay impresso.")
    match = _SIGNED.fullmatch(cells[0].text.strip())
    return cells[0], money(match[2]) * (-1 if match[1] == "-" else 1)


def parse_infinitepay_native(source):
    summary, controls, pages = {}, {}, []
    balance_evidence = {}
    current_date = None
    labels = {"SALDO INICIAL": "opening", "TOTAL DE ENTRADAS": "credit", "TOTAL DE SAIDAS": "debit",
              "SALDO FINAL DO PERIODO": "closing"}
    for page in source.pages:
        removed = set()
        for line in page.lines:
            label = upper(line.text)
            if _DATE.fullmatch(label) and line.bbox["left"] < .12:
                current_date = _date(line.text)
            if label in labels and .3 < line.bbox["left"] < .8:
                cell, value = _control(page, line)
                key = labels[label]
                if key in summary:
                    fail("O extrato InfinitePay contém mais de um resumo de período.")
                summary[key] = value
                removed.add(cell.id)
            elif label == "SALDO DO DIA":
                if current_date is None:
                    fail()
                cell, value = _control(page, line)
                if current_date in controls:
                    fail()
                controls[current_date] = value
                balance_evidence[current_date] = (page, (line, cell))
                removed.add(cell.id)
        pages.append(replace(page, lines=[line for line in page.lines if line.id not in removed]))
    partial = validate_statement_completeness(["\n".join(line.text for line in page.lines) for page in source.pages])
    if not summary and partial:
        return _partial_statement(source, pages, controls, balance_evidence)
    if not summary and not controls:
        return _without_controls(source)
    if set(summary) != {"opening", "credit", "debit", "closing"}:
        fail("Falta o resumo financeiro completo do extrato InfinitePay.")
    statement = parse_infinitepay(replace(source, pages=pages))
    rows = statement.rows
    posted = {row.transaction.date for row in rows}
    if not posted <= controls.keys() or controls.keys() - posted - set(statement.unsettled_dates):
        fail("Falta um saldo diário no extrato InfinitePay.")
    incoming = sum((Decimal(str(row.transaction.amount)) for row in rows if row.transaction.amount > 0), Decimal(0))
    outgoing = sum((Decimal(str(row.transaction.amount)) for row in rows if row.transaction.amount < 0), Decimal(0))
    if (incoming != summary["credit"] or outgoing != summary["debit"]
            or summary["opening"] + incoming + outgoing != summary["closing"]):
        _mismatch(statement)
    running = summary["opening"]
    previous = summary["opening"]
    for date, printed in sorted(controls.items()):
        if date not in posted and printed != previous:
            fail(STATUS_ERROR)
        previous = printed
    for index, row in enumerate(rows):
        running += Decimal(str(row.transaction.amount))
        if index + 1 == len(rows) or rows[index + 1].transaction.date != row.transaction.date:
            printed = controls[row.transaction.date]
            if running != printed:
                _mismatch(statement)
            rows[index] = _with_balance(row, printed, balance_evidence[row.transaction.date])
    return replace(statement, rows=rows, opening=summary["opening"], closing=summary["closing"],
                   printed_balance_checks=len(controls) + 1, candidate_rows=len(rows))


def _mismatch(statement):
    if statement.unsettled_dates:
        fail(STATUS_ERROR)
    financial_mismatch()


_COLUMNS = ("DATA", "HORA", "TIPO DE TRANSACAO", "NOME", "DETALHE", "VALOR (R$)")
_CONTROL = re.compile(r"\b(?:SALDO|RESUMO|SUBTOTAL|TOTAL|ENTRADAS|SAIDAS)\b")
_OTHER_REPORT = re.compile(r"\b(?:VENDAS?|AGENDA\w*|RECEBIVEIS|A RECEBER|PREVIST[AO]S?|PENDENTE|CANCELAD[AO])\b")
_MONEY_TEXT = re.compile(rf"(?<!\d){NUMBER}(?!\d)")
_ACCOUNT_LABEL = re.compile(r"\b(?:AGENCIA|CONTA|AG|CC|C/C|CPF|CNPJ)\b")
_PAGE_NUMBER = re.compile(r"PAGINA\s+\d+(?:\s*(?:DE|/)\s*\d+)?")


def _check_posting(row, lines, columns):
    """A signed sale or a future settlement alone is not a cash posting."""
    cells = [lines[index] for _, index in row.source_line_refs]
    types = [upper(cell.text) for cell in cells if abs(cell.bbox["left"] - columns["TIPO DE TRANSACAO"]) < .04]
    details = " ".join(upper(cell.text) for cell in cells
                       if columns["DETALHE"] - .04 <= cell.bbox["left"] < columns["VALOR (R$)"] - .05)
    if len(types) != 1 or not row.transaction.amount:
        fail()
    kind = types[0]
    credit = row.transaction.amount > 0
    if kind == "PIX" and details in ("TRANSFERENCIA", "DEVOLVIDO", "RECEBIDO" if credit else "ENVIADO"):
        return
    if credit and kind == "DEPOSITO DE VENDAS" and details == "DEPOSITO INFINITEPAY":
        return
    if not credit and kind == "TARIFA" and details == "DEBITADA":
        return
    fail("Não foi possível confirmar se todas as operações movimentaram a conta InfinitePay. Confira o extrato da conta.")


def _grid_headers(lines, labels, rows, *, dated_groups):
    """Each repeated heading must cover postings under the same column roles."""
    cells = [lines[i] for i, text in labels.items() if text in _COLUMNS]
    cells.sort(key=lambda cell: cell.bbox["top"])
    if not cells or len(cells) % len(_COLUMNS):
        fail()
    columns = {}
    tops = []
    for start in range(0, len(cells), len(_COLUMNS)):
        group = sorted(cells[start:start + len(_COLUMNS)], key=lambda cell: cell.bbox["left"])
        if tuple(labels[cell.line_index] for cell in group) != _COLUMNS:
            fail()
        top = group[1].bbox["top"]
        for key, cell in zip(_COLUMNS, group, strict=True):
            left = cell.bbox["left"]
            if abs(cell.bbox["top"] - top) > .008 or abs(columns.setdefault(key, left) - left) > .02:
                fail()
        tops.append(top)
    index = 0
    for top, stop in zip(tops, [*tops[1:], 1], strict=True):
        if index == len(rows) or not top < lines[rows[index].source_line].bbox["top"] < stop:
            fail()
        # In reports grouped by date, a new table must not inherit the
        # previous group's day if its own date was lost in extraction.
        if dated_groups and not any(
            _DATE.fullmatch(labels[i]) and top < lines[i].bbox["top"] < stop
            for _, i in rows[index].source_line_refs
        ):
            fail("Falta a data de um grupo de lançamentos InfinitePay. Confira a data no extrato.")
        while index < len(rows) and lines[rows[index].source_line].bbox["top"] < stop:
            index += 1
    return columns, tops[0]


def _check_preamble(texts):
    """Compare printed identities only. Never use a header date as a posting date."""
    for text in texts:
        if (_CONTROL.search(text) or _OTHER_REPORT.search(text) or _MONEY_TEXT.search(text)
                or _DATE.fullmatch(text) or text in _COLUMNS or re.fullmatch(r"\d{2}:\d{2}", text)):
            fail()
        if (text in CURRENCIES and text != "BRL"
                or re.search(r"\b(?:MOEDA|DIVISA)\b", text) and not re.search(r"\bBRL\b", text)):
            fail()
    # A label and its value may be separate PDF text objects. Compare the
    # complete printed line(s), without assigning any value to the analysis.
    if any(_ACCOUNT_LABEL.search(text) for text in texts):
        return tuple(text for text in texts if _ACCOUNT_LABEL.search(text)
                     or re.fullmatch(r"[\w./*-]*\d[\w./*-]*", text))
    return ()


def _without_controls(source):
    """Require coverage of the native grid before waiving the summary."""
    statement = parse_infinitepay(source, verify_cash_grid=True)
    by_page = {}
    for row in statement.rows:
        by_page.setdefault(row.source_page, []).append(row)
    dated_groups = any(sum(upper(line.text) == "HORA" for line in page.lines) > 1 for page in source.pages)
    identities = set()
    movement_report = False
    period = None
    for page in source.pages:
        rows = by_page.get(page.page_number)
        if not rows:
            fail()
        lines = {line.line_index: line for line in page.lines}
        labels = {index: upper(line.text) for index, line in lines.items()}
        columns, top = _grid_headers(lines, labels, rows, dated_groups=dated_groups)
        used = set()
        for row in rows:
            _check_posting(row, lines, columns)
            used.update(index for _, index in row.source_line_refs)
        preamble = []
        for index, text in labels.items():
            box = lines[index].bbox
            if box["top"] < top - .008:
                if index in used:
                    fail()
                preamble.append(text)
            elif index in used:
                # A control or an extra amount can hide in a wrapped history.
                if (columns["HORA"] + .045 < box["left"] < columns["VALOR (R$)"] - .05
                        and (_CONTROL.search(text) or _MONEY_TEXT.search(text)
                             or _OTHER_REPORT.search(text) and text != "DEPOSITO DE VENDAS")):
                    fail()
            elif text in _COLUMNS:
                continue
            elif _PAGE_NUMBER.fullmatch(text) or ("CENTRAL DE AJUDA" in text and INFINITEPAY_DOMAIN.search(text)
                                                  and not _MONEY_TEXT.search(text)):
                continue
            else:
                fail("Há informações na tabela InfinitePay que não puderam ser associadas aos lançamentos. Confira o extrato.")
        if identity := _check_preamble(preamble):
            identities.add(identity)
        for text in preamble:
            movement_report |= "MOVIMENTACOES" in text
            # The grid reader already checked uniqueness, order and inclusion.
            # Only a printed range in the header can supply export bounds.
            dates = re.split(r"\s*[-–]\s*", text.removeprefix("PERIODO SELECIONADO:").strip())
            if len(dates) == 2 and all(_DATE.fullmatch(value) for value in dates):
                period = (_date(dates[0]), _date(dates[1]))
    if not movement_report:
        fail()
    if len(identities) > 1:
        fail("Não foi possível confirmar que as páginas do extrato InfinitePay pertencem à mesma conta.")
    return replace(statement, balance_bounds_unavailable=True, document_period=period)


def _with_balance(row, printed, evidence):
    page, cells = evidence
    return replace(row, running_balance=float(printed),
        source_regions=[*row.source_regions, *evidence_regions(page.page_number, cells, words=page.words)],
        source_line_refs=tuple(dict.fromkeys([*row.source_line_refs, *((page.page_number, cell.line_index) for cell in cells)])))


def _partial_statement(source, pages, controls, balance_evidence):
    """Use printed checkpoints without inventing the fragment's opening/closing."""
    statement = parse_infinitepay(replace(source, pages=pages))
    rows = statement.rows
    dates = {row.transaction.date for row in rows}
    if not set(controls) <= dates:
        fail("Há um saldo InfinitePay sem movimentos associados.")
    running = None
    checks = 0
    for index, row in enumerate(rows):
        if running is not None:
            running += Decimal(str(row.transaction.amount))
        if index + 1 == len(rows) or rows[index + 1].transaction.date != row.transaction.date:
            printed = controls.get(row.transaction.date)
            if printed is None:
                # Only the last, truncated day may lack its closing control.
                if index + 1 != len(rows):
                    fail("Falta um saldo diário intermediário no trecho InfinitePay.")
                continue
            if running is not None:
                checks += 1
                if running != printed:
                    _mismatch(statement)
            running = printed
            rows[index] = _with_balance(row, printed, balance_evidence[row.transaction.date])
    return replace(statement, rows=rows, partial=True, candidate_rows=len(rows), printed_balance_checks=checks,
                   balance_bounds_unavailable=True)
