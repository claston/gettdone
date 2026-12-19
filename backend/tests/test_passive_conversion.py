"""REL-02.1. Synthetic bank statements, no customer samples or reference converters."""
import csv
import json
import re
from decimal import Decimal
from io import BytesIO, StringIO
from pathlib import Path

import pytest
from openpyxl import load_workbook

from app.application.normalization.text import normalize_description_text
from tests.fixtures.recovery_acceptance import grid_pdf
from tests.ocr_conversion_http_helpers import public_client, worker_case
from tests.test_btg_summary_statement import btg_summary_pages, generate_native_text_pdf
from tests.test_itau_terminal_controls import statement
from tests.test_nov14_recovery_boundaries import pagbank_single_day, sicoob_without_closing
from tests.test_ofx_identity import NOVEMBER_BRL_V2 as FITIDS
from tests.test_pdf_parser_unicred_columns import build_unicred_columns_pdf

pytestmark = pytest.mark.real_http
FIXTURES = Path(__file__).parent / "fixtures" / "rel01"
# Independent controls from the simulated account.
MOVEMENTS = [("03", 35050), ("04", -12030), ("06", -990), ("06", -990), ("19", 20000), ("27", -7540)]
DESCRIPTIONS = ("PIX RECEBIDO ALFA", "PAGAMENTO ENERGIA", "TARIFA BANCARIA", "TARIFA BANCARIA",
                "CREDITO SERVICOS BETA", "PIX ENVIADO GAMA")
SOURCE_DESCRIPTIONS = ("PIX RECEBIDO ALFA", "PAGAMENTO ENERGIA", "TARIFA BANCÁRIA", "TARIFA BANCÁRIA",
                       "CRÉDITO SERVIÇOS BETA", "PIX ENVIADO GAMA")
PRINTED_A = (100000, 133500, "2026-11-30")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def cents(value):
    return None if value is None else Decimal(str(value)) * 100


def read_export(client, identifier, owner, fmt):
    response = client.get(f"/convert-report/{identifier}", params={**owner, "format": fmt})
    assert response.status_code == 200
    if fmt == "ofx":
        def fields(tag):
            return re.findall(fr"<{tag}>([^<\r\n]+)", response.content.decode("cp1252"))
        return {tag: fields(tag) for tag in ("CURDEF", "DTSTART", "DTEND", "DTPOSTED", "TRNAMT", "FITID",
                                            "NAME", "MEMO", "BALAMT", "DTASOF", "BANKID", "ACCTID")}
    if fmt == "csv":
        return list(csv.DictReader(StringIO(response.content.decode("utf-8-sig"))))
    book = load_workbook(BytesIO(response.content), data_only=True)
    return {sheet.title: list(sheet.values) for sheet in book}


