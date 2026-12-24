"""PF19/20 through persistence, review and the three real downloads."""
import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from tests.ocr_conversion_http_helpers import public_client, worker_case
from tests.test_passive_conversion import cents
from tests.test_review_balances import change, review
from tests.test_statement_monetary_roles import BANK, CASH, FUND, HEADER, TYPE_HEADER, TYPED, native

pytestmark = pytest.mark.real_http


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


@pytest.mark.parametrize("pro", [False, True], ids=["free", "worker"])
@pytest.mark.parametrize("typed", [True, False], ids=["direction", "positions"])
def test_statement_publication(tmp_path, pro, typed):
    if typed:
        page = ("Account statement", "2025-04-01 Current balance 321.40", TYPE_HEADER, *TYPED, TYPED[-1])
        amounts = [2100, -500, 1100, 1200, -900, -900]
        memos = ["CREDIT PAGAMENTO LUME", "DEBIT ESTORNO DE CREDITO", "CREDIT PAGAMENTO RECEBIDO",
                 "CREDIT ESTORNO DE COMPRA", "DEBIT DEVOLUCAO EFETIVADA", "DEBIT DEVOLUCAO EFETIVADA"]
        days = ["02", "03", "04", "04", "05", "05"]
    else:
        page = (*BANK, HEADER, "01/04/2025 SALDO ANTERIOR -33,92", *CASH, *FUND)
        amounts = [2480, -1020, 1932]
        memos = ["PIX RECEBIDO A11", "REMESSA B22", "PIX RECEBIDO A33"]
        days = ["02", "03", "04"]
    with review(tmp_path, native(page), pro) as (analysis, save, export, reopen):
        initial = reopen()
        rows = initial["preview_transactions"]
        assert initial["report_transactions"] == rows
        assert [r["source_page"] for r in rows] == [1] * len(days)
        assert [r["date"] for r in rows] == ["2025-04-" + day for day in days]
        assert [r["description"] for r in rows] == memos
        assert [cents(r["amount"]) for r in rows] == amounts
        assert [cents(analysis[key]) for key in ("total_inflows", "total_outflows")] == (
            [4400, -2300] if typed else [4412, -1020])
        assert analysis["pdf_processing_metrics"]["export_recommendation"] == "review_recommended"
        if not typed:
            assert (analysis["bank_name"], analysis["bank_branch"], analysis["account_number"]) == ("Santander", "0199", "123456")
            assert [cents(analysis[key]) for key in ("opening_balance", "closing_balance")] == [-3392, 0]

        def check(expected):
            ofx = export("ofx")
            assert [cents(v) for v in ofx["TRNAMT"]] == expected
            assert len(set(ofx["FITID"])) == len(expected)
            assert [cents(r["amount"]) for r in export("csv")] == expected
            assert [cents(r[2] or 0) - cents(r[3] or 0) for r in export("xlsx")["Conversao"][1:]] == expected
            return ofx

        original = check(amounts)
        assert original["BALAMT"] == ([] if typed else ["0.00"])
        assert [v[:8] for v in original["DTPOSTED"]] == ["202504" + day for day in days]
        assert [r["description"] for r in export("csv")] == memos
        assert [r[1] for r in export("xlsx")["Conversao"][1:]] == memos
        directory = tmp_path / ("worker-analyses" if pro else "analyses") / analysis["analysis_id"]
        reimported = build_default_conversion_pipeline().run(
            filename="loop.ofx", raw_bytes=(directory / "converted.ofx").read_bytes(), analysis_id="an_loop").analysis_data
        assert [cents(r.amount) for r in reimported.preview_transactions] == amounts

        first = rows[0]
        save([change(first, (amounts[0] + 1) / 100)])
        changed = check([amounts[0] + 1, *amounts[1:]])
        assert changed["FITID"][0] != original["FITID"][0]
        assert changed["FITID"][1:] == original["FITID"][1:]
        save([{"action": "delete", "row_id": first["transaction_id"]}])
        assert reopen()["report_transactions"][0]["is_deleted"]
        check(amounts[1:])
        save([change(first, amounts[0] / 100, action="restore")])
        assert reopen()["report_transactions"] == rows
        assert check(amounts) == original


@pytest.mark.parametrize("page", [
    ("Banco do Brasil", *FUND),
    (TYPE_HEADER, *TYPED, "2025-04-05 CREDIT Alfa -20.00"),
    ("Extrato de conta corrente", "Data Descrição Documento Crédito (R$) Débito (R$) Saldo (R$)",
     "02/04/2025 PIX LUME 0782 24,80 0,00 35,00", "03/04/2025 TARIFA SOL 0783 0,00 10,20 24,80"),
    ("Extrato de conta corrente", "2025-04-02 PIX LUME +R$ 24,80",
     "03 ABR 2025 TARIFA SOL -R$ 10,20", "04 DE ABRIL DE 2025 ABONO +R$ 19,32"),
])
def test_unsafe_statement_has_no_download(tmp_path, page):
    raw = native(page)
    with public_client(tmp_path) as client:
        response = client.post("/convert", data={"anonymous_fingerprint": "synthetic-stop"},
                               files={"file": ("case.pdf", raw, "application/pdf")})
        assert 400 <= response.status_code < 500
        assert "analysis_id" not in response.json()
    with worker_case(tmp_path, raw, expected_status="failed") as (_, job):
        assert not job.get("analysis_id")
    assert not list(tmp_path.rglob("converted.*"))


def test_account_coverage_accepts_supported_rows_and_does_not_require_a_summary_as_cash():
    raw = native(("Extrato de conta corrente", "2025-04-01 SALDO ANTERIOR +R$ 4,10",
                  "03 ABR 2025 TARIFA SOL -R$ 10,20", "04 DE ABRIL DE 2025 ABONO +R$ 19,32"))
    data = build_default_conversion_pipeline().run(filename="case.pdf", raw_bytes=raw, analysis_id="an_ok").analysis_data
    assert [cents(r.amount) for r in data.preview_transactions] == [-1020, 1932]
