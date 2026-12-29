"""Witnesses from the original ledger, independent of the review projection."""
import json
import re
from dataclasses import replace

import pytest
from openpyxl import load_workbook

from app.application.s3_analysis_storage import S3AnalysisStorage
from app.application.storage_service import TempAnalysisStorage
from tests.test_export_artifact_service import _build_snapshot
from tests.test_s3_analysis_storage import FakeS3Client


@pytest.fixture(params=["local", "s3"])
def reopen(tmp_path, request):
    client = FakeS3Client()

    def storage():
        if request.param == "s3":
            return S3AnalysisStorage(root_dir=tmp_path, bucket="synthetic", s3_client=client)
        return TempAnalysisStorage(tmp_path)
    return storage


def read(storage, key, **settings):
    path = storage.get_convert_report_path(key, "ofx", **settings)
    ofx = path.read_text("cp1252")
    book = load_workbook(storage.get_convert_report_path(key, "xlsx"), data_only=True)
    summary = book["Resumo"]
    values = tuple(c.value for c in summary["B"][1:3])
    notes = tuple(c.comment.text if c.comment else "" for c in summary["B"][1:3])
    saved = json.loads((path.parent / "analysis.json").read_text(encoding="utf8"))
    return values, notes, summary["A3"].value, re.findall(r"<BALAMT>([^<\s]+)", ofx), saved


def inactive(closing=150, *, dated=False):
    return replace(_build_snapshot(), transactions_total=0, report_transactions=[], preview_transactions=[],
                   total_inflows=0, total_outflows=0, net_total=0, opening_balance=150, closing_balance=closing,
                   original_closing_reference={"date": "2026-04-30", "amount": closing} if dated else None,
                   pdf_processing_metrics={"statement_no_activity": 1, "financial_controls_validated": 1,
                                           "ocr_balance_arithmetic_matches": 1})


@pytest.mark.parametrize("opening", [150, 100, 0])
@pytest.mark.parametrize("dated", [False, True])
def test_inactive_preserves_origin_even_if_arithmetic_agrees(reopen, opening, dated):
    data = inactive(dated=dated)
    key = data.analysis_id
    reopen().save_analysis(data)
    reopen().apply_convert_edits(key, [], opening_balance=opening)
    for settings in ({}, {"bank_code": "341"}):
        values, notes, label, ledger, saved = read(reopen(), key, **settings)
        assert values == (opening, 150)
        assert label == "Saldo final" and "manualmente" in notes[0]
        assert ("documento" if dated else "análise original") in notes[1]
        assert ledger == (["150.00"] if dated else [])
        assert not saved["pdf_processing_metrics"]["financial_controls_validated"]
        assert saved["_legacy_balance_source"]["closing"] == 150
        check = saved.get("statement_balance_check")
        if opening != 150:
            assert check["difference"] == 150 - opening
            assert "diverg" in notes[1].lower()
        else:
            assert check is None


@pytest.mark.parametrize("manual", [0, 150, 135])
@pytest.mark.parametrize("download", [False, True])
def test_manual_closing_does_not_borrow_date_or_replace_evidence(reopen, manual, download):
    data = inactive(dated=True)
    key = data.analysis_id
    reopen().save_analysis(data)
    if download:
        read(reopen(), key, closing_balance=manual)
    else:
        reopen().apply_convert_edits(key, [], closing_balance=manual)
    reopen().apply_convert_edits(key, [], opening_balance=100)
    values, notes, _, ledger, saved = read(reopen(), key, bank_code="341")
    assert values == (100, manual) and ledger == []
    assert saved["closing_balance"] == saved["convert_closing_balance"] == manual
    assert "manualmente" in notes[1] and "150" in notes[1]
    assert saved["_legacy_balance_source"]["closing"] == 150
    assert saved["statement_balance_check"]["difference"] == 50


