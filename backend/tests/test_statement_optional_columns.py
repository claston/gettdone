"""Typed statement grids must keep directional evidence and occurrence boundaries."""
import pytest

from app.application.errors import PdfFinancialValidationError
from app.application.parsers.pdf.statement_columns import statement_header
from app.application.pdf_parser import parse_pdf_transactions
from tests.h3_finance.reader import render
from tests.test_statement_monetary_roles import facts, read

HEADER = "Date Type Description Memo Amount"
PERIOD = ("Period", "2037-06-01 - 2037-06-30")
PANEL = ("Current Balance", "R$706.81")
BOOK = ("2037-06-08 CREDIT Pagamento Coral R$34.27", "2037-06-09 DEBIT Recebimento Lima -R$6.13")
EXPECTED = [("2037-06-08", "CREDIT Pagamento Coral", 34.27), ("2037-06-09", "DEBIT Recebimento Lima", -6.13)]


@pytest.mark.parametrize("period", [(), PERIOD])
def test_optional_heading_preserves_type_and_excludes_detached_snapshot(period):
    head = ("Bank statement", *period, *PANEL)
    control = read((*head, "Date Type Description Amount", *BOOK))
    changed = read((*head, HEADER, *BOOK))
    assert facts(control) == EXPECTED
    assert facts(changed) == facts(control)
    assert changed.parse_metrics["parser_selection_reason"] == "printed_statement_columns"


@pytest.mark.parametrize("note", ["Observação", "Complemento", "Memo"])
@pytest.mark.parametrize("between", [False, True])
def test_repeated_brazilian_grid_binds_type_separately_from_optional_text(note, between):
    def page(text):
        cells = ("Tipo", note) if between else (note, "Tipo")
        values = ("Crédito", text) if between else (text, "Crédito")
        return (("Data", "Histórico", *cells, "Valor"), ("08/06/2037", "Pagamento", *values, "34,27"))

    base = parse_pdf_transactions(render("pdf", (page(""),)))
    assert base.parse_metrics["parser_selection_reason"] == "printed_statement_columns"
    changed = parse_pdf_transactions(render("pdf", (page(""), page("Guia azul"), page(""))))
    assert facts(base) == [("2037-06-08", "Pagamento Crédito", 34.27)]
    memo = "Pagamento Crédito Guia azul" if between else "Pagamento Guia azul Crédito"
    assert facts(changed) == facts(base) + [("2037-06-08", memo, 34.27)] + facts(base)
    assert [r.source_page for r in changed.canonical_transactions] == [1, 2, 3]


@pytest.mark.parametrize("note", ["", " Guia verde", " Saldo de compra"])
def test_optional_text_never_overrides_direction_or_changes_multiplicity(note):
    page = ("Data Tipo Descrição Observação Valor", f"08/06/2037 Débito Recebimento{note} 34,27")
    single = read(page)
    assert facts(single) == [("2037-06-08", f"Débito Recebimento{note}", -34.27)]
    assert facts(read((*page, page[1]))) == facts(single) * 2


@pytest.mark.parametrize("row", ["CREDIT Lote -14.51", "DEBIT Lote +14.51", "CREDIT Lote 14.51 D",
                                 "CREDIT Lote 3.70 14.51", "CREDIT Lote", "Lote 14.51"])
def test_optional_column_cannot_hide_a_conflict_or_missing_cell(row):
    with pytest.raises(PdfFinancialValidationError):
        read((HEADER, BOOK[0], "2037-06-09 " + row))


@pytest.mark.parametrize("title", ["Date Description Memo Amount", "Date Type Memo Amount",
                                   "Date Type Description Balance Amount", "Data Tipo Histórico Valor Saldo",
                                   "Date Type Description Memo Memo Amount", "Date Memo Type Description Amount",
                                   "Data Observação Tipo Histórico Valor"])
def test_other_columns_do_not_acquire_a_typed_contract(title):
    assert statement_header(title) is None


def test_renewal_multiline_and_spacing_preserve_postings():
    plain = read((HEADER, *BOOK))
    split = read((HEADER, "2037-06-08 CREDIT Pagamento", "Coral R$34.27"),
                 ("Date   Description    Type   Memo    Amount", "2037-06-09 Recebimento Lima DEBIT -R$6.13"))
    assert facts(split) == [facts(plain)[0], ("2037-06-09", "Recebimento Lima DEBIT", -6.13)]
    assert [r.source_page for r in split.canonical_transactions] == [1, 2]
    with pytest.raises(PdfFinancialValidationError):
        read((HEADER, BOOK[0]), ("Date Description Balance Amount", BOOK[1]))


@pytest.mark.parametrize("rows", [BOOK[:1], BOOK + BOOK[:1], (BOOK[0], BOOK[0])])
def test_declared_grid_controls_detect_lost_or_replaced_occurrences(rows):
    summary = ("Total Credits", "R$34.27", "Total Debits", "R$6.13", "Transaction Details (2 transactions)")
    assert facts(read((*summary, HEADER, *BOOK))) == EXPECTED
    with pytest.raises(PdfFinancialValidationError):
        read((*summary, HEADER, *rows))


@pytest.mark.parametrize("order", [(0, 1, 2), (1, 0, 2), (0, 2, 1)])
@pytest.mark.parametrize("note", ["", "Junho"])
def test_opening_control_is_identified_by_description_alone(order, note):
    from tests.h3_finance.reader import observe

    def cells(fields):
        return tuple(fields[i] for i in order)

    page = (("Data", *cells(("Histórico", "Tipo", "Observação")), "Valor"),
            ("08/06/2037", *cells(("Saldo anterior", "Crédito", note)), "468,57"),
            ("08/06/2037", *cells(("Ajuste de saldo", "Débito", "Crédito")), "34,27"))
    result = observe("pdf", (page,))
    assert [r.cents for r in result.entries] == [-3427]
    assert result.opening == 46857


