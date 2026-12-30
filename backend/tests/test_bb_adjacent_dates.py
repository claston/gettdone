from dataclasses import replace

import pytest

from app.application.errors import PdfFinancialValidationError
from app.application.parsers.pdf.bb_cash_ocr import parse_bb_cash_ocr
from app.application.parsers.pdf.statement_review import statement_review_scope
from tests.test_nov10_priority_recovery import bb_paired_dates_cells
from tests.test_sicoob_channel_pending import source_pages


def ledger(*, x=.155, shift=0, fault=""):
    cells = [(text, left, y) for text,left,y in bb_paired_dates_cells() if text != "01/10/2026 30/09/2026"]
    cells += [("01/10/2026", .08, .22), ("30/09/2026", x, .22+shift)]
    if fault != "unlabelled":
        cells += [("Balancete", .08, .115), ("Movimento", x, .115)]
    if fault == "third":
        cells.append(("29/09/2026", x+.003, .22))
    if fault == "missing":
        cells.remove(("01/10/2026", .08, .22))
    if fault == "heading":
        cells.append(("Movimento", x+.02, .115))
    if fault == "collision":
        cells += [("27/09/2026", .208, .22)]
    if fault.startswith("movement:"):
        cells.append((fault.removeprefix("movement:"), x, .26))
    if fault == "control":
        cells.append(("29/09/2026", x, .20))
    return source_pages([cells])


@pytest.mark.parametrize("x,shift", [(.155,0), (.162,-.001), (.169,.001), (.17,0)])
def test_adjacent_printed_date_headings_keep_movement_and_reference(x, shift):
    source = ledger(x=x, shift=shift)
    statement = parse_bb_cash_ocr(source)
    assert [r.transaction.date for r in statement.rows] == ["2026-09-30", "2026-10-01"]
    assert [r.transaction.amount for r in statement.rows] == [-20,20]
    assert [r.external_reference_id for r in statement.rows] == ["1001","1002"]
    lines = [line for line in source.pages[0].lines if line.bbox["left"] < .2 and abs(line.bbox["top"]-.22)<.003]
    assert len(lines) == 2 and all((1,line.line_index) in statement.rows[0].source_line_refs for line in lines)


@pytest.mark.parametrize("fault", ["unlabelled", "third", "missing", "heading", "collision", "control"])
def test_ambiguous_secondary_date_is_not_a_second_posting_or_silently_ignored(fault):
    with statement_review_scope(), pytest.raises(PdfFinancialValidationError):
        parse_bb_cash_ocr(ledger(fault=fault))


@pytest.mark.parametrize("token,closing,accept", [
    ("1.020.00 D", "100,00 C", True), ("1.020.00 D", "110,00 C", False),
    ("10.20.00 D", "100,00 C", False), ("1.020.00", "100,00 C", False),
])
def test_repeated_separator_needs_valid_groups_sign_and_independent_control(token,closing,accept):
    sample = ledger()
    page = sample.pages[0]
    replacements = {"20,00 D": token, "20,00 C": "1.020,00 C"}
    lines = [replace(c, text=closing if c.bbox["top"] == .32 and c.text == "100,00 C"
                     else replacements.get(c.text,c.text)) for c in page.lines]
    source = replace(sample, pages=[replace(page, lines=lines)])
    if not accept:
        with statement_review_scope(), pytest.raises(PdfFinancialValidationError):
            parse_bb_cash_ocr(source)
        return
    r = parse_bb_cash_ocr(source)
    assert [t.transaction.amount for t in r.rows] == [-1020,1020]
    assert "ocr_decimal_separator_recovered" in r.rows[0].warnings
    assert r.rows[0].external_reference_id == "1001"


@pytest.mark.parametrize("text", ["02/1O/2026", "02/10/", "02 / 10 / 2026", "02/10/2026 03/10/2026",
                                  "02/10/2026 0000 D", "02/10/2026 0000"])
def test_an_unresolved_movement_cell_never_falls_back_to_a_book_date(text):
    with statement_review_scope(), pytest.raises(PdfFinancialValidationError):
        parse_bb_cash_ocr(ledger(fault="movement:" + text))


def test_small_drift_in_a_single_book_column_does_not_create_movement_dates():
    cells = [(t, .128 if y < .25 else .132, y) if x == .08 else (t,x,y) for t,x,y in bb_paired_dates_cells()]
    rows = parse_bb_cash_ocr(source_pages([cells])).rows
    assert [r.transaction.date for r in rows] == ["2026-09-30", "2026-10-01"]


def test_repeated_browser_stamp_does_not_extend_the_last_description():
    first = [cell for cell in bb_paired_dates_cells() if cell[2] <= .22]
    first += [("31/10/2026, 17:44", .03, .01), ("Banco do Brasil", .47, .01)]
    rest = [(t,x,round(y-.16,3)) for t,x,y in bb_paired_dates_cells() if y > .22]
    rest += [("31/10/2026, 17:44", .03, .08), ("Banco do Brasil", .47, .08),
             ("Complemento real", .35, .089)]
    r = parse_bb_cash_ocr(source_pages([first,rest]))
    assert r.rows[0].transaction.description == "Pagamento de Boleto Complemento real"


@pytest.mark.parametrize("extra", ["", "7777-2", "Conta corrente", "Nome 98765-3"])
def test_wrapped_period_and_separate_account_holder_do_not_supply_a_second_identity(extra):
    from app.application.parsers.pdf.bb_cash_ocr import labelled_header

    head = [("Cliente Conta atual", .08, .02), ("Agência", .08, .04), ("0167-8", .20, .04),
            ("Conta corrente", .08, .06), ("00012-3", .20, .06), ("Empresa Exemplo", .29, .06),
            ("Período do", .08, .073), ("Extrato", .08, .083), ("09/2026", .20, .078),
            ("Documento", .62, .13)]
    if extra:
        head.append((extra, .39, .06))
    data = labelled_header(source_pages([head]))
    if extra:
        assert "bank_branch" not in data and "account_number" not in data
    else:
        assert data["bank_branch"] == "0167-8" and data["account_number"] == "00012-3"
        assert data["period"] == ("2026-09-01", "2026-09-30")


def test_no_date_is_transferred_between_nearby_book_rows():
    with statement_review_scope(), pytest.raises(PdfFinancialValidationError):
        parse_bb_cash_ocr(ledger(shift=.013))


def test_amount_and_reference_review_are_separate_from_printed_dates():
    sample = ledger()
    page = sample.pages[0]
    lines = [replace(c, confidence=62) if c.text in ("1001","20,00 D") else c for c in page.lines]
    result = parse_bb_cash_ocr(replace(sample, pages=[replace(page,lines=lines)]))
    assert "ocr_amount_confidence_unconfirmed" in result.rows[0].warnings
    assert "ocr_reference_confidence_unconfirmed" in result.rows[0].warnings
    assert not result.rows[1].warnings
