"""Dated cash grids: preserve signed amounts and separate daily balance controls."""
import re
from dataclasses import replace

from app.application.normalization.ocr_numeric_separators import normalize_ocr_numeric_separators
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.cash_section import scheduled_title
from app.application.parsers.pdf.followup_ocr import _source
from app.application.parsers.pdf.layout_specific.business_columns import business_section
from app.application.parsers.pdf.native_table_source import split_leading_date_words, split_native_columns
from app.application.parsers.pdf.row_geometry import nearest_row
from app.application.parsers.pdf.statement_completeness import validate_statement_completeness
from app.application.parsers.pdf.statement_review import financial_mismatch
from app.application.parsers.pdf.verified_statements import (
    DATE,
    NUMBER,
    VerifiedStatement,
    _row,
    day,
    fail,
    money,
    optional_control_day,
)


def consolidated_cash_kind(text):
    normalized = upper(text)
    if all(token in normalized for token in ("EXTRATO CONSOLIDADO DE CONTA CORRENTE", "IDENTIFICACAO", "CONTA INTEGRACAO")) or all(
            token in normalized for token in ("CRESOL", "EXTRATO CONSOLIDADO DE CONTA CORRENTE", "IDENTIFICACAO")):
        return "cresol"
    if all(token in normalized for token in ("MAREE INSTITUICAO DE PAGAMENTO", "TIPO DE TRANSACAO", "VALOR DA TRANSACAO")):
        return "maree"
    return None


_VALUE_HEADINGS = {"VALOR", "VALOR DA TRANSACAO"}
_PERIOD = re.compile(rf"PERIODO(?: DO EXTRATO)? *:? *(?:DE )?({DATE}) (?:A|ATE) ({DATE})")
_ISSUED = re.compile(rf"(?:DATA/HORA|DATA E HORA|EMISSAO) *:? *{DATE} (?:- )?\d{{2}}:\d{{2}}(?::\d{{2}})?")
_IDENTIFIER = re.compile(
    r"\b(AGENCIA|CONTA INTEGRACAO|CONTA|COOPERATIVA|C/C)(?:[ -]CORRENTE)?"
    r"(?: N(?:UMERO|[.Oo°º]*))? *:? *(\d[\d.]*(?: *- *[\dX]+)?)"
)
_UNIT = re.compile(r"\b(?:MOEDA|VALORES EM) *:? *([A-Z]{3})\b")


def _boundary(cells):
    # A section title must stand on its own. The same words in a dated
    # narrative (even as a separate object) cannot change the ledger scope.
    label = upper(" ".join(cell.text for cell in cells))
    pending = business_section(label, False, cells[0].page_number)
    if pending or scheduled_title(label):
        return "future"
    if pending is False or re.fullmatch(r"(?:MOVIMENTOS|LANCAMENTOS) EFETIV(?:AD)?OS:?", label):
        return "posted"
    if label.replace(" ", "").startswith("(=)SALDO:"):
        return "closing"
    if not re.match(r"^\d{1,2}[/\-]", label) and any(upper(cell.text) in _VALUE_HEADINGS for cell in cells):
        return "header"
    return None


def _segments(source, periods):
    """Keep all successive tables, with their own headings, in physical order."""
    identifiers = {}
    for page in source.pages:
        lines = [line for line in page.lines if line.bbox]
        bands = []
        for line in sorted(lines, key=lambda item: item.bbox["top"]):
            if not bands or line.bbox["top"] - bands[-1][0].bbox["top"] >= .004:
                bands.append([])
            bands[-1].append(line)
        body = []
        for cells in bands:
            cells.sort(key=lambda item: item.bbox["left"])
            if upper(cells[0].text).startswith("GCC."):
                break
            label = upper(" ".join(cell.text for cell in cells))
            # The preceding page's columns remain valid for a continuation,
            # but a date inside a labelled period or timestamp is not a row.
            # Inspect the complete band before detaching any leading date WORD.
            if period := _PERIOD.fullmatch(label):
                periods.add(tuple(map(optional_control_day, period.groups())))
                continue
            if _ISSUED.fullmatch(label):
                continue
            # A separate identity field may follow the customer's name.
            # An account in a dated narrative instead belongs to the posting.
            if not re.match(r"^\d{1,2}[/\-]", label):
                for unit in _UNIT.findall(label):
                    if unit != "BRL":
                        fail("Não foi possível confirmar a moeda dos lançamentos. Confira a moeda indicada no extrato.")
                for key, number in _IDENTIFIER.findall(label):
                    if key == "C/C":
                        key = "CONTA"
                    value = number.replace(".", "").replace(" ", "")
                    if identifiers.setdefault(key, value) != value:
                        fail("O extrato apresenta contas diferentes. Confira a agência e a conta de cada página.")
            kind = _boundary(cells)
            if kind is None:
                body.extend(cells)
                continue
            if body:
                yield "body", replace(page, lines=body)
                body = []
            yield kind, replace(page, lines=cells)
        if body:
            yield "body", replace(page, lines=body)


