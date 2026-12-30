"""Synthetic statement cells with a distinct agency column and an independent position."""
import pytest

from app.application import pdf_parser
from app.application.errors import PdfFinancialValidationError
from app.application.pdf_review_guidance import build_pdf_review_guidance
from tests.fixtures.recovery_acceptance import grid_pdf


@pytest.mark.parametrize("broken", [True, False])
def test_unverified_identity_is_not_confused_with_origin_in_review(broken):
    data = dict(file_type="pdf", layout_inference_name="native_statement_origin_column_v1",
                pdf_processing_metrics=dict(balance_consistency_failed=int(broken),
                    printed_interval_discrepancies=int(broken), statement_row_coverage_rate=1,
                    statement_rows_expected=3, statement_rows_parsed=3))
    note = build_pdf_review_guidance(data)
    assert "Ag/Origem" in note["message"] and "OFX" in note["message"]
    if broken:
        assert note["category"] == "financial_discrepancy"
        assert "variação entre saldos" in note["message"]
    data.update(bank_code="001", bank_branch="1257", account_number="65708")
    assert "Ag/Origem" not in (build_pdf_review_guidance(data) or {}).get("message", "")


def pages(*, opening="100,00", first="20,00", middle="5,00", position="120,00", last="110,00"):
    return [[
        ("Extrato", .80, .04), ("Data de emissão: 03/05/2025 - 11:23:10", .70, .075),
        ("Extrato do dia: 01/04/2025 até 30/04/2025", .62, .11),
        ("Pessoa Exemplo", .08, .15), ("1579/00846-7", .80, .15),
        ("Saldo em conta:", .67, .19), ("R$ "+last, .84, .19),
        ("Data", .06, .25), ("Lançamentos", .18, .25), ("Ag/Origem", .61, .25),
        ("Valor (R$)", .75, .25), ("Saldo(R$)", .87, .25),
        ("Saldo anterior", .18, .31), (opening, .87, .31),
        ("02/04/2025", .06, .36), ("Depósito", .18, .36), (first, .75, .36), ("120,00", .87, .36),
        ("02/04/2025", .06, .42), ("Crédito em", .18, .408), ("conta", .18, .432),
        ("0017", .61, .42), (middle, .75, .42), (position, .87, .42), ("1", .95, .95),
    ], [
        ("30/04/2025", .06, .14), ("Envio", .18, .14), ("0017", .61, .14),
        ("-10,00", .75, .14), (last, .87, .14), ("2", .95, .95),
    ]]


@pytest.mark.parametrize("scale", [.7, 1, 1.8])
def test_printed_origin_is_not_a_document_number_and_discrepancy_does_not_flip_a_sign(scale):
    result = pdf_parser.parse_pdf_transactions(grid_pdf(pages(), scale))
    assert [r.description for r in result.transactions] == ["Depósito", "Crédito em conta AG/ORIGEM 0017",
                                                            "Envio AG/ORIGEM 0017"]
    assert [r.amount for r in result.transactions] == [20, 5, -10]
    assert result.parse_metrics["printed_interval_discrepancies"] == 1
    assert result.parse_metrics["printed_balance_checks"] == 3
    assert result.parse_metrics["financial_controls_validated"] == 0
    assert result.parse_metrics["export_recommendation"] == "review_recommended"
    assert [i for i,r in enumerate(result.canonical_transactions) if "balance_consistency_failed" in r.warnings] == [1]
    assert result.parse_metrics["terminal_posting_balance"] == 110
    assert "printed_closing_balance" not in result.parse_metrics


@pytest.mark.parametrize("title", ["Lançamentos futuros", "Transações futuras", "Agendamentos", "Operações pendentes"])
def test_an_unsettled_section_heading_cannot_validate_a_cash_flow(title):
    grid = pages(position="125,00", last="115,00")
    grid[0].append((title, .18, .218))
    with pytest.raises(PdfFinancialValidationError):
        pdf_parser.parse_pdf_transactions(grid_pdf(grid))


