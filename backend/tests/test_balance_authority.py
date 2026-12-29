"""A writer has no evidence beyond the approved statement projection."""
from dataclasses import replace

import pytest
from openpyxl import load_workbook

from app.application.default_conversion_pipeline import _resolve_closing_balance, _resolve_opening_balance
from app.application.export_artifact_service import ExportArtifactService
from app.application.models import ClosingResolution, TransactionRow

BOOK = (
    TransactionRow("2031-05-01", "ENTRADA LIMA", 30, "", "", running_balance=130, source_page=1),
    TransactionRow("2031-05-02", "SAIDA VERDE", -10, "", "", running_balance=120, source_page=2),
)


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("opening,closing", [(None, 120), (100, None), (None, None), (0, 0), (100, 120.01)])
def test_materialization_preserves_only_authorized_bounds(tmp_path, reverse, opening, closing):
    rows = list(BOOK[::-1] if reverse else BOOK)
    ExportArtifactService().write_convert_artifacts(
        tmp_path, report_rows=rows, opening_balance=opening, closing_balance=closing)
    book = load_workbook(tmp_path / "converted.xlsx", data_only=True)
    summary = dict(list(book["Resumo"].values)[1:])
    assert (summary["Saldo anterior"], summary["Saldo final"]) == (opening, closing)
    assert [r[1:] for r in list(book["Conversao"].values)[1:]] == [
        (r.description, max(r.amount, 0) or None, max(-r.amount, 0) or None, r.running_balance) for r in rows]
    ofx = (tmp_path / "converted.ofx").read_text("cp1252")
    assert ofx.count("<LEDGERBAL>") == int(closing is not None)
    assert ofx.count("<STMTTRN>") == 2


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("same_day", [False, True])
def test_accounting_prefix_is_independent_of_physical_direction(reverse, same_day):
    rows = [BOOK[0], replace(BOOK[1], date=BOOK[0].date) if same_day else BOOK[1]]
    if reverse:
        rows.reverse()
    assert _resolve_opening_balance(rows) == 100
    assert _resolve_closing_balance(rows) == 120
    assert [r.source_page for r in rows] == ([2, 1] if reverse else [1, 2])


@pytest.mark.parametrize("rows", [
    [BOOK[0], replace(BOOK[1], date=BOOK[0].date, amount=-30, running_balance=100)],
    [BOOK[0], replace(BOOK[1], running_balance=120.01)],
    [BOOK[0], TransactionRow("2031-05-03", "TARIFA AZUL", -20, "", "", running_balance=100), BOOK[1]],
])
def test_ambiguous_or_inconsistent_chain_cannot_prove_opening(rows):
    assert _resolve_opening_balance(rows) is None


@pytest.mark.parametrize("reverse", [False, True])
def test_sparse_intraday_position_does_not_prove_direction(reverse):
    rows = [replace(BOOK[0], date="2031-05-02", running_balance=140),
            replace(BOOK[1], running_balance=None),
            replace(BOOK[0], amount=10, running_balance=None)]
    if reverse:
        rows.reverse()
    assert _resolve_opening_balance(rows) is _resolve_closing_balance(rows) is None


def test_legacy_delete_reopen_restore_is_not_an_order_change(tmp_path):
    from app.application.storage_service import TempAnalysisStorage
    from tests.test_export_artifact_service import _build_snapshot

    data = replace(_build_snapshot(), report_transactions=list(BOOK[::-1]), preview_transactions=list(BOOK[::-1]),
                   total_inflows=30, total_outflows=-10, net_total=20, opening_balance=100, closing_balance=120)
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(data)
    storage.apply_convert_edits(data.analysis_id, [{"row_id": "row_1", "action": "delete"}])
    storage = TempAnalysisStorage(tmp_path)
    result = storage.apply_convert_edits(data.analysis_id, [{
        "row_id": "row_1", "action": "restore", "date": BOOK[1].date, "description": BOOK[1].description, "debit": 10}])
    assert [r["running_balance"] for r in result["preview_transactions"]] == [120, 130]
    assert (result["opening_balance"], result["closing_balance"]) == (100, 120)


