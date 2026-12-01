"""Observe existing PRO over real HTTP/PostgreSQL; no browser API interception.

The canonical edit intentionally demonstrates CURRENT financial authority.
This is not proof of the future independent V2 preparation contract.
"""

import json
import time
from pathlib import Path
from urllib.request import urlopen

import psycopg
from playwright.sync_api import expect, sync_playwright
from psycopg import sql

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).parent / "evidence"
BASE = "http://127.0.0.1:3194"


def main():
    deadline = time.monotonic() + 60
    while True:
        try:
            with urlopen("http://127.0.0.1:8094/health", timeout=2) as response:
                if response.status == 200:
                    break
        except OSError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.2)
    manifest = json.loads((ROOT / "tmp/pro-v2-sequential/runtime/manifest.json").read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    result = {"application_commit": "d340ce62", "api_interception": False, "documents": 20,
              "companies": 3, "events": [], "writes": []}
    source = manifest["sources"][0]

    def financial_rows():
        with psycopg.connect("postgresql://ofxv2@127.0.0.1:55439/ofx69_test") as conn:
            return conn.execute(sql.SQL("SELECT description, amount::text FROM {}.bank_movements "
                                        "WHERE analysis_id=%s ORDER BY ordinal, id").format(
                                            sql.Identifier(manifest["schema"])), (source["analysis_id"],)).fetchall()

    with sync_playwright() as p:
        expect.set_options(timeout=60000)
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(60000)
        page.set_default_navigation_timeout(120000)
        page.goto(BASE + "/documents", wait_until="domcontentloaded")
        page.get_by_label("E-mail", exact=True).fill(manifest["email"])
        page.get_by_label("Senha", exact=True).fill(manifest["password"])
        page.get_by_role("button", name="Entrar", exact=True).click()
        expect(page.get_by_role("table").locator("tbody tr")).to_have_count(20)
        if page.get_by_role("button", name="Recusar opcionais", exact=True).is_visible():
            page.get_by_role("button", name="Recusar opcionais", exact=True).click()

        def shot(name):
            page.screenshot(path=str(OUT / name))

        def click(role, name):
            before = page.url
            page.get_by_role(role, name=name, exact=True).click()
            if name == "Revisar dados extraídos":
                page.wait_for_url(lambda url: "/review/" in url)
            elif name == "Voltar aos documentos":
                page.wait_for_url(lambda url: url.startswith(BASE + "/documents"))
            result["events"].append({"action": name, "kind": "click", "before": before, "after": page.url})

        shot("current-20-documents.png")
        page.get_by_role("searchbox").fill("1081")
        expect(page.get_by_role("table").locator("tbody tr")).to_have_count(1)
        result["events"].append({"kind": "field_change", "field": "file_search", "value": "1081"})
        click("button", "Consultar extrato-1081-1-novembro.pdf")
        click("button", "Ver PDF original")
        expect(page.locator(".react-pdf__Page__canvas")).to_be_visible()
        shot("current-conference.png")
        click("link", "Revisar dados extraídos")
        expect(page.get_by_role("table", name="Lançamentos extraídos")).to_be_visible()
        expect(page.get_by_role("button", name="Confirmar e próximo", exact=True)).to_be_enabled()
        expect(page.locator("canvas").first).to_be_visible()
        shot("current-single-batch-review.png")
        before = financial_rows()
        description = "Pagamento fornecedor 01 — conferência sequencial de exemplo"
        with page.expect_response(lambda r: "/convert-edits/" in r.url and r.request.method == "POST") as response:
            page.locator('input[aria-label^="Descrição de "]').first.fill(description)
        assert response.value.ok, response.value.text()
        receipt = response.value.json()
        result["writes"].append({"kind": "edit", "http": response.value.status,
                                  "authority": receipt.get("authority"), "version": receipt.get("version")})
        result["events"].append({"kind": "field_change", "field": "description"})
        expect(page.get_by_text("Salvo", exact=True)).to_be_visible()
        after = financial_rows()
        assert after[0][0] == description
        assert [r[1] for r in before] == [r[1] for r in after]
        result["current_authority"] = {"financial_description_changed": before[0][0] != after[0][0],
                                       "amounts_unchanged": True, "rows": len(after)}
        with page.expect_response(lambda r: r.url.endswith("/review") and r.request.method == "POST") as response:
            click("button", "Confirmar e próximo")
        assert response.value.ok, response.value.text()
        result["writes"].append({"kind": "review", "http": response.value.status})
        expect(page.get_by_role("button", name="Confirmar e próximo", exact=True)).to_be_disabled()
        result["single_batch_did_not_advance"] = source["job_id"] in page.url
        with page.expect_download() as download:
            click("link", "Baixar OFX")
        data = Path(download.value.path()).read_bytes()
        assert b"<OFX>" in data and len(data) > 100
        result["download"] = {"format": "OFX", "bytes": len(data)}
        shot("current-saved-and-reviewed.png")
        click("link", "Voltar aos documentos")
        expect(page.get_by_role("table").locator("tbody tr")).to_have_count(20)
        expect(page.get_by_role("searchbox")).to_have_value("")
        result["context_loss"] = {"file_search": True, "before": "1081", "after": ""}
        shot("current-return-search-lost.png")

        company_filter = page.locator("select").filter(has=page.locator('option[value="unassigned"]'))
        company_filter.select_option("unassigned")
        expect(page.get_by_role("table").locator("tbody tr")).to_have_count(2)
        shot("current-unidentified.png")
        result["unidentified_filter_count"] = 2
        company_filter.select_option("")
        expect(page.get_by_role("table").locator("tbody tr")).to_have_count(20)
        for kind, slug in [("bank_receipt", "receipt"), ("support_document", "support")]:
            item = next(d for d in manifest["assessment_documents"] if d["document_type"] == kind)
            page.get_by_role("button", name=f"Consultar {item['filename']}", exact=True).click()
            page.get_by_role("button", name="Ver PDF original", exact=True).click()
            expect(page.locator(".react-pdf__Page__canvas")).to_be_visible()
            shot(f"current-{slug}-original.png")
            if kind == "bank_receipt":
                page.get_by_role("link", name="Revisar dados extraídos", exact=True).click()
                region = page.get_by_role("region", name="Conferência do documento")
                expect(region).to_be_visible()
                expect(region.get_by_text("R$ 125,00", exact=True)).to_be_visible()
                expect(page.get_by_text("Identificando cliente e procurando vínculos…", exact=True)).not_to_be_visible()
                expect(page.locator("canvas").first).to_be_visible()
                assert region.locator("input").count() == 0
                shot("current-receipt-review.png")
                result["receipt_review"] = {"informational_fields": True, "editable_inputs": 0}
                page.goto(BASE + "/documents", wait_until="domcontentloaded")
            else:
                page.keyboard.press("Escape")
            expect(page.get_by_role("table").locator("tbody tr")).to_have_count(20)

        # Compare the existing broader client path; do not claim all review is single-file.
        page.goto(f"{BASE}/client-review/{source['client_id']}/{source['job_id']}", wait_until="domcontentloaded")
        expect(page.get_by_role("table", name="Lançamentos extraídos")).to_be_visible()
        expect(page.get_by_text("1 de 8", exact=True)).to_be_visible()
        expect(page.locator("canvas").first).to_be_visible()
        shot("current-client-sequence.png")
        result["client_workspace"] = {"route": page.url, "scope": "One company: 4 statements, 3 receipts, 1 support document",
                                      "documents": 8,
                                      "text": page.locator(".workspace").inner_text()[:1400]}
        previous = page.url
        page.get_by_role("button", name="Próxima pendente", exact=True).first.click()
        expect(page).not_to_have_url(previous)
        expect(page.locator("canvas").first).to_be_visible()
        result["client_workspace"]["next_without_list_return"] = True
        page.set_viewport_size({"width": 390, "height": 844})
        shot("current-client-mobile.png")
        browser.close()
    (OUT / "current-events.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"documents": 20, "search_lost": True, "real_writes": result["writes"]}))


if __name__ == "__main__":
    main()
