"""Signed amounts and authority are fixed before the first conversion step."""

import pytest

from app.application.errors import InvalidFileContentError
from app.application.normalization.amount import parse_amount
from app.application.normalization.pdf_amount_tokens import parse_pdf_amount
from app.application.parsers.csv import parse_csv_transactions
from app.application.parsers.sheet import parse_operational_sheet_rows
from app.application.parsers.xlsx import parse_xlsx_transactions
from tests.h3_finance.reader import render


@pytest.mark.parametrize("read", [parse_amount, parse_pdf_amount])
@pytest.mark.parametrize("raw,expected", [
    ("R$ (0,01)", -0.01), ("R$\u00a0(0,01)", -0.01), ("(R$ 0,01)", -0.01), ("(10,87 D)", -10.87),
    ("(R$ 8,01 D)", -8.01), ("− 21,00 €", -21), ("9.000,00 BRL", 9000), ("-R$ (8,75)", -8.75),
    ("(R$ -10,87)", -10.87),
    ("US$ (1 234.56)", -1234.56), ("R$ -1.234,56 D", -1234.56), ("(1,01) D", -1.01),
    ("1.01d", -1.01), ("+1.01 C", 1.01), ("1 234,56−", -1234.56), ("0,010", 0.01),
    ("1.234.567,890", 1234567.89), ("1,234.560", 1234.56), ("-53,02°", -53.02),
])
def test_complete_monetary_cell(read, raw, expected):
    assert read(raw) == expected


@pytest.mark.parametrize("read", [parse_amount, parse_pdf_amount])
@pytest.mark.parametrize("raw", [
    "-1,0?", "1?2,34", "1,2O", "4_2", "1,23%", "–5,01", "1\u200b2,34", "1\n234,56",
    "-1,23 C", "+1,23 D", "(1,23) C", "+1,23-", "- 20,00-", "1,23DC", "(1,23", "1,23)", "1(2)3",
    "1 23,45", "1.23,45", "7,8 1", "1,,23", "1.234.56,78", "1R$2,00", "1,2°", "1,23?",
])
def test_reject_damaged_or_conflicting_cell(read, raw):
    with pytest.raises(InvalidFileContentError):
        read(raw)


@pytest.fixture(params=["csv", "xlsx", "sheet.csv", "sheet.xlsx"])
def read(request):
    fmt = request.param.split(".")[-1]

    def parse(headers, row):
        raw = render(fmt, (("Data", "Histórico", "Documento", *headers),
                           ("2026-01-02", "CRÉDITO D", "C", *row)))
        if request.param.startswith("sheet"):
            return parse_operational_sheet_rows(request.param, raw).rows[0]
        return (parse_csv_transactions if fmt == "csv" else parse_xlsx_transactions)(raw)[0]
    return parse


@pytest.mark.parametrize("header,label,raw,amount", [
    ("D/C", "D", "0,01", -0.01), ("Natureza", "D", 12, -12), ("D / C", "Déb.", "10,01", -10.01),
    ("C/D", "DB", "1.11", -1.11), ("DC", "d", 5.01, -5.01), ("Débito/Crédito", "D", 1, -1),
    ("Crédito/Débito", "CR", "1.11", 1.11), ("Tipo", "Débito", "2,05-", -2.05),
    ("operation_type", "outflow", 12, -12), ("Tipo", "Pix", 12, 12), ("Natureza", "Tarifas", 12, 12),
    ("Tipo da operação", "Débito", 12, -12), ("Tipo de transação", "Déb.", 12, -12),
    ("Natureza do movimento", "D", 12, -12), ("Tipo (C/D)", "D", 12, -12),
    ("Transaction Type", "D", 12, -12), ("Ind. D/C", "D", 12, -12), ("DR/CR", "DR", 12, -12),
    ("TipoMovimento", "Débito", 12, -12), ("Natureza da movimentação", "D", 12, -12),
    ("Tipo de operação (D/C)", "Débito", 12, -12), ("Tipo de Lanç.", "D", 12, -12),
    ("Natureza do lançamento (D/C)", "D", 12, -12), ("Tipo (Entrada/Saída)", "D", 12, -12),
    ("TransactionType", "D", 12, -12), ("Tipo (Déb./Créd.)", "D", 12, -12),
    ("Tipo de documento (D/C)", "Débito", 12, 12),
    ("Valor D/C", "D", 12, -12), ("Tipo", "Débito em conta", "-12", -12),
    ("Tipo", "(-) Débito", 12, -12), ("Tipo", "Saída (-)", 12, -12), ("Tipo", "Debit.", 12, -12),
    ("Tipo", "(Débito)", 12, -12), ("Tipo", "- Saída", 12, -12), ("Tipo", "Entrada (+)", 12, 12),
    ("D/C", "", "12,01-", -12.01), ("Natureza", "Créd.", "12,01+", 12.01),
    ("Tipo de documento", "Débito", 12, 12), ("Natureza do documento", "D", 12, 12),
    ("Data do crédito", "23/01/2026", 12, 12), ("Saldo de débito", "10,00", 12, 12),
    ("Cartão de crédito", "1234", 12, 12), ("Código de débito", 1234, 12, 12),
    ("Referência D/C", "D", 12, 12), ("Histórico Tipo", "Débito", 12, 12),
])
def test_direction_only_comes_from_the_mapped_cell(read, header, label, raw, amount):
    row = read(("Valor", header), (raw, label))
    assert (row.amount, row.type, row.document_number) == (amount, "outflow" if amount < 0 else "inflow", "C")


