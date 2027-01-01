import re
import unicodedata
from collections import deque
from dataclasses import dataclass

from app.application.document_extraction_models import RawDocumentExtraction
from app.application.errors import InvalidFileContentError
from app.application.models import CanonicalTransaction, NormalizedTransaction
from app.application.normalization.ocr_numeric_separators import normalize_ocr_numeric_separators
from app.application.normalization.pdf_amount_tokens import find_amount_tokens, parse_pdf_amount
from app.application.normalization.pdf_row_date_rules import parse_row_date
from app.application.normalization.pdf_row_match_rules import is_date_only_row, match_tabular_date_prefix
from app.application.normalization.text import normalize_upper_text
from app.application.parsers.pdf.monetary_geometry import check_table_geometry, physical_rows
from app.application.parsers.pdf.statement_columns import (
    TYPE_AFTER_AMOUNT,
    StatementColumns,
    ambiguous,
    checked_value,
    direction_for_type,
    directional_value,
    is_statement_control,
    pending_section,
    posting_sign_agrees,
    section_state,
    single_sign,
    statement_header,
)
from app.application.parsers.pdf.statement_year import _period, posting_date
from app.application.source_regions import evidence_regions


@dataclass(frozen=True)
class TextractTransactionExtractionResult:
    transactions: list[NormalizedTransaction]
    canonical_transactions: list[CanonicalTransaction]
    extracted_text: str
    parse_metrics: dict[str, int | float | str]


def adapt_textract_extraction_to_transactions(extraction: RawDocumentExtraction) -> TextractTransactionExtractionResult:
    from app.application.parsers.pdf.period_signed_tables import is_two_date_statement

    if is_two_date_statement("\n".join(line.text for p in extraction.pages for line in p.lines)):
        raise ambiguous(extraction.pages[0].page_number)
    for page in extraction.pages:
        check_table_geometry(page)
    canonical, confirmed = _from_header_tables(extraction)
    parser = "textract_table"
    if not canonical:
        canonical = _from_table_rows(extraction)
        parser = "textract_table_row"
    if not canonical:
        canonical = _from_line_windows(extraction)
        parser = "textract_line_window"
    if not canonical:
        raise InvalidFileContentError("Nao foi possivel extrair transacoes do OCR para revisao.")

    transactions = [
        NormalizedTransaction(
            date=item.date,
            description=item.description,
            amount=item.amount,
            type=item.type,
            confirmed_posting=index in confirmed,
        )
        for index, item in enumerate(canonical)
    ]
    extracted_text = "\n".join(
        line.text
        for page in extraction.pages
        for line in sorted(page.lines, key=lambda value: value.line_index)
        if line.text
    )
    return TextractTransactionExtractionResult(
        transactions=transactions,
        canonical_transactions=canonical,
        extracted_text=extracted_text,
        parse_metrics={
            "selected_parser": parser,
            "transaction_count": len(canonical),
        },
    )


def _table_columns(header: list[str]) -> StatementColumns | None:
    text = " ".join(header)
    if normalize_upper_text(text) in TYPE_AFTER_AMOUNT:
        return StatementColumns(("amount",), (), typed=True, type_after_amount=True)
    return statement_header(text)


def _sections_for_rows(extraction: RawDocumentExtraction) -> deque[tuple[int, str, bool]] | None:
    """A table has no section title. Require ordered agreement with dated OCR lines."""
    if not any(pending_section(normalize_upper_text(line.text)) for page in extraction.pages for line in page.lines):
        return None
    if not any(table.rows and _table_columns([cell.text for cell in table.rows[0]])
               for page in extraction.pages for table in page.tables):
        return None
    pending = False
    source = deque()
    for page in extraction.pages:
        for line in sorted(page.lines, key=lambda item: item.line_index):
            text = normalize_upper_text(line.text)
            pending = section_state(text, pending, page.page_number)
            if match_tabular_date_prefix(text) or is_date_only_row(text):
                source.append((page.page_number, text, pending))
    return source


