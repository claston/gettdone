"""Strict readers for native date/time, grouped-day, inactive and ERP exports."""

import re
from dataclasses import replace
from datetime import datetime
from decimal import Decimal

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.document_period import (
    optional_document_period,
    period_contains,
    unique_document_period,
)
from app.application.parsers.pdf.statement_completeness import validate_statement_completeness
from app.application.parsers.pdf.statement_review import financial_mismatch
from app.application.parsers.pdf.verified_statements import NUMBER, VerifiedStatement, _lines, _row, day, fail, money, optional_control_day
from app.application.parsers.posting_authority import POSTED_TITLE as _POSTED
from app.application.parsers.posting_authority import UNPOSTED_TITLE as _FUTURE
from app.application.parsers.posting_authority import PostingScope, starts_posting, unsettled_posting
from app.application.structured_statement_detection import (
    CONTA_AZUL,
    CRESOL_INACTIVE,
    GROUP_HEADER,
    SANTANDER_GROUPED,
    SUMUP_PERIOD,
    UNCERTAIN_GROUP,
)

MONTHS = dict(zip(("JANEIRO", "FEVEREIRO", "MARCO", "ABRIL", "MAIO", "JUNHO", "JULHO", "AGOSTO",
                   "SETEMBRO", "OUTUBRO", "NOVEMBRO", "DEZEMBRO"), range(1, 13)))
DATE = r"\d{2}/\d{2}/\d{4}"
SIGNED = rf"[+-]?\s*{NUMBER}"
_BRANCH = r"AGENCIA:? *([\d.-]+)"
_ACCOUNT = r"CONTA(?: CORRENTE)?:? *([\d.-]+)"
_OWNER = re.compile(rf"(?:{_BRANCH} *(?:[|–—-] *)?)?{_ACCOUNT}")
_ISSUE = re.compile(
    r"(?:EMITIDO|IMPRESSO|GERADO) EM *:? (?:\d{1,2} DE [A-Z]+ DE 20\d{2}|\d{1,2}/\d{2}/20\d{2})"
    r"(?: AS(?: \d{1,2}:\d{2}(?::\d{2})?)?)?"
)
_GROUP_MOVEMENT = re.compile(rf"(?:(.+?)\s+)?(CR[EÉ]DITO|D[EÉ]BITO)\s+R\$\s*({NUMBER})", re.I)
_PAGE = r"PAGINA:? *\d+ *(?:/|DE) *\d+"
_PERIOD = re.compile(rf"EXTRATO BANCARIO DE ({DATE}) A ({DATE})(?: {_PAGE})?")
_CLOSING = re.compile(rf"SALDO EM ({DATE}) R\$ *({SIGNED})(?: {_PAGE})?")


def _account_header(scope, label, *, continuation):
    """Named bank details in an open transfer cell can belong to its recipient."""
    if not continuation and " AGENCIA" in label and not starts_posting(label):
        label = label[label.rindex(" AGENCIA") + 1:]
    if owner := _OWNER.fullmatch(label):
        parts = owner.groups()
    elif branch := re.fullmatch(_BRANCH, label):
        parts = (branch[1], None)
    else:
        return False
    for field, value in zip(("branch", "account"), parts, strict=True):
        if value:
            value = value.replace(".", "")
            if scope.setdefault(field, value) != value:
                fail("O extrato contém contas diferentes. Confira a conta de cada lançamento.")
    return True


def _ledger_lines(pages, *headings):
    """Recognize whole headings and retain all physical lines of a wrapped date."""
    lines = [(page, line, raw, upper(raw)) for page, line, raw in _lines(pages)]
    result = []
    i = 0
    while i < len(lines):
        start = i
        page, _, _, label = lines[i]
        i += 1
        # Only combine fragments when the complete header grammar proves the
        # boundary. Never join across pages or consume an amount on its own.
        if not any(pattern.fullmatch(label) for pattern in headings):
            joined = label
            for j in range(i, min(i+3, len(lines))):
                if page != lines[j][0]:
                    break
                joined += " " + lines[j][3]
                if any(pattern.fullmatch(joined) for pattern in headings):
                    label, i = joined, j + 1
                    break
        if (label.endswith(" AS") and _ISSUE.fullmatch(label) and i < len(lines) and lines[i][0] == page
                and _ISSUE.fullmatch(label + " " + lines[i][3])):
            label += " " + lines[i][3]
            i += 1
        result.append(([part[:3] for part in lines[start:i]], label))
    return result


