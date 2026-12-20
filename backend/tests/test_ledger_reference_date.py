"""Synthetic, independently dated ledger controls for REL-02.5."""
import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.export_artifact_service import statement_export_options
from app.application.ofx_writer import build_ofx_statement
from app.application.storage_service import TempAnalysisStorage
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
from tests.fixtures.structured_statements import sumup_pages
from tests.ofx_response_helpers import fixed_ofx_clock
from tests.test_btg_summary_statement import btg_summary_pages
from tests.test_grouped_balance_controls import analyze, variant
from tests.test_multi_period_statements import bb_month
from tests.test_wise_statements import wise_lines


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def convert(tmp_path, *pages):
    raw = generate_native_text_pdf(tuple(tuple(page) for page in pages))
    analysis = build_default_conversion_pipeline().run(
        filename="synthetic.pdf", raw_bytes=raw, analysis_id="an_reference"
    ).analysis_data
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(analysis)
    return storage.get_convert_report_path(analysis.analysis_id, "ofx").read_text(encoding="cp1252")


@pytest.mark.parametrize("currency", ["BRL", "USD"])
@pytest.mark.parametrize("empty", [False, True])
def test_wise_uses_dated_currency_balance_instead_of_posting_or_issue(tmp_path, currency, empty):
    ofx = convert(tmp_path, wise_lines(currency, empty=empty))
    assert ofx.count("<STMTTRN>") == (0 if empty else 6)
    assert "<BALAMT>1.50" in ofx
    assert "<DTASOF>20260430" in ofx


def test_btg_zero_closing_after_last_posting_before_blocked_balance_and_issue(tmp_path):
    pages = [page.replace("a 05/06/2026", "a 07/06/2026")
             .replace("fechamento 05/06/2026", "fechamento 07/06/2026")
             .replace("05/06/2026 Saldo de fechamento", "07/06/2026 Saldo de fechamento")
             for page in btg_summary_pages()]
    ofx = convert(tmp_path, *(page.splitlines() for page in pages))
    assert ofx.count("<STMTTRN>") == 13
    assert "<DTPOSTED>20260605" in ofx
    assert "<BALAMT>0.00" in ofx
    assert "<DTASOF>20260607" in ofx


def test_sumup_preserves_dated_closing_with_inferred_opening(tmp_path):
    pages = [page.replace("30/09/2026 20:", "29/09/2026 20:").replace("30/09/2026 19:", "29/09/2026 19:")
             for page in sumup_pages()]
    ofx = convert(tmp_path, *(page.splitlines() for page in pages))
    assert ofx.count("<DTPOSTED>20260929") == 4
    assert "<BALAMT>50.00" in ofx and "<DTASOF>20260930" in ofx


@pytest.mark.parametrize("second", [2, 3])
def test_bb_closings_remain_local_even_when_global_balance_is_unavailable(tmp_path, second):
    pages = bb_month(1) + bb_month(second, opening=1030)
    ofx = convert(tmp_path, *(page.splitlines() for page in pages))
    assert ofx.count("<STMTTRN>") == 4
    assert ofx.count("<LEDGERBAL>") == ofx.count("<STMTRS>") == 2
    first, last = ofx.split("<STMTRS>")[1:]
    assert "<BALAMT>1030.00" in first and "<DTASOF>20250131" in first
    assert "<BALAMT>1060.00" in last
    assert ("<DTASOF>20250228" if second == 2 else "<DTASOF>20250331") in last


def test_bb_explicit_closing_is_distinct_from_period_end(tmp_path):
    page = bb_month(1)[0].replace("31/01/2025 S A L D O", "29/01/2025 S A L D O")
    ofx = convert(tmp_path, page.splitlines())
    assert "<DTPOSTED>20250101" in ofx and "<DTASOF>20250129" in ofx


def test_no_activity_never_deduces_balance_date_from_clock_or_period():
    period = {"start_date": "2026-11-01", "end_date": "2026-11-30", "basis": "document_metadata"}
    for window in (None, period):
        ofx = build_ofx_statement([], closing_balance=0, statement_period=window)
        assert "<LEDGERBAL>" not in ofx
    ofx = build_ofx_statement([], closing_balance=-1, closing_date="2026-11-29", statement_period=period)
    assert "<DTEND>20261201000000[-3:BRT]" in ofx and "<DTASOF>20261129" in ofx and "<BALAMT>-1.00" in ofx


@pytest.mark.parametrize("dated", [False, True])
def test_printed_negative_balance_with_or_without_own_date(tmp_path, dated):
    data = analyze(variant("-1.000,00", "-665,00", replace={} if dated else {"30/11/2026": None}))
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(data)
    ofx = storage.get_convert_report_path(data.analysis_id, "ofx", bank_code="341").read_text(encoding="cp1252")
    assert "<BALAMT>-665.00" in ofx
    assert ("<DTASOF>20261130" if dated else "<DTASOF>20261127") in ofx
    assert data.document_parts[0]["balance_controls"][-1]["date"] == ("2026-11-30" if dated else None)


@fixed_ofx_clock
def test_wise_reference_survives_reload_but_does_not_transfer_to_manual_value(tmp_path):
    data = analyze(generate_native_text_pdf((tuple(wise_lines()),)))
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(data)
    path = storage.get_convert_report_path(data.analysis_id, "ofx", bank_code="341")
    original = path.read_text(encoding="cp1252")
    assert "<DTASOF>20260430" in original
    TempAnalysisStorage(tmp_path).apply_convert_edits(data.analysis_id, [], closing_balance=1.5)
    assert path.read_text(encoding="cp1252") == original.replace("<DTASOF>20260430", "<DTASOF>20260410")


@pytest.mark.parametrize("mutation", ["manual", "duplicate", "invalid", "missing", "available", "calculated", "other_amount"])
def test_ambiguous_or_unrelated_control_cannot_supply_a_date(mutation):
    control = {"kind": "closing", "nature": "ledger", "origin": "printed", "date": "2026-11-30", "amount": "0.00"}
    part = {"included_in_statement": True, "closing_origin": "printed", "balance_controls": [control]}
    content = {"document_parts": [part]}
    assert statement_export_options(content, 0)["closing_date"] == "2026-11-30"
    if mutation == "manual":
        content["convert_closing_balance"] = 0
    elif mutation == "duplicate":
        part["balance_controls"].append(dict(control, date="2026-11-29"))
    else:
        control.update({"invalid": {"date": "2026-11-31"}, "missing": {"date": None}, "available": {"nature": "available"},
                        "calculated": {"origin": "calculated"}, "other_amount": {"amount": "0.01"}}[mutation])
    assert statement_export_options(content, 0)["closing_date"] is None
