"""REL-02.4. Synthetic evidence, fixed monetary expectations in cents."""
from dataclasses import replace

import pytest

from app.application import pdf_parser as pdf
from app.application.errors import OcrFinancialAmbiguityError, PdfFinancialValidationError
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
from tests.test_followup_conversion_recovery import uniprime_native
from tests.test_grouped_balance_controls import analyze
from tests.test_passive_conversion import cents
from tests.test_pdf_recovery_afternoon import inter_page
from tests.test_pdf_recovery_afternoon import parse as parse_native
from tests.test_protocol_daily_cash import ocr, protocol_pages
from tests.test_review_balances import change, review
from tests.test_santander_ocr_controls import parse, santander_extraction


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def statement(last, *, opening=True):
    # The first movement establishes the printed position preceding the test interval.
    return generate_native_text_pdf(([
        "SICREDI", "Associado EMPRESA EXEMPLO", "Cooperativa 0101", "Conta 12345-6", "Extrato",
        "Período de 01/04/2024 a 30/04/2024", "Data Descrição Documento Valor (R$) Saldo (R$)",
        *(["SALDO ANTERIOR 900,00"] if opening else []),
        "01/04/2024 RECEBIMENTO PIX PIX_CRED 100001 100,00 1.000,00",
        f"02/04/2024 PIX CLIENTE 100002 {last}",
    ],))


@pytest.mark.parametrize("last,amount,difference", [
    ("+100,00 1.100,00", 10000, 0), ("+100,00 1.150,00", 10000, 5000),
    ("+1.100,00 1.100,00", 110000, -100000),
])
def test_printed_amount_is_never_replaced_to_force_agreement(last, amount, difference):
    result = pdf.parse_pdf_transactions(statement(last))
    row = result.canonical_transactions[-1]
    assert cents(row.amount) == amount
    assert result.parse_metrics["balance_consistency_checked"] == 1
    assert result.parse_metrics["balance_consistency_failed"] == int(bool(difference))
    if difference:
        assert cents(row.balance_check.difference) == difference
    else:
        assert not row.warnings and row.balance_check is None


@pytest.mark.parametrize("last,amount,origin", [
    ("1.100,00", 10000, "amount_inferred_from_balances"),
    ("1.150,00", 15000, "amount_inferred_from_balances"),
    ("100,00 900,00", -10000, "amount_sign_from_printed_balances"),
    ("100,00 899,99", -10000, "amount_sign_from_printed_balances"),
])
def test_arithmetic_does_not_confirm_its_own_input(last, amount, origin):
    result = pdf.parse_pdf_transactions(statement(last))
    first, row = result.canonical_transactions
    assert cents(row.amount) == amount
    assert not first.warnings and origin in row.warnings
    metrics = result.parse_metrics
    assert metrics["balance_consistency_checked"] == 1  # Arithmetic attempts, including dependent ones.
    assert metrics["financial_controls_validated"] == 0
    assert metrics["balance_validation_status"] == "review_required"
    assert metrics["confidence_band"] == "low"
    assert metrics["export_recommendation"] == "review_recommended"


def test_single_token_keeps_raw_evidence_and_existing_warnings():
    row = pdf._ParsedTransaction(pdf.NormalizedTransaction("2026-01-02", "PIX", 1100, "inflow"),
                                 raw_amount_token="1.100,00", warnings=["partial_statement"],
                                 source_line_refs=((1, 8),))
    recovered = pdf._maybe_reconcile_single_token_balance_noise(parsed_row=row, previous_running_balance=1000)
    assert recovered.raw_amount_token == "1.100,00" and recovered.source_line_refs == ((1, 8),)
    assert recovered.warnings == ["partial_statement", "amount_inferred_from_balances"]


@pytest.mark.parametrize("position,opening", [("1.100,00", 1000), ("1.150,00", 1050)])
def test_columnar_opening_is_calculated_not_printed(position, opening):
    result = pdf._parse_pdf_transactions_from_page_texts([
        f"Saldo Anterior\n02/01/2025 CREDITO PIX CLIENTE\nDOC\nValor\n100,00\nSaldo\n{position}"])
    assert [row.amount for row in result.transactions] == [100]
    metrics = result.parse_metrics
    assert "printed_opening_balance" not in metrics
    assert metrics["derived_opening_balance"] == opening
    assert metrics["balance_validation_status"] == "opening_inferred_from_posting"
    assert metrics["financial_controls_validated"] == 0


def test_default_opening_fallback_preserves_origin_even_when_value_matches_printed_variant():
    printed, inferred = [analyze(statement("+100,00 1.100,00", opening=value)) for value in (True, False)]
    assert printed.opening_balance == inferred.opening_balance == 900
    assert printed.original_opening_inferred_from is None
    assert inferred.original_opening_inferred_from == "posting"
    assert inferred.pdf_processing_metrics["financial_controls_validated"] == 0