def parse_structured_statement(pages, kind):
    statement = {SUMUP_PERIOD: _sumup, SANTANDER_GROUPED: _santander,
                 CRESOL_INACTIVE: _cresol_inactive, CONTA_AZUL: _conta_azul}[kind](pages, kind)
    if kind in (SUMUP_PERIOD, SANTANDER_GROUPED):
        for row in statement.rows:
            if unsettled_posting(row.transaction.description):
                fail(f"Confira se a operação da página {row.source_page} foi efetivada. O histórico indica uma dúvida sobre a baixa.")
    return statement


def _signed(value):
    return money(re.sub(r"\s+", "", value))


def _append(row, text, page, line):
    return replace(row, transaction=replace(row.transaction, description=row.transaction.description + " " + text),
                   source_line_refs=(*row.source_line_refs, (page, line)))


def _sumup(pages, kind):
    lines = _ledger_lines(pages, _PERIOD, _CLOSING, _FUTURE, _POSTED)
    periods = [m.groups() for *_, label in lines if (m := _PERIOD.fullmatch(label))]
    closing = {(m[1], _signed(m[2])) for *_, label in lines if (m := _CLOSING.fullmatch(label))}
    if len(closing) != 1:
        fail()
    start, end = unique_document_period(periods)
    printed_day, closing = closing.pop()
    closing_date = optional_control_day(printed_day)
    if end is not None and closing_date != end:
        fail()
    rows, timestamps = [], []
    scope = {}
    continuation = False
    section = PostingScope()
    last_page = None
    for fragments, normalized in lines:
        page, line, raw = fragments[0]
        if page != last_page:
            section.finish_omission()
            last_page = page
        if section.transition(normalized):
            continuation = False
            continue
        if re.match(r"^(?:\d{1,2}/\d{1,2}/\d+|\S+/\S+/\S+\s+\S+:\S+)", raw):
            match = re.fullmatch(rf"(\d{{1,2}}/\d{{2}}/\d{{4}})\s+(\d{{2}}:\d{{2}})\s+({SIGNED})\s+(.+)", raw)
            if match is None:
                fail()
            if section.excluded:
                section.start_omission(match[4])
                continue
            date, hour, amount_text, description = match.groups()
            try:
                timestamp = datetime.strptime(date + " " + hour, "%d/%m/%Y %H:%M")
            except ValueError:
                fail()
            amount = _signed(amount_text)
            if not period_contains(timestamp.date().isoformat(), start, end) or timestamps and timestamp > timestamps[-1]:
                fail()
            if ((upper(description).startswith("PIX ENVIADO") and amount >= 0)
                    or (upper(description).startswith(("PIX RECEBIDO", "VENDAS SUMUP")) and amount < 0)):
                fail()
            rows.append(_row(page, line, timestamp.date().isoformat(), description, amount))
            timestamps.append(timestamp)
            continuation = True
        elif (_account_header(scope, normalized, continuation=continuation and rows[-1].source_line_refs[-1][0] == page)
              or normalized in {"AINDA COM DUVIDAS?", "AINDA COM DUVIDAS", "DADOS DA CONTA"}
              or re.match(r"AINDA COM DUVIDAS\? (?:ENTRE EM CONTATO|FALE (?:COM|CONOSCO))\b", normalized)
              or normalized.startswith(("EXTRATO BANCARIO", "DOCUMENTO GERADO", "AGENCIA:", "DATA E HORA VALOR"))
              or re.match(rf"SALDO EM(?: {DATE})?(?: R\$|$)|PAGINA:? \d+|4003-6338|0800 ", normalized)):
            section.finish_omission()
            continuation = False
        elif section.excluded:
            section.extend_omission(raw)
        elif continuation:
            if "R$" in raw:
                fail()
            rows[-1] = _append(rows[-1], raw, page, line)
    section.finish_omission()
    if not rows:
        fail()
    # The header prints only a closing balance. The opening is derived, never
    # advertised as an independent printed financial validation.
    rows.reverse()
    if validate_statement_completeness(pages):
        # The missing entries may change every inferred position, including
        # the opening. The dated header itself is an independent observation.
        return VerifiedStatement(rows, kind, None, closing, partial=True, candidate_rows=len(rows),
                                 balances_are_printed=True, closing_date=closing_date,
                                 **section.metrics())
    opening = running = closing - sum((Decimal(str(row.transaction.amount)) for row in rows), Decimal(0))
    for index, row in enumerate(rows):
        running += Decimal(str(row.transaction.amount))
        rows[index] = replace(row, running_balance=float(running))
    rows[0] = replace(rows[0], warnings=["manual_review_recommended"])
    return VerifiedStatement(rows, kind, opening, closing, candidate_rows=len(rows), opening_inferred_from="closing",
                             closing_date=closing_date, **section.metrics())


