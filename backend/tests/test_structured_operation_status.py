"""Synthetic occurrences. Expected facts are independent of the production reader."""
import csv
from datetime import datetime
from io import StringIO
from itertools import permutations

import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import InvalidFileContentError
from app.application.parsers.bank_statement import parse_bank_statement_rows
from app.application.parsers.sheet import parse_operational_sheet_rows
from tests.test_xlsx_parser import _build_xlsx_bytes

HEADER = ["Data", "Histórico", "Valor", "Documento", "Situação"]
CREDIT = ["01/03/2026", "PIX RECEBIDO", "100,00", "001", "Efetivado"]
VOID = ["02/03/2026", "TRANSFERENCIA", "200,00", "002", "Cancelada"]
FEE = ["03/03/2026", "TARIFA DE CANCELAMENTO", "-5,00", "003", "Concluída"]
MIXED = [HEADER, CREDIT, VOID, FEE]
FORMATS = pytest.mark.parametrize("ext", ["csv", "xlsx"])


def encode(rows, ext, *, delimiter=";", encoding="utf-8"):
    if ext == "xlsx":
        return _build_xlsx_bytes(rows)
    stream = StringIO()
    csv.writer(stream, delimiter=delimiter).writerows(rows)
    return stream.getvalue().encode(encoding)


def convert(rows, ext):
    return build_default_conversion_pipeline().run(
        filename="extrato." + ext, raw_bytes=encode(rows, ext), analysis_id="an_synthetic"
    ).analysis_data


def facts(data):
    return [(r.date, r.description, r.amount, r.document_number) for r in data.report_transactions]


@FORMATS
@pytest.mark.parametrize("header,state", [
    ("Status", "Cancelada"), ("Situação da operação", "Não realizada"),
    ("STATUS DA\nTRANSAÇÃO:", "Simulada"), ("Estado da movimentação", "Recusado"),
    ("Situação do pagamento", "Pendente de pagamento"), ("Status de liquidação", "Agendada"),
    ("Status (financeiro)", "Processando"), ("Situação (operação)", "Não efetivada"),
    ("Status_da_transação", "Pendente de liquidação"), ("Situação financeira", "Em processamento"),
])
def test_pf01_excluding_one_row_preserves_adjacent_facts(ext, header, state):
    control = convert([HEADER, CREDIT, FEE], ext)
    mixed = convert([[*HEADER[:-1], header], CREDIT, [*VOID[:-1], state], FEE], ext)
    assert facts(mixed) == facts(control) == [
        ("2026-03-01", "PIX RECEBIDO", 100, "001"), ("2026-03-03", "TARIFA DE CANCELAMENTO", -5, "003"),
    ]
    first = 3 if "\n" in header and ext == "csv" else 2
    assert [r.source_line for r in mixed.preview_transactions] == [first, first + 2]
    assert (mixed.total_inflows, mixed.total_outflows, mixed.net_total) == (100, -5, 95)
    assert mixed.opening_balance is mixed.closing_balance is None


@FORMATS
def test_pf02_pf08_real_reversals_and_identical_pairs_survive(ext):
    debit = ["2026-07-03", "COMPRA", -8.62, "007", "Compensada"]
    credit = ["04-07-2026", "ESTORNO DA COMPRA", 8.62, "009", "Liquidada"]
    pair = convert([HEADER, debit, credit], ext)
    repeated = convert([HEADER, debit, credit, VOID, debit, credit], ext)
    assert facts(repeated) == facts(pair) * 2 == [
        ("2026-07-03", "COMPRA", -8.62, "007"), ("2026-07-04", "ESTORNO DA COMPRA", 8.62, "009")
    ] * 2
    assert len({r.transaction_id for r in repeated.report_transactions}) == 4
    assert (repeated.total_inflows, repeated.total_outflows, repeated.net_total) == (17.24, -17.24, 0)


@FORMATS
@pytest.mark.parametrize("memo", ["TARIFA DE CANCELAMENTO", "PIX STATUS SERVICOS", "SIMULADA INDUSTRIA"])
def test_pf03_pf13_history_is_not_a_status(ext, memo):
    row = [FEE[0], memo, *FEE[2:]]
    for table in ([HEADER, row], [HEADER[:-1], row[:-1]]):
        assert facts(convert(table, ext)) == [("2026-03-03", memo, -5, "003")]


@pytest.mark.parametrize("order", [(4, 1, 2, 0, 3), (3, 0, 4, 2, 1), (2, 1, 3, 4, 0)])
def test_pf04_pf07_pf09_permutations_preserve_row_ownership(order):
    expected = facts(convert([HEADER, CREDIT, FEE], "csv"))
    for rows in permutations(MIXED[1:]):
        table = [[row[i] for i in order] for row in (HEADER, *rows)]
        for ext in ("csv", "xlsx"):
            data = convert(table, ext)
            assert sorted(facts(data)) == expected
            assert [(r.source_line, r.document_number) for r in data.report_transactions] == [
                (i, row[3]) for i, row in enumerate(rows, 2) if row != VOID
            ]


