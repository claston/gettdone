"""BTG account summaries list wrapped movements newest first, with signed currency columns."""

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import NoReturn

from app.application.errors import PdfFinancialValidationError
from app.application.normalization.text import normalize_upper_text
from app.application.parsers.pdf.cash_section import unposted_status
from app.application.parsers.pdf.document_period import unique_document_period
from app.application.parsers.pdf.layout_specific.contract import LayoutSpecificParseContext, LayoutSpecificParseResult
from app.application.parsers.pdf.layout_specific.shared import build_parsed_transaction
from app.application.parsers.pdf.models import _ParsedTransaction, _PdfLine
from app.application.parsers.pdf.statement_review import financial_mismatch

BTG_SUMMARY_LAYOUT = "btg_pactual_extrato_conta_corrente_resumo_v1"
BTG_SUMMARY_PARSER = "layout_specific_btg_summary"
_DATE = r"\d{2}/\d{2}/\d{4}"
_NUMBER = r"(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}"
_CURRENCY = rf"[+\-−]?\s*R\$\s*{_NUMBER}"
_PERIOD = re.compile(rf"^PERIODO DE ({_DATE}) A ({_DATE})\b")
_POSITION = rf"(?:{_CURRENCY}|[-–—])"
_SUMMARY_BALANCE = re.compile(rf"^SALDO DE (ABERTURA|FECHAMENTO) ({_DATE})\s+({_POSITION})$")
_SUMMARY_TOTAL = re.compile(rf"^TOTAL DE (ENTRADAS|SAIDAS)\s+({_CURRENCY})$")
_ROW = re.compile(rf"^({_DATE})(?:\s+(.*))?$")
_VALUES = re.compile(rf"^(.+?)\s+({_CURRENCY})\s+({_POSITION})$")
_ANCHOR = re.compile(rf"^SALDO DE (ABERTURA|FECHAMENTO)\s+({_POSITION})$")
_PAGE = re.compile(r"(?:^|\s)(\d{1,4})\s*/\s*(\d{1,4})$")
_PAIR = (r"AGENCIA:?\s+(\d+(?:\s*-\s*[\dX])?)\s*[·|–-]?\s*"
         r"CONTA:?\s+(\d+(?:\.\d+)*(?:\s*-\s*[\dX])?)"
         r"(?=\s*(?:[·|,;]|(?:[-–—]\s*)?PDF GERADO EM\b|©\s*\d{4}\s+BTG\b|$))")
_ACCOUNT = re.compile(r"\bBANCO (\d{3})\s*[·|–-]?\s*" + _PAIR)
_AGENCY_ACCOUNT = re.compile(r"\b" + _PAIR)
_CHART_TICK = re.compile(r"^R\$\s*\d{1,3}(?:\.\d{3})*$")
_TABLE = "DATA DE LANCAMENTO DESCRICAO DO LANCAMENTO ENTRADAS/SAIDAS SALDO"
_MESSAGE = "Não foi possível validar todas as movimentações e os totais do extrato BTG Pactual. Confira se o PDF está completo e legível."


def _fail() -> NoReturn:
    raise PdfFinancialValidationError(_MESSAGE)


def _date(value: str) -> date:
    try:
        return datetime.strptime(value, "%d/%m/%Y").date()
    except ValueError as exc:
        raise PdfFinancialValidationError(_MESSAGE) from exc


def _money(value: str) -> Decimal:
    return Decimal(re.sub(r"\s+", "", value.replace("R$", "").replace("−", "-")).replace(".", "").replace(",", "."))


def _position(value: str) -> Decimal | None:
    return _money(value) if "R$" in value else None


def _fields(match):
    return tuple(re.sub(r"\s+", "", part) for part in match.groups())


def footer_account(pages):
    """The labelled account is in the print footer, below the posting grid."""
    owners = set()
    for page in pages:
        lines = [normalize_upper_text(line) for line in page.splitlines()]
        for index, line in enumerate(lines):
            if line != "EXTRATO CONTA CORRENTE" or _TABLE not in " ".join(lines[:index]):
                continue
            footer, printed, _ = " ".join(lines[index + 1:]).partition("PDF GERADO EM")
            if printed:
                owners.update(_fields(m) for m in _ACCOUNT.finditer(footer + printed))
    if len(owners) == 1:
        bank, branch, account = owners.pop()
        if bank == "208":
            return branch, account
    return None


@dataclass(frozen=True)
class _Summary:
    start: date
    end: date
    opening: Decimal | None
    closing: Decimal | None
    inflows: Decimal
    outflows: Decimal


