"""V2-1 acceptance against the running real local API/PostgreSQL preview.

No Playwright request interception, response fixtures or browser data injection.
Use run_pro_v2_preview.py and a PRO build with PRO_V2_PREVIEW_ENABLED=true.
"""

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

import psycopg
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from tests.http_runtime import LoopbackClient  # noqa: E402


def run(url, api_url, dsn, manifest_path, output):
    import re

    for value in (url, api_url):
        parsed = urlparse(value)
        if parsed.scheme != "http" or parsed.hostname != "127.0.0.1":
            raise ValueError("Acceptance only targets loopback HTTP")
    database = urlparse(dsn)
    if database.hostname not in {"127.0.0.1", "localhost"} or database.path != "/ofx69_test":
        raise ValueError("Acceptance requires disposable local PostgreSQL")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    schema = manifest["schema"]
    if not re.fullmatch(r"ofx69_test_[a-f0-9]{32}", schema):
        raise ValueError("Unexpected preview schema")
    output.mkdir(parents=True, exist_ok=True)
    clients = manifest["clients"]
    first, second, empty = (client["id"] for client in clients)

    def financial_rows():
        with psycopg.connect(dsn) as conn:
            return conn.execute(f'SELECT * FROM "{schema}".bank_movements ORDER BY id').fetchall()

    before = financial_rows()
    assert len(before) == 87
    source_analysis = next(source["analysis_id"] for source in manifest["sources"] if source["client_id"] == first)

    def source_visible(visible):
        # Exercise a genuine excluded-source state; restore it even on failure.
        with psycopg.connect(dsn) as conn:
            conn.execute(
                f'UPDATE "{schema}".canonical_analyses SET ui_enabled=%s WHERE analysis_id=%s',
                (visible, source_analysis),
            )

    with LoopbackClient(base_url=api_url) as api:
        assert (
            api.post(
                "/auth/session/login",
                json={"email": manifest["email"], "password": manifest["password"]},
            ).status_code
            == 200
        )
        catalog = api.get("/api/pro/organization/catalog")
        assert catalog.status_code == 200 and len(catalog.json()["clients"]) == 3
        response = api.get(f"/api/pro/financial-center/clients/{first}?month=2026-11")
        assert response.status_code == 200, response.text
        data = response.json()
        assert len(data["movements"]) == 50 and data["next_cursor"]
        assert sum(day["count"] for day in data["days"]) == 69
        accounts = [account["id"] for account in catalog.json()["accounts"] if account["client_id"] == first]
        other_account = next(account["id"] for account in catalog.json()["accounts"] if account["client_id"] == second)
        assert len(accounts) == 2
        assert api.get(f"/api/pro/financial-center/clients/{first}?account={other_account}").status_code == 404
        assert api.get(f"/api/pro/financial-center/clients/{manifest['foreign_client']['id']}").status_code == 404
        foreign_source = next(source for source in manifest["sources"] if source["client_id"] == manifest["foreign_client"]["id"])
        assert (
            api.get(f"/api/pro/conversion-batches/{foreign_source['batch_id']}/jobs/{foreign_source['job_id']}/document").status_code == 404
        )

    errors, requests = [], []
    with sync_playwright() as playwright:
        expect.set_options(timeout=30000)
        browser = playwright.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "request",
            lambda request: requests.append({"method": request.method, "path": urlparse(request.url).path}),
        )
        try:
            page.goto(url + "/dashboard")
            page.get_by_label("E-mail", exact=True).fill(manifest["email"])
            page.get_by_label("Senha", exact=True).fill(manifest["password"])
            page.get_by_role("button", name="Entrar", exact=True).click()
            expect(page.get_by_role("heading", name="Clientes", exact=True)).to_be_visible()
            if page.get_by_role("button", name="Recusar opcionais", exact=True).is_visible():
                page.get_by_role("button", name="Recusar opcionais", exact=True).click()
            expect(page.get_by_role("link", name="Café Aurora Cafeteria e alimentos", exact=True)).to_be_visible()
            expect(page.get_by_role("button", name="Abrir menu", exact=True)).not_to_be_visible()
            page.screenshot(path=str(output / "desktop-clientes.png"), full_page=True)
            page.get_by_role("button", name="Adicionar cliente", exact=True).click()
            expect(page.get_by_role("dialog", name="Adicionar cliente")).to_be_visible()
            page.get_by_role("button", name="Cancelar", exact=True).click()
            expect(page.get_by_role("dialog")).to_have_count(0)
            for original, renamed in [
                ("Flora Botânica", "Flora Botânica — exemplo"),
                ("Flora Botânica — exemplo", "Flora Botânica"),
            ]:
                page.get_by_role("button", name=f"Editar {original}", exact=True).click()
                page.get_by_label("Nome do cliente", exact=True).fill(renamed)
                page.get_by_role("button", name="Salvar cliente", exact=True).click()
                expect(page.get_by_role("dialog")).to_have_count(0)
                expect(page.get_by_role("button", name=f"Editar {renamed}", exact=True)).to_be_visible()
            # Wait for the explicit-month read after the latest-month URL resolves.
            # Otherwise a screenshot can catch the legitimate second loading state.
            with page.expect_response(
                lambda response: f"/financial-center/clients/{first}?" in response.url and "month=2026-11" in response.url
            ) as initial_month:
                page.get_by_role("link", name="Café Aurora Cafeteria e alimentos", exact=True).click()
            assert initial_month.value.status == 200
            expect(page.get_by_role("heading", name="Movimentações", exact=True)).to_be_visible()
            expect(page.get_by_text("69 movimentações no recorte", exact=True)).to_be_visible()
            expect(page.get_by_role("button", name="Importar extratos", exact=True)).to_have_count(0)
            expect(page.get_by_role("button", name="Calendário", exact=True)).to_have_count(0)
            page.screenshot(path=str(output / "desktop-movimentacoes.png"), full_page=True)
            financial_url = page.url
            try:
                source_visible(False)
                page.reload()
                expect(page.get_by_text("Os totais podem estar incompletos.", exact=False)).to_be_visible()
                warning_link = page.get_by_role("link", name="Consultar documentos da empresa", exact=True)
                expect(warning_link).to_have_attribute("href", f"/documents?client={first}")
                page.screenshot(path=str(output / "desktop-totais-parciais.png"), full_page=True)
                warning_link.click()
                expect(page.get_by_role("heading", name="Arquivos recebidos", exact=True)).to_be_visible()
                assert f"client={first}" in page.url
            finally:
                source_visible(True)
            page.goto(financial_url)
            expect(page.get_by_text("69 movimentações no recorte", exact=True)).to_be_visible()
            page.get_by_role("button", name="Próxima página", exact=False).click()
            expect(page.get_by_text("19 registros nesta página", exact=True)).to_be_visible()
            page.get_by_role("button", name="Primeira página", exact=True).click()
            expect(page.get_by_text("50 registros nesta página", exact=True)).to_be_visible()
            page.get_by_role("button", name="Todas as contas", exact=True).click()
            account_checkbox = page.locator("#v2-account-options input").first
            account_checkbox.click()
            expect(account_checkbox).to_be_checked()
            expect(page.get_by_role("button", name="1 conta selecionada", exact=True)).to_be_visible()
            page.get_by_role("button", name="1 conta selecionada", exact=True).click()
            source = page.get_by_role("button", name="Ver origem de ", exact=False).first
            source.click()
            expect(page.get_by_role("dialog", name="Documento original", exact=True)).to_be_visible()
            expect(page.locator("dialog canvas").first).to_be_visible()
            page.go_back()
            expect(page.get_by_role("dialog")).to_have_count(0)
            page.go_forward()
            expect(page.locator("dialog canvas").first).to_be_visible()
            expect(page.get_by_role("button", name="Marcar revisado", exact=True)).to_have_count(0)
            page.screenshot(path=str(output / "desktop-origem.png"), full_page=True)
            page.reload()
            expect(page.locator("dialog canvas").first).to_be_visible()
            page.get_by_role("button", name="Voltar às movimentações", exact=True).click()
            expect(page.get_by_role("dialog")).to_have_count(0)
            assert "accounts=" in page.url and "month=2026-11" in page.url and "source=" not in page.url
            retained = page.url
            page.get_by_role("combobox", name="Empresa ativa").select_option(second)
            expect(page.get_by_text("16 movimentações no recorte", exact=True)).to_be_visible()
            assert "accounts=" not in page.url
            expect(page.get_by_role("region", name="Tabela de movimentações")).not_to_contain_text("Café Aurora")
            page.get_by_role("combobox", name="Empresa ativa").select_option(first)
            expect(page.get_by_role("button", name="1 conta selecionada", exact=True)).to_be_visible()
            assert page.url == retained
            page.get_by_role("link", name="Documentos", exact=True).click()
            expect(page.get_by_role("heading", name="Arquivos recebidos", exact=True)).to_be_visible()
            page.get_by_role("link", name="Financeiro", exact=True).click()
            expect(page.get_by_role("button", name="1 conta selecionada", exact=True)).to_be_visible()
            with page.expect_response(
                lambda response: f"/financial-center/clients/{empty}?" in response.url and "month=" in response.url
            ) as empty_month:
                page.get_by_role("combobox", name="Empresa ativa").select_option(empty)
            assert empty_month.value.status == 200
            expect(page.get_by_text("Nenhuma movimentação disponível neste recorte.", exact=False)).to_be_visible()
            page.screenshot(path=str(output / "desktop-sem-movimentacoes.png"), full_page=True)
            page.get_by_role("combobox", name="Empresa ativa").select_option(first)
            page.set_viewport_size({"width": 390, "height": 844})
            expect(page.get_by_role("button", name="Abrir menu", exact=True)).to_be_visible()
            expect(page.get_by_role("region", name="Tabela de movimentações")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Mobile page overflows"
            page.screenshot(path=str(output / "mobile-movimentacoes.png"), full_page=True)
            page.get_by_role("button", name="Ver origem de ", exact=False).first.click()
            expect(page.locator("dialog canvas").first).to_be_visible()
            page.screenshot(path=str(output / "mobile-origem.png"), full_page=True)
            page.get_by_role("button", name="Voltar às movimentações", exact=True).click()
            page.get_by_role("button", name="Abrir menu", exact=True).click()
            expect(page.locator("#v2-navigation a").first).to_be_focused()
            page.screenshot(path=str(output / "mobile-menu.png"), full_page=True)
            page.get_by_role("button", name="Sair", exact=True).focus()
            page.keyboard.press("Tab")
            expect(page.locator("#v2-navigation a").first).to_be_focused()
            page.keyboard.press("Escape")
            expect(page.get_by_role("button", name="Abrir menu", exact=True)).to_be_focused()
            page.get_by_role("button", name="Abrir menu", exact=True).click()
            page.get_by_role("link", name="Café Aurora Voltar à carteira de clientes", exact=True).click()
            expect(page.get_by_role("heading", name="Clientes", exact=True)).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Mobile client list overflows"
            page.screenshot(path=str(output / "mobile-clientes.png"), full_page=True)
            page.goto(url + "/financial/" + manifest["foreign_client"]["id"])
            expect(page.get_by_role("alert").filter(has_text="Cliente ou conta não disponível")).to_be_visible()
            expect(page.get_by_text("Empresa de outro escritório", exact=True)).to_have_count(0)
            assert not errors, errors
        except BaseException:
            page.screenshot(path=str(output / "failure.png"), full_page=True)
            (output / "failure.html").write_text(page.content(), encoding="utf-8")
            raise
        finally:
            browser.close()
    assert financial_rows() == before, "Navigation changed financial authority"
    assert any("/financial-center/clients/" in request["path"] for request in requests)
    assert any(request["path"].endswith("/document") for request in requests)
    results = {
        "status": "passed",
        "integration": "browser -> real Next proxy -> real FastAPI -> PostgreSQL/private originals",
        "synthetic_movements": len(before),
        "financial_rows_unchanged": True,
        "browser_errors": errors,
        "checks": [
            "login",
            "client-table",
            "client-form-cancel",
            "versioned-client-edit-and-catalog-refresh",
            "direct-movements",
            "pagination",
            "excluded-source-warning-and-document-destination",
            "accounts",
            "pdf-origin",
            "reload-origin",
            "browser-back-forward",
            "return-context",
            "company-isolation",
            "owner-isolation",
            "document-return",
            "empty",
            "mobile",
            "desktop-menu-hidden",
            "mobile-keyboard-focus-tab-and-escape",
        ],
        "http_statuses": {
            "login": 200,
            "catalog": 200,
            "financial": 200,
            "other_company_account": 404,
            "other_owner": 404,
            "other_owner_original": 404,
        },
    }
    (output / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:3187")
    parser.add_argument("--api-url", default="http://127.0.0.1:8087")
    parser.add_argument("--database-url", required=True)
    parser.add_argument(
        "--manifest",
        type=Path,
        default=ROOT / "tmp/pro-v2-preview/runtime/manifest.json",
    )
    parser.add_argument("--output", type=Path, default=ROOT / "tmp/pro-v2-preview/screenshots")
    args = parser.parse_args()
    run(
        args.url.rstrip("/"),
        args.api_url.rstrip("/"),
        args.database_url,
        args.manifest,
        args.output,
    )
