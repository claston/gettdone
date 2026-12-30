"""Synthetic middle leaves of a monthly ledger, without its global boundaries."""
import pytest

from app.application.errors import InvalidFileContentError
from app.application.pdf_parser import parse_pdf_transactions
from tests.fixtures.recovery_acceptance import grid_pdf


def fragment(*, defect="", scale=1, reverse=False):
    def head(n):
        return [("Extrato Mensal / Por Período", .19, .035),
                ("EMPRESA EXEMPLO | CNPJ: 12.345.678/0001-99", .19, .06),
                ("Nome do usuário: TESTE", .19, .08),
                ("Data da operação: 08/05/2033 - 09h13", .19, .10), (f"Folha {n}/8", .85, .12)]

    a = head(3) + [
        ("03/05/2033", .05, .18), ("RECEBIMENTO TESTE", .16, .18), ("0001", .43, .18),
        ("12,50", .595, .18), ("52,50", .87, .18),
        ("PAGAMENTO", .16, .25), ("0002", .43, .25), ("-2,50", .735, .25), ("50,00", .87, .25),
        ("TRANSFERENCIA PIX", .16, .28),
    ]
    b = head(4) + [
        ("REM: CLIENTE 22/04", .16, .18), ("0003", .43, .18), ("10,00", .595, .18), ("60,00", .87, .18),
        ("04/05/2033", .05, .25), ("PAGAMENTO", .16, .25), ("0004", .43, .25),
        ("-5,00", .735, .25), ("55,00", .87, .25),
        ("TRANSFERENCIA PIX", .16, .28),
    ]
    if defect == "precision":
        a[8] = ("900000000000000,01", .542, .18)
    if defect == "alias":
        a.append(("AG: 8888 | CC: 11111-2 |", .16, .171))
    if defect == "later":
        b[9] = ("09/05/2033", .05, .25)
    if defect == "far":
        a[-1] = ("PAGAMENTO", .16, .91)
    if defect == "scheduled":
        a.append(("PAGAMENTOS AGENDADOS", .16, .171))
    if defect in {"TRANSAÇÕES FUTURAS", "Operação futura", "Transferências futuras", "Compras futuras",
                  "Movimentações previstas", "Débitos previstos"}:
        a.append((defect, .16, .171))
    if defect == "payee":
        b[5] = ("REM: FUTURA LTDA", .16, .18)
    if defect == "day":
        a.pop(5)
    if defect == "gap":
        b[4] = ("Folha 5/8", .85, .12)
    if defect == "new_owner":
        b[1] = ("OUTRA | CNPJ: 77.777.777/0001-00", .19, .06)
    if defect == "swapped":
        a[8], a[9] = ("52,50", .595, .18), ("12,50", .87, .18)
    if defect == "overlap":
        b.append(("8,00", .595, .18))
    if defect == "dangling":
        b.append(("1,00", .595, .28))
    if defect == "unsigned":
        a[12] = ("2,50", .735, .25)
    if defect == "noncash":
        b[-1] = ("Lançamentos futuros", .16, .28)
    if defect == "date":
        b.append(("31/02/2033", .05, .18))
    if defect == "continuation":
        b[5] = ("OUTRA OPERACAO", .16, .18)
    if defect == "duplicate_reference":
        b.append(("0123", .43, .18))
    return grid_pdf([p[::-1] if reverse else p for p in [a, b]], scale=scale)


@pytest.mark.parametrize("scale,reverse", [(.85, False), (1.3, True)])
def test_partial_middle_pages_require_an_exact_continuous_ledger(scale, reverse):
    result = parse_pdf_transactions(fragment(scale=scale, reverse=reverse))
    assert [(r.date, r.amount) for r in result.transactions] == [
        ("2033-05-03", 12.5), ("2033-05-03", -2.5), ("2033-05-03", 10), ("2033-05-04", -5),
    ]
    assert result.transactions[2].description == "TRANSFERENCIA PIX REM: CLIENTE 22/04"
    assert [r.external_reference_id for r in result.canonical_transactions] == ["0001", "0002", "0003", "0004"]
    assert {p for p, _ in result.canonical_transactions[2].source_line_refs} == {1, 2}
    assert result.parse_metrics["partial_statement"] == 1
    assert result.parse_metrics["balance_bounds_unavailable"] == 1
    assert not result.parse_metrics["financial_controls_validated"]
    assert result.parse_metrics["printed_balance_checks"] == 3
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


def test_fragment_cannot_derive_an_account_or_global_bounds_from_a_memo():
    from app.application.default_conversion_pipeline import build_default_conversion_pipeline

    data = build_default_conversion_pipeline().run(
        filename="fragment.pdf", raw_bytes=fragment(), analysis_id="partial"
    ).analysis_data
    assert data.bank_code is data.bank_branch is data.account_number is None
    assert data.opening_balance is data.closing_balance is None
    assert data.pdf_processing_metrics["partial_statement"] == 1
    assert len(data.report_transactions) == 4


@pytest.mark.parametrize("defect", ["gap", "day", "new_owner", "swapped", "overlap", "dangling", "unsigned",
                                    "noncash", "date", "continuation", "duplicate_reference", "precision",
                                    "alias", "later", "far", "scheduled", "TRANSAÇÕES FUTURAS", "Operação futura",
                                    "Transferências futuras", "Compras futuras", "Movimentações previstas", "Débitos previstos"])
def test_a_partial_statement_cannot_discard_unresolved_money_or_scope(defect):
    with pytest.raises(InvalidFileContentError):
        parse_pdf_transactions(fragment(defect=defect))


def test_future_word_in_a_named_counterparty_does_not_change_the_statement_scope():
    result = parse_pdf_transactions(fragment(defect="payee"))
    assert result.transactions[2].description == "TRANSFERENCIA PIX REM: FUTURA LTDA"
