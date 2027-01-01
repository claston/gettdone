"""Independent cash facts in cents. No reader-derived expected balances."""
from dataclasses import replace

import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from tests.test_passive_conversion import cents
from tests.test_pdf_parser_bradesco_daily_order import HEADER, native_pdf
from tests.test_review_balances import review

BOOK = ("10/07/2025 PIX BARRA 021056 Crédito 254,63 354,63",
        "21/07/2025 REEMBOLSO ROTA 06317 Crédito 44,02 398,65")
OPENING = "01/07/2025 SALDO INICIAL 100,00"
END = "29/07/2025 SALDO FINAL "
ACCOUNT = "Agência 7362 Conta 061703-8\nPeríodo: 01/07/2025 a 29/07/2025"
BUSINESS = HEADER.replace("Lançamentos\n", ACCOUNT + "\nLançamentos\n").strip()


def document(*controls, rows=BOOK, opening=OPENING, header=BUSINESS):
    return native_pdf(["\n".join(line for line in (header, opening, *rows, *controls) if line)])


def analyze(raw):
    return build_default_conversion_pipeline().run(filename="book.pdf", raw_bytes=raw, analysis_id="book").analysis_data


@pytest.mark.real_http
@pytest.mark.parametrize("pro", [False, True])
@pytest.mark.parametrize("printed", [39864, 39865, None])
def test_download_declared_close_or_terminal_position(tmp_path, monkeypatch, pro, printed):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    raw = document(END + ("398,64" if printed == 39864 else "398,65") if printed else "")
    with review(tmp_path, raw, pro) as (a, save, export, reopen):
        initial = export("ofx")
        assert initial["DTASOF"] == ["20250729000000[-3:BRT]" if printed else "20250721000000[-3:BRT]"]
        assert initial["BALAMT"] == ["398.64" if printed == 39864 else "398.65"]
        assert [cents(x) for x in initial["TRNAMT"]] == [25463, 4402]
        assert [r["document_number"] for r in export("csv")] == ["021056", "06317"]
        assert [cents(r[4]) for r in export("xlsx")["Conversao"][1:]] == [35463, 39865]
        if printed is None:
            assert not a["statement_balance_check"]
            return
        part = reopen()["document_parts"][0]
        assert [(c["kind"], c["date"], c["page"], c["line"]) for c in part["balance_controls"]] == [
            ("opening", "2025-07-01", 1, 10), ("closing", "2025-07-29", 1, 13)]
        assert [cents(r[1]) for r in export("xlsx")["Resumo"][1:4]] == [10000, printed, 39865]
        discrepancy = a["statement_balance_check"]
        if printed == 39864:
            assert cents(discrepancy["difference"]) == -1
            assert a["pdf_processing_metrics"]["export_recommendation"] == "review_recommended"
            assert a["review_guidance"]["category"] == "financial_discrepancy"
            assert not any(r["balance_check"] for r in a["preview_transactions"])
        else:
            assert not discrepancy
        first = a["preview_transactions"][0]
        original = dict(row_id=first["transaction_id"], description=first["description"], date=first["date"],
                        credit=254.63, document_number="021056")
        save([{**original, "description": "OUTRO HISTÓRICO"}])
        assert reopen()["statement_balance_check"] == discrepancy
        save([{**original, "credit": 254.70}])
        changed = reopen()
        assert cents(changed["statement_balance_check"]["difference"]) == printed - 39872
        assert [bool(r["balance_check"]) for r in changed["report_transactions"]] == [True, False]
        assert export("ofx")["DTASOF"] == initial["DTASOF"]
        save([dict(row_id=first["transaction_id"], action="delete")])
        assert cents(reopen()["statement_balance_check"]["difference"]) == printed - 14402
        assert export("ofx")["FITID"] == initial["FITID"][1:]
        save([{**original, "action": "restore"}])
        assert reopen()["statement_balance_check"] == discrepancy
        assert export("ofx") == initial
        save([], closing_balance=printed / 100)
        assert export("ofx")["DTASOF"] == ["20250721000000[-3:BRT]"]
        assert reopen()["document_parts"][0]["balance_controls"] == part["balance_controls"]