def verify_passive(client, analysis, owner, directory, case, batch_context=None):
    identifier = analysis["analysis_id"]
    metadata = directory / identifier / "analysis.json"
    before = json.loads(metadata.read_text(encoding="utf-8"))
    rows = analysis["preview_transactions"]
    amounts = [cents(r["amount"]) for r in rows]
    if case in ("A", "B"):
        assert [(r["date"], cents(r["amount"])) for r in rows] == [("2026-11-" + day, value) for day, value in MOVEMENTS]
        assert (analysis["bank_branch"], analysis["account_number"]) == ("0001", "00001234-5")
        for row, expected in zip(rows, DESCRIPTIONS, strict=True):
            assert row["source_page"] == 1 and row["description"] == expected
        assert [cents(analysis[k]) for k in ("total_inflows", "total_outflows", "net_total")] == [55050, -21550, 33500]
        if case == "A":
            assert cents(analysis["opening_balance"]) == PRINTED_A[0]
            assert [cents(r["running_balance"]) for r in rows] == [135050, 123020, 122030, 121040, 141040, 133500]
            controls = analysis["document_parts"][0]["balance_controls"]
            assert [c["date"] for c in controls] == ["2026-11-01", PRINTED_A[2]]
            assert PRINTED_A[0] + sum(amounts) == PRINTED_A[1] == cents(analysis["closing_balance"])
        else:
            assert analysis["opening_balance"] is analysis["closing_balance"] is None
            assert all(row["running_balance"] is None for row in rows)
    exports = {}
    for fmt in ("ofx", "ofx", "xlsx", "ofx", "csv", "xlsx"):
        current = read_export(client, identifier, owner, fmt)
        assert exports.setdefault(fmt, current) == current
        assert json.loads(metadata.read_text(encoding="utf-8")) == before
    ofx = exports["ofx"]
    assert [cents(v) for v in ofx["TRNAMT"]] == amounts
    assert len(ofx["FITID"]) == len(set(ofx["FITID"])) == len(rows)
    assert [v[:8] for v in ofx["DTPOSTED"]] == [row["date"].replace("-", "") for row in rows]
    assert [cents(r["amount"]) for r in exports["csv"]] == amounts
    xlsx = exports["xlsx"]
    if case in ("A", "B"):
        assert ofx["NAME"] == ofx["MEMO"] == list(SOURCE_DESCRIPTIONS)
        assert tuple(map(normalize_description_text, ofx["MEMO"])) == DESCRIPTIONS
        raw = (directory / identifier / "converted.ofx").read_bytes()
        assert raw.count(b"<MEMO>TARIFA BANC\xc1RIA\r\n") == 2
        assert raw.count(b"<MEMO>CR\xc9DITO SERVI\xc7OS BETA\r\n") == 1
        assert ofx["CURDEF"] == ["BRL"] and ofx["FITID"] == FITIDS
        assert [r["description"] for r in exports["csv"]] == list(DESCRIPTIONS)
        assert [r[1] for r in xlsx["Conversao"][1:]] == list(DESCRIPTIONS)
    assert [cents(r[2] or 0) - cents(r[3] or 0) for r in xlsx["Conversao"][1:]] == amounts
    assert [cents(r[4]) for r in xlsx["Conversao"][1:]] == [cents(r["running_balance"]) for r in rows]
    assert [cents(r[1]) for r in xlsx["Resumo"][1:3]] == [cents(analysis[k]) for k in ("opening_balance", "closing_balance")]
    if analysis["closing_balance"] is None:
        assert ofx["BALAMT"] == ofx["DTASOF"] == []
    else:
        assert [cents(x) for x in ofx["BALAMT"]] == [cents(analysis["closing_balance"])]
    if case == "BTG":
        assert ofx["BALAMT"] == ["0.00"]
    if case == "A":
        assert ofx["DTASOF"] == ["20261130000000[-3:BRT]"]
    for body in ({"edits": []}, {"edits": [], "expected_updated_at": before["updated_at"], "operation_id": "read-only"}):
        response = client.post(f"/convert-edits/{identifier}", params=owner, json=body)
        assert response.status_code == 200, response.text
        assert response.json()["updated_at"] == before["updated_at"]
        after = json.loads(metadata.read_text(encoding="utf-8"))
        assert {k: v for k, v in after.items() if k != "edit_operations"} == {
            k: v for k, v in before.items() if k != "edit_operations"
        }
        for fmt, original in exports.items():
            assert read_export(client, identifier, owner, fmt) == original
    if case not in ("A", "B"):
        if case == "Sicoob":
            from app.application.review_commands import ReviewCommandService

            snapshot = json.loads(metadata.read_text(encoding="utf-8"))
            prepared = ReviewCommandService().prepare_export(snapshot, closing_balance=0)
            assert [r.running_balance for r in prepared.report_rows] == [r["running_balance"] for r in rows]
            assert prepared.effective_overrides["closing_balance"] == 0
        first = rows[0]
        side = "credit" if first["amount"] > 0 else "debit"
        edit = {"row_id": first["transaction_id"], "date": first["date"],
                "description": "HISTÓRICO REVISTO", side: abs(first["amount"])}
        for delta in (0, 1, 0):
            patch = {**edit, side: abs(first["amount"]) + delta}
            response = client.post(f"/convert-edits/{identifier}", params=owner, json={"edits": [patch]})
            assert response.status_code == 200
            current = response.json()
            assert read_export(client, identifier, owner, "ofx")["BALAMT"] == ofx["BALAMT"]
            if not delta:
                assert [r["running_balance"] for r in current["preview_transactions"]] == [
                    r["running_balance"] for r in rows]
            elif case == "Sicoob":
                assert cents(current["statement_balance_check"]["difference"]) == -100
                assert not json.loads(metadata.read_text(encoding="utf-8"))["pdf_processing_metrics"]["financial_controls_validated"]
            elif case == "Itau":
                assert current["statement_balance_check"] is current["closing_balance"] is None
        assert json.loads(metadata.read_text(encoding="utf-8"))["pdf_processing_metrics"] == before["pdf_processing_metrics"]
        return
    # Destination and memo edits are legitimate writes, but have no balance effect.
    endpoint = f"/api/pro/convert-edits/{identifier}" if batch_context else f"/convert-edits/{identifier}"
    first = rows[0]
    edit = {"row_id": first["transaction_id"], "date": first["date"], "description": "ALFA EDITADO", "credit": 350.50}
    for changes in ({"edits": [], "bank_code": "341"}, {"edits": [edit]}):
        saved = client.post(endpoint, params=owner, json={**(batch_context or {}), **changes})
        assert saved.status_code == 200, saved.text
        assert saved.json()["closing_balance"] == analysis["closing_balance"]
        assert [r["running_balance"] for r in saved.json()["preview_transactions"]] == [r["running_balance"] for r in rows]
        exported = read_export(client, identifier, owner, "ofx")
        assert exported["BANKID"] == ["341"]
        assert exported["BALAMT"] == ofx["BALAMT"]
        assert exported["DTASOF"] == ofx["DTASOF"]
    assert exported["MEMO"][0] == "ALFA EDITADO"
    if batch_context:
        batch_url = f"/api/pro/conversion-batches/{batch_context['batch_id']}"
        updated = client.get(batch_url).json()["jobs"][0]
        assert updated["reviewed_at"] is None
        assert updated["result"]["analysis"]["preview_transactions"][0]["description"] == "ALFA EDITADO"
    repeated = client.post(endpoint, params=owner, json={**(batch_context or {}), "edits": [edit]})
    assert repeated.status_code == 200 and repeated.json()["updated_at"] == saved.json()["updated_at"]
    stale = client.post(endpoint, params=owner, json={"edits": [], "expected_updated_at": before["updated_at"]})
    assert stale.status_code == 409
    changed = client.post(endpoint, params=owner, json={"edits": [{**edit, "credit": 351.50}]})
    assert changed.status_code == 200 and cents(changed.json()["net_total"]) == 33600
    assert cents(read_export(client, identifier, owner, "ofx")["TRNAMT"][0]) == 35150
    if case == "A":
        for value in (351.50, 350.50):
            if value == 350.50:
                restored = client.post(endpoint, params=owner, json={"edits": [edit]})
                assert restored.status_code == 200
            current = read_export(client, identifier, owner, "ofx")
            assert current["BALAMT"] == ["1335.00"]
            assert current["DTASOF"] == ["20261130000000[-3:BRT]"]
            assert current["DTPOSTED"] == ofx["DTPOSTED"]
            assert cents(current["TRNAMT"][0]) == cents(value)
    if case == "B":
        assert changed.json()["closing_balance"] is None
        zero = client.post(endpoint, params=owner, json={"edits": [], "closing_balance": 0})
        assert zero.status_code == 200
        assert read_export(client, identifier, owner, "ofx")["BALAMT"] == ["0.00"]
        assert read_export(client, identifier, owner, "xlsx")["Resumo"][2][1] == 0


