"""Opt-in diagnostics over one in-memory analysis version. Never a publication decision."""
from dataclasses import dataclass
from datetime import date
from typing import Literal

from app.application.balance_checks import parse_balance_check
from app.application.canonical_movements import exact_amount
from app.application.errors import InvalidFileContentError
from app.application.legacy_analysis_state import _is_confirmed_empty_statement
from app.application.ofx_evidence import BlockDiagnosis, Evidence, diagnose_ofx
from app.application.parsers.pdf.statement_review import BALANCE_DEPENDENCIES, INFERRED_AMOUNTS

POLICY_VERSION = "shadow.v1"
_IDENTITY = ("bank_code", "bank_branch", "account_number", "account_type", "currency")
_REFERENCE = {"manual_review_recommended", "shared_operation_reference"}
_MISMATCH = {"balance_consistency_failed", "financial_validation_failed", "statement_validation_failed",
             "printed_summary_balance_mismatch", "printed_totals_differ_from_extracted_movements", "balance_difference"}
_LIMITS = {"partial_statement", "document_period_unavailable", "opening_balance_ambiguous", "balance_bounds_unavailable",
           "ocr_unresolved_rows", "ocr_review_fields_count", "ocr_review_rows_count", "ocr_annotations_detected",
           "invalid_date_candidates_skipped"}
_ROUTINE = {"low_confidence_band", "medium_confidence_band", "high_confidence_band",
            "complete_movement_section_and_printed_controls_validated"}
_NON_BANK_REPORTS = {"accounts_payable_report", "accounts_receivable_report", "acquirer_sales_report",
                     "receivables_report", "fiscal_summary", "investment_statement"}


@dataclass(frozen=True)
class Bound:
    cents: int | None
    origin: Literal["printed", "calculated", "manual", "unknown", "absent"]
    source: str | None = None


@dataclass(frozen=True)
class Inference:
    block: str
    field: str
    basis: str
    occurrence: str | None = None


@dataclass(frozen=True)
class Comparison:
    reported: int
    expected: int

    @property
    def difference(self) -> int:
        return self.reported - self.expected


@dataclass(frozen=True)
class Interval:
    start: str
    end: str
    status: Literal["supported", "dependent", "contradictory"]


@dataclass(frozen=True)
class Block:
    block_id: str
    occurrences: tuple[str, ...]
    opening: Bound
    closing: Bound
    ledger_date: str | None
    controls: Literal["supported", "unconfirmed", "contradictory", "ambiguous", "absent", "not_applicable", "unknown"]
    comparison: Comparison | None
    intervals: tuple[Interval, ...]
    identity: tuple[tuple[str, str], ...]
    ofx: str
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class Assessment:
    version: str | None
    processing: str
    confidence: str | None
    reasons: tuple[str, ...]
    movements: Literal["observed", "inferred", "no_activity", "unknown", "ambiguous"] = "unknown"
    coverage: Literal["grid_checked", "partial", "discontinuous", "unknown"] = "unknown"
    blocks: tuple[Block, ...] = ()
    inferences: tuple[Inference, ...] = ()
    review: Literal["required", "caveat", "information", "none"] = "required"
    csv: str = "unknown"
    xlsx: str = "unknown"
    policy_version: str = POLICY_VERSION


def _cents(value) -> int:
    return int(exact_amount(value) * 100)


def _bound(item: Evidence, *, printed=None, calculated=False) -> Bound:
    if item.value is None:
        return Bound(None, "absent")
    origin = {"document": "printed", "manual": "manual"}.get(item.origin, "calculated" if calculated else "unknown")
    # The capture combines verified, native and printed values. Some verified
    # openings are computed from a later position, even when marked observed.
    if item.source == "reader.opening_balance" and printed != item.value:
        origin = "unknown"
    return Bound(_cents(item.value), origin, item.source)


