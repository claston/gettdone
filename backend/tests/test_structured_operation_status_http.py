"""Only accepted occurrences can be restored or regenerated in either product."""
import json

import pytest

from app.application.parsers.ofx import parse_ofx_transactions
from tests.ocr_conversion_http_helpers import public_client, worker_case
from tests.test_passive_conversion import read_export
from tests.test_structured_operation_status import CREDIT, HEADER, MIXED, VOID, encode

pytestmark = pytest.mark.real_http


def review(client, analysis, owner, **context):
    identifier = analysis["analysis_id"]
    rows = analysis["preview_transactions"]
    assert [(r["source_line"], r["amount"]) for r in rows] == [(2, 100), (4, -5)]
    assert analysis["opening_balance"] is analysis["closing_balance"] is None
    ids = [r["transaction_id"] for r in rows]
    path = ("/api/pro" if context else "") + "/convert-edits/" + identifier
    restore = dict(row_id=ids[1], action="restore", date="2026-03-03", description="TARIFA DE CANCELAMENTO", debit=5)
    original = read_export(client, identifier, owner, "ofx")
    for edits, amounts in [
        ([], [100, -5]), ([dict(restore, action="update", debit=7)], [100, -7]),
        ([{"action": "delete", "row_id": ids[1]}], [100]), ([restore], [100, -5]),
    ]:
        saved = client.post(path, params=owner, json={**context, "edits": edits})
        assert saved.status_code == 200, saved.text
        preview = saved.json()["preview_transactions"]
        assert [(r["transaction_id"], r["source_line"]) for r in preview] == [(ids[0], 2), (ids[1], 4)]
        assert [r["amount"] for r in preview if not r["is_deleted"]] == amounts
        sheet = read_export(client, identifier, owner, "xlsx")["Conversao"][1:]
        assert [(r[2] or 0) - (r[3] or 0) for r in sheet] == amounts
        assert [float(r["amount"]) for r in read_export(client, identifier, owner, "csv")] == amounts
        ofx = read_export(client, identifier, owner, "ofx")
        assert not ofx["BALAMT"] and len(set(ofx["FITID"])) == len(amounts)
        assert ofx["FITID"][0] == original["FITID"][0]
        raw = client.get(f"/convert-report/{identifier}", params={**owner, "format": "ofx"}).content
        assert [(r.date, r.description, r.amount) for r in parse_ofx_transactions(raw)] == [
            (r["date"], r["description"], r["amount"]) for r in preview if not r["is_deleted"]
        ]
    assert ofx == original


@pytest.mark.parametrize("ext", ["csv", "xlsx"])
def test_pf12_free_worker_review_and_regeneration(tmp_path, ext):
    raw = encode(MIXED, ext)
    filename = "extrato." + ext
    owner = {"anonymous_fingerprint": "fp-structured-review"}
    with public_client(tmp_path) as client:
        response = client.post("/convert", data=owner, files={"file": (filename, raw)})
        assert response.status_code == 200, response.text
        analysis = response.json()["analysis"]
        review(client, analysis, owner)
        persisted = tmp_path / "analyses" / analysis["analysis_id"] / "analysis.json"
        assert [r["amount"] for r in json.loads(persisted.read_bytes())["report_transactions"]] == [100, -5]
    with worker_case(tmp_path, raw, filename=filename, include_batch_id=True) as (client, job, batch):
        review(client, job["result"]["analysis"], {}, job_id=job["job_id"], batch_id=batch)


@pytest.mark.parametrize("ext", ["csv", "xlsx"])
def test_no_artifacts_for_conflicting_status_or_only_void_rows(tmp_path, ext):
    filename = "extrato." + ext
    owner = {"anonymous_fingerprint": "fp-structured-rejection"}
    for table, reason in [([HEADER, VOID], "efetivada"), ([HEADER + ["Status"], CREDIT + ["Cancelada"]], "situação")]:
        raw = encode(table, ext)
        with public_client(tmp_path) as client:
            response = client.post("/convert", data=owner, files={"file": (filename, raw)})
            assert response.status_code == 400 and reason in response.json()["detail"]
        with worker_case(tmp_path / reason, raw, filename=filename, expected_status="failed") as (_, job):
            assert reason in job["error_message"] and not job["result"]
        assert not list(tmp_path.rglob("converted.*"))
