"""Bind OFX postings and dated observations before resolving correction chains."""
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone

from app.application.errors import InvalidFileContentError
from app.application.normalization.money import MonetaryPrecisionError, money_float
from app.application.parsers.ofx_corrections import (
    CORRECTION_ERROR,
    CORRECTION_TAG,
    ConflictingPostingError,
    Entry,
    consolidated_entries,
    field_value,
    parse_entry,
)

CURRENCY_ERROR = (
    "O OFX contém valores em moedas diferentes ou sem identificação. "
    "Confira a moeda de cada lançamento e converta um extrato por moeda."
)
SCOPE_ERROR = (
    "Não foi possível associar os lançamentos e saldos às contas com segurança. "
    "Confira se cada extrato do OFX identifica a conta e o banco de origem."
)
_STATEMENTS = {"STMTRS": "BANKACCTFROM", "CCSTMTRS": "CCACCTFROM"}
_BOUNDARY = re.compile(
    r"<\s*(/?)\s*(?:[\w.-]+:)?(STMTRS|CCSTMTRS|BANKACCTFROM|CCACCTFROM|BANKTRANLIST|"
    r"CURDEF|DTSTART|DTEND|STMTTRN|LEDGERBAL|AVAILBAL|CORRECTFITID|CORRECTACTION)\b[^<>]*>", re.I,
)


def require_single_currency(rows, parts):
    currencies = {part["statement_account"]["currency"] for part in parts}
    currencies.update(row.statement_account["ofx_source"].get("currency") for row in rows)
    if len(currencies) > 1:
        raise InvalidFileContentError(CURRENCY_ERROR)


def transaction_currency(block, default):
    """OFX 5.2. ORIGCURRENCY describes a conversion already made by the issuer."""
    evidence = {"currency": default}
    markers = re.findall(r"<\s*/?\s*(?:[\w.-]+:)?(?:ORIGCURRENCY|CURRENCY)\b", block, re.I)
    if not markers:
        if re.search(r"<(?:CURSYM|CURRATE)\b", block, re.I):
            raise InvalidFileContentError(CURRENCY_ERROR)
        return evidence
    match = re.search(r"<(ORIGCURRENCY|CURRENCY)>(.*?)</\1>", block, re.S | re.I)
    if len(markers) != 2 or not match or not default:
        raise InvalidFileContentError(CURRENCY_ERROR)
    try:
        symbol = field_value(match[2], "CURSYM", required=True)
        rate = field_value(match[2], "CURRATE")
    except InvalidFileContentError as exc:
        raise InvalidFileContentError(CURRENCY_ERROR) from exc
    if not re.fullmatch("[A-Z]{3}", symbol) or rate and not re.fullmatch(r"\d+(?:[.,]\d+)?", rate):
        raise InvalidFileContentError(CURRENCY_ERROR)
    key = "original_currency" if match[1].upper() == "ORIGCURRENCY" else "currency"
    evidence[key] = symbol
    if key == "currency":
        evidence["explicit_currency"] = symbol
    if rate:
        evidence["currate"] = rate
    return evidence


def ofx_instant(value):
    """OFX 3.2.8. Keep the local day for display and compare aware timestamps."""
    if value is None:
        return None
    match = re.fullmatch(
        r"(\d{8})(?:(\d{6})(?:\.(\d+))?)?(?:\[([+-]?\d{1,2}(?:\.\d+)?)(?::[^<>\r\n\]]+)?\])?", value,
    )
    if not match:
        raise InvalidFileContentError(SCOPE_ERROR)
    day, time, fraction, offset = match.groups()
    try:
        instant = datetime.strptime(day + (time or "000000"), "%Y%m%d%H%M%S")
        zone = timezone(timedelta(hours=float(offset or 0)))
        return instant.replace(tzinfo=zone, microsecond=int((fraction or "")[:6].ljust(6, "0")))
    except (ValueError, OverflowError) as exc:
        raise InvalidFileContentError(SCOPE_ERROR) from exc


def _balance(block):
    raw = field_value(block, "BALAMT", required=True)
    asof = field_value(block, "DTASOF", required=True)
    ofx_instant(asof)
    if not re.fullmatch(r"[+-]?\d{1,16}(?:[.,]\d+)?", raw):
        raise MonetaryPrecisionError
    return {"amount": money_float(raw.replace(",", ".")), "asof": asof}


def _scope(index, fields, institution, strict):
    kind, account = fields.get("account", (None, ""))
    bank = field_value(account, "BANKID")
    number = field_value(account, "ACCTID")
    if strict and (not number or not (bank or kind == "CCACCTFROM" and institution.get("fid"))):
        raise InvalidFileContentError(SCOPE_ERROR)
    currency = fields.get("currency")
    if currency and not re.fullmatch("[A-Z]{3}", currency):
        raise InvalidFileContentError(SCOPE_ERROR)
    identity = {
        "ofx_kind": kind, "bank_code": bank, "bank_branch": field_value(account, "BRANCHID"),
        "account_number": number, "account_type": field_value(account, "ACCTTYPE"),
        "account_key": field_value(account, "ACCTKEY"), "currency": currency, **institution,
    }
    # JSON preserves field boundaries even for opaque IDs containing punctuation.
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    ledger = fields.get("LEDGERBAL") or {}
    start, end = ofx_instant(fields.get("start")), ofx_instant(fields.get("end"))
    if start and end and start > end:
        raise InvalidFileContentError(SCOPE_ERROR)
    return {
        **identity, "ofx_native": True, "account_id": "account_" + digest, "block_id": f"statement-account-{index + 1}",
        "period_start": start.date().isoformat() if start else None, "period_end": end.date().isoformat() if end else None,
        "dtstart": fields.get("start"), "dtend": fields.get("end"),
        "opening_balance": None, "closing_balance": ledger.get("amount"), "ledger_asof": ledger.get("asof"),
        "available_balance": fields.get("AVAILBAL"), "controls_validated": False,
    }