@FORMATS
@pytest.mark.parametrize("label", ["Status de conciliação", "Status (cadastro)", "Situação fiscal", "Status de entrega",
                                  "Status de processamento", "Status comercial", "Observação"])
def test_pf05_pf06_unrelated_columns_do_not_decide_effect(ext, label):
    table = [HEADER + [label], CREDIT + ["Pendente"], VOID + ["Concluído"], FEE + ["Cancelada"]]
    assert facts(convert(table, ext)) == facts(convert(MIXED, ext)) == facts(convert([HEADER, CREDIT, FEE], ext))
    without = [r[:-1] for r in [HEADER, CREDIT, FEE]]
    assert facts(convert([without[0] + [label], *[r + ["Pendente"] for r in without[1:]]], ext)) == facts(convert(without, ext))


@FORMATS
def test_pf10_only_cancelled_does_not_create_cash(ext):
    rows = [["Data", "Descrição", "Valor", "Situação"], ["04/02/2026", "PIX ALFA", "73,19", "Cancelada"]]
    with pytest.raises(InvalidFileContentError, match="efetivada"):
        convert(rows, ext)


@FORMATS
@pytest.mark.parametrize("other", ["Situação", "Status", "Situação da transação"])
def test_pf11_agreement_and_conflict_including_same_header(ext, other):
    header = HEADER + [other]
    assert facts(convert([header, CREDIT + ["Liquidada"], VOID + ["Recusada"]], ext)) == facts(convert([HEADER, CREDIT], ext))
    for row in (CREDIT + ["Cancelada"], VOID + ["Efetivada"]):
        with pytest.raises(InvalidFileContentError, match="situação"):
            convert([header, FEE + ["Compensada"], row], ext)


@FORMATS
@pytest.mark.parametrize("state", ["Estornada", "Parcialmente estornada", "Parcialmente liquidada",
                                   "Em disputa", "Efetivada / cancelada", "Aprovada", None, ""])
def test_pf14_uncertainty_after_valid_row_prevents_partial_export(ext, state):
    with pytest.raises(InvalidFileContentError, match="situação"):
        convert([HEADER, CREDIT, [*VOID[:-1], state]], ext)


@FORMATS
def test_repeated_header_and_blank_line_keep_physical_positions(ext):
    data = convert([HEADER, CREDIT, [], HEADER, VOID, FEE], ext)
    assert [(t.source_line, t.amount) for t in data.report_transactions] == [(2, 100), (6, -5)]


@pytest.mark.parametrize("separator,encoding", [(",", "utf-8-sig"), (";", "latin-1"), ("\t", "utf-8")])
def test_csv_dialects_and_quoted_multiline_history(separator, encoding):
    raw = encode([HEADER, [CREDIT[0], "PIX\nRECEBIDO", *CREDIT[2:]], VOID, FEE], "csv", delimiter=separator, encoding=encoding)
    data = build_default_conversion_pipeline().run(filename="extrato.csv", raw_bytes=raw, analysis_id="an_csv").analysis_data
    assert [(r.source_line, r.amount) for r in data.report_transactions] == [(2, 100), (5, -5)]


def test_xlsx_offset_header_and_typed_cells():
    data = convert([["Extrato"], [], HEADER, [datetime(2026, 3, 1), "PIX", 100, "001", "Efetivado"], VOID, FEE], "xlsx")
    assert [(r.source_line, r.date, r.amount) for r in data.report_transactions] == [(4, "2026-03-01", 100), (6, "2026-03-03", -5)]


@FORMATS
def test_bank_and_split_column_operational_readers(ext):
    bank = parse_bank_statement_rows("bank." + ext, encode(MIXED, ext))
    assert [r.amount for r in bank] == [100, -5]
    split = [["Data", "Descrição", "Débito", "Crédito", "Situação da operação"],
             [CREDIT[0], "PIX", None, 100, "Liquidado"], [VOID[0], "PIX", 30, None, "Cancelado"]]
    sheet = parse_operational_sheet_rows("sheet." + ext, encode(split, ext))
    assert [r.amount for r in sheet.rows] == [100]


@FORMATS
@pytest.mark.parametrize("label", ["Status da operação (banco)", "Status do PIX", "Status (liquidação financeira)",
                                   "Status da operação (PIX)", "Status da transação (origem)", "Situação do pagamento (via TED)",
                                   "Situação da transação (financeira)", "Status do lançamento (atual)"])
def test_qualified_headers_do_not_hide_cancelled_operations(ext, label):
    table = [[*HEADER[:-1], label], CREDIT, VOID, FEE]
    assert facts(convert(table, ext)) == facts(convert([HEADER, CREDIT, FEE], ext))


@FORMATS
def test_status_punctuation_does_not_remove_uncertainty(ext):
    with pytest.raises(InvalidFileContentError, match="situação"):
        convert([HEADER, CREDIT, [*FEE[:-1], "Efetivada?"]], ext)


@FORMATS
def test_opening_control_without_status_is_not_a_posting(ext):
    opening = ["01/03/2026", "SALDO ANTERIOR", 25, None, None]
    data = convert([HEADER, opening, CREDIT, VOID, FEE], ext)
    assert (data.opening_balance, data.closing_balance) == (25, 120)
    assert [r.amount for r in data.report_transactions] == [100, -5]


