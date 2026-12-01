"""Upload multiple documents through the real preview interface, without mocks."""
import json
from pathlib import Path
from uuid import uuid4

import psycopg
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    manifest = json.loads((ROOT / "tmp/pro-work-preview/runtime/manifest.json").read_text(encoding="utf-8"))
    schema = manifest["schema"]
    assert schema.startswith("ofx69_test_") and len(schema) == 43
    output = ROOT / "tmp/pro-work-preview/evidence"
    output.mkdir(parents=True, exist_ok=True)
    prefix = "envio-navegador-" + uuid4().hex[:6]
    names = [f"{prefix}-{index}.csv" for index in range(2)]

    def financial():
        with psycopg.connect("postgresql://ofxv2@127.0.0.1:55439/ofx69_test") as conn:
            return conn.execute(f'''SELECT m.id,m.version,m.amount,m.description FROM "{schema}".bank_movements m
                JOIN "{schema}".canonical_analysis_lifecycle l ON l.analysis_id=m.analysis_id
                WHERE l.state IN ('accepted','legacy_accepted') ORDER BY m.id''').fetchall()

    before = financial()
    with sync_playwright() as playwright:
        expect.set_options(timeout=90000)
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_navigation_timeout(120000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        print("Opening work queue", flush=True)
        page.goto("http://127.0.0.1:3196/work")
        page.get_by_label("E-mail", exact=True).fill(manifest["email"])
        page.get_by_label("Senha", exact=True).fill(manifest["password"])
        page.get_by_role("button", name="Entrar", exact=True).click()
        expect(page.get_by_role("heading", name="Trabalho", exact=True)).to_be_visible()
        if page.get_by_role("button", name="Recusar opcionais", exact=True).is_visible():
            page.get_by_role("button", name="Recusar opcionais", exact=True).click()
        page.get_by_role("link", name="Enviar documentos", exact=True).click()
        page.get_by_label("Selecionar arquivos", exact=True).set_input_files([
            {"name": name, "mimeType": "text/csv", "buffer": f"date,description,amount\n2026-11-26,Envio {name},25.00\n".encode()}
            for name in names
        ])
        page.screenshot(path=str(output / "work-upload.png"))
        print("Submitting two files", flush=True)
        with page.expect_response(lambda r: r.url.endswith("/submit") and r.request.method == "POST", timeout=180000) as submitted:
            page.get_by_role("button", name="Criar lote", exact=True).click()
        assert submitted.value.status == 202, submitted.value.text()
        print("Conversion completed", flush=True)
        # The form consumes only the submit status before navigating. Inspect the
        # durable result independently of response-body lifetime during navigation.
        with psycopg.connect("postgresql://ofxv2@127.0.0.1:55439/ofx69_test") as conn:
            jobs = conn.execute(f'''SELECT j.status,l.state FROM "{schema}".conversion_jobs j
                JOIN "{schema}".canonical_analysis_lifecycle l ON l.analysis_id=j.result_analysis_id
                WHERE j.document->>'filename'=ANY(%s)''', (names,)).fetchall()
        assert len(jobs) == 2 and all(job == ("completed", "prepared") for job in jobs), jobs
        page.wait_for_url("**/review/**", timeout=60000)
        page.goto("http://127.0.0.1:3196/work?q=" + prefix)
        print("Finding uploaded files in work queue", flush=True)
        for name in names:
            expect(page.get_by_label("Selecionar " + name, exact=True)).to_be_visible()
        expect(page.locator("tbody tr")).to_have_count(2)
        page.screenshot(path=str(output / "work-upload-results.png"))
        assert financial() == before
        assert not errors, errors
        print("Upload and financial independence verified", flush=True)
        browser.close()
    result = {"status": "passed", "uploaded_documents": 2, "converted_documents": 2,
              "financial_unchanged": True, "mocked_requests": 0, "browser_errors": errors}
    (output / "upload-results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