def test_unobserved_empty_closing_stays_calculated_after_regeneration(reopen):
    data = inactive(closing=None)
    key = data.analysis_id
    reopen().save_analysis(data)
    reopen().apply_convert_edits(key, [], opening_balance=0)
    for settings in ({}, {"bank_code": "341"}):
        values, notes, label, ledger, saved = read(reopen(), key, **settings)
        assert values == (0, 0) and ledger == []
        assert label == "Saldo final calculado na conversão"
        assert "manualmente" in notes[0]
        assert saved.get("convert_closing_balance") is None
    reopen().apply_convert_edits(key, [], opening_balance=77)
    assert read(reopen(), key)[0] == (77, 77)


def test_all_deleted_preserves_dated_control_and_restores_initial_projection(reopen):
    data = replace(_build_snapshot(), opening_balance=50, closing_balance=130,
                   original_closing_reference={"date": "2026-04-30", "amount": 130},
                   pdf_processing_metrics={"financial_controls_validated": 1})
    key = data.analysis_id
    reopen().save_analysis(data)
    reopen().apply_convert_edits(key, [{"row_id": f"row_{n}", "action": "delete"} for n in (1, 2)])
    values, notes, _, ledger, saved = read(reopen(), key, bank_code="341")
    assert values == (50, 130) and ledger == ["130.00"]
    assert "documento" in notes[1] and "diverg" in notes[1].lower()
    assert saved["transactions_total"] == 0 and saved["statement_balance_check"]["difference"] == 80
    assert not saved["pdf_processing_metrics"]["financial_controls_validated"]
    reopen().apply_convert_edits(key, [
        {"row_id": f"row_{n}", "action": "restore", "date": row.date, "description": row.description,
         "credit" if row.amount > 0 else "debit": abs(row.amount)}
        for n, row in enumerate(data.report_transactions, 1)])
    values, notes, _, ledger, saved = read(reopen(), key, bank_code="341")
    assert values == (50, 130) and ledger == ["130.00"]
    assert "diverg" not in notes[1].lower() and saved.get("statement_balance_check") is None
    assert "_legacy_balance_source" not in saved and saved["pdf_processing_metrics"]["financial_controls_validated"]
    assert [r["running_balance"] for r in saved["report_transactions"]] == [150, 130]


@pytest.mark.parametrize("manual", [0, 130])
def test_manual_only_download_updates_persisted_review_without_recomputing_rows(reopen, manual):
    data = replace(_build_snapshot(), opening_balance=50, closing_balance=130,
                   original_closing_reference={"date": "2026-04-30", "amount": 130},
                   pdf_processing_metrics={"financial_controls_validated": 1})
    key = data.analysis_id
    reopen().save_analysis(data)
    for settings in ({"closing_balance": manual}, {"bank_code": "341"}):
        values, notes, _, ledger, saved = read(reopen(), key, **settings)
        assert values == (50, manual) and ledger == [f"{manual:.2f}"]
        assert "manualmente" in notes[1] and "130" in notes[1]
        assert saved["closing_balance"] == saved["structured_result"]["balances"]["closing_balance"] == manual
        assert saved["_legacy_balance_source"]["closing"] == 130
        assert not saved["pdf_processing_metrics"]["financial_controls_validated"]
        assert [r["running_balance"] for r in saved["preview_transactions"]] == [150, 130]


def test_opening_only_projection_cannot_reappear_as_a_ledger_after_delete(reopen):
    data = replace(_build_snapshot(), opening_balance=None, closing_balance=None)
    key = data.analysis_id
    reopen().save_analysis(data)
    reopen().apply_convert_edits(key, [], opening_balance=0)
    for projected, actions in ((80, []), (0, [{"action": "delete", "row_id": f"row_{n}"} for n in (1, 2)])):
        if actions:
            reopen().apply_convert_edits(key, actions)
        values, notes, label, ledger, saved = read(reopen(), key, bank_code="341")
        assert values == (0, projected) and ledger == []
        assert label == "Saldo final calculado na conversão"
        assert "manualmente" in notes[0] and saved["_legacy_balance_source"]["calculated_closing"] == projected
        assert saved.get("convert_closing_balance") is None


