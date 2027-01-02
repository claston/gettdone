from pydantic import BaseModel, Field

from app.application.balance_checks import BalanceCheck
from app.application.conversion.contracts.financial_documents import FinancialDocumentPayload
from app.application.source_regions import SourceRegion


class ReconciliationSummary(BaseModel):
    matched_groups: int
    reversed_entries: int
    potential_duplicates: int


class OperationalSummary(BaseModel):
    total_volume: float
    inflow_count: int
    outflow_count: int
    reconciled_entries: int
    unmatched_entries: int


class CategorySummary(BaseModel):
    category: str
    total: float
    count: int


class TopExpense(BaseModel):
    description: str
    amount: float
    date: str
    category: str


class Insight(BaseModel):
    type: str
    title: str
    description: str


class TransactionPreview(BaseModel):
    document_number: str | None = None
    document_reference_type: str | None = None
    statement_account: dict[str, object] | None = None
    balance_check: BalanceCheck | None = None
    transaction_id: str | None = None
    source_sequence: int | None = None
    source_subsequence: int = 0
    source_line: int | None = None
    source_page: int | None = None
    source_regions: list[SourceRegion] = Field(default_factory=list)
    review_regions: list[SourceRegion] = Field(default_factory=list)
    date: str
    description: str
    amount: float
    running_balance: float | None = None
    category: str
    reconciliation_status: str
    is_deleted: bool = False
    warning_types: list[str] = []


class BeforeAfterPreview(BaseModel):
    date: str
    description_before: str
    description_after: str
    amount_before: float
    amount_after: float


class PdfProcessingMetrics(BaseModel):
    total_ms: float
    parse_ms: float
    classify_ms: float
    normalize_ms: float
    reconcile_ms: float
    page_count: int
    extracted_char_count: int
    flattened_line_count: int
    grouped_transactions_count: int
    inline_candidates_count: int
    inline_transactions_count: int
    tabular_candidates_count: int = 0
    tabular_transactions_count: int = 0
    columnar_candidates_count: int = 0
    columnar_transactions_count: int = 0
    multiline_candidates_count: int = 0
    multiline_transactions_count: int = 0
    multiline_overlap_count: int = 0
    multiline_coverage_gain: int = 0
    multiline_conflict_count: int = 0
    selected_parser: str
    parser_selection_reason: str = ""
    extraction_provider: str = ""
    textract_used: int = 0
    textract_enabled: int = 0
    textract_attempted: int = 0
    textract_error_type: str = ""
    native_text_detected: int = 0
    ocr_unresolved_rows: int = 0
    ocr_balance_arithmetic_matches: int = 0
    ocr_review_fields_count: int = 0
    ocr_review_rows_count: int = 0
    ocr_annotations_detected: int = 0
    opening_balance_ambiguous: int = 0
    balance_bounds_unavailable: int = 0
    opening_balance_ambiguity_reason: str = ""
    scheduled_entries_excluded: int = 0
    statement_no_activity: int = 0
    partial_statement: int = 0
    document_period_unavailable: int = 0
    non_cash_entries_excluded: int = 0
    financial_controls_validated: int = 0
    printed_balance_checks: int = 0
    printed_terminal_debits: int | None = None
    informational_positions: int | None = None
    automatic_investment_positions: int | None = None
    investment_transitions_matched: int | None = None
    investment_transitions_unchanged: int | None = None
    investment_transitions_unexplained: int | None = None
    printed_interval_discrepancies: int | None = None
    printed_opening_balance: float | None = None
    printed_closing_balance: float | None = None
    printed_net_yield: float | None = None
    statement_period_start: str | None = None
    statement_period_end: str | None = None
    first_failed_control_date: str | None = None
    first_failed_control_page: int | None = None
    balance_validation_status: str = "not_evaluated"
    statement_rows_expected: int = 0
    statement_rows_parsed: int = 0
    statement_row_coverage_rate: float = 0
    inline_decision: str = ""
    tabular_decision: str = ""
    columnar_decision: str = ""
    multiline_decision: str = ""
    confidence_band: str = ""
    export_recommendation: str = ""
    export_recommendation_reason: str = ""
    balance_consistency_checked: int = 0
    balance_consistency_failed: int = 0
    canonical_transactions_count: int = 0
    canonical_with_running_balance_count: int = 0
    canonical_with_external_reference_count: int = 0
    canonical_warning_count: int = 0
    canonical_balance_warning_count: int = 0
    canonical_warning_transactions_count: int = 0
    canonical_warning_types_count: int = 0
    canonical_warning_types: str = ""
    canonical_warning_types_list: list[str] = []
    canonical_running_balance_coverage_rate: float = 0.0
    canonical_external_reference_coverage_rate: float = 0.0
    canonical_warning_transaction_rate: float = 0.0
    canonical_source_parser_grouped_count: int = 0
    canonical_source_parser_inline_count: int = 0
    canonical_source_parser_tabular_count: int = 0
    canonical_source_parser_columnar_count: int = 0
    canonical_source_parser_multiline_count: int = 0
    canonical_source_parser_types_count: int = 0
    canonical_source_parser_types: str = ""
    canonical_source_parser_types_list: list[str] = []


class AnalyzeResponse(BaseModel):
    review_guidance: dict[str, str] | None = None
    statement_balance_check: BalanceCheck | None = None
    analysis_id: str
    file_type: str
    semantic_type: str | None = None
    semantic_confidence: float | None = None
    semantic_evidence: list[str] | None = None
    document_type: str | None = None
    document_type_confidence: float | None = None
    document_type_evidence: list[str] | None = None
    document_classification_version: str | None = None
    transactions_total: int
    total_inflows: float
    total_outflows: float
    net_total: float
    operational_summary: OperationalSummary
    reconciliation: ReconciliationSummary
    categories: list[CategorySummary]
    top_expenses: list[TopExpense]
    insights: list[Insight]
    preview_transactions: list[TransactionPreview]
    preview_before_after: list[BeforeAfterPreview]
    expires_at: str | None
    updated_at: str | None = None
    layout_inference_name: str | None = None
    layout_inference_confidence: float | None = None
    pdf_processing_metrics: PdfProcessingMetrics | None = None
    ofx_account_type: str | None = None
    opening_balance: float | None = None
    closing_balance: float | None = None
    bank_name: str | None = None
    bank_branch: str | None = None
    account_number: str | None = None
    bank_code: str | None = None
    document_parts: list[dict[str, object]] = []
    financial_document: FinancialDocumentPayload | None = None


class ConvertResponse(BaseModel):
    processing_id: str
    quota_remaining: int
    quota_limit: int
    quota_mode: str = "conversion"
    identity_type: str
    analysis: AnalyzeResponse
