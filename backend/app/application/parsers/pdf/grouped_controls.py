"""Detached observations in a grouped statement, independent of movement rows."""
import re
from dataclasses import replace
from datetime import date, timedelta

from app.application.balance_checks import statement_balance_check
from app.application.errors import InvalidFileContentError
from app.application.normalization.balance import calculate_running_balances, opening_from_posting
from app.application.normalization.pdf_amount_tokens import find_amount_tokens, parse_pdf_amount
from app.application.normalization.pdf_row_match_rules import is_amount_only_row, is_date_only_row
from app.application.normalization.statement_balance_columns import has_opening_label
from app.application.normalization.text import normalize_upper_text
from app.application.statement_period_history import statement_period_from_text

_LABEL = re.compile(r"SALDO (ANTERIOR|INICIAL|FINAL)(?: (DISPONIVEL|BLOQUEADO|APLICADO|TOTAL))?")
_NATURE = {"DISPONIVEL": "available", "BLOQUEADO": "blocked", "APLICADO": "investment", "TOTAL": "aggregate"}


def check_grouped_columns(lines):
    """Find competing value columns in a page of dated, detached postings.

    The independent example may follow the conflict. Do not use its sign,
    nor the position of a token within free text, to infer column geometry.
    """
    detached_pages = set()
    conflicts = []
    uncertain_openings = []
    date_line = None
    for i, source in enumerate(lines):
        if is_date_only_row(source.text):
            date_line = source
            continue
        if date_line is None or source.page_number != date_line.page_number:
            continue
        if is_amount_only_row(source.text):
            detached_pages.add(source.page_number)
            date_line = None
            continue
        following = lines[i + 1] if i + 1 < len(lines) else None
        detached = (following and following.page_number == source.page_number and is_amount_only_row(following.text))
        tokens = find_amount_tokens(source.text)
        if not tokens:
            if detached and i and lines[i - 1] is date_line:
                label = normalize_upper_text(source.text)
                if (label.startswith(("SALDO ANTERIOR ", "SALDO INICIAL "))
                        and not _LABEL.fullmatch(label) and not has_opening_label(label)):
                    uncertain_openings.append(date_line)
                    date_line = None
            continue
        if detached and source.text[:tokens[0].start].strip() and not has_opening_label(normalize_upper_text(source.text)):
            conflicts.append(date_line)
        date_line = None
    for line in conflicts:
        if line.page_number in detached_pages:
            raise InvalidFileContentError(
                f"Na página {line.page_number}, junto à data {line.text.strip()}, "
                "não foi possível distinguir o valor do lançamento do saldo. "
                "Confira as duas quantias no extrato e use uma versão com as colunas separadas."
            )
    for line in uncertain_openings:
        if line.page_number in detached_pages:
            raise InvalidFileContentError(
                f"Na página {line.page_number}, junto à data {line.text.strip()}, "
                "não foi possível distinguir saldo de movimentação. "
                "Confira esse trecho no extrato e use uma versão com as colunas separadas."
            )


def detached_control(lines, index, label, current_date):
    match = _LABEL.fullmatch(label)
    if not match or index + 1 == len(lines):
        return None
    source, value = lines[index:index + 2]
    if value.page_number != source.page_number or not is_amount_only_row(value.text):
        return None
    # An inherited cursor can belong to the preceding posting. Require the
    # control's own date line, with an explicit year.
    previous = lines[index - 1] if index else None
    dated = (previous and previous.page_number == source.page_number
             and re.fullmatch(r"\d{1,2}/\d{1,2}/(?:\d{2}|\d{4})", previous.text.strip()))
    return {
        "kind": "closing" if match[1] == "FINAL" else "opening",
        "nature": _NATURE.get(match[2], "ledger"), "origin": "printed",
        "date": current_date if dated else None, "date_line": previous.line_number if dated else None,
        "label": source.text, "label_line": source.line_number, "page": value.page_number,
        "line": value.line_number, "token": value.text, "amount": f"{parse_pdf_amount(value.text):.2f}",
    }


def grouped_checkpoints(controls, text, rows):
    """Feed the original opening to the existing individual-position validator."""
    # A bare balance on an investment report or invoice is not a cash control.
    if not re.search(r"\bCONTA CORRENTE\b|\bEXTRATO (?:DE CONTA|BANCARIO)\b|\bAGENCIA\b.{0,40}\bCONTA\b",
                     normalize_upper_text(text)):
        for control in controls:
            if control["nature"] == "ledger":
                control["nature"] = "unknown"
    openings = [c for c in controls if c["kind"] == "opening" and c["nature"] == "ledger"]
    dates = [row.transaction.date for row in rows]
    # Undated openings remain observations but cannot anchor a dated interval.
    if (len(openings) == 1 and dates and dates == sorted(dates)
            and openings[0]["date"] and openings[0]["date"] <= dates[0]):
        return {0: float(openings[0]["amount"])}
    return {}