def _check_statement_owner(lines, ledger):
    # A posted transfer may name its counterparty's bank, agency and account.
    # Only remove text that actually belongs to a complete ledger row.
    posted = {(part.page_number, part.line_number) for row in ledger for part in row.source}
    # A continuation may repeat the branch/account without the issuer.
    # Never bind it to another page on the strength of a numeric prefix.
    pairs = set()
    accounts = set()
    for page in {line.page_number for line in lines}:
        metadata = [normalize_upper_text(line.text) for line in lines
                    if line.page_number == page and (page, line.line_number) not in posted]
        text = "\n".join(metadata)
        for match in _ACCOUNT.finditer(text):
            context = text[:match.start()].rsplit("EXTRATO CONTA CORRENTE", 1)[-1]
            if re.search(r"\b(?:DESTINATARIO|BENEFICIARIO|FAVORECIDO|CONTRAPARTE|RECEBEDOR|PAGADOR|REMETENTE)\b",
                         context):
                _fail()
            accounts.add(_fields(match))
        matches = list(_AGENCY_ACCOUNT.finditer(text))
        pairs.update(_fields(match) for match in matches)
        # An unmatched or truncated label is evidence of an unresolved owner.
        if re.search(r"\b(?:AGENCIA|CONTA):?\s+[\d*•]", _AGENCY_ACCOUNT.sub("", text)):
            _fail()
    if len(accounts) != 1 or next(iter(accounts))[0] != "208" or len(pairs) != 1:
        _fail()


def _summary(lines: list[_PdfLine]) -> _Summary:
    texts = [normalize_upper_text(line.text) for line in lines]
    # OCR may put a label, its date and its amount on separate lines.
    texts = [" ".join(texts[i:i+width]) for i in range(len(texts)) for width in (1, 2, 3)]
    periods = {(_date(match[1]), _date(match[2])) for text in texts if (match := _PERIOD.match(text))}
    balances = {
        (match[1], _date(match[2]), _position(match[3]))
        for text in texts if (match := _SUMMARY_BALANCE.fullmatch(text))
    }
    totals = {(match[1], _money(match[2])) for text in texts if (match := _SUMMARY_TOTAL.fullmatch(text))}
    if len(balances) != 2 or len(totals) != 2:
        _fail()
    try:
        start, end = unique_document_period(periods, parse_date=lambda value: value)
    except PdfFinancialValidationError:
        _fail()
    amounts = {kind: (day, value) for kind, day, value in balances}
    total_amounts = dict(totals)
    if set(amounts) != {"ABERTURA", "FECHAMENTO"} or set(total_amounts) != {"ENTRADAS", "SAIDAS"}:
        _fail()
    opening_date, opening = amounts["ABERTURA"]
    closing_date, closing = amounts["FECHAMENTO"]
    inflows, outflows = total_amounts["ENTRADAS"], total_amounts["SAIDAS"]
    if (start is not None and opening_date != start or end is not None and closing_date != end or min(inflows, outflows) < 0):
        _fail()
    # Explicit dated opening/closing controls bound the ledger, not documentary coverage.
    start, end = start or opening_date, end or closing_date
    if opening is not None and closing is not None and opening + inflows - outflows != closing:
        financial_mismatch(_MESSAGE)
    return _Summary(start, end, opening, closing, inflows, outflows)


@dataclass(frozen=True)
class _LedgerRow:
    day: date
    description: str
    amount: Decimal
    balance: Decimal | None
    kind: str
    source: tuple[_PdfLine, ...]


def _ledger_row(pending: list[_PdfLine]) -> _LedgerRow | None:
    match = _ROW.fullmatch(" ".join(line.text.strip() for line in pending))
    if match is None or not match[2]:
        return None
    day = _date(match[1])
    rest = match[2]
    anchor = _ANCHOR.fullmatch(normalize_upper_text(rest))
    if anchor:
        return _LedgerRow(day, anchor[1], Decimal(0), _position(anchor[2]), anchor[1], tuple(pending))
    values = _VALUES.fullmatch(rest)
    if values is None:
        return None
    label = normalize_upper_text(values[1])
    if ("R$" in label or unposted_status(label)
            or re.search(r"(?:^|\s)[+−-]$", label) or not re.search(r"[A-Z]", label)):
        _fail()
    return _LedgerRow(day, values[1].strip(), _money(values[2]), _position(values[3]), "movement", tuple(pending))


