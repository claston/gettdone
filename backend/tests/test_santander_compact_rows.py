from dataclasses import replace

import pytest

from app.application import pdf_parser
from app.application.errors import PdfFinancialValidationError
from app.application.parsers.pdf.reviewed_cash_columns import parse_reviewed_cash
from tests.fixtures.recovery_acceptance import grid_pdf
from tests.test_recovery_sweep_ocr import extraction


def compact(*, tail="Oficina", change=(), extra=(), second="03/04/2026 123 -8,00 112,00", shift=0):
    first = [
        ("Aplicativo Santander Empresas", .10, .05), ("Agência: 1456 Conta: 7890", .10, .08),
        ("Período: 01/04/2026 a 03/04/2026", .10, .11), ("Saldo disponível 701,00", .10, .14),
        ("Data Histórico Documento Valor (R$) Saldo (R$)", .10, .17),
        ("Pix enviado para Exemplo", .10, .22), ("05/04/2026 -10,00 102,00", .10, .24),
        ("Comércio", .10, .28), ("Pix enviado para Empresa", .10, .89),
    ]
    following = [
        (second, .1, .08), (tail, .1, .12+shift),
        ("1/2", .1, .17), ("Pix recebido de Exemplo", .1, .23),
        ("02/04/2026 20,00 120,00", .1, .25), ("Padaria", .1, .29),
        ("01/04/2026 Crédito em conta 25,00 100,00", .1, .34),
        ("Saldo de Contamax 0,00", .1, .39), ("Saldo disponível 701,00", .1, .44),
        ("Entenda a composição do seu saldo", .1, .48),
        ("A Saldo de conta corrente 701,00", .1, .52), *extra, ("2/2", .1, .93),
    ]
    if change:
        index, new = change
        following[index] = (new, *following[index][1:])
    source = extraction(first)
    return replace(source, provider="native_pdfium_text",
                   pages=[*source.pages, *extraction(following, page=2).pages])


def parse(**kwargs):
    return parse_reviewed_cash(compact(**kwargs), "santander_app")


def test_compact_rows_keep_printed_direction_scope_source_and_reference():
    result = parse()
    assert [(r.transaction.date, r.transaction.amount, r.running_balance) for r in result.rows] == [
        ("2026-04-05", -10, 102), ("2026-04-03", -8, 112), ("2026-04-02", 20, 120), ("2026-04-01", 25, 100)]
    assert result.printed_balance_checks == 3
    assert result.partial and result.balance_period_mismatch and result.balance_bounds_unavailable
    assert result.opening is result.closing is None
    assert [i for i, r in enumerate(result.rows) if "posting_outside_period" in r.warnings] == [0]
    wrapped = result.rows[1]
    assert wrapped.external_reference_id == "123"
    assert wrapped.transaction.description.upper() == "PIX ENVIADO PARA EMPRESA OFICINA"
    assert [p for p, _ in wrapped.source_line_refs] == [1, 2, 2]
    assert wrapped.source_page == 2 and len(wrapped.source_regions) >= 2


@pytest.mark.parametrize("kwargs", [
    {"tail": "Estorno seguinte"}, {"tail": "Pix recebido de outra pessoa"}, {"tail": "Agência 2345"},
    {"tail": "Estornos diversos"}, {"tail": "Est. de operação"}, {"tail": "Tarifas bancárias"},
    {"extra": [("ANEXO", .1, .64), ("04/04 Compra Mercado", .1, .68), ("-25,00", .1, .72), ("77,00", .1, .75)]},
    {"tail": "4,00"}, {"shift": .015}, {"change": (2, "2/2")},
    {"change": (4, "02/04/2026 20,001 120,00")}, {"change": (6, "01/04/2026 Crédito 5002 25,00 100,00")},
    {"second": "03/04/2026 123 +8,00 112,00"}, {"second": "03/04/2026 123 -8,00 113,00"},
    {"second": "03/04/2026 123 -8,00 112,00 0,00"}, {"extra": [("02/04/2026 Pix 10,00 111,00", .1, .60)]},
    {"extra": [("Pix enviado 25,00", .1, .60)]}, {"extra": [("Data Histórico Documento Valor (R$) Saldo (R$)", .1, .60)]},
])
def test_ambiguous_history_money_or_section_cannot_be_silently_accepted(kwargs):
    with pytest.raises(PdfFinancialValidationError):
        parse(**kwargs)


@pytest.mark.parametrize("label", [
    "Débito em conta - 1 234,56", "Crédito em conta 1. 234,56", "Pix enviado -R$ 25,00",
    "Pix enviado - R$ 25,00", "Pix enviado – 25,00", "Pix enviado (D) 25,00", "Pix enviado 25,00",
])
def test_first_posting_cannot_be_validated_by_later_balances(label):
    with pytest.raises(PdfFinancialValidationError):
        parse(change=(6, f"01/04/2026 {label} 100,00"))


@pytest.mark.parametrize("change", ["early", "competing_date", "detached_thousands", "misaligned"])
def test_no_unowned_prefix_or_alternative_history_location(change):
    source = compact()
    p, q = source.pages
    first, rest = p.lines.copy(), q.lines.copy()
    if change == "early":
        first.insert(4, replace(first[3], text="Estorno de Pix 01/04/2026 80,00 100,00",
                                bbox={**first[3].bbox, "top": .155}, id="extra"))
    elif change == "competing_date":
        rest[6] = replace(rest[6], bbox={**rest[6].bbox, "top": .31})
    elif change == "detached_thousands":
        rest[6:7] = [replace(rest[6], id=f"last-{n}", bbox={**rest[6].bbox, "top": y}, text=t)
                     for n, (y, t) in enumerate([(.32, "Pix recebido de Empresa"), (.34, "01/04/2026 1 234,56 100,00"),
                                                 (.38, "Apoio")])]
    else:
        first[-1] = replace(first[-1], bbox={**first[-1].bbox, "left": .089})
        rest[1] = replace(rest[1], bbox={**rest[1].bbox, "left": .111})
    with pytest.raises(PdfFinancialValidationError):
        parse_reviewed_cash(replace(source, pages=[replace(p, lines=first), replace(q, lines=rest)]), "santander_app")


def test_descending_chain_is_still_valid_after_normalization_and_no_appendix_can_hide_postings():
    pages = [[(line.text, line.bbox["left"], line.bbox["top"]) for line in page.lines] for page in compact().pages]
    parsed = pdf_parser.parse_pdf_transactions(grid_pdf(pages))
    assert parsed.parse_metrics["balance_consistency_failed"] == 0
    assert parsed.parse_metrics["balance_period_mismatch"] == parsed.parse_metrics["partial_statement"] == 1
    assert parsed.parse_metrics["financial_controls_validated"] == 0
    assert [r.amount for r in parsed.transactions] == [-10, -8, 20, 25]
    pages.append([("02/04 Compra no cartão", .10, .12), ("-25,00", .1, .18), ("77,00", .1, .24)])
    with pytest.raises(PdfFinancialValidationError):
        pdf_parser.parse_pdf_transactions(grid_pdf(pages))