def test_indeterminate_old_projection_cannot_prove_a_date_or_a_calculation(tmp_path):
    data = replace(_build_snapshot(), opening_balance=50, closing_balance=130)
    store = TempAnalysisStorage(tmp_path)
    store.save_analysis(data)
    store.apply_convert_edits(data.analysis_id, [], opening_balance=50)
    path = tmp_path / data.analysis_id / "analysis.json"
    old = json.loads(path.read_text(encoding="utf8"))
    old["_legacy_balance_source"].pop("calculated_closing", None)
    path.write_text(json.dumps(old), encoding="utf8")
    values, notes, label, ledger, _ = read(TempAnalysisStorage(tmp_path), data.analysis_id, bank_code="341")
    assert values == (50, None) and ledger == []
    assert label == "Saldo final" and not notes[1]


def test_analysis_calculation_and_explicit_replacement_have_separate_origins(tmp_path):
    from app.application.conversion_assessment import assess_snapshot
    from app.application.default_conversion_pipeline import build_default_conversion_pipeline
    from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
    from tests.h3_finance.postings import ledger

    pipeline = build_default_conversion_pipeline()
    raw = generate_native_text_pdf(ledger("forward").rows)
    result = pipeline.run(filename="book.pdf", raw_bytes=raw, analysis_id="original")
    # Remove only the terminal observation. The entire tail is known.
    parsed = result.parsed_document
    parsed.canonical_transactions[-1].running_balance = None
    parsed.running_balances[-1] = None
    data = pipeline.run_parsed_document(document=result.document, parsed_document=parsed,
                                        analysis_id="rebuilt", parse_ms=0).analysis_data
    store = TempAnalysisStorage(tmp_path)
    store.save_analysis(data)
    key = data.analysis_id
    values, notes, _, original_ledger, saved = read(store, key)
    assert original_ledger == ["120.00"]
    assert values == (100, 120) and saved.get("original_closing_reference") is None
    assert "calculado na análise" in notes[1]
    assert assess_snapshot(saved).blocks[0].closing.origin == "calculated"
    first = data.preview_transactions[0]
    command = dict(row_id=first.transaction_id, date=first.date, description=first.description)
    store.apply_convert_edits(key, [dict(command, credit=31)])
    values, notes, _, ledger, saved = read(store, key, bank_code=data.bank_code)
    assert values == (100, None) and not notes[1] and not ledger
    assert assess_snapshot(saved).blocks[0].closing.cents is None
    store.apply_convert_edits(key, [dict(command, action="restore", credit=30)])
    assert read(store, key)[0] == (100, 120)
    values, notes, _, ledger, saved = read(store, key, closing_balance=120)
    assert values == (100, 120) and "manualmente" in notes[1] and ledger == ["120.00"]
    assert assess_snapshot(saved).blocks[0].closing.origin == "manual"


@pytest.mark.parametrize("printed", [120, 119.99])
def test_dated_reader_evidence_precedes_arithmetic_even_without_terminal_position(tmp_path, printed):
    from app.application.default_conversion_pipeline import build_default_conversion_pipeline
    from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
    from tests.h3_finance.postings import ledger

    pipeline = build_default_conversion_pipeline()
    raw = generate_native_text_pdf(ledger("forward").rows)
    result = pipeline.run(filename="book.pdf", raw_bytes=raw, analysis_id="original")
    parsed = result.parsed_document
    parsed.canonical_transactions[-1].running_balance = None
    parsed.running_balances[-1] = None
    parsed = replace(parsed, parse_metrics=dict(parsed.parse_metrics, printed_opening_balance=100,
                                               financial_controls_validated=1, export_recommendation="safe_to_export",
                                               balance_validation_status="validated", printed_balance_checks=0,
                                               ledger_date="2031-05-31", ledger_amount=str(printed)))
    data = pipeline.run_parsed_document(document=result.document, parsed_document=parsed,
                                        analysis_id="dated", parse_ms=0).analysis_data
    store = TempAnalysisStorage(tmp_path)
    store.save_analysis(data)
    values, notes, _, ledger_values, saved = read(store, data.analysis_id)
    assert values == (100, printed) and ledger_values == [f"{printed:.2f}"]
    assert "documento" in notes[1] and "documento" in notes[0]
    assert saved["original_closing_reference"]["date"] == "2031-05-31"
    assert not saved.get("original_closing_calculated")
    if printed != 120:
        assert saved["statement_balance_check"]["difference"] == -0.01
        assert "diverge" in notes[1]
        assert not saved["pdf_processing_metrics"]["financial_controls_validated"]
        assert saved["pdf_processing_metrics"]["export_recommendation"] == "review_recommended"
    first = data.preview_transactions[0]
    store.apply_convert_edits(data.analysis_id, [
        dict(row_id=first.transaction_id, date=first.date, description=first.description, credit=31)])
    values, notes, _, _, saved = read(store, data.analysis_id)
    assert values == (100, printed) and "diverge" in notes[1]
    assert saved["statement_balance_check"]["difference"] == round(printed - 121, 2)


