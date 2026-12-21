"""Bind the published version to evidence captured before normalization and selection."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING, NamedTuple, NoReturn
from uuid import NAMESPACE_URL, uuid5

from app.application.errors import InvalidFileContentError
from app.application.models import AnalysisData, NormalizedTransaction, TransactionRow
from app.application.normalization.text import normalize_description_text, normalize_upper_text
from app.application.normalization.transaction_normalizer import _normalize_date, _type_hint
from app.application.ofx_text import requires_original_history
from app.application.source_regions import SourceRegion
from app.application.statement_controls import Control, Controls, admissible_control
from app.application.tabular_evidence import TabularEvidence

if TYPE_CHECKING:
    from app.application.parsers.service import ParsedDocument

logger = logging.getLogger(__name__)


def legacy_opening(row: TransactionRow) -> bool:
    # An edit cannot create a control. Only old artifacts may lack both identities.
    return (row.transaction_id is None and row.source_sequence is None and not row.document_number
            and normalize_upper_text(row.description) in {"SALDO ANTERIOR", "SALDO INICIAL"})


def violation(stage: str, before: int, after: int) -> NoReturn:
    logger.error("movement_conservation_failed stage=%s before=%d after=%d", stage, before, after)
    raise InvalidFileContentError(
        "Não foi possível preservar todos os lançamentos na conversão. "
        "A conversão foi interrompida. Entre em contato com o suporte."
    )


def _freeze(value):
    # Account scopes may contain nested OFX source fields. Never retain live dictionaries.
    if isinstance(value, dict):
        return tuple((k, _freeze(v)) for k, v in sorted(value.items()))
    if isinstance(value, (list, tuple)):
        return tuple(map(_freeze, value))
    return value


class Candidate(NamedTuple):
    sequence: int
    transaction_id: str
    date: str
    description: str
    amount: float
    explicit_type: bool
    reference: str | None
    reference_type: str | None
    position: float | None
    page: int | None
    line: int | None
    regions: tuple[SourceRegion, ...]
    account: tuple | None
    evidence: TabularEvidence | None = None


def capture(parsed: ParsedDocument, sequences: dict[int, int], analysis_id: str) -> tuple[Candidate, ...]:
    sources = parsed.canonical_transactions or ()
    positions = parsed.running_balances or ()
    result = []
    for i, row in enumerate(parsed.transactions):
        seq = sequences[i]
        source = sources[i] if i < len(sources) else None
        reference = source.external_reference_id if source and source.external_reference_id is not None else row.document_number
        hint = _type_hint(row.type)
        amount = abs(row.amount) if hint == "inflow" else -abs(row.amount) if hint == "outflow" else row.amount
        result.append(Candidate(
            seq, f"txn_{uuid5(NAMESPACE_URL, f'{analysis_id}:{seq}').hex}", row.date, row.description, amount,
            row.explicit_type, reference, row.document_reference_type, positions[i] if i < len(positions) else None,
            source.source_page if source else None, source.source_line if source else None,
            tuple(source.source_regions) if source else (), _freeze(source.statement_account) if source else None,
            row.evidence,
        ))
    return tuple(result)


def authorize_selection(candidates: tuple[Candidate, ...], normalized: list[NormalizedTransaction],
                        decisions: tuple[Control, ...], controls: Controls, *, native_memo: bool,
                        confirmed: bool) -> tuple[Candidate | None, ...]:
    """Account for every input, including controls that must never reach a posting list."""
    size = len(candidates)
    if len(normalized) != size:
        violation("normalization", size, len(normalized))
    reasons = {item.index: item for item in decisions}
    if ((confirmed and decisions) or len(reasons) != len(decisions)
            or any(not 0 <= i < size or decision.amount != candidates[i].amount
                   or decision.role not in {"opening", "closing", "checkpoint", "aggregate", "ofx", "legacy"}
                   for i, decision in reasons.items())
            or controls.excluded != reasons.keys()
            or {x.role: x.amount for x in decisions if x.role in {"opening", "closing"}}
            != {key: value for key, value in (("opening", controls.opening), ("closing", controls.closing))
                if value is not None}):
        violation("selection", size - len(decisions), size - len(controls.excluded))
    expected: list[Candidate | None] = [None] * (size + 1)
    for i, (original, item) in enumerate(zip(candidates, normalized, strict=True)):
        if (original.date != item.date and _normalize_date(original.date) != item.date
                or original.description != item.description and normalize_description_text(original.description) != item.description
                or original.amount != item.amount):
            violation("normalization_fields", size, len(normalized))
        reason = reasons.get(i)
        if original.evidence is not None and not confirmed and not admissible_control(original, reason):
            violation("source_role", size, len(controls.excluded))
        if reason:
            continue
        memo = original.description if native_memo or (original.description != item.description
                                                       and requires_original_history(original.description)) else item.description
        if original.date != item.date or original.description != memo:
            original = original._replace(date=item.date, description=memo)
        expected[original.sequence] = original
    return tuple(expected)


def delivery_metadata(data: AnalysisData) -> tuple:
    metrics = data.pdf_processing_metrics or {}
    return (data.bank_code, data.bank_branch, data.account_number, data.ofx_account_type,
            metrics.get("export_recommendation"), metrics.get("financial_controls_validated"),
            metrics.get("balance_validation_status"), metrics.get("export_recommendation_reason"))


@dataclass(frozen=True, slots=True)
class Publication:
    by_sequence: tuple[Candidate | None, ...]
    count: int
    totals: tuple[float, float, float]
    bounds: tuple[float | None, float | None]
    originals: tuple[tuple[str, str], ...]
    metadata: tuple | None = None

    def __post_init__(self):
        # Count and gross amounts come from eligible signed occurrences, before
        # reconciliation. Do not accept compensating changes to both totals.
        credit = debit = Decimal(0)
        count = 0
        for source in self.by_sequence:
            if source is None:
                continue
            count += 1
            if source.amount > 0:
                credit += Decimal(str(source.amount))
            else:
                debit += Decimal(str(source.amount))
        if count != self.count or (credit, debit, credit + debit) != tuple(Decimal(str(v)) for v in self.totals):
            violation("totals", count, self.count)

    def check(self, data: AnalysisData) -> None:
        if self.metadata is not None and delivery_metadata(data) != self.metadata:
            violation("delivery_metadata", self.count, data.transactions_total)
        if (data.transactions_total != self.count
                or (data.total_inflows, data.total_outflows, data.net_total) != self.totals
                or (data.opening_balance, data.closing_balance) != self.bounds):
            violation("summary", self.count, data.transactions_total)
        originals = data.source_descriptions or {}
        if len(originals) != len(self.originals) or any(originals.get(key) != text for key, text in self.originals):
            violation("export_memo", len(self.originals), len(originals))
        verify_publication(self, data.preview_transactions, data.report_transactions or [])


def verify_publication(reference: Publication, preview: list[TransactionRow], report: list[TransactionRow]) -> None:
    """Order may vary. The financial attributes, identity and origin of each occurrence may not."""
    expected, count = reference.by_sequence, reference.count
    for stage, rows in (("preview", preview), ("report", report)):
        if len(rows) != count:
            violation(stage, count, len(rows))
        seen = bytearray(len(expected))
        for row in rows:
            seq = row.source_sequence
            if seq is None or not 0 < seq < len(expected) or seen[seq] or row.is_deleted:
                violation(stage + "_occurrence", count, len(rows))
            seen[seq] = 1
            source = expected[seq]
            if source is None or source.transaction_id != row.transaction_id:
                violation(stage + "_identity", count, len(rows))
            if (row.date != source.date or row.amount != source.amount or row.document_number != source.reference
                    or row.document_reference_type != source.reference_type or row.description != source.description
                    or row.running_balance != source.position):
                violation(stage + "_posting", count, len(rows))
            if (row.source_page != source.page or row.source_line != source.line
                    or tuple(row.source_regions) != source.regions or _freeze(row.statement_account) != source.account):
                violation(stage + "_source", count, len(rows))
