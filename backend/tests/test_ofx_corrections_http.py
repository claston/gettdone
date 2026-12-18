"""Exercise the same synthetic corrections over Free and the PRO batch worker."""
import hashlib
import json
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.application.conversion.document_conversion_pipeline import DocumentConversionPipeline
from app.application.conversion.uploaded_document import ingest_uploaded_document
from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.parsers.ofx import parse_ofx_transactions
from app.application.report_service import ReportService
from app.application.storage_service import TempAnalysisStorage
from app.dependencies import (
    get_access_control_service,
    get_async_conversion_report_service,
    get_conversion_batch_service,
    get_report_service,
)
from app.main import app
from app.workers.conversion_lambda import ConversionLambdaProcessor
from tests.http_runtime import LoopbackClient
from tests.ocr_conversion_http_helpers import public_client
from tests.ofx_response_helpers import fixed_ofx_clock
from tests.test_conversion_workspace_http_real_api import _run_pro_upload_http_server
from tests.test_ofx_accounts import SAMPLE, verify_accounts
from tests.test_ofx_corrections import DELETE, ORIGINAL, OWNER, REPLACE, cents, document, entry, statement
from tests.test_passive_conversion import read_export

pytestmark = pytest.mark.real_http
VALID = document(statement(ORIGINAL, entry("X", "45.00", memo="PIX"), REPLACE,
                           entry("Y"), entry("Z", "-9.90", "Y", "DELETE"), REPLACE))
MISSING = document(statement(entry("X", "45.00"), DELETE))


def verify_review(client, analysis, owner, *, context=None):
    identifier = analysis["analysis_id"]
    assert (analysis["transactions_total"], cents(analysis["net_total"])) == (2, 3500)
    rows = analysis["preview_transactions"]
    assert [(r["source_line"], cents(r["amount"])) for r in rows] == [(3, 4500), (4, -1000)]
    assert rows[1]["date"] == "2026-11-02" and rows[1]["description"] == "TARIFA REVISTA"
    original = read_export(client, identifier, owner, "ofx")
    # Independent V2 vectors for the Free HTTP request and the PRO batch processor.
    assert original["FITID"] == ["c76c2c3c5ec2a93c9cebad5c82ce50b6", "98a62b04d9298bb16894bf2b05b9fa34"]
    assert [r["statement_account"]["ofx_source"]["fitid"] for r in rows] == ["X", "B"]
    path = f"/convert-edits/{identifier}"
    if context:
        path = "/api/pro" + path
    for value in ("2.675", "90071992547409.93", "0.004", '"90071992547409.93"', "1.000000000000000001"):
        edit = {"row_id": rows[1]["transaction_id"], "date": "2026-11-02", "description": "TARIFA REVISTA", "debit": "VALUE"}
        body = json.dumps({**(context or {}), "edits": [edit]}).replace('"VALUE"', value)
        failed = client.post(path, params=owner, content=body, headers={"Content-Type": "application/json"})
        assert failed.status_code == 400 and "centavos" in failed.json()["detail"]
        assert read_export(client, identifier, owner, "ofx") == original
    for value in (10.01, 12, 10):
        edit = {"row_id": rows[1]["transaction_id"], "date": "2026-11-02", "description": "TARIFA REVISTA", "debit": value}
        saved = client.post(path, params=owner, json={**(context or {}), "edits": [edit]})
        assert saved.status_code == 200, saved.text
        assert cents(saved.json()["net_total"]) == 4500 - cents(value)
        assert saved.json()["preview_transactions"][1]["source_line"] == 4
        report = client.get(f"/report/{identifier}", params=owner)
        assert report.status_code == 200
        assert [r[2] for r in list(load_workbook(BytesIO(report.content))["Transacoes"].values)[1:]] == [45, -value]
        csv = read_export(client, identifier, owner, "csv")
        assert [cents(row["amount"]) for row in csv] == [4500, -cents(value)]
        sheet = read_export(client, identifier, owner, "xlsx")["Conversao"]
        assert [(r[2], r[3]) for r in sheet[1:]] == [(45, None), (None, value)]
        ofx = client.get(f"/convert-report/{identifier}", params={**owner, "format": "ofx"})
        assert ofx.status_code == 200 and "CORRECT" not in ofx.text
        assert [cents(t.amount) for t in parse_ofx_transactions(ofx.content)] == [4500, -cents(value)]
    assert read_export(client, identifier, owner, "ofx") == original
    return ofx.content


