"""One best-effort observation per completed pipeline or committed conversion edit.

Only the closed vocabulary below may cross the process boundary. Neither the
input nor the assessment (including exceptions) is safe to log.
"""
import json
import os
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass

PREFIX = "conversion_assessment "
MAX_ROWS = 5000
_pending = ContextVar("assessment_shadow", default=None)

VERSIONS = {"schema": 1, "policy": "shadow.v1", "baseline": "2026-10-26.v3"}
BASE = {
    "product": {"free", "pro", "unknown"},
    "phase": {"initial", "edit", "restore"},
    "outcome": {"assessed", "inconclusive", "failed", "missing", "oversize", "incompatible"},
}
SINGLE = {
    "v3": {"clean", "review"},
    "confidence": {"low", "medium", "high", "unknown"},
    "movements": {"observed", "inferred", "no_activity", "unknown", "ambiguous"},
    "coverage": {"grid_checked", "partial", "discontinuous", "unknown"},
    "review": {"none", "information", "caveat", "required"},
    "csv": {"listed", "error", "unavailable", "unknown"},
    "xlsx": {"listed", "error", "unavailable", "unknown"},
}
_IDENTITY = ("bank_code", "bank_branch", "account_number", "account_type", "currency")
MULTIPLE = {
    "v3_reasons": {"no_transactions", "row_warnings", "balance_inconsistency", "generic_layout",
                   "layout_confidence_missing", "layout_confidence_below_95", "parser_missing"},
    "reasons": {
        "ambiguous_block", "ambiguous_control", "ambiguous_occurrence", "balance_bounds_unavailable",
        "balance_consistency_failed", "balance_difference", "block_review", "count_mismatch", "coverage_gap",
        "coverage_overlap", "coverage_unconfirmed", "currency_conflict", "document_period_unavailable",
        "existing_export_error", "financial_validation_failed", "invalid_evidence", "manual_review_recommended",
        "missing_provenance", "no_movement_evidence", "opening_balance_ambiguous", "opening_inferred_from_posting",
        "opening_scope_unknown", "original_control_unconfirmed", "partial_statement", "rejected_control",
        "review_required", "shared_operation_reference", "statement_validation_failed", "unlocated_warning",
        "unsupported_document", "unsupported_evidence", "unknown_currency", "scope_collision", "masked_account",
        "low_confidence_band", "medium_confidence_band", "high_confidence_band",
        "complete_movement_section_and_printed_controls_validated", "opening_inferred_from_closing",
        "printed_summary_balance_mismatch", "printed_totals_differ_from_extracted_movements", "no_printed_balance_controls",
        "ambiguous_override", "destination_unconfirmed", "invalid_account_type", "incomplete_original_currency",
        "statement_blocks_not_contiguous", "ocr_unresolved_rows", "ocr_control_confidence_unconfirmed",
        "ocr_amount_confidence_unconfirmed", "ocr_date_confidence_unconfirmed", "net_change",
        "period", "ledger", "ledger_date", "amount_sign_from_printed_balances", "other", *_IDENTITY,
    },
    "controls": {"supported", "unconfirmed", "contradictory", "ambiguous", "absent", "not_applicable", "unknown"},
    "interval": {"supported", "contradictory", "dependent"},
    "inference": {"opening", "amount", "balance", "sign"},
    "basis": {"posting", "closing", "unknown"},
    "ofx": {"blocked", "confirmation_required", "incomplete", "ready"},
    **{key: {"printed", "calculated", "manual", "unknown", "absent"} for key in ("opening", "closing")},
    **{key: {"document", "inferred", "manual", "unknown", "default"} for key in _IDENTITY},
}


@dataclass
class _Observation:
    product: str | None
    phase: str
    snapshot: dict | None = None
    outcome: str | None = None


def completed(product):
    """Only an acknowledged new job can emit an initial observation."""
    pending = _pending.get()
    if pending is not None:
        pending.product = product


def capture(snapshot, *, edits=None):
    """Retain only assessment inputs until the surrounding operation succeeds."""
    pending = _pending.get()
    if pending is None:
        return
    try:
        if pending.snapshot is not None or pending.outcome:
            pending.snapshot = None
            pending.outcome = "missing"
            return
        if pending.phase == "edit" and any(edit.get("action") == "restore" for edit in edits or ()):
            pending.phase = "restore"
        rows = snapshot.get("report_transactions")
        if not isinstance(rows, list) or (not rows and snapshot.get("preview_transactions")):
            pending.outcome = "missing"
        elif len(rows) > MAX_ROWS or len(snapshot.get("document_parts") or ()) > MAX_ROWS:
            pending.outcome = "oversize"
        else:
            # No duplicate preview, receipt history or structured transaction list.
            data = {k: v for k, v in snapshot.items() if k not in {
                "edit_operations", "legacy_edit_operations", "preview_before_after", "quality_issues", "source_descriptions",
            }}
            if rows:
                data.pop("preview_transactions", None)
            data["structured_result"] = {"export": (snapshot.get("structured_result") or {}).get("export")}
            pending.snapshot = data
    except Exception:
        pending.outcome = "failed"


