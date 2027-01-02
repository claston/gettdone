import re
from collections.abc import Callable
from datetime import datetime
from itertools import chain, islice

from app.application.errors import InvalidFileContentError
from app.application.models import NormalizedTransaction
from app.application.parsers.column_mapping import (
    FIELD_ALIASES,
    REQUIRED_FIELDS,
    _score_header_for_field,
    resolve_sheet_field_map,
)
from app.application.parsers.csv import DATE_FORMATS
from app.application.parsers.posting_authority import PostingTable, check_statement_preamble
from app.application.parsers.tabular_amount import TabularAmounts
from app.application.xlsx_safety import check_xlsx_deadline, iter_bounded_xlsx_rows, open_bounded_xlsx

_HEADER_SCAN_LIMIT = 20


def parse_xlsx_transactions(raw_bytes: bytes, *, metrics=None) -> list[NormalizedTransaction]:
    transactions, _field_map = parse_xlsx_transactions_with_mapping(raw_bytes=raw_bytes, metrics=metrics)
    return transactions


def parse_xlsx_transactions_with_mapping(
    raw_bytes: bytes,
    resolver: Callable[[list[str]], dict[str, str]] | None = None,
    required_fields: set[str] | None = None,
    amount_resolver: Callable[[list[object], list[str], dict[str, str]], float] | None = None,
    *, metrics: dict | None = None,
) -> tuple[list[NormalizedTransaction], dict[str, str]]:
    field_resolver = resolver or resolve_sheet_field_map
    required = required_fields or REQUIRED_FIELDS
    transactions: list[NormalizedTransaction] = []
    amounts = TabularAmounts()
    with open_bounded_xlsx(raw_bytes) as (workbook, deadline):
        iterator = iter_bounded_xlsx_rows(workbook, deadline)
        preview_cells = list(islice(iterator, _HEADER_SCAN_LIMIT))
        preview = [[cell.value for cell in row] for row in preview_cells]
        header_row_index, fieldnames, field_map = _locate_header_row(preview, field_resolver, required)
        check_statement_preamble(preview[:header_row_index])
        table = PostingTable(fieldnames, field_map)
        document_column = fieldnames.index(field_map["document_number"]) if "document_number" in field_map else None
        for line, cells in enumerate(chain(preview_cells[header_row_index + 1:], iterator), header_row_index + 2):
            check_xlsx_deadline(deadline)
            row_values = [cell.value for cell in cells]
            if not row_values or all(item is None or str(item).strip() == "" for item in row_values):
                continue
            fields = {key: _extract_value(row_values, fieldnames, header) for key, header in field_map.items()}
            if not table.includes(row_values):
                amounts.observe_excluded(fields)
                continue
            date = table.posting_date(row_values, _parse_date)
            description_raw = _require_value(row_values, fieldnames, field_map["description"], "description")
            if amount_resolver:
                fields["amount"] = amount_resolver(row_values, fieldnames, field_map)
            amount, txn_type = amounts.resolve(fields)
            document = _document_number(cells[document_column]) if document_column is not None and document_column < len(cells) else None
            transactions.append(NormalizedTransaction(
                date=date, description=str(description_raw).strip(), amount=amount,
                type=txn_type, document_number=document, source_line=line if table.columns else None,
            ))

    table.report(transactions, metrics)
    if not transactions:
        raise InvalidFileContentError("XLSX does not contain transaction rows.")
    return transactions, field_map


def _document_number(cell) -> str | None:
    value = cell.value
    if value is None:
        return None
    # Only explicit integer zero-fill masks supply leading zero evidence.
    # Financial cells and other numeric/date/display formats remain untouched.
    if (isinstance(value, (int, float)) and not isinstance(value, bool) and value == int(value)
            and re.fullmatch(r"0+", cell.number_format or "")):
        return str(int(value)).zfill(len(cell.number_format))
    return str(value).strip() or None


def _locate_header_row(
    rows: list[list[object]],
    field_resolver: Callable[[list[str]], dict[str, str]],
    required: set[str],
) -> tuple[int, list[str], dict[str, str]]:
    best_candidate: tuple[int, list[str], dict[str, str], int] | None = None
    first_error: InvalidFileContentError | None = None
    date_columns: set[int] = set()

    for row_index, raw_row in enumerate(rows[:_HEADER_SCAN_LIMIT]):
        fieldnames = [str(item).strip() if item is not None else "" for item in raw_row]
        if not any(fieldnames):
            continue

        # Later headers may improve a preamble score, never skip postings
        # under an earlier table (even if its amount columns were ambiguous).
        if any(i < len(raw_row) and _is_transaction_date(raw_row[i]) for i in date_columns):
            break
        if any(_score_header_for_field(h, FIELD_ALIASES["description"], "description") for h in fieldnames):
            date_columns.update(i for i, h in enumerate(fieldnames)
                                if _score_header_for_field(h, FIELD_ALIASES["date"], "date") >= 80)

        try:
            field_map = field_resolver(fieldnames)
        except InvalidFileContentError as exc:
            if first_error is None:
                first_error = exc
            continue

        missing = required - set(field_map)
        # The converter exports separate columns. TabularAmounts verifies each
        # row, including zero placeholders and contradictory explicit signs.
        split = (field_resolver is resolve_sheet_field_map and required is REQUIRED_FIELDS
                 and missing == {"amount"} and {"credit", "debit"} <= field_map.keys())
        if missing and not split:
            continue

        score = _score_header_row(field_map)
        candidate = (row_index, fieldnames, field_map, score)
        if best_candidate is None or score > best_candidate[3]:
            best_candidate = candidate

    if best_candidate is None:
        if first_error is not None:
            raise first_error
        raise InvalidFileContentError("XLSX does not contain headers.")

    return best_candidate[0], best_candidate[1], best_candidate[2]


def _is_transaction_date(value: object) -> bool:
    try:
        _parse_date(value)
    except InvalidFileContentError:
        return False
    return True


def _score_header_row(field_map: dict[str, str]) -> int:
    score = 0
    for canonical in REQUIRED_FIELDS:
        raw_header = field_map.get(canonical, "")
        score += _score_header_for_field(raw_header, FIELD_ALIASES[canonical], canonical)
    return score


def _require_value(row_values: list[object], headers: list[str], mapped_header: str, field_name: str) -> object:
    value = _extract_value(row_values, headers, mapped_header)
    if value is None or str(value).strip() == "":
        raise InvalidFileContentError(f"XLSX row has empty '{field_name}' value.")
    return value


def _extract_value(row_values: list[object], headers: list[str], mapped_header: str) -> object | None:
    try:
        index = headers.index(mapped_header)
    except ValueError as exc:
        raise InvalidFileContentError("XLSX header mapping became inconsistent.") from exc
    if index >= len(row_values):
        return None
    return row_values[index]


def _parse_date(raw: object) -> str:
    if isinstance(raw, datetime):
        return raw.strftime("%Y-%m-%d")

    value = str(raw).strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue

    if len(value) >= 10:
        try:
            return datetime.fromisoformat(value[:10]).strftime("%Y-%m-%d")
        except ValueError:
            pass
    raise InvalidFileContentError(f"Invalid date value: {raw!r}.")