@pytest.mark.parametrize("delta", [-10000, -2, -1, 0, 1, 2, 10000])
@pytest.mark.parametrize("day", ["21", "29"])
def test_terminal_control_is_not_the_position(delta, day):
    n = 39865 + delta
    a = analyze(document(f"{day}/07/2025 SALDO FINAL {n // 100},{n % 100:02d}"))
    assert [cents(r.running_balance) for r in a.report_transactions] == [35463, 39865]
    assert cents(a.closing_balance) == n
    assert a.original_closing_reference["date"] == "2025-07-" + day
    check = a.statement_balance_check
    assert (cents(check.difference) if check else None) == (delta or None)
    if delta:
        assert not a.pdf_processing_metrics["financial_controls_validated"]
        assert a.pdf_processing_metrics["export_recommendation"] == "review_recommended"


@pytest.mark.parametrize("delta", [-100, -2, -1, 0, 1, 2, 100])
def test_offsetting_intervals_not_masked_by_closing(delta):
    n = 17036 + delta
    rows = (BOOK[0], f"29/07/2025 ORDENS QUINTAL 004572 Débito 184,27 {n // 100},{n % 100:02d}",
            "29/07/2025 DEVOLUÇÃO QUINTAL 004574 Crédito 184,27 354,63")
    a = analyze(document(END + "354,63", rows=rows))
    assert not a.statement_balance_check and a.closing_balance == 354.63
    for view in (a.preview_transactions, a.report_transactions):
        assert [cents(r.amount) for r in view] == [25463, -18427, 18427]
        assert [cents(r.running_balance) for r in view] == [35463, n, 35463]
        assert [("balance_consistency_failed" in r.warning_types) for r in view] == [False, bool(delta), bool(delta)]
        assert [(c.reference_line, cents(c.difference)) for r in view if (c := r.balance_check)] == (
            [(11, delta), (12, -delta)] if delta else [])
    if delta:
        assert a.pdf_processing_metrics["export_recommendation"] == "review_recommended"


@pytest.mark.parametrize("heading,left,right", [
    ("Data Histórico Valor Saldo", "254,63 354,63", "44,02 398,65"),
    ("Data Histórico Saldo Valor", "354,63 +254,63", "398,65 +44,02"),
    ("Data Histórico Valor Saldo", "+254,63 354,63", "+44,02 398,65"),
    ("Data Descrição Tipo Valor", "Crédito 254,63", "Crédito 44,02"),
    ("Data Histórico Valor Saldo", "+254,63", "+44,02"),
])
def test_distinct_grid_bindings_share_declared_close(heading, left, right):
    rows = ("10/07/2025 PIX BARRA " + left, "21/07/2025 REEMBOLSO ROTA " + right)
    a = analyze(document(END + "398,64", rows=rows, header=f"Extrato de conta corrente\n{ACCOUNT}\n{heading}"))
    assert [r.amount for r in a.report_transactions] == [254.63, 44.02]
    assert a.closing_balance == 398.64
    assert a.statement_balance_check.difference == -0.01
    assert a.original_closing_reference["date"] == "2025-07-29"


@pytest.mark.parametrize("order", [False, True])
def test_incompatible_terminals_never_decided_by_order(order):
    closes = [END + "398,65", END + "398,64"]
    a = analyze(document(*(closes[::-1] if order else closes)))
    assert a.closing_balance is a.original_closing_reference is None
    assert a.opening_balance == 100 and len(a.report_transactions) == 2
    assert a.pdf_processing_metrics["export_recommendation"] == "review_recommended"


