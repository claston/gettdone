"""A reconciled ledger is not a receipt for an instruction."""
from dataclasses import replace

import pytest

from app.application.errors import PdfFinancialValidationError
from app.application.parsers.pdf.bb_cash_ocr import parse_bb_cash_ocr
from app.application.parsers.posting_authority import unsettled_posting
from tests.test_bb_printed_marks import edit_source, sample
from tests.test_recovery_sweep_ocr import extraction


@pytest.mark.parametrize("memo", [
    "Pix - Agendamento 04/03 11:20 Loja Verde STATUS EM FILA",
    "Pix - Agendamento 02/03 13:30 Mercado Novo STATUS FALHA",
    "Transferência agendada foi efetivada?",
    "Pagamento programado liquidado ?",
    "Pix - Agendamento REF 777 STATUS FALHA",
    "Pix - Agendamento Loja Verde STATUS EM FILA?",
    "Transferência foi efetivada?",
])
def test_unresolved_execution_cannot_be_confirmed_by_an_exact_balance(memo):
    _, source = sample()
    candidate = edit_source(source, {11: "12,50 C", 13: "333 " + memo})
    with pytest.raises(PdfFinancialValidationError, match="efetivados"):
        parse_bb_cash_ocr(candidate)


@pytest.mark.parametrize("memo", [
    "Transferência agendada foi efetivada",
    "Pagamento programado liquidado",
    "Pix recebido Loja Em Fila",
    "Pix recebido de Falha LTDA",
    "Transferência agendada foi efetivada Ref. próxima entrega?",
    "Pix agendado foi efetivado Ref. TED anterior com STATUS FALHA",
    "Estorno agendamento de PIX original com STATUS FALHA",
    "Tarifa de agendamento",
])
def test_other_subjects_and_settled_instructions_are_preserved(memo):
    assert not unsettled_posting(memo)


def continued_page(repeat, memo="Crédito", details=()):
    header = [("Histórico", .40, .08), ("Documento", .69, .08), ("Valor R$", .81, .08), ("Saldo", .90, .08)]
    first = extraction([*header, ("01/03/2024", .10, .16), ("Saldo anterior", .40, .16), ("0,00 C", .90, .16),
                        ("02/03/2024", .10, .20), ("333 " + memo, .40, .20), ("10,00 C", .81, .20)])
    second = extraction([*(header if repeat else header[:1]), *details, ("03/03/2024", .10, .13),
                         ("333 Tarifa", .40, .13), ("10,00 D", .81, .13),
                         ("31/03/2024", .10, .30), ("999 SALDO", .40, .30), ("0,00 C", .90, .30)], page=2)
    return replace(first, pages=[*first.pages, *second.pages])


@pytest.mark.parametrize("repeat", [False, True])
def test_a_repeated_grid_heading_does_not_extend_a_previous_memo(repeat):
    result = parse_bb_cash_ocr(continued_page(repeat))
    assert [r.transaction.description for r in result.rows] == ["Crédito" if repeat else "Crédito Histórico", "Tarifa"]
    assert [r.transaction.amount for r in result.rows] == [10, -10]


@pytest.mark.parametrize("status", [
    "STATUS: FALHA", "STATUS EM FILA", "Ref. TED anterior - PIX atual STATUS FALHA",
    "Ref. TED anterior com STATUS FALHA - PIX atual STATUS EM FILA",
])
@pytest.mark.parametrize("reverse", [True, False])
def test_continuation_is_not_confirmation_when_execution_is_disputed(status, reverse):
    details = [("Foi efetivado", .4, .097), (status, .4, .113)]
    if reverse:
        details.reverse()
    with pytest.raises(PdfFinancialValidationError, match="efetivados"):
        parse_bb_cash_ocr(continued_page(True, "Pix agendado", details))
    control = parse_bb_cash_ocr(continued_page(True, "Pix agendado", [("Foi efetivado", .4, .097)]))
    assert control.rows[0].transaction.description == "Pix agendado Foi efetivado"
