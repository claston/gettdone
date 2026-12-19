"""Wise PT-BR statements bind a dated transaction ID to one financial row."""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import NoReturn

from app.application.errors import PdfFinancialValidationError
from app.application.normalization.text import normalize_upper_text
from app.application.parsers.pdf.document_period import period_contains, unique_document_period
from app.application.parsers.pdf.layout_specific.contract import LayoutSpecificParseContext, LayoutSpecificParseResult
from app.application.parsers.pdf.layout_specific.shared import build_parsed_transaction
from app.application.parsers.pdf.models import _ParsedTransaction, _PdfLine
from app.application.parsers.pdf.statement_review import financial_mismatch

WISE_CURRENCIES = {"wise_extrato_brl_v1": "BRL", "wise_extrato_usd_v1": "USD"}
_MONTHS = {name: number for number, name in enumerate((
    "JANEIRO", "FEVEREIRO", "MARCO", "ABRIL", "MAIO", "JUNHO", "JULHO", "AGOSTO", "SETEMBRO", "OUTUBRO", "NOVEMBRO", "DEZEMBRO"
), 1)}
_DATE = r"\d{1,2} DE [A-Z]+ DE \d{4}"
_ZONE = r"\[GMT[+-]\d{2}:\d{2}\]"
_MONEY = r"[+-]?(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}"
_PERIOD = re.compile(rf"^({_DATE}) {_ZONE} - ({_DATE}) {_ZONE}$")
_SUMMARY = re.compile(rf"^(BRL|USD) EM ({_DATE}) {_ZONE} ({_MONEY}) (BRL|USD)$")
_ROW = re.compile(rf"^(.+?)\s+({_MONEY})\s+({_MONEY})$")
_FINANCIAL_LINE = re.compile(rf"^(?:.+?\s+)?({_MONEY})\s+({_MONEY})$")
_TRANSACTION = re.compile(rf"^({_DATE})(?:\s*\|\s*|\s+)(?:CARTAO TERMINADO EM \d{{4}}\s*\|\s*[^|]+\s*\|\s*)?"
                          r"TRANSACAO:\s*([A-Z0-9_-]+)(?:\s+(?:\|\s*)?REFERENCIA:\s*.+)?$", re.IGNORECASE)
_ORIGINAL_REFERENCE = re.compile(r"transa[çc][ãa]o:\s*([a-z0-9_-]+)", re.IGNORECASE)
_PAGE = re.compile(r"^REF:(\S+)\s+(\d+)\s*/\s*(\d+)$", re.IGNORECASE)
_TABLE = "DESCRICAO ENTRADA SAIDA VALOR"
_ERROR = "Não foi possível validar todas as movimentações do extrato Wise. Confira se o PDF está completo e legível."


def _fail() -> NoReturn:
    raise PdfFinancialValidationError(_ERROR)


def _date(value: str) -> date:
    day, _, month, _, year = normalize_upper_text(value).split()
    try:
        return date(int(year), _MONTHS[month], int(day))
    except (ValueError, KeyError) as exc:
        raise PdfFinancialValidationError(_ERROR) from exc


def _money(value: str) -> Decimal:
    return Decimal(value.replace(".", "").replace(",", "."))


@dataclass(frozen=True)
class WiseMetadata:
    currency: str
    start: date | None
    end: date | None
    closing_balance: Decimal
    balance_date: date
    account_number: str
    period_zones: tuple[str, ...]
    balance_zone: str | None


def extract_wise_metadata(text: str) -> WiseMetadata:
    lines = [normalize_upper_text(line) for line in text.splitlines() if line.strip()]
    titles = [line.removeprefix("EXTRATO EM ") for line in lines if line.startswith("EXTRATO EM ")]
    periods = [match for line in lines if (match := _PERIOD.fullmatch(line))]
    summaries = [match for line in lines if (match := _SUMMARY.fullmatch(line))]
    accounts = [lines[i + 1] for i, line in enumerate(lines[:-1]) if line == "NUMERO DA CONTA"]
    if len(set(titles)) != 1 or titles[0] not in WISE_CURRENCIES.values() or not summaries:
        _fail()
    if not accounts or len(set(accounts)) != 1 or not accounts[0].isdigit():
        _fail()
    bounds = {(_date(match[1]), _date(match[2])) for match in periods}
    balances = {(match[1], _date(match[2]), _money(match[3]), match[4]) for match in summaries}
    if len(balances) != 1:
        _fail()
    start, end = unique_document_period(bounds, parse_date=lambda value: value)
    currency, balance_date, balance, trailing_currency = next(iter(balances))
    if end is not None and balance_date != end or currency != titles[0] or trailing_currency != currency:
        _fail()
    zones = {tuple(re.findall(_ZONE, match[0])) for match in periods}
    balance_zones = {re.search(_ZONE, match[0])[0][1:-1] for match in summaries}
    return WiseMetadata(currency, start, end, balance, balance_date, accounts[0],
                        next(iter(zones)) if len(zones) == 1 else (),
                        next(iter(balance_zones)) if len(balance_zones) == 1 else None)


