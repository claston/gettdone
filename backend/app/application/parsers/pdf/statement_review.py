"""Application policy: readable movements remain exportable with review warnings."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace

from app.application.errors import PdfFinancialValidationError
from app.application.normalization.canonical_metrics import build_canonical_quality_metrics
from app.application.parsers.pdf.statement_completeness import validate_statement_completeness

_CONTROL_WARNINGS = ContextVar("statement_control_warnings", default=None)

# These transformations consumed the ledger equation. Unlike a simultaneous
# check against an independent printed total, repeating it adds no evidence.
INFERRED_AMOUNTS = frozenset({
    "amount_inferred_from_balances", "amount_sign_from_printed_balances",
    "native_amount_recovered_from_balances", "ocr_amount_recovered_from_balances",
})
BALANCE_DEPENDENCIES = INFERRED_AMOUNTS | {
    "ocr_balance_recovered_from_context", "ocr_balance_sign_validated_from_ledger",
    "balance_indicator_from_independent_controls",
}


def review_balance_dependencies(result):
    canonical = result.canonical_transactions or []
    if ("derived_opening_balance" in result.parse_metrics and canonical and not any(row.warnings for row in canonical)):
        # Quality consumers also use warning counts. This is document-level
        # evidence, not a suspected error on the first movement.
        canonical = [replace(canonical[0], warnings=["manual_review_recommended"]), *canonical[1:]]
        return replace(result, canonical_transactions=canonical,
                       parse_metrics={**result.parse_metrics, **build_canonical_quality_metrics(canonical)})
    if not any(BALANCE_DEPENDENCIES.intersection(row.warnings) for row in canonical):
        return result
    metrics = dict(result.parse_metrics)
    metrics.update(financial_controls_validated=0, confidence_band="low", export_recommendation="review_recommended")
    if metrics.get("balance_validation_status") not in (
            "review_required", "opening_inferred_from_posting", "opening_inferred_from_closing"):
        metrics.update(balance_validation_status="review_required", export_recommendation_reason="balance_dependent_inference")
    return replace(result, parse_metrics=metrics)


@contextmanager
def statement_review_scope():
    warnings = []
    token = _CONTROL_WARNINGS.set(warnings)
    try:
        yield warnings
    finally:
        _CONTROL_WARNINGS.reset(token)


@contextmanager
def statement_review_attempt():
    """Retries keep their own warnings; standalone strict readers stay strict."""
    if _CONTROL_WARNINGS.get() is None:
        yield
    else:
        with statement_review_scope():
            yield


def financial_mismatch(message=None):
    """Only arithmetic checks may be softened; parsing/geometry guards still fail."""
    warnings = _CONTROL_WARNINGS.get()
    if warnings is None:
        raise PdfFinancialValidationError(message)
    warnings.append("financial_validation_failed")


def document_period_unavailable():
    warnings = _CONTROL_WARNINGS.get()
    if warnings is not None and "document_period_unavailable" not in warnings:
        warnings.append("document_period_unavailable")


def apply_statement_review(result, *, validation_failed=False):
    result = review_balance_dependencies(result)
    observed = _CONTROL_WARNINGS.get() or []
    validation_failed = (validation_failed or bool(result.parse_metrics.get("statement_validation_failed"))
                         or "financial_validation_failed" in observed)
    period_missing = bool(result.parse_metrics.get("document_period_unavailable")) or "document_period_unavailable" in observed
    pages = result.source_page_texts or ()
    partial = bool(result.parse_metrics.get("partial_statement")) or (
        not result.parse_metrics.get("document_coverage_validated") and validate_statement_completeness(pages))
    if not partial and not validation_failed and not period_missing:
        return result
    warnings = ["manual_review_recommended"]
    if partial:
        warnings.append("partial_statement")
    # A block-local mismatch already has a source. Moving it to the first
    # posting of another block would reject that block's independent control.
    if validation_failed and not (result.block_evidence and any(
            "financial_validation_failed" in row.warnings for row in result.canonical_transactions or [])):
        warnings.append("financial_validation_failed")
    if period_missing:
        warnings.append("document_period_unavailable")
    canonical = list(result.canonical_transactions or [])
    if canonical:
        canonical[0] = replace(canonical[0], warnings=list(dict.fromkeys([*canonical[0].warnings, *warnings])))
    metrics = {**result.parse_metrics, **build_canonical_quality_metrics(canonical),
               "statement_validation_failed": int(validation_failed),
               "partial_statement": int(partial), "financial_controls_validated": 0,
               "confidence_band": "low", "balance_validation_status": "review_required",
               "export_recommendation": "review_recommended",
               "export_recommendation_reason": "partial_statement" if partial else "financial_validation_failed"
               if validation_failed else "document_period_unavailable"}
    if period_missing:
        metrics["document_period_unavailable"] = 1
    return replace(result, canonical_transactions=canonical, parse_metrics=metrics)
