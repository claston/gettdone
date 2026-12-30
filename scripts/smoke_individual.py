"""Synthetic browser regression for the private checkout and authenticated single-file path."""
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright
from smoke_conversion_recovery import BASE, PDF, BrowserJourney


class Individual(BrowserJourney):
    def __init__(self, browser, width):
        super().__init__(browser, width=width, direct=False)
        self.owner = "user"
        self.phase = "quote"
        self.orders = []
        self.uploads = []
        self.commands = []
        self.quote = dict(version="example_v1", pages=350, duration_hours=720, price_cents=1490, currency="BRL",
                          starts_on="payment_confirmation", renewal="manual", payment="assisted_pix",
                          channel="html", file_type="pdf", max_files=1, ocr="standard", reservation_minutes=60)
        self.result["analysis"]["analysis_id"] = self.result["processing_id"] = "an_paid_example"
        self.result.update(quota_mode="pages", identity_type="user", quota_remaining=340, quota_limit=350)
        self.me = dict(user_id="holder", email="cliente@example.invalid", quota_mode="conversion",
                       quota_remaining=5, quota_limit=10, max_upload_size_bytes=5242880)

    def order(self):
        active = self.phase in ("active", "expired")
        confirmed = active or self.phase in ("paid", "refunded", "review")
        return {**self.quote, "id": "a" * 32, "plan_version_id": self.quote["version"], "state": self.phase,
                "accepted_at": "2027-01-12T17:00:00Z", "reserved_until": "2027-01-12T18:00:00Z",
                "confirmed_at": "2027-01-12T17:48:00Z" if confirmed else None,
                "activated_at": "2027-01-12T17:50:00Z" if active else None,
                "ends_at": "2027-02-11T17:48:00Z" if active else None,
                "period_end": "2027-02-11T17:48:00Z" if confirmed else None,
                "refunded_at": "2027-01-12T18:10:00Z" if self.phase == "refunded" else None,
                "subscription_id": "period" if active else None, "used_pages": 6, "reserved_pages": 4,
                "available_pages": self.quote["pages"] - 10 if self.phase == "active" else 0,
                "receipts": [dict(job_id="job_a", analysis_id="an_paid_example", pages=6,
                                  delivered_at="2027-01-12T17:55:00Z", result_until="2027-01-13T17:55:00Z")] if active else []}

    def overview(self):
        return {"quote": self.quote if self.phase in ("quote", "expired") else None,
                "has_commitment": self.phase in ("active", "reserved", "paid", "awaiting_reconciliation", "review"),
                "orders": [] if self.phase in ("quote", "off", "full") else [self.order()],
                "availability": self.phase, "as_of": "2027-01-12T17:58:00Z",
                "limits": {kind: {"pages": count, "bytes": size * 1048576}
                           for kind, count, size in (("text", 250, 10), ("scan", 6, 5), ("unknown", 100, 10))}}

    def route(self, route):
        req = route.request
        path = urlsplit(req.url).path
        if not req.url.startswith(BASE + "/"):
            return route.abort()
        if path == self.hold:
            return super().route(route)
        if path == "/auth/me" and self.owner == "user":
            return route.fulfill(json=self.me)
        if path == "/admin/me":
            return route.fulfill(json={"user_id": "operator", "is_admin": True})
        if path.startswith("/admin/assisted-orders/"):
            assert req.headers["x-ofx-account"] == "operator"
            if req.method == "POST":
                self.commands.append(req.post_data_json)
            return route.fulfill(json={**self.order(), "user_id": "holder", "events": [], "operations": []})
        if path.startswith("/client/assisted-orders"):
            if self.owner != "user" or req.headers.get("x-ofx-account") != self.me["user_id"]:
                return route.fulfill(status=403, json={})
            if path.endswith("/overview"):
                return route.fulfill(json=self.overview())
            if path.endswith("/results/job_a"):
                return route.fulfill(json={**self.result, "originals": [self.row]})
            assert req.method == "POST" and req.headers["x-ofx-order"] == "web"
            self.orders.append(req.post_data_json)
            self.phase = "reserved"
            if self.failure == "lost":
                return route.abort()
            return route.fulfill(json={"order_id": "a" * 32})
        if path == "/api/conversions/upload":
            self.uploads.append(req.headers)
            if self.failure == "uncertain":
                return route.fulfill(content_type="text/event-stream",
                                     body='data: {"stage":"failed","code":"processing_failed"}\n\n')
            if self.failure:
                return route.fulfill(status=429, json={"detail": {"code": self.failure, "identity_type": "user",
                                     "quota_mode": "conversion", "quota_remaining": 0}})
            return route.fulfill(json=self.result)
        if path == "/plans":
            return route.fulfill(json={"items": []})
        if path.startswith("/checkout/intents/"):
            return route.fulfill(status=200 if path.endswith("/open") else 404, json={"items": []})
        return super().route(route)

    def visit(self, page):
        self.page.goto(BASE + "/" + page)
        if self.page.locator("#privacy-deny").is_visible():
            self.page.locator("#privacy-deny").click()


