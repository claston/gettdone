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
