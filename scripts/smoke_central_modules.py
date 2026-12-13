"""Synthetic browser acceptance for the current modules and retired URLs."""
import argparse
import re
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def run(base):
    errors, writes = [], []
    user = {"user_id": "synthetic-owner", "name": "Escritório de teste", "email": "test@example.test",
            "plan_name": "Essencial", "quota_mode": "pages", "quota_limit": 1000, "quota_remaining": 750}

    def intercept(route):
        path = urlsplit(route.request.url).path
        if path == "/auth/me":
            route.fulfill(json=user)
        elif path.startswith("/telemetry/"):
            route.fulfill(status=202)
        elif path == "/api/pro/organization/catalog":
            route.fulfill(json={"clients": [], "accounts": [], "periods": []})
        elif path == "/api/pro/document-work":
            route.fulfill(json={"items": [], "counts": {"all": 0, "pending": 0}, "total": 0, "next_offset": None})
        elif path.startswith("/api/pro/"):
            if route.request.method != "GET":
                writes.append(path)
            route.fulfill(json={"items": [], "next_cursor": None})
        else:
            route.continue_()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(30000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/*", intercept)
        page.goto(base + "/central")
        expect(page.get_by_role("navigation", name="Módulos")).to_be_visible()
        consent = page.get_by_role("button", name="Recusar opcionais")
        if consent.is_visible():
            consent.click()
        page.get_by_role("link", name="Conversor", exact=True).click()
        expect(page.get_by_role("heading", name="Nova conversão")).to_be_visible()
        expect(page.get_by_role("link", name="Consumo: 250 de 1.000 páginas")).to_be_visible()
        expect(page.get_by_role("button", name="Menu", exact=True)).not_to_be_visible()
        page.get_by_label("Selecionar arquivos").set_input_files(
            {"name": "teste.csv", "mimeType": "text/csv", "buffer": b"date,amount\n2026-12-01,10"})
        page.get_by_role("button", name="Atualizar consumo").click()
        expect(page.get_by_label("Arquivos selecionados")).to_contain_text("teste.csv")
        page.get_by_role("link", name="Conta e plano", exact=True).click()
        expect(page.get_by_role("heading", name="Conta e plano", exact=True)).to_be_visible()
        for old in ("/dashboard", "/clients", "/documents", "/periods", "/works", "/reconciliation",
                    "/client-review/client_a", "/client-review/client_a/job_a", "/financial/client_a"):
            page.goto(base + old)
            expect(page).to_have_url(re.compile(r"/central(?:\?|$)"))
            expect(page.locator(".app-sidebar")).to_have_count(0)
        response = page.goto(base + "/demo/financial/clients")
        assert response.status == 404
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(base + "/conversions")
        expect(page.get_by_role("heading", name="Nova conversão")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.get_by_role("button", name="Menu", exact=True).click()
        page.get_by_role("button", name="Central de Documentos", exact=True).click()
        expect(page.get_by_role("button", name="Importar documentos", exact=True)).to_be_visible()
        assert not writes, writes
        assert not errors, errors
        browser.close()
    print("Current modules, usage, desktop/mobile and retired URLs passed; no API writes.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:3100")
    run(parser.parse_args().url.rstrip("/"))
