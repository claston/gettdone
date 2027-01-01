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
_LABEL = re.compile(r"^(?:EXTRATO\b.*?\s+)?(?:PERIODOS?(?: DO EXTRATO| DOS LANCAMENTOS)?|COMPETENCIA|MES (?:DE )?REFERENCIA)\b"
                    r"\s*[:\-]?\s*(?:DE\s+)?(.*)$")
SAVINGS_TITLE = re.compile(r"^(?:CONTA (?:DE )?POUPANCA|(?:ITAU )?EXTRATO (?:D[AE] )?POUPANCA)\b")
DAILY_TITLE = re.compile(r"LANCAMENTOS DO DIA\s*:?\s*(\d{1,2}/\d{1,2}(?:/\d{2,4})?)")
_TITLE = re.compile(r"^(?:(?:ITAU )?EXTRATO (?:DE |DA )?(?:POUPANCA|CONTA CORRENTE|MENSAL)|CONTA (?:DE )?POUPANCA|MOVIMENTOS|RESUMO)"
                    r"\s*[-:]?\s+")
_SHORT = re.compile(rf"\d{{1,2}}(?:\s*[/.-]\s*(?:\d{{1,2}}|{MONTH_PATTERN})|\s+(?:{MONTH_PATTERN})"
                    rf"|\s+DE\s+(?:{'|'.join(FULL_MONTH_TO_NUMBER)}))")
_SUMMARY = re.compile(r"^(?:SALDO\b|TOTAL (?:DE )?(?:CREDITOS|DEBITOS|ENTRADAS|SAIDAS)\b)")
_ISSUE = re.compile(r"^(?:(?:DATA (?:DE )?)?(?:EMISSAO|IMPRESSAO)|EMITIDO EM|IMPRESSO EM|DATA E HORA)\b")
_ACCOUNT = re.compile(r"^(?:AGENCIA\s*[:.]?\s*[\d.-]+\s+)?CONTA(?: CORRENTE| POUPANCA)?\s*[:.]?\s*([\d.-]+)\b")
_ERROR = ("Não foi possível confirmar a data de todos os lançamentos. "
          "Confira o período do extrato e o ano das movimentações.")
Period = tuple[date, date]


_LONG_DAY = rf"\d{{1,2}} DE (?:{'|'.join(FULL_MONTH_TO_NUMBER)}) DE \d{{4}}"
_LONG_RANGE = re.compile(rf"({_LONG_DAY}) (?:A|ATE|[-–]) ({_LONG_DAY})")
# Some PDFs omit the space before both field labels. Require the account
# preamble and field delimiters when there is no word boundary.
_ACCOUNT_PERIOD = re.compile(
    r"(?:COOPERATIVA|COOP\.).{0,80}?(?:\bCONTA\b|CONTA:).{0,80}?"
    r"((?:\bPERIODO\b|PERIODO:).*)"
)
_SECTION = re.compile(r"^(?:EXTRATO|MOVIMENTACAO|CONTA CORRENTE|CONTA POUPANCA|RESUMO)\b")


def _period(text: str) -> Period | None:
    # Missing accent glyphs do not erase two intact, explicitly labelled dates.
    if title := re.fullmatch(r"LAN[C\ufffd]AMENTOS (?:DO )?PER[I\ufffd]ODO: (.+)", text):
        text = "PERIODO: " + title[1].replace(" AT\ufffd ", " A ")
    if text.startswith("EXTRATO DE ") and text[11:12].isdigit():
        text = "PERIODO " + text[11:]
    if wrapped := re.fullmatch(r"\((PERIODO\b.+)\)", text):
        text = wrapped[1]
    if embedded := _ACCOUNT_PERIOD.fullmatch(text):
        text = embedded[1]
    label = _LABEL.match(text)
    if label:
        value = label[1]
        if short := re.fullmatch(r"(\d{2}/\d{2}/\d{2}) (?:A|ATE|[-–]) (\d{2}/\d{2}/\d{2})", value):
            value = " A ".join(day[:-2] + "20" + day[-2:] for day in short.groups())
        if span := _LONG_RANGE.fullmatch(value):
            try:
                start, end = (date.fromisoformat(parse_statement_date(part, None)) for part in span.groups())
            except InvalidFileContentError:
                return None
            return (start, end) if start <= end else None
        period = statement_period_from_text("PERIODO: " + re.sub(r"\bATE\b", "A", value))
        if period:
            return date.fromisoformat(period["start_date"]), date.fromisoformat(period["end_date"])
    else:
        value = _TITLE.sub("", text)
    if re.fullmatch(r"\d{2}/\d{2}/\d{4} (?:A|ATE) \d{2}/\d{2}/\d{4}", text):
        return _period("PERIODO " + text)
    if header := re.fullmatch(r".{0,40}\b(?:AGENCIA CONTA NOME|EXTRATO MENSAL(?: CONTA CORRENTE)?) (.+?)"
                              r"(?: MOVIMENTACAO\b.*)?", text):
        value = header[1]
    month = _MONTH.fullmatch(value)
    if month:
        number = int(month[1]) if month[1].isdigit() else _MONTHS[month[1]]
        year = int(month[2])
        if 1 <= number <= 12 and 1900 <= year <= 2100:
            return date(year, number, 1), date(year, number, calendar.monthrange(year, number)[1])
    return None


