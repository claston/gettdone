"""OCR table and text representations must not override stronger financial evidence."""
import pytest

from app.application.document_extraction_models import ExtractedCell, ExtractedLine, ExtractedPage, ExtractedTable, RawDocumentExtraction
from app.application.errors import PdfFinancialValidationError, UnsupportedDocumentContentError
from app.application.parsers.pdf.statement_coverage import require_generic_statement_coverage
from app.application.pdf_parser import _parse_textract_tables
from tests.test_statement_monetary_roles import BANK, BOOK, CASH, FUND, HEADER, TYPE_HEADER, TYPED, facts


def ocr(*lines, rows=()):
    cells = [[ExtractedCell(i, j, text) for j, text in enumerate(row, 1)] for i, row in enumerate(rows, 1)]
    page = ExtractedPage(1, lines=[ExtractedLine(str(i), 1, i, text) for i, text in enumerate(lines, 1)],
                         tables=[ExtractedTable("grid", 1, 1, cells)] if cells else [])
    return _parse_textract_tables(RawDocumentExtraction("synthetic", "fixture", [page], {}), {})


def ocr_sections(*sections):
    lines, tables = [], []
    for index, (title, *rows) in enumerate(sections, 1):
        for text in (title, *(" ".join(row) for row in rows)):
            lines.append(ExtractedLine(str(len(lines)), 1, len(lines) + 1, text))
        cells = [[ExtractedCell(i, j, text) for j, text in enumerate(row, 1)] for i, row in enumerate(rows, 1)]
        tables.append(ExtractedTable(str(index), 1, index, cells))
    page = ExtractedPage(1, lines=lines, tables=tables)
    return _parse_textract_tables(RawDocumentExtraction("synthetic", "fixture", [page], {}), {})


def test_ocr_sections_keep_only_realized_cash_across_typed_tables():
    head = ("Data", "Histórico", "Tipo", "Valor")
    start = ("Extrato de conta corrente", head, ("02/04/2025", "PIX ALFA", "C", "21,00"))
    pending = ("Lançamentos futuros", head, ("03/04/2025", "PIX AGENDADO", "D", "5,00"))
    end = ("Lançamentos efetivados", head, ("04/04/2025", "TARIFA BETA", "D", "7,00"))
    assert [r.amount for r in ocr_sections(start, pending, end).transactions] == [21, -7]
    renewed = ("Data", "Histórico", "Valor", "Tipo")
    for kind in ("D", "Débito"):
        row = ("04/04/2025", "TARIFA BETA", "7,00", kind)
        assert [r.amount for r in ocr_sections(start, (end[0], renewed, row)).transactions] == [21, -7]
    with pytest.raises(PdfFinancialValidationError):
        ocr_sections(start, pending, ("Conta corrente", *end[1:]))


def test_ocr_row_numbers_are_local_to_each_table():
    head = ("Data", "Histórico", "Valor", "Saldo disponível")
    result = ocr_sections(("Conta corrente", head, ("02/04/2025", "PIX ALFA", "7,00", "107,00")),
                          ("Movimentações do período", head, ("02/04/2025", "PIX BETA", "7,00", "114,00")))
    assert [r.amount for r in result.transactions] == [7, 7]
    require_generic_statement_coverage(result)


def test_text_fallback_keeps_statement_columns_before_ocr_windows():
    assert facts(ocr(*BANK, HEADER, *CASH)) == BOOK
    assert facts(ocr(TYPE_HEADER, *TYPED[:2])) == [
        ("2025-04-02", "CREDIT Pagamento Lume", 21), ("2025-04-03", "DEBIT Estorno de crédito", -5)]


def test_ocr_fund_positions_are_not_candidates_in_a_second_reader():
    with pytest.raises(UnsupportedDocumentContentError, match="investimentos"):
        ocr("Banco do Brasil", *FUND)


