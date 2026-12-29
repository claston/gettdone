"""Check the downloaded bytes over loopback, including regeneration and reimport."""
import re

import pytest

from app.application.parsers.ofx import parse_ofx_rows
from tests.h3_finance.temporal import BOOK
from tests.http_runtime import LoopbackClient
from tests.ocr_conversion_http_helpers import configure_ocr, public_client, worker_case
from tests.test_ocr_date_ownership import source
from tests.test_passive_conversion import cents
from tests.test_review_balances import review
from tests.test_statement_review_parity import convert

pytestmark = pytest.mark.real_http


@pytest.mark.parametrize("pro", [False, True])
def test_day_downloads(tmp_path, monkeypatch, pro):
    downloaded = []
    get = LoopbackClient.get

    def capture(self, *args, **kwargs):
        response = get(self, *args, **kwargs)
        if b"<STMTTRN>" in response.content:
            downloaded.append(response.content)
        return response

    monkeypatch.setattr(LoopbackClient, "get", capture)
    raw = configure_ocr(monkeypatch, source(top=.335, grouped=True, split=True))
    with review(tmp_path, raw, pro) as (initial, save, export, reopen):
        row = initial["preview_transactions"][1]
        command = dict(row_id=row["transaction_id"], description="PIX FREVO", debit=4.24, document_number="4000001")
        versions = []
        for i, day in enumerate(("2026-09-03", "2026-09-02", "2026-09-03")):
            action = {"action": "restore"} if i == 2 else {}
            current = save([dict(command, date=day, **action)]) if i else initial
            state = reopen()
            expected = [(day if j == 1 else f.day, f.cents, f.memo, f.ref) for j, f in enumerate(BOOK)]
            for rows in (current["preview_transactions"], state["preview_transactions"], state["report_transactions"], export("csv")):
                assert [(r["date"], cents(r["amount"]), r["description"], r["document_number"]) for r in rows] == expected
            assert [r["source_page"] for r in state["preview_transactions"]] == [1, 1, 2]
            sheet = export("xlsx")
            assert [("-".join(reversed(r[0].split("-"))), cents(r[2] or 0) - cents(r[3] or 0), r[1], r[5])
                    for r in sheet["Conversao"][1:]] == expected
            assert [cents(r[1]) for r in sheet["Resumo"][1:3]] == [100000, 104695]
            assert [cents(r[2]) for r in export("report")] == [4695, -424, 424]
            ofx = export("ofx")
            assert ofx == export("ofx")
            assert ofx["BANKID"] == ["237"] and ofx["ACCTID"] == ["0000000"]
            assert [d[:8] for d in ofx["DTPOSTED"]] == [r[0].replace("-", "") for r in expected]
            assert list(map(cents, ofx["TRNAMT"])) == [4695, -424, 424]
            assert list(map(cents, ofx["BALAMT"])) == [104695]
            assert [d[:8] for d in ofx["DTASOF"]] == ["20260903"]
            assert len(set(ofx["FITID"])) == 3
            versions.append(ofx)
            imported, _ = parse_ofx_rows(downloaded[-1])
            assert [(r.date, cents(r.amount), r.description, r.document_number) for r in imported] == expected
            data, path = convert(tmp_path / f"reimport-{i}", downloaded[-1], "ofx")
            assert [(r.date, cents(r.amount)) for r in data.preview_transactions] == [r[:2] for r in expected]
            assert re.findall(r"<FITID>([^<\r\n]+)", path.read_text(encoding="cp1252")) == ofx["FITID"]
        original, changed, restored = versions
        assert original == restored
        assert [a != b for a, b in zip(original["FITID"], changed["FITID"], strict=True)] == [False, True, False]


def test_unresolved_day_prevents_partial_delivery(tmp_path, monkeypatch):
    raw = configure_ocr(monkeypatch, source(top=.346, last=.352))
    with public_client(tmp_path) as client:
        response = client.post("/convert", data={"anonymous_fingerprint": "synthetic-day"},
                               files={"file": ("book.pdf", raw, "application/pdf")})
        assert response.status_code == 400 and "analysis_id" not in response.json()
        assert "data" in response.json()["detail"].lower()
    with worker_case(tmp_path, raw, expected_status="failed") as (_, job):
        assert not job.get("result")
    assert not list(tmp_path.rglob("converted.*"))
