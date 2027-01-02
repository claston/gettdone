"""Offline browser check of Free review guidance and document warnings."""

import json
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright
from smoke_conversion_recovery import main as check_conversion_recovery
from smoke_conversion_transitions import main as check_conversion_transitions
from smoke_passive_download import check_passive_download
from smoke_playwright_navigation import pick_free_port, wait_for_http_ready

ROOT = Path(__file__).resolve().parents[1]
GUIDANCE = "Compare os dados com o PDF antes de baixar."


def converted_review_cases():
    """Use real PDF parsing results for the two review regressions."""
    sys.path.insert(0, str(ROOT / "backend"))
    from app.application.default_conversion_pipeline import build_default_conversion_pipeline
    from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf

    os.environ.update(TEXTRACT_ENABLED="false", PDF_OCR_ENABLED="false")
    empty_page = (
        "Banco Teste - Extrato bancário", "Agência: 0001 Conta: 12345-6",
        "Período: 01/09/2026 a 30/09/2026", "Saldo anterior: R$ 150,00",
        "Nenhum lançamento no período.", "Saldo final: R$ 150,00",
    )
    compound_pages = (
        ("EXTRATO DE CONTA CORRENTE", "01/06/2026 PIX RECEBIDO 350,00", "02/06/2026 PIX ENVIADO -20,00",
         "03/06/2026 PIX RECEBIDO 100,00", "04/06/2026 PIX ENVIADO -10,00", "SALDO FINAL 420,00"),
        ("COMPROVANTE DE TRANSFERÊNCIA PIX", "VALOR 350,00", "AUTENTICAÇÃO ABC", "DATA DA TRANSAÇÃO 01/06/2026"),
    )
    pipeline = build_default_conversion_pipeline()
    empty = asdict(pipeline.run(filename="empty.pdf", raw_bytes=generate_native_text_pdf((empty_page, empty_page)),
                               analysis_id="an_review_empty").analysis_data)
    compound = asdict(pipeline.run(filename="compound.pdf", raw_bytes=generate_native_text_pdf(compound_pages),
                                  analysis_id="an_review_compound").analysis_data)
    assert empty["transactions_total"] == 0 and empty["pdf_processing_metrics"]["statement_no_activity"] == 1
    assert empty["pdf_processing_metrics"]["page_count"] == 2
    assert empty["layout_inference_name"] == "generic_statement_ptbr"
    assert compound["transactions_total"] == 4
    assert compound["pdf_processing_metrics"]["export_recommendation"] == "review_recommended"
    assert any(part["document_type"] == "bank_receipt" and not part["requires_review"]
               for part in compound["document_parts"])
    return empty, compound


