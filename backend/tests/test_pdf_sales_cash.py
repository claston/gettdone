"""A sale, its fee and its net quote are not postings to a bank account."""
import pytest

from app.application import pdf_parser
from app.application.errors import PdfFinancialValidationError
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
from tests.fixtures.recovery_acceptance import grid_pdf
from tests.test_final_recovery_sales import sales_report
from tests.test_oct20_followup_ocr import ocr

HEADER = "Venda Liquidação Produto Bruto Taxas Líquido"
ROW = "08:09 Venda 100,00 5,00 + 95,00"
SALE = f"{HEADER}\n04 Fev, 2026\n{ROW}"
CASH = "Data Histórico Valor Saldo"
DEPOSIT = "04/02/2026 Depósito de vendas liquidadas +95,00 195,00"
BANK = f"{CASH}\n{DEPOSIT}"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def sale_cells():
    columns = (.03, .16, .31, .48, .65, .84)
    return [
        ("Relatório de movimentações", .03, .04), ("Agência: 0001 Conta: 12345-6", .03, .08),
        *((word, x, .30) for word, x in zip(HEADER.split(), columns, strict=True)),
        ("04 Fev, 2026", .03, .35),
        *((word, x, .39) for word, x in zip(ROW.split(" ", 4), columns[1:], strict=True)),
    ]


def parse(text):
    return pdf_parser._parse_pdf_transactions_from_page_texts(text.split("\f"))


def postings(result):
    return [(t.date, t.description, t.amount, t.running_balance) for t in result.canonical_transactions]


def outcome(reader, *args):
    try:
        result = reader(*args)
    except PdfFinancialValidationError as error:
        assert "movimentações" in str(error) and "extrato" in str(error)
        return "rejected"
    return postings(result)


@pytest.mark.parametrize("text", [
    "Relatório de vendas\n" + SALE,
    "Data da venda Produto Valor bruto\n04/02/2026 Cartão 100,00",
    SALE,
    SALE.replace("Taxas ", "").replace(" 5,00 ", " "),
    SALE.replace("5,00 ", "9,00 "),
    "Venda Liquidação Produto Líquido\n04 Fev, 2026\n08:09 Cartão + 95,00",
    "Loja Lunar Relatório de movimentações\nAgência: 0001 Conta: 12345-6\n" + SALE,
    "Recebíveis\nData Produto Valor bruto Taxa Valor líquido\n04/02/2026 Visa 100,00 5,00 95,00",
    "Data da venda Previsão de liquidação Produto Valor líquido\n04/02/2026 Pix 95,00",
    SALE + "\n" + ROW,
], ids=[f"A{i:02}" for i in range(1, 11)])
def test_commercial_grid_has_no_bank_output(text):
    assert outcome(parse, text) == "rejected"


def test_A11_recognized_sales_still_have_their_own_report():
    result = parse(sales_report())
    assert result.financial_document["document_type"] == "acquirer_sales_report"
    assert [e["cash_effect"] for e in result.financial_document["events"]] == [None, None]
    assert all(t.type == "non_cash" for t in result.transactions)


@pytest.mark.parametrize("description,amount", [
    ("Crédito bancário", 95),
    ("Depósito de vendas liquidadas", 95),
    ("Transferência recebida de adquirente", 95),
    ("Pix venda de peças", 95),
    ("Depósito venda valor bruto taxa e líquido", 95),
    ("Tarifa de liquidação", -5),
    ("Estorno de venda lançado", -5),
], ids=[f"B{i:02}" for i in range(1, 8)])
def test_posting_is_not_a_heading(description, amount):
    balance = 100 + amount
    line = f"04/02/2026 {description} {amount:+d},00 {balance},00"
    assert postings(parse(f"{CASH}\n{line}")) == [("2026-02-04", description, amount, balance)]


def test_B08_three_bank_amounts_are_not_a_sale():
    text = "Data Descrição Crédito Débito Saldo\n04/02/2026 Venda de produtos +95,00 0,00 195,00"
    assert postings(parse(text)) == [("2026-02-04", "Venda de produtos", 95, 195)]


