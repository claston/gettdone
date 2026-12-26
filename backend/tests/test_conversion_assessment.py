"""Independent, synthetic expectations for the optional snapshot assessment."""
from copy import deepcopy
from dataclasses import asdict

import pytest

from app.application.conversion_assessment import assess_snapshot
from app.application.review_commands import ReviewCommandService
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
from tests.fixtures.accounts_payable_pdf import accounts_payable_pdf
from tests.fixtures.recovery_acceptance import grid_pdf
from tests.h3_finance.balance_scope import table
from tests.test_grouped_balance_controls import analyze, variant
from tests.test_itau_monthly_aggregate import statement
from tests.test_multi_period_statements import bb_month
from tests.test_ofx_accounts import FIRST, block, document, entry
from tests.test_ofx_accounts import analyze as native
from tests.test_postdeploy_recovery_cases import mercado_related_events


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def positions():
    rows = [
        dict(transaction_id=f"r{i}", source_sequence=i, source_page=1, description="Test", date=f"2026-01-0{i}",
             amount=amount, running_balance=balance, warning_types=[])
        for i, (amount, balance) in enumerate([(80, 150), (-20, 130), (15, 145)], 1)
    ]
    return dict(
        file_type="pdf", document_type="bank_statement", transactions_total=3, report_transactions=rows,
        updated_at="v1", opening_balance=70, original_opening_inferred_from="posting",
        document_parts=[dict(id="s", included_in_statement=True, opening_origin="inferred",
                             printed_position_sequences=[1, 2, 3], requires_review=True,
                             period=dict(start_date="2026-01-01", end_date="2026-01-03", basis="document_metadata"))],
        ofx_evidence=dict(version=1, capture_revision=2, blocks={"s": {"representation": "pdf"}}),
        pdf_processing_metrics=dict(statement_rows_expected=3, statement_rows_parsed=3, statement_row_coverage_rate=1,
                                    export_recommendation_reason="opening_inferred_from_posting", confidence_band="low"),
    )


def test_grid_is_not_page_density_or_technical_confidence():
    data = positions()
    one = assess_snapshot(data)
    data["pdf_processing_metrics"].update(page_count=2, confidence_band="high")
    data["report_transactions"][-1]["source_page"] = 2
    two = assess_snapshot(data)
    assert one.review == two.review == "caveat"
    assert one.coverage == two.coverage == "grid_checked"
    assert one.movements == two.movements == "observed"
    assert one.confidence != two.confidence
    data["report_transactions"].pop()
    data["pdf_processing_metrics"].update(partial_statement=1, statement_rows_parsed=2)
    missing = assess_snapshot(data)
    assert missing.coverage == "partial" and missing.review == "required"


def test_interval_independence_is_local_to_the_consumed_equation():
    data = positions()
    result = assess_snapshot(data)
    part, = result.blocks
    assert part.opening.origin == "calculated" and part.opening.cents == 7000
    assert part.closing.cents is None
    assert [(c.start, c.end, c.status) for c in part.intervals] == [("r1", "r2", "supported"), ("r2", "r3", "supported")]
    assert result.version == "v1"
    assert result.inferences[0].basis == "posting"
    data["report_transactions"][1]["warning_types"] = ["amount_sign_from_printed_balances"]
    result = assess_snapshot(data)
    assert result.review == "required" and result.movements == "inferred"
    assert [c.status for c in result.blocks[0].intervals] == ["dependent", "supported"]
    assert any(i.occurrence == "r2" and i.field == "sign" for i in result.inferences)
    data["report_transactions"][1]["warning_types"] = "amount_sign_from_printed_balances"
    assert assess_snapshot(data).blocks[0].intervals == result.blocks[0].intervals
    data["report_transactions"][1]["warning_types"] = []
    data["pdf_processing_metrics"]["canonical_warning_types"] = "amount_sign_from_printed_balances"
    assert not assess_snapshot(data).blocks[0].intervals


