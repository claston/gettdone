"""Loopback Free and PRO. Compare authorized versions against the synthetic books."""
import re
from dataclasses import replace

import pytest

from app.application.parsers.ofx import parse_ofx_rows
from tests.h3_finance.narratives import ledger
from tests.h3_finance.reader import render
from tests.http_runtime import LoopbackClient
from tests.ocr_conversion_http_helpers import public_client, worker_case
from tests.test_passive_conversion import cents
from tests.test_review_balances import review
from tests.test_statement_review_parity import convert

pytestmark = pytest.mark.real_http


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    for name in ("TEXTRACT_ENABLED", "PDF_OCR_ENABLED", "AI_RECOVERY_BEDROCK_ENABLED"):
        monkeypatch.setenv(name, "false")


@pytest.mark.parametrize("kind", ["narrative", "footer", "memo"])
@pytest.mark.parametrize("pro", [False, True], ids=["free", "pro"])
def test_narrative_downloads(tmp_path, monkeypatch, pro, kind):
    doc = ledger(kind, 1)
    downloaded = []
    get = LoopbackClient.get

    def capture(self, *args, **kwargs):
        response = get(self, *args, **kwargs)
        if b"<STMTTRN>" in response.content:
            downloaded.append(response.content)
        return response

    monkeypatch.setattr(LoopbackClient, "get", capture)
    with review(tmp_path, render("pdf", doc.rows), pro) as (initial, save, export, reopen):
        debit = next(i for i, fact in enumerate(doc.expected) if fact.cents < 0)
        target = doc.expected[debit]
        command = dict(row_id=initial["preview_transactions"][debit]["transaction_id"], date=target.day,
                       description=target.memo, debit=36.99, document_number=target.ref or None)
        versions = []
        for stage in ("original", "edit", "delete", "restore"):
            book = list(doc.expected)
            if stage == "edit":
                book[debit] = replace(target, memo="PAGAMENTO REVISTO")
                save([dict(command, description=book[debit].memo)])
            elif stage == "delete":
                book.pop(debit)
                save([dict(row_id=command["row_id"], action="delete")])
            elif stage == "restore":
                save([dict(command, action="restore")])
            stored = reopen()
            expected = [(f.day, f.cents, f.memo, f.ref) for f in book]
            for rows in (stored["preview_transactions"], stored["report_transactions"], export("csv")):
                assert [(r["date"], cents(r["amount"]), r["description"], r.get("document_number") or "")
                        for r in rows if not r.get("is_deleted")] == expected
            sheet = export("xlsx")
            assert [("-".join(reversed(r[0].split("-"))), cents(r[2] or 0) - cents(r[3] or 0), r[1], (r[5] if len(r) > 5 else "") or "")
                    for r in sheet["Conversao"][1:]] == expected
            assert [cents(r[2]) for r in export("report")] == [f.cents for f in book]
            ofx = export("ofx")
            assert ofx == export("ofx")
            assert [cents(v) for v in ofx["TRNAMT"]] == [f.cents for f in book]
            assert [d[:8] for d in ofx["DTPOSTED"]] == [f.day.replace("-", "") for f in book]
            assert len(ofx["FITID"]) == len(set(ofx["FITID"])) == len(book)
            assert ofx["BANKID"] == [{"memo": "001", "narrative": "033", "footer": "000"}[kind]]
            assert ofx["ACCTID"] == ["0000120" if kind == "memo" else "000000"]
            wire = downloaded[-1].decode("cp1252")
            assert re.findall(r"<BRANCHID>(\d+)", wire) == ["00010" if kind == "memo" else "0001"]
            # No statement currency is published by these three layouts.
            assert not ofx["CURDEF"]
            if stage in ("original", "restore"):
                assert tuple(t["source_page"] for t in stored["preview_transactions"]) == doc.pages
                assert [cents(r[1]) if r[1] is not None else None for r in sheet["Resumo"][1:3]] == [
                    doc.bounds.opening, doc.bounds.closing]
                assert list(map(cents, ofx["BALAMT"])) == ([] if doc.bounds.closing is None else [doc.bounds.closing])
                assert wire.count("<LEDGERBAL>") == int(doc.bounds.day is not None)
                assert [d[:8] for d in ofx["DTASOF"]] == ([doc.bounds.day.replace("-", "")] if doc.bounds.day else [])
            if stage == "original":
                assert stored["pdf_processing_metrics"]["export_recommendation"] == (
                    "safe_to_export" if doc.validated else "review_recommended")
            versions.append(ofx["FITID"])
            imported, _ = parse_ofx_rows(downloaded[-1])
            source = [(d, v, memo.replace("REF ", "REF. "), ref) for d, v, memo, ref in expected]
            if kind == "footer":
                source = [(d, v, memo.replace("PIX ENVIADO", "Pix enviado").replace("PIX RECEBIDO", "Pix recebido"), ref)
                          for d, v, memo, ref in expected]
            assert [(r.date, cents(r.amount), r.description, r.document_number or "") for r in imported] == source
            data, path = convert(tmp_path / stage, downloaded[-1], "ofx")
            assert [(r.date, cents(r.amount), r.description, r.document_number or "") for r in data.preview_transactions] == source
            assert re.findall(r"<FITID>([^<\r\n]+)", path.read_text(encoding="cp1252")) == ofx["FITID"]
        original, edited, deleted, restored = versions
        assert original == restored
        assert [i for i, (a, b) in enumerate(zip(original, edited, strict=True)) if a != b] == [debit]
        assert deleted == original[:debit] + original[debit+1:]


def test_illegible_group_prevents_partial_download(tmp_path):
    first, last = ledger("narrative", 1).rows
    raw = render("pdf", (first, ("## de abril de 2025", last[-1])))
    with public_client(tmp_path) as client:
        response = client.post("/convert", data={"anonymous_fingerprint": "synthetic-group"},
                               files={"file": ("book.pdf", raw, "application/pdf")})
        assert response.status_code == 400 and "analysis_id" not in response.json()
        assert "data" in response.json()["detail"].lower()
    with worker_case(tmp_path, raw, expected_status="failed") as (_, job):
        assert not job.get("result")
    assert not list(tmp_path.rglob("converted.*"))
