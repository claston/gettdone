"""Reproject statements from their saved evidence, never from the previous edit."""
from dataclasses import asdict, replace
from decimal import Decimal
from hashlib import sha256
from json import dumps

from app.application.balance_checks import compare_positions, parse_balance_check, statement_balance_check
from app.application.balance_publication import original_observed
from app.application.normalization.balance import calculate_running_balances, posting_bounds, resolve_descending_running_balance
from app.application.normalization.money import money_float
from app.application.ofx_writer import format_ofx_date
from app.application.parsers.ofx_statements import ofx_instant
from app.application.pdf_review_guidance import review_metrics

_REVIEW_METRICS = ("balance_validation_status", "financial_controls_validated", "export_recommendation",
                   "export_recommendation_reason", "ocr_balance_arithmetic_matches")
_INTERVAL_METRICS = ("printed_interval_discrepancies", "balance_consistency_checked", "balance_consistency_failed",
                     "printed_balance_checks")


def _projection_keys(part):
    if part.get("grid_controls") or part.get("printed_position_sequences"):
        return _REVIEW_METRICS + _INTERVAL_METRICS
    return _REVIEW_METRICS


def movement_signature(rows):
    # No memo or annotations. Stable identities distinguish legitimate repetitions.
    return sha256(dumps([(r.transaction_id, r.date, r.amount) for r in rows if not r.is_deleted]).encode()).hexdigest()


def review_account_block(part, before, after):
    """Keep the first active sequence and net, independent of the source format."""
    scope = part["statement_account"]
    baseline = part.get("original_movements") or movement_signature(before)
    if baseline == movement_signature(after):
        part.pop("original_movements", None)
        return None

    def net(rows):
        return sum((Decimal(str(r.amount)) for r in rows if not r.is_deleted), Decimal(0))

    # Always compare with the first version, even across edits and reloads.
    # An older, already edited snapshot may have only a signature.
    previous = scope.get("ofx_review") or scope.get("account_review") or {}
    original = previous.get("original_net") if scope.get("edited") else net(before)
    reviewed = net(after)
    part["original_movements"] = baseline
    review = {
        "original_net": money_float(original) if original is not None else None,
        "reviewed_net": money_float(reviewed),
        "net_change": money_float(reviewed - Decimal(str(original))) if original is not None else None,
    }
    if not scope.get("ofx_native"):
        # Printed dates include both days, unlike the OFX search interval.
        days = [r.date for r in after if not r.is_deleted]
        if scope.get("period_start") and any(day < scope["period_start"] for day in days):
            review["outside_start"] = True
        if scope.get("period_end") and any(day > scope["period_end"] for day in days):
            review["outside_end"] = True
        return review

    # OFX 3.2.7. A server can return older postings. Only a newly assigned
    # date can invalidate an existing bound. Edited dates export at midnight.
    start, end = ofx_instant(scope.get("dtstart")), ofx_instant(scope.get("dtend"))
    for row in after:
        if row.is_deleted:
            continue
        day = row.date.replace("-", "")
        posted = row.statement_account.get("ofx_source", {}).get("dtposted", "")
        if posted[:8] == day:
            continue
        posting = ofx_instant(format_ofx_date(row.date))
        if start and posting < start:
            review["outside_start"] = True
        if end and posting >= end:
            review["outside_end"] = True
    return review


def project_account_balances(source, part, before, preview, report, review, eligible):
    """Keep original PDF positions and eligibility separate from the revised series."""
    scope = part["statement_account"]
    key = scope["block_id"]
    blocks = source["blocks"]
    if not review:
        saved = blocks.pop(key, None)
        if saved:
            part["requires_review"] = saved["requires_review"]
            for row in preview + report:
                row.running_balance = saved["positions"].get(row.transaction_id)
        return

    if key not in blocks:
        blocks[key] = {"requires_review": part["requires_review"], "eligible": eligible,
                       "positions": {r.transaction_id: r.running_balance for r in before}}
    part["requires_review"] = True
    review["ledger_eligible"] = blocks[key]["eligible"]
    opening = scope.get("opening_balance")
    comparable = not (review.get("outside_start") or review.get("outside_end"))
    calculated = calculate_running_balances(preview, report, opening if comparable else None)
    if calculated is not None:
        review["calculated_closing_balance"] = calculated
        if review["ledger_eligible"]:
            review["difference"] = round(scope["closing_balance"] - calculated, 2)


def review_account_metrics(content):
    metrics = content["pdf_processing_metrics"]
    source = content["_review_balance_source"]
    if source["blocks"]:
        metrics.update(financial_controls_validated=0, export_recommendation="review_recommended",
                       export_recommendation_reason="statement_account_edited", balance_validation_status="review_required")
        if "ocr_balance_arithmetic_matches" in metrics:
            metrics["ocr_balance_arithmetic_matches"] = 0
    else:
        _restore_metrics(metrics, source)
        content.pop("_review_balance_source")


