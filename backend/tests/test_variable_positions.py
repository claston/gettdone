"""Integer and tenths are money only within a printed monetary column."""
import pytest

from app.application import pdf_parser
from app.application.errors import PdfFinancialValidationError
from tests.fixtures.recovery_acceptance import grid_pdf
from tests.fixtures.variable_positions import cells, ledger, sample


@pytest.mark.parametrize("compact,title", [(True, "Lançamento"), (True, "Histórico"), (False, "Lançamento")])
def test_every_position_and_signed_movement_survives_in_printed_order(compact, title):
    raw, expected = sample(compact=compact, title=title)
    result = pdf_parser.parse_pdf_transactions(raw)
    rows = result.canonical_transactions
    assert [(r.date, r.amount, r.description, r.external_reference_id, r.source_page, r.running_balance)
            for r in rows] == [(d, c / 100, h, ref, p, b / 100) for d, c, h, ref, p, b in expected]
    assert result.parse_metrics["balance_consistency_checked"] == len(expected) - 1
    assert result.parse_metrics["balance_consistency_failed"] == 0


def grid(value, balance, *, title="Histórico", reverse=False, memo="ESTORNO DE COMPRA 31"):
    x, y = (.88, .68) if reverse else (.68, .88)
    fields = [("Extrato de conta corrente", .05, .05), ("Data", .05, .10), (title, .22, .10),
              ("Valor", x, .10), ("Saldo", y, .10), ("01/05/2026", .05, .15), (memo, .22, .15),
              (value, x, .15), (balance, y, .15), ("02/05/2026", .05, .20), ("TED", .22, .20),
              ("-3,10", x, .20), ("37,90", y, .20)]
    return grid_pdf([sorted((f for f in fields if f[0]), key=lambda f: (f[2], f[1]))])


@pytest.mark.parametrize("value,expected", [("41", 41), ("41,0", 41), ("+41", 41), ("- 41,5", -41.5),
                                             ("-41, 5", -41.5), ("-41,50", -41.5)])
@pytest.mark.parametrize("reverse", [True, False])
def test_printed_roles_not_the_memo_or_the_delta_determine_the_value(value, expected, reverse):
    result = pdf_parser.parse_pdf_transactions(grid(value, "41,00", reverse=reverse))
    row = result.canonical_transactions[0]
    assert (row.description, row.amount, row.running_balance) == ("ESTORNO DE COMPRA 31", expected, 41)
    assert result.transactions[1].amount == -3.1


@pytest.mark.parametrize("value", ["", "1,232", "4O", "41 D +", "-41 C", "1 21", "41 72"])
def test_an_unresolved_cell_must_not_fall_back_to_the_position(value):
    with pytest.raises(PdfFinancialValidationError, match="página 1"):
        pdf_parser.parse_pdf_transactions(grid(value, "41,00", title="Lançamento"))


@pytest.mark.parametrize("reverse", [False, True])
def test_compact_grid_does_not_require_a_spatial_gap_for_signed_or_decimal_postings(reverse):
    from tests.test_statement_monetary_roles import read

    head = "Data Lançamento Descrição " + ("Saldo Valor" if reverse else "Valor Saldo")
    pairs = [("11/06/2031 PIX ALFA LOTE 73", "-22", "-2,00"),
             ("10/06/2031 PIX BETA", "5,5", "20,01"),
             ("09/06/2031 PIX BETA", "5,50", "14,50")]
    lines = [f"{h} {b} {a}" if reverse else f"{h} {a} {b}" for h, a, b in pairs]
    result = read((head, *lines))
    assert [(r.description, r.amount, r.running_balance) for r in result.canonical_transactions] == [
        ("PIX ALFA LOTE 73", -22, -2), ("PIX BETA", 5.5, 20.01), ("PIX BETA", 5.5, 14.5)]
    assert result.parse_metrics["balance_consistency_failed"] == 2


@pytest.mark.parametrize("missing", ["", "-23,999", "-23,0D C"])
def test_compact_mixed_precision_cannot_use_a_lone_balance_as_cash(missing):
    from tests.test_statement_monetary_roles import read

    with pytest.raises(PdfFinancialValidationError):
        read(("Data Descrição Valor Saldo", f"11/06/2031 PIX LIMA {missing} -2,00",
              "10/06/2031 PIX ALFA 5,5 20,00", "09/06/2031 PIX ALFA 5,50 14,50"))


@pytest.mark.parametrize("value", ["- 15,5", "R$ - 15,5", "- R$ 15,5", "15,5 D", "-15,5"])
@pytest.mark.parametrize("document", [True, False])
def test_compact_detached_sign_is_part_of_the_cell(value, document):
    from tests.test_statement_monetary_roles import read

    code = " 004721" if document else ""
    header = "Data Histórico" + (" Documento" if document else "") + " Valor Saldo"
    parsed = read((header, f"03/04/2031 ACERTO LIMA{code} {value} 1050,00",
                   f"02/04/2031 TED LIMA{code} 10,12 1065,50"))
    row = parsed.canonical_transactions[0]
    assert (row.amount, row.description, row.running_balance) == (-15.5, "ACERTO LIMA" + code, 1050)


@pytest.mark.parametrize("value", ["", "4O,5", "15", "-1,5 17,0", "-1.015"])
@pytest.mark.parametrize("position", ["1050,00", "-1050,00", "+1050,00"])
def test_one_incomplete_row_cannot_borrow_the_only_readable_amount(value, position):
    from tests.test_statement_monetary_roles import read

    with pytest.raises(PdfFinancialValidationError):
        read(("Data Histórico Valor Saldo", f"03/04/2031 ACERTO LIMA {value} {position}",
              "02/04/2031 TED LIMA 10,12 -1065,50"))


@pytest.mark.parametrize("fragment", ["4O,5", "15", "-1.015", ""])
def test_a_sign_on_an_unanchored_first_position_is_not_proof_of_cash(fragment):
    from tests.test_statement_monetary_roles import read

    with pytest.raises(PdfFinancialValidationError):
        read(("Data Histórico Valor Saldo", f"04/05/2026 ACERTO SOL {fragment} -10,20",
              "03/05/2026 PIX RECEBIDO SOL +3,10 5,30", "02/05/2026 TARIFA -3,04 2,20"))


@pytest.mark.parametrize("memo", ["PIX ALFA 15", "PIX RECEBIDO ALFA 4O,5", "TARIFA ALFA"])
def test_sparse_initial_movement_requires_uncontested_direction_and_amount(memo):
    from tests.test_statement_monetary_roles import read

    tail = ("02/01/2026 PIX RECEBIDO SOL +8,00 8,00", "03/01/2026 TARIFA SOL -4,00 4,00")
    with pytest.raises(PdfFinancialValidationError):
        read(("Data Histórico Valor Saldo", f"01/01/2026 {memo} +3,00", *tail))
    result = read(("Data Histórico Valor Saldo", "01/01/2026 PIX RECEBIDO ALFA +3,00", *tail))
    assert [r.amount for r in result.transactions] == [3, 8, -4]


def test_documentary_difference_preserves_amounts_and_both_transitions():
    rows = ledger()
    changed = list(rows[12])
    changed[5] += 200
    rows[12] = tuple(changed)
    parsed = pdf_parser.parse_pdf_transactions(grid_pdf(cells(rows)))
    assert [r.amount for r in parsed.transactions] == [c / 100 for _, c, *_ in rows]
    assert [i for i, r in enumerate(parsed.canonical_transactions) if "balance_consistency_failed" in r.warnings] == [12, 13]
    assert not parsed.parse_metrics.get("financial_controls_validated")
