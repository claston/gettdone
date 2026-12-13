"""Exercise the free signup invitation with synthetic browser responses only."""
import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8099"
OUTPUT = ROOT / "tmp/plans-signup-preview"


def check(browser, width, identity, catalog_down=False, height=960):
    context = browser.new_context(viewport={"width": width, "height": height})
    events, errors = [], []
    state = {"registered": False}

    def route(route):
        request = route.request
        parsed = urlparse(request.url)
        path = parsed.path
        if parsed.hostname != "127.0.0.1":
            route.fulfill(status=204, body="")
            return
        source = ROOT / "frontend" / path.lstrip("/")
        if source.is_file():
            mime = {".html": "text/html", ".js": "application/javascript", ".css": "text/css"}.get(source.suffix, "image/png")
            route.fulfill(body=source.read_bytes(), content_type=mime)
        elif path == "/auth/me":
            if identity == "unavailable":
                route.fulfill(status=503, json={})
            else:
                signed_in = identity == "registered" or state["registered"]
                route.fulfill(status=200 if signed_in else 401, json={"email": "synthetic@example.invalid"} if signed_in else {})
        elif path == "/auth/session/refresh":
            route.fulfill(status=401, json={})
        elif path == "/auth/anonymous-session":
            route.fulfill(json={})
        elif path == "/plans":
            route.fulfill(status=503 if catalog_down else 200, json={"items": [{
                "code": "profissional", "name": "Profissional", "price_cents": 9900,
                "quota_limit": 500, "max_upload_size_bytes": 10485760,
            }]})
        elif path == "/telemetry/events":
            events.append(request.post_data_json)
            # Navigation must still succeed when recording the click fails.
            route.fulfill(status=503 if request.post_data_json["event_type"] == "plans_signup_click" else 202, body="")
        elif path == "/auth/register":
            route.fulfill(json={"verification_required": True, "email": "synthetic@example.invalid"})
        elif path == "/auth/email-verification/confirm":
            route.fulfill(json={})
        elif path == "/auth/session/login":
            state["registered"] = True
            route.fulfill(json={})
        elif path == "/auth/google/start":
            route.fulfill(content_type="text/html", body="Synthetic Google signup")
        elif path == "/public-config":
            route.fulfill(json={})
        else:
            route.fulfill(status=404, body="")

    context.route("**/*", route)
    page = context.new_page()
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(BASE + "/planos.html")
    if page.locator("#privacy-deny").is_visible():
        page.locator("#privacy-deny").click()
    card = page.locator("#plans-signup")
    if width < 820:
        expect(page.locator("#menu-toggle")).to_be_visible()
    else:
        expect(page.locator("#menu-toggle")).to_be_hidden()
    if identity != "anonymous":
        expect(page.locator("#pricing-grid .plan-card h2")).to_have_text("Profissional")
        if identity == "registered":
            expect(page.locator("#top-auth-primary-link")).to_have_attribute("href", "./client-area.html")
        expect(card).to_be_hidden()
        assert not any(e["event_type"].startswith("plans_signup") for e in events)
    else:
        expect(card).to_be_visible()
        expect(card).to_contain_text("10 conversões grátis por semana")
        if height < 600:
            assert not any(e["event_type"] == "plans_signup_view" for e in events)
            with page.expect_request(lambda req: req.url.endswith("/telemetry/events")
                                     and req.post_data_json["event_type"] == "plans_signup_view"):
                card.scroll_into_view_if_needed()
        else:
            card.scroll_into_view_if_needed()
        expect(page.locator("#plans-signup-link")).to_have_attribute("href", "./signup.html?next=%2Fofx-convert.html&source=plans")
        assert card.bounding_box()["y"] < page.locator("#pricing-grid").bounding_box()["y"]
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if width < 820:
            assert page.locator("#plans-signup-link").bounding_box()["width"] >= card.bounding_box()["width"] - 60
        if not catalog_down:
            expect(page.get_by_role("link", name="Quero este plano")).to_have_attribute("href", "./checkout.html?plan=profissional")
        page.screenshot(path=str(OUTPUT / f"plans-{width}{'-catalog-down' if catalog_down else ''}.png"), full_page=True)
        with page.expect_request(lambda req: req.url.endswith("/telemetry/events") and req.post_data_json["event_type"] == "plans_signup_click"):
            page.locator("#plans-signup-link").click()
        expect(page).to_have_url(BASE + "/signup.html?next=%2Fofx-convert.html&source=plans")
        assert sum(e["event_type"] == "plans_signup_view" for e in events) == 1, events
        page.locator("#name").fill("Pessoa de Teste")
        page.locator("#email").fill("synthetic@example.invalid")
        page.locator("#password").fill("strong-pass")
        page.locator("#accepted-terms").check()
        page.get_by_role("button", name="Criar conta", exact=True).click()
        expect(page).to_have_url(BASE + "/verificar-email.html?pending=1")
        # The email link may open in a different tab; the destination must still work.
        verified = context.new_page()
        verified.on("pageerror", lambda error: errors.append(str(error)))
        verified.goto(BASE + "/verificar-email.html#token=synthetic")
        expect(verified.locator("#status-msg")).to_contain_text("E-mail confirmado")
        expect(verified.locator("#login-link")).to_have_attribute("href", "./login.html?next=%2Fofx-convert.html")
        verified.locator("#login-link").click()
        verified.locator("#email").fill("synthetic@example.invalid")
        verified.locator("#password").fill("strong-pass")
        verified.locator("#login-form button[type=submit]").click()
        expect(verified).to_have_url(BASE + "/ofx-convert.html")
        state["registered"] = False
        page.goto(BASE + "/signup.html?next=%2Fofx-convert.html&source=plans")
        page.locator("#accepted-terms").check()
        page.locator("#google-signup-btn").click()
        page.wait_for_url("**/auth/google/start?**")
        params = parse_qs(urlparse(page.url).query)
        assert params["next"] == ["/ofx-convert.html"] and params["flow"] == ["signup"]
    assert not errors, errors
    context.close()


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for width in (1440, 390):
            for identity in ("anonymous", "registered", "unavailable"):
                check(browser, width, identity)
        check(browser, 390, "anonymous", catalog_down=True)
        check(browser, 320, "anonymous", height=480)
        browser.close()
    print(json.dumps({"status": "passed", "scenarios": 8, "screenshots": str(OUTPUT)}))


if __name__ == "__main__":
    main()
