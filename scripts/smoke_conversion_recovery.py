"""Synthetic browser contract. No request may leave the intercepted origin."""
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000"
BATCH = "/api/conversion-batches"
SESSION = "/auth/session/conversion"
PDF = {"name": "exemplo.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4\n%%EOF"}


class BrowserJourney:
    def __init__(self, browser, *, width=390, direct=True, assets=None):
        self.page = browser.new_page(viewport={"width": width, "height": 844})
        self.page.set_default_timeout(6000)
        self.assets = assets or ROOT / "frontend"
        self.owner = "anonymous"
        self.binding = "a" * 32
        self.direct = direct
        self.failure = None
        self.sent = Counter()
        self.calls = []
        self.keys = []
        self.errors = []
        self.hold = None
        self.waiting = []
        self.saved = None
        self.changes = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.route("**/*", self.route)
        self.status = self.page.locator("#status-msg")
        self.button = self.page.locator("#convert-btn")
        self.rows = self.page.locator("#review-rows")
        self.row = {"transaction_id": "line", "date": "2026-01-10", "description": "Compra fictícia", "amount": -12}
        self.result = {"analysis": {"analysis_id": "an_example", "transactions_total": 1, "preview_transactions": [self.row]},
                       "processing_id": "an_example", "quota_remaining": 2, "quota_limit": 3}

    def route(self, route):
        request = route.request
        path = urlsplit(request.url).path
        if not request.url.startswith(BASE + "/"):
            return route.abort()
        if request.resource_type not in ("fetch", "xhr"):
            asset = self.assets / path.lstrip("/")
            return route.fulfill(path=asset) if asset.is_file() else route.abort()
        if path == self.hold:
            self.hold = None
            self.waiting.append(route)
            return
        self.calls.append((request.method, path))
        if request.method == "POST":
            self.sent[path] += 1
        if path == SESSION:
            if self.failure == "probe":
                return route.fulfill(status=503, json={"detail": "technical error"})
            if self.owner == "invalid":
                return route.fulfill(status=401, json={"detail": {"code": "access_invalid"}})
            if self.owner == "missing":
                return route.fulfill(json={"identity_type": "missing"})
            return route.fulfill(json={"identity_type": self.owner, "binding": self.binding})
        if path == "/auth/anonymous-session":
            if self.failure != "blocked":
                self.owner = "anonymous"
            return route.fulfill(json={"status": "ready"})
        if path == "/auth/me":
            return route.fulfill(status=200 if self.owner == "user" else 401, json={"email": "test@example.invalid"})
        if path == "/auth/session/refresh":
            if self.failure == "refresh":
                self.owner = "user"
                return route.fulfill(json={})
            return route.fulfill(status=401, json={})
        if path == "/api/conversion-runtime":
            return route.fulfill(json={"direct_batch_enabled": self.direct, "batch_max_files": 1})
        if path == "/api/conversions/upload":
            if self.failure == "legacy-swap":
                self.binding = "b" * 32
            if self.failure == "legacy-after":
                self.owner = "invalid"
            if self.failure == "legacy-lost":
                return route.abort()
            return route.fulfill(json=self.result)
        if path == BATCH:
            self.keys.append(request.headers["idempotency-key"])
            if self.failure == "create-lost":
                return route.abort()
            if self.failure == "401":
                return route.fulfill(status=401, json={"detail": "A valid conversion identity is required."})
            if self.failure in ("weekly_quota_exceeded", "monthly_pages_quota_exceeded", "public_request_limit",
                                "team_pages_unavailable", "monthly_document_quota_exceeded"):
                return route.fulfill(status=429, json={"detail": {"code": self.failure, "identity_type": self.owner,
                                     "quota_remaining": 0, "message": "O limite do plano foi atingido."}})
            return route.fulfill(json={"batch_id": "batch_one", "uploads": [{"job_id": "one", "url": BASE + "/store"}]})
        if path == "/store":
            assert "x-conversion-owner" not in request.headers and "x-request-id" not in request.headers
            return route.fulfill(status=503 if self.failure == "upload" else 204)
        if path.endswith("/submit"):
            if self.failure == "submit-lost":
                return route.abort()
            return route.fulfill(status=202, json={})
        if path == BATCH + "/batch_one":
            if self.failure == "poll-disabled":
                return route.fulfill(status=409, json={"detail": {"code": "async_conversion_disabled"}})
            if self.failure == "poll-401":
                return route.fulfill(status=401, json={"detail": "A valid conversion identity is required."})
            job = {"job_id": "one", "filename": "exemplo.pdf", "status": "completed", "result": self.result}
            if self.failure == "worker-failed":
                job.update(status="failed", result=None, error_code="InternalError", error_message="internal error")
            if self.failure == "worker-quota":
                job.update(status="failed", result=None, error_code="QuotaExceededError", error_message=None,
                           failure_reason="weekly_quota_exceeded")
            if self.failure == "unsubmitted":
                job.update(status="uploading", result=None)
            return route.fulfill(json={"batch_id": "batch_one", "status": job["status"], "jobs": [job]})
        if path.startswith("/convert-report/") and request.method == "HEAD":
            return route.fulfill(status=204)
        if path.startswith("/convert-edits/"):
            if request.method == "POST":
                change = request.post_data_json
                self.changes.append(change)
                if self.failure == "before-edit":
                    return route.abort()
                self.saved = change["operation_id"]
                self.row["description"] = change["edits"][0]["description"]
                return route.abort()
            if self.saved is None:
                return route.fulfill(status=404, json={"detail": "Edit operation not found."})
            assert path.endswith("/operations/" + self.saved)
            return route.fulfill(json={**self.result["analysis"], "operation_id": self.saved, "processing_id": "an_example"})
        return route.fulfill(json={"items": []})

    def open(self):
        self.page.goto(BASE + "/converter-pdf-para-ofx.html")
        if self.page.locator("#privacy-deny").is_visible():
            self.page.locator("#privacy-deny").click()

    def select(self, name="exemplo.pdf"):
        self.page.locator("#file-input").set_input_files({**PDF, "name": name})

    def convert(self):
        self.select()
        self.button.click()

    def close(self):
        assert not self.errors, self.errors
        assert self.page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        self.page.close()


