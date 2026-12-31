"""Two signed amounts, an optional origin and a detached continuation."""
from decimal import Decimal

import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import PdfFinancialValidationError
from app.application.normalization.money import MonetaryPrecisionError
from app.application.pdf_parser import parse_pdf_transactions
from tests.fixtures.positioned_cash_statements import positioned_pdf


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def specimen(*, branch="0701-4", ref="42.701", joined=False):
    header = [(40, 783, "Extrato de Conta Corrente"), (32, 715, "Movimento"),
              (32, 699, "Data"), (100, 699, "Ag."), (100, 690, "Origem"),
              (155, 699, "Histórico"), (322, 699, "Documento"), (432, 699, "Valor"), (525, 699, "Saldo")]
    first = [*header, (32, 757, "Agência"), (221, 757, "Conta"), (32, 746, branch), (221, 746, "09218-3"),
             (32, 670, "01/07/2035"), (155, 670, "Saldo Anterior"), (524, 670, "201,10 C"),
             (32, 644, "02/07/2035"), (100, 644, "0999-X"), (155, 644, "Envio de Pix"),
             (155, 633, "01/07 14:53 OFICINA DA DUNA"),
             (32, 607, "02/07/2035"), (155, 607, "Envio de Pix"),
             (333, 607, ref), (428, 607, "11,91 D"), (524, 607, "177,28 C"),
             (155, 596, "01/07 14:53 OFICINA DA DUNA"),
             (15, 18, "bb.com.br - Central de Atendimento BB 0800 010 0000"), (526, 18, "Pág. 1")]
    if joined:
        first.append((342, 644, ref + " " * 16 + "11,91 D" + " " * 24 + "189,19 C"))
    else:
        first.extend([(333, 644, ref), (428, 644, "11,91 D"), (524, 644, "189,19 C")])
    second = [*header, (32, 656, "04/07/2035"), (155, 656, "Transferência"),
              (328, 656, "001.301.987"), (425, 656, "220,00 D"), (525, 656, "42,72 D"),
              (155, 644, "CLIENTE EXPERIMENTAL"), (32, 621, "31/07/2035"), (155, 621, "S A L D O"),
              (525, 621, "42,72 D"), (35, 122, "Central de Atendimento BB 0800 010 0000"), (520, 20, "Pág. 2")]
    return [first, second]


@pytest.mark.parametrize("joined", [True, False])
@pytest.mark.parametrize("shuffled", [True, False])
@pytest.mark.parametrize("ref", ["42.701", "865.124.900"])
def test_origins_cannot_replace_branch_or_reference(joined, shuffled, ref):
    data = positioned_pdf(specimen(joined=joined, ref=ref), shuffled=shuffled)
    result = build_default_conversion_pipeline().run(filename="conta.pdf", raw_bytes=data, analysis_id="teste")
    analysis = result.analysis_data
    result.publication.check(analysis)
    assert (analysis.bank_code, analysis.bank_branch, analysis.account_number) == ("001", "0701-4", "09218-3")
    for rows in (analysis.preview_transactions, analysis.report_transactions):
        assert [(r.date, r.description, r.document_number, Decimal(str(r.amount)) * 100,
                 Decimal(str(r.running_balance)) * 100, r.source_page) for r in rows] == [
            ("2035-07-02", "Envio de Pix 01/07 14:53 OFICINA DA DUNA", ref, -1191, 18919, 1),
            ("2035-07-02", "Envio de Pix 01/07 14:53 OFICINA DA DUNA", ref, -1191, 17728, 1),
            ("2035-07-04", "Transferência CLIENTE EXPERIMENTAL", "001.301.987", -22000, -4272, 2)]
        assert all(r.source_regions for r in rows)
    metrics = analysis.pdf_processing_metrics
    assert metrics["printed_balance_checks"] == 4
    assert metrics["export_recommendation"] == "review_recommended"


