"""A position is never a posting. The same memo can occur in the amount column."""
from dataclasses import replace

import pytest

from app.application import pdf_parser
from app.application.errors import PdfFinancialValidationError
from app.application.parsers.pdf.explicit_inactive import recognize_explicit_inactive
from tests.fixtures.recovery_acceptance import grid_pdf
from tests.test_recovery_sweep_ocr import extraction


def itau_grid(*, amount_column=False, offset=0):
    page = [
        ("Itaú Empresas", .04, .04),
        ("Lançamentos do período: 01/02/2025 até 28/02/2025", .04, .09),
        ("Data", .04, .15), ("Lançamentos", .18, .15), ("Razão Social", .39, .15),
        ("CNPJ/CPF", .62, .15), ("Valor (R$)", .78, .15), ("Saldo (R$)", .91, .15),
        ("25/02/2025", .04, .22), ("SALDO EM CONTA CORRENTE", .18, .22),
        ("64,23", .78 if amount_column else .91, .22 + offset),
        ("31/01/2025", .04, .28), ("SALDO ANTERIOR", .18, .28), ("81,14", .91, .28),
        ("AVISO: EXEMPLO", .04, .40),
    ]
    return grid_pdf([page])


@pytest.mark.parametrize("offset", [0, .004, -.005, -.009])
def test_positions_without_printed_amounts_cannot_be_exported_as_postings(monkeypatch, offset):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    with pytest.raises(PdfFinancialValidationError):
        pdf_parser.parse_pdf_transactions(itau_grid(offset=offset))


def test_identical_memo_in_the_value_column_is_still_a_posting(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    result = pdf_parser.parse_pdf_transactions(itau_grid(amount_column=True))
    assert [(t.date, t.amount) for t in result.transactions] == [("2025-02-25", 64.23)]


INACTIVE = [
    "CAIXA", "Extrato por período", "Conta", "1234 / 001.123456-0",
    "Data", "14/03/2025 - 11:45", "Mês", "Fevereiro", "Lançamentos do período",
    "01/02/2025 até 28/02/2025", "Saldo anterior", "R$ 37,84 D",
    "Não há lançamentos para o período", "SAC CAIXA", "Ouvidoria",
]


@pytest.mark.parametrize("title", ["Lançamentos do período", "Período dos lançamentos", "Período de lançamentos"])
def test_one_declared_inactive_period_with_separate_opening_has_no_postings(title):
    lines = [*INACTIVE[:8], title, *INACTIVE[9:]]
    source = extraction([(text, .08, .035 + i * .048) for i, text in enumerate(lines)])
    result = pdf_parser._parse_scanned_pdf_with_textract_text_pages(source)
    assert result is not None
    assert not result.transactions and result.parse_metrics["statement_no_activity"] == 1
    assert result.parse_metrics["statement_period_end"] == "2025-02-28"
    assert "verified_closing_balance" not in result.parse_metrics


@pytest.mark.parametrize("change", [
    {12: "Nenhum agendamento"}, {9: "31/02/2025 até 31/03/2025"},
    {9: "02/03/2025 até 01/03/2025"}, {10: "Pagamento"}, {11: "R$ 37,84"},
    {11: "R$ 37,84 D 20,00 C"}, {6: "02/02/2025 PIX"}, {13: "R$ 19,80 C"},
])
def test_inactivity_never_hides_unaccounted_evidence(change):
    page = "\n".join(change.get(i, value) for i, value in enumerate(INACTIVE))
    assert recognize_explicit_inactive([page]) is None


@pytest.mark.parametrize("extra", [
    ["12/02/2025 - 09:13", "TED RECEBIDA", "19 , 80 C"], ["12 / 02 / 2025"],
    ["CONTA 43214"], ["Depósito", "9", ",", "00"], ["TED RECEBIDA"],
])
def test_inactive_header_cannot_swallow_independent_rows(extra):
    assert recognize_explicit_inactive(["\n".join([*INACTIVE[:8], *extra, *INACTIVE[8:]])]) is None


def test_split_caixa_operation_is_not_part_of_the_account():
    from app.application.parsers.pdf.ofx_evidence import statement_headers
    from app.application.parsers.service import ParsedDocument

    lines = [*INACTIVE[:3], "0045 / 0123.000000000777-2", *INACTIVE[4:]]
    result = pdf_parser._explicit_inactive_result(["\n".join(lines)])
    parsed = ParsedDocument(file_type="pdf", transactions=[], layout_inference_name=result.layout.layout_name,
                            extracted_text=result.extracted_text, parse_metrics=result.parse_metrics)
    facts = statement_headers(parsed)["statement-1"]
    assert (facts["bank_branch"], facts["account_number"]) == ("0045", "000000000777-2")
    assert not facts.get("conflicts")


def test_inactive_declaration_does_not_cover_a_second_page():
    assert recognize_explicit_inactive(["\n".join(INACTIVE), "16/02/2025 Operação 3,20 D"]) is None


@pytest.mark.parametrize(("hint", "position", "explicit", "expected"), [
    (-.01, .01, False, .01), (.01, -.01, False, -.01),
    (-.01, .01, True, -.01), (.01, -.01, True, .01),
    (-.01, .00, False, -.01), (-.01, -.01, False, -.01),
])
def test_exact_movement_direction_is_not_lost_within_balance_tolerance(hint, position, explicit, expected):
    row = pdf_parser._build_parsed_transaction(
        date="2025-04-14", description="Operação fictícia", amount=hint,
        running_balance=position, has_explicit_amount_sign=explicit, raw_amount_token="0,01",
    )
    opening = pdf_parser._PdfLine("SALDO ANTERIOR 0,00", 1, 1)
    row = replace(row, source_page=1, source_line=2)
    actual, = pdf_parser._resolve_adjacent_directions([row], opening, 0)
    assert actual.transaction.amount == expected
    assert actual.transaction.type == ("inflow" if expected > 0 else "outflow")
    assert ("amount_sign_from_printed_balances" in actual.warnings) == (hint != expected)


@pytest.mark.parametrize("texts", [
    ["03/02/2025 PIX RECEBIDO 0,01 10,00", "02/02/2025 PIX RECEBIDO 0,01 9,99", "01/02/2025 RECEBIMENTO +1,00 9,98"],
    ["SALDO ANTERIOR 10,00", "02/02/2025 TARIFA -0,02", "02/02/2025 PIX RECEBIDO 0,01 9,99"],
    ["01/02/2025 PIX RECEBIDO 0,01 10,00", "01/02/2025 PIX RECEBIDO 0,01 9,99"],
])
def test_never_flip_credits_with_descending_or_nonadjacent_positions(texts):
    rows, _ = pdf_parser._parse_tabular_statement_rows(
        [pdf_parser._PdfLine(text, 1, index) for index, text in enumerate(texts, 1)])
    credits = [r for r in rows if "PIX" in r.transaction.description]
    assert credits and all(r.transaction.amount == .01 for r in credits)
