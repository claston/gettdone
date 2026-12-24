"""Financial facts are specified independently of the parser and its balances."""
from io import BytesIO

import pytest
from pypdf import PdfReader, PdfWriter

from app.application import pdf_parser
from app.application.errors import PdfFinancialValidationError, UnsupportedDocumentContentError
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf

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