def _intervals(rows, part, opening):
    # Only positions explicitly retained as printed by the grouped reader.
    # Never substitute projections, a derived opening or the edited series.
    printed = set(part.get("printed_position_sequences") or ())
    if not printed or not rows:
        return ()
    if rows[0]["date"] > rows[-1]["date"]:
        rows = rows[::-1]
    dates = [r["date"] for r in rows]
    if any(left > right for left, right in zip(dates, dates[1:])):
        return ()
    result = []
    previous = None
    total = opening.cents
    dependent = False
    seen = set()
    for row in rows:
        warnings = _warnings(row.get("warning_types"))
        if total is not None:
            total += _cents(row["amount"])
            dependent |= bool(warnings & BALANCE_DEPENDENCIES)
        sequence = row.get("source_sequence")
        if sequence not in printed:
            continue
        if sequence in seen or row.get("running_balance") is None:
            return ()
        seen.add(sequence)
        balance = _cents(row["running_balance"])
        if previous:
            status = "dependent" if dependent else "supported" if total == balance else "contradictory"
            result.append(Interval(previous, row["transaction_id"], status))
        elif opening.origin == "calculated" and total != balance:
            # A stale prefix invalidates the inference. Matching the first
            # position can never count as an independent interval.
            return ()
        previous = row["transaction_id"]
        total = balance
        # An inferred position also taints the following interval. An inferred
        # posting amount is consumed only in the interval ending here.
        dependent = bool(warnings & (BALANCE_DEPENDENCIES - INFERRED_AMOUNTS))
    return tuple(result) if seen == printed else ()


def _comparison(raw):
    check = parse_balance_check(raw)
    if check is None:
        return None
    comparison = Comparison(_cents(check.reported_balance), _cents(check.expected_balance))
    return comparison if comparison.difference == _cents(check.difference) else None


def _warnings(value):
    if isinstance(value, str):
        value = value.replace("|", ",").split(",")
    return {code.strip() for code in value or () if code.strip()}


def _metric_warnings(metrics):
    return _warnings(metrics.get("canonical_warning_types_list")) | _warnings(metrics.get("canonical_warning_types"))


def _supported(facts, part, metrics, opening, closing, rows):
    # Only veto stale evidence. Never derive a new bound or approve a check
    # from this equation alone.
    if opening.cents is not None and closing.cents is not None:
        net = sum(_cents(r["amount"]) for r in rows)
        if opening.cents + net + _cents(metrics.get("printed_net_yield") or 0) != closing.cents:
            return False
    if facts.get("validated"):
        period = part.get("period") or {}
        return (opening.cents is not None and closing.cents is not None
                and facts.get("row_ids") == [r["transaction_id"] for r in rows]
                and all(period.get("start_date", "") <= r["date"] <= period.get("end_date", "") for r in rows))
    if metrics.get("printed_balance_checks", 0) <= 0:
        return False
    if metrics.get("financial_controls_validated") == 1 and metrics.get("balance_validation_status") == "validated":
        return True
    calculated = part.get("calculated_closing_balance")
    return (part.get("opening_origin") == part.get("closing_origin") == "printed"
            and opening.origin == closing.origin == "printed" and calculated is not None
            and closing.cents == _cents(calculated))


