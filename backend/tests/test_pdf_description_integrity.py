"""REL-02.6.1. Only synthetic text and synthetic native PDFs."""
import pytest

from app.application.normalization.text import normalize_description_text
from app.application.parsers.pdf.layout_specific.contract import LayoutSpecificParseContext
from app.application.pdf_parser import _parse_ocr_text_pages, _parse_pdf_transactions_from_page_texts, parse_pdf_transactions
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
from tests.test_passive_conversion import DESCRIPTIONS, FITIDS, FIXTURES, MOVEMENTS, SOURCE_DESCRIPTIONS, cents
from tests.test_review_balances import review

HEADER = ["Extrato de conta corrente", "Agência 0001 Conta 00001234-5",
          "Data", "Histórico", "Valor (R$)", "Saldo (R$)"]
NOTICE = ["SIMULAÇÃO / SEM VALOR BANCÁRIO", "Documento sintético para teste de conversão. Todos os dados são fictícios."]
DETAILS = ["SIMULAÇÃO / SEM VALOR BANCÁRIO", "Página Editora Ltda", "Ref. 1 / 1", "ID E00000000202611271200ABC12345678"]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def test_benchmark_source_is_intact_and_only_the_posting_is_imported():
    result = parse_pdf_transactions((FIXTURES / "Extrato-B.pdf").read_bytes())
    assert "Documento sintético" in result.source_page_texts[0]
    assert result.parse_metrics["selected_parser"] == "grouped"
    rows = result.canonical_transactions
    assert [(r.source_page, r.source_line, r.source_sequence) for r in rows] == [
        (1, 18, 1), (1, 21, 2), (1, 24, 3), (1, 27, 4), (1, 30, 5), (1, 33, 6)]
    assert all(r.source_regions for r in rows)
    assert [r.description for r in rows] == [
        "PIX RECEBIDO ALFA", "PAGAMENTO ENERGIA", "TARIFA BANCÁRIA", "TARIFA BANCÁRIA",
        "CRÉDITO SERVIÇOS BETA", "PIX ENVIADO GAMA"]


@pytest.mark.parametrize("ocr", [False, True], ids=["native", "ocr-text"])
@pytest.mark.parametrize("footer", [
    [], [*NOTICE, "1 / 1"], NOTICE, ["Página 1 de 1"], ["Folha 1/1"],
    [NOTICE[0], "Documento sintético. Dados fictícios.", "1 / 1"],
    [NOTICE[0] + "     1 / 1", NOTICE[1]],
])
def test_legitimate_detail_before_terminal_structure(footer, ocr):
    page = [*HEADER, "03/11/2026", "PIX RECEBIDO ALFA", "350,50",
            "27/11/2026", "PIX ENVIADO GAMA", "-75,40", *DETAILS, *footer]
    result = (_parse_ocr_text_pages(["\n".join(page)], context=LayoutSpecificParseContext()) if ocr
              else parse_pdf_transactions(generate_native_text_pdf((page,))))
    assert [(r.date, cents(r.amount), r.description) for r in result.canonical_transactions] == [
        ("2026-11-03", 35050, "PIX RECEBIDO ALFA"),
        ("2026-11-27", -7540, "PIX ENVIADO GAMA " + " ".join(DETAILS))]


@pytest.mark.parametrize("columns", [HEADER[-4:], [" ".join(HEADER[-4:])]])
@pytest.mark.parametrize("footer", [[], ["Página 1 de 2"]])
def test_repeated_columns_and_page_end_retain_previous_details(columns, footer):
    pages = [
        [*HEADER, "03/11/2026", "PIX RECEBIDO ALFA", "350,50", "Documento 00901", *columns,
         "04/11/2026", "PAGAMENTO", "-120,30", "ENERGIA", "Ref. 0234", *footer],
        [*HEADER, "27/11/2026", "PIX ENVIADO", "GAMA", "-75,40", "1 / 1", "Página 2 de 2"],
    ]
    rows = parse_pdf_transactions(generate_native_text_pdf(pages)).canonical_transactions
    assert [(r.source_page, r.source_line, cents(r.amount), r.description) for r in rows] == [
        (1, 9, 35050, "PIX RECEBIDO ALFA Documento 00901"),
        (1, 13 + len(columns), -12030, "PAGAMENTO ENERGIA Ref. 0234"),
        (2, 10, -7540, "PIX ENVIADO GAMA 1 / 1")]