@pytest.mark.parametrize("before,after", [
    ("11,91 D", "11,91"), ("220,00 D", ""), ("42,72 D", "42,720 D"), ("001.301.987", "11,91 C"),
    ("Envio de Pix", "Pagamento agendado"), ("Transferência", "Saldo do dia"),
    ("Envio de Pix", "PIX NÃO CONCLUÍDO"), ("Transferência", "PIX EM ANÁLISE"),
    ("Transferência", "TED A CONFIRMAR"), ("Transferência", "Depósito bloqueado"),
    ("CLIENTE EXPERIMENTAL", "Conta: 43121-0"), ("02/07/2035", "29/02/2035"),
])
def test_signed_balance_never_fills_an_unresolved_movement(before, after):
    pages = [[(x, y, after if t == before else t) for x, y, t in p] for p in specimen()]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("extra", [
    [(32, 757, "Agência"), (221, 757, "Conta"), (32, 746, "0701-4"), (221, 746, "11218-3")],
    [(330, 647, "500,50 D")], [(310, 715, "Moeda USD")], [(35, 117, "01/08/2035 12,00 C")],
    [(32, 755, "Titular Exemplo Agência: 0701-4 Conta: 99999-8")],
    [(32, 755, "Cliente Exemplo Conta 99999-8")], [(32, 755, "Valores em GBP")],
    [(32, 755, "Itaú Unibanco S.A.")],
])
def test_changed_account_or_unowned_cash_stops_the_statement(extra):
    pages = specimen()
    pages[1].extend(extra)
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("role", [
    "Destinatário", "Favorecido", "Beneficiária", "Pagador", "Recebedora", "Remetente", "Contraparte",
])
@pytest.mark.parametrize("page", [0, 1])
def test_counterparty_heading_cannot_establish_the_owner_of_an_aligned_pair(role, page):
    pages = specimen()
    if page:
        pages[1].extend(c for c in pages[0] if c[1] in (757, 746))
    pages[page].append((32, 769, "Dados do " + role))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages, shuffled=True))


def test_repeated_holder_and_payee_in_posted_cash_do_not_change_the_ofx_account():
    pages = specimen()
    pages[1].extend(c for c in pages[0] if c[1] in (757, 746))
    for page in pages:
        page.append((32, 769, "Dados do titular"))
    pages[1] = [(x, y, "FAVORECIDO OFICINA" if t == "CLIENTE EXPERIMENTAL" else t) for x, y, t in pages[1]]
    result = build_default_conversion_pipeline().run(
        filename="conta.pdf", raw_bytes=positioned_pdf(pages), analysis_id="holder")
    a = result.analysis_data
    result.publication.check(a)
    assert (a.bank_code, a.bank_branch, a.account_number) == ("001", "0701-4", "09218-3")
    assert a.report_transactions[-1].description.endswith("FAVORECIDO OFICINA")
    assert [t.document_number for t in a.report_transactions] == ["42.701", "42.701", "001.301.987"]


@pytest.mark.parametrize("status", ["RECUSADO", "PROGRAMADO", "CANCELADO", "NÃO PROCESSADO", "EM ANÁLISE"])
def test_continuation_status_overrides_reconciled_position_and_institutional_footer(status):
    pages = specimen()
    pages[1] = [(x, y, status if t == "CLIENTE EXPERIMENTAL" else t) for x, y, t in pages[1]]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("contact", [
    "Ouvidoria - PAGAMENTO CANCELADO", "Central de Atendimento BB - NÃO LIQUIDADO",
    "Ouvidoria - PAGAMENTO PROGRAMADO", "Ouvidoria - Lançamentos futuros",
])
def test_contact_prefix_cannot_consume_a_status_on_a_page_boundary(contact):
    pages = specimen()
    pages[0].append((155, 580, contact))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("split", [True, False])
def test_execution_status_belongs_to_the_reversal_or_its_original_not_both(split):
    pages = specimen()
    memo = "ESTORNO EFETIVADO DO PIX RECUSADO"
    pages[0] = [(x, y, ("ESTORNO EFETIVADO DO PIX" if split else memo) if (x, y) == (155, 644) else t)
                for x, y, t in pages[0] if (x, y) != (155, 633)]
    if split:
        pages[0].append((155, 633, "RECUSADO"))
    r = parse_pdf_transactions(positioned_pdf(pages))
    assert r.transactions[0].description == memo
    assert [row.amount for row in r.transactions] == [-11.91, -11.91, -220.0]
    pages[0].append((155, 622, "CANCELADO"))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("heading", ["Agendamentos", "Pagamentos futuros", "Próximos lançamentos"])
def test_independent_heading_aligned_with_a_posting_cannot_be_its_detail(heading):
    pages = specimen()
    pages[0].append((155, 622, heading))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


def test_later_scope_applies_to_the_complete_grid_without_reassigning_the_first_page():
    pages = specimen()
    pages[1].append((32, 755, "Período de 01/07/2035 a 31/07/2035"))
    report = parse_pdf_transactions(positioned_pdf(pages))
    assert len(report.transactions) == 3
    assert (report.parse_metrics["document_start"], report.parse_metrics["document_end"]) == (
        "2035-07-01", "2035-07-31")
    pages[0].append((31, 730, "Período de 01/08/2035 a 31/08/2035"))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("tag", ["Ag.", "Dep.", "Dependência"])
