"""Financial facts are specified independently of the parser and its balances."""
from io import BytesIO

import pytest
from pypdf import PdfReader, PdfWriter

from app.application import pdf_parser
from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import PdfFinancialValidationError, UnsupportedDocumentContentError
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
from tests.fixtures.positioned_cash_statements import positioned_pdf

BANK = ("Santander", "Internet Banking Empresarial", "Agência 0199 Conta 123456")
HEADER = "Data Histórico Valor Saldo"
CASH = ("02/04/2025 PIX RECEBIDO A11 24,80 -9,12", "03/04/2025 REMESSA B22 -10,20",
        "04/04/2025 PIX RECEBIDO A33 19,32 0,00")
BOOK = [("2025-04-02", "PIX RECEBIDO A11", 24.8), ("2025-04-03", "REMESSA B22", -10.2),
        ("2025-04-04", "PIX RECEBIDO A33", 19.32)]
TYPE_HEADER = "Date Type Description Amount"
TYPED = ("2025-04-02 CREDIT Pagamento Lume 21.00", "2025-04-03 DEBIT Estorno de crédito 5.00",
         "2025-04-04 CREDIT Pagamento recebido 11.00", "2025-04-04 CREDIT Estorno de compra 12.00",
         "2025-04-05 DEBIT Devolução efetivada 9.00")
FUND = ("Fundos de Investimento", "Resumo do mês", "Quantidade de cotas Valor da cota IR IOF",
        "01/04/2025", "POSIÇÃO DISPONÍVEL", "901,23", "02/04/2025", "VALOR DA COTA", "19,87",
        "03/04/2025", "RENDIMENTO ACUMULADO", "45,30", "04/04/2025", "SALDO ATUAL", "0,00")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def native(*pages, rotation=0):
    raw = generate_native_text_pdf(pages)
    if rotation:
        writer = PdfWriter(clone_from=PdfReader(BytesIO(raw)))
        for page in writer.pages:
            page.rotate(rotation)
        output = BytesIO()
        writer.write(output)
        raw = output.getvalue()
    return raw


def read(*pages, ocr=False):
    if ocr:
        return pdf_parser._parse_ocr_text_pages(["\n".join(page) for page in pages])
    return pdf_parser.parse_pdf_transactions(native(*pages))


def facts(result):
    return [(r.date, r.description, r.amount) for r in result.transactions]


@pytest.mark.parametrize("ocr", [False, True])
@pytest.mark.parametrize("prefix", [BANK, ("Extrato de conta corrente",)])
def test_optional_positions_preserve_owners_and_postings(prefix, ocr):
    # PF16/19/20. Same printed movements, only optional positions change.
    bare = ("02/04/2025 PIX RECEBIDO A11 24,80", CASH[1], "04/04/2025 PIX RECEBIDO A33 19,32")
    for header, rows, balances in [
        ("Data Histórico Valor", bare, [None] * 3),
        (HEADER, CASH, [-9.12, None, 0]),
        (HEADER, (CASH[0], CASH[1] + " -19,32", CASH[2]), [-9.12, -19.32, 0]),
        ("Data Histórico Saldo Valor", ("02/04/2025 PIX RECEBIDO A11 -9,12 24,80", CASH[1],
                                        "04/04/2025 PIX RECEBIDO A33 0,00 19,32"), [-9.12, None, 0]),
    ]:
        result = read((*prefix, header, *rows), ocr=ocr)
        assert facts(result) == BOOK
        assert [r.running_balance for r in result.canonical_transactions] == balances


@pytest.mark.parametrize("repeat", [True, False])
def test_repeated_or_inherited_headers_keep_provenance(repeat):
    first = (*BANK, HEADER, "01/04/2025 SALDO ANTERIOR -33,92", CASH[0])
    second = (("Data   Histórico   Saldo   Valor", CASH[1], "04/04/2025 PIX RECEBIDO A33 0,00 19,32")
              if repeat else CASH[1:])
    result = read(first, second)
    assert facts(result) == BOOK
    assert [r.source_page for r in result.canonical_transactions] == [1, 2, 2]
    assert [r.running_balance for r in result.canonical_transactions] == [-9.12, None, 0]
    assert result.parse_metrics["printed_opening_balance"] == -33.92


def test_split_amounts_and_numeric_references_stay_with_their_date():
    result = read((*BANK, "Data Histórico Documento Valor (R$) Saldo (R$)",
                   "02/04/2025 SERVICO 000421", "24,80", "-9,12",
                   "03/04/2025 REMESSA 000422    -10,20", "04/04/2025 PIX 000423   19,32  0,00"))
    assert [(r.date, r.external_reference_id, r.amount, r.running_balance) for r in result.canonical_transactions] == [
        ("2025-04-02", "000421", 24.8, -9.12), ("2025-04-03", "000422", -10.2, None),
        ("2025-04-04", "000423", 19.32, 0)]


