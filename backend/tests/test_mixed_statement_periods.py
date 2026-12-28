"""The end of a civil period is independent of the end of a printed table."""
from dataclasses import replace

import pytest

from app.application.errors import PdfFinancialValidationError, UnsupportedDocumentContentError
from app.application.parsers.pdf.native_cash_columns import parse_native_cash_columns
from app.application.pdf_parser import parse_pdf_transactions
from tests.fixtures.positioned_cash_statements import positioned_pdf
from tests.h3_finance.mixed_periods import HEADER, LATER, PRIMARY, RECENT, mixed_book
from tests.h3_finance.statements import positioned
from tests.test_passive_conversion import cents
from tests.test_review_balances import change, review


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def book(*, end="09/03/2032", cells=None):
    rows = list(mixed_book("crossing", 0).rows[0])
    rows[1] = rows[1].replace("09/03/2032", end)
    for (i, col), value in (cells or {}).items():
        row = list(rows[i])
        row[col] = value
        rows[i] = tuple(row)
    return rows


def pdf(*pages, shuffled=False):
    return positioned_pdf(positioned(pages), shuffled=shuffled)


@pytest.mark.parametrize("split", [0, 3, 7, 8, 9, 11, 12, 13])
@pytest.mark.parametrize("shuffled", [False, True])
def test_both_inventories_keep_order_and_source(split, shuffled):
    rows = book()
    data = pdf(rows[:split], rows[split:], shuffled=shuffled) if split else pdf(rows, shuffled=shuffled)
    parsed = parse_pdf_transactions(data)
    ledger, _ = parse_native_cash_columns(data, parsed.source_page_texts)
    assert [(r.transaction.date, cents(r.transaction.amount), r.transaction.description, r.external_reference_id)
            for r in (*ledger.rows, *ledger.excluded_rows)] == [
                (f.day, f.cents, f.memo, f.ref) for f in (*PRIMARY, *RECENT, LATER)]
    assert [cents(r.running_balance) for r in ledger.rows] == [2300, 2000, 2600, 2400, 2200]
    assert [r.transaction.date for r in ledger.excluded_rows] == [LATER.day]
    assert [r.source_page for r in parsed.canonical_transactions] == [
        1 + int(bool(split) and i >= split) for i in (4, 5, 10, 11, 12)]
    assert parsed.parse_metrics["export_recommendation"] == "review_recommended"
    assert not parsed.parse_metrics["financial_controls_validated"]
    assert not parsed.parse_metrics.get("statement_validation_failed")
    assert not parsed.parse_metrics.get("document_end")
    assert parsed.document_parts[-1]["occurrences"][0]["date"] == LATER.day
    assert parsed.document_parts[-1]["occurrences"][0]["line"] == ledger.excluded_rows[0].source_line


@pytest.mark.parametrize("cells", [
    {(10, 0): ""}, {(10, 0): "05/03/2032"}, {(9, 0): "04/03/2032"}, {(9, 5): "20,01"},
    {(10, 3): "6,0?"}, {(12, 4): "+2,00"}, {(11, 2): "02?1"}, {(12, 5): ""},
    {(13, 0): "08/03/2032"}, {(8, 4): "Débito (USD)"}, {(8, 4): "Débito"},
])
def test_uncertain_crossing_is_held(cells):
    rows = book(cells=cells)
    if cells.get((13, 0)):
        rows.insert(-1, ("15/03/2032", "MOVIMENTO", "0012", "1,00", "", "28,00"))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(pdf(rows))


@pytest.mark.parametrize("label", ["Conta Poupança", "PAGAMENTOS A EFETIVAR", "Moeda: USD", "C / C: 11223-0",
                                   "Valores em dólares (USD)",
                                   "Conta Corrente nº 00977-2", "Ag: 4321 | CC: 00977-2", "A CONFIRMAR"])
@pytest.mark.parametrize("before", [True, False])
def test_new_scope_must_not_inherit_an_open_day(label, before):
    rows = book()
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(pdf(rows[:11], [*([label, HEADER] if before else [HEADER, label]), *rows[11:]]))


