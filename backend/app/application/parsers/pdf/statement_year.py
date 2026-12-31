"""Bind abbreviated posting dates to documentary scope before candidate filtering."""
import calendar
import re
from dataclasses import replace
from datetime import date

from app.application.errors import InvalidFileContentError, PdfFinancialValidationError
from app.application.normalization.date import (
    FULL_MONTH_TO_NUMBER,
    MONTH_PATTERN,
    MONTH_TO_NUMBER,
    parse_statement_date,
)
from app.application.normalization.pdf_amount_tokens import find_amount_tokens, parse_pdf_amount
from app.application.normalization.pdf_row_match_rules import (
    extract_leading_date_candidate,
    is_amount_only_row,
    is_date_only_row,
    match_tabular_date_prefix,
)
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.models import PdfParseResult, _ParsedTransaction, _PdfLine
from app.application.parsers.pdf.page_footers import page_footer_indexes
from app.application.statement_period_history import statement_period_from_text

_MONTHS = {**MONTH_TO_NUMBER, **FULL_MONTH_TO_NUMBER}
_MONTH = re.compile(rf"({'|'.join(_MONTHS)}|\d{{1,2}})(?:\s*[/\-]\s*|\s+(?:DE\s+)?)(\d{{4}})")
_LABEL = re.compile(r"^(?:EXTRATO\b.*?\s+)?(?:PERIODO(?: DO EXTRATO)?|COMPETENCIA|MES (?:DE )?REFERENCIA)\b"
                    r"\s*[:\-]?\s*(?:DE\s+)?(.*)$")
SAVINGS_TITLE = re.compile(r"^(?:CONTA (?:DE )?POUPANCA|(?:ITAU )?EXTRATO (?:D[AE] )?POUPANCA)\b")
DAILY_TITLE = re.compile(r"LANCAMENTOS DO DIA\s*:?\s*(\d{1,2}/\d{1,2}(?:/\d{2,4})?)")
_TITLE = re.compile(r"^(?:(?:ITAU )?EXTRATO (?:DE |DA )?(?:POUPANCA|CONTA CORRENTE|MENSAL)|CONTA (?:DE )?POUPANCA|MOVIMENTOS)\s*[-:]?\s+")
_SHORT = re.compile(rf"\d{{1,2}}(?:\s*[/.-]\s*(?:\d{{1,2}}|{MONTH_PATTERN})|\s+(?:{MONTH_PATTERN})"
                    rf"|\s+DE\s+(?:{'|'.join(FULL_MONTH_TO_NUMBER)}))")
_SUMMARY = re.compile(r"^(?:SALDO\b|TOTAL (?:DE )?(?:CREDITOS|DEBITOS|ENTRADAS|SAIDAS)\b)")
_ISSUE = re.compile(r"^(?:(?:DATA (?:DE )?)?(?:EMISSAO|IMPRESSAO)|EMITIDO EM|IMPRESSO EM|DATA E HORA)\b")
_ACCOUNT = re.compile(r"^(?:AGENCIA\s*[:.]?\s*[\d.-]+\s+)?CONTA(?: CORRENTE| POUPANCA)?\s*[:.]?\s*([\d.-]+)\b")
_ERROR = ("Não foi possível confirmar a data de todos os lançamentos. "
          "Confira o período do extrato e o ano das movimentações.")
Period = tuple[date, date]


def _period(text: str) -> Period | None:
    label = _LABEL.match(text)
    if label:
        value = label[1]
        period = statement_period_from_text("PERIODO: " + re.sub(r"\bATE\b", "A", value))
        if period:
            return date.fromisoformat(period["start_date"]), date.fromisoformat(period["end_date"])
    else:
        value = _TITLE.sub("", text)
    month = _MONTH.fullmatch(value)
    if month:
        number = int(month[1]) if month[1].isdigit() else _MONTHS[month[1]]
        year = int(month[2])
        if 1 <= number <= 12 and 1900 <= year <= 2100:
            return date(year, number, 1), date(year, number, calendar.monthrange(year, number)[1])
    return None


def _truncated(token: str) -> bool:
    return bool(re.search(r"(?<!\d)\d{3}$", token))


def _posting_year(token: str, period: Period | None) -> int:
    if not _SHORT.fullmatch(token):
        if _truncated(token):
            raise PdfFinancialValidationError(_ERROR)
        try:
            printed = date.fromisoformat(parse_statement_date(token, fallback_year=None))
        except (ValueError, InvalidFileContentError) as exc:
            raise PdfFinancialValidationError(_ERROR) from exc
        if period and not period[0] <= printed <= period[1]:
            raise PdfFinancialValidationError(_ERROR)
        return printed.year
    if not period:
        raise PdfFinancialValidationError(_ERROR)
    start, end = period
    candidate = None
    for year in range(start.year, end.year + 1):
        try:
            day = date.fromisoformat(parse_statement_date(token, fallback_year=year))
        except InvalidFileContentError:  # 29 February
            continue
        if start <= day <= end:
            if candidate is not None:
                raise PdfFinancialValidationError(_ERROR)
            candidate = year
    if candidate is None:
        raise PdfFinancialValidationError(_ERROR)
    return candidate


def posting_date(token: str, period: Period | None) -> str:
    """Resolve a proven movement cell, never a date inside its narrative."""
    return parse_statement_date(token, fallback_year=_posting_year(token, period))


def _page_counter(lines: list[_PdfLine], index: int, text: str) -> bool:
    page = lines[index].page_number
    page_end = index + 1 == len(lines) or lines[index + 1].page_number != page
    return page_end and bool(re.fullmatch(rf"{page}\s*/\s*{lines[-1].page_number}", text))