@contextmanager
def observation(product=None, *, revision=False):
    if os.getenv("CONVERSION_ASSESSMENT_SHADOW") != "1":
        yield
        return
    pending = _Observation(product, "edit" if revision else "initial")
    token = _pending.set(pending)
    try:
        yield
        if pending.product is not None and (not revision or pending.snapshot is not None or pending.outcome):
            _record(pending)
    finally:
        pending.snapshot = None
        _pending.reset(token)


def _write(line):
    sys.stderr.write(line + "\n")


def _record(pending):
    try:
        product = pending.product
        base = dict(VERSIONS, product=product if product in BASE["product"] else "unknown", phase=pending.phase)
        try:
            if pending.snapshot is None:
                result = {"outcome": pending.outcome or "missing"}
            else:
                result = _evaluate(pending.snapshot)
        except Exception:
            result = {"outcome": "failed"}
        event = {**base, **result}
        if not valid_event(event):
            event = {**base, "outcome": "incompatible"}
        _write(PREFIX + json.dumps(event, separators=(",", ":"), sort_keys=True))
    except Exception:
        # A broken log stream is not a reason to retry a financial operation.
        pass


def _evaluate(data):
    from app.application.conversion_assessment import assess_snapshot
    from app.application.conversion_quality import assess_conversion_quality

    metrics = data.get("pdf_processing_metrics") or {}
    current = assess_conversion_quality(
        status="success", conversion_type=data["file_type"], transactions_count=data["transactions_total"],
        layout_name=data.get("layout_inference_name"), layout_confidence=data.get("layout_inference_confidence"),
        selected_parser=metrics.get("selected_parser"), warning_count=metrics.get("canonical_warning_transactions_count"),
        balance_failed=metrics.get("balance_consistency_failed"), parser_confidence_band=metrics.get("confidence_band"),
    )
    # Isolate mutable nested structures, including those shared with a response.
    quality = assess_snapshot(deepcopy(data))
    if current.rule_version != VERSIONS["baseline"] or quality.policy_version != VERSIONS["policy"]:
        return {"outcome": "incompatible"}
    blocks = quality.blocks
    reasons = set(quality.reasons)
    for block in blocks:
        reasons.update(block.reasons)
    if reasons - MULTIPLE["reasons"]:
        reasons.add("other")
    uncertain = (not blocks or quality.movements in {"unknown", "ambiguous"}
                 or "unlocated_warning" in reasons or "ambiguous_block" in reasons)
    return {
        "outcome": "inconclusive" if uncertain else "assessed",
        "v3": current.status, "v3_reasons": sorted(set(current.reason_codes)),
        "reasons": sorted(reasons & MULTIPLE["reasons"]),
        "confidence": quality.confidence if quality.confidence in SINGLE["confidence"] else "unknown",
        "movements": quality.movements, "coverage": quality.coverage, "review": quality.review,
        "csv": quality.csv, "xlsx": quality.xlsx,
        "controls": sorted({b.controls for b in blocks}),
        "opening": sorted({b.opening.origin for b in blocks}),
        "closing": sorted({b.closing.origin for b in blocks}),
        "interval": sorted({i.status for b in blocks for i in b.intervals}),
        "inference": sorted({i.field for i in quality.inferences}),
        "basis": sorted({i.basis if i.basis in MULTIPLE["basis"] else "unknown"
                         for i in quality.inferences if i.field == "opening"}),
        "ofx": sorted({b.ofx for b in blocks}),
        **{key: sorted({dict(b.identity)[key] for b in blocks}) for key in _IDENTITY},
    }


def valid_event(event):
    """Also validate untrusted log input before grouping or printing any label."""
    if not isinstance(event, dict) or any(type(event.get(k)) is not type(v) or event[k] != v for k, v in VERSIONS.items()):
        return False
    assessed = event.get("outcome") in ("assessed", "inconclusive")
    single = BASE | SINGLE if assessed else BASE
    multiple = MULTIPLE if assessed else {}
    return (event.keys() == VERSIONS.keys() | single.keys() | multiple.keys()
            and all(type(event[k]) is str and event[k] in allowed for k, allowed in single.items())
            and all(type(event[k]) is list and len(event[k]) <= len(allowed)
                    and all(type(v) is str and v in allowed for v in event[k])
                    and event[k] == sorted(set(event[k])) for k, allowed in multiple.items()))