def test_unknown_prefix_or_single_position_never_proves_opening():
    data = positions()
    data["document_parts"][0]["printed_position_sequences"] = [2]
    single = assess_snapshot(data)
    assert single.review == "required" and not single.blocks[0].intervals
    data = positions()
    data["pdf_processing_metrics"].pop("statement_rows_expected")
    assert assess_snapshot(data).review == "required"
    data = asdict(analyze(variant(None)))
    result = assess_snapshot(data)
    assert result.blocks[0].controls == "unconfirmed"
    assert result.inferences[0].basis == "closing" and result.review == "required"
    undated = assess_snapshot(asdict(analyze(variant(None, replace={"30/11/2026": None}))))
    assert undated.blocks[0].opening.cents is None and not undated.inferences
    assert undated.blocks[0].ledger_date is None


def test_reverse_order_stale_prefix_and_derived_position():
    data = positions()
    data["report_transactions"].reverse()
    assert assess_snapshot(data).review == "caveat"
    data["report_transactions"][-1]["amount"] = 79
    assert assess_snapshot(data).review == "required"
    data = positions()
    data["report_transactions"][1]["warning_types"] = ["ocr_balance_recovered_from_context"]
    assert [c.status for c in assess_snapshot(data).blocks[0].intervals] == ["dependent", "dependent"]
    data["pdf_processing_metrics"].update(canonical_warning_count=2, canonical_warning_transactions_count=2)
    assert not assess_snapshot(data).blocks[0].intervals


def test_absent_not_applicable_inactive_zero_and_failed_are_distinct():
    data = asdict(analyze(variant(None, None)))
    assert assess_snapshot(data).blocks[0].controls == "absent"
    zero = assess_snapshot(asdict(analyze(variant("-335,00", "0,00"))))
    assert zero.blocks[0].closing.cents == 0 and zero.blocks[0].closing.origin == "printed"
    report = assess_snapshot(asdict(analyze(accounts_payable_pdf())))
    assert report.blocks[0].controls == "not_applicable" and report.review == "none"
    assert report.csv == report.xlsx == "listed" and report.blocks[0].ofx == "blocked"
    assert dict(report.blocks[0].identity)["currency"] == "unknown"
    empty = dict(file_type="pdf", transactions_total=0, report_transactions=[], preview_transactions=[],
                 pdf_processing_metrics={"selected_parser": "explicit_no_activity", "statement_no_activity": 1})
    assert assess_snapshot(empty).movements == "no_activity"
    empty["pdf_processing_metrics"]["statement_no_activity"] = 0
    assert assess_snapshot(empty).movements == "unknown"
    assert assess_snapshot({}, processing="failed").movements == "unknown"
    assert assess_snapshot({"transactions_total": 0}).movements == "unknown"


def test_observed_by_reader_does_not_always_mean_printed():
    data = asdict(analyze(statement(cash_only=False, individual=True)))
    assert data["ofx_evidence"]["blocks"]["statement-1"]["opening_observed"]
    bound = assess_snapshot(data).blocks[0].opening
    assert bound.cents == 1000 and bound.origin == "unknown"


@pytest.mark.parametrize("options", [{}, {"summary": False}, {"opening": 15000}, {"fund_error": 1}])
def test_cash_only_and_no_projected_total(options):
    data = asdict(analyze(grid_pdf([table(**options)])))
    before = deepcopy(data)
    result = assess_snapshot(data)
    assert before == data and result == assess_snapshot(data)
    part, = result.blocks
    assert len(part.occurrences) == 4
    if "fund_error" in options:
        assert part.controls == "contradictory" and part.closing.cents is None
    else:
        assert part.opening.cents == 15000 and part.closing.cents == 19000
        assert part.opening.origin == ("printed" if "opening" in options else "calculated")
        assert part.closing.origin == "printed" and part.ledger_date == "2026-01-09"
    assert "94000" not in repr(result)