def check_selection_and_risks(page, analysis, runtime):
    picker = page.get_by_role("button", name="Escolher PDF", exact=True)
    expect(picker).to_be_visible()
    expect(picker).to_have_accessible_description("Arraste o arquivo aqui PDF com texto: até 10 MB.")
    pdf = {"name": "x" * 117 + ".pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4\n%%EOF"}
    with page.expect_file_chooser() as chooser:
        picker.press("Space")
    chooser.value.set_files(pdf)
    expect(page.locator("#convert-btn")).to_be_focused()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#clear-file-btn").press("Enter")
    expect(picker).to_be_focused()
    runtime.update(direct_batch_enabled=True, batch_max_files=4)
    page.reload()
    expect(page.get_by_role("button", name="Escolher PDFs", exact=True)).to_be_visible()
    expect(page.locator("#drop-hint")).to_have_text("Arraste até 4 PDFs aqui")
    assert page.locator("#file-input").evaluate("input => input.multiple")
    page.locator("#dropzone").evaluate("""zone => {
        const transfer = new DataTransfer();
        for (let i = 0; i < 5; i++) transfer.items.add(new File(['pdf'], i + '.pdf', {type: 'application/pdf'}));
        zone.dispatchEvent(new DragEvent('drop', {dataTransfer: transfer}));
    }""")
    expect(page.locator("#convert-btn")).to_be_disabled()
    expect(page.locator("#status-msg")).to_contain_text("4")
    batch = [{**pdf, "name": f"{i}.pdf"} for i in range(5)]
    page.locator("#file-input").set_input_files(batch)
    expect(page.locator("#convert-btn")).to_be_disabled()
    page.locator("#file-input").set_input_files(batch[:4])
    expect(page.locator("#dropzone-file-meta")).to_contain_text("4 PDFs")
    runtime.update(direct_batch_enabled=False, batch_max_files=1)
    page.reload()
    expect(picker).to_be_visible()

    def convert():
        page.locator("#file-input").set_input_files(pdf)
        page.locator("#convert-btn").click()
        expect(page.locator("#review-title")).to_be_focused()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    metrics = analysis["pdf_processing_metrics"]
    analysis["closing_balance"] = None
    for count in (0, 1, 2):
        metrics["ocr_unresolved_rows"] = count
        convert()
        if not count:
            expect(page.locator("#download-risk")).to_be_hidden()
            page.locator("#jump-download").click()
            expect(page.locator("#download-title")).to_be_focused()
            continue
        expect(page.locator("#jump-download")).to_be_hidden()
        expect(page.locator("#kpis")).to_contain_text("Uma linha ficou de fora" if count == 1 else "2 linhas ficaram de fora")
        expect(page.locator("#kpis")).not_to_contain_text("valor é incerto")
        expect(page.locator("#download-risk")).to_contain_text("totais podem estar incompletos")
        expect(page.locator("#ofx-balance-notice")).to_contain_text("duplicidades")
    metrics.update(partial_statement=1, document_period_unavailable=1)
    convert()
    expect(page.locator("#kpis")).to_contain_text("O período completo não foi confirmado")
    expect(page.locator("#kpis")).to_contain_text("2 linhas ficaram de fora")
    expect(page.locator("#kpis")).to_contain_text("extrato consolidado")
    metrics.pop("partial_statement")
    metrics.pop("document_period_unavailable")
    analysis["review_guidance"] = {"category": "financial_discrepancy", "title": "O saldo final não confere",
                                   "message": "Saldo impresso R$ 867,00. Calculado R$ 857,00. Diferença de R$ 10,00. "
                                              "Ficou de fora 1 lançamento futuro. Confira também a agência antes de importar o OFX."}
    convert()
    expect(page.locator("#jump-download")).to_be_hidden()
    expect(page.locator("#download-risk")).to_contain_text("O saldo final não confere")
    expect(page.locator("#download-risk")).to_contain_text("Ficou de fora 1 lançamento futuro.")
    expect(page.locator("#download-risk")).to_contain_text("Confira também a agência antes de importar o OFX.")
    expect(page.locator("#download-risk")).to_contain_text("totais podem estar incompletos")
    expect(page.locator("#kpis")).to_contain_text(analysis["review_guidance"]["message"])
    metrics.clear()
    metrics.update(printed_interval_discrepancies=1, canonical_warning_types_list=["financial_validation_failed"])
    analysis["review_guidance"] = {"category": "financial_discrepancy", "title": "Confira os saldos do extrato",
                                   "message": "A variação dos saldos difere dos lançamentos impressos. Confira o PDF."}
    convert()
    expect(page.locator(".review-warning-list li")).to_have_text([analysis["review_guidance"]["message"]])
    expect(page.locator("#download-risk")).to_contain_text(analysis["review_guidance"]["title"])
    expect(page.locator("#download-risk")).to_contain_text("divergência")
    expect(page.locator("#ofx-balance-notice")).to_contain_text("duplicidades")
    analysis.pop("review_guidance")
    convert()
    expect(page.locator(".review-warning-list")).to_contain_text("não foi possível confirmar todos os saldos")
    metrics.clear()
    analysis["review_guidance"] = {"category": "information", "title": "Confira o documento",
                                   "message": "Compare os lançamentos com o PDF."}
    rows = analysis["preview_transactions"]
    rows.append({**rows[0], "description": "Segundo lançamento"})
    convert()
    expect(page.locator(".row-warning-badge")).to_have_count(0)
    rows[1]["warning_types"] = ["ocr_amount_confidence_unconfirmed"]
    convert()
    page.locator("#jump-warning").click()
    expect(page.locator("#review-rows tr").nth(1)).to_be_focused()
    expect(page.locator(".row-warning-badge")).to_have_count(1)
    expect(page.locator("#review-rows tr").nth(1)).to_contain_text("Confira o valor")
    expect(page.locator("#jump-download")).to_be_hidden()
    rows[0]["warning_types"] = ["ocr_description_confidence_unconfirmed"]
    previous_guidance = analysis["review_guidance"]
    rows[1]["warning_types"] = []
    analysis["review_guidance"] = {
        "category": "validation_incomplete", "title": "Confira os textos marcados",
        "message": "A leitura de alguns históricos ou números de documento ficou incerta. "
                   "Compare os campos marcados com o extrato antes de exportar.",
    }
    convert()
    expect(page.locator("#kpis")).to_contain_text("Confira o histórico marcado")
    expect(page.locator("#kpis")).not_to_contain_text("números de documento")
    analysis["review_guidance"] = previous_guidance
    rows[1]["warning_types"] = ["ocr_amount_confidence_unconfirmed"]
    rows[1]["warning_types"] += ["balance_consistency_failed"]
    rows[1]["balance_check"] = {"expected_balance": 9800, "reported_balance": 9799.99, "difference": -0.01}
    convert()
    page.locator("#jump-warning").press("Enter")
    flagged = page.locator("tr[data-discrepancy]")
    expect(flagged).to_be_focused()
    expect(flagged).to_have_attribute("data-review-tone", "discrepancy")
    expect(page.locator("#review-hint")).to_contain_text("2 lançamentos na prévia")
    expect(page.locator("#review-hint")).to_contain_text("2 sinalizados")
    summary = flagged.locator(".row-warning-detail summary")
    expect(summary).to_contain_text("Valor a conferir")
    expect(summary).to_contain_text("Diferença de -0,01")
    marker = flagged.locator('[data-label="Saldo"] button')
    expect(marker).to_have_accessible_name("Saldo não confere")
    assert marker.bounding_box()["height"] <= 44
    assert marker.evaluate("e => e.scrollWidth <= e.clientWidth && e.scrollHeight <= e.clientHeight")
    if page.viewport_size["width"] >= 1366:
        assert flagged.bounding_box()["height"] <= 115
    marker.press("Enter")
    expect(flagged.locator(".row-warning-detail")).to_contain_text("Não ajuste")
    expect(flagged.locator(".row-warning-detail[open]")).to_be_visible()
    page.keyboard.press("Escape")
    expect(summary).to_be_focused()
    flagged.get_by_role("button", name="Sinalização anterior").click()
    expect(page.locator("#review-rows tr").first).to_be_focused()
    page.locator("#review-rows tr").first.get_by_role("button", name="Próxima sinalização").press("Enter")
    expect(flagged).to_be_focused()
    first = page.locator("#review-rows tr").first
    expect(first).to_have_attribute("data-review-tone", "suggestion")
    expect(first.locator(".row-warning-badge")).to_have_count(0)
    expect(first.locator(".row-warning-detail summary")).to_contain_text("Histórico a conferir")
    expect(first.locator(".signal-navigation")).to_be_hidden()
    expect(flagged.locator(".signal-navigation")).to_be_visible()
    assert marker.evaluate(r"""el => {
        const [red, green, blue] = getComputedStyle(el).color.match(/\d+/g).map(Number);
        return red > green && green > blue * 2;
    }""")
    rows[0]["warning_types"] = []
    del rows[1]["balance_check"]
    analysis.pop("review_guidance")
    rows[1]["warning_types"] = ["ocr_description_confidence_unconfirmed"]
    convert()
    expect(page.locator("#review-hint")).to_contain_text("1 histórico a conferir")
    expect(page.locator(".review-warning-card[data-review-tone='suggestion']")).to_have_count(1)
    expect(page.locator("#download-risk")).to_contain_text("Mantenha os dados")
    rows[1]["warning_types"] = ["date_year_from_statement_period"]
    convert()
    expect(page.locator(".row-has-warning")).to_have_attribute("data-supported", "true")
    expect(page.locator(".review-warning-card[data-review-category]")).to_have_attribute("data-review-category", "inference")
    rows[1]["warning_types"].append("ocr_amount_confidence_unconfirmed")
    convert()
    expect(page.locator(".row-has-warning")).to_have_attribute("data-supported", "false")
    expect(page.locator(".review-warning-card[data-review-category]")).to_have_attribute("data-review-category", "validation_incomplete")
    rows[1]["warning_types"] = []
    metrics["canonical_warning_types_list"] = ["unrecognized_review_reason"]
    convert()
    expect(page.locator("#jump-download")).to_be_hidden()
    expect(page.locator("#kpis")).not_to_contain_text("unrecognized_review_reason")
    metrics.clear()
    accounts = [{"block_id": f"b{i}", "account_number": f"00{i}"} for i in (1, 2)]
    analysis["document_parts"] = [{"statement_account": account} for account in accounts]
    for row, account in zip(rows, accounts, strict=True):
        row["statement_account"] = account
    convert()
    expect(page.locator("#jump-download")).to_be_hidden()
    for i, account in enumerate(accounts):
        expect(page.locator("#review-rows tr").nth(i)).to_contain_text("Conta " + account["account_number"])
    del analysis["document_parts"]
    analysis["financial_document"] = {
        "document_type": "fiscal_summary", "events": [], "observations": [], "validations": [],
        "notice": "Emissão fiscal não comprova recebimento.",
        "export": {"available_formats": ["csv", "xlsx"], "requires_destination_account": False},
    }
    analysis["preview_transactions"] = []
    convert()
    expect(page.get_by_role("button", name="Baixar OFX", exact=True)).to_be_disabled()
    expect(page.locator("#download-excel-btn")).to_be_enabled()
    expect(page.locator("#ofx-reimport-notice")).to_be_hidden()
    expect(page.locator("#jump-download")).to_be_hidden()
    del analysis["financial_document"]
    runtime["quota_error"] = True
    page.locator("#file-input").set_input_files(pdf)
    page.locator("#convert-btn").click()
    signup = page.locator("#quota-lock-signup-link")
    exit_link = page.locator(".quota-exit")
    expect(signup).to_be_focused()
    page.keyboard.press("Shift+Tab")
    expect(exit_link).to_be_focused()
    page.keyboard.press("Tab")
    expect(signup).to_be_focused()
    page.keyboard.press("Escape")
    expect(exit_link).to_be_focused()
    expect(exit_link).to_have_attribute("href", "./index.html")
    expect(page.locator("#convert-btn")).to_be_disabled()


