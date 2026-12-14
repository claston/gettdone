from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.application.balance_checks import BalanceCheck
from app.application.conversion.contracts.payloads import (
    AnalyzeResponse as AnalyzeResponse,
)
from app.application.conversion.contracts.payloads import (
    BeforeAfterPreview as BeforeAfterPreview,
)
from app.application.conversion.contracts.payloads import (
    CategorySummary as CategorySummary,
)
from app.application.conversion.contracts.payloads import (
    ConvertResponse as ConvertResponse,
)
from app.application.conversion.contracts.payloads import (
    Insight as Insight,
)
from app.application.conversion.contracts.payloads import (
    OperationalSummary as OperationalSummary,
)
from app.application.conversion.contracts.payloads import (
    PdfProcessingMetrics as PdfProcessingMetrics,
)
from app.application.conversion.contracts.payloads import (
    ReconciliationSummary as ReconciliationSummary,
)
from app.application.conversion.contracts.payloads import (
    TopExpense as TopExpense,
)
from app.application.conversion.contracts.payloads import (
    TransactionPreview as TransactionPreview,
)
from app.application.source_regions import SourceRegion, validate_review_regions


class ReconcileSummary(BaseModel):
    total_bank_rows: int
    total_sheet_rows: int
    conciliated_count: int
    pending_count: int
    divergent_count: int


class ReconcileIntakeResponse(BaseModel):
    analysis_id: str
    status: str
    bank_filename: str
    bank_file_type: str
    bank_semantic_type: str | None = None
    bank_semantic_confidence: float | None = None
    bank_semantic_evidence: list[str] | None = None
    sheet_filename: str
    sheet_file_type: str
    sheet_semantic_type: str | None = None
    sheet_semantic_confidence: float | None = None
    sheet_semantic_evidence: list[str] | None = None
    bank_rows_parsed: int
    sheet_rows_parsed: int
    sheet_mapping_detected: dict[str, str]
    normalization_preview: list[dict[str, str | float]]
    exact_matches_count: int
    date_tolerance_matches_count: int
    description_similarity_matches_count: int
    total_matches_count: int
    conciliated_count: int
    pending_count: int
    divergent_count: int
    bank_unmatched_count: int
    sheet_unmatched_count: int
    exact_matches_preview: list[dict[str, str | int | float]]
    date_tolerance_matches_preview: list[dict[str, str | int | float]]
    description_similarity_matches_preview: list[dict[str, str | int | float]]
    reconciliation_rows: list[dict[str, str | float | None]]
    problems: list[Insight]
    summary: ReconcileSummary
    expires_at: str | None