@pytest.mark.parametrize("key,opening,closing,amounts", [
    ("neon_moderno", "05/11/2025 SALDO INICIAL 160,00", "06/02/2026 SALDO FINAL 84,99", [15, -60, -30]),
    ("picpay_grouped_2025", "01/01/2025 SALDO INICIAL 46,00", "01/01/2026 SALDO FINAL 0,99", [-65, 50, -30]),
])
def test_other_ledger_readers_preserve_an_independent_declaration(key, opening, closing, amounts):
    from textwrap import dedent

    from tests.test_pdf_parser_modern_accounts_examples import MODERN_ACCOUNT_CASES

    case = MODERN_ACCOUNT_CASES[key]
    text = dedent(case["text"]).strip().replace("Saldo final do período R$ 1,00", opening)
    if key == "neon_moderno":
        text = text.replace("Pix recebido", opening + "\nPix recebido")
    a = analyze(native_pdf([text + "\n" + closing]))
    assert a.layout_inference_name == case["profile"]
    assert [r.amount for r in a.report_transactions] == amounts
    assert a.closing_balance == (84.99 if key == "neon_moderno" else .99)
    assert a.statement_balance_check.difference == -0.01
    assert a.pdf_processing_metrics["export_recommendation"] == "review_recommended"


@pytest.mark.parametrize("descending", [True, False])
def test_grouped_positions_with_a_balanced_total_still_have_two_discrepancies(descending):
    from app.application.parsers.pdf.grouped_controls import project_grouped_balances
    from tests.test_balance_authority import BOOK as ledger

    report = [replace(row, source_sequence=i, source_line=i, running_balance=row.running_balance + .01, warning_types=[])
              for i, row in enumerate(ledger, 1)]
    if descending:
        report.reverse()
    preview = [replace(row, warning_types=[]) for row in report]
    metrics = {"printed_opening_balance": 100, "printed_closing_balance": 120}
    part = {"balance_controls": [
        dict(kind="opening", nature="ledger", date="2031-05-01", amount=100, page=1, line=1),
        dict(kind="closing", nature="ledger", date="2031-05-31", amount=120, page=2, line=7)],
        "requires_review": False}
    assert project_grouped_balances(part, metrics, preview, report, 30, -10) == (100, 120, None)
    assert metrics["printed_interval_discrepancies"] == 2
    assert metrics["export_recommendation"] == "review_recommended"
    assert part["closing_interval_check"]["difference"] == -0.01
    for rows in (preview, report):
        assert [r.balance_check.difference for r in rows if r.balance_check] == [0.01]


def test_no_endpoints_are_needed_to_compare_two_printed_positions():
    rows = (BOOK[0], "29/07/2025 ORDENS QUINTAL 004572 Débito 184,27 170,35",
            "29/07/2025 DEVOLUÇÃO QUINTAL 004574 Crédito 184,27 354,63")
    a = analyze(document(rows=rows, opening=None))
    assert [cents(r.balance_check.difference) for r in a.report_transactions if r.balance_check] == [-1, 1]
    assert a.statement_balance_check is None
    assert a.pdf_processing_metrics["export_recommendation"] == "review_recommended"