_DECLARATION = re.compile(r"^(?:PERIODO|COMPETENCIA|MES (?:DE )?REFERENCIA)\b")


def _ocr_heading(text, page):
    period = _period(text)
    if not period or find_amount_tokens(text) or len(_DATE.findall(text)) > 2:
        raise ambiguous(page)
    return period


def _page_heading(page):
    """Only one separate field above a single grid can supply its short dates."""
    if len(page.tables) != 1:
        return None
    headings = [line for line in page.lines if _DECLARATION.match(normalize_upper_text(line.text))]
    if len(headings) != 1:
        return None
    field = headings[0]
    tops = [c.bbox["top"] for row in page.tables[0].rows for c in row if c.bbox]
    if not tops or not field.bbox or field.bbox["top"] + field.bbox["height"] > min(tops):
        return None
    return _ocr_heading(normalize_upper_text(field.text), page.page_number)


def _ocr_day(raw, period):
    if raw.count("/") == 1:
        return posting_date(raw, period)
    return parse_row_date(raw, fallback_year=None)


def _from_header_tables(extraction: RawDocumentExtraction) -> tuple[list[CanonicalTransaction], set[int]]:
    rows: list[CanonicalTransaction] = []
    confirmed: set[int] = set()
    recognized_page = None
    sections = _sections_for_rows(extraction)
    for page in extraction.pages:
        period = _page_heading(page)
        for table in page.tables:
            if len(table.rows) < 2:
                continue
            header = [cell.text for cell in table.rows[0]]
            columns = _table_columns(header)
            if columns:
                recognized_page = page.page_number
                if len(header) != 4 + int(columns.document):
                    raise ambiguous(page.page_number)
            mapping = _resolve_header_mapping(header)
            if mapping is None:
                continue
            recognized_page = page.page_number
            for row_index, row in enumerate(table.rows[1:], start=2):
                if len(row) != len(header):
                    raise ambiguous(page.page_number)
                date_raw = row[mapping["date"] - 1].text.strip()
                description = row[mapping["description"] - 1].text.strip()
                if sections is not None and date_raw:
                    text = normalize_upper_text(" ".join(cell.text for cell in row))
                    if not sections or sections[0][:2] != (page.page_number, text):
                        raise ambiguous(page.page_number)
                    if sections.popleft()[2]:
                        continue
                if is_statement_control(description):
                    continue
                if not date_raw or not description:
                    if any(cell.text.strip() for cell in row):
                        raise ambiguous(page.page_number)
                    continue
                for role in ("amount", "credit", "debit"):
                    raw = _optional_cell(row, mapping, role)
                    if raw and not single_sign(raw):
                        raise ambiguous(page.page_number)
                if columns and columns.typed:
                    kind = row[mapping["type"] - 1].text.strip()
                    direction = direction_for_type(kind, page.page_number)
                    description = f"{kind} {description}"
                    amount = directional_value(row[mapping["amount"] - 1].text, direction, page.page_number)
                elif columns and "credit" in columns.roles:
                    fields = [(role, _optional_cell(row, mapping, role)) for role in columns.roles]
                    present = [(role, raw) for role, raw in fields if raw]
                    if len(present) == 2:
                        present = [(role, raw) for role, raw in present if checked_value(raw, page.page_number)]
                    if len(present) != 1:
                        raise ambiguous(page.page_number)
                    direction, raw = present[0]
                    amount = directional_value(raw, direction, page.page_number)
                else:
                    amount = _resolve_amount_from_row(row, mapping, page.page_number)
                if amount is None:
                    raise ambiguous(page.page_number)
                if columns and (columns.typed or "credit" in columns.roles):
                    confirmed.add(len(rows))
                rows.append(
                    CanonicalTransaction(
                        date=_ocr_day(date_raw, period),
                        description=description,
                        amount=amount,
                        type="inflow" if amount >= 0 else "outflow",
                        source_page=page.page_number,
                        source_line=row_index,
                        source_parser="textract_table",
                        running_balance=_resolve_balance(row, mapping),
                        external_reference_id=_optional_cell(row, mapping, "document"),
                        warnings=[],
                        confidence=_row_confidence(row),
                        source_regions=evidence_regions(page.page_number, row, words=page.words),
                    )
                )
    if sections:
        raise ambiguous(sections[0][0])
    if recognized_page is not None and not rows:
        # An empty ledger cannot be reopened by the unlabeled-row fallback.
        raise ambiguous(recognized_page)
    return rows, confirmed