def grouped_header_pages(pages):
    """Only declarations before the ledger can identify its owner or opening."""
    headers = [[] for _ in pages]
    for fragments, label in _ledger_lines(pages, GROUP_HEADER, _ISSUE, _FUTURE, _POSTED):
        if GROUP_HEADER.fullmatch(label) or _FUTURE.fullmatch(label) or _POSTED.fullmatch(label):
            break
        for page, _, raw in fragments:
            headers[page - 1].append(raw)
    return tuple("\n".join(lines) for lines in headers)


def _santander(pages, kind):
    current = None
    rows = []
    section = PostingScope()
    pending = []
    scope = {}
    for fragments, normalized in _ledger_lines(pages, GROUP_HEADER, _ISSUE, _FUTURE, _POSTED):
        page, line, raw = fragments[0]
        if _ISSUE.fullmatch(normalized):
            continue
        if section.transition(normalized):
            if pending:
                fail()
            current = None
            continue
        date = GROUP_HEADER.fullmatch(normalized)
        if date:
            if pending and re.search(r"\b(?:REF\.?|REFERENCIA|REFERENTE A|VENCIMENTO)$", upper(pending[-1][2])):
                pending.extend(fragments)
                continue
            if pending:
                fail()
            if date[4]:
                current = day(date[4])
                continue
            month = MONTHS.get(date[2])
            if month is None:
                fail()
            current = day(f"{int(date[1]):02d}/{month:02d}/{date[3]}")
            continue
        # Contact text can precede real movements in PDF extraction order.
        # Match the movement suffix and resume at any later date group.
        if "R$" not in raw and not re.search(r"\b(?:CREDITO|DEBITO)\b", normalized):
            if UNCERTAIN_GROUP.match(normalized):
                fail("Não foi possível confirmar a data de um grupo de lançamentos. Confira o extrato.")
            if (_account_header(scope, normalized, continuation=bool(pending) and pending[-1][0] == page)
                    or re.fullmatch(_PAGE, normalized)
                    or normalized.startswith(("CENTRAL DE ATENDIMENTO", "SAC ", "OUVIDORIA", "EMITIDO EM ", "IMPRESSO EM "))):
                continue
            if (current or section.excluded) and (pending or starts_posting(normalized)):
                pending.append((page, line, raw))
            continue
        match = _GROUP_MOVEMENT.fullmatch(raw)
        if match is None:
            fail()
        if pending and match[1] and starts_posting(match[1]):
            fail()
        if section.excluded:
            section.omit(" ".join([text for _, _, text in pending] + [match[1] or ""]).strip())
            pending.clear()
            continue
        if current is None or not (pending or match[1]):
            fail()
        amount = money(match[3]) * (-1 if upper(match[2]) == "DEBITO" else 1)
        description = " ".join([text for _, _, text in pending] + [match[1] or ""]).strip()
        row = _row(page, line, current, description, amount)
        refs = tuple((p, n) for p, n, _ in pending)
        rows.append(replace(row, source_line_refs=refs + row.source_line_refs))
        pending.clear()
    if not rows or pending:
        fail()
    return VerifiedStatement(rows, kind, None, None, candidate_rows=len(rows), **section.metrics())


def _cresol_inactive(pages, kind):
    if len(pages) != 1:
        fail()
    text = upper(pages[0])
    period = re.search(rf"PERIODO DE ({DATE}) A ({DATE})", text)
    opening = re.search(rf"([+-])\s*R\$\s*({NUMBER})\s*SALDO ANTERIOR:", text)
    if opening is None:
        opening = re.search(rf"SALDO ANTERIOR:\s*([+-])\s*R\$\s*({NUMBER})", text)
    summary = re.search(rf"SALDO EM CONTA LIMITE DE CREDITO SALDO DISPONIVEL\s+R\$\s*({SIGNED})\s+R\$", text)
    if period is None or day(period[1]) > day(period[2]) or opening is None or summary is None:
        fail()
    balance = money(opening[2]) * (-1 if opening[1] == "-" else 1)
    if balance != _signed(summary[1]) or re.search(rf"(?:^|\n)\s*{DATE}\b", pages[0]):
        fail()
    for raw in pages[0].splitlines():
        normalized = upper(raw)
        if not re.search(NUMBER, normalized):
            continue
        summary_line = re.fullmatch(rf"R\$\s*{SIGNED}\s+R\$\s*{SIGNED}\s+R\$\s*{SIGNED}", normalized)
        opening_line = (re.fullmatch(rf"[+-]\s*R\$\s*{NUMBER}\s*SALDO ANTERIOR:", normalized)
                        or re.fullmatch(rf"SALDO ANTERIOR:\s*[+-]\s*R\$\s*{NUMBER}", normalized))
        if not (summary_line or opening_line):
            fail()
    return VerifiedStatement([], kind, balance, balance, printed_balance_checks=1)


