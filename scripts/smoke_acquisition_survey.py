"""Survey acceptance in the actual converters/admin, using intercepted synthetic data only."""

import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect, sync_playwright
from smoke_conversion_feedback import conversion

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.application.acquisition_survey import QUESTIONS  # noqa: E402

BASE = "http://127.0.0.1:8099"
OUTPUT = ROOT / "tmp/acquisition-survey-preview"
ANSWERS = {"role": "accounting", "task": "import", "frequency": "weekly", "alternative": "manual", "source": "search"}


def serve_file(route, source):
    mime = {".js": "application/javascript", ".css": "text/css", ".html": "text/html"}.get(source.suffix, "image/png")
    route.fulfill(body=source.read_bytes(), content_type=mime)


def check_converter(browser, width, filename, identity="anonymous"):
    page = browser.new_page(viewport={"width": width, "height": 960})
    errors, writes, events = [], [], []
    scenario = {"fail": False, "unavailable": False, "dismissed": False, "answers": {}}
    user = {"email": "synthetic@example.invalid", "name": "Synthetic", "plan_code": "free",
            "quota_mode": "conversion", "quota_remaining": 2, "quota_limit": 3}
    if identity == "paid":
        user.update(plan_code="essencial", quota_mode="pages")
    page.on("pageerror", lambda error: errors.append(str(error)))

    def route(request):
        path = urlparse(request.request.url).path
        source = ROOT / "frontend" / path.lstrip("/")
        if source.is_file():
            serve_file(request, source)
        elif path == "/auth/session/conversion":
            request.fulfill(json={"identity_type": "anonymous" if identity == "anonymous" else "user", "binding": "a" * 32})
        elif path == "/auth/me":
            request.fulfill(status=401 if identity == "anonymous" else 200, json={} if identity == "anonymous" else user)
        elif path == "/auth/session/refresh":
            request.fulfill(status=401, json={})
        elif path == "/auth/anonymous-session":
            request.fulfill(json={"identity_type": "anonymous"})
        elif path == "/api/conversion-runtime":
            request.fulfill(json={"direct_batch_enabled": True, "batch_max_files": 1})
        elif path == "/api/conversion-batches":
            request.fulfill(json={"batch_id": "synthetic", "uploads": [{"job_id": "one", "url": BASE + "/upload-mock"}]})
        elif path == "/upload-mock" or path.endswith("/submit"):
            request.fulfill(json={})
        elif path == "/api/conversion-batches/synthetic":
            result = conversion("an_research")
            result["quota_mode"] = user["quota_mode"]
            request.fulfill(json={"batch_id": "synthetic", "status": "completed", "jobs": [{"job_id": "one", "filename": "synthetic.pdf", "status": "completed", "result": result}]})
        elif path.startswith("/acquisition-survey/"):
            if scenario["unavailable"]:
                request.fulfill(status=503, json={})
                return
            if request.request.method == "PUT":
                update = request.request.post_data_json
                writes.append(update)
                if scenario["fail"] and update.get("answers"):
                    scenario["fail"] = False
                    request.fulfill(status=503, json={})
                    return
                scenario["answers"].update(update.get("answers", {}))
                scenario["dismissed"] |= update.get("dismissed", False)
            request.fulfill(json={"eligible": True, "survey_id": "acquisition_v1", "questions": QUESTIONS,
                                 "answers": scenario["answers"], "complete": len(scenario["answers"]) == 5,
                                 "dismissed": scenario["dismissed"]})
        elif path == "/telemetry/events":
            events.append(request.request.post_data_json)
            request.fulfill(status=202, body="")
        elif path.startswith("/conversion-feedback/"):
            events.append({"legacy_survey": True})
            request.fulfill(json={"answer": None})
        elif path.startswith("/convert-edits/"):
            request.fulfill(json={"updated_at": "2026-12-13T15:00:00Z"})
        elif path.startswith("/convert-report/") and request.request.method == "HEAD":
            request.fulfill(status=204)
        elif path.startswith("/convert-report/"):
            request.fulfill(body="OFXHEADER:100\n", content_type="application/x-ofx")
        elif path == "/banks":
            request.fulfill(json={"items": []})
        else:
            request.fulfill(status=404, body="")

    page.route("**/*", route)
    page.goto(f"{BASE}/{filename}")
    if page.locator("#privacy-deny").is_visible():
        page.locator("#privacy-deny").click()
    page.locator("#file-input").set_input_files({"name": "synthetic.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4 synthetic"})
    page.locator("#convert-btn").click()
    download = page.locator("#download-ofx-btn, #download-report-btn").first
    expect(download).to_be_enabled()
    survey = page.locator("#acquisition-survey")
    expect(page.locator("#course-promotion")).not_to_be_visible()
    if identity == "paid":
        expect(survey).not_to_be_visible()
        assert writes == []
    else:
        expect(survey).to_be_visible()
        with page.expect_download():
            download.click()
        survey.get_by_role("button", name="Responder à pesquisa").click()
        survey.get_by_role("button", name="Continuar", exact=True).click()
        expect(survey.get_by_role("status")).to_contain_text("Selecione")
        scenario["fail"] = True
        survey.get_by_role("combobox").select_option("accounting")
        survey.get_by_role("button", name="Continuar", exact=True).click()
        expect(survey.get_by_role("status")).to_contain_text("Não foi possível salvar")
        expect(download).to_be_enabled()
        survey.get_by_role("button", name="Continuar", exact=True).click()
        expect(survey).to_contain_text("Pergunta 2 de 5")
        page.reload()
        survey.get_by_role("button", name="Responder à pesquisa").click()
        expect(survey).to_contain_text("Pergunta 2 de 5")
        survey.get_by_role("button", name="Voltar", exact=True).click()
        expect(survey.get_by_role("combobox")).to_have_value("accounting")
        survey.screenshot(path=str(OUTPUT / f"survey-{filename}-{width}-{identity}.png"))
        survey.get_by_role("button", name="Continuar", exact=True).click()
        for field in ("task", "frequency", "alternative", "source"):
            survey.get_by_role("combobox").select_option(ANSWERS[field])
            survey.get_by_role("button", name="Concluir pesquisa" if field == "source" else "Continuar", exact=True).click()
        expect(survey.get_by_role("status")).to_contain_text("Obrigado")
        assert scenario["answers"] == ANSWERS
        assert not events, events
        page.reload()
        expect(download).to_be_enabled()
        expect(survey).not_to_be_visible()
        # A new synthetic participant may decline; the choice survives a reload.
        scenario["answers"] = {}
        page.reload()
        survey.get_by_role("button", name="Não quero responder").click()
        expect(survey).not_to_be_visible()
        page.reload()
        expect(download).to_be_enabled()
        expect(survey).not_to_be_visible()
        scenario.update(dismissed=False, unavailable=True)
        page.reload()
        expect(download).to_be_enabled()
        expect(survey).not_to_be_visible()
        with page.expect_download():
            download.click()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Horizontal overflow"
    expect(page.locator("#menu-toggle")).to_be_visible() if width < 768 else expect(page.locator("#menu-toggle")).to_be_hidden()
    assert not errors, errors
    print(json.dumps({"converter": filename, "width": width, "identity": identity, "errors": errors}))
    page.close()