def read_statements(text: str) -> tuple[list[dict], list[Entry]]:
    corrections = bool(CORRECTION_TAG.search(text))
    try:
        return _read(text, corrections)
    except (MonetaryPrecisionError, ConflictingPostingError):
        raise
    except InvalidFileContentError as exc:
        raise InvalidFileContentError(CORRECTION_ERROR if corrections else SCOPE_ERROR) from exc


def _read(text, corrections):
    # A single unwrapped statement is common in older SGML exports. Once a
    # wrapper exists, nothing outside it may inherit the last account seen.
    if not corrections:
        text = re.sub(r"<!--.*?-->", lambda m: "\n" * m[0].count("\n"), text, flags=re.S)
    if any(len(re.findall(rf"<{name}\b", text, re.I)) > 1 for name in ("OFX", "FI")) or "<!" in text:
        raise InvalidFileContentError(SCOPE_ERROR)
    fi = re.search(r"<FI>(.*?)</FI>", text, re.I | re.S)
    institution = {k: field_value(fi[1], k.upper()) for k in ("org", "fid")} if fi else {}
    count = len(re.findall(r"<(?:CC)?STMTRS>", text, re.I))
    strict = corrections or count > 1
    scopes, entries = [], []
    fields = {}
    statement = aggregate = None
    start = previous = markers = 0
    line = 1
    in_list = False
    for tag in _BOUNDARY.finditer(text):
        closing, name = tag[1], tag[2].upper()
        if tag[0].upper() != f"<{closing}{name}>":
            raise InvalidFileContentError(SCOPE_ERROR)
        if name.startswith("CORRECT"):
            markers += 1
            if aggregate != "STMTTRN":
                raise InvalidFileContentError(SCOPE_ERROR)
        elif name in _STATEMENTS:
            if aggregate or in_list or (closing and statement != name) or (not closing and statement):
                raise InvalidFileContentError(SCOPE_ERROR)
            if closing:
                if statement == "CCSTMTRS" and "account" not in fields:
                    fields["account"] = ("CCACCTFROM", "")
                scopes.append(_scope(len(scopes), fields, institution, strict))
                statement = None
            else:
                statement, fields = name, {}
        elif count and not statement:
            raise InvalidFileContentError(SCOPE_ERROR)
        elif name in {"CURDEF", "DTSTART", "DTEND"}:
            if closing:
                continue
            key = {"CURDEF": "currency", "DTSTART": "start", "DTEND": "end"}[name]
            value = text[tag.end():text.find("<", tag.end())].strip()
            if aggregate or key in fields or not value or (name != "CURDEF" and not in_list):
                raise InvalidFileContentError(SCOPE_ERROR)
            fields[key] = value
        elif name == "BANKTRANLIST":
            if aggregate or bool(closing) != in_list or (not closing and "list" in fields):
                raise InvalidFileContentError(SCOPE_ERROR)
            in_list = not closing
            if in_list:
                fields["list"] = True
        elif not closing:
            if aggregate or (in_list and name != "STMTTRN") or (name == "STMTTRN" and "list" in fields and not in_list):
                raise InvalidFileContentError(SCOPE_ERROR)
            aggregate, start = name, tag.end()
            line += text.count("\n", previous, tag.start())
            previous = tag.start()
        else:
            if aggregate != name:
                raise InvalidFileContentError(SCOPE_ERROR)
            block = text[start:tag.start()]
            if name == "STMTTRN":
                if strict and "account" not in fields:
                    raise InvalidFileContentError(SCOPE_ERROR)
                entries.append(parse_entry(block, line, len(entries) + 1, len(scopes)))
            elif name in {"LEDGERBAL", "AVAILBAL"}:
                if name in fields:
                    raise InvalidFileContentError(SCOPE_ERROR)
                fields[name] = _balance(block)
            else:
                if ("account" in fields or (entries and entries[-1].block_index == len(scopes))
                        or (statement and _STATEMENTS[statement] != name) or "list" in fields):
                    raise InvalidFileContentError(SCOPE_ERROR)
                fields["account"] = (name, block)
            aggregate = None
    if aggregate or statement or in_list or markers != len(CORRECTION_TAG.findall(text)):
        raise InvalidFileContentError(SCOPE_ERROR)
    if not count:
        scopes.append(_scope(0, fields, institution, strict))
    if corrections:
        scoped = []
        for entry in entries:
            scope = scopes[entry.block_index]
            currency = transaction_currency(entry.block, scope["currency"])["currency"]
            scoped.append(((scope["account_id"], currency), entry))
        entries = consolidated_entries(scoped)
    return scopes, entries
