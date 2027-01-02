"""Independent technical and financial evidence in the synthetic lab."""
from copy import deepcopy
from dataclasses import asdict

import pytest

from app.application import conversion_assessment
from tests.assessment_comparison import compare
from tests.fixtures.accounts_payable_pdf import accounts_payable_pdf
from tests.test_conversion_assessment import positions
from tests.test_grouped_balance_controls import analyze, variant


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def test_isolated_failure_retry_and_size(monkeypatch):
    data = positions()
    original = deepcopy(data)
    assert compare(data, product="free") == compare(data, product="free")
    assert compare({**data, "report_transactions": None}, product="free")["outcome"] == "missing"
    assert compare({**data, "report_transactions": [None] * 5001}, product="pro")["outcome"] == "oversize"

    def broken(snapshot):
        snapshot["report_transactions"].clear()
        raise RuntimeError("private")

    monkeypatch.setattr(conversion_assessment, "assess_snapshot", broken)
    for phase in ("initial", "edit", "restore"):
        result = compare(data, product="pro", phase=phase)
        assert result["outcome"] == "failed" and "private" not in str(result)
        assert data == original


def test_bounded_projection_and_independent_intervals():
    data = positions()
    data["report_transactions"][1]["warning_types"] = ["amount_sign_from_printed_balances"]
    data["pdf_processing_metrics"].update(confidence_band="SECRET", export_recommendation_reason="SECRET")
    data["document_parts"][0]["opening_inferred_from"] = "SECRET"
    data.update(upload_filename="SECRET", bank_code="SECRET", updated_at="SECRET")
    row = compare(data, product="SECRET")
    assert "SECRET" not in str(row) and "r1" not in str(row) and "7000" not in str(row)
    assert row["product"] == row["confidence"] == "unknown"
    assert row["opening"] == ["calculated"] and row["inference"] == ["opening", "sign"]
    assert row["interval"] == ["dependent", "supported"]
    assert row["review"] == "required" and "other" in row["reasons"]
    assert row["v3"] == "review" and "parser_missing" in row["v3_reasons"]
    row = compare(positions(), product="free")
    assert row["review"] == "caveat"


def test_missing_partial_and_inapplicable_are_distinct():
    data = positions()
    data.pop("ofx_evidence")
    row = compare(data, product="free")
    assert row["outcome"] == "inconclusive"
    assert "missing_provenance" in row["reasons"]
    data = positions()
    data["pdf_processing_metrics"].update(partial_statement=1)
    row = compare(data, product="free")
    assert row["coverage"] == "partial"
    row = compare(asdict(analyze(accounts_payable_pdf())), product="free")
    assert row["controls"] == ["not_applicable"] and row["ofx"] == ["blocked"]
    assert row["currency"] == ["unknown"] and row["review"] == "none"
    row = compare(asdict(analyze(variant(closing="1.334,99"))), product="free")
    assert row["controls"] == ["contradictory"]
    assert {"balance_difference", "printed_summary_balance_mismatch"} <= set(row["reasons"])
    row = compare(asdict(analyze(variant(None))), product="free")
    assert "opening_inferred_from_closing" in row["reasons"]
    assert row["basis"] == ["closing"]


def test_partial_controls_and_currency_conflict_stay_visible_together():
    from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
    from tests.test_multi_period_statements import bb_month

    pages = bb_month(1) + bb_month(3, opening=1030)
    data = asdict(analyze(generate_native_text_pdf(tuple(p.splitlines() for p in pages))))
    for facts, unit in zip(data["ofx_evidence"]["blocks"].values(), ("USD", "BRL"), strict=True):
        facts["currencies"] = [unit]
    row = compare(data, product="free")
    result = row
    assert {"coverage_gap", "currency_conflict"} <= set(result["reasons"])
    assert result["coverage"] == "discontinuous" and result["ofx"] == ["blocked"]
    assert result["review"] == "required" and result["controls"] == ["supported"]
    assert "USD" not in str(row) and "BRL" not in str(row)