class ConvertEditPatch(BaseModel):
    document_number: str | None = Field(default=None, strict=True, max_length=1024)
    movement_id: str | None = Field(default=None, max_length=36, pattern=r"^[a-fA-F0-9-]{36}$")
    transaction_id: str | None = Field(default=None, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")
    anchor_transaction_id: str | None = Field(default=None, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")
    row_id: str | None = None
    action: str = "update"
    insert_position: int | None = None
    date: str | None = None
    description: str | None = None
    credit: float | None = None
    debit: float | None = None
    review_regions: list[SourceRegion] | None = Field(default=None, max_length=50)

    @field_validator("review_regions", mode="before")
    @classmethod
    def valid_review_regions(cls, value):
        return validate_review_regions(value)


class ConvertEditsRequest(BaseModel):
    editing_context: Literal["preparation", "financial"] | None = None
    document_type: Literal['bank_statement', 'bank_receipt', 'fiscal_invoice'] | None = None
    expected_version: int | None = Field(default=None, ge=1, strict=True)
    expected_movement_versions: dict[str, int] | None = None
    operation_id: str | None = Field(default=None, min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")
    batch_id: str | None = None
    job_id: str | None = None
    edits: list[ConvertEditPatch]
    expected_updated_at: str | None = None
    opening_balance: float | None = None
    closing_balance: float | None = None
    bank_branch: str | None = None
    account_number: str | None = None
    bank_code: str | None = None


class ConvertEditsResponse(BaseModel):
    document_type: str | None = None
    document_type_automatic: str | None = None
    document_type_history: list[dict] | None = None
    financial_document: dict | None = None
    statement_balance_check: BalanceCheck | None = None
    operation_id: str | None = None
    processing_id: str
    transactions_total: int
    total_inflows: float
    total_outflows: float
    net_total: float
    preview_transactions: list[TransactionPreview]
    updated_at: str
    opening_balance: float | None = None
    closing_balance: float | None = None


class RegisterRequest(BaseModel):
    name: str
    email: str
    password: str
    accepted_terms: bool = False
    product_updates_opt_in: bool = False


class AnonymousSessionRequest(BaseModel):
    legacy_fingerprint: str | None = None


class AnonymousSessionResponse(BaseModel):
    status: str = "ready"


class RegisterResponse(BaseModel):
    user_id: str
    name: str
    email: str
    user_token: str | None
    quota_remaining: int
    quota_limit: int
    quota_mode: str = "conversion"
    plan_code: str | None = None
    plan_name: str | None = None
    max_upload_size_bytes: int
    max_pages_per_file: int
    verification_required: bool = False
    verification_status: str = "verified"
    email_delivery_status: str | None = None


class EmailVerificationConfirmRequest(BaseModel):
    token: str


class EmailVerificationConfirmResponse(BaseModel):
    status: str = "verified"
    verification_status: str = "verified"


class EmailVerificationResendRequest(BaseModel):
    email: str


class EmailVerificationResendResponse(BaseModel):
    status: str = "accepted"
    message: str


class LoginRequest(BaseModel):
    email: str
    password: str


class LoginResponse(BaseModel):
    user_id: str
    name: str
    email: str
    user_token: str
    quota_remaining: int
    quota_limit: int
    quota_mode: str = "conversion"
    plan_code: str | None = None
    plan_name: str | None = None
    max_upload_size_bytes: int
    max_pages_per_file: int


class AuthMeResponse(BaseModel):
    user_id: str
    name: str
    email: str
    quota_remaining: int
    quota_limit: int
    quota_mode: str = "conversion"
    plan_code: str | None = None
    plan_name: str | None = None
    max_upload_size_bytes: int
    max_pages_per_file: int


class SessionAuthResponse(BaseModel):
    user_id: str
    name: str
    email: str
    quota_remaining: int
    quota_limit: int
    quota_mode: str = "conversion"
    plan_code: str | None = None
    plan_name: str | None = None
    max_upload_size_bytes: int
    max_pages_per_file: int
    access_expires_at: str
    refresh_expires_at: str


class SessionLogoutResponse(BaseModel):
    status: str = "ok"


class AdminLoginRequest(BaseModel):
    email: str
    password: str


class AdminLoginResponse(BaseModel):
    user_id: str
    name: str
    email: str
    access_expires_at: str
    refresh_expires_at: str
    role: str = "admin"


class AdminMeResponse(BaseModel):
    user_id: str
    name: str
    email: str
    role: str = "admin"


class ProductEventRequest(BaseModel):
    event_type: str = Field(min_length=1, max_length=50)
    page_path: str | None = Field(default=None, max_length=200)
    plan_code: str | None = Field(default=None, max_length=80)


class AdminDashboardSummary(BaseModel):
    client_area_people_count: int = 0
    conversions_total: int
    non_conversion_count: int
    pages_total: int
    pdf_conversions_count: int
    pdf_pages_count: int
    ocr_conversions_count: int
    ocr_pages_count: int
    technical_success_count: int
    technical_success_rate: float
    clean_conversion_count: int
    clean_conversion_rate: float
    clean_high_confidence_count: int
    clean_high_confidence_rate: float
    review_count: int
    failure_count: int
    active_people_count: int
    returning_people_count: int
    median_duration_ms: int


class AdminDashboardIdentityBreakdown(BaseModel):
    registered_conversions: int
    registered_people: int
    anonymous_conversions: int
    anonymous_people: int


class AdminDashboardDailyItem(BaseModel):
    date: str
    conversions: int
    clean: int
    review: int
    failures: int


class AdminDashboardErrorItem(BaseModel):
    error_code: str
    error_stage: str
    count: int


class AdminDashboardQualityIssueItem(BaseModel):
    issue_code: str
    severity: str
    count: int


class AdminDashboardCanonicalCaptureStatusItem(BaseModel):
    status: str
    count: int


class AdminDashboardCanonicalCaptureReasonItem(BaseModel):
    status: str
    reason: str
    count: int


class AdminDashboardCanonicalCaptureSummary(BaseModel):
    candidate_count: int
    stored_count: int
    failure_count: int
    skipped_count: int
    not_eligible_count: int
    disabled_count: int
    not_recorded_count: int
    by_status: list[AdminDashboardCanonicalCaptureStatusItem]
    by_reason: list[AdminDashboardCanonicalCaptureReasonItem]


class AdminDashboardDocumentTypeItem(BaseModel):
    document_type: str
    attempts: int
    accepted: int
    rejected: int
    failed: int
    processing: int
    average_confidence: float | None = None


class AdminDashboardDocumentTypeAttentionItem(BaseModel):
    created_at: str
    processing_id: str
    identity_type: str
    document_type: str
    confidence: float | None = None
    decision: str
    status: str


class AdminDashboardDocumentTypeSummary(BaseModel):
    total_count: int
    classified_count: int
    unknown_count: int
    unknown_rate: float
    unclassified_count: int
    unclassified_rate: float
    low_confidence_count: int
    low_confidence_threshold: float
    by_type: list[AdminDashboardDocumentTypeItem]
    recent_attention: list[AdminDashboardDocumentTypeAttentionItem]


class AdminDashboardHeavyUserItem(BaseModel):
    rank: int
    identity_type: str
    identity_reference: str
    display_name: str
    email: str | None = None
    conversions: int
    pages: int
    pdf_conversions: int
    pdf_pages: int
    ocr_conversions: int
    ocr_pages: int
    successes: int
    review: int
    failures: int
    transactions: int
    active_days: int
    is_returning: bool
    ocr_share_rate: float
    last_activity_at: str | None = None


class AdminDashboardCheckoutFunnel(BaseModel):
    plans_page_views_count: int = 0
    plans_page_people_count: int = 0
    plan_cta_clicks_count: int = 0
    plan_cta_people_count: int = 0
    checkout_entries_count: int = 0
    checkout_entry_people_count: int = 0
    downloads_count: int = 0
    download_people_count: int = 0
    download_formats: list[dict[str, str | int]] = Field(default_factory=list)
    checkout_intents_count: int
    checkout_people_count: int
    requested_intents_count: int
    awaiting_payment_intents_count: int
    released_intents_count: int
    released_people_count: int
    checkout_to_release_rate: float


class AdminDashboardLayoutItem(BaseModel):
    layout_name: str
    conversions: int
    successes: int
    clean_high_confidence: int
    review: int
    failures: int
    average_confidence: float | None = None
    clean_high_confidence_rate: float


class AdminDashboardAttentionItem(BaseModel):
    file_sha256: str | None = None
    statement_period: dict[str, str] | None = None
    processing_id: str
    identity_type: str
    created_at: str
    model: str
    conversion_type: str
    status: str
    transactions_count: int
    duration_ms: int
    ocr_used: bool = False
    pdf_representation: str | None = None
    pdf_creation_method: str | None = None
    pdf_representation_confidence: float | None = None
    error_code: str | None = None
    error_stage: str | None = None
    document_type: str | None = None
    document_processing_decision: str | None = None
    layout_name: str | None = None
    layout_confidence: float | None = None
    selected_parser: str | None = None
    quality_status: str | None = None
    quality_reason_codes: list[str] = Field(default_factory=list)
    quality_rule_version: str | None = None
    quality_assessment_source: str | None = None
    parser_confidence_band: str | None = None
    parser_coverage_rate: float | None = None
    warning_types: list[str] = Field(default_factory=list)
    canonical_capture_status: str | None = None
    canonical_capture_reason: str | None = None
    issue_reason: str


class AdminDashboardCommercialInterestItem(BaseModel):
    identity_type: str
    identity_reference: str
    display_name: str
    email: str | None = None
    marketing_contact_allowed: bool
    plans_page_views: int
    plan_cta_clicks: int
    checkout_entries: int
    plan_codes: list[str]
    last_interest_at: str | None = None


class AdminStatementPeriodItem(BaseModel):
    key: str
    label: str
    attempts: int
    percentage: float
    document_metadata_count: int = 0
    movement_dates_count: int = 0


class AdminStatementPeriodSummary(BaseModel):
    total_count: int = 0
    identified_count: int = 0
    unknown_count: int = 0
    excluded_count: int = 0
    coverage_rate: float = 0
    document_metadata_count: int = 0
    movement_dates_count: int = 0
    age_buckets: list[AdminStatementPeriodItem] = Field(default_factory=list)
    by_period: list[AdminStatementPeriodItem] = Field(default_factory=list)


class AdminPdfCounts(BaseModel):
    attempts: int = 0
    success_attempts: int = 0
    failure_attempts: int = 0
    review_attempts: int = 0
    unique_documents: int = 0
    unique_failed_documents: int = 0
    unique_review_documents: int = 0
    unidentified_attempts: int = 0


class AdminPdfDayCounts(AdminPdfCounts):
    date: str


class AdminPdfPeriodCounts(AdminPdfCounts):
    key: str
    label: str


class AdminPdfAttentionDocument(AdminPdfCounts):
    file_sha256: str
    document_reference: str
    model: str
    last_activity_at: str
    first_failure_at: str | None = None
    last_failure_at: str | None = None
    first_review_at: str | None = None
    last_review_at: str | None = None
    statement_period: dict[str, str] | None = None
    period_conflict: bool = False
    last_error_code: str | None = None


class AdminPdfDocumentSummary(AdminPdfCounts):
    attention_total: int = 0
    attention_limit: int = 200
    attention: list[AdminPdfAttentionDocument] = Field(default_factory=list)
    by_day: list[AdminPdfDayCounts] = Field(default_factory=list)
    by_period: list[AdminPdfPeriodCounts] = Field(default_factory=list)


class ConversionFeedbackRequest(BaseModel):
    answer: Literal["yes", "no"] | None = None


class ConversionFeedbackSummary(BaseModel):
    offered_count: int = 0
    yes_count: int = 0
    no_count: int = 0
    unanswered_count: int = 0
    yes_people: int = 0
    no_people: int = 0
    unanswered_people: int = 0


class CourseFunnelMetrics(BaseModel):
    source: Literal["conversao", "pagina", "email"]
    cta_view_people: int = 0
    cta_click_people: int = 0
    page_view_people: int = 0
    outbound_click_people: int = 0
    cta_ctr: float | None = None
    page_ctr: float | None = None


class ProductInterestItem(BaseModel):
    product: str
    label: str
    clicks_count: int = 0
    visitors_count: int = 0


class ProductsInterestMetrics(BaseModel):
    views_count: int = 0
    visitors_count: int = 0
    whatsapp_clicks_count: int = 0
    interested_visitors_count: int = 0
    interest_rate: float | None = None
    products: list[ProductInterestItem] = Field(default_factory=list)


class AdminOverviewResponse(BaseModel):
    products_interest: ProductsInterestMetrics | None = None
    course_id: str = "dcne"
    course_funnel: list[CourseFunnelMetrics] = Field(default_factory=list)
    days: int
    start_at: str
    end_at: str
    timezone: str
    summary: AdminDashboardSummary
    checkout_funnel: AdminDashboardCheckoutFunnel
    commercial_interest: list[AdminDashboardCommercialInterestItem]


class AdminDashboardResponse(BaseModel):
    course_id: str = "dcne"
    course_funnel: list[CourseFunnelMetrics] = Field(default_factory=list)
    conversion_feedback: ConversionFeedbackSummary = Field(default_factory=ConversionFeedbackSummary)
    days: int
    start_at: str
    end_at: str
    timezone: str
    summary: AdminDashboardSummary
    identities: AdminDashboardIdentityBreakdown
    daily: list[AdminDashboardDailyItem]
    top_errors: list[AdminDashboardErrorItem]
    top_quality_issues: list[AdminDashboardQualityIssueItem]
    canonical_capture: AdminDashboardCanonicalCaptureSummary
    document_types: AdminDashboardDocumentTypeSummary
    statement_periods: AdminStatementPeriodSummary = Field(default_factory=AdminStatementPeriodSummary)
    pdf_documents: AdminPdfDocumentSummary = Field(default_factory=AdminPdfDocumentSummary)
    checkout_funnel: AdminDashboardCheckoutFunnel
    commercial_interest: list[AdminDashboardCommercialInterestItem]
    heavy_users: list[AdminDashboardHeavyUserItem]
    returning_heavy_users: list[AdminDashboardHeavyUserItem]
    ocr_heavy_users: list[AdminDashboardHeavyUserItem]
    layouts: list[AdminDashboardLayoutItem]
    recent_attention: list[AdminDashboardAttentionItem]


class AdminActiveUserTopModel(BaseModel):
    model: str
    count: int


class AdminActiveUserDownloadFormat(BaseModel):
    format: str
    count: int


class AdminActiveUserItem(BaseModel):
    course_page_views: int = 0
    course_outbound_clicks: int = 0
    last_course_page_view_at: str | None = None
    last_course_outbound_click_at: str | None = None
    identity_type: str
    identity_reference: str
    display_name: str
    email: str | None = None
    plan_code: str
    marketing_contact_allowed: bool
    conversions: int
    pages: int
    successes: int
    review: int
    failures: int
    transactions: int
    active_days: int
    is_returning: bool
    last_activity_at: str | None = None
    top_models: list[AdminActiveUserTopModel]
    plans_page_views: int
    plan_cta_clicks: int
    checkout_entries: int
    downloads_total: int
    download_formats: list[AdminActiveUserDownloadFormat]
    purchase_score: int
    purchase_profile: str
    purchase_reasons: list[str]


class AdminActiveUsersSummary(BaseModel):
    active_people: int
    registered_people: int
    anonymous_people: int
    pages_total: int
    successes: int
    failures: int
    hot_prospects: int
    checkout_people: int
    download_people: int


class AdminActiveUserListResponse(BaseModel):
    course_id: str = "dcne"
    days: int
    start_at: str
    end_at: str
    timezone: str
    summary: AdminActiveUsersSummary
    items: list[AdminActiveUserItem]
    total: int
    limit: int
    offset: int


class PlanCatalogItem(BaseModel):
    team_seats: int | None = None
    id: str
    code: str
    name: str
    version: int
    currency: str
    price_cents: int
    billing_period: str
    quota_mode: str
    quota_limit: int
    quota_window_days: int
    max_upload_size_bytes: int
    max_pages_per_file: int
    max_pages_per_file_ocr: int
    batch_conversion_enabled: bool
    batch_max_files: int


class PlanCatalogResponse(BaseModel):
    items: list[PlanCatalogItem]


class AdminActivatePlanRequest(BaseModel):
    user_id: str
    plan_code: str


class AdminActivatePlanResponse(BaseModel):
    user_id: str
    plan_code: str
    plan_name: str
    plan_version: int
    quota_mode: str
    quota_limit: int


class CheckoutIntentRequest(BaseModel):
    user_token: str | None = None
    plan_code: str = Field(max_length=80)
    name: str = Field(max_length=200)
    email: str = Field(max_length=320)
    whatsapp: str = Field(max_length=40)
    document: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=10000)
    accepted_terms: bool = False


class CheckoutIntentResponse(BaseModel):
    intent_id: str
    status: str
    created_at: str
    updated_at: str
    plan_code: str
    plan_name: str
    price_cents: int
    currency: str
    billing_period: str
    payment_link: str | None = None
    payment_link_sent_at: str | None = None
    released_at: str | None = None
    next_step: str
    admin_delivery_mode: str
    customer_delivery_mode: str
    message: str


class CheckoutIntentStatusResponse(BaseModel):
    notification_status: str | None = None
    intent_id: str
    status: str
    created_at: str
    updated_at: str
    plan_code: str
    plan_name: str
    price_cents: int
    currency: str
    billing_period: str
    payment_link: str | None = None
    payment_link_sent_at: str | None = None
    released_at: str | None = None
    next_step: str


class CheckoutOpenIntentsResponse(BaseModel):
    items: list[CheckoutIntentStatusResponse]


class CheckoutIntentPaymentLinkRequest(BaseModel):
    payment_link: str


class AdminCheckoutIntentItem(BaseModel):
    notification_status: str | None = None
    receipt_status: str | None = None
    intent_id: str
    status: str
    next_step: str
    created_at: str
    updated_at: str
    user_id: str
    plan_code: str
    plan_name: str
    price_cents: int
    currency: str
    billing_period: str
    customer_name: str
    customer_email: str
    customer_whatsapp: str
    customer_document: str | None = None
    customer_notes: str | None = None
    payment_link: str | None = None
    payment_link_sent_at: str | None = None
    released_at: str | None = None


class AdminCheckoutIntentListResponse(BaseModel):
    items: list[AdminCheckoutIntentItem]
    total: int
    limit: int
    offset: int


class AdminCheckoutIntentEventItem(BaseModel):
    event_id: str
    intent_id: str
    event_type: str
    event_message: str
    actor_kind: str
    actor_user_id: str | None = None
    payload_json: str | None = None
    created_at: str


class AdminCheckoutIntentHistoryResponse(BaseModel):
    intent_id: str
    items: list[AdminCheckoutIntentEventItem]


class AdminUserItem(BaseModel):
    user_id: str
    name: str
    email: str
    is_admin: bool
    is_active: bool
    initial_access_pending: bool = False
    email_verification_status: str = "verified"
    email_verified_at: str | None = None
    created_at: str
    updated_at: str
    login_count: int = 0
    local_login_count: int = 0
    google_login_count: int = 0
    last_login_at: str | None = None


class AdminUserListResponse(BaseModel):
    items: list[AdminUserItem]
    total: int
    limit: int
    offset: int


class AdminMarketingContactItem(BaseModel):
    user_id: str
    name: str
    email: str
    is_active: bool
    email_verification_status: str = "verified"
    product_updates_opted_in_at: str | None = None
    product_updates_consent_version: int | None = None
    created_at: str


class AdminMarketingContactListResponse(BaseModel):
    items: list[AdminMarketingContactItem]
    total: int
    limit: int
    offset: int


class AdminSetUserRoleRequest(BaseModel):
    user_id: str
    is_admin: bool


class AdminSetUserStatusRequest(BaseModel):
    user_id: str
    is_active: bool


class AdminUserRoleEventItem(BaseModel):
    event_id: str
    target_user_id: str
    target_email: str
    event_type: str
    actor_user_id: str | None = None
    actor_email: str | None = None
    previous_is_admin: bool
    new_is_admin: bool
    created_at: str


class AdminUserRoleHistoryResponse(BaseModel):
    user_id: str
    items: list[AdminUserRoleEventItem]


class AdminUserLoginEventItem(BaseModel):
    event_id: str
    user_id: str
    auth_method: str
    created_at: str


class AdminUserLoginHistoryResponse(BaseModel):
    user_id: str
    items: list[AdminUserLoginEventItem]


class ClientConversionItem(BaseModel):
    processing_id: str
    created_at: str
    filename: str
    model: str
    conversion_type: str
    status: str
    transactions_count: int | None = None
    pages_count: int | None = None


class ClientConversionsResponse(BaseModel):
    items: list[ClientConversionItem]


class ContactResponse(BaseModel):
    status: str
    delivery_mode: str
    provider_message_id: str | None = None
