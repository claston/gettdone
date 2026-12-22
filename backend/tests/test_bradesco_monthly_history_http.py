"""MA-12. Compare equivalent PDFs across review, storage and actual downloads."""
import json
import re
from datetime import datetime
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.application.parsers.ofx import parse_ofx_transactions
from tests.ocr_conversion_http_helpers import public_client, worker_case
from tests.test_bradesco_monthly_history import PAIR, ledger
from tests.test_bradesco_statement_periods import MODEL, PERIOD, statement
from tests.test_passive_conversion import read_export

pytestmark = pytest.mark.real_http


def round_trip(client, analysis, owner, directory, context):
    aid = analysis["analysis_id"]
    expected = [(f"2025-03-{p.day:02}", p.history, p.cents, p.reference) for p in PAIR]
    route = f"/api/pro/convert-edits/{aid}" if context else f"/convert-edits/{aid}"
    saved = client.post(route, params=owner, json={**context, "edits": []})
    assert saved.status_code == 200
    stored = json.loads((directory / aid / "analysis.json").read_bytes())
    for rows in (analysis["preview_transactions"], saved.json()["preview_transactions"],
                 stored["preview_transactions"], stored["report_transactions"]):
        assert [(r["date"], r["description"], Decimal(str(r["amount"])) * 100, r["document_number"])
                for r in rows] == expected
    csv = read_export(client, aid, owner, "csv")
    assert [(r["date"], r["description"], Decimal(r["amount"]) * 100, r["document_number"]) for r in csv] == expected
    workbook = client.get(f"/convert-report/{aid}", params={**owner, "format": "xlsx"})
    assert workbook.status_code == 200
    sheet = load_workbook(BytesIO(workbook.content), read_only=True)["Conversao"]
    assert [(datetime.strptime(d, "%d-%m-%Y").date().isoformat(), h, ((c or 0) - (b or 0)) * 100, ref)
            for d, h, c, b, _, ref in list(sheet.values)[1:]] == expected
    response = client.get(f"/convert-report/{aid}", params={**owner, "format": "ofx"})
    assert response.status_code == 200
    text = response.content.decode("cp1252")
    assert re.findall(r"<CHECKNUM>(\d+)", text) == [p.reference for p in PAIR]
    assert re.findall(r"<MEMO>([^\r\n<]+)", text) == [p.history for p in PAIR]
    assert [(r.date, r.description, Decimal(str(r.amount)) * 100)
            for r in parse_ofx_transactions(response.content)] == [r[:3] for r in expected]
    ids = re.findall(r"<FITID>([^\r\n<]+)", text)
    assert len(set(ids)) == len(PAIR)
    return ids


@pytest.mark.parametrize("pro", [False, True], ids=["free", "pro"])
def test_reopened_downloads_match_spaced_and_compact_ledgers(tmp_path, monkeypatch, pro):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    identifiers = []
    for gap in (24, 15):
        path = tmp_path / str(gap)
        raw = ledger(gap=gap)
        if pro:
            with worker_case(path, raw, include_batch_id=True) as (client, job, batch):
                analysis = job["result"]["analysis"]
                context = {"job_id": job["job_id"], "batch_id": batch}
                identifiers.append(round_trip(client, analysis, {}, path / "worker-analyses", context))
        else:
            with public_client(path) as client:
                owner = {"anonymous_fingerprint": "fp-monthly-history"}
                res = client.post("/convert", data=owner, files={"file": ("monthly.pdf", raw, "application/pdf")})
                assert res.status_code == 200
                identifiers.append(round_trip(client, res.json()["analysis"], owner, path / "analyses", {}))
    assert identifiers[0] == identifiers[1]


@pytest.mark.parametrize("pro", [False, True], ids=["free", "pro"])
def test_scope_survives_reopen_and_exports(tmp_path, monkeypatch, pro):
    """MS-12/13/14. A different layout does not change the OFX identity."""
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    ids = []
    for i, options in enumerate(({}, {"section": "Últimos Lançamentos", "fragment": True, "dated": False})):
        path = tmp_path / str(i)
        raw = statement(**options)
        owner = {} if pro else {"anonymous_fingerprint": "fp-statement-periods"}
        with (worker_case(path, raw, include_batch_id=True) if pro else public_client(path)) as session:
            if pro:
                client, job, batch = session
                data = job["result"]["analysis"]
                route = "/api/pro/convert-edits/"
                context = {"job_id": job["job_id"], "batch_id": batch}
            else:
                client = session
                response = client.post("/convert", data=owner, files={"file": ("table.pdf", raw, "application/pdf")})
                assert response.status_code == 200
                data = response.json()["analysis"]
                route, context = "/convert-edits/", {}
            aid = data["analysis_id"]
            saved = client.post(route + aid, params=owner, json={**context, "edits": []})
            assert saved.status_code == 200
            folder = path / ("worker-analyses" if pro else "analyses") / aid
            stored = json.loads((folder / "analysis.json").read_bytes())
            if options:
                primary, annex = stored["document_parts"]
                assert primary["period"] == dict(start_date=PERIOD[0], end_date=PERIOD[1], basis="document_metadata")
                assert annex["role"] == "recent" and not annex["included_in_statement"]
                assert data["document_parts"] == stored["document_parts"]
                # The edit endpoint returns a delta. Reopen the authoritative snapshot.
                if pro:
                    jobs = client.get(f"/api/conversion-batches/{batch}").json()["jobs"]
                    assert jobs[0]["result"]["analysis"]["document_parts"] == stored["document_parts"]
            for rows in (data["preview_transactions"], saved.json()["preview_transactions"], stored["report_transactions"]):
                assert [r["document_number"] for r in rows] == [m[3] for m in MODEL]
            assert [r["document_number"] for r in read_export(client, aid, owner, "csv")] == [m[3] for m in MODEL]
            assert [r[5] for r in read_export(client, aid, owner, "xlsx")["Conversao"][1:]] == [m[3] for m in MODEL]
            ofx = client.get(f"/convert-report/{aid}", params={**owner, "format": "ofx"})
            assert ofx.status_code == 200
            text = ofx.content.decode("cp1252")
            assert "<CURDEF>BRL" in text and "<DTSTART>20301224" in text and "<DTEND>20310109" in text
            assert "<BALAMT>20.00" in text
            assert re.findall(r"<CHECKNUM>(\d+)", text) == [m[3] for m in MODEL]
            ids.append(re.findall(r"<FITID>([^<\r\n]+)", text))
    assert ids[0] == ids[1] and len(set(ids[0])) == len(MODEL)
