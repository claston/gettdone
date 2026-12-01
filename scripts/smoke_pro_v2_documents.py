"""Document UX acceptance through the existing local API, without request mocks."""

import argparse
import json
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def run(url, manifest_path, output):
    target = urlparse(url)
    if target.scheme != "http" or target.hostname != "127.0.0.1":
        raise ValueError("This acceptance only targets a loopback preview")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    company = manifest["clients"][0]["id"]
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    metrics = {}
    with sync_playwright() as p:
        expect.set_options(timeout=60000)
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url + "/dashboard")
        page.get_by_label("E-mail", exact=True).fill(manifest["email"])
        page.get_by_label("Senha", exact=True).fill(manifest["password"])
        page.get_by_role("button", name="Entrar", exact=True).click()
        expect(page.get_by_role("heading", name="Clientes", exact=True)).to_be_visible()
        if page.get_by_role("button", name="Recusar opcionais", exact=True).is_visible():
            page.get_by_role("button", name="Recusar opcionais", exact=True).click()

        for size, viewport in [("desktop", {"width": 1440, "height": 1000}), ("mobile", {"width": 390, "height": 844})]:
            page.set_viewport_size(viewport)
            page.goto(f"{url}/documents?client={company}")
            expect(page.get_by_role("heading", name="Documentos", exact=True)).to_be_visible()
            table = page.get_by_role("table")
            expect(table.locator("tbody tr")).to_have_count(2)
            expect(page.get_by_role("dialog")).to_have_count(0)
            expect(page.get_by_role("navigation", name="Localização")).to_have_count(0)
            page.screenshot(path=str(output / f"after-{size}-documentos.png"))
            search = page.get_by_role("searchbox")
            search.fill("1081")
            expect(table.locator("tbody tr")).to_have_count(1)
            page.get_by_role("button", name="Consultar extrato-1081-1-novembro.pdf", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            expect(dialog.get_by_role("heading", name="Conferência documental")).to_be_visible()
            expect(dialog.get_by_role("region", name="Identificação e conferência", exact=True)).to_be_visible()
            page.screenshot(path=str(output / f"after-{size}-conferencia-dados.png"))
            if size == "mobile":
                dialog.get_by_role("button", name="Original", exact=True).click()
            dialog.get_by_role("button", name="Ver PDF original", exact=True).click()
            expect(dialog.locator(".react-pdf__Page__canvas")).to_be_visible()
            with page.expect_download() as download:
                dialog.get_by_role("button", name="Baixar original", exact=True).click()
            data = Path(download.value.path()).read_bytes()
            assert data.startswith(b"%PDF"), "Original download must be a real PDF"
            page.screenshot(path=str(output / f"after-{size}-documento-original.png"))
            if size == "mobile":
                dialog.get_by_role("button", name="Dados do documento", exact=True).click()
                expect(dialog.get_by_role("region", name="Identificação e conferência", exact=True)).to_be_visible()
                dialog.get_by_role("button", name="Original", exact=True).click()
                expect(dialog.locator(".react-pdf__Page__canvas")).to_be_visible()
            page.keyboard.press("Escape")
            expect(page.get_by_role("dialog")).to_have_count(0)
            expect(search).to_have_value("1081")
            expect(table.locator("tbody tr")).to_have_count(1)
            search.fill("")
            expect(table.locator("tbody tr")).to_have_count(2)
            page.get_by_role("button", name="Preparar entrega ZIP", exact=True).click()
            expect(page.get_by_role("button", name="Voltar à listagem", exact=True)).to_be_visible()
            page.screenshot(path=str(output / f"after-{size}-entrega.png"))
            page.get_by_role("button", name="Voltar à listagem", exact=True).click()
            expect(page.get_by_role("table")).to_be_visible()
            page.get_by_text("Outras consultas", exact=True).click()
            page.get_by_role("button", name="Relações documentais", exact=True).click()
            expect(page.get_by_role("heading", name="Movimentações e seus documentos", exact=True)).to_be_visible()
            expect(page.get_by_text("Nenhum documento relacionado a esta movimentação.", exact=True)).to_have_count(1)
            page.screenshot(path=str(output / f"after-{size}-conferencia.png"))
            page.get_by_role("button", name="Voltar à listagem", exact=True).click()
            expect(page.get_by_role("table")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "No page-wide horizontal overflow"

            page.goto(f"{url}/financial/{company}?month=2026-11")
            region = page.get_by_role("region", name="Tabela de movimentações")
            expect(region.locator("tbody tr")).to_have_count(50)
            metrics[size] = region.evaluate("""element => {
                const box = element.getBoundingClientRect();
                return {tableHeight: box.height, visibleRows: [...element.querySelectorAll('tbody tr')].filter(row => {
                    const r = row.getBoundingClientRect(); return r.top >= Math.max(box.top, 0) && r.bottom <= Math.min(box.bottom, innerHeight);
                }).length, viewport: {width: innerWidth, height: innerHeight}};
            }""")
            if size == "desktop":
                assert metrics[size]["tableHeight"] >= 540
                assert metrics[size]["visibleRows"] >= 14
                expect(page.get_by_role("button", name="Abrir menu", exact=True)).not_to_be_visible()
            page.screenshot(path=str(output / f"after-{size}-movimentacoes.png"))
            region.evaluate("element => element.scrollTop = 240")
            scroll = region.evaluate("element => element.scrollTop")
            # Select a fully visible origin; the modal must preserve the list's scroll.
            region.locator("tbody tr").nth(8).get_by_role("button").click()
            expect(page.get_by_role("dialog")).to_be_visible()
            page.get_by_role("button", name="Voltar às movimentações", exact=True).click()
            assert region.evaluate("element => element.scrollTop") == scroll
            page.get_by_role("button", name="Próxima página", exact=True).click()
            expect(region.locator("tbody tr")).to_have_count(19)
            page.get_by_role("button", name="Página anterior", exact=True).click()
            expect(region.locator("tbody tr")).to_have_count(50)

        page.set_viewport_size({"width": 1440, "height": 1000})
        page.goto(url + "/documents")
        expect(page.get_by_role("table").locator("tbody tr")).to_have_count(3)
        expect(page.get_by_role("columnheader", name="Empresa", exact=True)).to_be_visible()
        page.get_by_role("combobox", name="Empresa", exact=True).select_option(company)
        expect(page.get_by_role("table").locator("tbody tr")).to_have_count(2)
        page.screenshot(path=str(output / "after-desktop-documentos-escritorio.png"))
        browser.close()
    assert not errors, errors
    result = {"status": "passed", "mocked_requests": 0, "metrics": metrics, "browser_errors": errors}
    (output / "results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:3190")
    parser.add_argument("--manifest", type=Path, default=ROOT / "tmp/pro-v2-preview/runtime/manifest.json")
    parser.add_argument("--output", type=Path, default=ROOT / "tmp/pro-v2-refinement/screenshots")
    args = parser.parse_args()
    run(args.url, args.manifest, args.output)
