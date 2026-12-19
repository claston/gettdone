"""REL-02.6.4.1 — same Santander postings, independent financial expectations."""
import json
import re

import pytest
from openpyxl import load_workbook

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.storage_service import TempAnalysisStorage
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
from tests.fixtures.positioned_cash_statements import positioned_pdf
from tests.fixtures.recovery_acceptance import bb_outside_header, grid_pdf, sicredi_combined
from tests.ocr_conversion_http_helpers import configure_ocr
from tests.ofx_response_helpers import fixed_ofx_clock
from tests.test_bb_pending_marker import bb_pending_marker
from tests.test_oct28_late_statement_recovery import bradesco_reordered_period
from tests.test_page_financial_fragments import sicoob_split_row
from tests.test_recovery_case_fixes import mercado_pago_page
from tests.test_sicoob_statement_context import sisbr_pending_cells
from tests.test_statement_account_blocks import account_page, consolidated_pages, ocr_pages


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("PDF_MULTI_ACCOUNT_ENABLED", "true")
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def convert(root, raw, kind="pdf"):
    data = build_default_conversion_pipeline().run(filename="synthetic." + kind, raw_bytes=raw,
                                                   analysis_id="an_" + kind).analysis_data
    storage = TempAnalysisStorage(root)
    storage.save_analysis(data)
    return data, storage.get_convert_report_path(data.analysis_id, "ofx")


def edit(row, amount, **changes):
    return {"row_id": row.transaction_id, "date": row.date, "description": row.description,
            "credit" if amount > 0 else "debit": abs(amount), **changes}


def fields(block, tag):
    return re.findall(fr"<{tag}>([^<\s]+)", block)


@pytest.mark.parametrize(("fixture", "amounts", "balance", "asof"), [
    pytest.param(bb_outside_header, [-20, -10], 70, "20261007", id="bb-period"),
    pytest.param(lambda: bb_pending_marker(mismatch=True), [50, 200], 350, "20260831", id="bb-pending"),
    pytest.param(lambda: bradesco_reordered_period(mismatch=True), [50, -20], 130, "20261217", id="bradesco-totals"),
    pytest.param(lambda: generate_native_text_pdf((mercado_pago_page().replace("70,00", "71,00").splitlines(),)),
                 [50, -20, 20], 60, "20260704", id="mercado-totals"),
    pytest.param(lambda: grid_pdf(sisbr_pending_cells(idle_balance="151,00C")),
                 [50, 200, -20], 330, "20260703", id="sicoob-idle"),
    pytest.param(lambda: sicoob_split_row(mismatch=True), [50, -20, 10], 140, "20260703", id="sicoob-split"),
    pytest.param(lambda: sicredi_combined(mismatch=True), [-20, -20, 50], 110, "20260804", id="sicredi-position"),
])
def test_single_account_warning_preserves_original_export_without_claiming_validation(
    tmp_path, monkeypatch, fixture, amounts, balance, asof,
):
    source = fixture()
    raw = source if isinstance(source, bytes) else configure_ocr(monkeypatch, source)
    data, path = convert(tmp_path, raw)
    assert data.pdf_processing_metrics["financial_controls_validated"] == 0
    assert data.pdf_processing_metrics["export_recommendation"] == "review_recommended"
    assert any("financial_validation_failed" in row.warning_types for row in data.preview_transactions)
    assert data.closing_balance == balance
    exported = path.read_text(encoding="cp1252")
    assert [float(value) for value in fields(exported, "TRNAMT")] == amounts
    assert fields(exported, "BALAMT") == [f"{balance:.2f}"]
    assert fields(exported, "DTASOF") == [asof + "000000[-3:BRT]"]