def _dated_rows(body, date_pattern, date_right, value_left):
    anchors = []
    for line in body:
        if line.bbox["left"] < date_right and re.match(r"^\d{1,2}[/\-]", line.text):
            if not date_pattern.fullmatch(line.text):
                fail("Uma data de movimento está ilegível.")
            anchors.append(line)
    anchors.sort(key=lambda line: line.bbox["top"])
    groups = {anchor.id: [] for anchor in anchors}
    for line in body:
        left = line.bbox["left"]
        if line.id in groups or (left >= value_left and not re.search(r"\d[,.]\d", line.text)):
            continue
        anchor = nearest_row(line, anchors, max_distance=.012)
        if anchor is None:
            if left >= value_left:
                fail("Um valor está sem data legível. Confira a data no extrato.")
            continue
        # A complete date already owns the first cell. Even an indented
        # first word between that cell and the history heading is evidence.
        if left < anchor.bbox["left"] + anchor.bbox["width"]:
            fail("Não foi possível separar a data do histórico. Confira a linha no extrato.")
        groups[anchor.id].append(line)
    for anchor in anchors:
        history = [line for line in groups[anchor.id] if line.bbox["left"] < value_left]
        cells = [line for line in groups[anchor.id] if line.bbox["left"] >= value_left]
        if len(cells) != 1 or not history:
            fail("Uma linha do extrato está sem valor ou histórico inequívoco.")
        yield anchor, sorted(history, key=lambda line: line.bbox["left"]), cells


def _position_role(label):
    compact = label.replace(" ", "").removesuffix(":")
    if compact == "SALDOANTERIOR":
        return "opening"
    if compact == "SALDODODIA":
        return "daily"
    if compact in {"ANTERIOR", "DODIA"} or compact.startswith("SALDO"):
        fail("Não foi possível distinguir um saldo de um lançamento. Confira o histórico no extrato.")
    return None