_DATE = re.compile(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b")
_BARRIER = re.compile(r"\b(?:SA[L1I]DO|LIMITE|TOTAL|POSICAO|AGENDAMENTOS?|CONTA|AGENCIA|PERIODO|LANCAMENTOS FUTUROS)\b")


def _single_amount(text, page):
    """Unlabelled evidence cannot distinguish multiple financial columns."""
    tokens = find_amount_tokens(text)
    if len(tokens) != 1 or len(_DATE.findall(text)) != 1:
        raise ambiguous(page)
    token = tokens[0]
    before = normalize_upper_text(text[:token.start])
    label = _DATE.sub("", before).strip()
    if (text[token.end:].strip() or _BARRIER.search(before) or re.search(r"[$?+\-−]$|\d[.,]\d", before)
            or re.search(r"(?:^|\s)[+\-−]?R[S5?]$", label)
            or not re.search(r"[A-Z]", label) or not posting_sign_agrees(label, token.value)):
        raise ambiguous(page)
    return checked_value(token.value, page)


def _from_table_rows(extraction: RawDocumentExtraction) -> list[CanonicalTransaction]:
    rows: list[CanonicalTransaction] = []
    for page in extraction.pages:
        period = _page_heading(page)
        for table in page.tables:
            for row_index, row in enumerate(table.rows, start=1):
                text = " ".join(cell.text.strip() for cell in row if cell.text.strip())
                dates = _DATE.findall(text)
                if not dates:
                    continue
                amount = _single_amount(text, page.page_number)
                rows.append(
                    CanonicalTransaction(
                        date=_ocr_day(dates[0], period),
                        description=text,
                        amount=amount,
                        type="inflow" if amount >= 0 else "outflow",
                        source_page=page.page_number,
                        source_line=row_index,
                        source_parser="textract_table_row",
                        warnings=["textract_table_row_candidate", "textract_layout_inferred"],
                        confidence=_row_confidence(row),
                        source_regions=evidence_regions(page.page_number, row, words=page.words),
                    )
                )
    return rows


def _from_line_windows(extraction: RawDocumentExtraction) -> list[CanonicalTransaction]:
    rows: list[CanonicalTransaction] = []
    for page in extraction.pages:
        period = None
        posted = False
        lines = sorted(page.lines, key=lambda value: value.line_index)
        if any(pending_section(normalize_upper_text(c.text)) or
               re.match(r"AGENDAMENTOS?|TRANSACOES PENDENTES", normalize_upper_text(c.text)) for c in lines):
            raise ambiguous(page.page_number)
        bands = physical_rows(page, two_dates=False)
        if bands:
            lines = [c for band in bands for c in band]
        physical = {band[0].id: band for band in bands or ()}
        index = 0
        while index < len(lines):
            current = lines[index]
            text = normalize_upper_text(current.text)
            if _DECLARATION.match(text):
                declared = _ocr_heading(text, page.page_number)
                if len(physical.get(current.id, ())) > 1 or (period and period != declared and not posted):
                    raise ambiguous(page.page_number)
                period, posted = declared, False
                index += 1
                continue
            dates = _DATE.findall(current.text)
            if not dates:
                if find_amount_tokens(current.text) and (bands or rows):
                    raise ambiguous(page.page_number)
                index += 1
                continue
            window = physical.get(current.id, [current])
            for next_line in (() if bands else lines[index + 1 : index + 5]):
                joined = " ".join(item.text for item in window)
                if find_amount_tokens(joined):
                    break
                label = normalize_upper_text(next_line.text)
                if _DATE.search(next_line.text) or _BARRIER.search(label) or _DECLARATION.match(label):
                    raise ambiguous(page.page_number)
                window.append(next_line)
            joined = " ".join(item.text for item in window).strip()
            amount = _single_amount(joined, page.page_number)
            confidence_values = [line.confidence for line in window if isinstance(line.confidence, float)]
            rows.append(
                CanonicalTransaction(
                    date=_ocr_day(dates[0], period),
                    description=joined,
                    amount=amount,
                    type="inflow" if amount >= 0 else "outflow",
                    source_page=page.page_number,
                    source_line=current.line_index,
                    source_parser="textract_line_window",
                    warnings=["textract_line_window_candidate", "manual_review_recommended"],
                    confidence=round(sum(confidence_values) / len(confidence_values), 3) if confidence_values else None,
                    source_regions=evidence_regions(page.page_number, window, words=page.words),
                )
            )
            posted = True
            index += len(window)
    return rows


def _resolve_header_mapping(header: list[str]) -> dict[str, int] | None:
    normalized = [_normalize_header(value) for value in header]
    if sum("data" in value for value in normalized) > 1:
        return None
    columns = _table_columns(header)
    if columns and columns.typed and len(header) == 4:
        if columns.type_after_amount:
            return {"date": 1, "description": 2, "amount": 3, "type": 4}
        kind, memo = (3, 2) if columns.type_last else (2, 3)
        return {"date": 1, "type": kind, "description": memo, "amount": 4}
    if columns and "credit" in columns.roles and len(header) == 4:
        return {"date": 1, "description": 2, columns.roles[0]: 3, columns.roles[1]: 4}

    def _find(*needles: str) -> int | None:
        for index, value in enumerate(normalized, start=1):
            if any(needle in value for needle in needles):
                return index
        return None

    date_col = _find("data")
    description_col = _find("descricao", "historico", "lancamento")
    credit_col = _find("credito")
    debit_col = _find("debito")
    amount_col = _find("valor")
    if date_col is None or description_col is None:
        return None
    if credit_col is None and debit_col is None and amount_col is None:
        return None
    mapping: dict[str, int] = {"date": date_col, "description": description_col}
    if credit_col is not None:
        mapping["credit"] = credit_col
    if debit_col is not None:
        mapping["debit"] = debit_col
    if amount_col is not None:
        mapping["amount"] = amount_col
    balance_col = _find("saldo")
    document_col = _find("doc", "dcto", "documento")
    if balance_col is not None:
        mapping["balance"] = balance_col
    if document_col is not None:
        mapping["document"] = document_col
    return mapping


def _resolve_amount_from_row(row, mapping: dict[str, int], page: int) -> float | None:
    if "credit" in mapping or "debit" in mapping:
        present = [(role, _optional_cell(row, mapping, role)) for role in ("credit", "debit")]
        values = [directional_value(raw, role, page) for role, raw in present if raw]
        nonzero = [v for v in values if v]
        if len(nonzero) > 1:
            return None
        return nonzero[0] if nonzero else 0 if values else None
    if "amount" in mapping:
        raw = row[mapping["amount"] - 1].text.strip()
        if raw:
            return checked_value(normalize_ocr_numeric_separators(raw), page)
    return None


def _resolve_balance(row, mapping: dict[str, int]) -> float | None:
    if "balance" not in mapping:
        return None
    value = row[mapping["balance"] - 1].text.strip()
    if not value:
        return None
    return parse_pdf_amount(value)


def _optional_cell(row, mapping: dict[str, int], field: str) -> str | None:
    if field not in mapping:
        return None
    value = row[mapping[field] - 1].text.strip()
    return value or None


def _row_confidence(row) -> float | None:
    values = [cell.confidence for cell in row if isinstance(cell.confidence, float)]
    if not values:
        return None
    return round(sum(values) / len(values), 3)


def _normalize_header(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", str(value or "").strip().lower())
    return "".join(char for char in normalized if not unicodedata.combining(char))
