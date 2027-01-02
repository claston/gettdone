import csv
import re
from collections.abc import Callable
from datetime import datetime
from io import StringIO

from app.application.errors import InvalidFileContentError
from app.application.models import NormalizedTransaction
from app.application.parsers.column_mapping import (
    DIRECTION_FIELDS,
    FIELD_ALIASES,
    POSTING_DATES,
    REQUIRED_FIELDS,
    bind_amount_qualifier,
    bind_directions,
    financial_role,
    normalize_header,
)
from app.application.parsers.posting_authority import PostingTable
from app.application.parsers.tabular_amount import TabularAmounts

DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y")


def parse_csv_transactions(raw_bytes: bytes, *, metrics=None) -> list[NormalizedTransaction]:
    transactions, _field_map = parse_csv_transactions_with_mapping(raw_bytes=raw_bytes, metrics=metrics)
    return transactions


def parse_csv_transactions_with_mapping(
    raw_bytes: bytes,
    resolver: Callable[[list[str]], dict[str, str]] | None = None,
    required_fields: set[str] | None = None,
    amount_resolver: Callable[[dict[str, str], dict[str, str]], float] | None = None,
    *, metrics: dict | None = None,
) -> tuple[list[NormalizedTransaction], dict[str, str]]:
    field_resolver = resolver or _resolve_field_map
    required = required_fields or REQUIRED_FIELDS
    text = _decode_csv_bytes(raw_bytes)
    delimiter = _detect_delimiter(text)
    reader = csv.reader(StringIO(text), delimiter=delimiter)
    headers = next(reader, None)
    if not headers:
        raise InvalidFileContentError("CSV does not contain headers.")

    field_map = field_resolver(headers)
    missing = required - set(field_map)
    if missing:
        raise InvalidFileContentError(f"CSV is missing required columns: {sorted(missing)}.")

    transactions: list[NormalizedTransaction] = []
    table = PostingTable(headers, field_map)
    amounts = TabularAmounts()
    # A stray comma may fit the row exactly by filling a blank Tipo field.
    after_amount = None
    if delimiter == "," and "amount" in field_map:
        index = headers.index(field_map["amount"]) + 1
        if index < len(headers) and financial_role(normalize_header(headers[index])) in DIRECTION_FIELDS:
            after_amount = headers[index]
    next_line = reader.line_num + 1
    for values in reader:
        line, next_line = next_line, reader.line_num + 1
        if not any(v.strip() for v in values):
            continue
        if any(cell.strip() for cell in values[len(headers):]):
            if table.columns:
                raise InvalidFileContentError(
                    "Há valores fora das colunas do CSV. Confira os separadores e a situação de cada operação."
                )
            raise InvalidFileContentError("Há valores fora das colunas do CSV. Confira os separadores e as aspas do arquivo.")
        row = dict(zip(headers, values))
        fields = {key: row.get(header) for key, header in field_map.items()}
        if not table.includes(values):
            amounts.observe_excluded(fields)
            continue
        if (after_amount and re.fullmatch(r"[0-9]{1,3}(?:\s*[DdCc+-])?", (row.get(after_amount) or "").strip())
                and re.fullmatch(r"[+-]?[0-9]+", (row.get(field_map["amount"]) or "").strip())):
            raise InvalidFileContentError("Confira a separação entre o valor e o tipo de lançamento no CSV.")
        date = table.posting_date(values, _parse_date)
        description_raw = _require_value(row, field_map["description"], "description")
        if amount_resolver:
            fields["amount"] = amount_resolver(row, field_map)
        amount, txn_type = amounts.resolve(fields)
        transactions.append(
            NormalizedTransaction(
                date=date,
                description=description_raw.strip(),
                amount=amount,
                type=txn_type,
                source_line=line if table.columns else None,
                document_number=(fields.get("document_number") or "").strip() or None,
            )
        )

    table.report(transactions, metrics)
    if not transactions:
        raise InvalidFileContentError("CSV does not contain transaction rows.")
    return transactions, field_map


def _decode_csv_bytes(raw_bytes: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise InvalidFileContentError("Unable to decode CSV bytes.")


def _detect_delimiter(text: str) -> str:
    sample = "\n".join(text.splitlines()[:5])
    if not sample:
        raise InvalidFileContentError("CSV is empty.")
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t").delimiter
    except csv.Error:
        return ";" if sample.count(";") > sample.count(",") else ","


def _resolve_field_map(fieldnames: list[str]) -> dict[str, str]:
    field_map: dict[str, str] = {}
    roles = [(header, financial_role(normalize_header(header))) for header in fieldnames]
    for canonical, aliases in FIELD_ALIASES.items():
        # Keep the existing amount vocabulary; valor_bruto must not newly compete with amount.
        if canonical == "date":
            candidates = [h for h in fieldnames if normalize_header(h) in POSTING_DATES][:1]
        elif canonical in DIRECTION_FIELDS or canonical in {"debit", "credit"}:
            candidates = [header for header, role in roles if role == canonical]
            if canonical in DIRECTION_FIELDS:
                bind_directions(field_map, canonical, candidates)
                continue
        else:
            accepted = {_normalize_header(alias) for alias in aliases} if canonical == "document_number" else aliases
            matches = [header for header in fieldnames if _normalize_header(header) in accepted]
            preferred = [header for header in matches if _normalize_header(header) == _normalize_header(canonical)]
            candidates = matches if canonical == "amount" else preferred or matches
        if len(candidates) > 1:
            raise InvalidFileContentError(f"CSV has ambiguous column mapping for '{canonical}': {candidates}.")
        if candidates:
            field_map[canonical] = candidates[0]
    bind_amount_qualifier(field_map, fieldnames)
    return field_map


def _normalize_header(header: str) -> str:
    return normalize_header(header)


def _require_value(row: dict[str, str], key: str, field_name: str) -> str:
    value = row.get(key, "")
    if value is None or not str(value).strip():
        raise InvalidFileContentError(f"CSV row has empty '{field_name}' value.")
    return str(value)


def _parse_date(raw: str) -> str:
    value = raw.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise InvalidFileContentError(f"Invalid date value: {raw!r}.")
