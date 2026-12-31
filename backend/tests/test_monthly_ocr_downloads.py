"""Synthetic December/January rollover, including the delivered Free and PRO files."""

from dataclasses import replace

import pytest

from tests.fixtures.monthly_rollover import BOOK, CLOSING, OPENING, extraction
from tests.http_runtime import LoopbackClient
from tests.ocr_conversion_http_helpers import public_client, worker_case
from tests.ofx_response_helpers import fixed_ofx_clock
from tests.test_image_statement_print_wrapper import configure_gateway, printed_image_pdf
from tests.test_ofx_accounts import fields
from tests.test_passive_conversion import cents
from tests.test_review_balances import review
from tests.test_statement_review_parity import convert

pytestmark = pytest.mark.real_http

# Independent REL-02.6.5.1 vectors, computed with .NET SHA256 for 237/5432/1234569,
# CHECKING, no currency. The two credits differ only in their posting date.
FITIDS = [
    "5ee0f95af704342c14ce7d57cba4871b", "5daf5dab3c5161639bd947f5988143d9",
    "e46e3bb7ca08ac6ff1c8dd51e7de4bdd", "89ec2bb6e0256e332e99e0db714c18f6",
]
EDITED = "9a180af59e4c0b5cd78be35f8be220c0"


@pytest.fixture
def downloaded(monkeypatch):
    files = []
    get = LoopbackClient.get

    def capture(self, *args, **kwargs):
        response = get(self, *args, **kwargs)
        if b"<STMTTRN>" in response.content:
            files.append(response.content)
        return response

    monkeypatch.setattr(LoopbackClient, "get", capture)
    return files


def preview(book):
    return [(d, v, m.replace("É", "E").replace("/", " "), ref, page) for d, v, m, ref, page in book]


def check_downloads(export, downloaded, book, ids, root):
    expected = [r[:4] for r in preview(book)]
    assert [(r["date"], cents(r["amount"]), r["description"], r["document_number"]) for r in export("csv")] == expected
    sheet = export("xlsx")
    assert [("-".join(reversed(r[0].split("-"))), cents(r[2] or 0) - cents(r[3] or 0), r[1], r[5])
            for r in sheet["Conversao"][1:]] == expected
    assert [cents(r[1]) for r in sheet["Resumo"][1:3]] == [OPENING, CLOSING]
    ofx = export("ofx")
    raw = downloaded.pop()
    wire = raw.decode("cp1252")
    assert ofx["BANKID"] == ["237"] and fields(wire, "BRANCHID") == ["5432"] and ofx["ACCTID"] == ["1234569"]
    assert ofx["CURDEF"] == ofx["DTSTART"] == ofx["DTEND"] == []
    assert wire.count("<LEDGERBAL>") == 1 and [cents(v) for v in ofx["BALAMT"]] == [CLOSING]
    assert [d[:8] for d in ofx["DTASOF"]] == ["20330102"]
    assert ofx["FITID"] == ids
    assert [(d[:8], cents(v), m, ref) for d, v, m, ref in zip(
        ofx["DTPOSTED"], ofx["TRNAMT"], ofx["MEMO"], fields(wire, "CHECKNUM"), strict=True,
    )] == [(d.replace("-", ""), v, m, ref) for d, v, m, ref, _ in book]
    data, path = convert(root, raw, "ofx")
    assert [(r.date, cents(r.amount), r.description, r.document_number) for r in data.preview_transactions] == [r[:4] for r in book]
    assert fields(path.read_text(encoding="cp1252"), "FITID") == ids
    return raw


