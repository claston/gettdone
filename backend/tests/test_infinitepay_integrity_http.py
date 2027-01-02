"""Check the financial boundary in both products, including regenerated artifacts."""
import pytest

from app.application.parsers.ofx import parse_ofx_transactions
from tests.fixtures.recovery_acceptance import grid_pdf
from tests.ocr_conversion_http_helpers import public_client, worker_case
from tests.test_infinitepay_integrity import NATIVE, ordered, posting, sheets
from tests.test_passive_conversion import read_export

pytestmark = pytest.mark.real_http
EXPECTED = [("2026-08-04", 42, "PIX NORTE RECEBIDO"), ("2026-08-05", -13, "PIX SUL ENVIADO")]


def mixed_pdf():
    cells = [(t, x, .59 if t == "SUL" else y) for t, x, y in NATIVE]
    cells += [("Agência: 0012 Conta: 00887-6", .03, .12), ("Situação: Cancelada", .62, .445)]
    return grid_pdf(ordered(cells + posting(.42, "10:34", "LESTE", "Compra", "- 4,08")))


def verify(client, analysis, owner, context):
    identifier = analysis["analysis_id"]
    assert (analysis["bank_branch"], analysis["account_number"]) == ("0012", "00887-6")
    assert (analysis["opening_balance"], analysis["closing_balance"]) == (100, 129)
    assert (analysis["total_inflows"], analysis["total_outflows"]) == (42, -13)
    initial = analysis["preview_transactions"]
    assert [(r["date"], r["amount"], r["description"]) for r in initial] == EXPECTED
    assert [r["running_balance"] for r in initial] == [142, 129]
    assert all(r["source_page"] == 1 and r["source_line"] for r in initial)
    path = ("/api/pro" if context else "") + f"/convert-edits/{identifier}"
    original = read_export(client, identifier, owner, "ofx")
    assert original["BANKID"] == ["542"] and original["ACCTID"] == ["008876"]
    assert len(set(original["FITID"])) == 2
    assert original["BALAMT"] == ["129.00"]
    for description in (None, "Conferido", EXPECTED[1][2]):
        edits = [] if description is None else [
            {"row_id": initial[1]["transaction_id"], "date": EXPECTED[1][0], "debit": 13, "description": description}
        ]
        response = client.post(path, params=owner, json={**context, "edits": edits})
        assert response.status_code == 200, response.text
        expected = [EXPECTED[0], (*EXPECTED[1][:2], description or EXPECTED[1][2])]
        rows = response.json()["preview_transactions"]
        assert [(r["date"], r["amount"], r["description"]) for r in rows] == expected
        assert [r["transaction_id"] for r in rows] == [r["transaction_id"] for r in initial]
        csv = read_export(client, identifier, owner, "csv")
        assert [(r["date"], float(r["amount"]), r["description"]) for r in csv] == expected
        sheet = read_export(client, identifier, owner, "xlsx")["Conversao"][1:]
        assert [(r[1], r[2], r[3], r[4]) for r in sheet] == [
            (expected[0][2], 42, None, 142), (expected[1][2], None, 13, 129),
        ]
        raw = client.get(f"/convert-report/{identifier}", params={**owner, "format": "ofx"})
        assert raw.status_code == 200
        # OFX retains the source spelling of unedited MEMOs. The preview uses uppercase.
        assert [(t.date, t.amount, t.description.upper()) for t in parse_ofx_transactions(raw.content)] == [
            (day, amount, text.upper()) for day, amount, text in expected
        ]
        if description is None:
            assert original["MEMO"] == ["Pix NORTE Recebido", "Pix SUL Enviado"]
        ofx = read_export(client, identifier, owner, "ofx")
        assert ofx["FITID"][0] == original["FITID"][0]
        assert (ofx["FITID"] == original["FITID"]) == (description != "Conferido")


@pytest.mark.parametrize("pro", [False, True])
def test_mixed_report_preserves_only_posted_occurrences_through_review_and_reimport(tmp_path, pro):
    raw = mixed_pdf()
    if pro:
        with worker_case(tmp_path, raw, include_batch_id=True) as (client, job, batch):
            verify(client, job["result"]["analysis"], {}, {"batch_id": batch, "job_id": job["job_id"]})
    else:
        with public_client(tmp_path) as client:
            owner = {"anonymous_fingerprint": "synthetic-signed-grid"}
            r = client.post("/convert", data=owner, files={"file": ("grid.pdf", raw, "application/pdf")})
            assert r.status_code == 200, r.text
            verify(client, r.json()["analysis"], owner, {})


@pytest.mark.parametrize("pages,reason", [
    ([NATIVE + [("Situação: Não efetivada", .03, .15)]], "efetivadas"),
    (sheets("0208", "0209"), "mesma conta"),
    ([NATIVE + [("SEM VÍNCULO", .43, .59)]], "associar"),
])
def test_ambiguous_scope_never_creates_downloads(tmp_path, pages, reason):
    raw = grid_pdf(ordered(*pages))
    with public_client(tmp_path) as client:
        r = client.post("/convert", data={"anonymous_fingerprint": "synthetic-rejection"},
                        files={"file": ("grid.pdf", raw, "application/pdf")})
        assert r.status_code == 400 and reason in r.json()["detail"]
    with worker_case(tmp_path, raw, expected_status="failed") as (_, job):
        assert not job.get("result")
    assert not list(tmp_path.rglob("analysis.json"))
