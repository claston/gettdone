"""Printing changes presentation only. The ledger is specified before PDF rendering."""
import pytest

from app.application.errors import PdfFinancialValidationError
from app.application.normalization.pdf_row_match_rules import match_tabular_date_prefix
from app.application.pdf_parser import parse_pdf_transactions
from tests.fixtures.positioned_cash_statements import positioned_pdf

STAMP = "21/11/2034, 09:37 Relatório"
HEADER = "Data Histórico Valor Saldo"
ROWS = ("13/11/2034 VENDA LIMA 082 +47,63 112,08", "14/11/2034 COMPRA SOL 082 -8,16",
        "14/11/2034 COMPRA SOL 082 -8,16 95,76")
EXPECTED = [("2034-11-13", "VENDA LIMA 082", 4763), ("2034-11-14", "COMPRA SOL 082", -816),
            ("2034-11-14", "COMPRA SOL 082", -816)]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def sheet(rows, *, stamp=None, top=True, footer="about:blank 1/1", first=False):
    cells = [(42, 710, "Extrato de conta corrente"), (42, 687, HEADER)]
    cells.extend((42, 655 - 18 * i, row) for i, row in enumerate(rows))
    if stamp:
        cells.insert(0 if first else len(cells), (32, 781 if top else 450, stamp))
    if footer:
        cells.append((32, 25, footer))
    return cells


def read(*pages):
    return parse_pdf_transactions(positioned_pdf(pages))


def facts(result):
    return [(r.date, r.description, round(r.amount * 100)) for r in result.transactions]


@pytest.mark.parametrize("day", ["21/11/2034", "11/02/2033", "01-10-2032", "09.09.2031"])
def test_comma_does_not_split_a_year(day):
    match = match_tabular_date_prefix(day + ", 13:52 COMPRA -8,16")
    assert match and (match["date"], match["rest"]) == (day, "13:52 COMPRA -8,16")


@pytest.mark.parametrize("tail", ["PIX -8,16", "786 REMESSA -8,16", ";TARIFA -8,16"])
def test_glued_text_cannot_take_the_last_digit_of_the_month_or_year(tail):
    match = match_tabular_date_prefix("21/11/2034" + tail)
    assert match and (match["date"], match["rest"]) == ("21/11/2034", tail)
    assert match_tabular_date_prefix("21/11/2034") is None


@pytest.mark.parametrize("first,split", [(False, False), (True, False), (False, True), (True, True)])
def test_print_headers_preserve_sparse_positions_and_repeated_postings(first, split):
    def ledger(stamp):
        chunks = [ROWS[:1], ROWS[1:]] if split else [ROWS]
        return read(*(sheet(rows, stamp=stamp, first=first, footer=f"about:blank {i}/{len(chunks)}")
                      for i, rows in enumerate(chunks, 1)))

    base, printed = ledger(None), ledger(STAMP)
    assert facts(printed) == facts(base) == EXPECTED
    for result in (base, printed):
        assert [r.running_balance for r in result.canonical_transactions] == [112.08, None, 95.76]
        assert [r.source_page for r in result.canonical_transactions] == ([1, 2, 2] if split else [1] * 3)


@pytest.mark.parametrize("separator", [" ", ", "])
def test_timed_payment_and_printing_in_memo_are_cash(separator):
    payment = "15/11/2034" + separator + "09:37 SERVICO DE IMPRESSAO -7,54"
    result = read(sheet((*ROWS, payment), stamp=STAMP))
    assert facts(result) == [*EXPECTED, ("2034-11-15", "09:37 SERVICO DE IMPRESSAO", -754)]


@pytest.mark.parametrize("tail", [
    ("15/11/2034 COMPRA",),
    ("15/11/2034 09:37 TARIFA",),
    ("15/11/2034, 09:37 PIX",),
    ("15/11/2034 SALDO FINAL 95,76", "16/11/2034 COMPRA"),
    ("15/11/2034", "TRANSFERENCIA"),
])
def test_real_unfinished_posting_still_blocks_the_whole_book(tail):
    with pytest.raises(PdfFinancialValidationError):
        read(sheet((*ROWS, *tail), stamp=STAMP))


@pytest.mark.parametrize("options", [{"top": False}, {"footer": None}, {"footer": "about:blank 2/2"},
                                     {"footer": "1/1"}, {"footer": "about:blank 1/2"}])