def check_recovery(browser):
    for failure in ("submit-lost", "poll-disabled", "poll-401"):
        case = BrowserJourney(browser)
        case.failure = failure
        case.open()
        case.convert()
        expect(case.button).to_have_text("Consultar andamento")
        expect(case.status).to_be_focused()
        expect(case.status).not_to_contain_text("identity")
        case.page.reload()
        expect(case.button).to_have_text("Consultar andamento")
        case.failure = None
        case.button.click()
        expect(case.rows).to_contain_text("Compra fictícia")
        assert case.sent[BATCH] == case.sent["/store"] == case.sent[BATCH + "/batch_one/submit"] == 1
        assert not case.sent["/api/conversions/upload"]
        case.binding = "b" * 32
        case.page.reload()
        expect(case.status).to_contain_text("sessão original")
        expect(case.page.locator("#review-section")).to_be_hidden()
        expect(case.button).to_be_hidden()
        assert case.rows.inner_text() == ""
        case.close()

    case = BrowserJourney(browser, width=1366)
    case.failure = "create-lost"
    case.open()
    case.convert()
    expect(case.status).to_contain_text("indisponível")
    case.failure = "unsubmitted"
    case.button.click()
    expect(case.button).to_have_text("Iniciar processamento")
    assert len(case.keys) == 2 and len(set(case.keys)) == 1
    case.failure = None
    case.button.click()
    expect(case.rows).to_contain_text("Compra fictícia")
    assert case.sent["/store"] == 1 and case.sent[BATCH + "/batch_one/submit"] == 2
    case.page.get_by_role("button", name="Editar linha", exact=True).first.click()
    dialog = case.page.get_by_role("dialog", name="Editar lançamento")
    dialog.get_by_label("Histórico", exact=True).fill("Compra confirmada")
    with case.page.expect_response("**/auth/session/conversion"):
        case.page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(dialog).to_be_visible()
    expect(dialog.get_by_label("Histórico", exact=True)).to_have_value("Compra confirmada")
    dialog.get_by_role("button", name="Salvar edição", exact=True).click()
    expect(case.rows).to_contain_text("Compra confirmada")
    assert case.sent["/convert-edits/an_example"] == 1
    case.close()

    for failure in ("legacy-after", "legacy-swap", "legacy-lost"):
        case = BrowserJourney(browser, direct=False)
        case.failure = failure
        case.open()
        case.convert()
        if failure != "legacy-lost":
            expect(case.button).to_have_text("Abrir resultado")
            case.owner = "anonymous"
            case.binding = "a" * 32
            case.button.click()
            expect(case.rows).to_be_visible()
            expect(case.rows).to_contain_text("Compra fictícia")
        else:
            expect(case.status).to_contain_text("Antes de reenviar")
            expect(case.button).to_be_disabled()
        assert case.sent["/api/conversions/upload"] == 1
        case.close()