@pytest.mark.parametrize("label,amount,declared", [
    ("SALDO FINAL", "138,50", 138.50), ("SALDO FINAL", "138,49", 138.49),
    ("SALDO FINAL DISPONÍVEL", "138,47", None), ("SALDO FINAL BLOQUEADO", "4,00", None),
    ("SALDO FINAL APLICADO", "550,00", None),
])
def test_detached_summary_cannot_fill_a_missing_last_position(tmp_path, label, amount, declared):
    from app.application.storage_service import TempAnalysisStorage

    cells = ["BANCO SIMULADO", "Extrato de conta corrente", "Período de 01/03/2026 a 31/03/2026",
             "Titular", "Empresa Fictícia", "Agência", "8439", "Conta corrente", "00062913-4", "Moeda",
             "BRL", "Data", "Histórico", "Valor (R$)", "Saldo (R$)", "01/03/2026", "SALDO ANTERIOR", "110,00",
             "02/03/2026", "PIX TESTE", "40,50", "05/03/2026", "TARIFA TESTE", "-2,00",
             "05/03/2026", "TARIFA TESTE", "-2,00", "27/03/2026", "PAGAMENTO TESTE", "-8,00",
             "31/03/2026", label, amount]
    a = analyze(native_pdf(["\n".join(cells)]))
    assert a.pdf_processing_metrics["selected_parser"] == "tabular"
    assert [r.amount for r in a.report_transactions] == [40.50, -2, -2, -8]
    assert all(r.running_balance is None and r.balance_check is None for r in a.report_transactions)
    assert not a.document_parts[0]["printed_position_sequences"]
    assert a.document_parts[0]["calculated_closing_balance"] == 138.50
    assert a.closing_balance == declared
    if declared == 138.49:
        assert a.statement_balance_check.difference == -0.01
    else:
        assert a.statement_balance_check is None
    store = TempAnalysisStorage(tmp_path)
    store.save_analysis(a)
    ofx = store.get_convert_report_path(a.analysis_id, "ofx").read_text("cp1252")
    assert ("<LEDGERBAL>" in ofx) == (declared is not None)
    if declared is not None:
        assert "<DTASOF>20260331" in ofx


def test_opening_alone_does_not_make_a_period_summary(tmp_path):
    from openpyxl import load_workbook

    from app.application.storage_service import TempAnalysisStorage

    header = "Extrato de conta corrente\nData Histórico Valor Saldo"
    rows = ("10/07/2025 PIX +254,63 354,63", "21/07/2025 LUZ +44,02 398,65")
    a = analyze(document(header=header, rows=rows))
    assert a.closing_balance == 398.65
    assert a.original_closing_reference["date"] == "2025-07-21"
    assert a.statement_balance_check is None
    store = TempAnalysisStorage(tmp_path)
    store.save_analysis(a)
    sheet = load_workbook(store.get_convert_report_path(a.analysis_id, "xlsx"))["Resumo"]
    assert sheet["B3"].value == 398.65
    assert not any("informado no PDF" in str(row[0]) for row in sheet.values)


@pytest.mark.real_http
@pytest.mark.parametrize("delta", [-1, 0, 1, 2])
def test_tabular_positions_do_not_require_a_dated_opening(tmp_path, monkeypatch, delta):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    raw = native_pdf(["\n".join([
        "SICREDI", "Associado EMPRESA EXEMPLO", "Cooperativa 0101", "Conta 12345-6", "Extrato",
        "Período de 01/04/2024 a 30/04/2024", "Data Descrição Documento Valor (R$) Saldo (R$)",
        "SALDO ANTERIOR 100,00", "01/04/2024 RECEBIMENTO PIX PIX_CRED 100001 +254,63 354,63",
        f"02/04/2024 PIX CLIENTE 100002 -184,27 170,{36+delta:02d}",
        "03/04/2024 PIX CLIENTE 100003 +184,27 354,63",
    ])])
    with review(tmp_path, raw, False) as (a, save, export, reopen):
        assert a["pdf_processing_metrics"]["selected_parser"] == "tabular"
        assert [cents(r["amount"]) for r in a["preview_transactions"]] == [25463, -18427, 18427]

        def differences(state):
            return [cents((r.get("balance_check") or {}).get("difference", 0)) for r in state["preview_transactions"]]

        assert differences(a) == [0, delta, -delta]
        assert reopen()["document_parts"][0]["balance_controls"][0]["date"] is None
        initial = export("ofx")
        first = a["preview_transactions"][0]
        edit = dict(row_id=first["transaction_id"], date=first["date"], description=first["description"],
                    credit=255.63, document_number=first["document_number"])
        save([edit])
        assert differences(reopen()) == [-100, delta, -delta]
        save([{**edit, "credit": 254.63}])
        assert differences(reopen()) == [0, delta, -delta]
        assert export("ofx") == initial


