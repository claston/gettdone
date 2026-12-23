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
