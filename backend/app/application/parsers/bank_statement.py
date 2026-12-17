from pathlib import Path

from app.application.errors import InvalidFileContentError, UnsupportedFileTypeError
from app.application.models import NormalizedTransaction
from app.application.parsers.csv import parse_csv_transactions
from app.application.parsers.ofx import parse_ofx_document
from app.application.parsers.ofx_statements import require_single_currency
from app.application.parsers.xlsx import parse_xlsx_transactions
from app.application.pdf_parser import parse_pdf_transactions

_BANK_ALLOWED_EXTENSIONS = {"csv", "xlsx", "ofx", "pdf"}


def parse_bank_statement_rows(filename: str, raw_bytes: bytes) -> list[NormalizedTransaction]:
    extension = Path(filename).suffix.lower().lstrip(".")
    if extension not in _BANK_ALLOWED_EXTENSIONS:
        raise UnsupportedFileTypeError

    if extension == "csv":
        return parse_csv_transactions(raw_bytes)

    if extension == "xlsx":
        return parse_xlsx_transactions(raw_bytes)

    if extension == "ofx":
        rows, sources, parts = parse_ofx_document(raw_bytes)
        require_single_currency(sources, parts)
        if len({part["statement_account"]["account_id"] for part in parts}) > 1:
            raise InvalidFileContentError(
                "A conciliação com a planilha exige uma conta por vez. Use o extrato da conta correspondente à planilha."
            )
        if any(part["statement_account"]["currency"] not in {None, "BRL"} for part in parts):
            raise InvalidFileContentError(
                "A conciliação com planilha só compara valores em reais. Use o conversor para exportar o OFX na moeda de origem."
            )
        return rows

    if extension == "pdf":
        return parse_pdf_transactions(raw_bytes).transactions

    raise InvalidFileContentError("Unsupported bank statement content.")
