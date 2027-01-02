"""No commercial amount can reach either product through a bank export."""
import json

import pytest

from tests.fixtures.recovery_acceptance import grid_pdf
from tests.ocr_conversion_http_helpers import configure_ocr, public_client, worker_case
from tests.test_oct20_followup_ocr import ocr
from tests.test_passive_conversion import read_export
from tests.test_pdf_sales_cash import BANK, SALE, native_pdf, sale_cells

pytestmark = pytest.mark.real_http
OWNER = {"anonymous_fingerprint": "synthetic-sales-cash"}


def upload(client, raw):
    return client.post("/convert", data=OWNER, files={"file": ("synthetic.pdf", raw, "application/pdf")})


@pytest.mark.parametrize("mode", ["native", "text", "tables"])
def test_no_preview_report_or_persisted_cash_for_a_sale(mode, tmp_path, monkeypatch):
    cells = sale_cells()
    raw = grid_pdf([cells]) if mode == "native" else configure_ocr(monkeypatch, ocr([cells]), mode)
    with public_client(tmp_path) as client:
        response = upload(client, raw)
        assert response.status_code == 400 and "movimentações" in str(response.json())
        assert "analysis" not in response.json()
    with worker_case(tmp_path, raw, expected_status="failed") as (_, job):
        assert "movimentações" in str(job) and not job.get("result")
    for pattern in ("analysis.json", "report.xlsx", "converted.*"):
        assert not list(tmp_path.rglob(pattern))


def check_outputs(client, analysis, owner, storage, review=None):
    identifier = analysis["analysis_id"]
    assert analysis["pdf_processing_metrics"]["export_recommendation"] == "review_recommended"
    assert analysis["pdf_processing_metrics"]["non_cash_entries_excluded"] == 1
    assert "vendas" in analysis["review_guidance"]["message"]
    persisted = json.loads((storage / identifier / "analysis.json").read_text("utf8"))
    if review is not None:
        assert review["preview_transactions"] == analysis["preview_transactions"]
        assert review["updated_at"] == persisted["updated_at"]
    for rows in (analysis["preview_transactions"], persisted["preview_transactions"], persisted["report_transactions"]):
        assert [(r["date"], r["amount"]) for r in rows] == [("2026-02-04", 95)]
    ofx = read_export(client, identifier, owner, "ofx")
    assert ofx["TRNAMT"] == ["95.00"] and ofx["CURDEF"] == ["BRL"]
    assert ofx["ACCTID"] == ["123456"] and ofx["DTPOSTED"][0].startswith("20260204")
    assert len(ofx["FITID"]) == 1
    assert [float(r["amount"]) for r in read_export(client, identifier, owner, "csv")] == [95]
    assert [row[2:4] for row in read_export(client, identifier, owner, "xlsx")["Conversao"][1:]] == [(95, None)]
    return ofx


def test_only_the_settlement_survives_review_and_exports(tmp_path):
    header = "Extrato bancário\nAgência: 0001 Conta: 12345-6\nMoeda: BRL\n"
    raw = native_pdf(header + BANK + "\n" + SALE)
    with public_client(tmp_path) as client:
        control = upload(client, native_pdf(header + BANK)).json()["analysis"]
        expected = read_export(client, control["analysis_id"], OWNER, "ofx")
        response = upload(client, raw)
        assert response.status_code == 200, response.text
        analysis = response.json()["analysis"]
        assert check_outputs(client, analysis, OWNER, tmp_path / "analyses") == expected
        assert client.get("/report/" + analysis["analysis_id"], params=OWNER).status_code == 200
        review = client.post("/convert-edits/" + analysis["analysis_id"], params=OWNER, json={"edits": []})
        assert review.status_code == 200
        assert check_outputs(client, analysis, OWNER, tmp_path / "analyses", review.json()) == expected
    with worker_case(tmp_path, raw, include_batch_id=True) as (client, job, batch):
        analysis = job["result"]["analysis"]
        assert check_outputs(client, analysis, {}, tmp_path / "worker-analyses") == expected
        review = client.post("/api/pro/convert-edits/" + analysis["analysis_id"],
                             json={"edits": [], "batch_id": batch, "job_id": job["job_id"]})
        assert review.status_code == 200
        assert check_outputs(client, analysis, {}, tmp_path / "worker-analyses", review.json()) == expected
