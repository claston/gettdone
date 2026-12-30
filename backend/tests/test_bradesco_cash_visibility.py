"""A known geometry conflict must not fall through to positional text order."""
import pytest

from app.application.errors import PdfFinancialValidationError
from app.application.parsers.pdf.layout_specific.bradesco_net_empresa import validate_cash_visibility
from app.application.parsers.pdf.native_table_source import read_native_table_source
from tests.fixtures.recovery_acceptance import grid_pdf


def statement(*, amount=.68, position=.9, shift=0, scale=1):
    return grid_pdf([[
        ("Bradesco Net Empresa", .07, .07), ("Extrato Mensal / Por Período", .07, .1),
        ("Extrato de: Ag: 5555 | CC: 12345-8 | Entre 01/04/2025 e 30/04/2025", .07, .13),
        ("Data", .07, .2), ("Lançamento", .21, .2), ("Dcto.", .55, .2),
        ("Crédito (R$)", .66, .2), ("Débito (R$)", .78, .2), ("Saldo (R$)", .89, .2),
        ("31/03/2025", .07, .24), ("SALDO ANTERIOR", .21, .24), ("123,40", .90, .24),
        ("03/04/2025", .07, .28), ("DEPÓSITO EXEMPLO", .21, .28), ("10021", .55, .28),
        ("16,60", amount, .28+shift), ("140,00", position, .28),
    ]], scale=scale)


@pytest.mark.parametrize("scale", [0.9, 1, 1.2])
@pytest.mark.parametrize("kwargs", [{"amount": 1.02}, {"position": .993},
                                    {"amount": .89}, {"amount": .904, "shift": .001}])
def test_clipped_or_overlapping_cash_is_not_a_ledger_with_a_balance_warning(scale, kwargs):
    source = read_native_table_source(statement(scale=scale, **kwargs), preserve_text_objects=True)
    with pytest.raises(PdfFinancialValidationError):
        validate_cash_visibility(source)


def test_separate_amount_and_position_survive():
    validate_cash_visibility(read_native_table_source(statement(), preserve_text_objects=True))
