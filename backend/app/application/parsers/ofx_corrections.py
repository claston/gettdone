"""Resolve native OFX references within one upload, before normalization."""
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from html import unescape

from app.application.errors import InvalidFileContentError

CORRECTION_TAG = re.compile(r"<\s*/?\s*(?:[\w.-]+:)?CORRECT(?:FITID|ACTION)\b", re.I)
CORRECTION_ERROR = (
    "Não foi possível aplicar uma correção bancária com segurança. "
    "O OFX não foi convertido. Confira com o banco se o extrato inclui o lançamento original e a correção da mesma conta."
)
# Inspect only the aggregates needed to bind a transaction to its source.
_BOUNDARY = re.compile(
    r"<\s*(/?)\s*(?:[\w.-]+:)?(STMTRS|CCSTMTRS|BANKACCTFROM|CCACCTFROM|STMTTRN|CORRECTFITID|CORRECTACTION)\b[^<>]*>",
    re.I,
)


@dataclass(frozen=True)
class Entry:
    block: str
    line: int
    sequence: int
    fitid: str | None
    target: str | None
    action: str | None


def _field(block: str, name: str, *, required: bool = False) -> str | None:
    # Do not normalize bank IDs, strip leading zeroes or case-fold opaque FITIDs.
    tags = list(re.finditer(rf"<\s*/?\s*(?:[\w.-]+:)?{name}\b", block, re.I))
    if not tags and not required:
        return None
    if not tags or len(tags) > 2:
        raise InvalidFileContentError(CORRECTION_ERROR)
    match = re.compile(rf"<{name}>([^<]*)", re.I).match(block, tags[0].start())
    if not match or not (value := match[1].strip()) or "\n" in value or "\r" in value:
        raise InvalidFileContentError(CORRECTION_ERROR)
    if len(tags) == 2 and not re.compile(rf"</{name}>", re.I).match(block, match.end()):
        raise InvalidFileContentError(CORRECTION_ERROR)
    if name in {"FITID", "CORRECTFITID", "BANKID", "ACCTID", "BRANCHID", "ACCTKEY", "ACCTTYPE"}:
        # Decode only complete XML references, never HTML's partial name matches.
        value = re.sub(r"&(?:amp|lt|gt|quot|apos|#\d{1,7}|#x[\da-fA-F]{1,6});", lambda m: unescape(m[0]), value)
        if not value.strip() or "\ufffd" in value or not value.isprintable():
            raise InvalidFileContentError(CORRECTION_ERROR)
    return value


def _account(block: str, kind: str, institution: str | None) -> tuple:
    bank = _field(block, "BANKID", required=kind == "BANKACCTFROM")
    if not (bank or institution):
        raise InvalidFileContentError(CORRECTION_ERROR)
    return (kind, bank, _field(block, "ACCTID", required=True), _field(block, "BRANCHID"),
            _field(block, "ACCTTYPE"), _field(block, "ACCTKEY"))


def _entry(block: str, line: int, sequence: int) -> Entry:
    correction = CORRECTION_TAG.search(block) is not None
    fitid = _field(block, "FITID", required=correction)
    target = _field(block, "CORRECTFITID", required=correction)
    action = _field(block, "CORRECTACTION", required=correction)
    if correction and (action not in {"REPLACE", "DELETE"} or target == fitid):
        raise InvalidFileContentError(CORRECTION_ERROR)
    if any(len(value) > 255 for value in (fitid, target) if value):
        raise InvalidFileContentError(CORRECTION_ERROR)
    if action == "REPLACE":
        amount = _field(block, "TRNAMT", required=True)
        date = _field(block, "DTPOSTED", required=True)
        if not re.fullmatch(r"[+-]?\d+(?:[.,]\d+)?", amount) or not re.match(r"\d{8}", date):
            raise InvalidFileContentError(CORRECTION_ERROR)
    return Entry(block, line, sequence, fitid, target, action)


def _scoped_entries(text: str) -> Iterator[tuple[tuple, Entry]]:
    # One sign-on context per document. Never infer an account from a payee
    # or from a transfer destination (BANKACCTTO).
    if any(len(re.findall(rf"<{name}\b", text, re.I)) > 1 for name in ("OFX", "FI")) or "<!" in text:
        raise InvalidFileContentError(CORRECTION_ERROR)
    fi = re.search(r"<FI>(.*?)</FI>", text, re.I | re.S)
    institution = _field(fi[1], "FID") if fi else None
    statement = aggregate = account = None
    start = previous = 0
    line = 1
    markers = sequence = 0
    for tag in _BOUNDARY.finditer(text):
        closing, name = tag[1], tag[2].upper()
        if tag[0].upper() != f"<{closing}{name}>":
            raise InvalidFileContentError(CORRECTION_ERROR)
        if name.startswith("CORRECT"):
            markers += 1
            if aggregate != "STMTTRN":
                raise InvalidFileContentError(CORRECTION_ERROR)
        elif name in {"STMTRS", "CCSTMTRS"}:
            if aggregate or (closing and statement != name) or (not closing and statement):
                raise InvalidFileContentError(CORRECTION_ERROR)
            statement = None if closing else name
            account = None
        elif not closing:
            if aggregate:
                raise InvalidFileContentError(CORRECTION_ERROR)
            aggregate, start = name, tag.end()
            line += text.count("\n", previous, tag.start())
            previous = tag.start()
        else:
            if aggregate != name:
                raise InvalidFileContentError(CORRECTION_ERROR)
            block = text[start:tag.start()]
            if name == "STMTTRN":
                if account is None:
                    raise InvalidFileContentError(CORRECTION_ERROR)
                sequence += 1
                yield account, _entry(block, line, sequence)
            else:
                if account is not None or (statement and (statement == "STMTRS") != (name == "BANKACCTFROM")):
                    raise InvalidFileContentError(CORRECTION_ERROR)
                account = _account(block, name, institution)
            aggregate = None
    if aggregate or statement or markers != len(CORRECTION_TAG.findall(text)):
        raise InvalidFileContentError(CORRECTION_ERROR)


def consolidated_entries(text: str) -> list[Entry]:
    """Keep only terminal postings, in their own physical order (OFX 11.4.4.1)."""
    entries = []
    counts = Counter()
    corrections = {}
    successors = {}
    for account, entry in _scoped_entries(text):
        key = (account, entry.fitid)
        if entry.target:
            if key in corrections and corrections[key].block == entry.block:
                continue  # Exact retransmission of the same instruction.
            target = (account, entry.target)
            if target in successors or key in corrections:
                raise InvalidFileContentError(CORRECTION_ERROR)
            successors[target] = key
            corrections[key] = entry
        counts[key] += 1
        entries.append((key, entry))

    for key in successors.keys() | corrections.keys():
        if counts[key] != 1 or (key in successors and key in corrections and corrections[key].action == "DELETE"):
            raise InvalidFileContentError(CORRECTION_ERROR)

    # Every chain must start at a posting. Removing reachable edges also
    # detects disconnected cycles, without recursion or relying on file order.
    removed = set(successors)
    for key in removed - corrections.keys():
        while key in successors:
            key = successors.pop(key)
    if successors:
        raise InvalidFileContentError(CORRECTION_ERROR)
    return [entry for key, entry in entries if key not in removed and entry.action != "DELETE"]