def _conta_azul(pages, kind):
    text = upper("\n".join(pages))
    period = re.search(rf"RELATORIO DE EXTRATO\s+({DATE}) A ({DATE})", text)
    start, end = optional_document_period(period)
    totals = {}
    for label in ("RECEITAS REALIZADAS", "DESPESAS REALIZADAS", "TOTAIS DO PERIODO"):
        match = re.search(rf"{label}\s*\(R\$\)\s*({SIGNED})", text)
        if match is None:
            fail()
        totals[label] = _signed(match[1])
    rows, opening, running, columns = [], None, None, None
    footer_closing = None
    in_footer = False
    in_table = False
    for page, content in enumerate(pages, 1):
        for line, raw in enumerate(content.splitlines(), 1):
            normalized = upper(raw)
            if all(label in normalized for label in ("DATA", "DESCRICAO", "CLIENTE/FORNECEDOR", "SITUACAO", "VALOR", "SALDO")):
                header_cells = list(re.finditer(
                    r"Data|Descri[cç][aã]o|Cliente/Fornecedor|Categoria|Situa[cç][aã]o|Valor|Saldo", raw, re.I,
                ))
                if len(header_cells) != 7:
                    fail()
                columns = [cell.start() for cell in header_cells]
                in_table = True
                in_footer = False
                continue
            if normalized.strip().startswith(("TOTAIS DO PERIODO", "USUARIO:")):
                in_table = False
                in_footer = bool(rows) and normalized.startswith("TOTAIS DO PERIODO")
                continue
            if in_footer:
                values = re.findall(rf"R\$\s*({SIGNED})", normalized)
                if values:
                    if len(values) != 3 or footer_closing is not None:
                        fail()
                    footer_closing = _signed(values[-1])
                continue
            if re.match(rf"^\s*{DATE}\b", raw):
                if not in_table or columns is None:
                    fail()
                fields = [raw[left:right].strip() for left, right in zip(columns, [*columns[1:], len(raw)], strict=True)]
                date, description, counterparty, _category, status, amount, balance = fields
                if (not re.fullmatch(SIGNED, amount) or not re.fullmatch(SIGNED, balance)
                        or upper(status) not in {"RECEBIDO", "PAGO", "TRANSFERIDO"} or not description):
                    fail()
                date, amount, balance = day(date), _signed(amount), _signed(balance)
                if not period_contains(date, start, end) or rows and date < rows[-1].transaction.date:
                    fail()
                if opening is None:
                    opening = running = balance - amount
                running += amount
                if running != balance:
                    financial_mismatch()
                description = " ".join(part for part in (description, counterparty) if part)
                rows.append(_row(page, line, date, description, amount, balance))
            elif in_table and raw.strip() and columns is not None:
                if not rows:
                    fail()
                if re.search(NUMBER, raw[columns[5]:]):
                    fail()
                description = raw[columns[1]:columns[2]].strip()
                counterparty = raw[columns[2]:columns[3]].strip()
                continuation = " ".join(part for part in (description, counterparty) if part)
                if continuation:
                    rows[-1] = _append(rows[-1], continuation, page, line)
    credits = sum((Decimal(str(row.transaction.amount)) for row in rows if row.transaction.amount > 0), Decimal(0))
    debits = -sum((Decimal(str(row.transaction.amount)) for row in rows if row.transaction.amount < 0), Decimal(0))
    if (not rows or credits != totals["RECEITAS REALIZADAS"] or debits != totals["DESPESAS REALIZADAS"]
            or credits - debits != totals["TOTAIS DO PERIODO"] or footer_closing != running):
        fail()
    return VerifiedStatement(rows, kind, opening, running, printed_balance_checks=len(rows) + 2,
                             opening_inferred_from="posting", candidate_rows=len(rows))