def test_B09_M08_repeated_postings_are_not_duplicates_to_remove():
    row = "04/02/2026 Depósito de vendas +95,00"
    before = parse(f"Data Histórico Valor\n{row}")
    assert postings(before) == [("2026-02-04", "Depósito de vendas", 95, None)]
    assert postings(parse(f"Data Histórico Valor\n{row}\n{row}")) == postings(before) * 2


@pytest.mark.parametrize("mixed", [
    SALE + "\f" + BANK,
    SALE + "\n" + BANK,
    BANK + "\n" + SALE,
    "Resumo de vendas\n" + SALE + "\n" + BANK,
    BANK + "\f" + SALE,
], ids=[f"C{i:02}" for i in range(1, 6)])
def test_M06_M09_separate_sale_never_doubles_the_deposit(mixed):
    result = parse(mixed)
    assert postings(result) == postings(parse(BANK)) == [("2026-02-04", "Depósito de vendas liquidadas", 95, 195)]
    assert result.canonical_transactions[0].source_page == mixed.split(DEPOSIT)[0].count("\f") + 1
    assert result.parse_metrics["non_cash_entries_excluded"] == 1
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


@pytest.mark.parametrize("text", [SALE + "\n" + DEPOSIT, BANK + "\n" + SALE + "\n" + DEPOSIT],
                         ids=["C06", "C07"])
def test_indistinct_scopes_fail_without_partial_cash(text):
    assert outcome(parse, text) == "rejected"


def test_D01_D02_M10_native_and_ocr_cells():
    cells = sale_cells()
    native = outcome(pdf_parser.parse_pdf_transactions, grid_pdf([cells]))
    scanned = outcome(pdf_parser._parse_scanned_pdf_with_textract_text_pages, ocr([cells]))
    assert native == scanned == "rejected"


@pytest.mark.parametrize("changed", [
    SALE.replace(HEADER, HEADER.replace(" ", "\n")),
    SALE.replace(" ", "    "),
    "Venda Produto Líquido Taxas Bruto\n04/02/2026 Cartão 95,00 5,00 100,00",
    "Data da venda Liquidação Produto Valor bruto Taxa Valor líquido\n04/02/2026 Cartão 100,00 5,00 95,00",
    "Orbe\n" + SALE,
    "Extrato bancário\n" + SALE,
], ids=[f"D{i:02}" for i in range(3, 9)])
def test_M01_M04_M07_equivalent_commercial_layouts(changed):
    assert outcome(parse, SALE) == outcome(parse, changed) == "rejected"


def test_M02_M03_changing_or_dropping_fees_creates_no_posting():
    original = outcome(parse, SALE)
    for fee in (0, 1, 7, 19, 42):
        changed = SALE.replace(" 5,00 ", f" {fee},00 ").replace("95,00", f"{100-fee},00")
        assert outcome(parse, changed) == original == "rejected"
    assert outcome(parse, SALE.replace("Taxas ", "").replace(" 5,00 ", " ")) == original == "rejected"


def test_M05_M07_deposit_wording_and_spacing():
    raw = BANK.replace(" de vendas liquidadas", "")
    before = postings(parse(raw))
    after = postings(parse(BANK))
    assert before == [("2026-02-04", "Depósito", 95, 195)]
    assert after == [("2026-02-04", "Depósito de vendas liquidadas", 95, 195)]
    assert postings(parse(BANK.replace(" ", "   "))) == after


def native_pdf(text):
    return generate_native_text_pdf(tuple(tuple(page.splitlines()) for page in text.split("\f")))


def test_later_statement_block_keeps_sales_notice_and_continuity_warning():
    from app.application.default_conversion_pipeline import build_default_conversion_pipeline
    from app.application.pdf_review_guidance import build_pdf_review_guidance

    header = "Extrato de Conta Corrente\nAgência: 0001 Conta: 12345-6\nMoeda: BRL\n"
    january = header + "Período: 01/01/2026 a 31/01/2026\n" + BANK.replace("02/2026", "01/2026")
    february = header + "Período: 01/02/2026 a 28/02/2026\n" + BANK + "\n" + SALE
    data = build_default_conversion_pipeline().run(
        filename="synthetic.pdf", raw_bytes=native_pdf(january + "\f" + february), analysis_id="an_periods",
    ).analysis_data
    assert [(r.date, r.source_page, r.amount) for r in data.report_transactions] == [
        ("2026-01-04", 1, 95), ("2026-02-04", 2, 95)]
    message = build_pdf_review_guidance(data)["message"]
    assert "vendas" in message and "continuidade" in message


