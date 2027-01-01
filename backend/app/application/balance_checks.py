"""Numerical evidence for a balance warning; never a correction to financial data."""
from dataclasses import asdict, dataclass
from decimal import Decimal
from math import isfinite
from typing import Literal


@dataclass(frozen=True)
class BalanceCheck:
    reference_balance: float
    credits_total: float
    debits_total: float
    expected_balance: float
    reported_balance: float
    difference: float
    movements_count: int
    order: Literal["ascending", "descending"] = "ascending"
    reference_date: str | None = None
    reference_page: int | None = None
    reference_line: int | None = None
    net_yield: float | None = None


def make_balance_check(*, reference_balance, movements, expected_balance, reported_balance,
                       descending=False, reference=None):
    expected, reported = Decimal(str(expected_balance)), Decimal(str(reported_balance))
    return BalanceCheck(
        reference_balance=round(reference_balance, 2),
        # Empty sides have always serialized as the integer zero.
        credits_total=float(sum(Decimal(str(value)) for value in movements if value > 0)) or 0,
        debits_total=float(-sum(Decimal(str(value)) for value in movements if value < 0)) or 0,
        expected_balance=float(expected), reported_balance=float(reported),
        difference=float(reported - expected), movements_count=len(movements),
        order="descending" if descending else "ascending",
        reference_date=getattr(reference, "date", None), reference_page=getattr(reference, "source_page", None),
        reference_line=getattr(reference, "source_line", None),
    )


def compare_positions(rows, positions, opening=None, closing=None):
    """One accounting sequence. None means no observation, including at either end.

    The carry after each comparison is the observed value, even on failure.
    A detached terminal can disagree across an interval with zero postings.
    """
    checks = []
    reference = None
    previous = opening
    movements = []
    checked = 0
    for row, position in zip(rows, positions, strict=True):
        movements.append(row.amount)
        check = None
        if position is not None:
            if previous is not None:
                checked += 1
                check = _interval(previous, movements, position, reference)
            previous, reference, movements = position, row, []
        checks.append(check)
    terminal = None
    if closing is not None and reference is not None:
        checked += 1
        terminal = _interval(previous, movements, closing, reference)
    return checks, terminal, checked


def _interval(previous, movements, reported, reference):
    expected = sum((Decimal(str(value)) for value in movements), Decimal(str(previous)))
    if Decimal(str(reported)) != expected:
        return make_balance_check(reference_balance=previous, movements=movements, expected_balance=expected,
                                  reported_balance=reported, reference=reference)
    return None


def parse_balance_check(value) -> BalanceCheck | None:
    if not isinstance(value, dict):
        return None
    try:
        check = BalanceCheck(**value)
        numbers = (check.reference_balance, check.credits_total, check.debits_total,
                   check.expected_balance, check.reported_balance, check.difference)
        if check.net_yield is not None:
            numbers += (check.net_yield,)
        if (not all(isinstance(n, (int, float)) and not isinstance(n, bool) and isfinite(n) for n in numbers)
                or check.order not in {"ascending", "descending"}
                or not isinstance(check.movements_count, int) or check.movements_count < 0):
            return None
        return check
    except (TypeError, ValueError):
        return None


def statement_balance_check(opening, credits, outflows, closing, count, *, net_yield=None) -> BalanceCheck | None:
    values = (opening, credits, outflows, closing, 0 if net_yield is None else net_yield)
    if not all(isinstance(n, (int, float)) and not isinstance(n, bool) and isfinite(n) for n in values):
        return None
    start, incoming, outgoing, end, extra = (Decimal(str(value)) for value in values)
    expected = start + incoming - abs(outgoing) + extra
    if end == expected:
        return None
    return BalanceCheck(opening, credits, abs(outflows), float(expected), closing,
                        float(end - expected), count, net_yield=net_yield)


def enrich_legacy_balance_checks(analysis: dict) -> dict:
    """Read-only explanation of older BTG snapshots in their accounting order.

    Other readers can have checkpoints/daily resets absent from old snapshots;
    do not invent numerical evidence for those readers. New conversions carry
    the actual validator's evidence for all supported layouts.
    """
    if analysis.get("layout_inference_name") != "btg_pactual_conta_corrente_pj_v1":
        return analysis
    rows = analysis.get("preview_transactions")
    if not isinstance(rows, list) or not rows or any(not isinstance(row, dict) or row.get("is_deleted") for row in rows):
        return analysis
    from app.application.models import CanonicalTransaction
    from app.application.normalization.balance import annotate_balance_consistency

    canonical = []
    for row in rows:
        amount, balance, date = row.get("amount"), row.get("running_balance"), row.get("date")
        if (not isinstance(amount, (int, float)) or not isfinite(amount) or not isinstance(date, str)
                or balance is not None and (not isinstance(balance, (int, float)) or not isfinite(balance))):
            return analysis
        canonical.append(CanonicalTransaction(date, "", amount, "inflow" if amount >= 0 else "outflow",
            running_balance=balance, source_page=row.get("source_page"), source_line=row.get("source_line")))
    if any(a.date > b.date for a, b in zip(canonical, canonical[1:])):
        return analysis
    opening = analysis.get("opening_balance")
    checkpoints = {0: opening} if isinstance(opening, (int, float)) and not isinstance(opening, bool) and isfinite(opening) else None
    annotate_balance_consistency(canonical, balance_checkpoints=checkpoints)
    enriched = [{**row} for row in rows]
    for row, checked in zip(enriched, canonical, strict=True):
        if ("balance_consistency_failed" in (row.get("warning_types") or [])
                and not row.get("balance_check") and checked.balance_check is not None):
            row["balance_check"] = asdict(checked.balance_check)
    result = {**analysis, "preview_transactions": enriched}
    if not result.get("statement_balance_check") and any(
            "printed_summary_balance_mismatch" in (row.get("warning_types") or []) for row in rows):
        check = statement_balance_check(analysis.get("opening_balance"), analysis.get("total_inflows"),
            analysis.get("total_outflows"), analysis.get("closing_balance"), len(rows))
        if check:
            result["statement_balance_check"] = asdict(check)
    return result


def enrich_legacy_conversion_result(payload: dict) -> dict:
    from app.application.pdf_review_guidance import build_pdf_review_guidance

    analysis = payload.get("analysis")
    if not isinstance(analysis, dict):
        return payload
    enriched = enrich_legacy_balance_checks(analysis)
    guidance = build_pdf_review_guidance(enriched)
    if guidance is not None or "review_guidance" in enriched:
        enriched = {**enriched, "review_guidance": guidance}
    if guidance is not None and 'insights' in enriched:
        enriched = {**enriched, 'insights': [
            {**item, 'type': 'pdf_extraction_information' if guidance['category'] == 'information' else 'pdf_export_review_recommended',
             'title': guidance['title'], 'description': guidance['message']}
            if item.get('type') in {'pdf_export_review_recommended', 'pdf_extraction_information'} else item
            for item in enriched['insights'] or []]}
    return {**payload, "analysis": enriched}
