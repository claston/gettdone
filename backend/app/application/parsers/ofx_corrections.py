"""Resolve native OFX references within one upload, before normalization."""
import re
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from html import unescape

from app.application.errors import InvalidFileContentError
from app.application.normalization.money import MonetaryPrecisionError, money_float

CORRECTION_TAG = re.compile(r"<\s*/?\s*(?:[\w.-]+:)?CORRECT(?:FITID|ACTION)\b", re.I)
CORRECTION_ERROR = (
    "Não foi possível aplicar uma correção bancária com segurança. "
    "O OFX não foi convertido. Confira com o banco se o extrato inclui o lançamento original e a correção da mesma conta."
)


@dataclass(frozen=True)
class Entry:
    block: str
    line: int
    sequence: int
    fitid: str | None
    target: str | None
    action: str | None
    block_index: int
    posted: str | None
    amount: float | None


class ConflictingPostingError(InvalidFileContentError):
    def __init__(self):
        super().__init__(
            "Há datas ou valores conflitantes no mesmo lançamento. "
            "Confira a data e o valor desse lançamento no OFX antes de continuar."
        )


def _posting_fields(block: str, action: str | None) -> tuple[str | None, float | None]:
    # Read the entire scalar up to the next tag, with or without XML end tags.
    # Check conflicts before consolidation, even if a later instruction removes this row.
    dates = [v.strip() for v in re.findall(r"<DTPOSTED\s*>([^<]*)", block, re.I)]
    amounts = [v.strip().replace(",", ".").replace("\u2212", "-") for v in re.findall(r"<TRNAMT\s*>([^<]*)", block, re.I)]
    markers = re.findall(r"<\s*(?:[\w.-]+:)?(?:TRNAMT|DTPOSTED)\b", block, re.I)
    if len(markers) != len(dates) + len(amounts) or any("\n" in d or "\r" in d for d in dates):
        raise InvalidFileContentError(CORRECTION_ERROR)
    if len(set(dates)) > 1:
        raise ConflictingPostingError
    if action == "DELETE" and len(amounts) <= 1:
        return None, None  # A deletion has no amount to post.
    if any(not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", value) for value in amounts):
        if action == "REPLACE":
            raise InvalidFileContentError(CORRECTION_ERROR)
        raise MonetaryPrecisionError
    if len(amounts) > 1 and len(set(map(Decimal, amounts))) > 1:
        raise ConflictingPostingError
    posted = dates[0] if dates else None
    if action == "REPLACE":
        # Preserve the stricter structure required for replacement instructions.
        amount = field_value(block, "TRNAMT", required=True)
        date = field_value(block, "DTPOSTED", required=True)
        if not re.fullmatch(r"[+-]?\d+(?:[.,]\d+)?", amount) or not re.match(r"\d{8}", date):
            raise InvalidFileContentError(CORRECTION_ERROR)
    return posted, money_float(amounts[0]) if amounts else None


def field_value(block: str, name: str, *, required: bool = False) -> str | None:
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
    if name not in {"CORRECTACTION", "TRNAMT", "DTPOSTED"}:
        # Decode only complete XML references, never HTML's partial name matches.
        value = re.sub(r"&(?:amp|lt|gt|quot|apos|#\d{1,7}|#x[\da-fA-F]{1,6});", lambda m: unescape(m[0]), value)
        if not value.strip() or "\ufffd" in value or not value.isprintable():
            raise InvalidFileContentError(CORRECTION_ERROR)
    return value


def parse_entry(block: str, line: int, sequence: int, block_index: int) -> Entry:
    correction = CORRECTION_TAG.search(block) is not None
    fitid = field_value(block, "FITID", required=correction)
    target = field_value(block, "CORRECTFITID", required=correction)
    action = field_value(block, "CORRECTACTION", required=correction)
    if correction and (action not in {"REPLACE", "DELETE"} or target == fitid):
        raise InvalidFileContentError(CORRECTION_ERROR)
    if any(len(value) > 255 for value in (fitid, target) if value):
        raise InvalidFileContentError(CORRECTION_ERROR)
    posted, amount = _posting_fields(block, action)
    return Entry(block, line, sequence, fitid, target, action, block_index, posted, amount)


def consolidated_entries(scoped_entries: list[tuple[tuple, Entry]]) -> list[Entry]:
    """Keep only terminal postings, in their own physical order (OFX 11.4.4.1)."""
    entries = []
    counts = Counter()
    corrections = {}
    successors = {}
    for account, entry in scoped_entries:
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