@pytest.mark.parametrize("issuer", ["header", "contact"])
def test_origin_heading_and_issuer_are_independently_identified(tag, issuer):
    pages = specimen()
    if issuer == "header":
        pages[0].append((32, 770, "Banco do Brasil"))
    for page in pages:
        page[:] = [(x, y, tag if t == "Ag." else t.replace(" - Central", " – Central"))
                   for x, y, t in page if issuer != "header" or "Atendimento BB" not in t]
    data = positioned_pdf(pages)
    a = build_default_conversion_pipeline().run(filename="extrato.pdf", raw_bytes=data, analysis_id="bank").analysis_data
    assert (a.bank_code, a.bank_branch, a.account_number) == ("001", "0701-4", "09218-3")
    assert [r.document_number for r in a.report_transactions] == ["42.701", "42.701", "001.301.987"]


def test_conflicting_date_heading_cannot_be_treated_as_the_origin_branch():
    pages = [[(x, y, "Data" if value == "Ag." else value) for x, y, value in page] for page in specimen()]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("variant", ["single", "currency", "movement", "split"])
def test_boundaries_follow_the_words_of_the_printed_heading(variant):
    substitutions = {
        "single": {"Ag.": "Ag. Origem", "Origem": ""},
        "currency": {"Valor": "Valor (R$)", "Saldo": "Saldo (R$)"},
        "movement": {"Data": "Data Mov."},
        "split": {"Extrato de Conta Corrente": "Extrato de"},
    }[variant]
    pages = [[(x, y, substitutions.get(t, t)) for x, y, t in p if substitutions.get(t, t)] for p in specimen()]
    if variant == "split":
        for page in pages:
            page.append((88, 783, "Conta Corrente"))
    result = build_default_conversion_pipeline().run(
        filename="conta.pdf", raw_bytes=positioned_pdf(pages, shuffled=True), analysis_id="heading")
    assert result.analysis_data.bank_code == "001"
    assert [r.document_number for r in result.analysis_data.report_transactions] == ["42.701", "42.701", "001.301.987"]


@pytest.mark.parametrize("before,after", [("01/07/2035", "02/07/2035"), ("31/07/2035", "04/07/2035")])
def test_dates_of_controls_leave_unconfirmed_coverage_for_review(before, after):
    pages = [[(x, y, after if t == before else t) for x, y, t in p] for p in specimen()]
    pages[0].append((31, 730, "Período de 01/07/2035 a 31/07/2035"))
    parsed = parse_pdf_transactions(positioned_pdf(pages))
    assert parsed.parse_metrics["balance_period_mismatch"]
    assert not parsed.parse_metrics["financial_controls_validated"]
    assert len(parsed.transactions) == 3


def test_compensating_variation_only_changes_the_printed_position():
    pages = specimen()
    pages[0] = [(x, y, "189,18 C" if text == "189,19 C" else text) for x, y, text in pages[0]]
    parsed = parse_pdf_transactions(positioned_pdf(pages))
    assert parsed.parse_metrics["printed_interval_discrepancies"] == 2
    assert parsed.parse_metrics["statement_validation_failed"]
    assert not parsed.parse_metrics["financial_controls_validated"]
    assert [r.amount for r in parsed.canonical_transactions] == [-11.91, -11.91, -220]


@pytest.mark.parametrize("which", ["value", "opening", "position", "closing"])
def test_large_amount_cannot_lose_a_cent_before_reconciliation(which):
    first = [cell for cell in specimen()[0] if cell[1] > 670 or cell[1] == 18]

    def amount(role):
        return "70368744177664,01" if which == role else "100,00"

    first.extend([
        (32, 670, "01/07/2035"), (155, 670, "Saldo Anterior"), (493, 670, amount("opening")+" C"),
        (32, 644, "02/07/2035"), (155, 644, "Envio de Pix"), (333, 644, "42.701"),
        (405, 644, amount("value")+" D"), (518, 644, amount("position")+" C"),
        (32, 620, "31/07/2035"), (155, 620, "S A L D O"), (493, 620, amount("closing")+" C"),
    ])
    with pytest.raises(MonetaryPrecisionError):
        parse_pdf_transactions(positioned_pdf([first]))