def test_legacy_calculation_does_not_become_observed_after_text_edit(tmp_path):
    from app.application.storage_service import TempAnalysisStorage
    from tests.test_export_artifact_service import _build_snapshot

    rows = [replace(row, running_balance=None) for row in BOOK]
    data = replace(_build_snapshot(), file_type="csv", report_transactions=rows, preview_transactions=rows,
                   total_inflows=30, total_outflows=-10, net_total=20)
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(data)
    storage.apply_convert_edits(data.analysis_id, [], opening_balance=100)
    storage.apply_convert_edits(data.analysis_id, [
        {"row_id": "row_1", "date": BOOK[0].date, "description": "PIX NOVO", "credit": 30}])
    for options in ({}, {"bank_code": "341"}):
        path = storage.get_convert_report_path(data.analysis_id, "ofx", **options)
        assert "<LEDGERBAL>" not in path.read_text("cp1252")
        book = load_workbook(storage.get_convert_report_path(data.analysis_id, "xlsx"), data_only=True)
        assert list(book["Resumo"].values)[2] == ("Saldo final calculado na conversão", 120)


def test_conflict_does_not_supply_a_projected_terminal():
    rows = [replace(BOOK[0], running_balance=130.01), replace(BOOK[1], running_balance=None)]
    assert _resolve_closing_balance(rows, opening_balance=100) is None
    assert _resolve_closing_balance(rows, opening_balance=100.01) == 120.01


@pytest.mark.parametrize("pro", [False, True], ids=["free", "pro"])
@pytest.mark.parametrize("kind", ["reverse", "intraday", "cent_conflict"])
@pytest.mark.real_http
def test_downloaded_positions_through_review(tmp_path, monkeypatch, pro, kind):
    import re
    from io import BytesIO

    from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
    from tests.h3_finance.postings import ledger
    from tests.http_runtime import LoopbackClient
    from tests.test_passive_conversion import cents
    from tests.test_review_balances import review
    from tests.test_statement_review_parity import convert

    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    get = LoopbackClient.get
    downloads, workbooks = [], []

    def capture(self, *args, **kwargs):
        response = get(self, *args, **kwargs)
        if b"<STMTTRN>" in response.content:
            downloads.append(response.content)
        if response.content.startswith(b"PK"):
            workbooks.append(response.content)
        return response

    monkeypatch.setattr(LoopbackClient, "get", capture)
    doc = ledger(kind)
    conflict = kind == "cent_conflict"
    with review(tmp_path, generate_native_text_pdf(doc.rows), pro) as (initial, save, export, reopen):
        assert initial["review_guidance"]
        row = initial["preview_transactions"][0]
        command = {"row_id": row["transaction_id"], "date": row["date"], "description": row["description"]}

        def check(expected, positions):
            saved = reopen()
            assert [saved[k] for k in ("opening_balance", "closing_balance")] == ([None, None] if conflict else [100, 120])
            assert saved.get("original_opening_inferred_from") == (None if conflict else "posting")
            amounts = [(f.day, f.cents, f.memo) for f in expected]
            for rows in (saved["preview_transactions"], saved["report_transactions"], export("csv")):
                active = [r for r in rows if not r.get("is_deleted")]
                assert [(r["date"], cents(r["amount"]), r["description"]) for r in active] == amounts
            book = export("xlsx")
            summary = dict(book["Resumo"][1:])
            assert (summary["Saldo anterior"], summary["Saldo final"]) == ((None, None) if conflict else (100, 120))
            note = load_workbook(BytesIO(workbooks[-1]), data_only=True)["Resumo"]["B2"].comment
            if conflict:
                assert note is None
            else:
                assert note is not None and "saldo posterior" in note.text
                assert "Confira" in note.text
            assert [("-".join(reversed(r[0].split("-"))), cents(r[2] or 0) - cents(r[3] or 0), r[1])
                    for r in book["Conversao"][1:]] == amounts
            assert [cents(r[4]) if r[4] is not None else None for r in book["Conversao"][1:]] == list(positions)
            ofx = export("ofx")
            assert ofx["BALAMT"] == ([] if conflict else ["120.00"])
            assert [d[:8] for d in ofx["DTASOF"]] == ([] if conflict else [doc.bounds.day.replace("-", "")])
            assert [(d[:8], cents(v), m) for d, v, m in zip(ofx["DTPOSTED"], ofx["TRNAMT"], ofx["MEMO"], strict=True)] == [
                (d.replace("-", ""), v, m) for d, v, m in amounts]
            assert len(set(ofx["FITID"])) == len(expected)
            return ofx

        original = check(doc.expected, doc.positions)
        copied, path = convert(tmp_path / "round-trip", downloads[-1], "ofx")
        assert [(r.date, cents(r.amount)) for r in copied.preview_transactions] == [(r.day, r.cents) for r in doc.expected]
        assert re.findall(r"<FITID>([^<\r\n]+)", path.read_text("cp1252")) == original["FITID"]
        if conflict:
            save([dict(command, credit=30, description="PIX NOVO")])
            changed = check((replace(doc.expected[0], memo="PIX NOVO"), doc.expected[1]), doc.positions)
            save([dict(command, credit=30, action="restore")])
        else:
            save([dict(command, debit=10.01)])
            changed = check((replace(doc.expected[0], cents=-1001), doc.expected[1]), (11999, 13000))
            save([{"row_id": command["row_id"], "action": "delete"}])
            assert check(doc.expected[1:], (13000,))["FITID"] == original["FITID"][1:]
            save([dict(command, debit=10, action="restore")])
        assert [a != b for a, b in zip(original["FITID"], changed["FITID"], strict=True)] == [True, False]
        assert check(doc.expected, doc.positions) == original


