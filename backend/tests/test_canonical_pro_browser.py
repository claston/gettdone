"""Two real browser editors -> real HTTP -> disposable PostgreSQL + private objects.

Run against a local PRO production build using OFX70_BROWSER_URL. The route
bridge only supplies the test owner's bearer token and forwards to live HTTP;
it does not fabricate API responses or SQL/storage outcomes.
"""
import json
import os
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from test_canonical_movements_postgres import enroll
from test_canonical_pro import database as canonical_database
from test_canonical_pro import enable

BROWSER_URL = os.getenv("OFX70_BROWSER_URL")
pytestmark = pytest.mark.skipif(not BROWSER_URL, reason="Requires running local PRO build (OFX70_BROWSER_URL)")


@pytest.fixture
def database(tmp_path):
    yield from canonical_database.__wrapped__(tmp_path)


def test_two_editors_compare_reapply_and_refresh(database, tmp_path, monkeypatch):
    from playwright.sync_api import expect, sync_playwright

    from app.adapters.conversion.canonical_artifacts import LocalCanonicalObjects
    from app.application import ReportService, TempAnalysisStorage
    from app.application.canonical_pro import CanonicalProService
    from app.application.conversion.conversion_runtime_config import ConversionRuntimeConfig
    from app.dependencies import get_access_control_service, get_conversion_batch_service, get_conversion_runtime_config, get_report_service
    from app.main import app
    from app.routers import canonical_pro
    from tests.test_convert_edits_http_real_api import _run_http_server

    repository, scope, content, _, batches, _ = database
    # CSV makes this test independent of PDF rendering/OCR, which have their own gates.
    content["file_type"] = "csv"
    batches.update_analysis(scope.job_id, analysis=content)
    enroll(database, content)
    enable(database)
    service = CanonicalProService(repository, LocalCanonicalObjects(tmp_path / "objects"))
    storage = TempAnalysisStorage(tmp_path / "legacy")
    path = storage.root_dir / scope.analysis_id / "analysis.json"
    path.parent.mkdir()
    path.write_text(json.dumps(content), encoding="utf-8")
    storage.fence_canonical_analysis(scope.analysis_id)
    monkeypatch.setattr(canonical_pro, "get_canonical_pro_service", lambda: service)
    def configure(_):
        app.dependency_overrides[get_access_control_service] = lambda: repository.test_access
        app.dependency_overrides[get_report_service] = lambda: ReportService(storage)
        app.dependency_overrides[get_conversion_batch_service] = lambda: SimpleNamespace(repository=batches)
        app.dependency_overrides[get_conversion_runtime_config] = lambda: ConversionRuntimeConfig.from_mapping(
            {"CONVERSION_ARCHITECTURE_MODE": "async_aws"})
    with _run_http_server(configure) as api, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1500, "height": 1000})
        first, second = context.new_page(), context.new_page()
        delayed = []
        hold = True
        errors = []
        def forward(route):
            parsed = urlsplit(route.request.url)
            if parsed.path.startswith(("/api/", "/auth/", "/convert-", "/telemetry/")):
                response = route.fetch(url=api + parsed.path + ("?" + parsed.query if parsed.query else ""),
                    headers={**route.request.headers, "Authorization": f"Bearer {repository.test_user.token}",
                             "Origin": "http://localhost:3000", "X-OFX-Pro-Client": "web"})
                route.fulfill(response=response)
            else:
                route.continue_()
        def second_route(route):
            if hold and "/api/pro/convert-edits/" in route.request.url and route.request.method == "POST":
                delayed.append(route)
            else:
                forward(route)
        first.route("**/*", forward)
        second.route("**/*", second_route)
        for page in (first, second):
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"{BROWSER_URL}/review/{batches.get(scope.job_id).job.batch_id}/{scope.job_id}")
            if page is first:
                page.get_by_role("button", name="Recusar opcionais", exact=True).click()
                expect(page.locator("#privacy-consent-banner")).to_be_hidden()
            expect(page.get_by_role("table", name="Lançamentos extraídos")).to_be_visible(timeout=60000)
        local = second.locator("tr[data-transaction-id='stable'] input").nth(1)
        remote = first.locator("tr[data-transaction-id='stable'] input").nth(1)
        local.fill("Rascunho do segundo editor")
        local.press("Tab")
        second.wait_for_timeout(900)
        assert delayed
        remote.fill("Confirmado pelo primeiro editor")
        remote.press("Tab")
        expect(first.get_by_text("Salvo", exact=True)).to_be_visible(timeout=15000)
        assert repository.read(scope)["version"] == 2
        hold = False
        for route in delayed:
            forward(route)
        expect(second.get_by_role("button", name="Comparar revisão e rascunho")).to_be_visible(timeout=15000)
        expect(local).to_have_value("Rascunho do segundo editor")
        second.get_by_role("button", name="Comparar revisão e rascunho").click()
        dialog = second.get_by_role("dialog", name="Comparar revisão")
        expect(dialog).to_be_visible()
        expect(dialog).to_contain_text("Confirmado pelo primeiro editor")
        expect(dialog).to_contain_text("Rascunho do segundo editor")
        dialog.get_by_role("button", name="Reaplicar minhas alterações").click()
        expect(second.get_by_text("Salvo", exact=True)).to_be_visible(timeout=15000)
        assert repository.read(scope)["version"] == 3
        first.reload()
        expect(remote).to_have_value("Rascunho do segundo editor", timeout=15000)
        assert not errors, errors
        browser.close()