def check_limits(browser):
    case = BrowserJourney(browser)
    case.failure = "worker-failed"
    case.open()
    case.convert()
    expect(case.status).to_contain_text("Código de atendimento L-")
    expect(case.status).not_to_contain_text("internal")
    assert case.sent[BATCH] == 1
    case.close()

    for reason, guidance in [
        ("public_request_limit", "Aguarde alguns minutos"),
        ("monthly_pages_quota_exceeded", "saldo mensal"),
        ("monthly_document_quota_exceeded", "limite mensal"),
        ("team_pages_unavailable", "franquia da equipe"),
        ("weekly_quota_exceeded", "limite semanal"),
    ]:
        case = BrowserJourney(browser, width=320)
        if reason not in ("weekly_quota_exceeded", "public_request_limit"):
            case.owner = "user"
        case.failure = reason
        case.open()
        case.convert()
        expect(case.status).to_contain_text(guidance)
        if reason == "weekly_quota_exceeded":
            expect(case.page.locator("#quota-lock-signup-link")).to_be_focused()
        else:
            expect(case.page.locator("#quota-lock-overlay")).to_be_hidden()
            expect(case.status).not_to_contain_text("limite semanal")
        assert case.sent[BATCH] == 1 and not case.sent["/store"]
        case.close()


def check_uncertain_edit(browser):
    case = BrowserJourney(browser)
    case.result["analysis"]["updated_at"] = "2026-01-01T12:00:00Z"
    case.open()
    case.convert()
    expect(case.rows).to_contain_text("Compra fictícia")
    case.page.get_by_role("button", name="Editar linha", exact=True).first.click()
    dialog = case.page.get_by_role("dialog", name="Editar lançamento")
    field = dialog.get_by_label("Histórico", exact=True)
    field.fill("Edição única")
    save = dialog.get_by_role("button", name="Salvar edição", exact=True)
    case.failure = "before-edit"
    save.click()
    expect(dialog).to_contain_text("Não foi possível confirmar")
    field.fill("Outra edição")
    save.click()
    expect(dialog).to_contain_text("alteração anterior")
    assert len(case.changes) == 1
    field.fill("Edição única")
    case.page.once("dialog", lambda prompt: prompt.dismiss())
    save.click()
    expect(save).to_be_enabled()
    assert len(case.changes) == 1
    case.failure = None
    case.page.once("dialog", lambda prompt: prompt.accept())
    save.click()
    expect(case.rows).to_contain_text("Edição única")
    assert len(case.changes) == 2 and case.changes[0] == case.changes[1]
    assert not case.page.evaluate("document.body.classList.contains('has-transaction-editor')")
    case.close()


def check_identity(browser):
    case = BrowserJourney(browser)
    case.failure = "probe"
    case.open()
    expect(case.status).to_contain_text("Aguarde um momento")
    case.convert()
    expect(case.status).to_be_focused()
    assert not case.sent[BATCH] and not case.sent["/auth/anonymous-session"]
    case.failure = None
    case.owner = "invalid"
    case.failure = "refresh"
    statuses = case.page.evaluate("""async () => Promise.all(Array.from({length: 4},
        async () => (await OfxSession.conversionIdentity()).status))""")
    assert statuses == [200] * 4 and case.sent["/auth/session/refresh"] == 1
    assert not case.sent["/auth/anonymous-session"]
    case.close()

    case = BrowserJourney(browser)
    with case.page.expect_response("**/api/conversion-runtime"):
        case.open()
    case.owner = "missing"
    case.convert()
    expect(case.status).to_contain_text("cookies")
    assert not case.sent[BATCH] and not case.sent["/auth/anonymous-session"]
    case.page.reload()
    expect(case.status).to_contain_text("cookies")
    assert not case.sent["/auth/anonymous-session"]
    case.close()

    case = BrowserJourney(browser)
    case.owner = "missing"
    case.failure = "blocked"
    case.open()
    expect(case.status).to_contain_text("cookies")
    case.convert()
    expect(case.status).to_contain_text("cookies")
    assert not case.sent[BATCH]
    case.close()

    case = BrowserJourney(browser)
    case.owner = "invalid"
    case.failure = "refresh"
    case.open()
    case.convert()
    expect(case.rows).to_contain_text("Compra fictícia")
    assert case.sent["/auth/session/refresh"] == 1 and not case.sent["/auth/anonymous-session"]
    case.page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(case.rows).to_be_visible()
    case.binding = "b" * 32
    case.page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(case.status).to_contain_text("sessão mudou")
    expect(case.page.locator("#review-section")).to_be_hidden()
    case.close()

    case = BrowserJourney(browser)
    case.hold = SESSION
    case.open()
    case.convert()
    case.select("outro.pdf")
    with case.page.expect_request("**/api/conversion-runtime"):
        case.route(case.waiting.pop())
    expect(case.button).to_be_enabled()
    case.failure = "worker-quota"
    case.button.click()
    expect(case.status).to_contain_text("limite semanal")
    assert case.sent[BATCH] == 1
    expect(case.page.get_by_role("button", name="Tentar este arquivo novamente")).to_have_count(0)
    case.close()


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        check_recovery(browser)
        check_identity(browser)
        check_uncertain_edit(browser)
        check_limits(browser)
        browser.close()
    print("Conversion recovery passed, including uncertain writes and owner changes.")


if __name__ == "__main__":
    main()
