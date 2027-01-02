from dataclasses import dataclass, field

from app.application.document_extraction_models import ExtractedLine, RawDocumentExtraction
from app.application.models import CanonicalTransaction, NormalizedTransaction
from app.application.parsers.pdf.statement_owner import StatementOwner
from app.application.pdf_layout_inference import PdfLayoutInference
from app.application.source_regions import SourceRegion


@dataclass(frozen=True)
class PdfParseResult:
    transactions: list[NormalizedTransaction]
    layout: PdfLayoutInference
    extracted_text: str
    parse_metrics: dict[str, int | float | str]
    canonical_transactions: list[CanonicalTransaction] | None = None
    source_page_texts: tuple[str, ...] | None = None
    source_layout_lines: tuple[tuple[ExtractedLine, ...], ...] | None = None
    source_extraction: RawDocumentExtraction | None = None
    document_parts: list[dict[str, object]] | None = None
    financial_document: dict | None = None
    block_evidence: tuple[dict, ...] = ()
    cash_page_texts: tuple[str, ...] | None = None
    statement_owner: StatementOwner | None = None
    excluded_grid_pages: tuple[int, ...] = ()


@dataclass(frozen=True)
class _PdfLine:
    text: str
    page_number: int
    line_number: int
    statement_year: int | None = None


@dataclass(frozen=True)
class _TabularColumnPositions:
    credit_start: int
    credit_end: int
    debit_start: int
    debit_end: int
    balance_start: int


@dataclass(frozen=True)
class _ParsedTransaction:
    transaction: NormalizedTransaction
    source_page: int | None = None
    source_line: int | None = None
    running_balance: float | None = None
    external_reference_id: str | None = None
    has_explicit_amount_sign: bool = False
    raw_amount_token: str | None = None
    source_regions: list[SourceRegion] = field(default_factory=list)
    source_line_refs: tuple[tuple[int, int], ...] = ()
    warnings: list[str] = field(default_factory=list)