def test_free_corrections_and_reimport(tmp_path):
    with public_client(tmp_path) as client:
        def upload(raw, route="/convert"):
            return client.post(route, data=OWNER, files={"file": ("statement.ofx", raw, "application/x-ofx")})

        assert upload(VALID, "/analyze").status_code == 405
        failed = upload(MISSING)
        assert failed.status_code == 400 and "correção bancária" in failed.json()["detail"]
        assert not list((tmp_path / "analyses").glob("*/analysis.json"))
        for raw, reason in [(VALID.replace(b"45.00", b"0.004"), "centavos"),
                            (VALID.replace(b"45.00", b"45.00<TRNAMT>999"), "conflitantes")]:
            failed = upload(raw)
            assert failed.status_code == 400 and reason in failed.json()["detail"]
            assert not list((tmp_path / "analyses").glob("*/analysis.json"))
        response = upload(VALID)
        assert response.status_code == 200, response.text
        exported = verify_review(client, response.json()["analysis"], OWNER)
        identifier = response.json()["analysis"]["analysis_id"]
        failed = client.get(f"/convert-report/{identifier}", params={**OWNER, "closing_balance": "90071992547409.93"})
        assert failed.status_code == 400 and "centavos" in failed.json()["detail"]
        imported = upload(exported)
        assert imported.status_code == 200, imported.text
        analysis = imported.json()["analysis"]
        assert [cents(row["amount"]) for row in analysis["preview_transactions"]] == [4500, -1000]
        assert analysis["net_total"] == 35


def test_replacement_cannot_silently_become_opening_balance(tmp_path):
    raw = document(statement(ORIGINAL, REPLACE.replace("TARIFA REVISTA", "SALDO ANTERIOR")))
    with public_client(tmp_path) as client:
        result = client.post("/convert", data=OWNER, files={"file": ("ambiguous.ofx", raw, "application/x-ofx")})
        assert result.status_code == 400 and "correção bancária" in result.json()["detail"]


@pytest.mark.parametrize("accounts_raw", [SAMPLE, SAMPLE.replace(b"BRL", b"USD"), SAMPLE.replace(b"BRL", b"EUR", 1)],
                         ids=["brl", "usd", "mixed"])
@fixed_ofx_clock
def test_pro_corrections_completed_and_rejected_in_same_batch(tmp_path, accounts_raw):
    files = {"accounts.ofx": accounts_raw, "valid.ofx": VALID, "missing.ofx": MISSING, "empty.ofx": document(statement(ORIGINAL, DELETE))}
    files.update({"milli.ofx": VALID.replace(b"45.00", b"0.004"), "conflict.ofx": VALID.replace(b"45.00", b"45.00<TRNAMT>999")})

    class OriginalStore:
        def load(self, reference):
            return ingest_uploaded_document(reference.filename, files[reference.filename])

    with _run_pro_upload_http_server(tmp_path) as (base_url, publisher, token):
        service = app.dependency_overrides[get_conversion_batch_service]()
        storage = TempAnalysisStorage(root_dir=tmp_path / "analyses")
        reports = ReportService(storage)
        processor = ConversionLambdaProcessor(
            repository=service.repository, document_store=OriginalStore(),
            pipeline=DocumentConversionPipeline(
                report_service=reports, access_control_service=app.dependency_overrides[get_access_control_service](),
                processing_pipeline=build_default_conversion_pipeline(), analysis_repository=storage,
            ),
        )
        app.dependency_overrides[get_async_conversion_report_service] = lambda: reports
        app.dependency_overrides[get_report_service] = lambda: reports
        with LoopbackClient(base_url=base_url, headers={
            "Authorization": f"Bearer {token}", "Origin": "http://localhost:3000", "X-OFX-Pro-Client": "web",
        }) as client:
            path = "/api/pro/conversion-batches"
            created = client.post(path, headers={"Idempotency-Key": "ofx-corrections"}, json={"files": [
                {"filename": name, "content_type": "application/x-ofx", "size_bytes": len(raw),
                 "sha256_hex": hashlib.sha256(raw).hexdigest()} for name, raw in files.items()
            ]})
            assert created.status_code == 201, created.text
            batch = created.json()["batch_id"]
            assert client.post(f"{path}/{batch}/submit", json={}).status_code == 202
            for job_id in publisher.calls:
                processor.process(job_id=job_id, expected_batch_id=batch, trace_id="ofx", receive_count=1, lease_owner="ofx")
            accounts, valid, missing, empty, milli, conflict = client.get(f"{path}/{batch}").json()["jobs"]
            for job, reason in [(milli, "centavos"), (conflict, "conflitantes")]:
                assert job["status"] == "failed" and reason in job["error_message"]
                assert not job["analysis_id"] and not job["result"]
            assert missing["status"] == "failed" and "correção bancária" in missing["error_message"]
            assert not missing["analysis_id"] and not missing["result"]
            assert empty["status"] == "completed" and empty["result"]["analysis"]["transactions_total"] == 0
            assert read_export(client, empty["analysis_id"], {}, "ofx")["TRNAMT"] == []
            if b"EUR" in accounts_raw:
                assert accounts["status"] == "failed" and "por moeda" in accounts["error_message"]
                assert not accounts["analysis_id"] and not accounts["result"]
            else:
                assert accounts["status"] == "completed", accounts
                verify_accounts(client, accounts["result"]["analysis"], {}, currency="USD" if b"USD" in accounts_raw else "BRL",
                                context={"batch_id": batch, "job_id": accounts["job_id"]})
            assert valid["status"] == "completed"
            verify_review(client, valid["result"]["analysis"], {}, context={"batch_id": batch, "job_id": valid["job_id"]})
