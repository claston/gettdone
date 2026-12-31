"""Real Free and worker PRO downloads from the same fictional OCR graph."""
import re

import pytest

from app.application import pdf_parser
from app.application.parsers.ofx import parse_ofx_rows
from tests.h3_finance.reader import render
from tests.h3_finance.sicoob import ledger
from tests.http_runtime import LoopbackClient
from tests.test_passive_conversion import cents
from tests.test_review_balances import review
from tests.test_statement_review_parity import convert

pytestmark = pytest.mark.real_http


@pytest.mark.parametrize("pro", [False, True], ids=["free", "pro"])
def test_quoted_period_downloads_and_restore(tmp_path, monkeypatch, pro):
    downloads = []
    get = LoopbackClient.get

    def capture(self, *args, **kwargs):
        response = get(self, *args, **kwargs)
        if b"<STMTTRN>" in response.content:
            downloads.append(response.content)
        return response

    monkeypatch.setattr(LoopbackClient, "get", capture)
    monkeypatch.setenv("TEXTRACT_ENABLED", "true")
    monkeypatch.setenv("TEXTRACT_FORCE", "true")
    monkeypatch.setenv("TEXTRACT_TEMP_BUCKET", "synthetic-unused-bucket")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    originals = []
    for variant in (0, 1):
        doc = ledger("quoted_period", variant, 4321, year=2038)
        payload = dict(blocks=doc.rows[1], page_count=1, document_hash="synthetic", metrics={"textract_mode": "text"})
        monkeypatch.setattr(pdf_parser.TextractGateway, "analyze_pdf", lambda *a, **kw: payload)
        with review(tmp_path / str(variant), render("ocr", doc.rows), pro) as (initial, save, export, reopen):
            first = initial["preview_transactions"][0]
            command = dict(row_id=first["transaction_id"], description=first["description"], credit=43.21)
            versions = []
            for index, day in enumerate(("2038-07-03", "2038-07-04", "2038-07-03")):
                if index and not variant:
                    break
                action = {"action": "restore"} if index == 2 else {}
                current = save([dict(command, date=day, **action)]) if index else initial
                state = reopen()
                expected = [(day if i == 0 else fact.day, fact.cents, fact.memo) for i, fact in enumerate(doc.expected)]
                for rows in (current["preview_transactions"], state["preview_transactions"],
                             state["report_transactions"], export("csv")):
                    assert [(r["date"], cents(r["amount"]), r["description"]) for r in rows] == expected
                sheet = export("xlsx")
                assert [("-".join(reversed(r[0].split("-"))), cents(r[2] or 0) - cents(r[3] or 0), r[1])
                        for r in sheet["Conversao"][1:]] == expected
                assert [cents(r[1]) for r in sheet["Resumo"][1:3]] == [25600, 27973]
                ofx = export("ofx")
                assert ofx["BANKID"] == ["756"] and ofx["ACCTID"] == ["580024"] and ofx["CURDEF"] == ["BRL"]
                assert [d[:8] for d in ofx["DTPOSTED"]] == [r[0].replace("-", "") for r in expected]
                assert list(map(cents, ofx["TRNAMT"])) == [4321, -974, -974]
                assert list(map(cents, ofx["BALAMT"])) == [27973]
                assert [d[:8] for d in ofx["DTASOF"]] == ["20380705"]
                assert len(set(ofx["FITID"])) == 3
                versions.append(ofx)
                imported, _ = parse_ofx_rows(downloads[-1])
                # OFX retains the literal source memo. The preview and spreadsheet
                # use its normalized representation for this PDF.
                literal = [(day, 4321, "CONTRATO PERÍODO: 01/07/2037 - 31/07/2037"), *expected[1:]]
                assert [(r.date, cents(r.amount), r.description) for r in imported] == literal
                data, path = convert(tmp_path / f"reimport-{variant}-{index}", downloads[-1], "ofx")
                assert [(r.date, cents(r.amount), r.description) for r in data.preview_transactions] == literal
                assert re.findall(r"<FITID>([^<\r\n]+)", path.read_text(encoding="cp1252")) == ofx["FITID"]
            originals.append(versions[0])
            if variant:
                original, edited, restored = versions
                assert original == restored
                assert [a != b for a, b in zip(original["FITID"], edited["FITID"], strict=True)] == [True, False, False]
    assert originals[0] == originals[1]