@pytest.mark.parametrize("kind,note,value", [("", "Crédito", "14,51"), ("Débito", "14,51", "")])
def test_note_cannot_replace_an_absent_financial_cell(kind, note, value):
    page = (("Data", "Histórico", "Tipo", "Observação", "Valor"),
            ("08/06/2037", "Pagamento", kind, note, value))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(render("pdf", (page,)))


@pytest.mark.parametrize("optional", ["", " Memo"])
def test_local_count_does_not_cover_a_later_statement(optional):
    head = f"Date Type Description{optional} Amount"
    first = ("Bank Statement", "Period: June 2037", "Transaction Details (1 transaction)", head, BOOK[0])
    second = ("Bank Statement", "Period: July 2037", head, "2037-07-09 DEBIT Guia -6.13")
    assert [r.amount for r in read(first, second).transactions] == [34.27, -6.13]


def test_repeated_period_before_renewed_grid_is_not_a_transaction_date():
    head = "Data Tipo Descrição Observação Valor"
    first = ("Extrato de conta corrente", "Período", PERIOD[1], head, "08/06/2037 Crédito Remessa +34,27")
    second = ("Extrato de conta corrente", "Período", "2037-07-01 - 2037-07-31", head, "09/07/2037 Débito Guia -6,13")
    assert [r.amount for r in read(first, second).transactions] == [34.27, -6.13]


def test_leading_note_never_replaces_a_later_credit():
    page = (("Data", "Observação", "Tipo", "Histórico", "Valor"),
            ("08/06/2037", "", "Crédito", "PIX", "+34,27"),
            ("09/06/2037", "Débito", "Crédito", "Loja", "6,13"))
    assert [r.amount for r in parse_pdf_transactions(render("pdf", (page,))).transactions] == [34.27, 6.13]


def test_unaligned_direction_and_contradictory_note_are_ambiguous():
    with pytest.raises(PdfFinancialValidationError):
        read(("Data Histórico Tipo Observação Valor", "09/06/2037 Loja D Crédito 6,13"))


@pytest.mark.parametrize("order", [(0, 1, 2), (1, 0, 2), (0, 2, 1)])
@pytest.mark.parametrize("desc,kind,note", [("Compra", "", "Guia"), ("Compra", "", ""), ("", "Débito", "Guia")])
def test_explicit_sign_survives_a_blank_cell(order, desc, kind, note):
    def cells(fields):
        return tuple(fields[i] for i in order)

    page = (("Data", *cells(("Histórico", "Tipo", "Observação")), "Valor"),
            ("08/06/2037", *cells(("PIX", "Crédito", "")), "34,27"),
            ("08/06/2037", *cells((desc, kind, note)), "-6,13"))
    assert [r.amount for r in parse_pdf_transactions(render("pdf", (page,))).transactions] == [34.27, -6.13]


def test_neutral_presentation_preserves_review_and_export_identity(tmp_path):
    from tests.test_statement_monetary_roles import native
    from tests.test_statement_review_parity import convert, fields

    def projection(name, *pages):
        data, path = convert(tmp_path / name, native(*pages))
        rows = [(r.date, r.amount, r.description, r.document_number) for r in data.preview_transactions]
        ids = fields(path.read_bytes().decode("cp1252"), "FITID")
        assert len(set(ids)) == len(BOOK)
        return rows, ids, data.pdf_processing_metrics["export_recommendation"]

    control = projection("plain", ("Date Type Description Amount", *BOOK))
    assert projection("memo", (HEADER, *BOOK)) == control
    assert projection("summary", (*PERIOD, *PANEL, HEADER, *BOOK)) == control
    assert projection("split", (HEADER, BOOK[0]), (HEADER, BOOK[1])) == control
    assert projection("wrap", (HEADER, "2037-06-08 CREDIT Pagamento", "Coral R$34.27", BOOK[1])) == control


@pytest.mark.parametrize("ocr", [False, True])
def test_history_changes_do_not_override_direction(ocr):
    header = "Data Tipo Descrição Memo Valor"
    rows = ("08/06/2037 Crédito Loja 34,27", "09/06/2037 Débito Guia 6,13")
    original = read((header, *rows), ocr=ocr)
    changed = read((header, rows[0].replace("Loja", "Pagamento"), rows[1].replace("Guia", "Recebimento")), ocr=ocr)
    assert [r.amount for r in changed.transactions] == [r.amount for r in original.transactions] == [34.27, -6.13]
    assert [r.description for r in changed.transactions] == ["Crédito Pagamento", "Débito Recebimento"]


@pytest.mark.parametrize("heading", ["Current Balance", "Total Credits", "Transaction Details (3 transactions)",
                                     "Saldo atual", "Pending transactions", "Total Debits R$19.53"])
def test_unfinished_row_cannot_take_its_amount_from_a_new_section(heading):
    with pytest.raises(PdfFinancialValidationError):
        read((HEADER, BOOK[0], "2037-06-09 CREDIT Loja", heading, "19.53"))


def test_compact_note_follows_the_type_on_an_opening_control():
    from tests.h3_finance.reader import observe

    page = ("Data Histórico Tipo Observação Valor", "08/06/2037 Saldo anterior Crédito Junho 468,57",
            "08/06/2037 Pagamento Crédito Guia 34,27")
    observed = observe("pdf", (page,))
    assert observed.opening == 46857
    assert [r.cents for r in observed.entries] == [3427]
