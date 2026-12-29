from pathlib import Path

from app.application.errors import InvalidFileContentError, UnsupportedFileTypeError
from app.application.models import NormalizedTransaction
from app.application.parsers.column_mapping import resolve_sheet_field_map
from app.application.parsers.csv import parse_csv_transactions_with_mapping
from app.application.parsers.xlsx import parse_xlsx_transactions_with_mapping

_SHEET_ALLOWED_EXTENSIONS = {"csv", "xlsx"}


class ParsedOperationalSheet:
    def __init__(self, rows: list[NormalizedTransaction], mapping_detected: dict[str, str]) -> None:
        self.rows = rows
        self.mapping_detected = mapping_detected


def parse_operational_sheet_rows(filename: str, raw_bytes: bytes) -> ParsedOperationalSheet:
    extension = Path(filename).suffix.lower().lstrip(".")
    if extension not in _SHEET_ALLOWED_EXTENSIONS:
        raise UnsupportedFileTypeError

    if extension == "csv":
        rows, field_map = parse_csv_transactions_with_mapping(
            raw_bytes=raw_bytes,
            resolver=resolve_sheet_field_map,
            required_fields={"date", "description"},
        )
        return ParsedOperationalSheet(rows=rows, mapping_detected=_required_mapping_view(field_map))

    if extension == "xlsx":
        rows, field_map = parse_xlsx_transactions_with_mapping(
            raw_bytes=raw_bytes,
            resolver=resolve_sheet_field_map,
            required_fields={"date", "description"},
        )
        return ParsedOperationalSheet(rows=rows, mapping_detected=_required_mapping_view(field_map))

    raise InvalidFileContentError("Unsupported operational sheet content.")


def _required_mapping_view(field_map: dict[str, str]) -> dict[str, str]:
    amount_source = field_map.get("amount", "").strip()
    if not amount_source:
        debit_source = field_map.get("debit", "").strip()
        credit_source = field_map.get("credit", "").strip()
        if debit_source or credit_source:
            amount_source = "debit/credit"

    return {
        "date": field_map.get("date", "").strip(),
        "amount": amount_source,
        "description": field_map.get("description", "").strip(),
    }