def _supporting_document(database, originals, kind, filename, text):
    from copy import deepcopy
    from hashlib import sha256

    from psycopg.types.json import Jsonb
    from test_financial_center import add_document

    from app.application.document_evidence import parse_evidence_pages
    from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf

    repo = database[0]
    original = generate_native_text_pdf((tuple(text.splitlines()),))
    originals[filename] = SimpleNamespace(raw_bytes=original, filename=filename)
    job, analysis = add_document(
        database, suffix=kind, rows=[], financial_import=True, digest=sha256(original).hexdigest()
    )
    # Use the same document contract as conversion, including its export policy.
    evidence = parse_evidence_pages([text], document_type=kind)
    assert evidence["observations"] and evidence["export"]["available_formats"]
    content = dict(deepcopy(analysis), document_type=kind, financial_document=evidence)
    with repo._connect() as conn:
        conn.execute(
            f"UPDATE {repo.p}conversion_jobs SET result_payload=%s, document=document || %s WHERE job_id=%s",
            (Jsonb({"analysis": content}), Jsonb({"filename": filename, "file_type": "pdf"}), job.job.job_id),
        )
    return job.job.job_id


def _conference_client():
    """Run the checked-in client independently of the retired conference panel."""
    import subprocess
    from pathlib import Path

    script = """
    const ts = require("typescript"), fs = require("fs");
    console.log("(() => { const process = {env: {NEXT_PUBLIC_API_URL: '/'}};");
    console.log("const modules = {}; const require = name => modules[name];");
    for (const name of ["pro-session-cache", "pro-api-client", "document-conference-service"]) {
      const source = fs.readFileSync("src/data/" + name + ".ts", "utf8");
      const {outputText} = ts.transpileModule(source, {
        compilerOptions: {target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS}
      });
      console.log("((exports) => {" + outputText + "})(modules['./" + name + "'] = {});");
    }
    console.log("window.conference = modules['./document-conference-service'].conferenceService; })()");
    """
    return subprocess.check_output(
        ["node", "-e", script], cwd=Path(__file__).resolve().parents[2] / "pro", encoding="utf8"
    )


def _verify_document_links(page, client_id, movement, receipt, invoice, repo, scope, before):
    bundle = _conference_client()
    ids = [client_id, movement]

    def links():
        result = page.evaluate(
            "([c, m]) => window.conference.links(c, m, new AbortController().signal)", ids
        )
        assert not result["partial"] and result["unavailable_links"] == 0
        assert all(link["state"] == "confirmed" for link in result["links"])
        return {link["document"]["job_id"]: link["id"] for link in result["links"]}

    page.evaluate(bundle)
    assert links() == {}
    confirmed = {}
    for job in (receipt, invoice):
        result = page.evaluate("""async ([client, movement, job]) => {
            const api = window.conference, signal = new AbortController().signal;
            const evidence = await api.document(client, job, signal);
            if (evidence.job_id !== job) throw Error("Wrong document");
            return api.confirm(client, movement, {
                job_id: job, source: evidence.source, movement_version: 1, operation_id: "confirm-" + job
            }, signal);
        }""", [*ids, job])
        assert result["version"] == 1
        confirmed[job] = result["id"]
        assert links() == confirmed
    page.reload()
    page.evaluate(bundle)
    assert links() == confirmed
    assert repo.read(scope) == before
    result = page.evaluate("""([client, movement, link]) => window.conference.undo(
        client, movement, link, {expected_version: 1, operation_id: "undo-link"}, new AbortController().signal
    )""", [*ids, confirmed.pop(receipt)])
    assert result["version"] == 2
    assert links() == confirmed
    page.reload()
    page.evaluate(bundle)
    assert links() == confirmed
    assert repo.read(scope) == before