@pytest.mark.parametrize("validated,rejected", [(False, False), (False, True), (True, False)])
def test_legacy_edit_does_not_expand_permissions_on_regeneration(tmp_path, validated, rejected):
    data = replace(_build_snapshot(), opening_balance=50, closing_balance=130,
                   pdf_processing_metrics={"financial_controls_validated": int(validated),
                                           "statement_validation_failed": int(rejected)},
                   ofx_evidence={"version": 1, "capture_revision": 2,
                                 "blocks": {"statement-1": {"closing_observed": True, "rejected": rejected}}},
                   original_closing_reference={"date": "2026-04-30", "amount": "130"})
    store = TempAnalysisStorage(tmp_path)
    store.save_analysis(data)
    change = dict(row_id="row_1", date="2026-04-01", description="SALARIO", credit=101)
    for step in (None, change, dict(change, action="restore", credit=100)):
        if step:
            store.apply_convert_edits(data.analysis_id, [step])
        values, notes, _, ledger, saved = read(TempAnalysisStorage(tmp_path), data.analysis_id, bank_code="341")
        assert ledger == (["130.00"] if validated else [])
        if step == change:
            assert values == (None if rejected else 50, 130) and "documento" in notes[1]
            assert saved["statement_balance_check"]["difference"] == -1


@pytest.mark.parametrize("selected", [False, True])
def test_insert_then_delete_in_inactive_statement_keeps_the_original_authority(reopen, selected):
    from app.application.conversion_assessment import assess_snapshot

    data = inactive()
    data.pdf_processing_metrics = {"statement_no_activity": 1, "financial_controls_validated": 0}
    if selected:
        data.pdf_processing_metrics["selected_parser"] = "explicit_no_activity"
    key = data.analysis_id
    reopen().save_analysis(data)
    reopen().apply_convert_edits(key, [dict(action="insert", transaction_id="manual", date="2026-04-02",
                                            description="PIX", credit=10)])
    values, notes, _, ledger, saved = read(reopen(), key, bank_code="341")
    assert values == (150, 150) and ledger == ["150.00"] and "diverge" in notes[1]
    assert saved["statement_balance_check"]["difference"] == -10 and saved["transactions_total"] == 1
    assert saved["structured_result"]["export"]["recommended_review"]
    assert not saved["pdf_processing_metrics"].get("statement_no_activity")
    reopen().apply_convert_edits(key, [dict(action="delete", row_id="manual")])
    values, notes, _, ledger, saved = read(reopen(), key, bank_code="341")
    assert values == (150, 150) and not ledger and "diverge" not in notes[1]
    assert saved["pdf_processing_metrics"]["statement_no_activity"] == 1
    assert saved["transactions_total"] == 0 and saved.get("statement_balance_check") is None
    assert assess_snapshot(saved).movements == "no_activity"
    assert "_review_balance_source" not in saved and "calculated_closing" not in saved["_legacy_balance_source"]


