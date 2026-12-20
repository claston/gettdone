"""Independent, fictional cash tables for REL-04.3."""
import re

import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import PdfFinancialValidationError
from app.application.parsers.pdf.ofx_evidence import _header_facts
from app.application.pdf_parser import parse_pdf_transactions
from tests.fixtures.positioned_cash_statements import grid, positioned_pdf
from tests.ofx_qualification import snapshot_difference
from tests.test_bank_association import save
from tests.test_grouped_balance_controls import analyze
from tests.test_itau_monthly_native_controls import monthly_pdf
from tests.test_ofx_accounts import fields
from tests.test_statement_account_blocks import account_page


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def bradesco(*, empty=True, conflict=False, truncated=False, split=False, extra=False, tight=False,
             currency=False, spaces=False, revised=False):
    header = [(25, 780, "Bradesco Net Empresa Extrato Mensal / Por Período"),
              (25, 755, "Extrato de: Agência: 1234 Conta: 12345-6 Entre 01/07/2025 e 31/07/2025")]
    if empty:
        header.append((30, 730, "Não há lançamentos para este tipo de extrato."))
    if conflict:
        header.append((25, 715, "01/07/2025 PIX SEM VALOR"))
    columns = [(x, y, {"Histórico": "Lançamento", "Docto": "Dcto."}.get(t, t)) for x, y, t in grid(660)]
    first = [*header, (25, 690, "Últimos Lançamentos"), *columns,
             (25, 630, "30/06/2025"), (80, 630, "Saldo Anterior"), (540, 630, "0,00"),
             (25, 600, "04/07/2025"), (80, 600, "PIX RECEBIDO"), (80, 590, "LOJA TESTE"),
             (270, 600, "0021"), (365, 600, "12,34"), (540, 600, "12,34")]
    rest = [(25, 550, "05/07/2025"), (80, 550, "TARIFA"), (270, 550, "0021"),
            (445, 550, "-12,34"), (540, 550, "0,00")]
    if tight:
        first = [c for c in first if c[1] != 590]
        rest = [(x, 581, text) for x, _, text in rest] + [(80, 589, "TED DEBITO")]
    if currency:
        first = [(x, y, text + " (R$)" if text in {"Crédito", "Débito"} else text) for x, y, text in first]
    if not truncated:
        rest += [(25, 525, "Total"), (365, 525, "12,34"), (445, 525, "-12,34"), (540, 525, "0,00")]
    if extra:
        rest.append((25, 480, "Atendimento ao cliente"))
    pages = [first, [*columns, *rest]] if split else [first + rest]
    if spaces:
        pages = [[(x, y, t.replace(" ", "   ")) for x, y, t in cells] for cells in pages]
    if revised:
        pages = [[(x, y, t.replace("12,34", "19,82").replace("/2025", "/2024")) for x, y, t in cells]
                 for cells in pages]
    return positioned_pdf(pages)


def santander(*, debit=None, credit="50,00", mixed=False, repeated=False, gap=False):
    cells = [c for c in account_page(opening=0) if c[1] != 635 and (mixed or c[1] != 470)]
    if debit is not None:
        cells += [(25, 635, "(-) Total de Débitos"), (400, 635, debit)]
    if repeated:
        cells += [(80, 475, "PIX RECEBIDO"), (270, 475, "1001"), (365, 475, "50,00"), (540, 475, "100,00")]
    if gap:
        cells += [(25, 460, "02/09"), (80, 460, "TARIFA"), (445, 460, "?,00-")]
    closing = "30,00" if mixed else "100,00" if repeated else "50,00"
    return positioned_pdf([[(x, y, credit if (x, y) == (400, 655) else closing if t == "30,00" else t)
                            for x, y, t in cells]])


def projection(result):
    return [(r.date, r.amount, r.description, r.external_reference_id, r.source_page)
            for r in result.canonical_transactions]