def statement_periods(texts: list[str], pages: list[int] | None = None) -> list[Period | None]:
    """Reassemble a wrapped heading on its own page, never across a posting."""
    periods = [_period(text) for text in texts]
    # Extraction by column can separate an account's printed period from
    # its label. Match a single complete range on that page, never a timestamp.
    for i, text in enumerate(texts):
        field = _ACCOUNT_PERIOD.fullmatch(text)
        if not field or field[1].rstrip(" :") != "PERIODO":
            continue
        candidates = [j for j, item in enumerate(texts) if j > i and (not pages or pages[j] == pages[i])
                      and re.fullmatch(r"\d{2}/\d{2}/\d{4} [-–] \d{2}/\d{2}/\d{4}", item)]
        if len(candidates) == 1:
            periods[i] = _period("PERIODO " + texts[candidates[0]])
    for i, text in enumerate(texts[:-1]):
        if periods[i] or not (_LABEL.match(text) or _TITLE.match(text)
                              or re.fullmatch(rf"(?:{'|'.join(_MONTHS)})\s*(?:[/\-]|DE)?", text)):
            continue
        joined = text
        for j in range(i + 1, min(i + 3, len(texts))):
            if pages and pages[i] != pages[j]:
                break
            joined += " " + texts[j]
            if period := _period(joined):
                periods[i] = period
                break
    # The transaction range is tied to the dated invoice, even if December
    # belongs to the preceding civil year. An issue date alone is insufficient.
    for i, text in enumerate(texts):
        if i and (span := _CYCLE.fullmatch(text)) and (invoice := _INVOICE.match(texts[i - 1])):
            if pages and pages[i - 1] != pages[i]:
                continue
            try:
                end = date(int(invoice[2]), MONTH_TO_NUMBER[span[4]], int(span[3]))
                if end.month != MONTH_TO_NUMBER[invoice[1]]:
                    continue
                month = MONTH_TO_NUMBER[span[2]]
                start = date(end.year - (month > end.month), month, int(span[1]))
            except ValueError:
                continue
            if start <= end:
                periods[i] = start, end
    # Once the table has started, a bare month in a continuation or
    # administrative field is not a new declaration of scope.
    body = False
    for i, text in enumerate(texts):
        if _SECTION.match(text):
            body = False
        if periods[i] and (_MONTH.fullmatch(text) or re.fullmatch(r"[A-Z]+ *[/\-]?", text)):
            previous = texts[i - 1] if i else ""
            if body or (i and not (_SECTION.match(previous) or _TITLE.match(previous) or periods[i - 1])):
                periods[i] = None
        if text.startswith("DATA ") or match_tabular_date_prefix(text) and find_amount_tokens(text):
            body = True
    return periods


_CYCLE = re.compile(rf"TRANSACOES DE (\d{{1,2}}) ({MONTH_PATTERN}) A (\d{{1,2}}) ({MONTH_PATTERN})")
_INVOICE = re.compile(rf"FATURA \d{{1,2}} ({MONTH_PATTERN}) (\d{{4}})\b")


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


def bind_statement_years(lines: list[_PdfLine], layout: str, *, selected: set[tuple[int, int]] | None = None) -> list[_PdfLine]:
    """Keep physical lines intact. A page break alone neither opens nor closes a period."""
    texts = [upper(line.text) for line in lines]
    savings = any(SAVINGS_TITLE.match(text) for text in texts)
    declared_periods = statement_periods(texts, [line.page_number for line in lines])
    specialist = not savings and not layout.endswith("_statement_ptbr")
    if specialist and not any(declared_periods):
        return lines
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
        if _page_counter(lines, index, text) or (_MONTH.fullmatch(text) and not declared_periods[index]):
            continue
        if not specialist and (identity := _ACCOUNT.match(text)):
            if (account and identity[1] != account) or (posted and not account):
                raise PdfFinancialValidationError(
                    "Não foi possível confirmar se os lançamentos são da mesma conta. Confira as contas no extrato.")
            account = identity[1]
        declared = declared_periods[index]
        if specialist and posted and re.fullmatch(r"PERIODO \d{2}/\d{2} A \d{2}/\d{2}/\d{2}", text):
            # A prior billing interval printed as a continuation of the memo.
            continue
        if declared or _LABEL.match(text):
            if declared != period:
                conflict = not declared or bool(period and not posted)
                period = declared
                posted = False
            elif not declared:
                conflict = True
            continue
        if selected is not None and (line.page_number, line.line_number) not in selected:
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
            if not specialist and extract_leading_date_candidate(text) and find_amount_tokens(text):
                raise PdfFinancialValidationError(_ERROR)
            continue
        if specialist:
            # Split controls and installment fractions are not posting dates.
            if is_date_only_row(text) and index + 1 < len(texts) and (
                    _SUMMARY.match(texts[index + 1]) or is_amount_only_row(texts[index + 1])):
                continue
            if not _SHORT.fullmatch(token):
                posted = True
                continue
            if not period and not conflict:
                raise PdfFinancialValidationError(_ERROR)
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
