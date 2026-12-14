"""Browser acceptance of the loopback products preview, real telemetry and Admin."""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", default="http://127.0.0.1:8137")
    args = parser.parse_args()
    if urlsplit(args.origin).hostname not in {"localhost", "127.0.0.1"}:
        parser.error("This smoke requires the isolated local preview")
    output = ROOT / "tmp" / "products-preview" / "screenshots"
    output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        admin = browser.new_context(viewport={"width": 1440, "height": 1000})
        page_admin = admin.new_page()
        page_admin.goto(args.origin + "/__preview__/admin")
        page_admin.wait_for_url("**/admin.html")
        expect(page_admin.locator("#dashboard-products-summary .metric-card")).to_have_count(4)

        def metrics():
            response = admin.request.get(args.origin + "/admin/dashboard/overview?days=30")
            assert response.status == 200
            return response.json()["products_interest"]

        baseline = metrics()
        errors = []
        for index, width in enumerate((1440, 390)):
            context = browser.new_context(viewport={"width": width, "height": 1000})
            # Test the click without contacting WhatsApp or sending any message.
            context.route("https://wa.me/**", lambda route: route.fulfill(status=200, body="Local outbound-link test"))
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(args.origin + "/produtos.html")
            expect(page.locator("h1")).to_contain_text("cuidar dos clientes")
            expect(page.locator("#conversores h2")).to_have_text("Conversores de Arquivos")
            for output_format in ("ofx", "excel"):
                target = f"./converter-pdf-para-{output_format}.html"
                expect(page.locator(f"#conversores a[href='{target}']")).to_be_visible()
                assert context.request.get(args.origin + target[1:]).status == 200
            expect(page.locator("[data-product='geral']")).to_have_attribute("href", re.compile(r"https://wa\.me/.*"))
            before = metrics()
            assert before["views_count"] == baseline["views_count"] + index * 2
            with page.expect_response(lambda response: "/telemetry/events" in response.url and response.status == 202):
                page.get_by_role("button", name="Aceitar opcionais", exact=True).click()
            if width == 390:
                expect(page.locator("#menu-toggle")).to_be_visible()
                page.locator("#menu-toggle").click()
                expect(page.locator("#top-links a[aria-current='page']")).to_be_visible()
                page.keyboard.press("Escape")
                expect(page.locator("#menu-toggle")).to_have_attribute("aria-expanded", "false")
            else:
                expect(page.locator("#menu-toggle")).to_be_hidden()
            for viewport in (width, 768, 1024, 320):
                page.set_viewport_size({"width": viewport, "height": 1000})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), viewport
            page.set_viewport_size({"width": width, "height": 1000})
            page.screenshot(path=str(output / f"produtos-{width}.png"), full_page=True)
            with page.expect_response(lambda response: "/telemetry/events" in response.url and response.status == 202):
                with page.expect_popup() as popup:
                    page.locator("[data-product='documentos']").click()
                popup.value.close()
            with page.expect_response(lambda response: "/telemetry/events" in response.url and response.status == 202):
                page.reload()
            updated = metrics()
            assert updated["views_count"] == before["views_count"] + 2
            assert updated["visitors_count"] == before["visitors_count"] + 1
            assert updated["whatsapp_clicks_count"] == before["whatsapp_clicks_count"] + 1
            assert updated["interested_visitors_count"] == before["interested_visitors_count"] + 1
            # Rejecting optional analytics stops new measurements, including clicks.
            page.get_by_role("button", name="Preferências de privacidade", exact=True).click()
            page.get_by_role("button", name="Recusar opcionais", exact=True).click()
            page.reload()
            expect(page.locator("h1")).to_be_visible()
            assert metrics() == updated
            context.close()
        page_admin.locator("#dashboard-refresh-btn").click()
        expect(page_admin.locator("#dashboard-status")).to_contain_text("Indicadores atualizados")
        page_admin.locator("section[aria-labelledby='dashboard-products-title']").screenshot(path=str(output / "admin-produtos.png"))
        page_admin.set_viewport_size({"width": 390, "height": 900})
        assert page_admin.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page_admin.locator("section[aria-labelledby='dashboard-products-title']").screenshot(path=str(output / "admin-produtos-mobile.png"))
        page_admin.locator("#admin-logout-btn").click()
        expect(page_admin.locator("#dashboard-products-summary .metric-card")).to_have_count(0)
        assert not errors, errors
        print(json.dumps({"responsive": "passed", "consent": "passed", "telemetry_and_admin": "passed",
                          "screenshots": str(output)}, ensure_ascii=False))
        browser.close()


if __name__ == "__main__":
    main()