@pytest.mark.parametrize("credit,debit", [("-19,20", ""), ("", "+8,20"), ("9,00", "2,00")])
def test_conflicting_ocr_evidence_must_not_be_published(credit, debit):
    with pytest.raises(PdfFinancialValidationError):
        ocr(rows=[("Data", "Histórico", "Crédito", "Débito"),
                  ("02/04/2025", "Produto", "21,00", ""), ("03/04/2025", "Outro", credit, debit)])


def test_ocr_header_columns_are_scoped_to_their_role():
    result = ocr(rows=[("Data", "Histórico", "Saldo", "Valor"),
                       ("01/04/2025", "Saldo anterior", "-33,92", ""),
                       ("02/04/2025", "PIX RECEBIDO A11", "-9,12", "24,80"),
                       ("03/04/2025", "REMESSA B22", "", "-10,20"),
                       ("04/04/2025", "PIX RECEBIDO A33", "0,00", "19,32")])
    assert facts(result) == BOOK
    assert [r.running_balance for r in result.canonical_transactions] == [-9.12, None, 0]
    with pytest.raises(PdfFinancialValidationError):
        ocr(rows=[("Data", "Histórico", "Saldo", "Valor"), ("02/04/2025", "PIX", "51,90", "")])


def test_ocr_type_is_a_field_not_a_description_hint():
    result = ocr(rows=[("Date", "Type", "Description", "Amount"),
                       ("2025-04-02", "CREDIT", "Pagamento Lume", "21.00"),
                       ("2025-04-03", "DEBIT", "Estorno de crédito", "5.00")])
    assert facts(result) == [("2025-04-02", "CREDIT Pagamento Lume", 21),
                             ("2025-04-03", "DEBIT Estorno de crédito", -5)]


@pytest.mark.parametrize("trailing", [False, True])
def test_ocr_type_order_preserves_signed_rows_and_opposite_memos(trailing):
    rows = [("Data", "Tipo", "Histórico", "Valor"),
            ("03/08/2026", "Crédito", "PIX SOL", "+72,50"),
            ("04/08/2026", "Débito", "TARIFA", "-12,00"),
            ("05/08/2026", "Crédito", "Débito", "72,50"),
            ("06/08/2026", "Débito", "Crédito", "12,00")]
    if trailing:
        rows = [(date, memo, kind, amount) for date, kind, memo, amount in rows]
    assert facts(ocr(rows=rows)) == [
        ("2026-08-03", "Crédito PIX SOL", 72.5), ("2026-08-04", "Débito TARIFA", -12),
        ("2026-08-05", "Crédito Débito", 72.5), ("2026-08-06", "Débito Crédito", -12)]


def test_ocr_short_type_cannot_override_explicit_sign():
    header = ("Data", "Histórico", "Tipo", "Valor")
    first = ("03/08/2026", "LOJA D", "C", "72,50 C")
    assert facts(ocr(rows=[header, first])) == [("2026-08-03", "C LOJA D", 72.5)]
    with pytest.raises(PdfFinancialValidationError):
        ocr(rows=[header, first, ("04/08/2026", "Crédito", "D", "+12,00")])


def test_opening_alone_cannot_fall_through_to_an_ocr_row_candidate():
    with pytest.raises(PdfFinancialValidationError):
        ocr(rows=[("Data", "Histórico", "Saldo", "Valor"), ("01/04/2025", "Saldo anterior", "9,00", "")])


def test_ocr_typed_direction_is_preserved_for_review_and_zero_is_not_a_competing_column():
    typed = ocr(rows=[("Date", "Type", "Description", "Amount"),
                      ("2025-04-02", "CREDIT", "Ajuste de saldo anterior", "14.00")])
    assert typed.transactions[0].confirmed_posting
    result = ocr(rows=[("Data", "Histórico", "Crédito", "Débito"),
                       ("02/04/2025", "Abono", "0,00", "12,41"), ("03/04/2025", "Tarifa", "13,70", "0,00")])
    assert [r.amount for r in result.transactions] == [-12.41, 13.70]