@pytest.mark.parametrize("descending", [False, True])
def test_partial_ledger_does_not_extrapolate(descending):
    from app.application.default_conversion_pipeline import build_default_conversion_pipeline
    from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
    from tests.h3_finance.postings import ledger

    doc = ledger("reverse" if descending else "forward")
    raw = generate_native_text_pdf(doc.rows)
    pipeline = build_default_conversion_pipeline()
    result = pipeline.run(filename="sample.pdf", raw_bytes=raw, analysis_id="sample")
    parsed = replace(result.parsed_document, parse_metrics={**result.parsed_document.parse_metrics,
                     "partial_statement": 1, "export_recommendation": "review_recommended"})
    fragment = pipeline.run_parsed_document(document=result.document, parsed_document=parsed, analysis_id="fragment", parse_ms=0)
    data = fragment.analysis_data
    assert data.opening_balance is data.closing_balance is None
    assert [r.running_balance for r in data.preview_transactions] == [v / 100 for v in doc.positions]


@pytest.mark.parametrize("printed", [False, True])
def test_terminal_posting_reference_is_independent_of_opening_origin(tmp_path, printed):
    from app.application.default_conversion_pipeline import build_default_conversion_pipeline
    from app.application.storage_service import TempAnalysisStorage
    from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
    from tests.h3_finance.postings import ledger

    raw = generate_native_text_pdf(ledger("reverse").rows)
    pipeline = build_default_conversion_pipeline()
    result = pipeline.run(filename="sample.pdf", raw_bytes=raw, analysis_id="dated")
    metrics = dict(result.parsed_document.parse_metrics, printed_opening_balance=100)
    if printed:
        metrics["printed_closing_balance"] = 120
    parsed = replace(result.parsed_document, parse_metrics=metrics)
    data = pipeline.run_parsed_document(document=result.document, parsed_document=parsed, analysis_id="dated", parse_ms=0).analysis_data
    assert data.original_opening_inferred_from is None
    assert data.original_closing_reference == (None if printed else {"date": "2031-05-02", "amount": "120.0"})
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(data)
    storage.apply_convert_edits("dated", [{"row_id": data.preview_transactions[0].transaction_id, "action": "delete"}])
    ofx = TempAnalysisStorage(tmp_path).get_convert_report_path("dated", "ofx").read_text("cp1252")
    assert ("<DTASOF>20310501" if printed else "<DTASOF>20310502") in ofx


