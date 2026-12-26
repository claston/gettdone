"""Fictional complete tables. Only the combined opening is printed."""
import csv
import re
from decimal import Decimal
from io import BytesIO, StringIO

import pytest
from openpyxl import load_workbook

from app.application.errors import PdfFinancialValidationError
from app.application.pdf_parser import parse_pdf_transactions
from tests.fixtures.recovery_acceptance import grid_pdf
from tests.ocr_conversion_http_helpers import public_client, worker_case
from tests.test_oct27_account_web_batch import itau_complete

TERMINAL = "SALDO EM CONTA CORRENTE"
# Independent ledger in cents: cash 200 + investments 800. Neither component
# is printed at the opening. A transfer changes cash but not the combined total.
AMOUNTS = [30000, -2500, -2500, -15000, 10000, 101, -12000]
DATES = ["2026-10-01"] * 4 + ["2026-10-02"] * 3


def statement(*, terminal="1.133,01", extra_amount=False, misplaced=False,
              opening="1.000,00", cash="281,01", fund="850,00", omit_fund=False,
              summary=False, first_fund=True, redemption="RES APLIC AUT MAIS", repeat=False,
              terminal_date="31/10/2026"):
    first = [("Itaú Empresas", .05, .03),
             ("Lançamentos do período: 01/10/2026 até 31/10/2026", .05, .08),
             ("Data", .05, .14), ("Lançamentos", .18, .14), ("Razão Social", .38, .14),
             ("CNPJ/CPF", .60, .14), ("Valor (R$)", .79, .14), ("Saldo (R$)", .92, .14)]
    second = []

    def row(page, day, title, value, *, control=False):
        y = .20 + .04 * sum(x == .05 and y >= .20 for _, x, y in page)
        page.extend([(day, .05, y), (title, .18, y), (value, .92 if control else .79, y)])
        return y

    row(first, "30/09/2026", "SALDO ANTERIOR", opening, control=True)
    row(first, "01/10/2026", "CREDITO TESTE", "300,00")
    for page in (first, second):
        row(page, "01/10/2026", "PAGAMENTO TESTE", "-25,00")
    row(second, "01/10/2026", "APL APLIC AUT MAIS", "-150,00")
    row(second, "01/10/2026", "SALDO TOTAL DISPONIVEL DIA", "1.250,00", control=True)
    row(second, "01/10/2026", "SALDO MOVIMENTACAO CONTA", "300,00", control=True)
    if first_fund:
        row(second, "01/10/2026", "SALDO APLIC. AUT.", "950,00", control=True)
    row(second, "02/10/2026", redemption, "100,00")
    row(second, "02/10/2026", "REND PAGO APLIC AUT MAIS", "1,01")
    row(second, "02/10/2026", TERMINAL, "-120,00")
    row(second, "02/10/2026", "SALDO TOTAL DISPONIVEL DIA", "1.131,01", control=True)
    row(second, "02/10/2026", "SALDO MOVIMENTACAO CONTA", cash, control=True)
    if not omit_fund:
        row(second, "02/10/2026", "SDO APLIC AUT MAIS AP", fund, control=True)
    if terminal is not None:
        y = row(second, terminal_date, TERMINAL, terminal, control=True)
    if extra_amount:
        second.append(("1,00", .79, y))
    if misplaced:
        row(second, "31/10/2026", "OUTRO TESTE", "1,00")
    if repeat:
        row(second, "31/10/2026", TERMINAL, terminal, control=True)
    second.append(("Saldo da conta corrente" if summary else "AVISO: EXEMPLO", .05, .92))
    return grid_pdf([first, second])


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def cents(value):
    return Decimal(str(value)) * 100


def test_conventional_cash_controls_remain_verified():
    result = parse_pdf_transactions(itau_complete())
    assert [cents(t.amount) for t in result.transactions] == [-500, 1500, -1500, -500, 2000]
    assert result.parse_metrics["financial_controls_validated"] == 1
    assert result.parse_metrics["verified_opening_balance"] == 10
    assert result.parse_metrics["verified_closing_balance"] == 20


