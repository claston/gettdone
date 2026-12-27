"""Browser regression for selection, batch review and downloaded financial content."""
import csv
import hashlib
import os
import re
import sys
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlparse

from openpyxl import load_workbook
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000"
FAILURE = "Confira as datas e os valores no PDF original."
OWNER = {"anonymous_fingerprint": "synthetic-transition"}


def check_exports(page, marker, credit):
    from tests.test_ofx_identity import NOVEMBER_BRL_V2

    expect(page.locator("#kpis")).to_contain_text(f"{credit + 200:.2f}".replace(".", ","))
    expected = [credit, -120.30, -9.90, -9.90, 200, -75.40]
    for fmt in ("ofx", "csv", "excel"):
        button = page.locator(f"#download-{fmt}-btn")
        expect(button).to_be_enabled()
        with page.expect_download() as event:
            button.click()
        raw = event.value.path().read_bytes()
        if fmt == "ofx":
            text = raw.decode("cp1252")
            assert re.findall(r"<MEMO>([^\r\n<]+)", text)[0] == "PIX RECEBIDO " + marker
            ids = re.findall(r"<FITID>([^\r\n<]+)", text)
            assert len(set(ids)) == 6 and ids[1:] == NOVEMBER_BRL_V2[1:]
            assert (ids[0] == NOVEMBER_BRL_V2[0]) == (marker == "ALFA")
            assert re.findall(r"<BALAMT>([^\r\n<]+)", text) == [f"{credit + 984.50:.2f}"]
            amounts = list(map(float, re.findall(r"<TRNAMT>([^\r\n<]+)", text)))
        elif fmt == "csv":
            rows = list(csv.DictReader(StringIO(raw.decode("utf-8-sig"))))
            assert rows[0]["description"] == "PIX RECEBIDO " + marker
            amounts = [float(row["amount"]) for row in rows]
        else:
            rows = list(load_workbook(BytesIO(raw), data_only=True)["Conversao"].values)[1:]
            assert rows[0][1] == "PIX RECEBIDO " + marker
            amounts = [(row[2] or 0) - (row[3] or 0) for row in rows]
        assert amounts == expected, (fmt, amounts)


def no_result(page):
    for section in ("review", "download"):
        expect(page.locator(f"#{section}-section")).to_be_hidden()
    for fmt in ("ofx", "csv", "excel"):
        expect(page.locator(f"#download-{fmt}-btn")).to_be_disabled()
    expect(page.locator("#review-rows tr")).to_have_count(0)
    assert not page.evaluate("Object.keys(sessionStorage).some(k => k.includes('convert_view_state'))")