@pytest.mark.parametrize("header,label,raw", [
    ("D/C", "", "7,81"), ("D/C", "D?", 12), ("D/C", "C/D", 12), ("Natureza", "D", "+1,01"),
    ("D/C", "Créd.", "(1,01)"), ("Tipo", "Crédito", -12), ("Natureza", "D", "12,01 C"),
    ("Tipo", "D", "1,01+"), ("type", "credito", "-2500.00"), ("D/C", "C", "0,00 D"),
    ("Tipo", "D / C", 12), ("Tipo", "DB?", 12), ("Tipo", "Débito (?)", 12),
    ("Tipo", "Crédito (-)", 12), ("Tipo", "(-) Débito", "+12"), ("Tipo", "D?", 12),
    ("Tipo", "Dé-bito", 12), ("Natureza", "?", 12), ("Valor D/C", "D", "+12"), ("Tipo", "Débito em conta", 12),
])
def test_direction_is_not_a_license_to_overwrite_sign(read, header, label, raw):
    with pytest.raises(InvalidFileContentError):
        read(("Valor", header), (raw, label))


def test_independent_direction_fields_must_agree(read):
    with pytest.raises(InvalidFileContentError):
        read(("Valor", "Tipo", "D/C"), ("1,01", "Crédito", "D"))
    assert read(("Valor", "Tipo", "D/C"), ("1,01", "Pix", "D")).amount == -1.01
    assert read(("Valor", "D/C"), ("0,00", "D")).type == "outflow"
    assert read(("Valor", "Tipo", "Tipo de operação"), (12, "Débito", "Pix")).amount == -12
    assert read(("Valor", "D/C", "Natureza"), (12, "D", "Débito")).amount == -12
    assert read(("Valor", "Débito", "Crédito"), (12, 12, "")).amount == -12
    for names, values in [
        (("Valor", "Tipo da operação", "D/C"), (12, "Débito", "C")),
        (("Valor", "Débito", "Crédito", "D/C"), (12, 12, "", "C")),
        (("Valor", "Débito", "Crédito"), (12, 13, "")),
        (("Valor", "Débito", "Crédito"), (12, 12, "0,01")),
        (("Valor", "Débito", "Crédito"), (12, 0, 0)),
    ]:
        with pytest.raises(InvalidFileContentError):
            read(names, values)


@pytest.mark.parametrize("debit,credit", [
    ("Débitos (R$)", "Créditos (R$)"), ("Débito em R$", "Crédito em R$"), ("Montante débito", "Montante crédito"),
    ("Valor do débito", "Valor do crédito"), ("Saída", "Entrada"), ("Débito (D)", "Crédito (C)"), ("Outflow", "Inflow"),
])
def test_corresponding_split_columns_include_zero_placeholders(read, debit, credit):
    headers = ("Valor", debit, credit)
    assert read(headers, ("12,34", "12,34", "0,00")).amount == -12.34
    assert read(headers, ("12,34", 0, 12.34)).amount == 12.34
    with pytest.raises(InvalidFileContentError):
        read(headers, ("+12,34", "12,34", ""))


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
@pytest.mark.parametrize("heading", ["Histórico de débito", "Documento de débito", "Referência de débito"])
def test_documentary_columns_cannot_supply_a_split_amount(fmt, heading):
    raw = render(fmt, (("Data", "Descrição", heading, "Crédito"), ("2026-01-02", "PIX", "12345", "")))
    with pytest.raises(InvalidFileContentError):
        parse_operational_sheet_rows("ops." + fmt, raw)


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
@pytest.mark.parametrize("reverse", [True, False])
def test_blank_in_proven_direction_column_needs_a_sign(fmt, reverse):
    body = [("2026-01-01", "Pix", "20", "D"), ("2026-01-02", "Pix", "30", "")]
    raw = render(fmt, (("Data", "Histórico", "Valor", "Tipo"), *(body[::-1] if reverse else body)))
    with pytest.raises(InvalidFileContentError):
        (parse_csv_transactions if fmt == "csv" else parse_xlsx_transactions)(raw)


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
@pytest.mark.parametrize("debit,credit,label", [("0,01+", "", "D"), ("", "-0,01", "C"), ("0,01", "", "C")])
def test_split_operational_columns_must_agree_with_sign_and_type(fmt, debit, credit, label):
    raw = render(fmt, (("Data", "Histórico", "Débito", "Crédito", "D/C"),
                       ("2026-01-02", "Pix", debit, credit, label)))
    with pytest.raises(InvalidFileContentError):
        parse_operational_sheet_rows("ops." + fmt, raw)