def test_grouped_conflict_keeps_every_observation_without_extrapolating():
    from app.application.parsers.pdf.grouped_controls import project_grouped_balances

    report = [replace(BOOK[0], source_sequence=1), replace(BOOK[1], source_sequence=2, running_balance=120.01)]
    preview = [replace(row) for row in report]
    metrics = {"printed_closing_balance": 120}
    part = {"balance_controls": [{"kind": "closing", "nature": "ledger", "date": "2031-05-31", "amount": 120}],
            "period": {"start_date": "2031-05-01", "end_date": "2031-05-31"}, "requires_review": False}
    assert project_grouped_balances(part, metrics, preview, report, 30, -10) == (None, 120, None)
    assert part["requires_review"] and part["printed_position_sequences"] == [1, 2]
    assert "calculated_closing_balance" not in part
    assert [r.running_balance for r in report] == [130, 120.01]
    assert metrics["export_recommendation"] == "review_recommended"


def test_separately_anchored_sparse_day_keeps_only_a_terminal_date():
    from app.application.default_conversion_pipeline import _closing_with_origin

    rows = [replace(BOOK[0], amount=10, running_balance=None),
            replace(BOOK[0], date=BOOK[1].date, running_balance=None),
            replace(BOOK[1], running_balance=130)]
    assert _closing_with_origin(rows, opening_balance=100, layout_name=None) == ClosingResolution(130, "2031-05-02")
    rows[1] = replace(rows[1], running_balance=140)
    rows[2] = replace(rows[2], running_balance=None)
    assert _closing_with_origin(rows, opening_balance=100, layout_name=None) == ClosingResolution(130, calculated=True)


@pytest.mark.parametrize("ocr", [False, True])
def test_independent_printed_endpoints_survive_conflicting_positions(monkeypatch, ocr):
    from app.application.default_conversion_pipeline import build_default_conversion_pipeline
    from tests.fixtures.recovery_acceptance import sicredi_combined
    from tests.ocr_conversion_http_helpers import configure_ocr
    from tests.test_page_financial_fragments import sicoob_split_row

    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    raw = configure_ocr(monkeypatch, sicredi_combined(mismatch=True)) if ocr else sicoob_split_row(mismatch=True)
    result = build_default_conversion_pipeline().run(filename="sample.pdf", raw_bytes=raw, analysis_id="controls")
    data = result.analysis_data
    assert (data.opening_balance, data.closing_balance) == (100, 110 if ocr else 140)
    assert data.original_opening_inferred_from is None
    assert [r.running_balance for r in data.preview_transactions] == ([79, 60, 110] if ocr else [150, 131, 140])
    assert not data.pdf_processing_metrics["financial_controls_validated"]
    assert data.pdf_processing_metrics["export_recommendation"] == "review_recommended"
    assert data.pdf_processing_metrics["printed_opening_balance"] == 100
    field = "terminal_posting_balance" if ocr else "printed_closing_balance"
    assert result.parsed_document.parse_metrics[field] == data.closing_balance
    assert ("printed_closing_balance" in data.pdf_processing_metrics) == (not ocr)


def test_last_visible_position_is_not_a_summary_of_missing_pages(tmp_path, monkeypatch):
    from tests.fixtures.recovery_acceptance import sicredi_combined
    from tests.ocr_conversion_http_helpers import configure_ocr
    from tests.test_statement_review_parity import convert

    source = sicredi_combined()
    page = source.pages[0]
    lines = [*page.lines[:-2], replace(page.lines[-2], text="Página 1 de 2")]
    raw = configure_ocr(monkeypatch, replace(source, pages=[replace(page, lines=lines)]))
    data, path = convert(tmp_path, raw)
    assert data.pdf_processing_metrics["partial_statement"] == 1
    assert (data.opening_balance, data.closing_balance) == (100, None)
    assert data.original_closing_reference is None
    assert [r.running_balance for r in data.preview_transactions] == [80, 60, 110]
    assert "<LEDGERBAL>" not in path.read_text("cp1252")
    book = load_workbook(path.with_name("converted.xlsx"), data_only=True)
    assert dict(list(book["Resumo"].values)[1:])["Saldo final"] is None


