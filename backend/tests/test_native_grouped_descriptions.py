from app.application.pdf_parser import parse_pdf_transactions
from tests.fixtures.positioned_cash_statements import positioned_pdf


def nubank_wrapped_pdf():
    return positioned_pdf([
        [
            (55, 780, "Nubank - Extrato da conta"),
            (55, 765, "01 de janeiro de 2026 a 31 de janeiro de 2026"),
            (55, 745, "Saldo inicial 10,00"),
            (55, 730, "Saldo final do período 19,00"),
            (55, 710, "Movimentações"),
            (55, 690, "02 JAN 2026"), (120, 690, "Total de entradas"), (525, 690, "+ 40,00"),
            (120, 670, "Transferência recebida pelo Pix"),
            (270, 670, "EMPRESA FICTÍCIA - 12.345.678/0001-"), (535, 670, "20,00"),
            (270, 654, "90 - Banco fictício"),
            (270, 638, "Agência: 0001 Conta: 0000-1"),
            (120, 615, "Transferência recebida pelo Pix"),
            (270, 615, "OUTRA EMPRESA"), (535, 615, "20,00"),
            (270, 599, "Referência mensal"),
            (120, 577, "Total de saídas"), (525, 577, "- 31,00"),
            (120, 557, "Compra no débito"), (270, 557, "Loja exemplo"), (535, 557, "31,00"),
            (120, 535, "Saldo do dia"), (535, 535, "19,00"),
            (55, 500, "Tem alguma dúvida? Procure o atendimento fictício."),
        ],
        [
            (55, 780, "Nubank - Extrato da conta"),
            (55, 765, "Valores em R$"),
            (55, 745, "03 JAN 2026"), (120, 745, "Total de entradas"), (525, 745, "+ 5,00"),
            (120, 725, "Transferência recebida pelo Pix"),
            (270, 725, "Cliente exemplo"), (535, 725, "5,00"),
            (270, 709, "Pedido de janeiro"),
            (120, 685, "Saldo do dia"), (535, 685, "24,00"),
        ],
    ])


def test_native_layout_keeps_wrapped_descriptions_with_their_positioned_movements(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    result = parse_pdf_transactions(nubank_wrapped_pdf())
    assert result.parse_metrics["selected_parser"] == "grouped"
    assert result.parse_metrics["textract_attempted"] == 0
    assert [(row.date, row.amount, row.description) for row in result.transactions] == [
        (
            "2026-01-02", 20,
            "Transferência recebida pelo Pix EMPRESA FICTÍCIA - 12.345.678/0001-90 - Banco fictício Agência: 0001 Conta: 0000-1",
        ),
        ("2026-01-02", 20, "Transferência recebida pelo Pix OUTRA EMPRESA Referência mensal"),
        ("2026-01-02", -31, "Compra no débito Loja exemplo"),
        ("2026-01-03", 5, "Transferência recebida pelo Pix Cliente exemplo Pedido de janeiro"),
    ]
    assert [row.source_page for row in result.canonical_transactions] == [1, 1, 1, 2]
    for row, expected_lines in zip(result.canonical_transactions, (3, 2, 0, 2), strict=True):
        assert len(row.source_line_refs) == expected_lines
        assert all(page == row.source_page for page, _ in row.source_line_refs)
        assert len(row.source_regions) == max(expected_lines, 1)