def main():
    check_conversion_transitions()
    check_conversion_recovery()
    empty, compound = converted_review_cases()
    from app.application.pdf_review_guidance import build_pdf_review_guidance

    base = f"http://127.0.0.1:{pick_free_port()}"
    port = urlparse(base).port
    server = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"],
                              cwd=ROOT / "frontend", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_for_http_ready(base)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            check_passive_download(browser, base, ROOT)
            for width in (320, 390, 1366):
                for filename in ("ofx-convert.html", "converter-pdf-para-ofx.html", "converter-pdf-para-excel.html"):
                    context = browser.new_context(viewport={"width": width, "height": 900})
                    page = context.new_page()
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    analysis = {
                        "analysis_id": "an_review_smoke", "file_type": "pdf", "transactions_total": 1,
                        "total_inflows": 10, "total_outflows": 0, "net_total": 10,
                        "opening_balance": 0, "closing_balance": 10,
                        "bank_branch": "00015-X", "account_number": "00aB-8",
                        "preview_transactions": [{"date": "2026-10-01", "description": "Crédito sintético",
                                                  "amount": 10, "type": "inflow", "warning_types": []}],
                        "pdf_processing_metrics": {"export_recommendation": "safe_to_export"},
                    }

                    runtime = {"direct_batch_enabled": False, "batch_max_files": 1}

                    def route(request):
                        path = urlparse(request.request.url).path
                        if request.request.resource_type not in {"fetch", "xhr"} and request.request.url.startswith(base):
                            request.continue_()
                            return
                        headers = {"access-control-allow-origin": base, "access-control-allow-credentials": "true",
                                   "access-control-allow-headers": "content-type,x-csrf-token,x-ofx-pro-client,x-converter-version,x-request-id,x-conversion-owner",
                                   "access-control-allow-methods": "GET,HEAD,POST,OPTIONS"}
                        if path == "/auth/session/conversion":
                            return request.fulfill(headers=headers, json={"identity_type": "anonymous", "binding": "a" * 32})
                        if request.request.method == "HEAD" and "/convert-report/" in path:
                            return request.fulfill(status=204, headers=headers)
                        status = 401 if path.endswith(("/auth/me", "/auth/session/refresh")) else 200
                        body = {"quota_limit": 100, "quota_remaining": 99, **runtime}
                        if path.endswith("/banks"):
                            body = {"items": []}
                        if path.endswith("/api/conversions/upload"):
                            body = {**body, "analysis": analysis, "processing_id": analysis["analysis_id"]}
                            if runtime.get("quota_error"):
                                status = 429
                                body = {"detail": {"code": "weekly_quota_exceeded", "identity_type": "anonymous"}}
                        if "/convert-edits/" in path:
                            patch = request.request.post_data_json["edits"][0]
                            analysis["preview_transactions"][0]["document_number"] = patch["document_number"]
                            body = analysis
                        request.fulfill(status=status, headers=headers, content_type="application/json", body=json.dumps(body))

                    page.route("**/*", route)
                    page.goto(base + "/" + filename, wait_until="domcontentloaded")
                    page.locator("#file-input").set_input_files({
                        "name": "synthetic.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4\n%%EOF"})
                    page.locator("#convert-btn").click()
                    expect(page.locator("#review-section")).to_be_visible()
                    if "excel" not in filename:
                        expect(page.locator("#bank-branch-input")).to_have_value("00015-X")
                        expect(page.locator("#account-number-input")).to_have_value("00aB-8")
                    expect(page.locator("#review-section").get_by_text(GUIDANCE, exact=True)).to_be_visible()
                    expect(page.locator(".review-warning-title")).to_have_count(0)
                    expect(page.locator("#review-section th")).to_have_text([
                        "Data", "Histórico", "Documento", "Crédito", "Débito", "Saldo", "Ações"])
                    page.get_by_role("button", name="Editar linha", exact=True).click()
                    page.get_by_role("textbox", name="Documento", exact=True).fill("000ABC-01/2")
                    expect(page.get_by_role("textbox", name="Documento", exact=True)).to_have_value("000ABC-01/2")
                    with page.expect_response(lambda response: response.request.method == "POST"
                                              and "/convert-edits/" in urlparse(response.url).path) as saved:
                        page.get_by_role("button", name="Salvar edição", exact=True).click()
                    assert saved.value.status == 200
                    expect(page.get_by_role("dialog", name="Editar lançamento")).not_to_be_visible()
                    expect(page.locator("#review-rows tr").first.locator("td").nth(2)).to_have_text("000ABC-01/2")
                    page.reload(wait_until="domcontentloaded")
                    expect(page.locator("#review-rows tr").first.locator("td").nth(2)).to_have_text("000ABC-01/2")
                    if "excel" not in filename:
                        expect(page.locator("#bank-branch-input")).to_have_value("00015-X")
                        expect(page.locator("#account-number-input")).to_have_value("00aB-8")
                    page.get_by_role("button", name="Editar linha", exact=True).click()
                    page.get_by_role("textbox", name="Documento", exact=True).fill("")
                    page.get_by_role("button", name="Salvar edição", exact=True).click()
                    expect(page.locator("#review-rows tr").first.locator("td").nth(2)).to_have_text("—")
                    analysis["pdf_processing_metrics"] = {
                        "export_recommendation": "review_recommended",
                        "canonical_warning_types_list": ["ocr_control_confidence_unconfirmed", "ocr_structure_review_required"],
                    }
                    page.locator("#file-input").set_input_files({
                        "name": "synthetic-review.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4\n%%EOF"})
                    page.locator("#convert-btn").click()
                    expect(page.locator(".review-warning-list li")).to_have_count(2)
                    # Exercise restored results through the real initialization path too.
                    page.reload(wait_until="domcontentloaded")
                    expect(page.locator("#review-section").get_by_text(GUIDANCE, exact=True)).to_be_hidden()
                    expect(page.locator(".review-warning-title")).to_have_text("Atenção na revisão")
                    expect(page.locator(".review-warning-list li")).to_have_count(2)
                    expect(page.locator(".review-warning-list")).to_contain_text("Confira os saldos no PDF")
                    expect(page.locator(".review-warning-list")).to_contain_text("A organização de algumas linhas")
                    for case, pdf_name in ((empty, "empty.pdf"), (compound, "compound.pdf")):
                        analysis = case
                        page.locator("#file-input").set_input_files({
                            "name": pdf_name, "mimeType": "application/pdf", "buffer": b"%PDF-1.4\n%%EOF"})
                        page.locator("#convert-btn").click()
                        expected_title = "Extrato sem movimentação no período." if case is empty else "Atenção na revisão"
                        expect(page.locator(".review-warning-title")).to_have_text(expected_title)
                        for restored in (False, True):
                            if restored:
                                page.reload(wait_until="domcontentloaded")
                            expect(page.locator(".review-warning-title")).to_have_text(expected_title)
                            expect(page.locator("#review-section").get_by_text(GUIDANCE, exact=True)).to_be_hidden()
                            expect(page.locator("#kpis")).not_to_contain_text("Leitura parcial detectada")
                            if case is compound:
                                expect(page.locator(".review-warning-list")).to_contain_text("Página 2: comprovantes")
                                expect(page.locator("#download-risk")).to_be_hidden()
                                expect(page.locator(".review-warning-list")).to_contain_text("recomendação de revisão manual")
                    analysis = {
                        **compound, "analysis_id": "an_itau_terminal", "opening_balance": None, "closing_balance": None,
                        "layout_inference_name": "itau_empresas_extrato_completo_tabela_v1",
                        "document_parts": [{"terminal_comparison": "different"}],
                        "pdf_processing_metrics": {"balance_bounds_unavailable": 1, "partial_statement": 1},
                    }
                    analysis["review_guidance"] = build_pdf_review_guidance(analysis)
                    page.locator("#file-input").set_input_files({
                        "name": "terminal.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4\n%%EOF"})
                    page.locator("#convert-btn").click()
                    for restored in (False, True):
                        if restored:
                            page.reload(wait_until="domcontentloaded")
                        expect(page.locator(".review-warning-title")).to_have_text("Confira o saldo final")
                        notice = page.locator("#download-section #ofx-balance-notice")
                        expect(notice).to_be_visible()
                        expect(notice).to_contain_text("sistemas contábeis")
                        expect(notice).to_contain_text("Excel ou CSV")
                        ofx = page.get_by_role("button", name="Baixar OFX", exact=True)
                        expect(ofx).to_have_attribute("aria-describedby", "download-risk-text ofx-balance-notice")
                        expect(ofx).to_have_accessible_description(
                            page.locator("#download-risk-text").inner_text() + " " +
                            " ".join(notice.inner_text().split()))
                        expect(ofx).to_be_enabled()
                        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                        # Sample both rectangles in the same frame while the page scrolls to the result.
                        assert ofx.evaluate("""button => {
                            const notice = document.getElementById("ofx-balance-notice");
                            return notice.getBoundingClientRect().bottom <= button.getBoundingClientRect().top;
                        }""")
                    for category, metrics in (
                        ("validation_incomplete", {"balance_consistency_checked": 1}),
                        ("information", {"financial_controls_validated": 1, "balance_validation_status": "validated",
                         "printed_balance_checks": 3, "statement_row_coverage_rate": 1,
                         "canonical_warning_types_list": ["shared_operation_reference", "manual_review_recommended"]}),
                        ("financial_discrepancy", {"balance_consistency_failed": 1}),
                        ("information", {"confidence_band": "medium", "export_recommendation_reason": "medium_confidence_band",
                         "selected_parser": "tabular"}),
                    ):
                        analysis = {"analysis_id": "an_guidance_smoke", "file_type": "pdf", "transactions_total": 1,
                                    "total_inflows": 10, "total_outflows": 0, "net_total": 10, "closing_balance": 10,
                                    "preview_transactions": [{"date": "2026-10-01", "description": "Crédito fictício",
                                                              "amount": 10, "warning_types": []}],
                                    "pdf_processing_metrics": {"export_recommendation": "review_recommended", **metrics}}
                        if metrics.get('confidence_band') == 'medium':
                            analysis.update(layout_inference_name='caixa_extrato_por_periodo_web_v1', layout_inference_confidence=.99)
                        analysis["review_guidance"] = build_pdf_review_guidance(analysis)
                        page.locator("#file-input").set_input_files({
                            "name": category + ".pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4\n%%EOF"})
                        page.locator("#convert-btn").click()
                        for restored in (False, True):
                            if restored:
                                page.reload(wait_until="domcontentloaded")
                            expect(page.locator(".review-warning-title")).to_have_text(analysis["review_guidance"]["title"])
                            card = page.locator(".review-warning-card[data-review-category]")
                            expect(card).to_have_attribute("data-review-category", category)
                            expect(page.locator("#ofx-balance-notice")).to_be_hidden()
                            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Horizontal overflow"
                    if width in (320, 1366) and filename == "converter-pdf-para-ofx.html":
                        page.locator("#clear-file-btn").click()
                        analysis.pop("review_guidance")
                        analysis["pdf_processing_metrics"] = {}
                        check_selection_and_risks(page, analysis, runtime)
                    assert not errors, errors
                    context.close()
            browser.close()
        print("Free review browser smoke passed: three pages, mobile/desktop, conversion/restoration and three review categories.")
    finally:
        server.terminate()
        try:
            server.wait(timeout=3)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=3)


if __name__ == "__main__":
    main()