class Journey:
    """Simulate session and orchestration only. Use local HTTP for PDF, edits and reports."""

    def __init__(self, page, client, plan, direct, limit):
        self.page, self.client = page, client
        self.plan, self.direct, self.limit = plan, direct, limit
        self.results = {}
        self.jobs = []
        self.batch = 0
        self.hold = None
        self.lose_retry = False
        self.lose_edit = False
        self.late_receipt = None
        self.retries = 0
        self.pending = []
        self.downloads = []
        self.errors = []
        page.on("pageerror", lambda error: self.errors.append(str(error)))
        page.on("download", lambda item: self.downloads.append(item))
        page.route("**/*", self.route)

    def open(self):
        self.page.goto(BASE + "/ofx-convert.html")
        expect(self.page.locator("#choose-file-btn")).to_have_text("Escolher PDFs" if self.limit > 1 else "Escolher PDF")
        cookies = self.page.get_by_role("button", name="Recusar opcionais")
        if cookies.is_visible():
            cookies.click()

    def convert(self, name, raw):
        if (name, raw) in self.results:
            return self.results[name, raw]
        response = self.client.post("/convert", data=OWNER, files={"file": (name, raw, "application/pdf")})
        assert response.status_code == 200, response.text
        self.results[name, raw] = {**response.json(), "identity_type": "user" if self.plan else "anonymous"}
        return self.results[name, raw]

    def route(self, route):
        req = route.request
        url = urlparse(req.url)
        path = url.path
        if not req.url.startswith(BASE + "/"):
            return route.abort()
        if req.resource_type not in ("fetch", "xhr"):
            asset = ROOT / "frontend" / path.lstrip("/")
            return route.fulfill(path=asset) if asset.is_file() else route.abort()
        if self.hold and self.hold in path:
            self.pending.append(route)
            self.hold = None
            return
        if path == "/auth/session/conversion":
            return route.fulfill(json={"identity_type": "user" if self.plan else "anonymous", "binding": "a" * 32})
        if path == "/auth/me":
            return route.fulfill(status=200 if self.plan else 401, json={
                "email": "test@example.invalid", "plan_code": self.plan,
                "quota_mode": "pages" if self.plan not in (None, "free") else "conversion",
                "quota_limit": 100, "quota_remaining": 90,
            })
        if path == "/auth/session/refresh":
            return route.fulfill(status=401, json={})
        if path == "/api/conversion-runtime":
            return route.fulfill(json={"direct_batch_enabled": self.direct, "batch_max_files": self.limit})
        if path == "/api/conversions/upload":
            raw = next(data for data in self.sources if data in req.post_data_buffer)
            if raw == self.invalid:
                return route.fulfill(status=400, json={"detail": FAILURE})
            return route.fulfill(json=self.convert("single.pdf", raw))
        if path == "/api/conversion-batches":
            self.batch += 1
            self.jobs = []
            uploads = []
            for i, item in enumerate(req.post_data_json["files"]):
                raw = next(data for data in self.sources if hashlib.sha256(data).hexdigest() == item["sha256_hex"])
                job = {"job_id": f"job-{i}", "filename": item["filename"]}
                if raw == self.invalid or item["filename"] == "retry.pdf":
                    job.update(status="failed", error_code="InvalidFileContentError", error_message=FAILURE)
                else:
                    job.update(status="completed", result=self.convert(item["filename"], raw))
                self.jobs.append(job)
                uploads.append({"job_id": job["job_id"], "url": f"{BASE}/upload/{i}"})
            return route.fulfill(json={"batch_id": str(self.batch), "uploads": uploads})
        if path.endswith("/retry"):
            assert path.endswith(f"/{self.batch}/jobs/{self.jobs[-1]['job_id']}/retry")
            self.jobs[-1].update(status="completed", result=self.convert("retry.pdf", self.sources[1]))
            self.retries += 1
            if self.lose_retry:
                return route.abort()
        if path.startswith("/api/conversion-batches/"):
            failed = sum(job["status"] == "failed" for job in self.jobs)
            status = "failed" if failed == len(self.jobs) else "completed_with_errors" if failed else "completed"
            return route.fulfill(json={"batch_id": str(self.batch), "status": status, "jobs": self.jobs[::-1]})
        if path.startswith("/convert-report/"):
            if req.method == "HEAD":
                return route.fulfill(status=204)
            response = self.client.get(path, params={**OWNER, "format": parse_qs(url.query)["format"][0]})
            assert response.status_code == 200
            return route.fulfill(body=response.content, content_type=response.headers["content-type"])
        if path.startswith("/convert-edits/"):
            if "/operations/" in path:
                assert path.endswith("/" + self.late_receipt)
                if self.lose_edit:
                    self.lose_edit = False
                    return route.fulfill(status=503, json={})
                receipt = self.client.get(path, params=OWNER)
                assert receipt.status_code == 200
                return route.fulfill(json=receipt.json())
            changes = req.post_data_json
            if self.direct:
                assert changes.pop("batch_id") == str(self.batch)
                assert changes.pop("job_id") in {job["job_id"] for job in self.jobs}
            response = self.client.post(path, params=OWNER, json=changes)
            assert response.status_code == 200, response.text
            if self.direct:
                job_id = req.post_data_json["job_id"]
                job = next(item for item in self.jobs if item["job_id"] == job_id)
                job["result"]["analysis"].update(response.json())
            if self.lose_edit:
                self.late_receipt = changes["operation_id"]
                return route.abort()
            return route.fulfill(json=response.json())
        route.fulfill(json={"items": []})

    def select(self, *indices):
        files = [{"name": ("recusado" if i == 2 else "retry" if i == 3 else "extrato") + ".pdf",
                  "mimeType": "application/pdf", "buffer": self.sources[1 if i == 3 else i]} for i in indices]
        with self.page.expect_file_chooser() as event:
            self.page.locator("#choose-file-btn").press("Enter")
        event.value.set_files(files)
        expect(self.page.locator("#convert-btn")).to_be_focused()

    def release(self):
        assert len(self.pending) == 1
        route = self.pending.pop()
        with self.page.expect_request_finished(lambda req: req.url == route.request.url):
            self.route(route)
        self.page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")


