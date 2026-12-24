"""Independent contrasts for header, scope and occurrence boundaries."""

from dataclasses import replace

import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import PdfFinancialValidationError
from app.application.parsers.pdf import fund_sections
from app.application.parsers.pdf.statement_coverage import require_generic_statement_coverage
from tests.h3_finance.cases import Scenario, build
from tests.h3_finance.reader import render
from tests.h3_finance.statements import OPERATIONS
from tests.ocr_conversion_http_helpers import public_client
from tests.test_statement_monetary_roles import BANK, CASH, FUND, HEADER, TYPE_HEADER, TYPED, native, read


@pytest.mark.parametrize("ocr", [False, True])
def test_reordered_type_governs_the_new_block_only(ocr):
    head = "Date Description Type Amount"
    row = "2025-04-03 Debit refund CREDIT 7.00"
    first = (TYPE_HEADER, TYPED[0])
    control = read(first, (TYPE_HEADER, "2025-04-03 CREDIT Debit refund 7.00"), ocr=ocr)
    changed = read(first, (head, row), ocr=ocr)
    assert [(r.date, r.amount) for r in changed.transactions] == [(r.date, r.amount) for r in control.transactions]
    assert changed.transactions[-1].description == "Debit refund CREDIT"
    assert changed.canonical_transactions[-1].source_page == 2


def test_incompatible_header_cannot_silently_inherit_type():
    with pytest.raises(PdfFinancialValidationError):
        read((TYPE_HEADER, TYPED[0]), ("Date Description Category Amount", "2025-04-03 Debit refund Transfer 7.00"))


@pytest.mark.parametrize("operation", OPERATIONS)
def test_repeated_positions_preserve_vertical_return(operation):
    first = ("Extrato de conta corrente", "02/04/2025", "PIX ALFA", "25,00")
    value = "+35,00" if operation in OPERATIONS[:4] else "-35,00"
    end = ("Movimentações em conta corrente", "03/04/2025", operation, value)
    plain = read(first, end)
    changed = read(first, FUND, (*FUND, *end))
    assert [r.amount for r in changed.transactions] == [r.amount for r in plain.transactions]
    assert [r.source_page for r in changed.canonical_transactions] == [1, 3]


def test_same_page_account_resumption_does_not_extend_the_previous_memo():
    first = ("Extrato de conta corrente", "02/04/2025", "PIX ALFA", "25,00")
    position = ("Fundos de investimento", "Quantidade de cotas Valor da cota",
                "01/04/2025", "POSIÇÃO DISPONÍVEL", "400,00")
    last = ("03/04/2025", "DÉBITO AUTOMÁTICO", "-35,00")
    control = read((*first, *last))
    mixed = read((*first, *position, "Conta corrente", *last))
    assert [(r.description, r.amount) for r in mixed.transactions] == [
        (r.description, r.amount) for r in control.transactions
    ]
    assert [r.source_line for r in mixed.canonical_transactions] == [4, 13]


def test_unknown_vertical_posting_in_portfolio_cannot_be_erased():
    with pytest.raises(PdfFinancialValidationError):
        read((*BANK, HEADER, *CASH, *FUND, "05/04/2025", "TRANSFERÊNCIA EFETIVADA", "+15,20"))


def test_coverage_survives_destructive_mask(monkeypatch):
    first = ("Extrato de conta corrente", "02/04/2025", "PIX ALFA", "25,00")
    end = ("Movimentações em conta corrente", "03/04/2025", "TED EFETIVADA", "+35,00")
    raw = native(first, (*FUND, *end))

    def broken_mask(pages):
        return [pages[0], ""] if pages[1] else pages

    monkeypatch.setattr(fund_sections, "cash_pages_outside_funds", broken_mask)
    with pytest.raises(PdfFinancialValidationError, match="confirmar todas"):
        build_default_conversion_pipeline().run(filename="test.pdf", raw_bytes=raw, analysis_id="scope")


def test_coverage_survives_reader_choice_and_zero_net_loss():
    result = read((*BANK, "Data Histórico Movimento Saldo", "02/04/2025 PIX LUME +7,00",
                   "02/04/2025 TARIFA ECO -7,00 0,00", "03/04/2025 PIX SOL +7,00 7,00"))
    for parser in ("tabular", "inline", "grouped"):
        damaged = replace(result, canonical_transactions=result.canonical_transactions[2:],
                          parse_metrics={"selected_parser": parser, "parser_selection_reason": "printed_statement_columns"})
        with pytest.raises(PdfFinancialValidationError, match="confirmar todas"):
            require_generic_statement_coverage(damaged)