def check_admin(browser, width):
    page = browser.new_page(viewport={"width": width, "height": 960})
    queries, errors = [], []
    scenario = {"fail": False}
    page.on("pageerror", lambda error: errors.append(str(error)))

    def route(request):
        parsed = urlparse(request.request.url)
        source = ROOT / "frontend" / parsed.path.lstrip("/")
        if source.is_file():
            serve_file(request, source)
        elif parsed.path == "/admin/me":
            request.fulfill(json={"is_admin": True})
        elif parsed.path == "/admin/dashboard/overview":
            request.fulfill(json={"summary": {}, "checkout_funnel": {}, "commercial_interest": []})
        elif parsed.path == "/admin/acquisition-survey":
            queries.append(parse_qs(parsed.query))
            questions = [{**q, "answered": 1, "options": [{**o, "count": int(o["value"] == ANSWERS[q["id"]])}
                                                         for o in q["options"]]} for q in QUESTIONS]
            request.fulfill(status=503 if scenario["fail"] else 200, json={
                "survey_id": "acquisition_v1", "exposed": 3, "started": 2, "completed": 1, "dismissed": 1,
                "questions": questions, "segments": [{**ANSWERS, "count": 1}], "segment_limit": 30})
        elif parsed.path == "/admin/auth/logout":
            request.fulfill(json={})
        else:
            request.fulfill(status=404, body="")

    page.route("**/*", route)
    page.goto(f"{BASE}/admin.html")
    container = page.locator("#dashboard-acquisition")
    expect(container).to_contain_text("Concluídas: 1")
    expect(container.locator("tbody tr")).to_have_count(1)
    expect(container.locator("tbody")).to_contain_text("Toda semana")
    page.locator("#dashboard-period").select_option("7")
    page.locator("#dashboard-identity-type").select_option("registered")
    expect(container).to_contain_text("Concluídas: 1")
    assert queries[-1] == {"days": ["7"], "identity_type": ["registered"]}
    container.screenshot(path=str(OUTPUT / f"admin-{width}.png"))
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Admin horizontal overflow"
    scenario["fail"] = True
    page.locator("#dashboard-refresh-btn").click()
    expect(container).to_contain_text("Não foi possível carregar")
    expect(container.locator("tbody tr")).to_have_count(0)
    page.locator("#admin-logout-btn").click()
    expect(container).to_be_empty()
    assert not errors, errors
    print(json.dumps({"admin_width": width, "errors": errors}))
    page.close()


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            for width in (1440, 390):
                for filename in ("ofx-convert.html", "converter-pdf-para-ofx.html", "converter-pdf-para-excel.html"):
                    check_converter(browser, width, filename)
                check_admin(browser, width)
            check_converter(browser, 390, "ofx-convert.html", "registered")
            check_converter(browser, 390, "ofx-convert.html", "paid")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