def run(browser, width):
    lab = Individual(browser, width)
    page = lab.page
    lab.hold = "/client/assisted-orders/overview"
    lab.visit("converter-pdf-para-ofx.html")
    assert not page.locator("#individual").is_visible()
    lab.convert()
    expect(page.get_by_role("button", name="Baixar OFX")).to_be_enabled()
    assert lab.uploads[0]["x-ofx-period"] == "standard"
    expect(page.locator("#individual")).to_be_hidden()
    lab.waiting.pop().fulfill(json=lab.overview())
    page.locator("#individual a").click()
    expect(page.locator("[data-individual]")).to_contain_text("Após reservar, você tem 60 minutos")
    check = page.locator("[data-individual] input")
    expect(check).not_to_be_checked()
    page.locator("[data-individual] button").click()
    assert not lab.orders
    check.focus()
    page.keyboard.press("Space")
    lab.failure = "lost"
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    page.get_by_role("button", name="Consultar meus pedidos").click()
    expect(page.locator("[data-individual]")).to_contain_text("Não repita")
    page.reload()
    with page.expect_download() as download:
        page.get_by_role("button", name="Salvar comprovante do pedido").click()
    text = Path(download.value.path()).read_text(encoding="utf-8-sig")
    assert lab.quote["version"] in text and "a" * 32 in text and len(lab.orders) == 1
    assert lab.orders[0]["accepted_version"] == lab.quote["version"]
    lab.phase = "paid"
    page.get_by_role("button", name="Consultar pagamento").click()
    expect(page.locator("[data-individual]")).to_contain_text("ativação está pendente")
    lab.phase = "active"
    lab.visit("checkout.html")
    expect(page.locator("[data-individual]")).to_contain_text("Consulte sua conta")
    expect(page.locator("#checkout-form")).to_be_hidden()
    lab.visit("client-area.html#individual")
    expect(page.locator("#individual")).to_contain_text("340 páginas disponíveis")
    expect(page.locator(".quick-metrics")).to_be_hidden()
    expect(page.get_by_text("Nenhum outro pedido nesta lista.")).to_be_visible()
    page.locator("#individual summary").first.click()
    page.get_by_role("link", name="Abrir revisão").click()
    expect(lab.rows).to_contain_text("Compra fictícia")
    expect(page.locator("#upload-limits-text")).to_contain_text("Digitalizado até 6 páginas")
    assert "#resultado" not in page.url
    expect(page.get_by_role("link", name="Conferir acesso e consumo")).to_be_visible()
    lab.select()
    page.evaluate("window.OfxIndividual.clear()")
    expect(lab.button).to_be_disabled()
    page.get_by_role("button", name="Consultar franquia", exact=True).click()
    expect(lab.button).to_be_enabled()
    lab.failure = "uncertain"
    lab.convert()
    expect(lab.status).to_contain_text("confirmar a entrega")
    first = lab.uploads[-1]
    assert first["x-ofx-period"] == "period"
    page.reload()
    page.locator("#file-input").set_input_files({**PDF, "buffer": b"%PDF-1.4\nother"})
    lab.button.click()
    expect(lab.status).to_contain_text("confirmar a entrega")
    assert lab.uploads[-1]["idempotency-key"] != first["idempotency-key"]
    lab.failure = None
    lab.convert()
    expect(lab.rows).to_contain_text("Compra fictícia")
    assert lab.uploads[-1]["idempotency-key"] == first["idempotency-key"]
    lab.phase = "expired"
    lab.visit("client-area.html#individual")
    expect(page.locator("#individual")).to_contain_text("venceu")
    page.get_by_role("link", name="Conferir nova contratação").click()
    expect(check).not_to_be_checked()
    lab.me["user_id"] = "other"
    check.check()
    page.locator("[data-individual] button").click()
    expect(page.locator("[data-individual]")).to_contain_text("Confira sua conta")
    assert len(lab.orders) == 1
    lab.phase = "off"
    lab.visit("checkout.html?individual=1")
    expect(page.locator("[data-individual]")).to_contain_text("indisponível")
    expect(page.locator("#checkout-form")).to_be_hidden()
    lab.owner = "anonymous"
    lab.visit("checkout.html?individual=1")
    expect(page.locator("[data-individual]")).to_contain_text("Entre na conta")
    expect(page.locator("[data-individual]")).not_to_contain_text("a" * 32)
    lab.owner = "user"
    lab.phase = "reserved"
    lab.visit("admin.html")
    page.get_by_role("tab", name="Pedidos", exact=True).click()
    panel = page.locator("#individual-admin")
    panel.locator("summary").first.click()
    panel.locator("[name=order]").fill("a" * 32)
    panel.locator("button").first.click()
    panel.locator("[name=action]").select_option("cancel")
    panel.locator("[name=reason]").select_option("withdrawal")
    panel.locator("#individual-inspection button").click()
    assert not lab.commands
    panel.locator("[name=verified]").check()
    panel.locator("#individual-inspection button").click()
    expect(panel.locator("[role=status]")).to_contain_text("registrada")
    assert len(lab.commands) == 1 and lab.commands[0]["action"] == "cancel"
    lab.close()


if __name__ == "__main__":
    with sync_playwright() as engine:
        browser = engine.chromium.launch()
        for size in (390, 1366):
            run(browser, size)
        browser.close()
    print("Individual checkout and recovery passed.")
