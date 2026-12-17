import re
from dataclasses import dataclass
from datetime import datetime
from html import unescape

from app.application.bank_catalog import load_bank_catalog, normalize_bank_code
from app.application.errors import InvalidFileContentError
from app.application.models import CanonicalTransaction, NormalizedTransaction
from app.application.normalization.amount import parse_amount
from app.application.parsers.ofx_corrections import CORRECTION_ERROR, CORRECTION_TAG
from app.application.parsers.ofx_statements import read_statements, transaction_currency


@dataclass(frozen=True)
class OfxAccountMetadata:
    bank_name: str | None = None
    bank_code: str | None = None
    bank_branch: str | None = None
    account_number: str | None = None


def parse_ofx_account_metadata(raw_bytes: bytes) -> OfxAccountMetadata:
    text = _decode_ofx_bytes(raw_bytes)
    accounts = re.findall(r"<BANKACCTFROM>\s*(.*?)</BANKACCTFROM>", text, re.IGNORECASE | re.DOTALL)
    if len(accounts) != 1 or re.search(r"<CCACCTFROM>", text, re.I):
        return OfxAccountMetadata()
    account = accounts[0]
    return _metadata(_extract_optional_tag(account, "BANKID"), _extract_optional_tag(account, "BRANCHID"),
                     _extract_optional_tag(account, "ACCTID"))


def statement_metadata(parts):
    if len(parts) != 1 or parts[0]["statement_account"]["ofx_kind"] != "BANKACCTFROM":
        return OfxAccountMetadata()
    scope = parts[0]["statement_account"]
    return _metadata(scope["bank_code"], scope["bank_branch"], scope["account_number"])


def _metadata(raw_code, branch, number):
    raw_code = raw_code or ""
    code = normalize_bank_code(raw_code) if re.fullmatch(r"\d{1,9}", raw_code) else None
    bank = next((item for item in load_bank_catalog() if item.code == code), None)
    return OfxAccountMetadata(
        bank_name=(bank.short_name or bank.name) if bank else None,
        bank_code=code,
        bank_branch=branch,
        account_number=number,
    )


def parse_ofx_transactions(raw_bytes: bytes) -> list[NormalizedTransaction]:
    return parse_ofx_rows(raw_bytes)[0]


def parse_ofx_rows(raw_bytes: bytes) -> tuple[list[NormalizedTransaction], list[CanonicalTransaction]]:
    rows, sources, _ = parse_ofx_document(raw_bytes)
    return rows, sources


def parse_ofx_document(raw_bytes: bytes) -> tuple[list[NormalizedTransaction], list[CanonicalTransaction], list[dict]]:
    text = _decode_ofx_bytes(raw_bytes)
    scopes, entries = read_statements(text)
    corrected = CORRECTION_TAG.search(text)
    if not entries and not corrected:
        raise InvalidFileContentError("O OFX não contém lançamentos (STMTTRN). Confira o período do extrato.")
    rows, sources, parts = [], [], []
    for scope in scopes:
        parts.append({"id": scope["block_id"], "document_type": "bank_statement", "included_in_statement": True,
                      "statement_account": scope, "opening_balance": None, "closing_balance": scope["closing_balance"],
                      "requires_review": True})
    for entry in entries:
        try:
            row = _parse_transaction(entry.block)
        except InvalidFileContentError as exc:
            if corrected:
                raise InvalidFileContentError(CORRECTION_ERROR) from exc
            raise InvalidFileContentError(
                "Um lançamento do OFX está incompleto ou ilegível. Confira a data, o valor e o histórico no extrato do banco."
            ) from exc
        references = {"fitid": entry.fitid, "correctfitid": entry.target, "correctaction": entry.action}
        for tag in ("CHECKNUM", "REFNUM", "SRVRTID", "DTPOSTED"):
            value = _extract_optional_tag(entry.block, tag)
            if value:
                references[tag.lower()] = unescape(value)
        references.update(transaction_currency(entry.block, scopes[entry.block_index]["currency"]))
        source = {key: value for key, value in references.items() if value is not None}
        row.statement_account = {**scopes[entry.block_index], "ofx_source": source}
        rows.append(row)
        sources.append(CanonicalTransaction(
            date=row.date, description=row.description, amount=row.amount, type=row.type,
            source_parser="ofx_replace" if entry.action else "ofx", source_line=entry.line, source_sequence=entry.sequence,
            statement_account=row.statement_account,
        ))
    return rows, sources, parts


def _parse_transaction(block: str) -> NormalizedTransaction:
    date_raw = _extract_required_tag(block, "DTPOSTED")
    amount_raw = _extract_required_tag(block, "TRNAMT")
    description_raw = _extract_optional_tag(block, "MEMO") or _extract_optional_tag(block, "NAME")
    if not description_raw:
        raise InvalidFileContentError("OFX transaction is missing MEMO/NAME.")
    # OFX 11.4.4.1 assigns the sign to TRNAMT, including replacements.
    amount = parse_amount(amount_raw)
    document_tag = "REFNUM" if _extract_optional_tag(block, "REFNUM") else "CHECKNUM"
    document = _extract_optional_tag(block, document_tag)
    return NormalizedTransaction(
        date=_parse_ofx_date(date_raw),
        description=unescape(description_raw.strip()),
        amount=amount,
        type="inflow" if amount >= 0 else "outflow",
        document_number=unescape(document) if document else None,
        document_reference_type=document_tag if document else None,
    )


def _decode_ofx_bytes(raw_bytes: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise InvalidFileContentError("Unable to decode OFX bytes.")


def _extract_required_tag(block: str, tag: str) -> str:
    value = _extract_optional_tag(block, tag)
    if not value:
        raise InvalidFileContentError(f"OFX transaction is missing '{tag}'.")
    return value


def _extract_optional_tag(block: str, tag: str) -> str | None:
    # OFX SGML usually has unclosed tags like <DTPOSTED>20260401...
    match = re.search(rf"<{tag}>\s*([^\r\n<]+)", block, re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return None


def _parse_ofx_date(raw: str) -> str:
    cleaned = re.sub(r"[^0-9]", "", raw)
    if len(cleaned) < 8:
        raise InvalidFileContentError(f"Invalid OFX date value: {raw!r}.")
    try:
        return datetime.strptime(cleaned[:8], "%Y%m%d").strftime("%Y-%m-%d")
    except ValueError as exc:
        raise InvalidFileContentError(f"Invalid OFX date value: {raw!r}.") from exc