@dataclass(frozen=True)
class WiseLayoutParser:
    layout_names: frozenset[str] = frozenset(WISE_CURRENCIES)

    def parse(self, *, layout_name: str, lines: list[_PdfLine], context: LayoutSpecificParseContext) -> LayoutSpecificParseResult:
        metadata = extract_wise_metadata("\n".join(line.text for line in lines))
        if metadata.currency != WISE_CURRENCIES[layout_name]:
            _fail()
        page_numbers = sorted({line.page_number for line in lines})
        document_reference = None
        rows: list[_ParsedTransaction] = []
        financials: list[tuple[Decimal, Decimal]] = []
        references: set[str] = set()
        pending: list[_PdfLine] = []
        pending_date: _PdfLine | None = None
        final_footer = False

        def finish(transaction_line):
            nonlocal pending, pending_date
            if any(_FINANCIAL_LINE.fullmatch(part.text.strip()) for part in pending[:-1]):
                _fail()
            match = _ROW.fullmatch(" ".join(part.text.strip() for part in pending))
            transaction = _TRANSACTION.fullmatch(normalize_upper_text(transaction_line.text))
            original = _ORIGINAL_REFERENCE.search(transaction_line.text)
            if not match or not transaction or not original:
                _fail()
            transaction_date = _date(transaction[1])
            reference = original[1]
            if reference in references or not period_contains(transaction_date, metadata.start, metadata.end):
                _fail()
            amount, balance = _money(match[2]), _money(match[3])
            rows.append(build_parsed_transaction(
                date=transaction_date.isoformat(), description=match[1], amount=float(amount),
                running_balance=float(balance), external_reference_id=reference,
                source_page=pending[0].page_number, source_line=pending[0].line_number, has_explicit_amount_sign=True,
                source_line_refs=tuple(sorted((part.page_number, part.line_number) for part in [*pending, transaction_line])),
            ))
            financials.append((amount, balance))
            references.add(reference)
            pending, pending_date = [], None

        for page_number in page_numbers:
            page = [line for line in lines if line.page_number == page_number]
            counters = [match for line in page if (match := _PAGE.fullmatch(line.text.strip()))]
            for counter in counters:
                if document_reference is not None and counter[1] != document_reference:
                    _fail()
                document_reference = counter[1]
            content = [line for line in page if not _PAGE.fullmatch(line.text.strip())]
            if (page_number == page_numbers[-1] and page_number != page_numbers[0] and not pending
                    and content and normalize_upper_text(content[0].text).startswith("A WISE ")
                    and "WISE.COM/HELP" in normalize_upper_text(content[-1].text)
                    and not any(_TRANSACTION.fullmatch(normalize_upper_text(line.text))
                                or _ROW.fullmatch(line.text.strip()) for line in content)):
                final_footer = True
                continue
            table_started = False
            footer_started = False
            for line in page:
                normalized = normalize_upper_text(line.text)
                if normalized == _TABLE:
                    table_started = True
                    continue
                if not table_started:
                    continue
                if normalized.startswith("A WISE "):
                    if pending:
                        _fail()
                    footer_started = True
                if footer_started:
                    if "WISE.COM/HELP" in normalized:
                        final_footer = page_number == page_numbers[-1]
                    continue
                transaction = _TRANSACTION.fullmatch(normalized)
                if transaction:
                    if pending_date is not None or not pending:
                        _fail()
                    if _FINANCIAL_LINE.fullmatch(pending[-1].text.strip()):
                        finish(line)
                    else:
                        # Some exports emit description, date/ID, then money.
                        # The ID is mandatory; no date is borrowed from a row.
                        pending_date = line
                else:
                    pending.append(line)
                    if pending_date is not None and _FINANCIAL_LINE.fullmatch(line.text.strip()):
                        finish(pending_date)
            if not table_started:
                _fail()
        if pending or not final_footer:
            _fail()
        if rows and financials[0][1] != metadata.closing_balance:
            financial_mismatch(_ERROR)
        for index in range(len(rows) - 1):
            if rows[index].transaction.date < rows[index + 1].transaction.date:
                _fail()
            if financials[index][1] != financials[index + 1][1] + financials[index][0]:
                financial_mismatch(_ERROR)
        # Accounting consumers (including edits/exports) expect oldest first.
        # Retain each physical source page/line so the reviewer can show PDF order.
        return LayoutSpecificParseResult(list(reversed(rows)), "layout_specific_wise", "wise_description_amount_then_date_reference",
                                         {"ledger_date": metadata.balance_date.isoformat(),
                                          "ledger_amount": str(metadata.closing_balance)})