def _block(data, diagnosis: BlockDiagnosis, part, rows, *, single, unlocated):
    key = diagnosis.block_id
    metrics = (data.get("pdf_processing_metrics") or {}) if single else {}
    reasons = diagnosis.blocked | diagnosis.warnings
    facts = ((data.get("ofx_evidence") or {}).get("blocks") or {}).get(key, {})
    basis = part.get("opening_inferred_from") or (data.get("original_opening_inferred_from") if single else None)
    opening = _bound(diagnosis.fields["opening_balance"], printed=metrics.get("printed_opening_balance"),
                     calculated=bool(basis) or part.get("opening_origin") == "inferred")
    closing = _bound(diagnosis.fields["closing_balance"], calculated=single and data.get("original_closing_calculated"))
    inferences = []
    if opening.origin == "calculated":
        inferences.append(Inference(key, "opening", basis or "unknown"))
    if closing.origin == "calculated":
        inferences.append(Inference(key, "closing", "movements"))
    warnings = set()
    for row in rows:
        codes = _warnings(row.get("warning_types"))
        warnings.update(codes)
        for code in sorted(codes & BALANCE_DEPENDENCIES):
            field = "amount" if code in INFERRED_AMOUNTS else "balance"
            if code == "amount_sign_from_printed_balances":
                field = "sign"
            inferences.append(Inference(key, field, code, row["transaction_id"]))
    reasons.update(warnings - {"manual_review_recommended"})
    comparison = _comparison(data.get("statement_balance_check")) if single else None
    revised = (data.get("_review_balance_source") or data.get("_legacy_balance_source") or part.get("original_movements")
               or "manual" in (opening.origin, closing.origin))
    intervals = () if revised or unlocated or "ambiguous_block" in reasons else _intervals(rows, part, opening)
    reasons.update(k for k in _MISMATCH | _LIMITS if metrics.get(k))
    if single:
        warnings.update(_metric_warnings(metrics))
    if part.get("requires_review"):
        reasons.add("block_review")
    if part.get("opening_scope"):
        reasons.add("opening_scope_" + part["opening_scope"])
    if any(c.status == "contradictory" for c in intervals) or (reasons | warnings) & _MISMATCH:
        controls = "contradictory"
    elif reasons & {"ambiguous_block", "ambiguous_control", "opening_balance_ambiguous", "balance_bounds_unavailable",
                    "ocr_control_confidence_unconfirmed",
                    "rejected_control", "opening_scope_unknown"}:
        controls = "ambiguous"
    elif (data.get("financial_document") or {}).get("document_type") in _NON_BANK_REPORTS:
        controls = "not_applicable"
    elif warnings & BALANCE_DEPENDENCIES or inferences or revised or unlocated:
        controls = "unconfirmed"
    elif _supported(facts, part, metrics, opening, closing, rows):
        controls = "supported"
    elif opening.cents is None and closing.cents is None:
        controls = "absent"
    else:
        controls = "unconfirmed"
    if facts.get("validated") and controls == "unconfirmed":
        reasons.add("original_control_unconfirmed")
    identity = tuple((name, diagnosis.fields[name].origin) for name in _IDENTITY)
    return Block(key, diagnosis.row_ids, opening, closing, diagnosis.value("ledger_asof"), controls, comparison,
                 intervals, identity, diagnosis.status, tuple(sorted(reasons | diagnosis.missing | diagnosis.incomplete))), inferences


def _coverage(metrics, reasons, count):
    expected = metrics.get("statement_rows_expected") or 0
    parsed = metrics.get("statement_rows_parsed") or 0
    rate = metrics.get("statement_row_coverage_rate")
    if reasons & {"coverage_gap", "coverage_overlap"}:
        return "discontinuous"
    if "statement_blocks_not_contiguous" in reasons:
        return "unknown"
    if "partial_statement" in reasons or expected > parsed or (expected and rate is not None and rate < 1):
        return "partial"
    if expected == parsed == count and count and rate == 1 and not reasons & {"document_period_unavailable", "ambiguous_block"}:
        return "grid_checked"
    return "unknown"


def _review(blocks, coverage, warnings, reasons, inferences, movements):
    if movements in {"unknown", "ambiguous", "inferred"} or coverage in {"partial", "discontinuous"}:
        return "required"
    if reasons - _ROUTINE - {"opening_inferred_from_posting", "block_review"} or warnings - _REFERENCE:
        return "required"
    if any(b.controls in {"ambiguous", "contradictory"} for b in blocks):
        return "required"
    if inferences:
        if (coverage == "grid_checked" and not warnings - {"manual_review_recommended"}
                and len(blocks) == 1 and len(inferences) == 1
                and inferences[0].basis == "posting" and blocks[0].intervals
                and all(c.status == "supported" for c in blocks[0].intervals)):
            return "caveat"
        return "required"
    if reasons & {"block_review", "opening_inferred_from_posting"}:
        return "required"
    if warnings:
        if ("shared_operation_reference" in warnings and coverage == "grid_checked"
                and all(b.controls == "supported" for b in blocks)):
            return "information"
        return "required"
    if movements == "no_activity" or all(b.controls == "not_applicable" for b in blocks):
        return "none"
    if coverage == "grid_checked" and all(b.controls == "supported" for b in blocks):
        return "none"
    return "required"


def _format(data, name):
    if (data.get("export_errors") or {}).get(name):
        return "error"
    policy = (data.get("financial_document") or data.get("structured_result") or {}).get("export") or {}
    formats = policy.get("available_formats")
    if formats is None:
        return "unknown"
    return "listed" if name in formats else "unavailable"


def assess_snapshot(data: dict, *, processing: str = "completed", policy_version: str = POLICY_VERSION) -> Assessment:
    """Read a complete internal snapshot, never an API preview. No I/O or writes."""
    reasons = set()
    try:
        return _assess(data, processing, policy_version, reasons)
    except (InvalidFileContentError, KeyError, TypeError, ValueError, AttributeError, IndexError, OverflowError):
        return Assessment(data.get("updated_at"), processing, None, tuple(sorted(reasons | {"invalid_evidence"})))