@pytest.mark.parametrize("closing,delta", [("1.335,01", 1), ("1.334,99", -1)])
def test_signed_comparison_survives_review_without_blaming_rows(closing, delta):
    data = asdict(analyze(variant(closing=closing)))
    for edited in (False, True):
        if edited:
            row = data["report_transactions"][0]
            ReviewCommandService().apply(data, [dict(row_id=row["transaction_id"], date=row["date"], credit=350.50, description="Edited")])
        result = assess_snapshot(data)
        assert result.review == "required" and result.movements == "observed"
        part, = result.blocks
        assert part.controls == "contradictory" and part.closing.origin == "printed"
        assert (part.comparison.reported, part.comparison.expected, part.comparison.difference) == (133500 + delta, 133500, delta)


def test_shared_reference_needs_both_controls_and_coverage():
    data = asdict(analyze(generate_native_text_pdf((mercado_related_events(True).splitlines(),))))
    result = assess_snapshot(data)
    assert result.review == "information" and len(set(result.blocks[0].occurrences)) == 3
    partial = deepcopy(data)
    partial["report_transactions"][-1]["warning_types"] = []
    assert assess_snapshot(partial).review == "required"
    for patch in (dict(convert_opening_balance=999), dict(convert_closing_balance=19),
                  dict(ofx_evidence={"version": 1, "capture_revision": 2, "blocks": {}})):
        changed = assess_snapshot(dict(data, **patch))
        assert changed.review == "required" and all(b.controls != "supported" for b in changed.blocks)
    for patch in (dict(statement_row_coverage_rate=.9), dict(printed_balance_checks=0), dict(export_recommendation_reason="future"),
                  dict(canonical_warning_types="future"), dict(ocr_unresolved_rows=1), dict(opening_balance_ambiguous=1)):
        changed = deepcopy(data)
        changed["pdf_processing_metrics"].update(patch)
        assert assess_snapshot(changed).review == "required", patch


def test_block_controls_survive_gap_and_currency_conflict_without_global_totals():
    pages = bb_month(1) + bb_month(3, opening=1030)
    data = asdict(analyze(generate_native_text_pdf(tuple(p.splitlines() for p in pages))))
    result = assess_snapshot(data)
    assert result.coverage == "discontinuous" and result.review == "required"
    assert [p.closing.cents for p in result.blocks] == [103000, 106000]
    assert all("coverage_gap" in p.reasons for p in result.blocks)
    edited = deepcopy(data)
    row = edited["report_transactions"][0]
    ReviewCommandService().apply(edited, [dict(row_id=row["transaction_id"], date=row["date"], credit=9999, description="Edited")])
    assert [b.controls for b in assess_snapshot(edited).blocks] == ["unconfirmed", "supported"]
    for facts, unit in zip(data["ofx_evidence"]["blocks"].values(), ("USD", "BRL"), strict=True):
        facts["currencies"] = [unit]
    assert all("currency_conflict" in p.reasons and p.ofx == "blocked" for p in assess_snapshot(data).blocks)
    data = asdict(native(document(FIRST, block("456", entry("B"), balance="10"))))
    result = assess_snapshot(data)
    assert [p.closing.cents for p in result.blocks] == [9010, 1000]
    assert set(result.blocks[0].occurrences).isdisjoint(result.blocks[1].occurrences)
    assert result.coverage != "grid_checked"


def test_unknown_provenance_and_policy_never_upgrade_or_write():
    data = positions()
    data.pop("ofx_evidence")
    before = deepcopy(data)
    assert assess_snapshot(data).review == "required" and data == before
    data = positions()
    data["pdf_processing_metrics"]["opening_balance_ambiguous"] = 1
    assert assess_snapshot(data).blocks[0].controls == "ambiguous"
    data["pdf_processing_metrics"]["statement_validation_failed"] = 1
    result = assess_snapshot(data, policy_version="future")
    assert result.review == "required" and "unsupported_policy" in result.reasons
    assert "statement_validation_failed" in result.reasons and not result.blocks
    data["ofx_evidence"]["capture_revision"] = 999
    assert "unsupported_evidence" in assess_snapshot(data).reasons
    data = positions()
    data["report_transactions"][1]["amount"] = 0.001
    assert "invalid_evidence" in assess_snapshot(data).reasons