@pytest.mark.parametrize("heading", [
    "Data da venda Produto Taxa Valor da venda",
    "Data de recebimento Bandeira Bruto Tarifa Líquido",
    "Previsão de liquidação Produto Valor previsto",
    "Data da venda Taxa Valor líquido\f",
    "Venda Liquidação Produto Valor bruto (R$) Taxa (%) Valor líquido (R$)",
    "Data da venda Valor líquido",
    "Operação Venda Liquidação Produto Bruto Taxas Líquido",
    "Data da venda\nForma de pagamento\nValor líquido",
    "Venda\nData liquidação\nCartão\nValor Bruto\nValor Líquido",
    "Data Produto Valor da venda",
    "Venda Liquidação Produto Taxas",
    "Data Valor da venda",
])
def test_unproven_settlement_columns(heading):
    assert outcome(parse, heading + "\n04/02/2026 Cartão 100,00 5,00 95,00") == "rejected"


def test_split_posting_history_is_not_a_sales_table():
    history = "Venda valor bruto taxa e líquido"
    assert postings(parse(f"{CASH}\n04 Fev, 2026\n{history}\n95,00 195,00")) == [
        ("2026-02-04", history, 95, 195)]


def test_sales_between_distinct_cash_grids_preserve_both_origins():
    result = parse(BANK + "\n" + SALE + "\n" + BANK.replace("195,00", "290,00"))
    assert [(t.source_line, t.amount, t.running_balance) for t in result.canonical_transactions] == [
        (2, 95, 195), (7, 95, 290)]


def test_conflicting_roles_or_continuation_cannot_hide_a_posting():
    mixed = BANK + "\n" + SALE
    assert outcome(parse, mixed.replace(HEADER, HEADER + " Saldo")) == "rejected"
    assert outcome(parse, mixed + "\f" + DEPOSIT) == "rejected"


def test_ocr_sale_cells_followed_by_a_separate_bank_table():
    cells = sale_cells() + [(CASH, .03, .55), (DEPOSIT, .03, .60)]
    result = pdf_parser._parse_scanned_pdf_with_textract_text_pages(ocr([cells]))
    assert postings(result) == postings(parse(BANK))
    assert result.canonical_transactions[0].source_line == len(cells)
    assert result.parse_metrics["sales_rows_excluded_count"] == 1


def test_sales_in_a_bank_column_name_do_not_prove_a_commercial_grid():
    assert postings(parse(BANK.replace("Histórico", "Histórico de vendas"))) == postings(parse(BANK))


@pytest.mark.parametrize("operation,amount", [("Transferência", -95), ("Saque", -95), ("Depósito de vendas", 95),
                                              ("Estorno de venda", -95), ("Venda", None)])
def test_referenced_operations_need_a_posting_type(operation, amount):
    text = f"""PagBank Extrato de transações Período 01/02/2026 a 28/02/2026
Data da transação Data de liberação Código da transação Tipo da transação
Nome Status NSU Parcelas Bandeira Valor bruto (R$) Taxa (R$) Valor líquido (R$)
04/02/2026 08:09 - ABCDEF12-3456-7890-ABCD-123456789012 {operation}
LOJA Aprovada - - - 100,00 5,00 95,00"""
    if amount is None:
        assert outcome(parse, text) == "rejected"
    else:
        assert postings(parse(text)) == [("2026-02-04", operation + " LOJA", amount, None)]
        assert outcome(parse, text + "\n" + SALE) == "rejected"


@pytest.mark.parametrize("title", ["Liquidação D+1", "Liquidação D + 30", "Taxas (2%)", "Taxas (2,5%)"])
def test_sales_columns_with_numeric_qualifiers_cannot_create_cash(title):
    heading = HEADER.replace(title.split()[0], title)
    assert outcome(parse, SALE.replace(HEADER, heading)) == "rejected"