def _assess(data, processing, policy_version, reasons):
    metrics = data.get("pdf_processing_metrics") or {}
    reasons.update(key for key in _LIMITS | _MISMATCH if metrics.get(key))
    if data.get("statement_balance_check"):
        reasons.add("balance_difference")
    if reason := metrics.get("export_recommendation_reason"):
        reasons.update(_warnings(reason))
    if policy_version != POLICY_VERSION:
        reasons.add("unsupported_policy")
    version, confidence = data.get("updated_at"), metrics.get("confidence_band")

    rows = [r for r in data.get("report_transactions") or data.get("preview_transactions") or [] if not r.get("is_deleted")]
    located = set()
    warning_count = warned_rows = 0
    for row in rows:
        codes = _warnings(row.get("warning_types"))
        located.update(codes)
        warning_count += len(codes)
        warned_rows += bool(codes)
        if row.get("balance_check"):
            reasons.add("balance_difference")
    warnings = _metric_warnings(metrics) | located
    unlocated = (bool((warnings - located) & BALANCE_DEPENDENCIES)
                 or metrics.get("canonical_warning_count", 0) > warning_count
                 or metrics.get("canonical_warning_transactions_count", 0) > warned_rows)
    if unlocated:
        reasons.add("unlocated_warning")

    def unknown(reason):
        return Assessment(version, processing, confidence, tuple(sorted(reasons | warnings | {reason})))

    if processing != "completed" or policy_version != POLICY_VERSION:
        return unknown("not_assessed")
    evidence = data.get("ofx_evidence") or {}
    document = data.get("financial_document") or {}
    inactive = _is_confirmed_empty_statement(data)
    if evidence and (evidence.get("version") != 1 or evidence.get("capture_revision") != 2):
        return unknown("unsupported_evidence")
    if document and document.get("schema_version") != "financial_events_v1":
        return unknown("unsupported_evidence")
    parts = {p["id"]: p for p in data.get("document_parts") or [] if p.get("included_in_statement")}
    if not document and data.get("file_type") != "ofx" and not inactive:
        if not all(evidence.get("blocks", {}).get(key) for key in parts or ["statement-1"]):
            return unknown("missing_provenance")
    by_id = {r["transaction_id"]: r for r in rows}
    if len(by_id) != len(rows) or not all(by_id):
        return unknown("ambiguous_occurrence")
    for row in rows:
        _cents(row["amount"])
        date.fromisoformat(row["date"])
    if len(rows) != data.get("transactions_total"):
        reasons.add("count_mismatch")
    if any(v.get("status") != "passed" for v in document.get("validations", [])):
        reasons.add("financial_validation_failed")
    diagnoses = diagnose_ofx(data)
    blocks, inferences = [], []
    for diagnosis in diagnoses:
        part = parts.get(diagnosis.block_id, {})
        block, inferred = _block(data, diagnosis, part, [by_id[i] for i in diagnosis.row_ids],
                                 single=len(diagnoses) == 1, unlocated=unlocated)
        blocks.append(block)
        inferences.extend(inferred)
        reasons.update(diagnosis.warnings - _REFERENCE)
        reasons.update(diagnosis.blocked - {"unsupported_document", "existing_export_error"})
        if part.get("requires_review"):
            reasons.add("block_review")
    if metrics.get("balance_validation_status") == "review_required":
        reasons.add("review_required")
    coverage = _coverage(metrics, reasons | warnings, len(rows))
    movements = "observed" if rows else "no_activity" if inactive else "unknown"
    if (reasons & {"count_mismatch", "ambiguous_block"}
            or warnings & {"ocr_amount_confidence_unconfirmed", "ocr_date_confidence_unconfirmed"}):
        movements = "ambiguous"
    elif warnings & INFERRED_AMOUNTS:
        movements = "inferred"
    review = _review(blocks, coverage, warnings, reasons, inferences, movements)
    if movements == "unknown":
        reasons.add("no_movement_evidence")
    if coverage == "unknown" and review == "required":
        reasons.add("coverage_unconfirmed")
    return Assessment(version, processing, confidence, tuple(sorted(reasons | warnings)), movements, coverage, tuple(blocks),
                      tuple(inferences), review, _format(data, "csv"), _format(data, "xlsx"))