def account_source(content):
    metrics = content["pdf_processing_metrics"]
    return content.setdefault("_review_balance_source", {
        "metrics": {k: metrics[k] for k in _REVIEW_METRICS if k in metrics}, "blocks": {},
    })


def _source(content, rows, part):
    metrics = content["pdf_processing_metrics"]
    # Already reviewed legacy snapshots may carry a calculated closing in the
    # summary. Only a scoped observation can supersede that compatibility field.
    bounds = {key: content.get(key + "_balance") for key in ("opening", "closing")}
    for control in part.get("balance_controls", []):
        kind = control["kind"]
        if control.get("nature") == "ledger" and part.get(kind + "_origin") == "printed":
            bounds[kind] = float(control["amount"])
    chain = posting_bounds(rows) if rows[0].date == rows[-1].date else None
    descending = (bool(metrics["column_dates_descending"]) if "column_dates_descending" in metrics else
                  chain.descending if chain else rows[0].date > rows[-1].date or
                  resolve_descending_running_balance(rows, layout_name=content.get("layout_inference_name")))
    return {
        "signature": movement_signature(rows),
        "descending": descending,
        **bounds,
        "check": content.get("statement_balance_check"),
        "metrics": {k: metrics[k] for k in _projection_keys(part) if k in metrics},
        "part": {k: part[k] for k in ("requires_review", "calculated_closing_balance", "closing_interval_check") if k in part},
        "positions": {r.transaction_id: [r.running_balance, asdict(r.balance_check) if r.balance_check else None]
                      for r in rows if r.running_balance is not None or r.balance_check},
        "balance_warnings": [r.transaction_id for r in rows if "balance_consistency_failed" in r.warning_types],
    }


def supports_statement_review(content):
    """Only single, identified statements with a common financial scope."""
    metrics = content.get("pdf_processing_metrics") or {}
    rows = content.get("report_transactions") or content.get("preview_transactions")
    return bool(metrics.get("selected_parser") and rows and not content.get("financial_document")
                and not content.get("_legacy_balance_source")
                and not metrics.get("balance_bounds_unavailable") and not metrics.get("statement_blocks_count")
                and content.get("ofx_account_type") != "credit_card"
                and len(content["preview_transactions"]) == len(rows)
                and all(r.get("transaction_id") and not r.get("statement_account") for r in rows))


def batch_balance_projection(content):
    if content.get("file_type") == "ofx" and content.get("document_parts"):
        return {"document_parts": content["document_parts"]}
    # Canonical storage projects its own snapshot in the SQL transaction.
    scoped = any(p.get("statement_account") for p in content.get("document_parts") or [])
    if content.get("authority") == "postgres_v1" or not (scoped or supports_statement_review(content)):
        return {}
    metrics = review_metrics(content)
    parts = content.get("document_parts") or []
    part = next((p for p in parts if "opening_origin" in p), {}) if not scoped else {}
    return {"document_parts": parts,
            "pdf_processing_metrics": {k: metrics[k] for k in _projection_keys(part) if k in metrics}}


def batch_review_metrics(previous, revision):
    """Replace the owned interval counters, even when scope was lost or restored."""
    current = revision.get("pdf_processing_metrics") or {}
    projected = {key: current.get(key, value) for key, value in previous.items()}
    if any(part.get("grid_controls") or part.get("printed_position_sequences")
           for part in revision.get("document_parts") or []):
        for key in _INTERVAL_METRICS:
            if key in current:
                projected[key] = current[key]
            else:
                projected.pop(key, None)
    return projected


def _restore_metrics(metrics, source, keys=_REVIEW_METRICS):
    for key in keys:
        metrics.pop(key, None)
    metrics.update(source["metrics"])


