import pytest

from app.application.pdf_review_guidance import build_pdf_review_guidance


@pytest.mark.parametrize("code, partial, fragment", [
    ("posting_outside_period", True, "fora do período"),
    ("ocr_direction_from_printed_shape", False, "sinal"),
    ("ocr_position_from_printed_shape", False, "saldos"),
])
def test_specific_review_preserves_the_priority_of_an_actual_financial_mismatch(code, partial, fragment):
    metrics = {"partial_statement": int(partial)}
    analysis = {"file_type": "pdf", "pdf_processing_metrics": metrics,
                "preview_transactions": [{"warning_types": [code, "pending_deposits_excluded"]}]}
    guidance = build_pdf_review_guidance(analysis)
    assert guidance["category"] == "validation_incomplete" and fragment in guidance["message"]
    if not partial:
        assert "depósitos pendentes" in guidance["message"]
    metrics["balance_consistency_failed"] = 1
    assert build_pdf_review_guidance(analysis)["category"] == "financial_discrepancy"