def test_position_cannot_supply_a_missing_amount_or_rewrite_an_equal_amount():
    # PF16. Identical magnitude and a conflicting control are not authority to edit the posting.
    result = read((*BANK, HEADER, "01/04/2025 BASE 7,00 7,00", "02/04/2025 OUTRO 8,00 8,00"))
    assert [r.amount for r in result.transactions] == [7, 8]
    assert result.parse_metrics["balance_consistency_failed"] == 1
    with pytest.raises(PdfFinancialValidationError):
        read((*BANK, "Data Histórico                   Valor          Saldo",
              "02/04/2025 PIX RECEBIDO                         19,00",
              "03/04/2025 REMESSA               -10,20         8,80"))


@pytest.mark.parametrize("ocr", [False, True])
@pytest.mark.parametrize("summary", [(), ("2025-04-01 Current balance 321.40",),
                                     ("2025-04-01 Opening balance: 41.10", "2025-04-05 Available balance 71.10")])
def test_direction_precedes_narrative_and_summary_is_not_income(summary, ocr):
    # PF15/17. A typed ledger has an independent header, even without a summary.
    result = read(("Account statement", *summary, TYPE_HEADER, *TYPED), ocr=ocr)
    assert facts(result) == [
        ("2025-04-02", "CREDIT Pagamento Lume", 21), ("2025-04-03", "DEBIT Estorno de crédito", -5),
        ("2025-04-04", "CREDIT Pagamento recebido", 11), ("2025-04-04", "CREDIT Estorno de compra", 12),
        ("2025-04-05", "DEBIT Devolução efetivada", -9)]


@pytest.mark.parametrize("memo", ["Sol", "Compra débito", "Estorno de crédito", "Pagamento recebido"])
def test_narrative_changes_cannot_flip_a_structured_direction(memo):
    result = read(("Date    Type    Description     Amount", f"2025-04-02 CREDIT {memo} 17.25",
                   f"2025-04-02 DEBIT {memo} 17.25", f"2025-04-02 DEBIT {memo} 17.25"))
    assert [r.amount for r in result.transactions] == [17.25, -17.25, -17.25]


@pytest.mark.parametrize("row", ["CREDIT Pedido -14.00", "DEBIT Pedido +14.00", "CREDIT Pedido 14.00 D"])
def test_structured_conflict_stops_publication_even_with_another_valid_row(row):
    with pytest.raises(PdfFinancialValidationError):
        read((TYPE_HEADER, TYPED[0], "2025-04-05 " + row))


@pytest.mark.parametrize("reverse", [False, True])
def test_credit_debit_columns_override_memo_only_when_physically_identified(reverse):
    header = ("Debit", "Credit") if reverse else ("Credit", "Debit")
    rows = [f"{'Date Description':36}{header[0]:14}{header[1]}"]
    for memo, credit in [("Pagamento", True), ("Estorno", False)]:
        gap = "" if credit != reverse else " " * 14
        rows.append(f"{'2025-04-02 ' + memo:36}{gap}27.31")
    assert [r.amount for r in read(tuple(rows)).transactions] == [27.31, -27.31]


def test_no_type_contract_does_not_promote_an_english_word_in_free_text():
    result = read(("Account statement", "Date Description Amount", "2025-04-02 CREDIT Pagamento -17.50"))
    assert facts(result) == [("2025-04-02", "CREDIT Pagamento", -17.5)]


def test_direction_columns_preserve_physical_padding_in_native_text_objects():
    cells = [(45, 732, "Date"), (127, 732, "Description"), (340, 732, "Credit"), (430, 732, "Debit"),
             (45, 710, "2025-04-02"), (127, 710, "Pagamento"), (342, 710, "21.50"),
             (45, 690, "2025-04-03"), (127, 690, "Estorno"), (428, 690, "19.90")]
    result = pdf_parser.parse_pdf_transactions(positioned_pdf([cells]))
    assert facts(result) == [("2025-04-02", "Pagamento", 21.5), ("2025-04-03", "Estorno", -19.9)]


def test_summary_and_typed_cells_can_be_separate_text_objects():
    page = ("Account statement", "2025-04-01", "Current balance", "131.25", "Date", "Type", "Description",
            "Amount", "2025-04-02", "CREDIT", "Pagamento Lume", "21.00", *TYPED[1:2])
    assert facts(read(page)) == [("2025-04-02", "CREDIT Pagamento Lume", 21),
                                  ("2025-04-03", "DEBIT Estorno de crédito", -5)]


def test_no_dated_movement_may_disappear_in_a_following_section():
    with pytest.raises(PdfFinancialValidationError):
        read((*BANK, HEADER, CASH[0], "03/04/2025 REMESSA", CASH[2]))


def test_investment_position_cannot_supply_a_balance_for_a_later_cash_grid():
    result = read((*FUND, "Extrato de conta corrente", HEADER, *CASH))
    assert facts(result) == BOOK
    assert result.canonical_transactions[0].source_line == len(FUND) + 3


def test_a_typed_posting_cannot_be_reclassified_by_an_opening_phrase_in_its_memo():
    raw = native((TYPE_HEADER, "2025-04-02 CREDIT Ajuste de saldo anterior 45.00", TYPED[1]))
    data = build_default_conversion_pipeline().run(filename="case.pdf", raw_bytes=raw, analysis_id="an_typed").analysis_data
    assert [r.amount for r in data.preview_transactions] == [45, -5]
    assert data.opening_balance is data.closing_balance is None


