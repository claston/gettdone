"""Synthetic loopback deliveries with duplicate debits, opposing memos and independent cents."""

import re

import pytest

from app.application.parsers.ofx import parse_ofx_rows
from tests.h3_finance.reader import render
from tests.http_runtime import LoopbackClient
from tests.ocr_conversion_http_helpers import public_client, worker_case
from tests.test_passive_conversion import cents
from tests.test_review_balances import review
from tests.test_statement_review_parity import convert

pytestmark = pytest.mark.real_http
MEDIA = {"csv": "text/csv", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
DAY = "2026-05-14"
ROWS = (
    ("Data", "Histórico", "Valor", "D/C", "Documento"),
    (DAY, "PIX RECEBIDO", "R$ (12,34)", "", "010"),
    (DAY, "PIX RECEBIDO", "12,34 D", "D", "010"),
    (DAY, "PAGAMENTO", "25,00", "Créd.", "011"),
    (DAY, "AJUSTE", "0,01", "D", "012"),
)
ORIGINAL = [-1234, -1234, 2500, -1]


@pytest.mark.parametrize("fmt", MEDIA)
@pytest.mark.parametrize("pro", [False, True])
def test_structured_downloads(tmp_path, monkeypatch, pro, fmt):
    downloaded = []
    get = LoopbackClient.get

    def capture(self, *args, **kwargs):
        response = get(self, *args, **kwargs)
        if b"<STMTTRN>" in response.content:
            downloaded.append(response.content)
        return response

    monkeypatch.setattr(LoopbackClient, "get", capture)
    with review(tmp_path, render(fmt, ROWS), pro, filename="book." + fmt, content_type=MEDIA[fmt]) as (analysis, save, export, reopen):
        first = analysis["preview_transactions"][0]
        command = {"row_id": first["transaction_id"], "date": DAY, "description": "PIX RECEBIDO", "document_number": "010"}
        identities = []
        for i, expected in enumerate((ORIGINAL, [1235, -1234, 2500, -1], ORIGINAL)):
            current = analysis if not i else save([{**command, **({"credit": 12.35} if i == 1 else {"debit": 12.34})}])
            stored = reopen()
            book = [(DAY, v, r[1], r[4]) for v, r in zip(expected, ROWS[1:], strict=True)]
            for rows in (current["preview_transactions"], stored["preview_transactions"], stored["report_transactions"], export("csv")):
                assert [(r["date"], cents(r["amount"]), r["description"], r["document_number"]) for r in rows] == book
            assert cents(stored["net_total"]) == sum(expected)
            assert stored["opening_balance"] is stored["closing_balance"] is None
            sheet = export("xlsx")
            assert [("-".join(reversed(r[0].split("-"))), cents(r[2] or 0) - cents(r[3] or 0), r[1], r[5])
                    for r in sheet["Conversao"][1:]] == book
            assert [cents(r[2]) for r in export("report")] == expected
            ofx = export("ofx")
            assert ofx == export("ofx")
            assert not ofx["BALAMT"] and [cents(t) for t in ofx["TRNAMT"]] == expected
            assert [d[:8] for d in ofx["DTPOSTED"]] == ["20260514"] * 4
            assert len(set(ofx["FITID"])) == 4
            identities.append(ofx["FITID"])
            imported, _ = parse_ofx_rows(downloaded[-1])
            assert [(r.date, cents(r.amount), r.description, r.document_number) for r in imported] == book
            assert [r.statement_account["ofx_source"]["fitid"] for r in imported] == ofx["FITID"]
            data, path = convert(tmp_path / f"reimport-{i}", downloaded[-1], "ofx")
            assert [cents(r.amount) for r in data.preview_transactions] == expected
            assert re.findall(r"<FITID>([^<\r\n]+)", path.read_text(encoding="cp1252")) == ofx["FITID"]
        original, changed, restored = identities
        assert restored == original
        assert changed[0] not in original and changed[1] == original[0] and changed[2:] == original[2:]


@pytest.mark.parametrize("fmt,bad", [("csv", "1,0?"), ("xlsx", "+1,01")])
def test_damaged_row_prevents_partial_publication(tmp_path, fmt, bad):
    raw = render(fmt, (*ROWS, (DAY, "PIX", bad, "D", "013")))
    filename = "book." + fmt
    with public_client(tmp_path) as client:
        response = client.post("/convert", data={"anonymous_fingerprint": "synthetic-dir"}, files={"file": (filename, raw, MEDIA[fmt])})
        assert response.status_code == 400 and "analysis_id" not in response.json()
        assert "Confira" in response.json()["detail"]
    with worker_case(tmp_path, raw, filename=filename, content_type=MEDIA[fmt], expected_status="failed") as (_, job):
        assert not job.get("result")
    assert not list(tmp_path.rglob("converted.*"))


def test_reconcile_does_not_match_opposite_directions_by_memo(tmp_path):
    raw = render("xlsx", (("Data", "Histórico", "Valor", "Natureza"), (DAY, "PAGAMENTO", 13.57, "C")))
    with public_client(tmp_path) as client:
        for amount, count in (("13,57", 0), ("+13,57", 1)):
            bank = render("csv", (("Data", "Histórico", "Valor", "D/C"), (DAY, "PAGAMENTO", amount, "C" if count else "D")))
            response = client.post("/reconcile", data={"anonymous_fingerprint": "synthetic-reconcile"}, files={
                "bank_file": ("bank.csv", bank, MEDIA["csv"]), "sheet_file": ("sheet.xlsx", raw, MEDIA["xlsx"]),
            })
            assert response.status_code == 200
            body = response.json()
            assert [cents(r["amount"]) for r in body["normalization_preview"]] == [1357 if count else -1357, 1357]
            assert body["exact_matches_count"] == count