def _page_rows(page: list[_PdfLine], *, ordinal: int, total_pages: int) -> list[_LedgerRow]:
    headers = []
    for index, line in enumerate(page):
        for width in range(1, 7):
            if normalize_upper_text(" ".join(part.text for part in page[index:index+width])) == _TABLE:
                headers.append((index, index + width))
                break
    if len(headers) != 1:
        _fail()
    start, stop = headers[0]
    # A posting outside the grid cannot be explained by the two summary
    # totals. An isolated date may still belong to a wrapped control.
    for index, line in enumerate(page[:start]):
        if match := _ROW.fullmatch(line.text.strip()):
            prior = normalize_upper_text(page[index - 1].text) if index else ""
            if prior not in {"SALDO DE ABERTURA", "SALDO DE FECHAMENTO", "SALDO BLOQUEADO"} or (
                    match[2] and not re.fullmatch(_POSITION, match[2])):
                _fail()
    rows: list[_LedgerRow] = []
    pending: list[_PdfLine] = []
    closed = False
    for line in page[stop:]:
        normalized = normalize_upper_text(line.text)
        if closed:
            if _ROW.match(line.text) or re.search(_CURRENCY, normalized):
                _fail()
            continue
        if normalized.startswith(("EXTRATO CONTA CORRENTE", "FALE COM NOSSA CENTRAL")) or _CHART_TICK.fullmatch(normalized):
            if pending:
                _fail()
            closed = True
            continue
        if _ROW.match(line.text):
            if pending:
                _fail()
            pending = [line]
        elif pending:
            pending.append(line)
        else:
            _fail()
        row = _ledger_row(pending)
        if row is not None:
            rows.append(row)
            pending = []
    if pending or not closed:
        _fail()
    return rows


@dataclass(frozen=True, slots=True)
class BtgSummaryLayoutParser:
    layout_names: frozenset[str] = frozenset({BTG_SUMMARY_LAYOUT})

    def parse(self, *, layout_name: str, lines: list[_PdfLine], context: LayoutSpecificParseContext) -> LayoutSpecificParseResult:
        summary = _summary(lines)
        pages = sorted({line.page_number for line in lines})
        ledger = [row for ordinal, page in enumerate(pages, start=1)
                  for row in _page_rows([line for line in lines if line.page_number == page], ordinal=ordinal, total_pages=len(pages))]
        _check_statement_owner(lines, ledger)
        if ledger and ledger[0].kind == "ABERTURA" and ledger[-1].kind == "FECHAMENTO":
            ledger.reverse()
        if len(ledger) < 3 or ledger[0].kind != "FECHAMENTO" or ledger[-1].kind != "ABERTURA":
            _fail()
        if ledger[0].day != summary.end:
            _fail()
        if ledger[0].balance != summary.closing:
            financial_mismatch(_MESSAGE)
        if ledger[-1].day != summary.start:
            _fail()
        if ledger[-1].balance != summary.opening:
            financial_mismatch(_MESSAGE)
        movements = ledger[1:-1]
        if any(row.kind != "movement" or not summary.start <= row.day <= summary.end for row in movements):
            _fail()
        if (sum((row.amount for row in movements if row.amount > 0), Decimal(0)) != summary.inflows
                or -sum((row.amount for row in movements if row.amount < 0), Decimal(0)) != summary.outflows):
            if summary.closing is None:
                _fail()
            financial_mismatch(_MESSAGE)
        # Compare intervals between actual observations, including gaps in
        # the position column. Never project a missing point into the output.
        position = summary.opening
        for older, newer in zip(reversed(ledger), reversed(ledger[:-1])):
            if newer.day < older.day:
                _fail()
            if position is not None:
                position += newer.amount
            if newer.balance is not None:
                if position is not None and newer.balance != position:
                    financial_mismatch(_MESSAGE)
                position = newer.balance
        # Accounting consumers use oldest first; provenance retains the PDF's physical order.
        rows: list[_ParsedTransaction] = [build_parsed_transaction(
            date=row.day.isoformat(), description=row.description, amount=float(row.amount),
            running_balance=float(row.balance) if row.balance is not None else None,
            source_page=row.source[0].page_number, source_line=row.source[0].line_number, has_explicit_amount_sign=True,
            source_line_refs=tuple((part.page_number, part.line_number) for part in row.source),
        ) for row in reversed(movements)]
        # Every posting amount matched the R$ cell grammar.
        metrics = {"posting_currency": "BRL"}
        if summary.closing is not None and ledger[0].balance == summary.closing:
            metrics.update(ledger_date=summary.end.isoformat(), ledger_amount=str(summary.closing))
        if any(row.balance is None for row in ledger) or summary.closing is None or summary.opening is None:
            metrics.update(financial_controls_validated=0, balance_validation_status="not_available",
                           export_recommendation="review_recommended", confidence_band="low",
                           export_recommendation_reason="incomplete_printed_positions")
            if summary.opening is None and summary.closing is None:
                metrics["balance_bounds_unavailable"] = 1
            if summary.opening is not None and summary.opening == ledger[-1].balance:
                metrics["printed_opening_balance"] = float(summary.opening)
            elif summary.closing is not None:
                metrics["opening_balance_ambiguous"] = 1
            if "ledger_amount" in metrics:
                metrics["printed_closing_balance"] = float(summary.closing)
            else:
                metrics["closing_balance_unavailable"] = 1
            return LayoutSpecificParseResult(rows, BTG_SUMMARY_PARSER, "btg_summary_with_unavailable_positions", metrics)
        return LayoutSpecificParseResult(rows, BTG_SUMMARY_PARSER, "btg_summary_totals_and_all_running_balances_validated", metrics)