@pytest.mark.parametrize("offset", [-1, 0, 1])
def test_reader_control_closes_the_last_interval_even_when_both_residuals_cancel(tmp_path, offset):
    from app.application.storage_service import TempAnalysisStorage
    from tests.h3_finance.postings import ledger
    from tests.h3_finance.reader import render
    from tests.test_balance_provenance import read

    pipeline = build_default_conversion_pipeline()
    result = pipeline.run(filename="grid.pdf", raw_bytes=render("pdf", ledger("forward").rows), analysis_id="grid")
    parsed = result.parsed_document
    parsed.canonical_transactions[-1].running_balance = parsed.running_balances[-1] = (12000 + offset) / 100

    def project(day):
        metrics = dict(parsed.parse_metrics, printed_opening_balance=100, ledger_date=day, ledger_amount="120")
        return pipeline.run_parsed_document(document=result.document, parsed_document=replace(parsed, parse_metrics=metrics),
                                            analysis_id="control", parse_ms=0).analysis_data

    a = project("2031-05-20")
    assert a.closing_balance == 120 and a.original_closing_reference["date"] == "2031-05-20"
    assert a.statement_balance_check is None
    assert a.pdf_processing_metrics["printed_interval_discrepancies"] == (2 if offset else 0)
    if offset:
        assert cents(a.report_transactions[-1].balance_check.difference) == offset
        assert cents(a.document_parts[0]["closing_interval_check"]["difference"]) == -offset
    store = TempAnalysisStorage(tmp_path)
    store.save_analysis(a)
    last = a.preview_transactions[-1]
    for day in ("2031-05-03", "2031-05-21", last.date):
        store.apply_convert_edits(a.analysis_id, [dict(row_id=last.transaction_id, date=day,
                                                       description=last.description, debit=10)])
        saved = read(store, a.analysis_id)[-1]
        part = saved["document_parts"][0]
        metrics = saved["pdf_processing_metrics"]
        if day == "2031-05-21":
            assert "closing_interval_check" not in part and "printed_interval_discrepancies" not in metrics
            assert metrics["export_recommendation"] == "review_recommended"
        else:
            assert metrics["printed_interval_discrepancies"] == (2 if offset else 0)
            if offset:
                assert cents(part["closing_interval_check"]["difference"]) == -offset
                assert part["closing_interval_check"]["reference_date"] == day
    for day in ("2031-05-01", "2031-06-01", "2031-05-32"):
        rejected = project(day)
        assert rejected.closing_balance is None and rejected.original_closing_reference is None
        assert rejected.pdf_processing_metrics["export_recommendation"] == "review_recommended"


def test_dated_reader_control_also_precedes_a_present_posting(tmp_path):
    from app.application.storage_service import TempAnalysisStorage
    from tests.h3_finance.postings import ledger
    from tests.h3_finance.reader import render
    from tests.test_balance_provenance import read

    pipeline = build_default_conversion_pipeline()
    result = pipeline.run(filename="grid.pdf", raw_bytes=render("pdf", ledger("forward").rows), analysis_id="grid")
    parsed = result.parsed_document
    metrics = dict(parsed.parse_metrics, printed_opening_balance=100, ledger_date="2031-05-31", ledger_amount="119.99")
    a = pipeline.run_parsed_document(document=result.document, parsed_document=replace(parsed, parse_metrics=metrics),
                                     analysis_id="control", parse_ms=0).analysis_data
    assert a.report_transactions[-1].running_balance == 120
    assert a.closing_balance == 119.99
    assert a.statement_balance_check.difference == -0.01
    assert a.original_closing_reference["date"] == "2031-05-31"

    store = TempAnalysisStorage(tmp_path)
    store.save_analysis(a)
    first = a.preview_transactions[0]
    edit = dict(row_id=first.transaction_id, date=first.date, description=first.description)
    for credit, difference in ((31, -101), (30, -1)):
        store.apply_convert_edits(a.analysis_id, [dict(edit, credit=credit)])
        values, notes, _, exported, saved = read(store, a.analysis_id)
        assert values == (100, 119.99) and exported == ["119.99"]
        assert "diverge" in notes[1]
        assert cents(saved["statement_balance_check"]["difference"]) == difference
        assert saved["original_closing_reference"]["date"] == "2031-05-31"


