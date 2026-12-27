"""Closed vocabulary for transport diagnostics. Never log documents or identifiers of owners."""
import os
import re
from uuid import uuid4

TRACE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
REASONS = frozenset("""
    identity_missing access_invalid access_missing anonymous_invalid identity_changed
    weekly_quota_exceeded monthly_pages_quota_exceeded monthly_document_quota_exceeded
    team_pages_unavailable quota_exceeded public_request_limit batch_plan_required
    conversion_capacity_exceeded conversion_queue_temporarily_unavailable conversion_batch_temporarily_unavailable
    async_conversion_disabled conversion_upload_not_ready upload_failed processing_failed
    invalid_pdf_content unsupported_document_type file_too_large pages_limit_exceeded password_protected_pdf
    unsupported_type insufficient_text cross_page_transaction_split fiscal_invoice ocr_service_unavailable
    completed completed_with_errors failed expired retrying queued processing uploading
""".split())
ALIASES = {
    "QuotaExceededError": "quota_exceeded", "InvalidUserTokenError": "access_invalid",
    "InvalidFileContentError": "invalid_pdf_content", "UnsupportedDocumentContentError": "unsupported_document_type",
    "MaxPagesPerFileExceededError": "pages_limit_exceeded", "FileTooLargeError": "file_too_large",
    "CrossPageTransactionSplitError": "cross_page_transaction_split",
    "TimeoutError": "timeout", "ConnectionError": "unavailable", "OSError": "unavailable",
    "OcrFinancialAmbiguityError": "interpretation", "PdfFinancialValidationError": "interpretation",
    "MonetaryPrecisionError": "interpretation", "ConflictingPostingError": "interpretation",
}


def reason(code, default):
    if not isinstance(code, str):
        return default
    return code if code in REASONS else ALIASES.get(code, default)


def trace_id(value: str | None) -> str:
    return value if value and TRACE.fullmatch(value) else str(uuid4())


def release() -> str:
    value = os.getenv("APP_RELEASE") or os.getenv("RENDER_GIT_COMMIT") or ""
    return value[:12] if re.fullmatch("[0-9a-f]{7,64}", value) else "unknown"


def quota_reason(identity) -> str:
    if identity.plan_code == "equipe":
        return "team_pages_unavailable"
    return {"pages": "monthly_pages_quota_exceeded", "document_conversion": "monthly_document_quota_exceeded"}.get(
        identity.quota_mode, "weekly_quota_exceeded"
    )
