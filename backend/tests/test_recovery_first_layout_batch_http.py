"""Real HTTP exports for the synthetic recovery batch, including review policy."""

from dataclasses import replace

import pytest

from app.application.normalization.text import normalize_description_text
from app.application.parsers.ofx import parse_ofx_transactions
from tests.fixtures.positioned_cash_statements import positioned_pdf
from tests.fixtures.recovery_acceptance import grid_pdf
from tests.ocr_conversion_http_helpers import configure_ocr, public_client, worker_case
from tests.test_oct28_new_statement_failures import banrisul_month_source
from tests.test_pdf_parser_bradesco_card_web import native_pdf, statement_pages
from tests.test_recovery_first_layout_batch import CONTACT, banrisul_two_months, santander_basic_pages

pytestmark = pytest.mark.real_http


@pytest.mark.parametrize("case", ["banrisul", "banrisul_gap", "santander", "bradesco_card"])
def test_recovered_native_layouts_upload_report_and_export(case, tmp_path, monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    if case.startswith("banrisul"):
        source = banrisul_two_months(month="JUL" if case.endswith("gap") else "MAI")
        raw = grid_pdf([[(line.text, line.bbox["left"], line.bbox["top"]) for line in source.pages[0].lines]])
        count = 4
    elif case == "santander":
        raw, count = positioned_pdf(santander_basic_pages()), 4
    else:
        pages = statement_pages()
        pages[0] = pages[0].replace("03/01 LOJA", CONTACT + "03/01 LOJA")
        raw, count = native_pdf(pages), 7
    with public_client(tmp_path) as client:
        owner = {"anonymous_fingerprint": "fp-recovery-batch-" + case}
        response = client.post("/convert", data=owner, files={"file": ("synthetic.pdf", raw, "application/pdf")})
        assert response.status_code == 200, response.text
        data = response.json()["analysis"]
        assert data["transactions_total"] == count
        assert client.get(f"/report/{data['analysis_id']}", params=owner).status_code == 200
        exported = client.get(f"/convert-report/{data['analysis_id']}", params={**owner, "format": "ofx"})
        assert exported.status_code == 200
        assert exported.text.count("<STMTTRN>") == count
        if case == "banrisul_gap":
            assert data["opening_balance"] is data["closing_balance"] is None
            assert "<LEDGERBAL>" not in exported.text
            assert data["pdf_processing_metrics"]["export_recommendation"] == "review_recommended"
        if case == "bradesco_card":
            assert data["document_type"] == "credit_card_statement"
            assert data["opening_balance"] is data["closing_balance"] is None
        assert client.get("/report/an_nonexistent_recovery_batch", params=owner).status_code == 404


def test_banrisul_ocr_worker_preserves_full_pix_history_in_preview_and_ofx(tmp_path, monkeypatch):
    source = banrisul_month_source()
    page = source.pages[0]
    lines = [replace(line, text="NOME: HUBER SERVIÇOS FICTÍCIOS")
             if line.text == "NOME: FORNECEDOR FICTÍCIO" else line for line in page.lines]
    raw = configure_ocr(monkeypatch, replace(source, pages=[replace(page, lines=lines)]))

    with worker_case(tmp_path, raw, filename="banrisul-ficticio.pdf") as (client, job):
        analysis = job["result"]["analysis"]
        expected = "PIX NOME HUBER SERVICOS FICTICIOS"
        pix = analysis["preview_transactions"][0]
        assert (pix["description"], pix["amount"]) == (expected, -20)
        assert analysis["closing_balance"] == 130.01
        exported = client.get(f"/convert-report/{job['analysis_id']}", params={"format": "ofx"})
        assert exported.status_code == 200
        rows = parse_ofx_transactions(exported.content)
        row = rows[0]
        assert (normalize_description_text(row.description), row.amount, row.type) == (expected, -20, "outflow")
        assert row.description == "PIX NOME: HUBER SERVIÇOS FICTÍCIOS"
        assert b"<MEMO>PIX NOME: HUBER SERVI\xc7OS FICT\xcdCIOS\r\n" in exported.content
        assert [(r.date, r.amount, r.statement_account["ofx_source"]["fitid"]) for r in rows] == [
            ("2026-04-01", -20, "d5d8177bc6b6ca11f3feadaafcc98915"),
            ("2026-04-01", 50, "cd9475f0baf4af69f09eee5116a92598"),
            ("2026-04-02", 0.01, "bf41343d8e00e8c41cdba3a9a15d00b6"),
        ]