@pytest.mark.parametrize("case", ["A", "B", "Unicred", "BTG", "Sicoob", "PagBank", "Itau"])
@pytest.mark.parametrize("pro", [False, True], ids=["free", "pro"])
def test_download_and_empty_review_preserve_financial_state(tmp_path, case, pro):
    raw = {
        "A": lambda: (FIXTURES / "Extrato-A.pdf").read_bytes(),
        "B": lambda: (FIXTURES / "Extrato-B.pdf").read_bytes(),
        "Unicred": lambda: build_unicred_columns_pdf(first_balance_missing=True),
        "BTG": lambda: generate_native_text_pdf(tuple(tuple(page.splitlines()) for page in btg_summary_pages())),
        "Sicoob": lambda: grid_pdf(sicoob_without_closing(idle="after")),
        "PagBank": lambda: grid_pdf(pagbank_single_day()),
        "Itau": statement,
    }[case]()
    if pro:
        with worker_case(tmp_path, raw, include_batch_id=True) as (client, job, batch_id):
            context = {"job_id": job["job_id"], "batch_id": batch_id}
            if case in ("A", "B"):
                batch_url = f"/api/pro/conversion-batches/{batch_id}"
                reviewed = client.post(f"{batch_url}/jobs/{job['job_id']}/review", json={})
                assert reviewed.status_code == 200 and reviewed.json()["reviewed_at"]
                before = client.get(batch_url).json()["jobs"][0]
                response = client.post(f"/api/pro/convert-edits/{job['analysis_id']}",
                                       json={**context, "edits": [], "operation_id": "review-without-edits"})
                assert response.status_code == 200, response.text
                assert client.get(batch_url).json()["jobs"][0] == before
            verify_passive(client, job["result"]["analysis"], {}, tmp_path / "worker-analyses", case, context)
    else:
        with public_client(tmp_path) as client:
            owner = {"anonymous_fingerprint": "synthetic-passive-review"}
            response = client.post("/convert", data=owner, files={"file": ("synthetic.pdf", raw, "application/pdf")})
            assert response.status_code == 200, response.text
            verify_passive(client, response.json()["analysis"], owner, tmp_path / "analyses", case)