def test_no_terminal_preserves_paid_income_duplicates_and_ledger_date():
    result = parse_pdf_transactions(statement(terminal=None, summary=True))
    assert [cents(t.amount) for t in result.transactions] == AMOUNTS
    assert [t.date for t in result.transactions] == DATES
    assert [t.source_page for t in result.canonical_transactions] == [1, 1, 2, 2, 2, 2, 2]
    assert result.parse_metrics["derived_opening_balance"] == 200
    assert result.parse_metrics["printed_closing_balance"] == 281.01
    assert result.parse_metrics["ledger_date"] == "2026-10-02"
    assert not result.parse_metrics.get("statement_validation_failed")
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


def test_terminal_snapshot_is_separate_from_daily_cash_and_combined_controls():
    result = parse_pdf_transactions(statement())
    assert [cents(t.amount) for t in result.transactions] == AMOUNTS
    assert [t.date for t in result.transactions] == DATES
    assert [t.description for t in result.transactions] == [
        "CREDITO TESTE", "PAGAMENTO TESTE", "PAGAMENTO TESTE", "APL APLIC AUT MAIS",
        "RES APLIC AUT MAIS", "REND PAGO APLIC AUT MAIS", TERMINAL,
    ]
    assert [t.source_page for t in result.canonical_transactions] == [1, 1, 2, 2, 2, 2, 2]
    assert all(t.source_regions for t in result.canonical_transactions)
    part, = result.document_parts
    assert part["opening_scope"] == "aggregate"
    assert part["terminal_comparison"] == "different"
    controls = part["balance_controls"]
    assert [(c["kind"], c["amount"]) for c in controls] == [
        ("opening", "1000.00"), ("aggregate", "1250.00"), ("cash", "300.00"),
        ("investment", "950.00"), ("aggregate", "1131.01"), ("cash", "281.01"),
        ("investment", "850.00"), ("terminal", "1133.01")]
    assert controls[0]["page"] == 1 and controls[-1]["page"] == 2
    assert controls[-1]["date"] == "2026-10-31"
    assert all(c["source_regions"] and c["line"] for c in controls)
    assert "financial_validation_failed" in result.canonical_transactions[0].warnings
    assert "verified_opening_balance" not in result.parse_metrics
    assert "derived_opening_balance" not in result.parse_metrics


@pytest.mark.parametrize("options", [
    {"terminal": "1.13?,01"}, {"extra_amount": True}, {"misplaced": True}, {"repeat": True},
])
def test_uncertain_terminal_is_not_silently_skipped(options):
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(statement(**options))


@pytest.mark.parametrize("options", [{}, {"opening": "1.000,01"}, {"cash": "281,02"},
                                     {"fund": "850,01"}, {"redemption": "PIX TESTE"}])
def test_independent_checks_do_not_infer_cash_or_hide_a_cent(options):
    result = parse_pdf_transactions(statement(terminal="1.131,01", **options))
    assert [cents(t.amount) for t in result.transactions] == AMOUNTS
    assert result.parse_metrics["balance_bounds_unavailable"] == 1
    assert not result.parse_metrics["financial_controls_validated"]
    assert result.parse_metrics["export_recommendation"] == "review_recommended"
    assert bool(result.parse_metrics.get("statement_validation_failed")) == bool(options)
    if "opening" in options:
        assert result.document_parts[0]["opening_scope"] == "unknown"


@pytest.mark.parametrize("options", [{"first_fund": False}, {"omit_fund": True}, {"opening": "200,00"}])
def test_incomplete_or_cash_compatible_opening_does_not_prove_a_discrepancy(options):
    result = parse_pdf_transactions(statement(terminal="1.131,01", summary=True, **options))
    assert not result.parse_metrics.get("statement_validation_failed")
    assert result.parse_metrics["balance_bounds_unavailable"]
    assert result.parse_metrics["export_recommendation"] == "review_recommended"
    assert not result.parse_metrics["financial_controls_validated"]
    assert result.parse_metrics["balance_validation_status"] == "review_required"
    assert result.parse_metrics["export_recommendation_reason"] == "combined_cash_investment_balance_not_comparable"
    if "omit_fund" not in options:
        assert result.document_parts[0]["opening_scope"] == "unknown"