def test_ambiguous_date_in_flow_or_without_matching_pagination_is_not_discarded(options):
    with pytest.raises(PdfFinancialValidationError):
        read(sheet(ROWS, stamp=STAMP, **options))


def column_page(head, second, printed):
    rows = [("Data", "Histórico", *head), ("02/04/2025", "REMESSA", "", "20,10"),
            ("03/04/2025", "PIX", *second)]
    cells = [(30, 762, "Extrato de conta corrente")]
    for i, row in enumerate(rows):
        cells.extend((x, 730 - 24 * i, s) for x, s in zip((30, 120, 340, 435), row, strict=True) if s)
    if printed:
        cells.append((30, 781, STAMP))
    return [*cells, (30, 25, "about:blank 1/1")]


@pytest.mark.parametrize("printed", [False, True])
def test_lone_balance_cannot_replace_a_missing_value(printed):
    with pytest.raises(PdfFinancialValidationError):
        read(column_page(("Valor", "Saldo"), ("+9,00", "29,10"), printed))


def test_print_header_preserves_credit_and_debit_anchors():
    base, printed = (read(column_page(("Crédito", "Débito"), ("9,00", ""), flag)) for flag in (False, True))
    assert facts(base) == facts(printed) == [("2025-04-02", "REMESSA", -2010), ("2025-04-03", "PIX", 900)]


@pytest.mark.parametrize("first", [True, False])
def test_print_year_is_not_a_statement_year(first):
    rows = tuple(row.replace("/2034", "") for row in ROWS)
    with pytest.raises(PdfFinancialValidationError):
        read(sheet(rows, stamp=STAMP, first=first))
    dated = sheet(rows, stamp=STAMP, first=first)
    dated.insert(int(first), (42, 735, "Período: 11/2032"))
    assert [r.date for r in read(dated).transactions] == ["2032-11-13", "2032-11-14", "2032-11-14"]


def test_first_visual_line_of_continuation_is_not_necessarily_a_header():
    start = sheet(ROWS, footer="about:blank 1/2")

    def continuation(tail):
        return [(42, 625, "16/11/2034 COMPRA SOL 082 -8,16 87,60"),
                (42, 643, "15/11/2034, 09:37 PIX" + tail), (32, 25, "about:blank 2/2")]

    with pytest.raises(PdfFinancialValidationError):
        read(start, continuation(""))
    assert ("2034-11-15", "09:37 PIX", -799) in facts(read(start, continuation(" -7,99")))


def test_repeated_browser_title_above_a_continuation_and_wrapped_text():
    def ledger(stamp):
        first = sheet(ROWS, stamp=stamp, footer="about:blank 1/2")
        second = [(42, 715, "15/11/2034 COMPRA"), (42, 700, "SETOR SUL 082 -3,20 92,56")]
        if stamp:
            second.append((32, 781, stamp))
        return read(first, [*second, (32, 25, "about:blank 2/2")])

    assert facts(ledger("21/11/2034, 09:37 Oficina")) == facts(ledger(None)) == [
        *EXPECTED, ("2034-11-15", "COMPRA SETOR SUL 082", -320)]


@pytest.mark.parametrize("heading,title", [("Data Histórico  Valor  Saldo", STAMP), (HEADER, STAMP + " mensal")])
def test_printed_statement_with_spaced_columns_or_monthly_title(heading, title):
    for stamp in (None, title):
        cells = sheet(ROWS, stamp=stamp)
        cells[1] = (42, 687, heading)
        assert facts(read(cells)) == EXPECTED


@pytest.mark.parametrize("suffix", ["/NOV/2034", " / 11 / 2034"])
def test_explicit_year_needs_no_inference(suffix):
    rows = tuple(row.replace("/11/2034", suffix) for row in ROWS)
    assert facts(read(sheet(rows, stamp=STAMP))) == EXPECTED


@pytest.mark.parametrize("printed", [False, True])
def test_administrative_object_order_cannot_promote_a_balance_to_cash(printed):
    cells = column_page(("Valor", "Saldo"), ("+9,00", "29,10"), printed)
    cells.insert(1, (30, 773, "Relatório mensal"))
    with pytest.raises(PdfFinancialValidationError):
        read(cells)