def test_unambiguous_carry_preserves_opening_and_closing():
    first = (*BANK, HEADER, "01/04/2025 SALDO ANTERIOR -33,92", CASH[0])
    second = (HEADER, *CASH[1:])
    control = read(first, second)
    changed = read(first, (HEADER, "02/04/2025 SALDO TRANSPORTADO -9,12", *CASH[1:]))
    assert [r.amount for r in changed.transactions] == [r.amount for r in control.transactions]
    assert changed.parse_metrics["printed_opening_balance"] == -33.92
    assert changed.canonical_transactions[-1].running_balance == 0


@pytest.mark.real_http
def test_reference_comes_from_printed_cell_in_download(tmp_path):
    doc = build(Scenario("reference", "pdf", memo="PIX LOJA 42"))
    owner = {"anonymous_fingerprint": "reference-check"}
    with public_client(tmp_path) as client:
        response = client.post("/convert", data=owner, files={"file": ("case.pdf", render("pdf", doc.rows), "application/pdf")})
        assert response.status_code == 200
        analysis = response.json()["analysis"]
        result = client.get("/convert-report/" + analysis["analysis_id"], params={**owner, "format": "ofx"})
        assert result.status_code == 200
        first, second = result.content.decode("cp1252").split("<STMTTRN>")[1:]
        assert "PIX LOJA 42" in first and "<CHECKNUM>" not in first
        assert "<CHECKNUM>0007" in second
        assert [r["document_number"] for r in analysis["preview_transactions"]] == [None, "0007"]


def test_trailing_type_keeps_an_opening_phrase_in_the_memo():
    result = read(("Date Description Type Amount", "2025-04-02 Saldo anterior ajustado DEBIT 5.00",
                   "2025-04-03 Transfer CREDIT 7.00"))
    assert [r.amount for r in result.transactions] == [-5, 7]


def test_untyped_total_is_not_a_posting_but_a_typed_total_is():
    page = ("Bank Statement", "Date              Type              Description            Amount",
            "2025-04-01        CREDIT            Total credits          5.00",
            "2025-04-02                          Total credits          5.00")
    assert [r.amount for r in read(page).transactions] == [5]


def test_no_inferred_bank_from_the_resumption_heading_or_portfolio_issuer():
    first = ("Extrato de conta corrente", "Agência 0010 Conta 90001-1", "02/04/2025", "PIX ALFA", "25,00")
    end = ("Movimentações em conta corrente", "03/04/2025", "TED EFETIVADA", "+35,00")
    for pages, code in [((first, (*FUND, *end)), None),
                        ((("Banco do Brasil", *FUND), ("Santander", *first, *end)), "033")]:
        data = build_default_conversion_pipeline().run(filename="case.pdf", raw_bytes=native(*pages), analysis_id="mixed").analysis_data
        assert data.bank_code == code
        assert data.account_number == "90001-1"


def test_long_amount_straddling_both_direction_columns_is_not_unambiguous():
    header = f"{'Date Description':36}{'Credit':14}Debit"
    aligned = f"{'2025-04-02 Entry':36}12,345.00"
    assert read((header, aligned)).transactions[0].amount == 12345
    with pytest.raises(PdfFinancialValidationError):
        read((header, aligned, f"{'2025-04-03 Other':42}12,345.00"))


def test_pending_scope_ends_at_the_next_posted_section():
    page = (TYPE_HEADER, TYPED[0], "Pending transactions", TYPE_HEADER, TYPED[1],
            "Transactions posted", TYPE_HEADER, TYPED[2])
    assert [r.amount for r in read(page).transactions] == [21, 11]


@pytest.mark.parametrize("heading", ["Settled transactions", "Cleared transactions"])
def test_posting_after_empty_pending_section(heading):
    page = (TYPE_HEADER, TYPED[0], "Pending transactions", "None", heading, TYPE_HEADER, TYPED[2])
    assert [r.amount for r in read(page).transactions] == [21, 11]


def test_pending_continuation_requires_an_explicit_return_to_cash():
    head = "Data Tipo Histórico Valor"
    first = (head, "02/04/2025 Crédito PIX ALFA 21,00", "Lançamentos futuros",
             head, "02/04/2025 Débito Agendamento 5,00")
    continuation = (head, "03/04/2025 Débito Compra 9,00")
    posted = (head, "04/04/2025 Débito Tarifa 7,00")
    assert [r.amount for r in read(first, continuation).transactions] == [21]
    for title in ("Movimentações realizadas", "Movimentações do período", "Lançamentos realizados",
                  "Movimentações efetivadas", "Lançamentos em conta", "Transações efetivadas"):
        result = read(first, (*continuation, title, *posted))
        assert [(r.amount, r.source_page) for r in result.canonical_transactions] == [(21, 1), (-7, 2)]
    for title in ("Conta corrente", "Extrato de conta corrente - Abril 2025", "Lançamentos em análise e efetivados"):
        with pytest.raises(PdfFinancialValidationError):
            read(first, (title, *posted))