def test_manual_closing_must_not_enable_a_rejected_opening_on_download(tmp_path):
    data = replace(_build_snapshot(), opening_balance=50, closing_balance=130,
                   pdf_processing_metrics={"financial_controls_validated": 0, "printed_opening_balance": 50,
                                           "printed_closing_balance": 130})
    data.report_transactions[0].warning_types = ["financial_validation_failed"]
    store = TempAnalysisStorage(tmp_path)
    store.save_analysis(data)
    for opts in ({"bank_code": "341"}, {"closing_balance": 200}, {"bank_code": "341"}):
        values, notes, _, _, saved = read(store, data.analysis_id, **opts)
        assert values == (None, saved.get("convert_closing_balance")) and not notes[0]


@pytest.mark.parametrize("original,check", [("130.00", None), (130, {"difference": 5})])
def test_legacy_optional_evidence_cannot_break_manual_download(tmp_path, original, check):
    data = replace(_build_snapshot(), opening_balance=50, closing_balance=130,
                   pdf_processing_metrics={"financial_controls_validated": 1})
    store = TempAnalysisStorage(tmp_path)
    store.save_analysis(data)
    path = tmp_path / data.analysis_id / "analysis.json"
    old = json.loads(path.read_text(encoding="utf8"))
    old.update(closing_balance=original, statement_balance_check=check)
    path.write_text(json.dumps(old), encoding="utf8")
    values, notes, _, ledger, _ = read(store, data.analysis_id, closing_balance=99)
    assert values == (50, 99) and ledger == ["99.00"]
    assert "manualmente" in notes[1] and "130,00" in notes[1] and "diverge" not in notes[1]


def test_compatibility_snapshot_without_source_eligibility_cannot_revive_rejected_control():
    from dataclasses import asdict

    from app.application.review_commands import ReviewCommandService

    content = asdict(inactive(dated=True))
    content["pdf_processing_metrics"].update(statement_validation_failed=1, financial_controls_validated=0)
    content["_legacy_balance_source"] = {"opening": 150, "closing": 150, "seed": 150, "positions": []}
    prepared = ReviewCommandService().prepare_export(content, bank_code="341")
    assert prepared.effective_overrides["closing_balance"] is None
    assert prepared.effective_overrides["opening_balance"] is None


@pytest.mark.parametrize("inferred", [False, True])
def test_old_confirmed_opening_survives_without_promoting_old_projection(tmp_path, inferred):
    data = replace(_build_snapshot(), opening_balance=50, closing_balance=130,
                   pdf_processing_metrics={"financial_controls_validated": 1, "printed_opening_balance": 50})
    store = TempAnalysisStorage(tmp_path)
    store.save_analysis(data)
    key = data.analysis_id
    path = tmp_path / key / "analysis.json"
    old = json.loads(path.read_text(encoding="utf8"))
    for section in ("report_transactions", "preview_transactions"):
        old[section][0].update(amount=101, running_balance=151)
        old[section][1].update(running_balance=131)
    old.update(total_inflows=101, net_total=81, closing_balance=131,
               _legacy_balance_source=dict(seed=50, opening=50, closing=130, inferred=False, descending=False,
                                           positions=[150, 130], signature="original"))
    if inferred:
        old["_legacy_balance_source"].update(opening=None, inferred=True)
        old["pdf_processing_metrics"] = {"financial_controls_validated": 0}
    path.write_text(json.dumps(old), encoding="utf8")
    values, notes, _, ledger, _ = read(TempAnalysisStorage(tmp_path), key, bank_code="341")
    assert values == (50, None) and ("saldo posterior" if inferred else "documento") in notes[0]
    assert not notes[1] and ledger == []
    for options in ({"closing_balance": 0}, {"bank_code": "341"}):
        values, notes, _, ledger, saved = read(TempAnalysisStorage(tmp_path), key, **options)
        assert values == (50, 0) and ledger == ["0.00"]
        assert ("saldo posterior" if inferred else "documento") in notes[0]
        assert "manualmente" in notes[1] and not saved["pdf_processing_metrics"]["financial_controls_validated"]
