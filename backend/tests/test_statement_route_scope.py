"""A title change cannot authorize merging independently controlled ledgers."""
import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import PdfFinancialValidationError
from app.application.parsers.pdf.native_cash_columns import parse_native_cash_columns
from app.application.pdf_parser import parse_pdf_transactions
from tests.fixtures.positioned_cash_statements import bradesco_pages, positioned_pdf
from tests.h3_finance.mixed_periods import HEADER, LATER, PRIMARY, RECENT, routed_book
from tests.h3_finance.statements import positioned
from tests.test_passive_conversion import cents


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


@pytest.mark.parametrize("variant", range(4))
@pytest.mark.parametrize("shuffled", [False, True])
def test_independent_closing(variant, shuffled):
    doc = routed_book("route_period", variant)
    raw = positioned_pdf(positioned(doc.rows), shuffled=shuffled)
    parsed = parse_pdf_transactions(raw)
    assert [t.description for t in parsed.transactions] == [f.memo for f in PRIMARY]
    assert parsed.parse_metrics["verified_closing_balance"] == 20
    assert parsed.parse_metrics["financial_controls_validated"]
    assert [(r["date"], r["page"]) for r in parsed.document_parts[-1]["occurrences"]] == list(doc.excluded)
    ledger, _ = parse_native_cash_columns(raw, parsed.source_page_texts)
    assert [(r.transaction.date, r.transaction.description, cents(r.transaction.amount), r.external_reference_id,
             cents(r.running_balance)) for r in ledger.excluded_rows] == [
        (f.day, f.memo, f.cents, f.ref, b) for f, b in zip((*RECENT, LATER), (9600, 9400, 9200, 9700), strict=True)]


def test_balanced_primary_outside_request_is_not_an_arithmetic_warning():
    rows = list(routed_book("route_period", 1).rows[0][:7])
    rows[5] = ("11/03/2032", *rows[5][1:])
    data = positioned_pdf(positioned([rows]))
    parsed = parse_pdf_transactions(data)
    assert [r.amount for r in parsed.transactions] == [8]
    assert not parsed.parse_metrics.get("statement_validation_failed")
    assert parsed.parse_metrics["balance_bounds_unavailable"]
    book, _ = parse_native_cash_columns(data, parsed.source_page_texts)
    assert [r.transaction.amount for r in book.excluded_rows] == [-3]


def test_conflicting_requests_cannot_be_resolved_by_the_title():
    rows = list(routed_book("route_period", 1).rows[0])
    rows.insert(2, "Período: 01/03/2032 a 11/03/2032")
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(positioned([rows])))


@pytest.mark.parametrize("label", ["Consulta", "", "Extrato Conta Corrente"])
def test_grid_does_not_prove_issuer(label):
    rows = list(routed_book("route_period", 1).rows[0])
    rows[0] = label
    data = build_default_conversion_pipeline().run(filename="table.pdf",
        raw_bytes=positioned_pdf(positioned([rows])), analysis_id="unidentified").analysis_data
    assert not data.bank_code
    assert data.closing_balance == 20


@pytest.mark.parametrize("kind", ["unified", "movements"])
def test_reference_in_history_is_not_a_header(kind):
    pages = [[(x, y, s.replace("RESGATE INVEST FACIL", "PAGAMENTO DCTO. 089")) for x, y, s in page]
             for page in bradesco_pages(kind)]
    parsed = parse_pdf_transactions(positioned_pdf(pages))
    assert [r.amount for r in parsed.transactions] == [2, 200, -202]


@pytest.mark.parametrize("split", [False, True])
def test_repeated_query_must_agree(split):
    rows = list(routed_book("route_period", 1).rows[0])
    rows[1] = rows[1].replace("Entre 01/03/2032 e", "Período: 01/03/2032 a")
    label = rows[1].replace("08/03", "04/03")
    heading = [label[:-11], label[-10:]] if split else [label]
    second = [*heading, "Folha 2 / 2", HEADER, *rows[5:]]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(positioned([rows[:5], second])))