@pytest.mark.parametrize("kind", ["pdf", "ofx"])
@pytest.mark.parametrize("multiple", [False, True], ids=["single", "multi"])
@fixed_ofx_clock
def test_postings_and_dated_ledger_survive_review_and_round_trip(tmp_path, kind, multiple):
    pages = consolidated_pages() if multiple else [account_page()]
    data, path = convert(tmp_path, positioned_pdf(pages))
    if kind == "ofx":
        data, path = convert(tmp_path, path.read_bytes(), "ofx")
    original = path.read_bytes()
    credit, debit = data.preview_transactions[:2]
    scoped_pdf = multiple and kind == "pdf"

    def check(edits, amounts, calculated, delta, difference, *, changed=True):
        # Reload from disk on every command. The previous edit is never the baseline.
        storage = TempAnalysisStorage(tmp_path)
        if edits:
            storage.apply_convert_edits(data.analysis_id, edits)
        snap = json.loads(path.with_name("analysis.json").read_text(encoding="utf-8"))
        exported = path.read_bytes().decode()
        blocks = exported.split("<STMTRS>")[1:]
        assert len(blocks) == 1 + multiple
        assert [float(a) for a in fields(blocks[0], "TRNAMT")] == amounts
        assert fields(blocks[0], "BALAMT") == ["130.00"]
        assert fields(blocks[0], "DTASOF") == ["20260930000000[-3:BRT]"]
        if multiple:
            assert blocks[1] == original.decode().split("<STMTRS>")[2]
            assert fields(blocks[1], "ACCTID") == ["987654"]
            assert fields(blocks[1], "TRNAMT") == ["50.00", "-20.00"]
            assert fields(blocks[1], "BALAMT") == ["230.00"]
            assert fields(blocks[1], "DTASOF") == ["20260930000000[-3:BRT]"]
            assert snap["opening_balance"] is snap["closing_balance"] is None
        rows = snap["preview_transactions"]
        assert rows == snap["report_transactions"]
        assert snap["structured_result"]["export"]["recommended_review"] is changed
        if kind == "ofx":
            assert all(row["running_balance"] is None for row in rows)
            assert snap.get("statement_balance_check") is None
        else:
            assert rows[1]["running_balance"] == calculated
            assert rows[0]["source_page"] == (2 if multiple else 1)
        if scoped_pdf or kind == "ofx":
            scope = rows[0]["statement_account"]
            assert scope == {**snap["document_parts"][0]["statement_account"],
                             **({"ofx_source": scope["ofx_source"]} if kind == "ofx" else {})}
            assert scope["closing_balance"] == 130
            assert scope["opening_balance"] == (100 if scoped_pdf else None)
            review = scope.get("account_review" if scoped_pdf else "ofx_review")
            assert bool(review) is changed
            if changed:
                assert (review["original_net"], review["reviewed_net"], review["net_change"]) == (30, 30 + delta, delta)
                if scoped_pdf:
                    assert review["calculated_closing_balance"] == calculated
                    assert review["difference"] == difference
                else:
                    assert "difference" not in review
        elif difference:
            assert snap["statement_balance_check"]["difference"] == difference
        else:
            assert snap.get("statement_balance_check") is None
        if not changed and edits:
            assert "statement_account_edited" not in rows[0]["warning_types"]

    check([], [50, -20], 130, 0, 0, changed=False)
    check([edit(credit, 50, description="PIX REVISTO")], [50, -20], 130, 0, 0, changed=False)
    check([edit(credit, 60)], [60, -20], 140, 10, -10)
    reimported, _ = convert(tmp_path / "reimport", path.read_bytes(), "ofx")
    assert [row.amount for row in reimported.preview_transactions] == [60, -20] + [50, -20] * multiple
    assert reimported.preview_transactions[0].statement_account["closing_balance"] == 130
    if scoped_pdf:
        for name in ("converted.xlsx", "report.xlsx"):
            book = load_workbook(path.with_name(name), data_only=True)
            summary = list(book["Resumo"].values)
            assert summary[1][6:9] == (100, 130, "Revisão necessária")
            assert summary[1][-3:] == (140, -10, 10)
            assert summary[2][6:9] == (200, 230, "Conciliado por conta")
            book.close()
    check([edit(debit, -30)], [60, -30], 130, 0, 0)
    check([edit(credit, 50), edit(debit, -20)], [50, -20], 130, 0, 0, changed=False)
    assert path.read_bytes() == original
    check([{"action": "delete", "row_id": credit.transaction_id}], [-20], 80, -50, 50)
    check([edit(credit, 50, action="restore")], [50, -20], 130, 0, 0, changed=False)
    assert path.read_bytes() == original