def parse_consolidated_cash(source, kind):
    rows, opening, running, checks, scheduled = [], None, None, 0, 0
    closing = None
    non_cash = 0
    differences = 0
    scope = "posted"
    date_pattern = re.compile(DATE if kind == "cresol" else r"\d{2}-\d{2}-\d{4}")
    date_right = value_left = None
    periods = set()
    for boundary, original in _segments(source, periods):
        lines = original.lines
        if boundary in {"future", "posted"}:
            scope = boundary
            continue
        if scope == "future":
            scheduled += sum(bool(date_pattern.match(line.text)) for line in lines)
            continue
        if boundary == "header":
            # Right-aligned amounts may extend left of the printed heading.
            headings = [line for line in lines if upper(line.text) in _VALUE_HEADINGS]
            if len(headings) != 1:
                fail("A coluna de valor do extrato não pode ser identificada.")
            value_left = headings[0].bbox["left"] - .06
            date_right = next((line.bbox["left"] for line in lines
                               if upper(line.text) in {"LANCAMENTO", "LANCAMENTOS", "HISTORICO", "HORA"}), value_left)
            continue
        if value_left is None:
            if any(date_pattern.match(line.text) for line in lines) and any(re.search(NUMBER, line.text) for line in lines):
                fail("A coluna de valor do extrato não pode ser identificada.")
            continue
        if boundary == "closing":
            scope = "summary"
            values = [line for line in split_native_columns(original, [value_left]).lines if line.bbox["left"] >= value_left]
            if len(values) != 1 or not (match := re.fullmatch(rf"({NUMBER})\s*([CD])", upper(values[0].text))):
                financial_mismatch("Não foi possível conferir o saldo final impresso.")
                closing = None
                continue
            closing = money(match[1]) * (-1 if match[2] == "D" else 1)
            if running is not None:
                checks += 1
                if running != closing:
                    financial_mismatch()
                    differences += 1
            running = closing
            continue
        if scope == "summary":
            if any(line.bbox["left"] < date_right and date_pattern.match(line.text) for line in lines):
                fail("Há linhas com data após o resumo. Confira quais lançamentos foram efetivados.")
            continue
        # Detach only an actual leading date WORD. A vertical cut through the
        # memo can turn 'SALDO ANTERIOR' into a signed posting named 'ANTERIOR'.
        page = split_leading_date_words(original, date_pattern)
        page = split_native_columns(page, [value_left])
        for anchor, history, cells in _dated_rows(page.lines, date_pattern, date_right, value_left):
            closing = None  # An earlier summary does not cover a resumed ledger.
            label = upper(" ".join(line.text for line in history))
            token = normalize_ocr_numeric_separators(upper(cells[0].text).strip())
            detached_stroke = re.fullmatch(rf"({NUMBER})\s+[I|]\s+([CD])", token)
            if detached_stroke:
                token = f"{detached_stroke[1]} {detached_stroke[2]}"
            position = _position_role(label)
            if (re.fullmatch(rf"{NUMBER}\s*\*?", token)
                    and label.startswith("DEPOSITOS EM CHEQUES BLOQUEADOS")):
                non_cash += 1
                continue
            if kind == "maree":
                match = re.fullmatch(rf"([+-]?)\s*R\$\s*({NUMBER})", token)
                if not match:
                    fail("O sinal ou valor da transação não está legível.")
                amount = money(match[2]) * (-1 if match[1] == "-" else 1)
                inferred = False
            else:
                match = re.fullmatch(rf"({NUMBER})\s*([CDO€]?)", token)
                if not match:
                    fail("O valor C/D do extrato não está legível.")
                sign = match[2] if match[2] in {"C", "D"} else ""
                inferred = not sign
                if not sign:
                    # Explicit financial direction is independent of balance
                    # arithmetic. Never infer a missing sign merely to reconcile.
                    sign = ("C" if label.startswith(("CREDITO ", "PIX CREDITO", "TED CREDITO", "RESGATE DE INVESTIMENTO PARA C-C",
                                                    "DEPOSITO EM DINHEIRO", "DESBLOQUEIO DE CHEQUE DEPOSITADO"))
                            else "D" if label.startswith(("PIX DEBITO", "TED DEBITO", "APLICACAO PARA CONTA INVESTIMENTO",
                                "PAGAMENTO DE TITULOS IB", "COMPRAS NO DEBITO", "SAQUE NO CAIXA", "DEBITO CONVENIO")) else None)
                if sign is None:
                    if position:
                        financial_mismatch("Um saldo de controle está sem sinal C/D legível.")
                        continue
                    fail("Um movimento está sem sinal C/D ou direção explícita.")
                amount = money(match[1]) * (-1 if sign == "D" else 1)
            if position:
                if position == "opening" and running is None and not rows:
                    opening = amount
                elif running is not None:
                    checks += 1
                    if running != amount:
                        financial_mismatch()
                        differences += 1
                # Each adjacent interval starts at its own printed observation.
                running = amount
                continue
            date = day(anchor.text, "%d/%m/%Y" if kind == "cresol" else "%d-%m-%Y")
            row = _source(_row(page.page_number, anchor.line_index, date, " ".join(line.text for line in history), amount, None),
                          page, [anchor, *history, *cells])
            if inferred:
                row = replace(row, warnings=[*row.warnings, "manual_review_recommended", "amount_sign_from_explicit_pix_label"])
            if detached_stroke:
                row = replace(row, warnings=[*row.warnings, "manual_review_recommended", "ocr_trailing_mark_confirmed"])
            rows.append(row)
            if running is not None:
                running += amount
    if not rows:
        fail()
    # A sum of movements is not an independently printed closing balance.
    partial = validate_statement_completeness(["\n".join(line.text for line in p.lines) for p in source.pages])
    if periods:
        start, end = next(iter(periods))
        partial = (partial or len(periods) != 1 or not start or not end
                   or any(not start <= row.transaction.date <= end for row in rows))
    return VerifiedStatement(rows, f"{kind}_signed_cash_columns_v1", opening, closing, partial=partial,
                             printed_balance_checks=checks, scheduled_entries_excluded=scheduled,
                             balance_bounds_unavailable=partial or bool(differences), non_cash_entries=non_cash,
                             validation_failed=bool(differences), printed_interval_discrepancies=differences)