def test_excluded_controls_do_not_reject_the_verified_primary():
    rows = list(routed_book("route_period", 1).rows[0])
    rows[10] = (*rows[10][:-1], "95,00")
    parsed = parse_pdf_transactions(positioned_pdf(positioned([rows])))
    assert not parsed.parse_metrics.get("statement_validation_failed")
    assert parsed.parse_metrics["verified_closing_balance"] == 20
    assert parsed.document_parts[-1]["control_mismatch"]


@pytest.mark.parametrize("day", ["02.10.2026", "02/10/26", "31/XX/2026", "??/??/????"])
def test_sequential_reader_must_not_inherit_over_an_unresolved_date(day):
    from tests.test_pdf_parser_bradesco_opening_sign import native_pdf, statement_pages

    pages = statement_pages()
    pages[0] = pages[0].replace("TARIFA BANCARIA", day + " TARIFA BANCARIA")
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(native_pdf(pages))


def test_repeated_text_owner_and_unit_on_signed_opening():
    from tests.test_pdf_parser_bradesco_opening_sign import native_pdf, statement_pages

    pages = statement_pages("R$ -2.500,00")
    pages[1] = "Ag: 1234 | CC: 12345-6\n" + pages[1]
    assert parse_pdf_transactions(native_pdf(pages)).parse_metrics["verified_closing_balance"] == 1080
    pages[1] = pages[1].replace("12345-6", "12345-7")
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(native_pdf(pages))


def test_independent_unit_and_reference_are_local_to_their_own_grid():
    rows = list(routed_book("route_period", 1).rows[0])
    rows[2] = tuple(label.replace("R$", "USD") for label in HEADER)
    rows[10] = (*rows[10][:2], "AB12", *rows[10][3:])
    data = positioned_pdf(positioned([rows]))
    result = parse_pdf_transactions(data)
    assert result.parse_metrics["posting_currency"] == "USD"
    ledger, _ = parse_native_cash_columns(data, result.source_page_texts)
    assert ledger.excluded_rows[0].external_reference_id == "AB12"


@pytest.mark.parametrize("column", ["Doc.", "Dcto", "Docto.", "Documento"])
def test_structural_columns_and_wrapped_request(column):
    rows = list(routed_book("route_period", 1).rows[0])
    rows[2] = rows[8] = ("Data", "Histórico", column, *HEADER[3:])
    rows[1:2] = ["Ag: 4321 | CC: 00976-1 | Entre 01/03/2032", "e 08/03/2032"]
    parsed = parse_pdf_transactions(positioned_pdf(positioned([rows]), shuffled=True))
    assert [t.description for t in parsed.transactions] == [f.memo for f in PRIMARY]
    assert parsed.parse_metrics["verified_closing_balance"] == 20


@pytest.mark.parametrize("disabled", [False, True])
def test_text_route_cannot_bypass_scope_or_publish_another_closing(monkeypatch, disabled):
    from tests.h3_finance.reader import render

    if disabled:
        monkeypatch.setattr("app.application.pdf_parser.parse_native_cash_columns", lambda *_: None)
    raw = render("pdf", routed_book("route_period", 4).rows)
    result = parse_pdf_transactions(raw)
    assert result.parse_metrics["parser_selection_reason"] == "sequential_cash_period_selection"
    assert result.parse_metrics["verified_closing_balance"] == 20
    assert [(r.description, r.external_reference_id) for r in result.canonical_transactions] == [
        (f.memo, f.ref) for f in PRIMARY]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(render("pdf", routed_book("route_overlap", 4).rows))


@pytest.mark.parametrize("column", ["", "Ident."])
def test_lost_column_cannot_authorize_a_generic_merge(column):
    rows = list(routed_book("route_period", 1).rows[0])
    rows[2] = rows[8] = (*HEADER[:2], column, *HEADER[3:])
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(positioned([rows])))


@pytest.mark.parametrize("opening", ["-2.500,00", "\n-2.500,00", "R$\n-2.500,00"])
def test_damaged_labels_do_not_hide_a_wrapped_second_opening(opening):
    from tests.test_pdf_parser_bradesco_opening_sign import native_pdf, statement_pages

    pages = [page.replace("Dcto.", "Ident.").replace("Últimos Lançamentos", "Lançamentos recentes")
             for page in statement_pages(opening)]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(native_pdf(pages))