def with_grouped_controls(result, controls):
    if not controls or result.parse_metrics["selected_parser"] != "grouped":
        return result
    metrics = dict(result.parse_metrics)
    part = {
        "id": "statement-1", "document_type": "bank_statement", "included_in_statement": True,
        "pages": [i for i, text in enumerate(result.source_page_texts, 1) if text.strip()],
        "balance_controls": controls, "period": statement_period_from_text(result.extracted_text),
        "requires_review": False,
    }
    for kind in ("opening", "closing"):
        key = f"printed_{kind}_balance"
        matches = [c for c in controls if c["kind"] == kind and c["nature"] == "ledger"]
        if len(matches) == 1:
            metrics[key] = float(matches[0]["amount"])
        elif len(matches) > 1:
            metrics.pop(key, None)
            metrics["balance_bounds_unavailable"] = 1
            part["requires_review"] = True
    if any(c["nature"] != "ledger" for c in controls):
        part["requires_review"] = True
    return replace(result, document_parts=[part], parse_metrics=metrics)


def include_control_evidence(parts, result):
    """Page segmentation may supply its own statement part and annexes."""
    if not parts:
        return result.document_parts
    observations = [p for p in result.document_parts or [] if p.get("balance_controls")]
    included = [p for p in parts if p.get("included_in_statement")]
    if len(observations) == 1 and len(included) == 1:
        return [{**observations[0], **p, "requires_review": p.get("requires_review") or observations[0]["requires_review"]}
                if p is included[0] else p for p in parts]
    return parts


def project_grouped_balances(part, metrics, preview, report, credits, outflows):
    """Compare only compatible observations. Computed positions never enter the parser's checks."""
    ledger = {c["kind"]: c for c in part["balance_controls"] if c["nature"] == "ledger"}
    opening = metrics.get("printed_opening_balance")
    closing = metrics.get("printed_closing_balance")
    period = part.get("period")
    dates = [row.date for row in report]
    descending = dates[0] > dates[-1]
    ordered = dates == sorted(dates, reverse=descending)
    first, last = min(dates), max(dates)
    start = ledger.get("opening", {}).get("date")
    end = ledger.get("closing", {}).get("date")
    scoped = (ordered and not metrics.get("partial_statement")
              and not metrics.get("balance_bounds_unavailable")
              and not metrics.get("ocr_unresolved_rows")
              and not metrics.get("invalid_date_candidates_skipped")
              and (not start or start <= first) and (not end or end >= last)
              and (not period or period["start_date"] <= first <= last <= period["end_date"]))
    if period:
        if start and date.fromisoformat(period["start_date"]) - date.fromisoformat(start) not in (
                timedelta(0), timedelta(days=1)):
            opening = None
            scoped = False
        if end and end != period["end_date"]:
            closing = None
            scoped = False
    part["opening_origin"] = "printed" if opening is not None else None
    part["closing_origin"] = "printed" if closing is not None else None
    if not scoped:
        part["requires_review"] = True
        metrics.update(balance_validation_status="review_required", export_recommendation="review_recommended")
        return opening, closing, None

    if descending:
        preview, report = preview[::-1], report[::-1]
    if opening is None and not part["requires_review"]:
        opening = opening_from_posting(report)
        reason = "opening_inferred_from_posting"
        if opening is None and closing is not None and period and end == period["end_date"]:
            opening = round(closing - credits - outflows, 2)
            reason = "opening_inferred_from_closing"
        if opening is not None:
            part["opening_origin"] = "inferred"
            part["requires_review"] = True
            metrics.update(balance_validation_status=reason, opening_inferred_from=reason.removeprefix("opening_inferred_from_"),
                           financial_controls_validated=0, export_recommendation="review_recommended",
                           export_recommendation_reason=reason)
    check = None
    if opening is not None:
        part["printed_position_sequences"] = [row.source_sequence for row in report if row.running_balance is not None]
        part["calculated_closing_balance"] = calculate_running_balances(preview, report, opening, fill_only=True)
        if part["opening_origin"] == "printed" and closing is not None:
            check = statement_balance_check(opening, credits, outflows, closing, len(report))
            metrics["printed_balance_checks"] = 1
            if check:
                # Statement comparisons always run forward, including on descending PDFs.
                check = replace(check, reference_date=start, reference_page=ledger["opening"]["page"],
                                reference_line=ledger["opening"]["line"])
                part["requires_review"] = True
                metrics.update(balance_validation_status="review_required", financial_controls_validated=0,
                               export_recommendation="review_recommended",
                               export_recommendation_reason="printed_summary_balance_mismatch")
    return opening, closing, check