def _restore_evidence(content, source, part, preview, report):
    # Restore only fields owned by the balance projection. Keep all unrelated
    # edits, receipts, source regions, annotations and version metadata intact.
    _restore_metrics(content["pdf_processing_metrics"], source, _projection_keys(part))
    if part:
        part.pop("calculated_closing_balance", None)
        part.pop("closing_interval_check", None)
        part.update(source["part"])
    content["statement_balance_check"] = source["check"]
    original_warnings = set(source["balance_warnings"])
    for left, right in zip(preview, report, strict=True):
        position, check = source["positions"].get(right.transaction_id, (None, None))
        left.running_balance = right.running_balance = position
        left.balance_check = right.balance_check = parse_balance_check(check)
        for row in (left, right):
            if row.transaction_id in original_warnings and "balance_consistency_failed" not in row.warning_types:
                row.warning_types.append("balance_consistency_failed")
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

    # An arithmetic result from the first version is not an observation
    # independent of the rows being changed.
    if content.get("original_closing_calculated") and manual_close is None:
        content["closing_balance"] = None
    content["statement_balance_check"] = None
    rank = {key: index for index, key in enumerate(part.get("accounting_order", []))}
    if rank:
        order = sorted(range(len(report)), key=lambda i: rank.get(report[i].source_sequence, len(rank)))
        preview, report = [preview[i] for i in order], [report[i] for i in order]
    elif source["descending"]:
        preview, report = preview[::-1], report[::-1]
    active = [r for r in report if not r.is_deleted]
    dates = [r.date for r in active]
    # Daily controls can also delimit a single ledger without supplying
    # individual running balances or grouped-statement calculations.
    period = part.get("period") or next((p.get("period") for p in content.get("document_parts") or []
                                         if p.get("opening_scope") in {"cash", "aggregate"}), None)
    scoped = (not metrics.get("partial_statement") and not metrics.get("balance_period_mismatch") and dates == sorted(dates)
              and (not part or "calculated_closing_balance" in source["part"] or part.get("accounting_order"))
              and (not period or all(period["start_date"] <= day <= period["end_date"] for day in dates)))
    if part:
        if part.get("grid_controls"):
            end = next((c["date"] for c in part["balance_controls"]
                        if c["kind"] == "closing" and c["nature"] == "ledger"), None)
            if part.get("dated_reader_control"):
                end = (content.get("original_closing_reference") or {}).get("date")
                scoped = scoped and bool(end)
            scoped = bool(scoped and (not end or not dates or dates[-1] <= end))
            scoped = scoped and bool(rank) and all(r.source_sequence in rank for r in active)
        if not scoped and (part.get("grid_controls") or part.get("printed_position_sequences")):
            for key in _INTERVAL_METRICS:
                metrics.pop(key, None)
            metrics["export_recommendation_reason"] = "unconfirmed_balance_scope"
        part.pop("closing_interval_check", None)
        for row in (*preview, *report):
            row.balance_check = None
            if "balance_consistency_failed" in row.warning_types:
                row.warning_types.remove("balance_consistency_failed")
    if not scoped or opening is None:
        if scoped and part and opening is None:
            _check_positions(source, part, opening, active, preview, report, metrics, manual_open)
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
        _check_positions(source, part, opening, active, preview, report, metrics, manual_open)
    _check_closing(content, source, part, len(active), manual_open)
    return True


def _check_positions(source, part, opening, active, preview, report, metrics, manual_open):
    # Only the reader knows which positions were printed. Never feed a
    # recalculated value back as the anchor for the next interval.
    printed = set(part.get("printed_position_sequences", []))
    positions = [source["positions"].get(row.transaction_id, [None])[0] if row.source_sequence in printed else None
                 for row in active]
    start = opening if manual_open is not None or part.get("opening_origin") == "printed" else None
    closing = source["closing"] if part.get("closing_origin") == "printed" else None
    if part.get("dated_reader_control"):
        start = opening if manual_open is not None else metrics.get("printed_opening_balance")
        closing = source["closing"]
    checks, terminal, checked = compare_positions(active, positions, start, closing)
    if terminal:
        part["closing_interval_check"] = asdict(terminal)
    failures = sum(bool(c) for c in checks) + int(bool(terminal))
    if part.get("grid_controls") or printed:
        metrics.update(balance_consistency_failed=failures, balance_consistency_checked=checked,
                       printed_interval_discrepancies=failures)
    if part.get("grid_controls"):
        metrics["printed_balance_checks"] = checked + int(start is not None and closing is not None and manual_open is None)
    anchor = next((c for c in part.get("balance_controls", []) if c["kind"] == "opening" and c["nature"] == "ledger"), None)
    for row, check in zip(active, checks, strict=True):
        if check and not check.reference_line and anchor and manual_open is None:
            check = replace(check, reference_date=anchor["date"], reference_page=anchor["page"], reference_line=anchor["line"])
        row.balance_check = check
        if check:
            row.warning_types.append("balance_consistency_failed")
    for left, right in zip(preview, report, strict=True):
        left.balance_check = right.balance_check
        left.warning_types = list(right.warning_types)


def _check_closing(content, source, part, count, manual_open):
    metrics = content["pdf_processing_metrics"]
    closing = source["closing"]
    if part.get("dated_reader_control"):
        independent = metrics.get("printed_opening_balance") is not None and original_observed(content, "closing", closing)
    elif part:
        independent = part.get("opening_origin") == "printed" and part.get("closing_origin") == "printed"
    else:
        independent = (source["check"] is not None
                       or source["metrics"].get("financial_controls_validated") and metrics.get("printed_balance_checks")
                       or metrics.get("printed_opening_balance") is not None and original_observed(content, "closing", closing))
    if independent and closing is not None and not content.get("original_closing_calculated"):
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