@pytest.mark.parametrize("mode", ["native", "text", "analysis"])
@fixed_ofx_clock
def test_scoped_dates_and_empty_block_keep_original_observations(tmp_path, monkeypatch, mode):
    pages = consolidated_pages()
    raw = positioned_pdf(pages) if mode == "native" else configure_ocr(monkeypatch, ocr_pages(pages), mode)
    data, path = convert(tmp_path, raw)
    storage = TempAnalysisStorage(tmp_path)
    credit, debit = data.preview_transactions[:2]
    original = path.read_bytes()

    def save(*edits):
        saved = storage.apply_convert_edits(data.analysis_id, list(edits))
        assert fields(path.read_text(), "BALAMT") == ["130.00", "230.00"]
        assert fields(path.read_text(), "DTASOF") == ["20260930000000[-3:BRT]"] * 2
        scope = saved["preview_transactions"][0]["statement_account"]
        assert (scope["period_start"], scope["period_end"]) == ("2026-09-01", "2026-09-30")
        return scope.get("account_review") or {}

    for date, bound in [("2026-08-31", "outside_start"), ("2026-10-01", "outside_end"), ("2026-09-02", None)]:
        review = save(edit(credit, 50, date=date))
        assert [key for key in review if key.startswith("outside_")] == ([bound] if bound else [])
        assert review["net_change"] == 0
        assert review.get("difference") == (None if bound else 0)
    empty = save(*[{"row_id": r.transaction_id, "action": "delete"} for r in (credit, debit)])
    assert (empty["calculated_closing_balance"], empty["difference"], empty["net_change"]) == (100, 30, -30)
    assert fields(path.read_text(), "TRNAMT") == ["50.00", "-20.00"]
    assert not save(edit(credit, 50, action="restore"), edit(debit, -20, action="restore"))
    assert path.read_bytes() == original


@fixed_ofx_clock
def test_rejected_block_never_becomes_eligible_and_restores_printed_positions(tmp_path):
    data, path = convert(tmp_path, positioned_pdf(consolidated_pages(mismatch=True)))
    initial = path.read_bytes()
    storage = TempAnalysisStorage(tmp_path)
    row = data.preview_transactions[2]
    assert fields(initial.decode(), "BALAMT") == ["130.00"]
    for value in (60, 50):
        saved = storage.apply_convert_edits(data.analysis_id, [edit(row, value)])
        assert fields(path.read_text(), "BALAMT") == ["130.00"]
        assert not saved["preview_transactions"][2]["statement_account"]["controls_validated"]
    assert saved["preview_transactions"][3]["running_balance"] == 231
    assert saved["preview_transactions"][3]["balance_check"]["difference"] == 1
    assert path.read_bytes() == initial


@fixed_ofx_clock
def test_zero_ledger_and_opposite_edits_do_not_cancel_across_accounts(tmp_path):
    pages = consolidated_pages()
    changes = {"30,00": "0,00", "20,00": "50,00", "20,00-": "50,00-"}
    pages[1] = [(x, y, changes.get(text, text)) for x, y, text in account_page(opening=0)]
    data, path = convert(tmp_path, positioned_pdf(pages))
    first, _, other, _ = data.preview_transactions
    storage = TempAnalysisStorage(tmp_path)
    initial = path.read_bytes()
    assert fields(initial.decode(), "BALAMT") == ["0.00", "230.00"]
    for edits, differences in [
        ([edit(first, 60), edit(other, 40)], [-10, 10]),
        ([edit(first, 50)], [None, 10]),
        ([edit(other, 50)], [None, None]),
    ]:
        saved = storage.apply_convert_edits(data.analysis_id, edits)
        parts = saved["document_parts"]
        assert [p["statement_account"].get("account_review", {}).get("difference") for p in parts] == differences
        assert [p["requires_review"] for p in parts] == [d is not None for d in differences]
        assert fields(path.read_text(), "BALAMT") == ["0.00", "230.00"]
        assert fields(path.read_text(), "DTASOF") == ["20260930000000[-3:BRT]"] * 2
    assert path.read_bytes() == initial


def test_legacy_unconfirmed_rows_cannot_inherit_a_valid_part_on_edit(tmp_path):
    data, path = convert(tmp_path, positioned_pdf(consolidated_pages()))
    metadata = path.with_name("analysis.json")
    snap = json.loads(metadata.read_text(encoding="utf-8"))
    for key in ("preview_transactions", "report_transactions"):
        for row in snap[key][:2]:
            row["statement_account"]["controls_validated"] = False
    metadata.write_text(json.dumps(snap), encoding="utf-8")
    for credit in (60, 50):
        TempAnalysisStorage(tmp_path).apply_convert_edits(data.analysis_id, [edit(data.preview_transactions[0], credit)])
        assert fields(path.read_text(), "BALAMT") == ["230.00"]