def test_lone_position_in_real_native_columns_does_not_supply_a_posting():
    cells = [(30, 750, "Data"), (120, 750, "Histórico"), (340, 750, "Valor"), (435, 750, "Saldo"),
             (30, 710, "02/04/2025"), (120, 710, "REMESSA"), (437, 710, "20,10"),
             (30, 680, "03/04/2025"), (120, 680, "PIX"), (340, 680, "+9,00"), (434, 680, "29,10")]
    with pytest.raises(PdfFinancialValidationError):
        pdf_parser.parse_pdf_transactions(positioned_pdf([cells]))


def test_fund_table_has_its_own_value_header_and_may_not_reopen_the_bank_grid():
    page = ("Banco do Brasil", "Extrato de fundos de investimento",
            "Data Histórico Valor IR IOF Quantidade cotas Valor cota Saldo cotas",
            "01/04/2025 POSIÇÃO DISPONÍVEL 412,39", "02/04/2025 RENDIMENTO ACUMULADO 9,87")
    with pytest.raises(UnsupportedDocumentContentError, match="investimentos"):
        read(page)


def test_reversing_whole_dates_preserves_the_period_closing_with_sparse_positions():
    for prefix in (BANK, ("Extrato de conta corrente",)):
        raw = native((*prefix, HEADER, *reversed(CASH)))
        data = build_default_conversion_pipeline().run(filename="case.pdf", raw_bytes=raw, analysis_id="an_rev").analysis_data
        assert data.closing_balance == 0
        assert [r.amount for r in data.preview_transactions] == [19.32, -10.2, 24.8]
        assert data.pdf_processing_metrics["balance_consistency_failed"] == 0


def test_coincidence_does_not_authorize_a_delta_in_a_uniform_generic_table():
    page = ("Extrato de conta corrente", HEADER, "02/04/2025 BASE 7,00 7,00", "03/04/2025 OUTRO 8,00 8,00")
    assert [r.amount for r in read(page).transactions] == [7, 8]


def test_currency_prefix_cannot_hide_an_explicit_sign():
    assert facts(read((*BANK, HEADER, "02/04/2025 SAQUE R$ +7,70 5,34"))) == [("2025-04-02", "SAQUE", 7.7)]


def test_uncertain_short_reference_may_not_supply_thousands_or_an_invented_document():
    with pytest.raises(PdfFinancialValidationError):
        read((*BANK, "Data Histórico Documento Valor Saldo", "02/04/2025 PIX 021 456,00 0,00"))


def test_signed_movements_before_a_later_header_are_still_covered():
    result = read(("Extrato de conta corrente", "02/04/2025 ENVIO 17,40 D", "03/04/2025 ABONO 4,11 C"),
                  ("DATA DESCRIÇÃO DOCUMENTO VALOR SALDO", "04/04/2025 SERVIÇO 8,34 D"))
    assert [r.amount for r in result.transactions] == [-17.4, 4.11, -8.34]
    assert [r.source_page for r in result.canonical_transactions] == [1, 1, 2]


@pytest.mark.parametrize("token", ["-14.00 C", "+14.00 D", "R$ -14.00 C"])
def test_conflicting_signs_in_one_monetary_field_are_not_resolved_by_the_suffix(token):
    with pytest.raises(PdfFinancialValidationError):
        read((TYPE_HEADER, TYPED[0], "2025-04-04 CREDIT PEDIDO " + token))


def test_an_unscoped_cash_row_inside_positions_must_not_vanish_from_a_mixed_file():
    with pytest.raises(PdfFinancialValidationError):
        read((*BANK, HEADER, *CASH, *FUND, "05/04/2025 TED EFETIVADA +15,20"))


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
@pytest.mark.parametrize("available", ["0,00", "834,51"])
def test_fund_positions_never_create_a_checking_account(rotation, available):
    # PF18. The rotated document and every observation belong to the same fund section.
    page = ("Banco do Brasil", *[available if s == "901,23" else s for s in FUND])
    with pytest.raises(UnsupportedDocumentContentError, match="investimentos"):
        pdf_parser.parse_pdf_transactions(native(page, rotation=rotation))


@pytest.mark.parametrize("ocr", [True, False])
def test_separate_investment_sections_do_not_remove_cash_or_add_balances(ocr):
    rows = ("Extrato de conta corrente", HEADER, "02/04/2025 APLICAÇÃO EFETIVADA -50,00 30,00",
            "03/04/2025 RESGATE EFETIVADO +15,00 45,00", "04/04/2025 PIX FUNDO DE INVESTIMENTO +9,00 54,00")
    for appendix in [(), FUND, FUND * 2]:
        result = read((*rows, *appendix), ocr=ocr)
        assert facts(result) == [("2025-04-02", "APLICAÇÃO EFETIVADA", -50),
                                  ("2025-04-03", "RESGATE EFETIVADO", 15),
                                  ("2025-04-04", "PIX FUNDO DE INVESTIMENTO", 9)]
        assert [r.running_balance for r in result.canonical_transactions] == [30, 45, 54]