@pytest.mark.parametrize("reverse", [False, True])
def test_xlsx_credit_and_debit_as_one_amount_source(reverse):
    headings = ("Credito", "Debito")
    values = [(7.25, None), (None, 15.50), (None, 15.50)]
    def ordered(items):
        return items[::-1] if reverse else items

    raw = render("xlsx", (("Data", "Historico", *ordered(headings), "Saldo", "Documento"),
                          *(("2026-07-03", "Transferência", *ordered(v), 50, "0050") for v in values)))
    rows = parse_xlsx_transactions(raw)
    assert [row.amount for row in rows] == [7.25, -15.5, -15.5]
    assert all(row.document_number == "0050" for row in rows)


@pytest.mark.parametrize("headers,values", [
    (("Crédito", "Débito"), (7, 8)), (("Crédito", "Débito"), ("", None)),
    (("Crédito", "Débito"), (-7, None)), (("Crédito", "Débito"), (None, "+7")),
    (("Crédito", "Débito", "D/C"), (None, 7, "C")), (("Crédito", "Saldo"), (7, 8)),
    (("Crédito", "Descrição de débito"), (7, 8)), (("Débito", "Crédito", "Crédito"), (7, None, 8)),
])
def test_xlsx_split_columns_need_both_roles_and_an_unambiguous_row(headers, values):
    raw = render("xlsx", (("Data", "Historico", *headers), ("2026-07-03", "Pagamento", *values)))
    with pytest.raises(InvalidFileContentError):
        parse_xlsx_transactions(raw)


def test_unquoted_csv_decimal_must_not_truncate_the_amount():
    with pytest.raises(InvalidFileContentError):
        parse_csv_transactions(b"date,description,amount\n2026-01-02,PIX,9,76\n")
    assert parse_csv_transactions(b"date,description,amount\n2026-01-02,PIX,9.76,\n")[0].amount == 9.76
    with pytest.raises(InvalidFileContentError):
        parse_csv_transactions(b"date,description,amount,type\n2026-01-02,PIX,13,57\n")
    with pytest.raises(InvalidFileContentError):
        parse_csv_transactions(b"date,description,amount,type\n2026-01-02,PIX,13,57 D\n")
    assert parse_csv_transactions(b"date,description,amount,document\n2026-01-02,PIX,13,57\n")[0].document_number == "57"


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_document_type_is_not_a_reference(fmt):
    raw = render(fmt, (("Data", "Descrição", "Valor", "Tipo de documento"), ("2026-01-02", "PIX", "5", "D")))
    row = (parse_csv_transactions if fmt == "csv" else parse_xlsx_transactions)(raw)[0]
    assert row.amount == 5 and row.document_number is None


@pytest.mark.parametrize("headers,first", [
    (("Valor", "D/C", "Sinal"), ("48,23", "D", "+")),
    (("Valor (R$)", "D/C"), ("48,23", "D")),
    (("Débito", "Crédito"), ("48,23", "")),
    (("Valor", "Valor"), ("48,23", "99,01")),
])
def test_xlsx_later_header_cannot_hide_a_dated_row(headers, first):
    raw = render("xlsx", (("Data", "Descrição", *headers), ("2026-11-04", "AJUSTE A", *first),
                          ("Data", "Descrição", "Valor", "D/C"), ("2026-11-05", "AJUSTE B", "60,05", "C")))
    with pytest.raises(InvalidFileContentError):
        parse_xlsx_transactions(raw)
    with pytest.raises(InvalidFileContentError):
        parse_operational_sheet_rows("ops.xlsx", raw)


def test_preamble_with_ambiguous_fields_but_no_postings_is_not_a_table():
    raw = render("xlsx", (("Data", "Descrição", "Valor", "Valor"), ("Relatório de movimentações",),
                          ("Data", "Descrição", "Valor", "D/C"), ("2026-11-05", "AJUSTE B", "60,05", "C")))
    assert [r.amount for r in parse_xlsx_transactions(raw)] == [60.05]


def test_multiple_direction_markers_in_one_row(read):
    assert read(("Valor", "D/C", "Sinal"), ("3,41", "D", "-")).amount == -3.41
    with pytest.raises(InvalidFileContentError):
        read(("Valor", "D/C", "Sinal"), ("3,41", "D", "+"))
    with pytest.raises(InvalidFileContentError):
        read(("Valor", "Tipo (D/C)"), ("3,41", ""))
    with pytest.raises(InvalidFileContentError):
        read(("Valor", "Tipo de operação (D/C)", "D/C"), ("3,41", "Débito", "C"))
