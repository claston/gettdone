"""Reproject a single statement from its saved evidence, never from the previous edit."""
from dataclasses import asdict, replace
from hashlib import sha256
from json import dumps

from app.application.balance_checks import parse_balance_check, statement_balance_check
from app.application.normalization.balance import calculate_running_balances, resolve_descending_running_balance
from app.application.pdf_review_guidance import review_metrics

_REVIEW_METRICS = ("balance_validation_status", "financial_controls_validated", "export_recommendation",
                   "export_recommendation_reason", "ocr_balance_arithmetic_matches")


def movement_signature(rows):
    # No memo or annotations. Stable identities distinguish legitimate repetitions.
    return sha256(dumps([(r.transaction_id, r.date, r.amount) for r in rows if not r.is_deleted]).encode()).hexdigest()


def _source(content, rows, part):
    metrics = content["pdf_processing_metrics"]
    # Already reviewed legacy snapshots may carry a calculated closing in the
    # summary. Only a scoped observation can supersede that compatibility field.
    bounds = {key: content.get(key + "_balance") for key in ("opening", "closing")}
    for control in part.get("balance_controls", []):
        kind = control["kind"]
        if control.get("nature") == "ledger" and part.get(kind + "_origin") == "printed":
            bounds[kind] = float(control["amount"])
    return {
        "signature": movement_signature(rows),
        "descending": (rows[0].date > rows[-1].date or
                       resolve_descending_running_balance(rows, layout_name=content.get("layout_inference_name"))),
        **bounds,
        "check": content.get("statement_balance_check"),
        "metrics": {k: metrics[k] for k in _REVIEW_METRICS if k in metrics},
        "part": {k: part[k] for k in ("requires_review", "calculated_closing_balance") if k in part},
        "positions": {r.transaction_id: [r.running_balance, asdict(r.balance_check) if r.balance_check else None]
                      for r in rows if r.running_balance is not None or r.balance_check},
        "balance_warnings": [r.transaction_id for r in rows if "balance_consistency_failed" in r.warning_types],
    }


def supports_statement_review(content):
    """Only single, identified statements with a common financial scope."""
    metrics = content.get("pdf_processing_metrics") or {}
    rows = content.get("report_transactions") or content.get("preview_transactions")
    return bool(metrics.get("selected_parser") and rows and not content.get("financial_document")
                and not metrics.get("balance_bounds_unavailable") and not metrics.get("statement_blocks_count")
                and content.get("ofx_account_type") != "credit_card"
                and len(content["preview_transactions"]) == len(rows)
                and all(r.get("transaction_id") and not r.get("statement_account") for r in rows))


def batch_balance_projection(content):
    if content.get("file_type") == "ofx" and content.get("document_parts"):
        return {"document_parts": content["document_parts"]}
    # Canonical storage projects its own snapshot in the SQL transaction.
    if content.get("authority") == "postgres_v1" or not supports_statement_review(content):
        return {}
    metrics = review_metrics(content)
    return {"document_parts": content.get("document_parts", []),
            "pdf_processing_metrics": {k: metrics[k] for k in _REVIEW_METRICS if k in metrics}}


def _restore_evidence(content, source, part, preview, report):
    # Restore only fields owned by the balance projection. Keep all unrelated
    # edits, receipts, source regions, annotations and version metadata intact.
    metrics = content["pdf_processing_metrics"]
    for key in _REVIEW_METRICS:
        metrics.pop(key, None)
    metrics.update(source["metrics"])
    if part:
        part.pop("calculated_closing_balance", None)
        part.update(source["part"])
    content["statement_balance_check"] = source["check"]
    original_warnings = set(source["balance_warnings"])
    for left, right in zip(preview, report, strict=True):
        position, check = source["positions"].get(right.transaction_id, (None, None))
        left.running_balance = right.running_balance = position
        left.balance_check = right.balance_check = parse_balance_check(check)
        for row in (left, right):
            if row.transaction_id not in original_warnings and "balance_consistency_failed" in row.warning_types:
                row.warning_types.remove("balance_consistency_failed")


