"""Strictly scoped cash rows printed as paths, with no native text or OCR."""

import pytest

from app.application import pdf_parser
from app.application.errors import InvalidFileContentError
from app.application.pdf_review_guidance import build_pdf_review_guidance
from tests.fixtures.outlines_grid import print_grid


@pytest.fixture(autouse=True)
def no_external_reader(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


@pytest.mark.parametrize("scale,two", [(1, False), (0.8, True), (1.2, False)])
def test_colored_outlines_have_visible_signed_amounts_and_only_local_balance_checks(scale, two):
    result = pdf_parser.parse_pdf_transactions(print_grid(scale=scale, two=two))
    assert [r.amount for r in result.transactions] == [11, -5, 20, 7]
    assert [r.date for r in result.transactions] == [f"2031-03-0{v}" for v in (5, 4, 3, 2)]
    assert result.transactions[1].description == "COMPRA EMPRESA TESTE 000.000.000-00"
    assert all(r.source_regions and r.source_line_refs and r.running_balance is None for r in result.canonical_transactions)
    assert result.canonical_transactions[-1].source_page == (2 if two else 1)
    m = result.parse_metrics
    assert m["printed_balance_checks"] == 2
    assert m["partial_statement"] and m["balance_bounds_unavailable"]
    assert not m["financial_controls_validated"] and not m["textract_attempted"]
    assert m["export_recommendation"] == "review_recommended"
    assert all(r.external_reference_id is None for r in result.canonical_transactions)
    (part,) = result.document_parts
    assert part["requires_review"] and part["opening_scope"] == "unknown"
    assert [(v["kind"], v["amount"]) for v in part["balance_controls"]] == [
        ("aggregate", "95.00"),
        ("aggregate", "100.00"),
        ("aggregate", "80.00"),
    ]
    assert all(v["source_regions"][0]["page"] == v["page"] for v in part["balance_controls"])
    assert [i for i, r in enumerate(result.canonical_transactions) if "unbounded_cash_interval" in r.warnings] == [0, 3]
    note = build_pdf_review_guidance(dict(file_type="pdf", layout_inference_name=result.layout.layout_name, pdf_processing_metrics=m))
    assert "OFX" in note["message"] and "saldos" in note["message"]


@pytest.mark.parametrize(
    "fault",
    [
        "balance",
        "missing",
        "duplicate",
        "future",
        "color",
        "black",
        "clip",
        "overlay",
        "orphan",
        "mask_sign",
        "tail",
        "letter",
        "letter_date",
        "serif",
        "serif_date",
        "apostrophe",
        "detached",
        "strike",
        "divided",
        "heading:TOTAL",
        "heading:TOTAIS",
        "heading:PIX ENVIADO AGENDADO",
        "heading:PAGAMENTO PROGRAMADO",
        "heading:TRANSFERENCIA NAO EFETIVADA",
        "heading:DEBITO A CONFIRMAR",
    ],
)
def test_ambiguous_ink_incomplete_coverage_and_control_mismatches_do_not_publish(fault):
    with pytest.raises(InvalidFileContentError):
        pdf_parser.parse_pdf_transactions(print_grid(fault=fault))


def test_visual_page_limit_still_precedes_the_path_reader():
    with pytest.raises(pdf_parser.MaxPagesPerFileExceededError):
        pdf_parser.parse_pdf_transactions(print_grid(two=True), max_ocr_pages=1)


@pytest.mark.real_http
@pytest.mark.parametrize("worker", [True, False])
def test_downloads_preserve_signed_rows_and_review_without_issuing_a_global_balance(tmp_path, worker):
    from io import BytesIO

    from openpyxl import load_workbook

    from tests.ocr_conversion_http_helpers import public_client, worker_case

    raw = print_grid(two=True)
    args = {} if worker else {"anonymous_fingerprint": "vectors-http"}
    with worker_case(tmp_path, raw) if worker else public_client(tmp_path) as subject:
        if worker:
            client, job = subject
            analysis = job["result"]["analysis"]
        else:
            client = subject
            response = client.post("/convert", data=args, files={"file": ("extrato.pdf", raw, "application/pdf")})
            assert response.status_code == 200
            analysis = response.json()["analysis"]
        assert analysis["transactions_total"] == 4
        assert analysis.get("opening_balance") is None and analysis.get("closing_balance") is None
        assert analysis.get("account_number") is None and analysis.get("bank_code") is None
        assert analysis["review_guidance"]["category"] == "validation_incomplete"
        assert len(analysis["document_parts"][0]["balance_controls"]) == 3
        assert [r["amount"] for r in analysis["preview_transactions"]] == [11, -5, 20, 7]

        def download(fmt):
            response = client.get("/convert-report/" + analysis["analysis_id"], params={**args, "format": fmt})
            assert response.status_code == 200
            return response.content

        ofx = download("ofx")
        assert ofx.count(b"<FITID>") == 4 and b"<TRNAMT>-5.00" in ofx and b"<LEDGERBAL>" not in ofx
        assert b"EMPRESA TESTE" in download("csv")
        sheet = load_workbook(BytesIO(download("xlsx"))).active
        assert any("EMPRESA TESTE" in str(cell.value) for row in sheet for cell in row)
