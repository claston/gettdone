"""Keep commercial columns out of positional bank amount selection."""
import re
from dataclasses import dataclass, replace

from app.application.errors import PdfFinancialValidationError
from app.application.normalization.pdf_amount_tokens import AMOUNT_VALUE_TOKEN, find_amount_tokens
from app.application.normalization.text import normalize_upper_text
from app.application.parsers.pdf.models import PdfParseResult

VERIFIED_CASH_SECTION = "verified_cash_section_after_sales_exclusion"
SALES_MESSAGE = (
    "Não foi possível distinguir os valores de vendas das movimentações confirmadas em conta. "
    "Para conferir os créditos, consulte o extrato bancário."
)
# Headings may be a single line, several fragments, or one OCR cell per line.
_COLUMN_START = re.compile(
    r"^(?:DATA|DIA|VENDAS?|LIQUIDACAO|PRODUTO|BRUTO|TAXAS?|TARIFAS?|LIQUIDO|VALOR|PREVISAO|RECEBIVE(?:L|IS)|"
    r"BANDEIRA|ADQUIRENTE|MODALIDADE|DESCRICAO|TIPO|STATUS|PARCELAS?|HORA|NSU|OPERADORA|CARTAO|FORMA DE PAGAMENTO)\b"
)
_AMOUNT_COLUMNS = re.compile(r"\b(?:BRUTO|LIQUIDO|TAXAS?|TARIFAS?)(?: (?:VALOR )?(?:BRUTO|LIQUIDO|TAXAS?|TARIFAS?)){2}\b")
_CASH_HEADER = re.compile(
    r"DATA (?:HISTORICO|DESCRICAO|LANCAMENTO) (?:VALOR|CREDITO DEBITO)(?: SALDO)?"
)
_DATE = r"(?:\d{1,2}/\d{1,2}/\d{4}|\d{1,2} [A-Z]{3},? \d{4})"
_SALE_ROW = re.compile(
    rf"(?:(?P<day>{_DATE}) )?(?:\d{{2}}:\d{{2}} )?VENDA (?P<amounts>{AMOUNT_VALUE_TOKEN}(?: {AMOUNT_VALUE_TOKEN}){{0,2}})"
)


@dataclass(frozen=True)
class CashSection:
    pages: list[str]
    excluded: int
    posting_lines: list[tuple[int, int]]


def _labels(line: str) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", normalize_upper_text(line).replace("R$", "")).strip()


def _commercial_columns(labels: str) -> int:
    words = set(labels.split())
    gross_net = words & {"BRUTO", "LIQUIDO"}
    fee = bool(words & {"TAXA", "TAXAS", "TARIFA", "TARIFAS"})
    sale = words & {"VENDA", "VENDAS", "RECEBIVEL", "RECEBIVEIS"}
    settlement = "LIQUIDACAO" in words
    if not gross_net and not fee and "VALOR" not in words:
        return 0
    sale_field = re.search(r"\b(?:DATA|DIA|VALOR) (?:D[AE] )?(?:VENDAS?|RECEBIVEIS)\b", labels)
    # A rate attached to an investment term is not the fee column of a
    # gross/fee/net breakdown. Require adjacent monetary roles in isolation.
    breakdown = len(gross_net) == 2 and ("PRODUTO" in words or fee and _AMOUNT_COLUMNS.search(labels))
    sale_grid = sale and (settlement or "PRODUTO" in words or "A RECEBER" in labels or fee or len(gross_net) == 2)
    forecast = settlement and ("PREVISAO" in words or "PRODUTO" in words)
    if breakdown or sale_field or sale_grid or forecast:
        return (len(gross_net) or int("VALOR" in words)) + int(fee)
    return 0


def _headers(lines):
    start, fragments = 0, []
    bank_heading = False
    for i in range(len(lines) + 1):
        # Settlement windows and fee rates qualify columns. Remove only
        # these units, retaining actual transaction dates and amounts.
        raw = lines[i] if i < len(lines) else ""
        raw = re.sub(r"\bD\s*\+\s*\d{1,3}\b|\b\d{1,3}(?:[.,]\d+)?\s*%", "", raw, flags=re.I)
        labels = _labels(raw)
        if not labels and i < len(lines):
            continue
        cash = _CASH_HEADER.fullmatch(labels)
        if not cash and not re.search(r"\d", labels) and (_COLUMN_START.match(labels) or _commercial_columns(labels)):
            if not fragments:
                start = i
            fragments.append(labels)
            continue
        if fragments:
            heading = " ".join(fragments)
            columns = _commercial_columns(heading)
            # A description between a posting date and its monetary cells is
            # not a column header, even if it describes the pricing of a sale.
            history = (bank_heading and len(fragments) == 1 and start > 0
                       and re.fullmatch(_DATE, normalize_upper_text(lines[start - 1]))
                       and i < len(lines) and re.fullmatch(rf"{AMOUNT_VALUE_TOKEN}(?: {AMOUNT_VALUE_TOKEN})?",
                                                            normalize_upper_text(lines[i])))
            if columns and not history:
                yield start, i, columns, heading
                bank_heading = False
            fragments = []
        if cash:
            bank_heading = True