@pytest.mark.parametrize("change_cells", [
    {(4, 3): "7,99"}, {(6, 3): "8,01"}, {(11, 5): "24,01"}, {(14, 5): "27,01"},
    {(14, 3): "11,01", (14, 4): "-4,01"},
])
def test_printed_disagreement_preserves_legible_entries_without_global_validation(change_cells):
    result = parse_pdf_transactions(pdf(book(cells=change_cells)))
    assert [cents(r.amount) for r in result.transactions] == [799 if (4, 3) in change_cells else 800, -300, 600, -200, -200]
    assert result.parse_metrics["statement_validation_failed"]
    assert result.parse_metrics["balance_bounds_unavailable"]
    assert not result.parse_metrics["financial_controls_validated"]


@pytest.mark.parametrize("label", ["C / C: 11223-0", "Cta. Corrente: 11223-0", "C.C. 23459-0", "PAGAMENTOS A COMPENSAR",
                                   "LANÇAMENTOS NÃO LIQUIDADOS", "PAGAMENTOS EM ANÁLISE", "OUTRA SEÇÃO"])
@pytest.mark.parametrize("split", [False, True])
def test_detached_scope_label_is_not_a_wrapped_history(label, split):
    rows = book()
    extra = ("", label, "", "", "", "")
    pages = (rows[:11], [HEADER, extra, *rows[11:]]) if split else ([*rows[:10], extra, *rows[10:]],)
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(pdf(*pages))


@pytest.mark.parametrize("suffix", [" | CC: 9999-1", " AGENDADOS"])
def test_heading_must_end_at_the_last_column(suffix):
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(pdf(book(cells={(8, 5): HEADER[5] + suffix})))


def test_first_wrapped_history_can_start_above_the_amount():
    page, = positioned([book()])
    page.append((99, 616, "DETALHE"))
    assert parse_pdf_transactions(positioned_pdf([page])).transactions[2].description == "DETALHE CREDITO PONTE"


def test_detached_balance_in_internal_table_is_still_a_control():
    rows = book(end="15/03/2032", cells={(11, 5): ""})
    rows.insert(12, ("", "", "", "", "", "24,00"))
    result = parse_pdf_transactions(pdf(rows))
    assert len(result.transactions) == 6
    assert cents(result.canonical_transactions[3].running_balance) == 2400


def test_paginated_account_narrative_and_inherited_exclusion():
    rows = book(cells={(10, 1): "PIX MESMO TITULAR", (14, 3): "16,00", (14, 5): "32,00"})
    rows.insert(14, ("", "VENDA CAMPO", "0030", "5,00", "", "32,00"))
    result = parse_pdf_transactions(pdf(rows[:11], [HEADER, *rows[11:]]))
    assert result.transactions[2].description == "PIX MESMO TITULAR"
    assert [r["date"] for r in result.document_parts[-1]["occurrences"]] == [LATER.day] * 2
    assert "2 lançamentos posteriores" in result.document_parts[-1]["scope_notice"]


@pytest.mark.parametrize("end,expected", [("08/03/2032", 2), ("09/03/2032", 5), ("12/03/2032", 6)])
def test_moving_only_the_period_end_changes_selection(end, expected):
    result = parse_pdf_transactions(pdf(book(end=end)))
    assert len(result.transactions) == expected


@pytest.mark.parametrize("end,count", [("08/03/2032", 4), ("09/03/2032", 7), ("12/03/2032", 8)])
def test_currency_proof_precedes_selection_of_any_additional_table(end, count):
    def april(text):
        return text.replace("03/2032", "04/2032").replace("29/02/2032", "31/03/2032")

    month = [april(row) if isinstance(row, str) else tuple(map(april, row)) for row in book(end=end)]
    march = book()[:7]
    result = parse_pdf_transactions(pdf(march, month))
    assert len(result.transactions) == count
    assert [entry["page"] for part in result.document_parts if not part["included_in_statement"]
            for entry in part["occurrences"]] == [2] * (8 - count)
    march[2] = tuple(cell.replace("R$", "USD") for cell in HEADER)
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(pdf(march, month))