def test_document_review_and_links_preserve_statement(database, tmp_path, monkeypatch):
    from playwright.sync_api import expect, sync_playwright
    from test_financial_center import adopt

    from app.adapters.conversion.canonical_artifacts import LocalCanonicalObjects
    from app.application import ReportService, TempAnalysisStorage
    from app.application.canonical_pro import CanonicalProService
    from app.application.conversion.conversion_runtime_config import ConversionRuntimeConfig
    from app.dependencies import (
        get_access_control_service,
        get_async_conversion_report_service,
        get_conversion_batch_document_store,
        get_conversion_batch_service,
        get_conversion_runtime_config,
        get_report_service,
    )
    from app.main import app
    from app.routers import canonical_pro, document_preparation, financial_center, financial_incorporations
    from tests.test_convert_edits_http_real_api import _run_http_server

    repo, scope, _, _, batches, _ = database
    initial, _ = adopt(database)
    movement = initial["movement_ids"]["stable"]
    originals = {}
    receipt = _supporting_document(
        database, originals, "bank_receipt", "comprovante-exemplo.pdf",
        "COMPROVANTE PIX TRANSFERENCIA\n01 abr. 2026, via SISPag\n"
        "valor da transferencia R$ 10,00\nautenticacao do comprovante ABC123",
    )
    invoice = _supporting_document(
        database, originals, "fiscal_invoice", "nota-exemplo.pdf",
        "NFS-e NOTA FISCAL DE SERVICOS ELETRONICA\nNumero da nota: 6\n"
        "Data de emissao: 01/04/2026\nValor dos servicos R$ 10,00",
    )
    before = repo.read(scope)
    assert before["report_transactions"] and before["version"] == 1
    canonical = CanonicalProService(repo, LocalCanonicalObjects(tmp_path / "canonical"))
    report = ReportService(TempAnalysisStorage(tmp_path / "legacy"))
    monkeypatch.setenv("PRO_FINANCIAL_CENTER_ENABLED", "true")
    for router in (canonical_pro, financial_center, financial_incorporations, document_preparation):
        monkeypatch.setattr(router, "get_canonical_pro_service", lambda: canonical)

    def configure(_):
        app.dependency_overrides[get_access_control_service] = lambda: repo.test_access
        app.dependency_overrides[get_conversion_batch_service] = lambda: SimpleNamespace(repository=batches)
        app.dependency_overrides[get_report_service] = lambda: report
        app.dependency_overrides[get_async_conversion_report_service] = lambda: report
        app.dependency_overrides[get_conversion_batch_document_store] = lambda: SimpleNamespace(
            load=lambda ref: originals[ref.filename]
        )
        app.dependency_overrides[get_conversion_runtime_config] = lambda: ConversionRuntimeConfig.from_mapping(
            {"CONVERSION_ARCHITECTURE_MODE": "async_aws"}
        )

    with _run_http_server(configure) as api, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def forward(route):
            parsed = urlsplit(route.request.url)
            if parsed.netloc != urlsplit(BROWSER_URL).netloc:
                return route.abort()
            if not parsed.path.startswith(("/api/", "/auth/", "/convert-", "/telemetry/")):
                return route.continue_()
            response = route.fetch(
                url=api + parsed.path + ("?" + parsed.query if parsed.query else ""),
                headers={**route.request.headers, "Authorization": f"Bearer {repo.test_user.token}",
                         "Origin": "http://localhost:3000", "X-OFX-Pro-Client": "web"},
            )
            if response.status >= 500:
                errors.append((parsed.path, response.status))
            route.fulfill(response=response)

        page.route("**/*", forward)
        page.goto(f"{BROWSER_URL}/documents?client={scope.client_id}&month=2026-04")
        receipt_button = page.get_by_role("button", name="comprovante-exemplo.pdf", exact=True)
        expect(receipt_button).to_be_visible(timeout=30000)
        assert "/central?" in page.url and "client=" + scope.client_id in page.url
        optional = page.get_by_role("button", name="Recusar opcionais", exact=True)
        if optional.is_visible():
            optional.click()
        receipt_button.click()
        expect(page.get_by_role("heading", name="Confira os dados com o original")).to_be_visible(timeout=30000)
        expect(page.get_by_text("Sua conferência não cria movimentos bancários nem confirma pagamento.")).to_be_visible()
        expect(page.locator("canvas").first).to_be_visible(timeout=30000)
        expect(page.get_by_role("button", name="Menu", exact=True)).to_be_hidden()
        page.set_viewport_size({"width": 390, "height": 844})
        page.get_by_role("button", name="Original", exact=True).click()
        expect(page.locator("canvas").first).to_be_visible(timeout=30000)
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        _verify_document_links(page, scope.client_id, movement, receipt, invoice, repo, scope, before)
        assert not errors, errors
        browser.close()