def bind_statement_years(lines: list[_PdfLine], layout: str) -> list[_PdfLine]:
    """Keep physical lines intact. A page break alone neither opens nor closes a period."""
    texts = [upper(line.text) for line in lines]
    savings = any(SAVINGS_TITLE.match(text) for text in texts)
    if not savings and not layout.endswith("_statement_ptbr"):
        return lines
    declared_periods = [_period(t) for t in texts]
    # Without a declaration, preserve the separate contracts of specialist
    # readers (e.g. account layouts with a dedicated statement context).
    if not savings and not any(declared_periods) and not any(_LABEL.match(t) or _ISSUE.match(t) for t in texts):
        if layout != "generic_statement_ptbr" or not any(t.startswith("EXTRATO") for t in texts):
            return lines
    result = list(lines)
    period = account = None
    posted = False
    conflict = False
    footers = page_footer_indexes(lines)
    for index, text in enumerate(texts):
        if index in footers:
            continue
        line = lines[index]
        if _page_counter(lines, index, text):
            continue
        if identity := _ACCOUNT.match(text):
            if (account and identity[1] != account) or (posted and not account):
                raise PdfFinancialValidationError(
                    "Não foi possível confirmar se os lançamentos são da mesma conta. Confira as contas no extrato.")
            account = identity[1]
        declared = declared_periods[index]
        if declared or _LABEL.match(text):
            if declared != period:
                conflict = not declared or bool(period and not posted)
                period = declared
                posted = False
            elif not declared:
                conflict = True
            continue
        if savings and (title := DAILY_TITLE.fullmatch(text)):
            if conflict:
                raise PdfFinancialValidationError(_ERROR)
            result[index] = replace(line, statement_year=_posting_year(title[1], period))
            continue
        match = match_tabular_date_prefix(text)
        if is_date_only_row(text):
            token = text
        elif match:
            token = match["date"]
            rest = match["rest"].strip()
            if _SUMMARY.match(rest) or (re.match(r"^\d{1,2}:\d{2}\b", rest) and not find_amount_tokens(rest)):
                continue
        else:
            if extract_leading_date_candidate(text) and find_amount_tokens(text):
                raise PdfFinancialValidationError(_ERROR)
            continue
        if conflict and (period or _SHORT.fullmatch(token)):
            raise PdfFinancialValidationError(_ERROR)
        result[index] = replace(line, statement_year=_posting_year(token, period))
        posted = True
    return result


def mark_unscoped_dates(result: PdfParseResult, lines: list[_PdfLine]) -> PdfParseResult:
    """Fragment recognition can be useful for layout selection, never proof of a year."""
    if not result.layout.layout_name.endswith("_statement_ptbr"):
        return result
    if result.parse_metrics.get("selected_parser") not in {"inline", "tabular", "columnar", "grouped", "multiline"}:
        return result
    if any(line.statement_year for line in lines):
        return result
    anchors = {(row.source_page, row.source_line) for row in result.canonical_transactions or ()}
    count = 0
    for index, line in enumerate(lines):
        text = upper(line.text)
        if is_date_only_row(text):
            if _page_counter(lines, index, text):
                continue
            token = text
        elif match := match_tabular_date_prefix(text):
            rest = match["rest"].strip()
            anchored = (line.page_number, line.line_number) in anchors
            if _SUMMARY.match(rest) or not (anchored or find_amount_tokens(rest)):
                continue
            token = match["date"]
        else:
            continue
        if _SHORT.fullmatch(token) or _truncated(token):
            count += 1
    if not count:
        return result
    return replace(result, parse_metrics={**result.parse_metrics, "unconfirmed_statement_year_count": count})


def check_savings_coverage(lines: list[_PdfLine], rows: list[_ParsedTransaction], *,
                           checked_nonpostings: frozenset[tuple[int, int]] = frozenset()) -> None:
    """A corrected year cannot certify an unassigned monetary continuation."""
    if not any(SAVINGS_TITLE.match(upper(line.text)) for line in lines):
        return
    # In a vertical ledger the date, movement and running balance occupy
    # different lines. Its existing column checks own those amounts.
    if not any(match_tabular_date_prefix(line.text) and not is_date_only_row(line.text)
               and find_amount_tokens(line.text) for line in lines):
        return
    assigned = {(row.source_page, row.source_line) for row in rows}
    assigned.update(ref for row in rows for ref in row.source_line_refs)
    for index, line in enumerate(lines):
        text = upper(line.text)
        if (line.page_number, line.line_number) in assigned:
            amounts = find_amount_tokens(text)
            if len(amounts) < 2 or not re.search(r"[A-Z]{2,}", text[amounts[0].end:amounts[-1].start]):
                continue
        prefix = match_tabular_date_prefix(text)
        if _SUMMARY.match(prefix["rest"].strip() if prefix else text):
            continue
        if index and is_amount_only_row(text):
            previous = lines[index - 1]
            if (previous.page_number == line.page_number
                    and (previous.page_number, previous.line_number) in assigned
                    and not find_amount_tokens(previous.text)):
                continue
        if text.startswith("SIMULACAO ") or (line.page_number, line.line_number) in checked_nonpostings:
            continue
        if any(parse_pdf_amount(t.value) for t in find_amount_tokens(text)):
            raise PdfFinancialValidationError(
                "Não foi possível associar todos os valores da poupança aos lançamentos. "
                "Confira as datas e os valores no extrato.")
