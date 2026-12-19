import re
from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime

from app.application.bank_catalog import load_bank_catalog, normalize_bank_code
from app.application.errors import InvalidFileContentError
from app.application.models import CanonicalTransaction, NormalizedTransaction
from app.application.ofx_identity import FitIdScope, transaction_key
from app.application.ofx_text import DOCUMENT_SEPARATOR, decode_ofx, unescape_value
from app.application.parsers.ofx_corrections import CORRECTION_ERROR, CORRECTION_TAG, Entry
from app.application.parsers.ofx_statements import read_statements, transaction_currency


@dataclass(frozen=True)
class OfxAccountMetadata:
    bank_name: str | None = None
    bank_code: str | None = None
    bank_branch: str | None = None
    account_number: str | None = None


def parse_ofx_account_metadata(raw_bytes: bytes) -> OfxAccountMetadata:
    text = decode_ofx(raw_bytes)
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
    text = decode_ofx(raw_bytes)
    result = _parse_text(text)
    # Historical exports used UTF-8 under CHARSET:1252. Do not guess based on
    # glyphs. Consider the alternative only for our own V2-shaped snapshots
    # when the declared reading contradicts the financial keys.
    if (b"CHARSET:1252" in raw_bytes[:512] and b"NEWFILEUID:NONE" in raw_bytes[:512]
            and not raw_bytes.isascii() and not _matches_snapshot(result[0])):
        try:
            alternative = raw_bytes.decode("utf-8")
            if alternative != text:
                recovered = _parse_text(alternative)
                if _matches_snapshot(recovered[0]):
                    return recovered
        except (UnicodeDecodeError, InvalidFileContentError):
            pass
    return result


def _matches_snapshot(rows):
    occurrences = Counter()
    for row in rows:
        scope = row.statement_account
        key = transaction_key(row, FitIdScope.from_native(scope))
        occurrences[key] += 1
        if key.fit_id(occurrences[key]) != scope["ofx_source"].get("fitid"):
            return False
    return bool(rows)


def _parse_text(text):
    scopes, entries = read_statements(text)
    corrected = CORRECTION_TAG.search(text)
    if not entries and not corrected:
        raise InvalidFileContentError("O OFX não contém lançamentos (STMTTRN). Confira o período do extrato.")
    rows, sources, parts = [], [], []
    for scope in scopes:
        parts.append({"id": scope["block_id"], "document_type": "bank_statement", "included_in_statement": True,
                      "statement_account": scope, "opening_balance": None, "closing_balance": scope["closing_balance"],
                      "requires_review": True})
    # The writer embeds oversized documents in MEMO. Only try to reverse
    # that projection for a snapshot, never inside a correction chain.
    occurrences = Counter() if not corrected and " | Documento: " in text else None
    for entry in entries:
        try:
            row = _parse_transaction(entry)
        except InvalidFileContentError as exc:
            if corrected:
                raise InvalidFileContentError(CORRECTION_ERROR) from exc
            raise InvalidFileContentError(
                "Um lançamento do OFX está incompleto ou ilegível. Confira a data, o valor e o histórico no extrato do banco."
            ) from exc
        if occurrences is not None:
            row = _recover_document(row, entry, scopes[entry.block_index], occurrences)
        references = {"fitid": entry.fitid, "correctfitid": entry.target, "correctaction": entry.action}
        references["dtposted"] = entry.posted
        if row.document_number and not row.document_reference_type:
            references["generic_document"] = row.document_number
        for tag in ("NAME", "MEMO", "CHECKNUM", "REFNUM", "SRVRTID"):
            value = _extract_optional_tag(entry.block, tag)
            if value:
                references[tag.lower()] = unescape_value(value)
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


def _recover_document(row, entry, scope, occurrences):
    """Do not strip arbitrary bank MEMOs or infer a unique REFNUM from free text."""
    account = FitIdScope.from_native(scope)
    if not row.document_number and re.fullmatch("[0-9a-f]{32}", entry.fitid or ""):
        name = unescape_value(_extract_optional_tag(entry.block, "NAME") or "")
        # A long history does not fit in NAME. Only one possible split and
        # the matching occurrence of that financial key authorize recovery.
        if not name and row.description.count(DOCUMENT_SEPARATOR) == 1:
            history, _, _ = row.description.partition(DOCUMENT_SEPARATOR)
            if len(history) > 32:
                name = history
        prefix = name + DOCUMENT_SEPARATOR
        if name and row.description.startswith(prefix):
            document = row.description[len(prefix):]
            if len(document) > 12:
                candidate = replace(row, description=name, document_number=document)
                key = transaction_key(candidate, account)
                if key.fit_id(occurrences[key] + 1) == entry.fitid:
                    row = candidate
    occurrences[transaction_key(row, account)] += 1
    return row


def _parse_transaction(entry: Entry) -> NormalizedTransaction:
    block = entry.block
    if not entry.posted or entry.amount is None:
        raise InvalidFileContentError("Missing posting date or amount.")
    description_raw = _extract_optional_tag(block, "MEMO") or _extract_optional_tag(block, "NAME")
    if not description_raw:
        raise InvalidFileContentError("OFX transaction is missing MEMO/NAME.")
    # OFX 11.4.4.1 assigns the sign to TRNAMT, including replacements.
    amount = entry.amount
    document_tag = "REFNUM" if _extract_optional_tag(block, "REFNUM") else "CHECKNUM"
    document = _extract_optional_tag(block, document_tag)
    return NormalizedTransaction(
        date=_parse_ofx_date(entry.posted),
        description=unescape_value(description_raw),
        amount=amount,
        type="inflow" if amount >= 0 else "outflow",
        document_number=unescape_value(document) if document else None,
        document_reference_type=document_tag if document else None,
    )


def _extract_optional_tag(block: str, tag: str) -> str | None:
    # OFX SGML usually has unclosed tags like <DTPOSTED>20260401...
    # The caller has already isolated this STMTTRN. A text field ends at
    # the next markup, including an explicit scalar end tag. Decode later.
    match = re.search(rf"<{tag}>([^<]*)", block, re.IGNORECASE)
    if match:
        return match.group(1).strip(" \t\r\n") or None
    return None


def _parse_ofx_date(raw: str) -> str:
    cleaned = re.sub(r"[^0-9]", "", raw)
    if len(cleaned) < 8:
        raise InvalidFileContentError(f"Invalid OFX date value: {raw!r}.")
    try:
        return datetime.strptime(cleaned[:8], "%Y%m%d").strftime("%Y-%m-%d")
    except ValueError as exc:
        raise InvalidFileContentError(f"Invalid OFX date value: {raw!r}.") from exc