def exercise(journey):
    page = journey.page
    journey.open()
    convert = page.locator("#convert-btn")
    rows = page.locator("#review-rows")
    panel = page.locator("#batch-results-panel")
    journey.select(0)
    convert.click()
    expect(rows).to_contain_text("ALFA", timeout=30000)
    check_exports(page, "ALFA", 350.50)
    journey.select(2)
    no_result(page)
    expect(panel).to_be_hidden()
    convert.click()
    expect(page.get_by_text(FAILURE, exact=True)).to_have_count(1)
    no_result(page)
    page.reload()
    expect(page.locator("#choose-file-btn")).to_have_text("Escolher PDFs" if journey.limit > 1 else "Escolher PDF")
    no_result(page)
    journey.select(1)
    convert.click()
    expect(rows).to_contain_text("DELTA")
    check_exports(page, "DELTA", 450.50)
    page.locator("#clear-file-btn").click()
    no_result(page)
    expect(panel).to_be_hidden()
    if journey.limit > 1:
        journey.select(0, 1, 3)
        convert.click()
        expect(rows).to_contain_text("ALFA")
        expect(panel).to_contain_text(FAILURE)
        review = panel.get_by_role("button", name="Revisar")
        expect(review).to_have_count(2)
        expect(page.locator("#review-title")).to_contain_text("1 de 3 · extrato.pdf")
        journey.hold = "/auth/session/conversion"
        with page.expect_request("**/auth/session/conversion"):
            review.last.click()
        with page.expect_response("**/auth/session/conversion"):
            review.first.click()
        journey.release()
        expect(rows).to_contain_text("ALFA")
        journey.hold = "/convert-edits/"
        rows.locator(".row-actions-menu summary").first.click()
        with page.expect_request("**/convert-edits/**"):
            page.get_by_role("button", name="Apagar linha").first.click()
        expect(review.last).to_be_disabled()
        expect(page.locator("#download-csv-btn")).to_be_disabled()
        journey.release()
        expect(rows.locator(".row-deleted")).to_have_count(1)
        review.last.click()
        expect(rows).to_contain_text("DELTA")
        expect(page.locator("#download-title")).to_contain_text("2 de 3 · extrato.pdf")
        review.first.click()
        expect(rows.locator(".row-deleted")).to_have_count(1)
        expect(page.locator("#kpis")).to_contain_text("200,00")
        page.get_by_role("button", name="Voltar para valor original").first.click()
        expect(rows.locator(".row-deleted")).to_have_count(0)
        check_exports(page, "ALFA", 350.50)
        journey.hold = "/convert-report/"
        count = len(journey.downloads)
        with page.expect_request("**/convert-report/**"):
            page.locator("#download-csv-btn").click()
        review.nth(1).click()
        expect(rows).to_contain_text("DELTA")
        journey.release()
        assert len(journey.downloads) == count
        check_exports(page, "DELTA", 450.50)
        review.first.click()
        expect(rows).to_contain_text("ALFA")
        panel.get_by_role("button", name="Tentar este arquivo novamente").click()
        expect(review).to_have_count(3)
        expect(rows).to_contain_text("ALFA")
        check_exports(page, "ALFA", 350.50)
        review.last.click()
        check_exports(page, "DELTA", 450.50)
        journey.hold = "/api/conversion-batches"
        with page.expect_request("**/api/conversion-batches"):
            convert.click()
        no_result(page)
        expect(convert).to_be_disabled()
        # Force a change while the chooser is disabled, as with a delayed native selection.
        page.locator("#file-input").set_input_files({
            "name": "outro.pdf", "mimeType": "application/pdf", "buffer": journey.invalid})
        journey.release()
        no_result(page)
        expect(panel).to_be_hidden()
        expect(page.locator("#dropzone-file-meta")).to_contain_text("outro.pdf")
        # A saved edit must survive an unrelated retry with a lost response, even on reload.
        journey.select(0, 1, 3)
        convert.click()
        expect(rows).to_contain_text("ALFA")
        rows.locator(".row-actions-menu summary").first.click()
        page.get_by_role("button", name="Apagar linha").first.click()
        expect(rows.locator(".row-deleted")).to_have_count(1)
        journey.lose_retry = True
        panel.get_by_role("button", name="Tentar este arquivo novamente").click()
        expect(convert).to_have_text("Consultar andamento")
        page.reload()
        expect(convert).to_have_text("Consultar andamento")
        expect(rows.locator(".row-deleted")).to_have_count(1)
        convert.click()
        expect(review).to_have_count(3)
        review.last.click()
        expect(rows).to_contain_text("DELTA")
        review.first.click()
        expect(rows.locator(".row-deleted")).to_have_count(1)
        expect(page.locator("#kpis")).to_contain_text("200,00")
        assert journey.retries == 2
        journey.lose_edit = True
        page.locator("#add-row-btn").click()
        editor = page.get_by_role("dialog", name="Novo lançamento")
        editor.locator("#edit-transaction-date").fill("2023-11-06")
        editor.locator("#edit-transaction-description").fill("Ajuste fictício")
        editor.locator("#edit-transaction-credit").fill("15,00")
        save = editor.get_by_role("button", name="Salvar edição")
        save.click()
        expect(editor).to_contain_text("Não foi possível confirmar")
        page.reload()
        expect(editor.locator("#edit-transaction-description")).to_have_value("Ajuste fictício")
        save.click()
        expect(editor).to_be_hidden()
        inserted = rows.locator("tr").filter(has_text="Ajuste fictício")
        expect(inserted).to_have_count(1)
        inserted.locator(".row-actions-menu summary").click()
        inserted.get_by_role("button", name="Apagar linha").click()
        inserted.get_by_role("button", name="Voltar para valor original").click()
        expect(inserted.get_by_role("button", name="Editar linha")).to_be_enabled()
    else:
        journey.select(0)
        journey.hold = "/api/conversion-batches/" if journey.direct else "/api/conversions/upload"
        with page.expect_request("**" + journey.hold + "**"):
            convert.click()
        page.locator("#file-input").set_input_files({
            "name": "extrato.pdf", "mimeType": "application/pdf", "buffer": journey.sources[1]})
        journey.release()
        no_result(page)
        expect(convert).to_be_enabled()
    assert not journey.errors, journey.errors


def main():
    sys.path.insert(0, str(ROOT / "backend"))
    os.environ.update(TEXTRACT_ENABLED="false", PDF_OCR_ENABLED="false")
    from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
    from tests.ocr_conversion_http_helpers import public_client
    from tests.test_grouped_balance_controls import ORIGINAL, variant

    delta = variant(closing="1.435,00", replace={"PIX RECEBIDO ALFA": "PIX RECEBIDO DELTA", "350,50": "450,50"})
    invalid = generate_native_text_pdf((("Documento sintético sem lançamentos",),))
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for plan, direct, limit, width in [
            ("profissional", True, 4, 320), (None, False, 1, 1366),
            ("free", True, 1, 390), ("equipe", True, 1, 1366),
        ]:
            with TemporaryDirectory() as tmp, public_client(Path(tmp)) as client:
                page = browser.new_page(viewport={"width": width, "height": 820})
                journey = Journey(page, client, plan, direct, limit)
                journey.sources = (ORIGINAL, delta, invalid)
                journey.invalid = invalid
                exercise(journey)
                page.close()
                print(f"Conversion transitions passed ({plan or 'anonymous'}, {width}px)")
        browser.close()


if __name__ == "__main__":
    main()