@FORMATS
def test_commercial_completion_does_not_prove_deposit(ext):
    table = [[*HEADER[:-1], "Produto", "Status da venda"], [*CREDIT[:-1], "Livro", "Concluída"]]
    with pytest.raises(InvalidFileContentError, match="extrato"):
        convert(table, ext)
    # A commercial attribute does not override a separate payment column.
    assert facts(convert([HEADER + ["Status da venda"], CREDIT + ["Cancelada"]], ext)) == facts(convert([HEADER, CREDIT], ext))


@pytest.mark.parametrize("title", ["Operações canceladas", "Simulação sem efeito financeiro", "Pagamentos pendentes",
                                   "Somente transações canceladas", "Apenas operações simuladas", "Situação da operação: Não efetivada",
                                   "Relatório de vendas"])
def test_xlsx_explicit_scope_cannot_be_overridden_by_a_row(title):
    with pytest.raises(InvalidFileContentError, match="extrato"):
        convert([[title], ["Consulte o extrato da conta"], HEADER, CREDIT], "xlsx")


def test_csv_extra_cell_cannot_shift_a_negative_state_out_of_the_table():
    with pytest.raises(InvalidFileContentError, match="situação"):
        convert([HEADER, CREDIT, [*VOID[:-1], "Efetivado", "Cancelado"]], "csv")


@FORMATS
def test_non_financial_state_column_and_financial_status_can_coexist(ext):
    table = [HEADER + ["Estado"], CREDIT + ["SP"], VOID + ["RJ"]]
    assert facts(convert(table, ext)) == facts(convert([HEADER, CREDIT], ext))


def test_xlsx_stronger_repeated_header_cannot_hide_earlier_rows():
    aliases = ["Data Pgto", "Histórico Lanc.", "Valor Líquido (R$)", "Documento", "Status"]
    data = convert([aliases, CREDIT, VOID, HEADER, FEE], "xlsx")
    assert [(r.amount, r.source_line) for r in data.report_transactions] == [(100, 2), (-5, 5)]


@FORMATS
def test_document_status_must_not_become_a_reference(ext):
    data = convert([["Data", "Histórico", "Valor", "Status do documento"], [*CREDIT[:3], "Pendente"]], ext)
    assert facts(data) == [("2026-03-01", "PIX RECEBIDO", 100, None)]


def test_xlsx_labelled_scope_has_authority_over_balanced_rows():
    with pytest.raises(InvalidFileContentError, match="extrato"):
        convert([["Situação das operações", "Não efetivadas"], HEADER, CREDIT, FEE], "xlsx")


@FORMATS
def test_generic_order_status_is_not_a_bank_posting(ext):
    with pytest.raises(InvalidFileContentError, match="extrato"):
        convert([HEADER + ["Pedido", "Produto"], CREDIT[:-1] + ["Concluído", "008", "Livro"]], ext)


@FORMATS
def test_posted_memo_cannot_turn_into_opening_balance(ext):
    row = [FEE[0], "TARIFA SOBRE SALDO ANTERIOR", *FEE[2:]]
    data = convert([HEADER, row, VOID], ext)
    assert facts(data) == [("2026-03-03", row[1], -5, "003")]
    assert data.opening_balance is data.closing_balance is None


@FORMATS
@pytest.mark.parametrize("other", ["Status da operação (conciliação)", "Status de entrega (PIX)", "Status (processamento)"])
def test_independent_qualifiers_do_not_compete_with_settlement(ext, other):
    table = [HEADER + [other], CREDIT + ["Pendente"], VOID + ["Concluída"]]
    assert facts(convert(table, ext)) == facts(convert([HEADER, CREDIT], ext))


@FORMATS
@pytest.mark.parametrize("label", ["Estado", "Estado financeiro", "Estado financeira"])
def test_financial_state_is_still_authoritative(ext, label):
    assert facts(convert([[*HEADER[:-1], label], CREDIT, VOID, FEE], ext)) == facts(convert([HEADER, CREDIT, FEE], ext))


@FORMATS
def test_geographic_and_financial_state_cannot_share_a_column(ext):
    with pytest.raises(InvalidFileContentError):
        convert([[*HEADER[:-1], "Estado"], [*CREDIT[:-1], "SP"], VOID], ext)


@FORMATS
@pytest.mark.parametrize("title", ["Estado", "Estado do pedido", "Situação da venda"])
def test_order_state_is_not_an_account_credit(ext, title):
    with pytest.raises(InvalidFileContentError, match="extrato"):
        convert([[*HEADER[:-1], title, "Pedido", "Produto"],
                 [*CREDIT[:-1], "Concluído", "008", "Livro"]], ext)


@FORMATS
def test_repeated_header_cannot_switch_net_and_gross(ext):
    gross = ["Data", "Histórico", "Valor bruto", "Documento", "Situação"]
    net = ["Data", "Histórico", "Valor líquido", "Documento", "Situação"]
    with pytest.raises(InvalidFileContentError):
        convert([gross, CREDIT, net, FEE], ext)