def has_sales_columns(pages) -> bool:
    return any(next(_headers(page.splitlines()), None) for page in pages if _may_contain_sales(page))


def _may_contain_sales(page: str) -> bool:
    return bool(re.search(r"\b(?:bruto|l[ií]quido|vendas?|receb[ií]ve(?:l|is)|liquida[cç][aã]o)\b", page, re.I))


def _sale_end(page, start, columns, dated):
    # OCR can put the time, the product and each monetary cell on separate
    # lines. A bank posting, another date or a new header cannot match here.
    for end in range(start + 1, min(len(page), start + 2 + columns) + 1):
        row = _SALE_ROW.fullmatch(normalize_upper_text(" ".join(page[start:end])))
        if row and (dated or row["day"]) and len(find_amount_tokens(row["amounts"])) == columns:
            return end
    raise PdfFinancialValidationError(SALES_MESSAGE)


def _operation_section(pages, lines):
    # A typed operation can have a gross/fee/net breakdown of its own. Only
    # the dedicated reader can establish the reference and type of each row.
    starts = []
    amounts = 0
    for p, page in enumerate(lines, 1):
        for i, raw in enumerate(page, 1):
            if re.match(r"^\s*\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}", raw):
                starts.append((p, i))
            if find_amount_tokens(raw):
                amounts += 1
    if not starts or len(starts) != amounts:
        raise PdfFinancialValidationError(SALES_MESSAGE)
    return CashSection(pages, 0, starts)


def separate_sales(pages: list[str]) -> CashSection | None:
    """Only exclude rows we can positively attribute to an independent sales grid.

    Preserve physical line offsets. Never drop a tail of unknown extent or let
    an undelimited continuation inherit the sales date as a posting date.
    """
    headers = {(p, start): (end, columns, heading) for p, page in enumerate(pages) if _may_contain_sales(page)
               for start, end, columns, heading in _headers(page.splitlines())}
    if not headers:
        return None
    lines = [page.splitlines() for page in pages]
    if all("CODIGO DA TRANSACAO" in h and "TIPO DA TRANSACAO" in h for _, _, h in headers.values()):
        return _operation_section(pages, lines)
    excluded, postings = 0, []
    in_sales = in_cash = dated = False
    for p, page in enumerate(lines):
        for i, raw in enumerate(page):
            if not raw.strip():
                continue
            if (p, i) in headers:
                end, columns, heading = headers[p, i]
                if "SALDO" in heading.split():
                    raise PdfFinancialValidationError(SALES_MESSAGE)
                page[i:end] = [""] * (end - i)
                in_sales, in_cash, dated = True, False, False
                continue
            if _CASH_HEADER.fullmatch(_labels(raw)):
                in_sales, in_cash = False, True
                continue
            if in_sales:
                text = normalize_upper_text(raw)
                end = i + 1
                if not re.fullmatch(_DATE, text):
                    end = _sale_end(page, i, columns, dated)
                    excluded += 1
                dated = True
                page[i:end] = [""] * (end - i)
            elif find_amount_tokens(raw):
                if not in_cash:
                    raise PdfFinancialValidationError(SALES_MESSAGE)
                postings.append((p + 1, i + 1))
    if not postings or not excluded:
        raise PdfFinancialValidationError(SALES_MESSAGE)
    return CashSection(["\n".join(page) for page in lines], excluded, postings)


def verify_cash_section(section: CashSection, result: PdfParseResult) -> PdfParseResult:
    if [(t.source_page, t.source_line) for t in result.canonical_transactions or ()] != section.posting_lines:
        raise PdfFinancialValidationError(SALES_MESSAGE)
    if not section.excluded:
        for t in result.canonical_transactions:
            if not t.external_reference_id or not re.match(
                r"^(?:SAQUE|TRANSFERENCIA|PAGAMENTO|ESTORNO DE VENDA|DEPOSITO|CREDITO EM CONTA)\b",
                normalize_upper_text(t.description),
            ):
                raise PdfFinancialValidationError(SALES_MESSAGE)
        return result
    return replace(result, parse_metrics={
        **result.parse_metrics,
        "non_cash_entries_excluded": result.parse_metrics.get("non_cash_entries_excluded", 0) + section.excluded,
        "sales_rows_excluded_count": section.excluded,
        "parser_selection_reason": VERIFIED_CASH_SECTION,
        "export_recommendation": "review_recommended",
    })