@pytest.mark.parametrize("title", ["Investimentos", "Investimentos CDB", "Aplicações - CDB",
                                   "Fundos de investimento", "Lançamentos futuros"])
def test_detached_appendix_cannot_lend_a_date_to_cash(title):
    a = analyze(document(title, END + "350,00"))
    assert a.closing_balance == 398.65
    assert a.original_closing_reference["date"] == "2025-07-21"
    assert a.statement_balance_check is None


@pytest.mark.parametrize("control", [
    "SALDO FINAL 350,00", "20/07/2025 SALDO FINAL 350,00", "30/07/2025 SALDO FINAL 350,00",
    END + "US$ 350,00", END + "-350,00 C", "32/07/2025 SALDO FINAL 350,00",
])
def test_unusable_closing_is_never_replaced_by_a_posting(control):
    a = analyze(document(control))
    assert [r.amount for r in a.preview_transactions] == [254.63, 44.02]
    assert a.closing_balance is a.original_closing_reference is a.statement_balance_check is None
    assert a.pdf_processing_metrics["export_recommendation"] == "review_recommended"
    assert a.document_parts[0]["balance_controls"][-1]["line"] == 13


def test_explicit_currency_must_belong_to_the_same_ledger():
    header = BUSINESS.replace("Lançamentos\n", "Moeda: USD\nLançamentos\n")
    a = analyze(document(END + "R$ 398,65", header=header))
    assert a.closing_balance is a.original_closing_reference is None
    assert a.pdf_processing_metrics["export_recommendation"] == "review_recommended"


def test_closed_total_does_not_erase_both_boundary_intervals():
    a = analyze(document(END + "399,65", opening=OPENING.replace("100,00", "101,00")))
    assert a.statement_balance_check is None
    assert a.report_transactions[0].balance_check.difference == -1
    assert a.report_transactions[0].balance_check.reference_line == 10
    assert a.report_transactions[1].balance_check is None
    interval = a.document_parts[0]["closing_interval_check"]
    assert (interval["difference"], interval["reference_line"], interval["movements_count"]) == (1, 12, 0)
    assert a.pdf_processing_metrics["printed_interval_discrepancies"] == 2
    assert a.pdf_processing_metrics["export_recommendation"] == "review_recommended"


def test_opening_remains_a_checkpoint_even_without_a_closing():
    a = analyze(document(opening=OPENING.replace("100,00", "100,01")))
    assert a.report_transactions[0].balance_check.difference == -0.01
    assert a.report_transactions[1].balance_check is a.statement_balance_check is None
    assert a.pdf_processing_metrics["export_recommendation"] == "review_recommended"


def test_mid_grid_balance_and_conflicting_openings_are_not_endpoints():
    a = analyze(document(rows=(BOOK[0], END + "354,63", BOOK[1])))
    assert a.closing_balance is a.original_closing_reference is None
    b = analyze(document(rows=("01/07/2025 SALDO INICIAL 105,00", *BOOK)))
    assert b.opening_balance is None
    assert b.pdf_processing_metrics["export_recommendation"] == "review_recommended"


@pytest.mark.parametrize("amount", ["0,00", "398,65", "350,00 D"])
def test_identical_repeated_declarations_preserve_date_and_signed_amount(tmp_path, amount):
    from app.application.storage_service import TempAnalysisStorage

    data = analyze(document(END + amount, END + amount))
    store = TempAnalysisStorage(tmp_path)
    store.save_analysis(data)
    ofx = store.get_convert_report_path(data.analysis_id, "ofx").read_text("cp1252")
    assert "<DTASOF>20250729" in ofx
    expected = {"0,00": "0.00", "398,65": "398.65", "350,00 D": "-350.00"}[amount]
    assert "<BALAMT>" + expected in ofx