@pytest.mark.parametrize("label,total", [("Total de saídas", "-10,00"), ("Total de entradas", "25,00")])
def test_repeated_final_position_with_a_confirmed_total_is_not_an_extra_posting(label, total):
    grid = pages(position="125,00", last="115,00")
    grid[1][-1:-1] = [("30/04/2025", .06, .22), (label, .18, .22), (total, .75, .22), ("115,00", .87, .22)]
    result = pdf_parser.parse_pdf_transactions(grid_pdf(grid))
    assert [r.amount for r in result.transactions] == [20, 5, -10]
    assert result.parse_metrics["printed_balance_checks"] == 3


@pytest.mark.parametrize("label", ["Saldo", "Total de saídas", "Total de entradas", "Subtotal", "Lançamentos futuros"])
def test_unresolved_control_cannot_become_a_confirmed_movement(label):
    grid = pages(position="125,00", last="115,00")
    grid[1][-1:-1] = [("30/04/2025", .06, .22), (label, .18, .22), ("9,99", .75, .22), ("115,00", .87, .22)]
    with pytest.raises(PdfFinancialValidationError):
        pdf_parser.parse_pdf_transactions(grid_pdf(grid))


def test_payment_to_a_business_named_total_is_a_real_posting():
    grid = pages(position="125,00", last="115,00")
    grid[1][1] = ("Total Comércio Ltda", .18, .14)
    assert pdf_parser.parse_pdf_transactions(grid_pdf(grid)).transactions[-1].amount == -10


def test_clean_chain_and_duplicated_operations_stay_independent():
    grid = pages(position="125,00", last="120,00")
    grid[0][-1:-1] = [("02/04/2025", .06, .49), ("Crédito em conta", .18, .49), ("0017", .61, .49),
                       ("5,00", .75, .49), ("130,00", .87, .49)]
    r = pdf_parser.parse_pdf_transactions(grid_pdf(grid))
    assert [t.amount for t in r.transactions] == [20, 5, 5, -10]
    assert r.parse_metrics["financial_controls_validated"] == 1
    assert r.transactions[1].description == r.transactions[2].description


def test_explicit_debit_is_not_reversed_to_force_the_printed_position():
    grid = pages(middle="-5,00", position="125,00", last="115,00")
    result = pdf_parser.parse_pdf_transactions(grid_pdf(grid))
    assert [t.amount for t in result.transactions] == [20, -5, -10]
    assert result.parse_metrics["financial_controls_validated"] == 0
    assert result.parse_metrics["printed_interval_discrepancies"] == 1


@pytest.mark.parametrize("fragment", ["-", "3.00", "02/04/2025 -4,00", "11,00 C", "Saldo anterior"])
def test_hidden_fields_do_not_become_part_of_a_wrapped_description(fragment):
    grid = pages()
    grid[0][-5] = (fragment, .18, .432)
    with pytest.raises(PdfFinancialValidationError):
        pdf_parser.parse_pdf_transactions(grid_pdf(grid))


@pytest.mark.parametrize("extra", [
    ("0002", .61, .42), ("-1,00", .75, .41), ("3,00", .18, .39),
    ("ESTORNO", .18, .53), ("-", .72, .36), ("00/04/2025", .06, .54),
    ("22/04/2025", .06, .44), ("-100,00", .85, .17),
])
def test_unassigned_and_competing_fields_are_rejected(extra):
    grid = pages()
    grid[0].append(extra)
    with pytest.raises(PdfFinancialValidationError):
        pdf_parser.parse_pdf_transactions(grid_pdf(grid))


@pytest.mark.parametrize("mutation", ["gap", "truncated", "bad_cent", "swap", "out", "loose", "sign", "loose_wrap"])
def test_missing_page_or_misaligned_amounts_are_not_hidden(mutation):
    grid = pages()
    if mutation == "gap":
        grid[1][-1] = ("3", .95, .95)
    elif mutation == "truncated":
        grid[1].pop(3)
    elif mutation == "bad_cent":
        grid[1][3] = ("-10,0", .75, .14)
    elif mutation == "swap":
        grid[1][4] = ("110,00", .75, .14)
    elif mutation == "out":
        grid[1][3] = ("-10,00", 1.01, .14)
    elif mutation == "loose":
        grid[1][2] = ("0017", .61, .16)
    elif mutation == "sign":
        grid[1][3] = ("+ -10,00", .75, .14)
    else:
        grid[0][-5] = ("conta", .18, .461)
    with pytest.raises(PdfFinancialValidationError):
        pdf_parser.parse_pdf_transactions(grid_pdf(grid))