def test_inference_is_attached_to_the_amount_without_changing_summary_schema(tmp_path):
    from app.application.export_artifact_service import statement_export_options

    for source, expected in (("closing", "fechamento"), ("posting", "saldo posterior"), (None, None)):
        opts = statement_export_options({"original_opening_inferred_from": source}, 120)
        ExportArtifactService().write_convert_artifacts(
            tmp_path, report_rows=list(BOOK), opening_balance=100, closing_balance=120, **opts)
        sheet = load_workbook(tmp_path / "converted.xlsx", data_only=True)["Resumo"]
        assert list(sheet.values) == [("Campo", "Valor"), ("Saldo anterior", 100), ("Saldo final", 120)]
        note = sheet["B2"].comment
        assert (expected in note.text) if expected else note is None


@pytest.mark.parametrize("number,closing", [(1, 105), (2, None)])
def test_limited_query_requires_its_most_recent_page(tmp_path, monkeypatch, number, closing):
    from tests import test_oct27_final_priority as fixtures
    from tests.test_statement_review_parity import convert

    render = fixtures.grid_pdf
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    monkeypatch.setattr(fixtures, "grid_pdf", lambda pages: render([
        [*pages[0], (f"Página {number} de 2", .05, .93)]]))
    data, path = convert(tmp_path, fixtures.santander_limited())
    assert data.opening_balance is None and data.closing_balance == closing
    assert data.pdf_processing_metrics["partial_statement"] == 1
    assert not data.pdf_processing_metrics["financial_controls_validated"]
    assert [r.running_balance for r in data.preview_transactions] == [105, 100]
    assert ("<LEDGERBAL>" in path.read_text("cp1252")) == (number == 1)
    assert (data.original_closing_reference or {}).get("date") == ("2026-10-03" if number == 1 else None)


@pytest.mark.parametrize("ocr", [False, True])
@pytest.mark.parametrize("variant", ["partial", "conflict", "both", "bad_opening", "bad_closing", "bad_partial"])
def test_summary_authority_is_independent_of_visible_positions(tmp_path, monkeypatch, ocr, variant):
    from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
    from tests.ocr_conversion_http_helpers import configure_ocr
    from tests.test_oct27_today_ocr_controls import mercado
    from tests.test_recovery_case_fixes import mercado_pago_page
    from tests.test_statement_review_parity import convert, fields

    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    opening, closing, positions = (100, 130, [150, 130]) if ocr else (10, 60, [60, 40, 60])
    partial = variant in {"partial", "both", "bad_partial"}
    conflict = variant in {"conflict", "both"}
    bad_closing = variant in {"bad_closing", "bad_partial"}

    def change(text):
        if partial:
            text = text.replace("1/1", "1/3")
        if variant == "bad_opening":
            text = text.replace(f"Saldo inicial: R$ {opening},00", f"Saldo inicial: R$ {opening},019")
        if conflict or bad_closing:
            cents = "019" if bad_closing else "01"
            text = text.replace(f"Saldo final: R$ {closing},00", f"Saldo final: R$ {closing},{cents}")
        return text

    if ocr:
        source = mercado(annotated=False)
        page = source.pages[0]
        lines = [replace(line, text=change(line.text)) for line in page.lines]
        raw = configure_ocr(monkeypatch, replace(source, pages=[replace(page, lines=lines)]))
    else:
        raw = generate_native_text_pdf((change(mercado_pago_page()).splitlines(),))
    expected = (None if variant == "bad_opening" else opening, None if bad_closing else closing + (0.01 if conflict else 0))
    data, path = convert(tmp_path, raw)
    metrics = data.pdf_processing_metrics
    assert bool(metrics["partial_statement"]) == partial and not metrics["financial_controls_validated"]
    assert metrics["export_recommendation"] == "review_recommended"
    assert any("financial_validation_failed" in row.warning_types for row in data.preview_transactions) == (variant != "partial")
    assert (data.opening_balance, data.closing_balance) == expected
    assert (metrics.get("printed_opening_balance"), metrics.get("printed_closing_balance")) == expected
    assert data.original_opening_inferred_from is None and data.original_closing_reference is None
    assert [row.running_balance for row in data.preview_transactions] == positions
    assert fields(path.read_text("cp1252"), "BALAMT") == ([] if bad_closing else [f"{expected[1]:.2f}"])
    summary = load_workbook(path.with_name("converted.xlsx"), data_only=True)["Resumo"]
    assert (summary["B2"].value, summary["B3"].value) == expected