def test_xlsx_date_belongs_to_cash_even_when_portfolio_precedes_the_close(tmp_path):
    from openpyxl import load_workbook

    from app.application.storage_service import TempAnalysisStorage

    data = analyze(document("INVESTIMENTOS", "26/07/2025 SALDO FINAL 883,50", "CONTA CORRENTE", END + "398,65"))
    store = TempAnalysisStorage(tmp_path)
    store.save_analysis(data)
    sheet = load_workbook(store.get_convert_report_path(data.analysis_id, "xlsx"))["Resumo"]
    assert sheet["B3"].value == 398.65
    assert "29-07-2025" in sheet["B3"].comment.text


@pytest.mark.parametrize("delta", [-1, 0, 1])
@pytest.mark.parametrize("reverse", [True, False])
def test_exact_sparse_interval_resets_on_each_printed_position(reverse, delta):
    from app.application.models import CanonicalTransaction
    from app.application.normalization.balance import annotate_balance_consistency

    rows = [CanonicalTransaction(f"2025-07-{i:02}", "TESTE", n / 100, "inflow" if n > 0 else "outflow",
                                 running_balance=p / 100 if p is not None else None, source_line=i)
            for i, (n, p) in enumerate([(3000, 13000), (-2500, None), (-500, 10000 + delta), (3000, 13000)], 1)]
    if reverse:
        rows.reverse()
    assert annotate_balance_consistency(rows, descending=reverse, exact_cents=True) == (2, 2 if delta else 0)
    checks = [r.balance_check for r in rows if r.balance_check]
    assert [cents(c.difference) for c in checks] == ([delta, -delta] if delta else [])
    if delta:
        assert [c.movements_count for c in checks] == ([1, 2] if reverse else [2, 1])


@pytest.mark.real_http
def test_local_ocr_preserves_the_dated_declaration(tmp_path, monkeypatch):
    from app.application.document_extraction_models import ExtractedLine, ExtractedPage, RawDocumentExtraction
    from tests.ocr_conversion_http_helpers import configure_ocr

    page = [*BUSINESS.splitlines(), OPENING, *BOOK, END + "398,64"]
    lines = [ExtractedLine(f"line{i}", 1, i, text, 99, {"left": .03, "top": i * .04, "width": .85, "height": .02})
             for i, text in enumerate(page, 1)]
    raw = configure_ocr(monkeypatch, RawDocumentExtraction("synthetic", "offline", [ExtractedPage(1, lines)], {}))
    with review(tmp_path, raw, False) as (a, _, export, reopen):
        assert a["pdf_processing_metrics"]["textract_used"]
        assert reopen()["statement_balance_check"]["difference"] == -0.01
        assert export("ofx")["DTASOF"] == ["20250729000000[-3:BRT]"]
        assert export("ofx")["BALAMT"] == ["398.64"]


