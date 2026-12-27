"""Exercise the Free UI against real local conversion and review HTTP handlers."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect


def check_passive_download(browser, base, root):
    from tests.ocr_conversion_http_helpers import public_client

    for case in "BA":
        fixture = root / "backend/tests/fixtures/rel01" / f"Extrato-{case}.pdf"
        with TemporaryDirectory() as tmp, public_client(Path(tmp)) as client:
            page = browser.new_page(viewport={"width": 1440, "height": 980})
            owner = {"anonymous_fingerprint": f"synthetic-browser-{case}"}
            writes = []
            uploads = []

            def intercept(route):
                request = route.request
                url = urlparse(request.url)
                path = url.path
                if request.resource_type not in {"fetch", "xhr"}:
                    return route.continue_() if request.url.startswith(base + "/") else route.abort()
                headers = {"access-control-allow-origin": base, "access-control-allow-credentials": "true",
                           "access-control-allow-headers": "content-type,x-csrf-token,x-ofx-pro-client,x-converter-version,x-request-id,x-conversion-owner",
                           "access-control-allow-methods": "GET,HEAD,POST,OPTIONS"}
                if request.method == "OPTIONS":
                    return route.fulfill(status=204, headers=headers)
                if path == "/auth/session/conversion":
                    return route.fulfill(headers=headers, json={"identity_type": "anonymous", "binding": "a" * 32})
                if route.request.method == "HEAD" and "/convert-report/" in path:
                    return route.fulfill(status=204, headers=headers)
                if path.endswith("/api/conversions/upload"):
                    response = client.post(path, data=owner, files={"file": (fixture.name, fixture.read_bytes(), "application/pdf")})
                    uploads.append(response.json()["analysis"])
                elif "/convert-edits/" in path:
                    writes.append(request.post_data_json)
                    response = client.post(path, params=owner, json=writes[-1])
                    if writes[-1].get("bank_branch") == "3434":
                        assert response.status_code == 400 and "conta" in response.json()["detail"]
                        return route.fulfill(status=400, headers=headers, json=response.json())
                elif "/convert-report/" in path:
                    response = client.get(path, params={**owner, "format": parse_qs(url.query)["format"][0]})
                else:
                    return route.fulfill(status=401 if path.endswith(("/auth/me", "/auth/session/refresh")) else 200,
                                         headers=headers, json={"items": [], "quota_remaining": 10, "direct_batch_enabled": False})
                assert response.status_code == 200
                route.fulfill(headers=headers, content_type=response.headers["content-type"], body=response.content)

            page.route("**/*", intercept)
            page.goto(base + "/ofx-convert.html", wait_until="domcontentloaded")
            page.locator("#file-input").set_input_files(fixture)
            page.locator("#convert-btn").click()
            rows = page.locator("#review-rows tr")
            expect(rows).to_have_count(6)
            metadata = Path(tmp) / "analyses" / uploads[0]["analysis_id"] / "analysis.json"
            initial = json.loads(metadata.read_text(encoding="utf-8"))
            opening = page.locator("#opening-balance-input")
            closing = page.locator("#closing-balance-input")
            ofx = page.locator("#download-ofx-btn")

            def download(fmt):
                with page.expect_download() as event:
                    page.locator(f"#download-{fmt}-btn").click()
                return event.value.path().read_bytes()

            for restored in (False, True):
                if restored:
                    page.reload(wait_until="domcontentloaded")
                    expect(rows).to_have_count(6)
                if case == "B":
                    expect(opening).to_have_value("")
                    expect(closing).to_have_value("")
                    expect(page.locator("#review-rows .amount-balance")).to_have_count(0)
                    expect(page.locator("#ofx-balance-notice")).to_be_visible()
                    expect(ofx).to_have_attribute("aria-describedby", "ofx-balance-notice")
                else:
                    expect(opening).to_have_value("1.000,00")
                    expect(closing).to_have_value("1.335,00")
                    positions = page.locator("#review-rows .amount-balance")
                    expect(positions).to_have_count(6)
                    assert [s.split()[-1] for s in positions.all_text_contents()] == [
                        "1.350,50", "1.230,20", "1.220,30", "1.210,40", "1.410,40", "1.335,00"]
                    expect(page.locator("#ofx-balance-notice")).to_be_hidden()
                page.get_by_role("button", name="Editar linha", exact=True).first.click()
                page.get_by_role("button", name="Cancelar edição").click()
                if os.getenv("REL021_EVIDENCE_DIR") and not restored:
                    cookies = page.get_by_role("button", name="Recusar opcionais")
                    if cookies.is_visible():
                        cookies.click()
                    page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
                    page.screenshot(path=Path(os.environ["REL021_EVIDENCE_DIR"]) / f"Free-{case}.png", full_page=True)
                content = download("ofx")
                assert (b"<LEDGERBAL>" in content) == (case == "A")
                assert download("ofx") == content
                assert download("excel").startswith(b"PK")
                assert not writes and json.loads(metadata.read_text(encoding="utf-8")) == initial

            if case == "B":
                closing.fill("0,00")
                closing.blur()
                page.reload(wait_until="domcontentloaded")
                expect(closing).to_have_value("0,00")
                expect(opening).to_have_value("")
                assert b"<BALAMT>0.00" in download("ofx")
                assert b"<BALAMT>0.00" in download("ofx")
                assert len(writes) == 1 and writes[0]["closing_balance"] == 0 and "opening_balance" not in writes[0]
            else:
                branch = page.locator("#bank-branch-input")
                branch.fill("3434")
                branch.blur()
                ofx.click()
                expect(page.locator("#download-status")).to_contain_text("diverge da conta")
                assert json.loads(metadata.read_text(encoding="utf-8")) == initial
                assert len(writes) == 1 and "opening_balance" not in writes[0] and "closing_balance" not in writes[0]
                branch.fill("0001")
                branch.blur()
                restored = download("ofx")
                assert b"<BRANCHID>0001" in restored and b"<BALAMT>1335.00" in restored
                assert len(writes) == 2 and "opening_balance" not in writes[1] and "closing_balance" not in writes[1]
                page.get_by_role("button", name="Editar linha", exact=True).first.click()
                page.locator("#edit-transaction-credit").fill("351,50")
                page.get_by_role("button", name="Salvar edição").click()
                warning = page.locator('[data-review-category="financial_discrepancy"]')
                expect(warning).to_contain_text("1.336,00")
                page.reload(wait_until="domcontentloaded")
                expect(warning).to_contain_text("1.335,00")
                expect(warning).to_contain_text("1,00")
                expect(positions.last).to_contain_text("1.336,00")
                assert b"<BALAMT>1335.00" in download("ofx")
                rows.first.locator(".row-actions-menu summary").click()
                page.get_by_role("button", name="Voltar para valor original").first.click()
                expect(warning).to_have_count(0)
                expect(positions.last).to_contain_text("1.335,00")
                assert b"<BALAMT>1335.00" in download("ofx")
                assert len(writes) == 4
            page.close()
    print("Free passive download: A/B, restoration, repeated OFX, Excel, bank-only and explicit zero passed.")