@pytest.mark.parametrize("pro", [False, True], ids=["free", "pro"])
@fixed_ofx_clock
def test_monthly_review_and_downloads(tmp_path, monkeypatch, pro, downloaded):
    gateway = configure_gateway(monkeypatch, extraction())
    with review(tmp_path, printed_image_pdf(pages=2), pro) as (initial, save, export, reopen):
        gateway.assert_called_once()
        assert (initial["bank_code"], initial["bank_branch"], initial["account_number"]) == ("237", "5432", "123456-9")
        reversal = initial["preview_transactions"][2]
        command = dict(row_id=reversal["transaction_id"], date="2032-12-30", description="ESTORNO LINHO", document_number="5012347")

        def verify(stage, current, book, ids, difference=None):
            state = reopen()
            for rows in (current["preview_transactions"], state["preview_transactions"], state["report_transactions"]):
                assert [(r["date"], cents(r["amount"]), r["description"], r["document_number"], r["source_page"])
                        for r in rows if not r.get("is_deleted")] == preview(book)
            assert cents(state["net_total"]) == sum(r[1] for r in book)
            assert [cents(state[k]) for k in ("opening_balance", "closing_balance")] == [OPENING, CLOSING]
            if not pro:
                assert [cents(r[2]) for r in export("report")] == [r[1] for r in book]
            metrics = state["pdf_processing_metrics"]
            assert metrics["financial_controls_validated"] == int(difference is None)
            if difference is None:
                assert not state.get("statement_balance_check")
            else:
                assert metrics["export_recommendation"] == "review_recommended"
                assert cents(current["statement_balance_check"]["difference"]) == difference
            return check_downloads(export, downloaded, book, ids, tmp_path / stage)

        original = verify("original", initial, BOOK, FITIDS)
        edited = save([dict(command, credit=14.01)])
        revised = (*BOOK[:2], (BOOK[2][0], 1401, *BOOK[2][2:]), BOOK[3])
        verify("edited", edited, revised, [*FITIDS[:2], EDITED, FITIDS[3]], -1)
        deleted = save([dict(row_id=command["row_id"], action="delete")])
        verify("deleted", deleted, BOOK[:2] + BOOK[3:], FITIDS[:2] + FITIDS[3:], 1400)
        restored = save([dict(command, credit=14, action="restore")])
        assert verify("restored", restored, BOOK, FITIDS) == original


@pytest.mark.parametrize("pro", [False, True], ids=["free", "pro"])
def test_local_mismatch_keeps_book_under_review(tmp_path, monkeypatch, pro, downloaded):
    source = extraction(fault="mismatch")
    words = source.pages[1].words
    words[:] = [replace(word, confidence=50) if word.text == "LOJA" else word for word in words]
    configure_gateway(monkeypatch, source)
    with review(tmp_path, printed_image_pdf(pages=2), pro) as (initial, _, export, reopen):
        assert "histórico" in initial["review_guidance"]["message"].lower()
        assert initial["review_guidance"]["category"] == "financial_discrepancy"
        for state in (initial, reopen()):
            metrics = state["pdf_processing_metrics"]
            assert not metrics["financial_controls_validated"]
            assert metrics["balance_validation_status"] == "review_required"
            assert metrics["export_recommendation"] == "review_recommended"
            assert any("financial_validation_failed" in r["warning_types"] for r in state["preview_transactions"])
            assert [i for i, row in enumerate(state["preview_transactions"])
                    if "ocr_description_confidence_unconfirmed" in row["warning_types"]] == [1]
        check_downloads(export, downloaded, BOOK, FITIDS, tmp_path / "reimport")


def test_missing_month_prevents_partial_publication(tmp_path, monkeypatch):
    gateway = configure_gateway(monkeypatch, extraction(fault="missing_month"))
    raw = printed_image_pdf(pages=2)
    with public_client(tmp_path) as client:
        response = client.post("/convert", data={"anonymous_fingerprint": "monthly-synthetic"},
                               files={"file": ("book.pdf", raw, "application/pdf")})
        assert response.status_code == 400 and "analysis_id" not in response.json()
        assert "mês" in response.json()["detail"].lower()
    with worker_case(tmp_path, raw, expected_status="failed") as (_, job):
        assert not job.get("result") and not job.get("analysis_id")
        assert "mês" in job["error_message"].lower()
    assert gateway.call_count == 2
    assert not list(tmp_path.rglob("converted.*"))
    assert not list(tmp_path.rglob("report.xlsx"))
