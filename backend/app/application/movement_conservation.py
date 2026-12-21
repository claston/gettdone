"""Separate legacy controls once and bind each published posting to its source."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, NoReturn

from app.application.errors import InvalidFileContentError
from app.application.models import NormalizedTransaction, TransactionRow
from app.application.normalization.text import normalize_description_text
from app.application.normalization.transaction_normalizer import _normalize_date, _type_hint

if TYPE_CHECKING:
    from app.application.parsers.service import ParsedDocument

logger = logging.getLogger(__name__)
_OPENING = {"SALDO ANTERIOR", "SALDO INICIAL"}
_DATED_OPENING = re.compile(r"\d{2} \d{2} \d{4} SALDO (?:ANTERIOR|INICIAL) \d+(?: \d{3})* \d{2}")
_POSITION = re.compile(r"(?:\d+ )*SALDO(?: FINAL)?")


def legacy_opening(row: TransactionRow) -> bool:
    # Old artifacts can contain a control without posting identity. A review
    # command can change the memo of a posting but never creates a control.
    return (row.transaction_id is None and row.source_sequence is None and not row.document_number
            and normalize_description_text(row.description) in _OPENING)


@dataclass(frozen=True)
class Controls:
    excluded: frozenset[int] = frozenset()
    opening: float | None = None
    closing: float | None = None


def classify_controls(parsed: ParsedDocument, rows: list[TransactionRow], legacy_classifier=None) -> Controls:
    """Only unconfirmed candidates can supply metadata. Never scan memo substrings."""
    metrics = parsed.parse_metrics or {}
    if not rows or metrics.get("financial_controls_validated") or metrics.get("export_recommendation") == "safe_to_export":
        return Controls()
    if legacy_classifier:
        return Controls(frozenset(i for i in range(len(rows)) if legacy_classifier(rows, i)))
    if parsed.file_type == "ofx":
        # Keep the existing ambiguity check for literal bank controls, including REPLACE.
        return Controls(frozenset(i for i, row in enumerate(rows) if row.description in _OPENING))
    if parsed.file_type in {"csv", "xlsx"}:
        if rows[0].description not in _OPENING or rows[0].document_number:
            return Controls()
        if len(rows) > 1 and rows[-1].description == "SALDO FINAL" and not rows[-1].document_number:
            return Controls(frozenset((0, len(rows) - 1)), rows[0].amount, rows[-1].amount)
        return Controls(frozenset((0,)), rows[0].amount)

    # Compatibility for older PDF readers that return mixed rows. A numeric
    # position must match a preceding posting and have no own posting evidence.
    sources = parsed.canonical_transactions or ()
    excluded = set()
    opening = None
    for i, row in enumerate(rows):
        if row.document_number or (i < len(sources) and sources[i].external_reference_id):
            continue
        if i == 0 and (row.description in _OPENING or _DATED_OPENING.fullmatch(row.description)):
            opening = row.amount
            excluded.add(i)
        elif (i and row.running_balance is None and rows[i - 1].running_balance is not None
              and _POSITION.fullmatch(row.description) and abs(row.amount - rows[i - 1].running_balance) <= 0.05):
            excluded.add(i)
    return Controls(frozenset(excluded), opening)


def violation(stage: str, before: int, after: int) -> NoReturn:
    logger.error("movement_conservation_failed stage=%s before=%d after=%d", stage, before, after)
    raise InvalidFileContentError(
        "Não foi possível preservar todos os lançamentos na conversão. "
        "A conversão foi interrompida. Entre em contato com o suporte."
    )


def verify_publication(
    parsed: ParsedDocument, normalized: list[NormalizedTransaction], sequences: dict[int, int],
    controls: Controls, preview: list[TransactionRow], report: list[TransactionRow],
) -> None:
    """Use the physical occurrence in this document, independent of output order or FITID."""
    sources = parsed.canonical_transactions or ()
    for original, item in zip(parsed.transactions, normalized, strict=True):
        if (original.date != item.date and _normalize_date(original.date) != item.date
                or original.description != item.description and normalize_description_text(original.description) != item.description
                or original.amount != item.amount and (abs(original.amount) != abs(item.amount)
                    or _type_hint(original.type) != ("inflow" if item.amount >= 0 else "outflow"))):
            violation("normalization_fields", len(parsed.transactions), len(normalized))
    expected = {seq: i for i, seq in sequences.items() if i not in controls.excluded}
    count = len(expected)
    if count != len(parsed.transactions) - len(controls.excluded):
        violation("selection", len(parsed.transactions) - len(controls.excluded), count)
    for stage, rows in (("preview", preview), ("report", report)):
        if len(rows) != count:
            violation(stage, count, len(rows))
        seen = bytearray(len(sequences) + 1)
        for row in rows:
            seq = row.source_sequence
            i = expected.get(seq)
            if seq is None or i is None or seen[seq] or row.is_deleted:
                violation(stage + "_occurrence", count, len(rows))
            seen[seq] = 1
            original = parsed.transactions[i]
            item = normalized[i]
            source = sources[i] if i < len(sources) else None
            reference = (source.external_reference_id if source and source.external_reference_id is not None
                         else original.document_number)
            if (row.date != item.date or row.amount != item.amount or row.document_number != reference
                    or row.document_reference_type != original.document_reference_type
                    or row.description not in (item.description, original.description)):
                violation(stage + "_posting", count, len(rows))
            if source and (row.source_page != source.source_page or row.source_line != source.source_line
                           or row.source_regions != source.source_regions or row.statement_account != source.statement_account):
                violation(stage + "_source", count, len(rows))
