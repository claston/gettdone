"""Real browser/API/SQL journey against the isolated writable work fixture."""
import json
from uuid import uuid4
from pathlib import Path

import psycopg
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:3196"


def main():
    manifest = json.loads((ROOT / "tmp/pro-work-preview/runtime/manifest.json").read_text(encoding="utf-8"))
    output = ROOT / "tmp/pro-work-preview/evidence"
    output.mkdir(parents=True, exist_ok=True)
    schema = manifest["schema"]
    assert schema.startswith("ofx69_test_") and len(schema) == 43

    def financial_state():
        with psycopg.connect("postgresql://ofxv2@127.0.0.1:55439/ofx69_test") as conn:
            return conn.execute(f'''SELECT m.id,m.version,m.amount,m.description FROM "{schema}".bank_movements m
                JOIN "{schema}".canonical_analysis_lifecycle l ON l.analysis_id=m.analysis_id
                WHERE l.state IN ('accepted','legacy_accepted') AND NOT m.is_deleted ORDER BY m.id''').fetchall()

    with sync_playwright() as playwright:
        expect.set_options(timeout=90000)
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_navigation_timeout(120000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(BASE + "/dashboard")
        page.get_by_label("E-mail", exact=True).fill(manifest["email"])
        page.get_by_label("Senha", exact=True).fill(manifest["password"])
        page.get_by_role("button", name="Entrar", exact=True).click()
        expect(page.get_by_role("heading", name="Clientes", exact=True)).to_be_visible()
        if page.get_by_role("button", name="Recusar opcionais", exact=True).is_visible():
            page.get_by_role("button", name="Recusar opcionais", exact=True).click()
        page.goto(BASE + "/work?order=filename")
        expect(page.locator("tbody tr").nth(19)).to_be_visible()
        page.screenshot(path=str(output / "work-queue.png"))
        candidates = [d for d in manifest["assessment_documents"] if d["document_type"] == "bank_statement" and not d["existing_financial"] and not d.get("unidentified")][:2]
        for item in candidates:
            page.get_by_label("Selecionar " + item["filename"], exact=True).check()
        before_state = financial_state()
        before = len(before_state)
        page.get_by_role("button", name="Revisar seleção", exact=True).click()
        expect(page.get_by_role("table", name="Lançamentos extraídos")).to_be_visible()
        expect(page.locator(".react-pdf__Page canvas").first).to_be_visible()
        page.screenshot(path=str(output / "work-review.png"))
        corrected_description = "Descrição corrigida na preparação " + uuid4().hex[:6]
        with page.expect_response(lambda response: "/convert-edits/" in response.url and response.request.method == "POST") as saved:
            page.locator('input[aria-label^="Descrição de "]').first.fill(corrected_description)
            page.locator('input[aria-label^="Descrição de "]').first.press("Tab")
        assert saved.value.ok, saved.value.text()
        with page.expect_response(lambda response: "/convert-edits/" in response.url and response.request.method == "POST") as amount_saved:
            page.locator('input[aria-label^="Crédito de "]').first.fill("100,00")
            page.locator('input[aria-label^="Crédito de "]').first.press("Tab")
        assert amount_saved.value.ok, amount_saved.value.text()
        expect(page.get_by_text("Salvo", exact=True)).to_be_visible()
        assert financial_state() == before_state
        with page.expect_response(lambda response: response.url.endswith("/review") and response.request.method == "POST") as confirmed:
            page.get_by_role("button", name="Confirmar e próximo", exact=True).click()
        assert confirmed.value.ok, confirmed.value.text()
        expect(page.get_by_text("Documento 2 de 2", exact=True)).to_be_visible()
        page.get_by_role("button", name="Deixar para depois", exact=True).click()
        page.reload()
        expect(page.get_by_text("Documento 2 de 2", exact=True)).to_be_visible()
        page.get_by_role("button", name="Voltar à fila", exact=True).click()
        page.wait_for_url("**/work?order=filename")
        page.screenshot(path=str(output / "work-return.png"))
        try:
            expect(page.get_by_role("combobox", name="Ordem", exact=True)).to_have_value("filename")
        except AssertionError:
            print("ERRORS", errors, flush=True)
            (output / "return-error.html").write_text(page.content(), encoding="utf-8")
            raise
        page.get_by_role("button", name="Retomar sequência", exact=True).click()
        expect(page.get_by_text("Documento 2 de 2", exact=True)).to_be_visible()
        page.get_by_role("button", name="Resultados e downloads", exact=True).click()
        expect(page.get_by_role("heading", name="Resultados da revisão")).to_be_visible()
        results = page.get_by_role("region", name="Resultados da revisão")
        with page.expect_download() as download:
            results.get_by_role("link", name="Baixar OFX", exact=True).first.click()
        assert b"<OFX>" in Path(download.value.path()).read_bytes()
        assert financial_state() == before_state
        results.locator('input[type="checkbox"]').first.check()
        results.locator('input[type="checkbox"]').nth(1).check()
        results.get_by_role("button", name="Preparar incorporação financeira", exact=True).click()
        expect(results.get_by_text("Confirme a revisão desta versão antes de incorporar.", exact=True)).to_be_visible()
        expect(page.get_by_role("button", name="Confirmar incorporação desta versão", exact=True)).to_be_disabled()
        assert financial_state() == before_state
        page.screenshot(path=str(output / "incorporation-blocked.png"))
        results.locator('input[type="checkbox"]').nth(1).uncheck()
        results.get_by_role("button", name="Preparar incorporação financeira", exact=True).click()
        expect(page.get_by_role("button", name="Confirmar incorporação desta versão", exact=True)).to_be_enabled()
        expect(results.get_by_text("A cobertura do período não está confirmada.", exact=False)).to_be_visible()
        page.screenshot(path=str(output / "incorporation-preview.png"))
        page.get_by_role("button", name="Confirmar incorporação desta versão", exact=True).click()
        expect(page.get_by_role("heading", name="Incorporação confirmada", exact=True)).to_be_visible()
        assert len(financial_state()) == before + 1
        page.screenshot(path=str(output / "incorporation-receipt.png"))
        results.get_by_role("link", name="Consultar Financeiro", exact=False).click()
        expect(page.get_by_role("heading", name="Movimentações", exact=True)).to_be_visible()
        # Use the fixture month explicitly so the capture cannot race the
        # automatic latest-month URL normalization and its loading state.
        page.goto(page.url.split("?")[0] + "?month=2026-11")
        origin = page.get_by_role("button", name="Ver origem de " + corrected_description, exact=True)
        expect(origin).to_be_visible()
        page.screenshot(path=str(output / "incorporated-financial.png"))
        origin.click()
        source = page.get_by_role("dialog", name="Documento original", exact=True)
        expect(source.locator(".react-pdf__Page canvas").first).to_be_visible()
        page.screenshot(path=str(output / "incorporated-source.png"))
        page.get_by_role("button", name="Voltar às movimentações", exact=True).click()
        page.goto(BASE + "/work")
        page.set_viewport_size({"width": 390, "height": 844})
        expect(page.locator("tbody tr").nth(19)).to_be_visible()
        page.screenshot(path=str(output / "work-mobile.png"))
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.goto(BASE + "/work?order=filename")
        expect(page.locator("tbody tr").nth(19)).to_be_visible()
        all_loaded = page.get_by_label("Selecionar documentos carregados", exact=True)
        all_loaded.check()
        all_loaded.uncheck()
        support = [d for d in manifest["assessment_documents"] if d["document_type"] == "support_document"][:2]
        assert len(support) == 2
        for item in support:
            page.get_by_label("Selecionar " + item["filename"], exact=True).check()
        support_before = financial_state()
        page.get_by_role("button", name="Revisar seleção", exact=True).click()
        expect(page.locator(".react-pdf__Page canvas").first).to_be_visible()
        expect(page.get_by_role("table", name="Lançamentos extraídos")).to_have_count(0)
        page.screenshot(path=str(output / "support-review.png"))
        with page.expect_response(lambda response: response.url.endswith("/verification") and response.request.method == "POST") as verified:
            page.get_by_role("button", name="Confirmar e próximo", exact=True).click()
        assert verified.value.ok, verified.value.text()
        expect(page.get_by_text("Documento 2 de 2", exact=True)).to_be_visible()
        page.reload()
        expect(page.get_by_text("Documento 2 de 2", exact=True)).to_be_visible()
        page.get_by_role("button", name="Anterior", exact=True).click()
        expect(page.get_by_text("Documento 1 de 2", exact=True)).to_be_visible()
        expect(page.get_by_role("button", name="Confirmar e próximo", exact=True)).to_be_disabled()
        assert financial_state() == support_before
        assert not errors, errors
        browser.close()
    result = {"status": "passed", "financial_before": before, "financial_after": before + 1, "browser_errors": errors,
              "mocked_requests": 0, "selected_documents": 4, "support_documents_reviewed": 1, "fixture_documents": 20,
              "accepted_movement_visible": True, "original_opened_from_financial": True,
              "unreviewed_result_blocks_confirmation": True, "unconfirmed_coverage_warning_visible": True}
    (output / "results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
