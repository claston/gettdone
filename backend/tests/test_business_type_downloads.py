"""Synthetic Free and PRO publication, including CHECKNUM and restoration."""
import re

import pytest

from app.application.parsers.ofx import parse_ofx_rows
from tests.http_runtime import LoopbackClient
from tests.ocr_conversion_http_helpers import public_client, worker_case
from tests.test_business_type_columns import physical
from tests.test_passive_conversion import cents
from tests.test_review_balances import review
from tests.test_statement_review_parity import convert

pytestmark = pytest.mark.real_http


@pytest.mark.parametrize("pro", [False, True])
@pytest.mark.parametrize("typed", [False, True])
def test_business_downloads(tmp_path, monkeypatch, pro, typed):
    first = (("09/03/2025", "ESTORNO TARIFA", "0012", "Crédito", "27,13", "105,13") if typed else
             ("09/03/2025", "TARIFA CARTÃO 1234 CRÉDITO", "", "", "-27,13", "50,87"))
    raw = physical(first, shuffled=True)
    expected = [("2025-03-09", 2713 if typed else -2713, "ESTORNO TARIFA" if typed else "TARIFA CARTAO 1234 CREDITO",
                 "0012" if typed else ""), ("2025-03-08", 800, "PIX RECEBIDO", "888002")]
    downloaded = []
    get = LoopbackClient.get

    def capture(self, *args, **kwargs):
        response = get(self, *args, **kwargs)
        if b"<STMTTRN>" in response.content:
            downloaded.append(response.content)
        return response

    monkeypatch.setattr(LoopbackClient, "get", capture)

    def signature(rows):
        return [(r["date"], cents(r["amount"]), r["description"], r.get("document_number") or "") for r in rows]

    with review(tmp_path, raw, pro) as (analysis, save, export, reopen):
        state = reopen()
        for rows in (analysis["preview_transactions"], state["preview_transactions"], state["report_transactions"]):
            assert signature(rows) == expected
            assert [(r["source_page"], r["source_line"]) for r in rows] == [(1, 8), (1, 9)]
        assert analysis["pdf_processing_metrics"]["export_recommendation"] == "review_recommended"
        assert cents(analysis["net_total"]) == (3513 if typed else -1913)
        limits = (7000, 10513 if typed else 5087)
        assert tuple(cents(analysis[k]) for k in ("opening_balance", "closing_balance")) == limits
        csv = export("csv")
        assert signature(csv) == expected
        book = export("xlsx")
        assert tuple(cents(r[1]) for r in book["Resumo"][1:3]) == limits
        assert [("-".join(reversed(r[0].split("-"))), cents(r[2] or 0) - cents(r[3] or 0), r[1], r[5] or "")
                for r in book["Conversao"][1:]] == expected
        ofx = export("ofx")
        assert [cents(v) for v in ofx["BALAMT"]] == [limits[1]]
        assert [v[:8] for v in ofx["DTASOF"]] == ["20250309"]
        assert re.findall(r"<CHECKNUM>([^<\r\n]+)", downloaded[-1].decode("cp1252")) == [r[3] for r in expected if r[3]]
        imported, _ = parse_ofx_rows(downloaded[-1])
        assert [(r.date, cents(r.amount), r.document_number or "") for r in imported] == [(d, v, n) for d, v, _, n in expected]
        assert [r.description for r in imported] == ofx["MEMO"] == [first[1], "PIX RECEBIDO"]
        assert [r.statement_account["ofx_source"]["fitid"] for r in imported] == ofx["FITID"]
        row = analysis["preview_transactions"][0]
        edit = {"row_id": row["transaction_id"], "date": row["date"], "description": "Operação revista",
                "credit" if typed else "debit": abs(row["amount"])}
        save([edit])
        revised = export("ofx")
        ids = revised["FITID"]
        assert ids[0] != ofx["FITID"][0] and ids[1:] == ofx["FITID"][1:]
        assert revised["MEMO"] == ["Operação revista", "PIX RECEBIDO"]
        assert revised["TRNAMT"] == ofx["TRNAMT"]
        assert signature(reopen()["report_transactions"]) == signature(export("csv"))
        assert [r[1] for r in export("xlsx")["Conversao"][1:]] == [r["description"] for r in export("csv")]
        save([{"row_id": row["transaction_id"], "action": "delete"}])
        assert export("ofx")["FITID"] == ids[1:]
        assert signature(export("csv")) == expected[1:]
        assert [(r[1], cents(r[2]), r[5]) for r in export("xlsx")["Conversao"][1:]] == [("PIX RECEBIDO", 800, "888002")]
        state = reopen()
        for rows in (state["preview_transactions"], state["report_transactions"]):
            assert [r["is_deleted"] for r in rows] == [True, False]
            assert rows[0]["description"] == "Operação revista"
            assert signature(rows[1:]) == expected[1:]
        save([{**edit, "action": "restore", "description": row["description"]}])
        assert export("ofx") == ofx
        assert export("csv") == csv
        assert export("xlsx")["Conversao"] == book["Conversao"]
        assert signature(reopen()["report_transactions"]) == expected
        data, path = convert(tmp_path / "reimport", downloaded[-1], "ofx")
        assert [(r.date, cents(r.amount), r.description, r.document_number or "")
                for r in data.preview_transactions] == [(d, v, m, n) for (d, v, _, n), m in zip(expected, ofx["MEMO"], strict=True)]
        assert re.findall(r"<FITID>([^<\r\n]+)", path.read_text(encoding="cp1252")) == ofx["FITID"]


def test_conflicting_type_prevents_partial_downloads(tmp_path):
    raw = physical(("09/03/2025", "AJUSTE", "77", "Crédito", "-27,13", "50,87"))
    with public_client(tmp_path) as client:
        response = client.post("/convert", data={"anonymous_fingerprint": "synthetic-type"},
                               files={"file": ("case.pdf", raw, "application/pdf")})
        assert response.status_code == 400 and "analysis_id" not in response.json()
    with worker_case(tmp_path, raw, expected_status="failed") as (_, job):
        assert not job.get("result")
    assert not list(tmp_path.rglob("converted.*"))