def test_bradesco_recent_only():
    result = parse_pdf_transactions(bradesco())
    assert projection(result) == [("2025-07-04", 12.34, "PIX RECEBIDO LOJA TESTE", "0021", 1),
                                  ("2025-07-05", -12.34, "TARIFA", "0021", 1)]
    assert result.parse_metrics["financial_controls_validated"] == 1
    assert all(r.source_regions and r.source_line_refs for r in result.canonical_transactions)


def test_santander_credit_only():
    result = parse_pdf_transactions(santander())
    assert projection(result) == [("2026-09-01", 50, "PIX RECEBIDO", "1001", 1)]
    assert result.parse_metrics["financial_controls_validated"] == 1


def test_bradesco_tight_two_line_debit():
    rows = parse_pdf_transactions(bradesco(tight=True)).transactions
    assert [r.description for r in rows] == ["PIX RECEBIDO", "TED DEBITO TARIFA"]


def test_investment_column_cannot_replace_issuer():
    appendix = "Aplicações Valor Rendimento bruto Rendimento líquido Saldo de aplicação"
    assert "bank_code" not in _header_facts([appendix], None, scoped=False)
    assert _header_facts(["Banco Rendimento", appendix], None, scoped=False)["bank_code"] == "633"


@pytest.mark.parametrize("raw", [bradesco(currency=True), santander(), monthly_pdf(first_day="31/08")],
                         ids=["bradesco", "santander", "itau"])
def test_currency_of_posting_columns(raw):
    block, = analyze(raw).ofx_evidence["blocks"].values()
    assert block["currencies"] == ["BRL"]


def test_no_currency_by_bank_alone():
    block, = analyze(bradesco()).ofx_evidence["blocks"].values()
    assert "currencies" not in block


@pytest.mark.parametrize("raw", [monthly_pdf(), monthly_pdf(cash_only=True), positioned_pdf([account_page()])],
                         ids=["automatic", "cash", "consolidated"])
def test_existing_export_identity_scope_is_unchanged(raw, tmp_path):
    data = analyze(raw)
    text = save(tmp_path, data)
    assert fields(text, "FITID")
    assert not fields(text, "CURDEF")
    if data.bank_code == "341":
        assert not fields(text, "DTSTART")


def test_new_recent_ledger_does_not_hide_a_later_table():
    from io import BytesIO

    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.append(BytesIO(bradesco()))
    writer.append(BytesIO(bradesco()))
    output = BytesIO()
    writer.write(output)
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(output.getvalue())


@pytest.mark.parametrize("credit", ["49,99", "50,01"])
def test_santander_conflicting_credit_still_requires_review(credit):
    metrics = parse_pdf_transactions(santander(credit=credit)).parse_metrics
    assert metrics["financial_controls_validated"] == 0
    assert metrics["export_recommendation"] == "review_recommended"


def test_itau_first_day_inclusive():
    result = parse_pdf_transactions(monthly_pdf(first_day="31/08"))
    assert [(r.date, r.amount) for r in result.transactions] == [
        ("2026-08-31", 200), ("2026-08-31", -200), ("2026-09-02", -50), ("2026-09-02", 50)]
    assert result.parse_metrics["statement_validation_failed"] == 0
    assert result.parse_metrics["native_cash_closing_balance"] == 10


def test_itau_declared_month_is_not_the_first_cash_day(tmp_path):
    data = analyze(monthly_pdf(first_day="02/09", opening_day="02/09"))
    text = save(tmp_path, data)
    assert [v[:8] for v in fields(text, "DTSTART")] == ["20260901"]
    assert [v[:8] for v in fields(text, "DTEND")] == ["20261001"]
    assert fields(text, "CURDEF") == ["BRL"]


@pytest.mark.parametrize("raw", [
    bradesco(empty=False), bradesco(conflict=True), bradesco(truncated=True),
    santander(debit="ilegível"), santander(mixed=True), santander(gap=True),
    monthly_pdf(first_day="30/08"), monthly_pdf(first_day=None), monthly_pdf(first_day="31/09"),
], ids=["unknown", "conflict", "cut", "unreadable", "mixed", "gap", "early", "undated", "invalid"])
def test_reject_ambiguous_or_missing_evidence(raw):
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(raw)


