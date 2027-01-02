from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from app.application.balance_checks import BalanceCheck
from app.application.source_regions import SourceRegion

if TYPE_CHECKING:
    from app.application.structured_conversion import StructuredConversionResult


@dataclass(frozen=True)
class ClosingResolution:
    amount: float | None
    posting_day: str | None = None
    calculated: bool = False


@dataclass
class TransactionRow:
    date: str
    description: str
    amount: float
    category: str
    reconciliation_status: str
    running_balance: float | None = None
    is_deleted: bool = False
    warning_types: list[str] = field(default_factory=list)
    source_page: int | None = None
    source_line: int | None = None
    transaction_id: str | None = None
    source_sequence: int | None = None
    source_subsequence: int = 0
    source_regions: list[SourceRegion] = field(default_factory=list)
    review_regions: list[SourceRegion] = field(default_factory=list)
    balance_check: BalanceCheck | None = None
    statement_account: dict[str, object] | None = None
    document_number: str | None = None
    document_reference_type: str | None = None


@dataclass
class NormalizedTransaction:
    date: str
    description: str
    amount: float
    type: str
    document_number: str | None = None
    document_reference_type: str | None = None
    # Provenance is independent of the normalized financial value.
    statement_account: dict[str, object] | None = field(default=None, compare=False)
    # A reader that already separated controls owns the role, even under review.
    confirmed_posting: bool = field(default=False, compare=False, repr=False)
    source_line: int | None = field(default=None, compare=False, repr=False)


@dataclass
class CanonicalTransaction:
    date: str
    description: str
    amount: float
    type: str
    bank_name: str | None = None
    layout_name: str | None = None
    source_page: int | None = None
    source_line: int | None = None
    source_sequence: int | None = None
    source_parser: str | None = None
    running_balance: float | None = None
    document_id: str | None = None
    external_reference_id: str | None = None
    warnings: list[str] = field(default_factory=list)
    confidence: float | None = None
    source_regions: list[SourceRegion] = field(default_factory=list)
    source_line_refs: tuple[tuple[int, int], ...] = ()
    balance_check: BalanceCheck | None = None
    statement_account: dict[str, object] | None = None


@dataclass
class BeforeAfterRow:
    date: str
    description_before: str
    description_after: str
    amount_before: float
    amount_after: float


@dataclass
class AnalysisData:
    analysis_id: str
    file_type: str
    upload_filename: str | None
    transactions_total: int
    total_inflows: float
    total_outflows: float
    net_total: float
    preview_transactions: list[TransactionRow]
    report_transactions: list[TransactionRow] | None = None
    semantic_type: str | None = None
    semantic_confidence: float | None = None
    semantic_evidence: list[str] | None = None
    document_type: str | None = None
    document_type_confidence: float | None = None
    document_type_evidence: list[str] | None = None
    document_classification_version: str | None = None
    preview_before_after: list[BeforeAfterRow] = field(default_factory=list)
    matched_groups: int = 0
    reversed_entries: int = 0
    potential_duplicates: int = 0
    updated_at: str | None = None
    layout_inference_name: str | None = None
    layout_inference_confidence: float | None = None
    pdf_processing_metrics: dict[str, int | float | str] | None = None
    quality_issues: list[dict[str, object]] = field(default_factory=list)
    ofx_account_type: str | None = None
    opening_balance: float | None = None
    closing_balance: float | None = None
    bank_name: str | None = None
    bank_branch: str | None = None
    account_number: str | None = None
    bank_code: str | None = None
    structured_result: StructuredConversionResult | None = None
    document_parts: list[dict[str, object]] = field(default_factory=list)
    financial_document: dict | None = None
    statement_balance_check: BalanceCheck | None = None
    original_opening_inferred_from: str | None = None
    original_closing_reference: dict[str, str] | None = None
    source_descriptions: dict[str, str] | None = None
    ofx_evidence: dict | None = None
    original_closing_calculated: bool = False
    unposted_count: int = 0