def test_inferred_opening_does_not_supply_an_extra_ocr_checkpoint():
    result = parse(ocr(protocol_pages()))
    assert result.parse_metrics["derived_opening_balance"] == 100
    assert result.parse_metrics["balance_consistency_checked"] == 2
    assert result.parse_metrics["financial_controls_validated"] == 0
    assert result.canonical_transactions[0].warnings == ["manual_review_recommended"]


def test_matching_monthly_boundary_does_not_confirm_an_inferred_opening():
    august = inter_page()
    september = (august.replace("/08/", "/09/").replace("31/09", "30/09")
                 .replace(" 3,00 ", " 625,10 ").replace(" 993,00", " 1.615,10").replace(" 722,10", " 1.344,20"))
    result = parse_native([august, september])
    first, second = result.document_parts
    assert first["closing_balance"] == second["opening_balance"] == 722.10
    assert first["opening_inferred_from"] == second["opening_inferred_from"] == "posting"
    assert first["requires_review"] and second["requires_review"]
    assert result.parse_metrics["financial_controls_validated"] == 0
    assert result.parse_metrics["balance_bounds_unavailable"] == 1
    assert [row.source_page for row in result.canonical_transactions] == [1, 1, 1, 2, 2, 2]
    assert [cents(row.amount) for row in result.transactions] == [-9700, 99000, -27090] * 2


def test_clipped_digits_cannot_be_verified_by_the_same_balances():
    raw = uniprime_native(amount="30,0...")
    result = pdf.parse_pdf_transactions(raw)
    assert [cents(r.amount) for r in result.transactions] == [-3000, 5000]
    assert result.parse_metrics["financial_controls_validated"] == 0
    assert result.parse_metrics["balance_validation_status"] == "review_required"
    assert analyze(raw).original_opening_inferred_from is None


@pytest.mark.real_http
def test_original_opening_source_survives_manual_override_and_reopen(tmp_path):
    with review(tmp_path, statement("+100,00 1.100,00", opening=False), True) as (initial, save, export, reopen):
        assert initial["pdf_processing_metrics"]["export_recommendation_reason"] == "opening_inferred_from_posting"
        assert reopen()["original_opening_inferred_from"] == "posting"
        assert "inferido" in initial["review_guidance"]["message"]
        save([], opening_balance=0)
        state = reopen()
        assert state["original_opening_inferred_from"] == "posting"
        assert state["opening_balance"] == state["convert_opening_balance"] == 0
        assert not state["pdf_processing_metrics"]["financial_controls_validated"]
        assert export("ofx")["TRNAMT"] == ["100.00", "100.00"]


def test_independent_printed_debit_total_corroborates_only_the_unique_daily_gap():
    source = santander_extraction(damaged=True)
    result = parse(source)
    fee = result.canonical_transactions[1]
    assert cents(fee.amount) == -16 and "ocr_amount_recovered_from_summary" in fee.warnings
    assert result.parse_metrics["financial_controls_validated"] == 1
    assert result.parse_metrics["export_recommendation"] == "review_recommended"
    # Change just the debit total. The daily positions and the credit total are untouched.
    page = source.pages[1]
    lines = [replace(line, text="1.634,73") if line.bbox["top"] == .202 else line for line in page.lines]
    with pytest.raises((OcrFinancialAmbiguityError, PdfFinancialValidationError)):
        parse(replace(source, pages=[source.pages[0], replace(page, lines=lines), *source.pages[2:]]))


@pytest.mark.real_http
@pytest.mark.parametrize("pro", [False, True], ids=["free", "pro"])
def test_inference_survives_review_reload_restore_and_downloads(tmp_path, pro):
    with review(tmp_path, statement("1.100,00"), pro) as (initial, save, export, reopen):
        row = initial["preview_transactions"][1]
        assert "amount_inferred_from_balances" in row["warning_types"]
        guidance = initial["review_guidance"]
        assert guidance["category"] == "validation_incomplete"
        assert "diferença entre os saldos" in guidance["message"]
        assert "verificações entre saldos conferiram" not in guidance["message"]
        for edits, expected in [
            ([], 10000), ([change(row, 100, description="PIX REVISTO")], 10000),
            ([change(row, 101)], 10100), ([change(row, 100, action="restore")], 10000),
        ]:
            save(edits)
            state = reopen()
            metrics = state["pdf_processing_metrics"]
            assert metrics["financial_controls_validated"] == 0
            assert metrics["export_recommendation"] == "review_recommended"
            assert state["structured_result"]["export"]["recommended_review"]
            for key in ("report_transactions", "preview_transactions"):
                assert "amount_inferred_from_balances" in state[key][1]["warning_types"]
            for _ in range(2):
                assert [cents(x) for x in export("ofx")["TRNAMT"]] == [10000, expected]
                assert [cents(x["amount"]) for x in export("csv")] == [10000, expected]
                assert [cents(x[2] or 0) - cents(x[3] or 0) for x in export("xlsx")["Conversao"][1:]] == [10000, expected]
                assert reopen() == state