def test_reserved_bradesco_redistribution():
    result = parse_pdf_transactions(bradesco(split=True, extra=True))
    assert [r.source_page for r in result.canonical_transactions] == [1, 2]
    assert [r[:4] for r in projection(result)] == [r[:4] for r in projection(parse_pdf_transactions(bradesco()))]


def test_reserved_santander_repetition_and_optional_zero():
    result = parse_pdf_transactions(santander(repeated=True, credit="100,00"))
    assert projection(result) == [("2026-09-01", 50, "PIX RECEBIDO", "1001", 1)] * 2
    assert projection(result) == projection(parse_pdf_transactions(santander(repeated=True, credit="100,00", debit="0,00")))
    assert result.parse_metrics["financial_controls_validated"] == 1


def test_reserved_itau_cash_only_reordered():
    result = parse_pdf_transactions(monthly_pdf(first_day="31/08", cash_only=True, appendix=True, shuffled=True))
    assert [(r.date, r.amount) for r in result.transactions] == [("2026-08-31", 200), ("2026-09-02", -50)]
    assert result.parse_metrics["statement_validation_failed"] == 0
    assert result.parse_metrics["native_cash_closing_balance"] == 1150


def test_spaces_and_coherent_replacement():
    assert projection(parse_pdf_transactions(bradesco(spaces=True))) == projection(parse_pdf_transactions(bradesco()))
    changed = parse_pdf_transactions(bradesco(revised=True))
    assert [(r.date, r.amount) for r in changed.transactions] == [("2024-07-04", 19.82), ("2024-07-05", -19.82)]
    assert changed.parse_metrics["financial_controls_validated"] == 1


@pytest.mark.parametrize("raw", [bradesco(currency=True), santander(), monthly_pdf(opening_day="01/09")],
                         ids=["bradesco", "santander", "itau"])
def test_filename_is_not_financial_identity(raw, tmp_path):
    pipeline = build_default_conversion_pipeline()
    texts = []
    for name in ("arquivo", "extrato"):
        data = pipeline.run(filename=name + ".pdf", raw_bytes=raw, analysis_id="an_" + name).analysis_data
        texts.append(save(tmp_path / name, data))
    for field in ("DTPOSTED", "TRNAMT", "MEMO", "FITID", "CHECKNUM", "BALAMT", "ACCTID", "CURDEF"):
        assert fields(texts[0], field) == fields(texts[1], field)
    assert fields(texts[0], "FITID")


def test_sensitivity_of_recovered_exports(tmp_path):
    original = save(tmp_path / "a", analyze(bradesco(currency=True))).encode("cp1252")
    repeated = save(tmp_path / "b", analyze(santander(repeated=True, credit="100,00"))).encode("cp1252")
    first, second = re.findall(rb"<STMTTRN>.*?</STMTTRN>", original, re.S)
    copies = re.findall(rb"<STMTTRN>.*?</STMTTRN>", repeated, re.S)
    assert len(copies) == 2 and copies[0] != copies[1]
    assert not snapshot_difference(original, original)
    assert snapshot_difference(repeated, repeated.replace(copies[1], b""))
    for mutation in (
        original.replace(first, b""),
        original.replace(b"<TRNAMT>12.34", b"<TRNAMT>12.35"),
        original.replace(b"<TRNAMT>-12.34", b"<TRNAMT>12.34"),
        original.replace(b"<DTPOSTED>20250704", b"<DTPOSTED>20250703"),
        re.sub(rb"<ACCTID>[^<\r\n]+", b"<ACCTID>7654321", original),
        original.replace(second, second + first.replace(b"PIX RECEBIDO LOJA TESTE", b"SALDO ANTERIOR")),
        original.replace(second, b"<LEDGERBAL><BALAMT>-12.34</LEDGERBAL>"),
        original[:original.index(second)],
        original.replace(b"<BALAMT>0.00", b"<BALAMT>0.01"),
    ):
        assert snapshot_difference(original, mutation)