def test_same_day_cash_agreement_is_not_a_discrepancy_against_investments():
    result = parse_pdf_transactions(statement(terminal_date="02/10/2026", terminal="281,01"))
    assert not result.parse_metrics.get("statement_validation_failed")
    assert result.document_parts[0]["terminal_comparison"] == "matches_same_day_cash"
    assert result.parse_metrics["balance_bounds_unavailable"]
    assert not result.parse_metrics["financial_controls_validated"]


def check_delivery(client, analysis, owner):
    assert analysis["transactions_total"] == 7
    assert [cents(r["amount"]) for r in analysis["preview_transactions"]] == AMOUNTS
    assert [r["date"] for r in analysis["preview_transactions"]] == DATES
    assert cents(analysis["total_inflows"]) == 40101
    assert cents(analysis["total_outflows"]) == -32000
    assert cents(analysis["net_total"]) == 8101
    assert analysis["opening_balance"] is analysis["closing_balance"] is None
    assert not analysis.get("statement_balance_check")
    metrics = analysis["pdf_processing_metrics"]
    assert metrics["balance_bounds_unavailable"] and not metrics["financial_controls_validated"]
    assert metrics["balance_validation_status"] == "review_required"
    assert "financial_validation_failed" in analysis["preview_transactions"][0]["warning_types"]
    assert metrics["export_recommendation"] == "review_recommended"
    assert analysis["review_guidance"]["category"] == "financial_discrepancy"
    assert "saldo final" in analysis["review_guidance"]["message"].lower()
    assert analysis["document_parts"][0]["balance_controls"][-1]["amount"] == "1133.01"
    identifier = analysis["analysis_id"]

    def download(fmt):
        response = client.get(f"/convert-report/{identifier}", params={**owner, "format": fmt})
        assert response.status_code == 200
        return response

    rows = list(csv.DictReader(StringIO(download("csv").content.decode("utf-8-sig"))))
    assert [cents(r["amount"]) for r in rows] == AMOUNTS
    book = load_workbook(BytesIO(download("xlsx").content), data_only=True)
    assert [cents(r[2] or 0) - cents(r[3] or 0) for r in book["Conversao"].iter_rows(
        min_row=2, values_only=True)] == AMOUNTS
    assert book["Resumo"]["B2"].value is book["Resumo"]["B3"].value is None
    ofx = download("ofx").text
    assert [cents(n) for n in re.findall(r"<TRNAMT>([-\d.]+)", ofx)] == AMOUNTS
    assert "<BALAMT>" not in ofx and "<LEDGERBAL>" not in ofx


@pytest.mark.real_http
def test_free_terminal_delivery(tmp_path):
    with public_client(tmp_path) as client:
        owner = {"anonymous_fingerprint": "fictional-itau-controls"}
        response = client.post("/convert", data=owner, files={"file": ("example.pdf", statement(), "application/pdf")})
        assert response.status_code == 200, response.text
        analysis = response.json()["analysis"]
        check_delivery(client, analysis, owner)
        report = client.get(f"/report/{analysis['analysis_id']}", params=owner)
        assert report.status_code == 200
        sheet = load_workbook(BytesIO(report.content), data_only=True)["Transacoes"]
        assert [cents(r[2]) for r in sheet.iter_rows(min_row=2, values_only=True)] == AMOUNTS


@pytest.mark.real_http
def test_pro_terminal_delivery(tmp_path):
    with worker_case(tmp_path, statement()) as (client, job):
        check_delivery(client, job["result"]["analysis"], {})