@pytest.mark.real_http
def test_edit_without_opening_preserves_each_comparable_interval(tmp_path, monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    with review(tmp_path, document(END + "398,64", opening=None), False) as (a, save, _, reopen):
        row = a["preview_transactions"][1]
        edit = dict(row_id=row["transaction_id"], description=row["description"], date=row["date"],
                    credit=44.07, document_number="06317")
        save([edit])
        state = reopen()
        assert state["report_transactions"][1]["balance_check"]["difference"] == -0.05
        assert state["document_parts"][0]["closing_interval_check"]["difference"] == -0.01
        assert state["pdf_processing_metrics"]["printed_interval_discrepancies"] == 2
        save([dict(row_id=row["transaction_id"], action="delete")])
        assert reopen()["document_parts"][0]["closing_interval_check"]["difference"] == 44.01
        save([{**edit, "action": "restore", "credit": 44.02}])
        assert reopen()["document_parts"] == a["document_parts"]
        save([], opening_balance=100)
        assert reopen()["document_parts"][0]["calculated_closing_balance"] == 398.65

@pytest.mark.parametrize("parts", [
    ("29/07/25 SALDO FINAL 398,64",), ("SALDO FINAL EM 29/07/2025 398,64",),
    ("29/07/2025 SALDO FINAL", "398,64"), ("29/07/2025", "SALDO FINAL", "398,64"),
])
@pytest.mark.parametrize("typed", [True, False])
def test_adjacent_control_cells_keep_their_own_day_and_amount(parts, typed):
    options = {} if typed else dict(header=f"Extrato de conta corrente\n{ACCOUNT}\nData Histórico Valor Saldo",
                                   rows=("10/07/2025 PIX +254,63 354,63", "21/07/2025 LUZ +44,02 398,65"))
    a = analyze(document(*parts, **options))
    assert [r.amount for r in a.report_transactions] == [254.63, 44.02]
    assert a.original_closing_reference["date"] == "2025-07-29"
    assert a.statement_balance_check.difference == -0.01
    assert a.document_parts[0]["balance_controls"][-1]["line"] == (12 if typed else 7) + len(parts)


@pytest.mark.real_http
def test_reopened_pro_batch_observes_suspension_and_restoration_of_interval_counts(tmp_path, monkeypatch):
    from tests.ocr_conversion_http_helpers import worker_case

    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    keys = ("printed_interval_discrepancies", "balance_consistency_checked", "balance_consistency_failed",
            "printed_balance_checks")
    raw = document("21/07/2025 SALDO FINAL 398,64")
    with worker_case(tmp_path, raw, include_batch_id=True) as (client, job, batch):
        original = job["result"]["analysis"]
        row = original["preview_transactions"][1]

        def saved_at(day):
            edit = dict(row_id=row["transaction_id"], description=row["description"], date=day,
                        credit=44.02, document_number="06317")
            response = client.post("/api/pro/convert-edits/" + original["analysis_id"],
                                   json=dict(job_id=job["job_id"], batch_id=batch, edits=[edit]))
            assert response.status_code == 200
            batch_result = client.get("/api/pro/conversion-batches/" + batch)
            assert batch_result.status_code == 200
            return batch_result.json()["jobs"][0]["result"]["analysis"]

        outside = saved_at("2025-07-23")
        metrics = outside["pdf_processing_metrics"]
        assert outside["statement_balance_check"] is None
        assert metrics["export_recommendation_reason"] == "unconfirmed_balance_scope"
        assert not set(keys).intersection(metrics)
        assert outside["review_guidance"]["category"] == "validation_incomplete"
        restored = saved_at(row["date"])
        assert [restored["pdf_processing_metrics"][k] for k in keys] == [1, 3, 1, 4]
        assert restored["statement_balance_check"]["difference"] == -0.01


@pytest.mark.real_http
def test_date_edit_outside_control_window_suspends_and_restores_checks(tmp_path, monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    with review(tmp_path, document("21/07/2025 SALDO FINAL 398,64"), False) as (a, save, _, reopen):
        row = a["preview_transactions"][1]
        edit = dict(row_id=row["transaction_id"], description=row["description"], date="2025-07-23",
                    credit=44.02, document_number="06317")
        save([edit])
        state = reopen()
        assert not state["document_parts"][0].get("closing_interval_check")
        assert not state.get("statement_balance_check")
        assert not state["pdf_processing_metrics"].get("printed_interval_discrepancies")
        assert state["pdf_processing_metrics"]["export_recommendation"] == "review_recommended"
        save([{**edit, "date": row["date"]}])
        assert reopen()["document_parts"] == a["document_parts"]