def test_asaas_pending_amount_keeps_description_across_pages():
    pages = [
        ["ASAAS", "CNPJ Agência Conta", "Período 01 de Junho de 2026 a 30 de Junho de 2026",
         "Extrato gerado em 15/09/2026 às 13:10:59", "Saldo inicial do período", "R$ 3.832,51",
         "Saldo final do período", "R$ 3.828,51", "Data", "Movimentações", "Valor",
         "16/06/2026", "Taxa para Pix", "R$ -2,00", "17/06/2026", "R$ -2,00", "Taxa para Pix", "Página 1 de 2"],
        ["Data", "Movimentações", "Valor", "ID TX-891", *NOTICE, "2 / 2"],
    ]
    result = _parse_pdf_transactions_from_page_texts(["\n".join(page) for page in pages])
    assert result.parse_metrics["selected_parser"] == "layout_specific_asaas"
    assert [(r.date, cents(r.amount), r.description) for r in result.transactions] == [
        ("2026-06-16", -200, "Taxa para Pix"), ("2026-06-17", -200, "Taxa para Pix ID TX-891")]


def test_bling_counter_does_not_prefix_the_next_payee():
    title = "Bling - Relatório de Caixa e Bancos"
    pages = [
        [title, "Bling Conta - Todas categorias - Período de 01/01/2026 até 31/01/2026.",
         "Data", "Cliente/Fornecedor", "Histórico", "Categoria", "Entrada", "Saída",
         "29/01/2026", "Venda", "260,00", "Página 1 de 2"],
        [title, "Pagamento de conta. - Transferência Pix", "03/01/2026", "Página Editora Ltda", "500,00", "Totais"],
    ]
    result = _parse_pdf_transactions_from_page_texts(["\n".join(page) for page in pages])
    assert result.parse_metrics["selected_parser"] == "layout_specific_bling"
    assert [(r.source_page, cents(r.amount), r.description) for r in result.canonical_transactions] == [
        (1, 26000, "Venda"), (2, -50000, "Pagamento de conta. - Transferência Pix Página Editora Ltda")]


@pytest.mark.parametrize("pages, expected", [
    ([
        ["ASAAS", "CNPJ Agência Conta", "Período 01 de Junho de 2026 a 30 de Junho de 2026",
         "Extrato gerado em 15/09/2026 às 13:10:59", "Saldo inicial do período", "R$ 3.832,51",
         "Saldo final do período", "R$ 3.828,51", "Data", "Movimentações", "Valor",
         "16/06/2026", "Taxa para Pix", "R$ -2,00", "17/06/2026", "R$ -2,00", "Folha 1/1"],
    ], [("Taxa para Pix", -200), ("Folha 1/1", -200)]),
    ([
        ["Bling - Relatório de Caixa e Bancos", "Bling Conta - Todas categorias - Período de 01/01/2026 até 31/01/2026.",
         "Data", "Cliente/Fornecedor", "Histórico", "Categoria", "Entrada", "Saída",
         "29/01/2026", "Venda", "260,00", "Folha 1/2"],
        ["Bling - Relatório de Caixa e Bancos", "03/01/2026", "500,00", "Totais"],
    ], [("Venda", 26000), ("Folha 1/2", 50000)]),
])
def test_possible_counter_as_sole_detail_cannot_erase_a_posting(pages, expected):
    result = _parse_pdf_transactions_from_page_texts(["\n".join(page) for page in pages])
    rows = result.canonical_transactions
    assert [(r.description, cents(r.amount)) for r in rows] == expected
    assert "manual_review_recommended" in rows[-1].warnings
    assert "manual_review_recommended" not in rows[0].warnings


@pytest.mark.real_http
@pytest.mark.parametrize("pro", [False, True], ids=["free", "pro"])
def test_b_review_restore_and_exports(tmp_path, pro):
    with review(tmp_path, (FIXTURES / "Extrato-B.pdf").read_bytes(), pro) as (initial, save, export, reopen):
        last = initial["preview_transactions"][-1]
        edit = {"row_id": last["transaction_id"], "date": "2026-11-27", "debit": 75.40}
        for action, description in [(None, "PIX ENVIADO GAMA"), ("edit", "PIX GAMA REF 001"), ("restore", "PIX ENVIADO GAMA")]:
            if action:
                save([{**edit, "description": description, **({"action": action} if action == "restore" else {})}])
            state = reopen()
            expected = [*DESCRIPTIONS[:-1], description]
            for rows in (state["preview_transactions"], state["report_transactions"], state["structured_result"]["transactions"]):
                assert [r["description"] for r in rows] == expected
                assert [cents(r["amount"]) for r in rows] == [v for _, v in MOVEMENTS]
            ofx = export("ofx")
            assert ofx["MEMO"] == ofx["NAME"] == [*SOURCE_DESCRIPTIONS[:-1], description]
            assert list(map(normalize_description_text, ofx["MEMO"])) == expected
            assert ofx["FITID"][:5] == FITIDS[:5]
            if action != "edit":
                assert ofx["FITID"] == FITIDS
            assert [r["description"] for r in export("csv")] == expected
            assert [r[1] for r in export("xlsx")["Conversao"][1:]] == expected
            assert [r[1] for r in export("report")] == expected