def review_statement_balances(content, original, preview, report, overrides):
    """Keep the original financial observations separate from the edited series."""
    if not supports_statement_review(content):
        return False
    metrics = content["pdf_processing_metrics"]
    part = next((p for p in content.get("document_parts") or [] if "opening_origin" in p), {})
    source = content.get("_review_balance_source")
    if source is None:
        source = content["_review_balance_source"] = _source(content, original, part)
    manual_open, manual_close = overrides.get("opening_balance"), overrides.get("closing_balance")
    opening = manual_open if manual_open is not None else source["opening"]
    content["opening_balance"] = opening
    content["closing_balance"] = manual_close if manual_close is not None else source["closing"]
    _restore_evidence(content, source, part, preview, report)
    unchanged = source["signature"] == movement_signature(report)
    if unchanged and manual_open is None and manual_close is None:
        content.pop("_review_balance_source")
        return True
    metrics.update(financial_controls_validated=0, balance_validation_status="review_required",
                   export_recommendation="review_recommended")
    if "ocr_balance_arithmetic_matches" in metrics:
        metrics["ocr_balance_arithmetic_matches"] = 0
    if unchanged and manual_open is None:
        return True

    content["statement_balance_check"] = None
    if source["descending"]:
        preview, report = preview[::-1], report[::-1]
    active = [r for r in report if not r.is_deleted]
    dates = [r.date for r in active]
    period = part.get("period")
    scoped = (not metrics.get("partial_statement") and dates == sorted(dates)
              and (not part or "calculated_closing_balance" in source["part"])
              and (not period or all(period["start_date"] <= day <= period["end_date"] for day in dates)))
    if not scoped or opening is None:
        if part:
            part["requires_review"] = True
            part.pop("calculated_closing_balance", None)
            for left, right in zip(preview, report, strict=True):
                if right.source_sequence not in part.get("printed_position_sequences", []):
                    left.running_balance = right.running_balance = None
        return True

    calculated = calculate_running_balances(preview, report, opening)
    if part:
        part["calculated_closing_balance"] = calculated
        part["requires_review"] = True
        _check_positions(source, part, opening, active, preview, report)
    _check_closing(content, source, part, len(active), manual_open)
    return True


def _check_positions(source, part, opening, active, preview, report):
    # Only the reader knows which positions were printed. Keep their values
    # separately from the revised series, even across a deletion and restore.
    printed = set(part.get("printed_position_sequences", []))
    credits = outflows = 0
    for count, row in enumerate(active, 1):
        credits += max(row.amount, 0)
        outflows += min(row.amount, 0)
        if row.source_sequence in printed and row.transaction_id in source["positions"]:
            position = source["positions"][row.transaction_id][0]
            row.balance_check = statement_balance_check(opening, credits, outflows, position, count)
            if row.balance_check and "balance_consistency_failed" not in row.warning_types:
                row.warning_types.append("balance_consistency_failed")
    for left, right in zip(preview, report, strict=True):
        left.balance_check = right.balance_check
        left.warning_types = list(right.warning_types)


def _check_closing(content, source, part, count, manual_open):
    metrics = content["pdf_processing_metrics"]
    closing = source["closing"]
    if part:
        independent = part.get("opening_origin") == "printed" and part.get("closing_origin") == "printed"
    else:
        independent = (source["check"] is not None
                       or source["metrics"].get("financial_controls_validated") and metrics.get("printed_balance_checks")
                       or metrics.get("printed_opening_balance") is not None and metrics.get("printed_closing_balance") is not None)
    if independent and closing is not None:
        check = statement_balance_check(content["opening_balance"], content["total_inflows"], content["total_outflows"],
                                        closing, count, net_yield=metrics.get("printed_net_yield"))
        if check:
            reference = next((c for c in part.get("balance_controls", [])
                              if c["kind"] == "opening" and c["nature"] == "ledger"), None)
            if reference and manual_open is None:
                check = replace(check, reference_date=reference["date"], reference_page=reference["page"],
                                reference_line=reference["line"])
            content["statement_balance_check"] = asdict(check)
            metrics["export_recommendation_reason"] = "printed_summary_balance_mismatch"