def test_short_type_across_column_changes_and_signed_amounts():
    page = ("Data          Tipo       Histórico                   Valor",
            "02/04/2025    C          LOJA D                      21,00 C",
            "03/04/2025    D          LOJA C                      -5,00")
    tail = ("Data          Histórico              Valor          Tipo",
            "03/04/2025    SALDO ANTERIOR         16,00          C",
            "04/04/2025    PIX RECEBIDO           7,00           D")
    assert [r.amount for r in read(page, tail).transactions] == [21, -5, -7]
    with pytest.raises(PdfFinancialValidationError):
        read(page, (tail[0], tail[-1].replace("7,00", "+7,00")))


@pytest.mark.parametrize("value", ["+7,00", "7,00 C", "R$ +7,00"])
def test_short_debit_cannot_override_credit(value):
    with pytest.raises(PdfFinancialValidationError):
        read(("Data          Histórico             Tipo        Valor",
              f"04/04/2025    PIX ALFA              D           {value}"))


def test_isolated_letter_in_memo_cannot_supply_a_missing_type():
    with pytest.raises(PdfFinancialValidationError):
        read(("Data          Histórico             Tipo        Valor",
              "04/04/2025    LOJA C                            7,00"))
    rows = (("Data", "Histórico", "Tipo", "Valor"), ("01/04/2025", "PIX ALFA", "Crédito", "11,00"),
            ("02/04/2025", "PIX RECEBIDO MERCADO CENTRAL  D", "", "7,00"))
    with pytest.raises(PdfFinancialValidationError):
        build_default_conversion_pipeline().run(filename="tipo.pdf", raw_bytes=render("pdf", (rows,)), analysis_id="tipo")


def test_coverage_reserves_explicit_signs_before_matching_unsigned_repetitions():
    result = read(("Data Histórico Valor Saldo disponível",
                   "02/04/2025 TARIFA ALFA 7,00 93,00",
                   "02/04/2025 PIX BETA +7,00 100,00",
                   "02/04/2025 TARIFA ALFA 7,00 93,00"))
    rows = result.canonical_transactions
    assert [row.amount for row in rows] == [-7, 7, -7]
    require_generic_statement_coverage(result)
    for damaged in (rows[1:], rows[2:], [rows[0]] * 3, [rows[0], rows[1], rows[1]]):
        with pytest.raises(PdfFinancialValidationError, match="confirmar todas"):
            require_generic_statement_coverage(replace(result, canonical_transactions=damaged))


def test_unsigned_receipt_cannot_be_published_as_a_payment():
    page = ("Data Histórico Valor Saldo disponível", "01/04/2025 SALDO ANTERIOR 100,00",
            "02/04/2025 PIX RECEBIDO PAGAMENTO CLIENTE 7,00 107,00", "03/04/2025 TARIFA -2,00 105,00")
    with pytest.raises(PdfFinancialValidationError):
        require_generic_statement_coverage(read(page))
    explicit = (*page[:2], page[2].replace(" 7,00", " +7,00"), page[3])
    result = read(explicit)
    require_generic_statement_coverage(result)
    assert [row.amount for row in result.transactions] == [7, -2]


def test_vertical_cash_may_not_be_consumed_as_part_of_a_position_label():
    with pytest.raises(PdfFinancialValidationError):
        read((*BANK, HEADER, *CASH, *FUND, "05/04/2025", "PIX RECEBIDO SALDO ATUAL", "+15,20"))


def test_numeric_suffix_in_compact_history_is_not_document_evidence():
    page = (*BANK, "Data Histórico Documento Valor Saldo", "02/04/2025 PIX LOJA 000042 12,00 112,00",
            "03/04/2025 TARIFA -5,00 107,00")
    result = read(page)
    assert result.canonical_transactions[0].external_reference_id is None
    assert result.transactions[0].description == "PIX LOJA 000042"


def test_pending_scope_cannot_consume_another_statement():
    page = (TYPE_HEADER, TYPED[0], "Pending transactions", TYPE_HEADER, TYPED[1],
            "Account statement", TYPE_HEADER, TYPED[2])
    with pytest.raises(PdfFinancialValidationError):
        read(page)


def test_trailing_word_in_long_description_cannot_fill_empty_type():
    page = ("Date                Description                          Type        Amount",
            "2025-04-02          Payment for Banco Financeiro Credit               5.00",
            "2025-04-03          Alpha                                CREDIT      7.00")
    with pytest.raises(PdfFinancialValidationError):
        read(page)


def test_carry_label_in_amount_column_is_ambiguous():
    page = (*BANK, "Data                Histórico                            Valor       Saldo",
            "02/04/2025          SALDO TRANSPORTADO                   -5,00",
            "03/04/2025          PIX ALFA                             7,00        9,00")
    with pytest.raises(PdfFinancialValidationError):
        read(page)