@pytest.mark.parametrize("first_mixed", [True, False])
def test_new_month_keeps_its_own_cutoff_and_physical_pages(first_mixed):
    def next_month(text):
        return text.replace("03/2032", "04/2032").replace("29/02/2032", "31/03/2032")

    april = [next_month(row) if isinstance(row, str) else tuple(map(next_month, row)) for row in book()]
    result = parse_pdf_transactions(pdf(book() if first_mixed else book()[:7], april))
    assert len(result.transactions) == (10 if first_mixed else 7)
    assert not result.parse_metrics["financial_controls_validated"]
    assert result.parse_metrics["statement_row_coverage_rate"] < 1
    assert [(p["pages"], p["occurrences"][0]["page"]) for p in result.document_parts
            if not p["included_in_statement"]] == ([([1], 1)] if first_mixed else []) + [([2], 2)]
    for unit in ("USD", "EUR", ""):
        other = tuple(cell.replace("R$", unit) for cell in HEADER)
        march = book()[:7]
        march[2] = other
        with pytest.raises(PdfFinancialValidationError):
            parse_pdf_transactions(pdf(march, april))
        with pytest.raises(PdfFinancialValidationError):
            parse_pdf_transactions(pdf(book(), [*april[:2], other, *april[3:7]]))
    april[1] = april[1].replace("00976-1", "00978-4")
    with pytest.raises(UnsupportedDocumentContentError):
        parse_pdf_transactions(pdf(book(), april))


@pytest.mark.real_http
@pytest.mark.parametrize("pro", [False, True])
def test_period_downloads(tmp_path, pro):
    with review(tmp_path, pdf(book()), pro) as (initial, save, export, reopen):
        assert initial["review_guidance"]["category"] == "validation_incomplete"
        assert "1 lançamento posterior" in initial["document_parts"][-1]["scope_notice"]
        first = initial["preview_transactions"][0]

        def check(facts):
            state = reopen()
            assert state["document_parts"] == initial["document_parts"]
            assert state["opening_balance"] is state["closing_balance"] is None
            assert state["pdf_processing_metrics"]["export_recommendation"] == "review_recommended"
            for rows in (state["preview_transactions"], state["report_transactions"], export("csv")):
                assert [(r["date"], cents(r["amount"]), r["description"], r["document_number"]) for r in rows] == [
                    (f.day, f.cents, f.memo, f.ref) for f in facts]
            xlsx = export("xlsx")
            assert [r[1] for r in xlsx["Resumo"][1:3]] == [None, None]
            assert [(r[1], cents(r[2] or 0) - cents(r[3] or 0), r[5]) for r in xlsx["Conversao"][1:]] == [
                (f.memo, f.cents, f.ref) for f in facts]
            ofx = export("ofx")
            assert not any(ofx[k] for k in ("DTSTART", "DTEND", "BALAMT", "DTASOF"))
            assert ofx["ACCTID"] == ["009761"] and ofx["CURDEF"] == ["BRL"]
            assert ofx["MEMO"] == [f.memo for f in facts]
            assert [cents(v) for v in ofx["TRNAMT"]] == [f.cents for f in facts]
            assert [v[:8] for v in ofx["DTPOSTED"]] == [f.day.replace("-", "") for f in facts]
            assert len(set(ofx["FITID"])) == len(facts)
            return ofx

        original = check(PRIMARY + RECENT)
        save([change(first, credit=8.01, description="VENDA REVISTA")])
        edited = check((replace(PRIMARY[0], memo="VENDA REVISTA", cents=801), PRIMARY[1], *RECENT))
        assert edited["FITID"][0] != original["FITID"][0]
        assert edited["FITID"][1:] == original["FITID"][1:]
        save([change(first, credit=8, action="restore")])
        assert check(PRIMARY + RECENT) == original
