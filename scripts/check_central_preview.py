"""Exercise the local Central through the browser, real HTTP and PostgreSQL.

Run after run_central_preview.py and the frontend on port 3197. Creates only
synthetic companies/files in that disposable runtime. Never targets production.
"""
import json
import re
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))


def main():
    from playwright.sync_api import expect, sync_playwright

    from tests.test_multi_period_statements import bb_month, pdf

    root = ROOT / "tmp/central-preview"
    manifest = json.loads((root / "runtime/manifest.json").read_text(encoding="utf-8"))
    assert manifest["frontend"] == "http://127.0.0.1:3197"
    assert manifest["schema"].startswith("ofx69_test_")
    tag = uuid4().hex[:8]
    evidence = root / ("evidence-" + tag)
    evidence.mkdir()
    csv = b"date,description,amount\n2026-10-02,Recebimento central,125.50\n2026-10-03,Pagamento central,-25.25\n"
    files = [
        {"name": "outubro.csv", "mimeType": "text/csv", "buffer": csv},
        {"name": "novembro.csv", "mimeType": "text/csv", "buffer": b"date,description,amount\n2026-11-02,Segundo periodo central,200.00\n"},
        {"name": "janeiro-fevereiro.pdf", "mimeType": "application/pdf",
         "buffer": pdf(bb_month(1, year=2026) + bb_month(2, year=2026, opening=1030))},
    ]
    for file in files:
        (evidence / file["name"]).write_bytes(file["buffer"])
    errors, responses = [], []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1050})
        page.set_default_timeout(60000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("response", lambda response: responses.append({
            "method": response.request.method, "url": response.url, "status": response.status})
                if "/api/pro/" in response.url else None)
        try:
            page.goto(manifest["frontend"] + "/central")
            page.get_by_label("E-mail", exact=True).fill(manifest["email"])
            page.get_by_label("Senha", exact=True).fill(manifest["password"])
            page.get_by_role("button", name="Entrar", exact=True).click()
            page.get_by_role("heading", name="Suas empresas").wait_for()
            reject = page.get_by_role("button", name="Recusar opcionais", exact=True)
            if reject.is_visible():
                reject.click()
            page.get_by_text("Adicionar empresa", exact=True).first.click()
            company_name = "Avaliação Central " + tag
            page.get_by_label("Nome da empresa", exact=True).fill(company_name)
            page.get_by_role("button", name="Adicionar empresa", exact=True).click()
            link = page.get_by_role("link", name=re.compile(company_name))
            link.wait_for()
            company_path = link.get_attribute("href")
            client = company_path.split("/")[-1]
            link.click()
            page.get_by_role("link", name="Importar extratos", exact=True).first.click()
            page.get_by_label("Arquivos de extrato").set_input_files(files)
            page.get_by_role("button", name="Enviar extratos", exact=True).click()
            page.wait_for_url("**/*batch=*", timeout=180000)
            review_url = page.url
            page.get_by_label("Extratos enviados").wait_for()
            page.get_by_label("Extratos enviados").get_by_text("Processando…", exact=True).first.wait_for(state="hidden", timeout=180000)
            page.get_by_text("Cadastrar conta desta empresa", exact=True).click()
            for name, value in [("Nome da conta", "Conta sintética"), ("Código do banco", "001"),
                                ("Agência", "1234-5"), ("Número da conta", "12345-6")]:
                page.get_by_label(name, exact=True).fill(value)
            page.get_by_role("button", name="Cadastrar conta", exact=True).click()
            page.get_by_role("option", name=re.compile("Conta sintética")).first.wait_for(state="attached")
            for index, file in enumerate(files):
                page.get_by_label("Extratos enviados").get_by_role("button", name=re.compile(re.escape(file["name"]))).click()
                page.get_by_role("heading", name=file["name"], exact=True).wait_for()
                destination = page.locator("details").filter(has=page.locator("summary", has_text="Identificação do destino")).first
                if destination.get_attribute("open") is None:
                    destination.locator("summary").first.click()
                selects = page.get_by_role("combobox", name=re.compile("Destino:"))
                expect(selects.first).to_be_visible()
                for select in selects.all():
                    option = select.get_by_role("option", name=re.compile("Conta sintética")).first
                    option.wait_for(state="attached")
                    select.select_option(option.get_attribute("value"))
                with page.expect_response(lambda r: r.url.endswith("/destination") and r.request.method == "POST") as response:
                    page.get_by_role("button", name="Salvar identificação", exact=True).click()
                assert response.value.status == 200, response.value.text()
                if index == 0:
                    cell = page.get_by_label(re.compile("Descrição de Recebimento central", re.I))
                    cell.fill("Recebimento central corrigido")
                    page.get_by_label("Descrição de Recebimento central corrigido", exact=True).blur()
                    page.get_by_label("Crédito de Recebimento central corrigido", exact=True).fill("130,75")
                    page.get_by_label("Crédito de Recebimento central corrigido", exact=True).blur()
                if index == 2:
                    expect(page.locator("canvas").first).to_be_visible()
                    page.screenshot(path=str(evidence / "review-pdf.png"), full_page=True)
                with page.expect_response(lambda r: r.url.endswith("/review") and r.request.method == "POST") as response:
                    page.get_by_role("button", name="Concluir conferência deste extrato", exact=True).click()
                assert response.value.status == 200, response.value.text()
            before = page.request.get(manifest["frontend"] + f"/api/pro/financial-center/clients/{client}?month=2026-10")
            assert before.status == 200 and before.json()["movements"] == [], before.text()
            page.get_by_role("button", name="Conferir e confirmar importação", exact=True).click()
            page.get_by_role("heading", name="Confirmar importação", exact=True).wait_for()
            page.screenshot(path=str(evidence / "confirmation.png"), full_page=True)
            with page.expect_response(lambda r: r.url.endswith("/confirm") and r.request.method == "POST") as confirmed:
                page.get_by_role("button", name="Confirmar incorporação", exact=True).click()
            assert confirmed.value.status == 200, confirmed.value.text()
            receipt = confirmed.value.json()
            assert receipt["accepted_count"] == 7
            page.wait_for_url("**/*receipt=*")
            page.get_by_role("cell", name=re.compile("Segundo periodo central", re.I)).wait_for()
            page.get_by_label("Mês", exact=True).fill("2026-10")
            page.get_by_role("cell", name="Recebimento central corrigido", exact=True).wait_for()
            expect(page.get_by_role("cell", name="R$ 130,75", exact=True)).to_be_visible()
            page.reload()
            page.get_by_label("Mês", exact=True).fill("2026-10")
            page.get_by_role("cell", name="Recebimento central corrigido", exact=True).wait_for()
            page.screenshot(path=str(evidence / "movements-desktop.png"), full_page=True)
            page.get_by_role("button", name="outubro.csv", exact=True).first.click()
            expect(page.get_by_role("link", name="Baixar original", exact=True)).to_be_visible()
            expect(page.locator("pre")).to_contain_text("Recebimento central,125.50")
            page.get_by_role("button", name="Fechar", exact=True).click()
            page.get_by_label("Mês", exact=True).fill("2026-02")
            page.get_by_role("button", name=re.compile("janeiro-fevereiro.pdf")).first.click()
            expect(page.locator("dialog canvas").first).to_be_visible()
            page.screenshot(path=str(evidence / "source-pdf.png"), full_page=True)
            page.get_by_role("button", name="Fechar", exact=True).click()
            page.set_viewport_size({"width": 390, "height": 844})
            page.screenshot(path=str(evidence / "movements-mobile.png"), full_page=True)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Page overflows mobile viewport"
            missing = page.request.get(manifest["frontend"] + "/api/pro/financial-incorporations/receipts/nonexistent")
            assert missing.status == 404
            assert not errors, errors
            (evidence / "result.json").write_text(json.dumps({"client_id": client, "review_url": review_url,
                "receipt": receipt, "before_confirmation_count": 0, "accepted_count": 7,
                "errors": errors, "http": responses}, ensure_ascii=False, indent=2), encoding="utf-8")
            print("PASS: browser upload, multi-period PDF, destination, correction, autosave, consent, persistence, originals and mobile.")
            print(evidence)
        except Exception:
            page.screenshot(path=str(evidence / "failure.png"), full_page=True)
            (evidence / "failure.txt").write_text(page.url + "\n" + page.locator("body").inner_text(), encoding="utf-8")
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    main()
