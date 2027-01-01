"""A printed monthly heading, an optional origin and two distinct monetary columns."""
from dataclasses import replace

import pytest

from app.application.document_extraction_models import ExtractedLine, ExtractedPage, RawDocumentExtraction
from app.application.errors import InvalidFileContentError
from app.application.pdf_parser import _parse_scanned_pdf_with_textract_text_pages as read
from tests.h3_finance.clocks import CLOCKS, clock


def grid(month="FEVEREIRO/2032", day="29/02", account="00351-4"):
    return [
        ("Agência:", "Conta:", "Nome:", "", ""),
        ("0080", account, "OFICINA FICTÍCIA", month, "000019"),
        ("Data", "Histórico de Lançamentos", "Orig", "Valor (R$)", "Saldo (R$)"),
        (day, "SALDO INICIAL", "", "", "80,00"),
        (day, "SALDO APLIC AUT MAIS", "", "", "451,00"),
        (day, "REMESSA 09/11", "0003", "17,50 -", ""),
        (day, "REMESSA 09/11", "0003", "17,50 -", "45,00"),
        (day, "RES APLIC AUT MAIS", "", "35,00", "80,00"),
        (day, "SALDO FINAL", "", "", "80,00"),
    ]


def source(*grids, order="rows"):
    pages = []
    for p, rows in enumerate(grids, 1):
        lines = []
        for i, row in enumerate(rows):
            for j, value in enumerate(row):
                if not value:
                    continue
                x = (.04, .16, .47, .68, .87)[j]
                chunks = value.split() if value.endswith(" -") else [value]
                for k, part in enumerate(chunks):
                    index = len(lines) + 1
                    box = dict(left=x + k * .075, top=.04 + .035 * i, width=.01 if k else min(.22, .009 * len(part)),
                               height=.013)
                    lines.append(ExtractedLine(f"{p}-{index}", p, index, part, bbox=box))
        if order == "columns":
            lines.sort(key=lambda line: line.bbox["left"])
        if order == "reverse":
            lines.reverse()
        pages.append(ExtractedPage(p, [replace(line, line_index=i) for i, line in enumerate(lines, 1)]))
    return RawDocumentExtraction("aws_textract", "fiction", pages, {})


@pytest.mark.parametrize("order", ["rows", "columns", "reverse"])
@pytest.mark.parametrize("instant", range(len(CLOCKS)))
def test_monthly_grid_preserves_each_occurrence(order, instant):
    with clock(instant):
        result = read(source(grid(), order=order))
    rows = result.canonical_transactions
    assert [(r.date, r.description, r.amount, r.running_balance, r.external_reference_id) for r in rows] == [
        ("2032-02-29", "REMESSA 09/11", -17.5, None, None),
        ("2032-02-29", "REMESSA 09/11", -17.5, 45, None),
        ("2032-02-29", "RES APLIC AUT MAIS", 35, 80, None),
    ]
    assert len({r.source_line for r in rows}) == 3
    assert all(r.source_page == 1 and r.source_regions for r in rows)
    assert all(r.confirmed_posting for r in result.transactions)
    assert result.parse_metrics["verified_opening_balance"] == result.parse_metrics["verified_closing_balance"] == 80
    assert result.parse_metrics["financial_controls_validated"] == 1


def test_distinct_printed_months_cross_new_year():
    pages = source(grid("DEZ/2031", "31/12"), grid("JANEIRO/2032", "02/01"), order="columns")
    result = read(pages)
    assert [(r.date, r.source_page) for r in result.canonical_transactions] == [
        *(("2031-12-31", 1) for _ in range(3)), *(("2032-01-02", 2) for _ in range(3))
    ]


@pytest.mark.parametrize("header", ["", "EMISSÃO FEVEREIRO/2032", "MARÇO/2032", "FEV/2032 FEV/2033", "FEV/2031"])
def test_no_clock_or_administrative_fallback(header):
    with pytest.raises(InvalidFileContentError):
        read(source(grid(header)))


@pytest.mark.parametrize("row, col, value", [
    (5, 3, "17,50 - +"), (5, 3, ""), (5, 0, ""), (5, 3, "17,501"), (5, 3, "17,50 12,00"),
    (5, 1, "PAGAMENTO AGENDADO"), (5, 2, "17,50"), (4, 3, "90,00"),
])
def test_uncertain_cell_cannot_publish_partial_ledger(row, col, value):
    rows = grid()
    fields = list(rows[row])
    fields[col] = value
    rows[row] = tuple(fields)
    with pytest.raises(InvalidFileContentError):
        read(source(rows))


def test_account_boundary_does_not_inherit_month_or_balance():
    with pytest.raises(InvalidFileContentError):
        read(source(grid(), grid(account="99220-8")))


@pytest.mark.parametrize("marker", ["IMPRESSO EM", "EMITIDO EM", "GERADO EM", "VENCIMENTO"])
def test_administrative_month_beside_holder_is_not_the_period(marker):
    rows = grid()
    rows[1] = (*rows[1][:2], "LUA " + marker, *rows[1][3:])
    with pytest.raises(InvalidFileContentError):
        read(source(rows))


def test_orphan_word_can_be_a_minus_or_an_unread_pair():
    from app.application.document_extraction_models import ExtractedWord

    data = source(grid())
    page = data.pages[0]
    orphan = ExtractedWord("orphan", 1, 1, "-", bbox=dict(left=.78, top=.285, width=.01, height=.01))
    with pytest.raises(InvalidFileContentError):
        read(replace(data, pages=[replace(page, words=[orphan])]))


def test_sign_across_column_boundary_is_not_a_negative_balance():
    data = source(grid())
    page = data.pages[0]
    shifted = [replace(line, bbox={**line.bbox, "left": .737 if line.text == "17,50" else .781})
               if line.text in ("17,50", "-") else line for line in page.lines]
    with pytest.raises(InvalidFileContentError):
        read(replace(data, pages=[replace(page, lines=shifted)]))


def test_local_resegmentation_cannot_drop_offsetting_rows():
    from app.application.pdf_ocr import PositionedOcrPages
    from app.application.pdf_parser import _parse_ocr_text_pages

    data = source(grid())
    original = "\n".join(line.text for line in data.pages[0].lines)
    pages = PositionedOcrPages([original + "\n29/02 A 11,00\n29/02 B 11,00-"], data)
    with pytest.raises(InvalidFileContentError):
        _parse_ocr_text_pages(pages)


def test_other_statement_cannot_be_routed_by_origin_in_memo():
    from app.application.parsers.pdf.history_grid import has_history_grid

    assert not has_history_grid("Agência Conta Nome\nLançamentos\nData Histórico Valor Saldo\n"
                                "01/06/2039 PIX RECEBIDO ORIGEM LOJA +12,00")


@pytest.mark.parametrize("role", ["Origem", "Documento"])
@pytest.mark.parametrize("mode", ["analysis", "text"])
def test_monthly_title_to_preview_by_occurrence(role, mode):
    from tests.h3_finance.oracle import Document, Fact, judge
    from tests.h3_finance.reader import observe

    rows = grid()
    rows[:2] = [(s,) for s in ("Itaú", "Extrato mensal de conta corrente", "Agência: 0080 Conta: 00351-4",
                               "Emitido em 05/01/2033", "Fevereiro / 2032")]
    rows[5] = (*rows[5][:2], role, *rows[5][3:])
    rows.insert(9, rows[5])
    lines = source(rows, order="columns").pages[0].lines
    blocks = [dict(BlockType="LINE", Page=1, Id=line.id, Text=line.text, Confidence=99,
                   Geometry={"BoundingBox": {k.title(): v for k, v in line.bbox.items()}}) for line in lines]
    ref = "0003" if role == "Documento" else ""
    facts = (Fact("2032-02-29", -1750, "REMESSA 09/11", ref),) * 2 + (
        Fact("2032-02-29", 3500, "RES APLIC AUT MAIS"),)
    doc = Document(facts, frozenset({"PF13", "PF20"}), (mode, blocks), account="00351-4", opening=8000)
    out = observe("ocr", doc.rows)
    assert judge(doc, out).ok
    assert out.bank[1] == "0080" and out.closing == 8000


def test_amount_disagreement_never_certifies_the_ledger():
    rows = grid()
    rows[-1] = (*rows[-1][:-1], "80,01")
    result = read(source(rows))
    assert len(result.transactions) == 3
    assert result.parse_metrics["export_recommendation"] == "review_recommended"
    assert not result.parse_metrics["financial_controls_validated"]
    assert "ledger_amount" not in result.parse_metrics


@pytest.mark.parametrize("index, day", [(3, "24/02"), (-1, "18/02")])
def test_bounds_conflicting_with_posting_dates(index, day):
    rows = grid("FEV/2032", "20/02")
    rows[index] = (day, *rows[index][1:])
    with pytest.raises(InvalidFileContentError):
        read(source(rows))


@pytest.mark.parametrize("before, after", [
    ("17,50 -", "-17,50"), ("00351-4", "00361-4"), ("29/02", "28/02"),
    ("17,50 -", "17,50"), ("35,00", "34,00"),
])
def test_local_ocr_conflicting_observations(before, after):
    from app.application.parsers.pdf.history_grid import corroborate_local

    data = source(grid())
    original = "\n".join(line.text for line in data.pages[0].lines).replace("17,50\n-", "17,50 -")
    corroborate_local([original], data)
    with pytest.raises(InvalidFileContentError):
        corroborate_local([original.replace(before, after, 1)], data)


def test_primary_column_with_damaged_separator_requires_matching_day_and_month():
    from app.application.parsers.pdf.history_grid import corroborate_local

    data = source(grid())
    # The first pass reads the date column separately, then the value/balance pairs together.
    lines = sorted(data.pages[0].lines, key=lambda line: min(.68, line.bbox["left"]))
    original = "\n".join(line.text for line in lines)
    corroborate_local([original.replace("29/02", "29102", 1)], data)
    with pytest.raises(InvalidFileContentError):
        corroborate_local([original.replace("29/02", "28102", 1)], data)


def test_origin_cannot_replace_header_agency():
    from app.application.parsers.pdf.history_grid import corroborate_local

    data = source(grid())
    original = "\n".join(line.text for line in data.pages[0].lines)
    swapped = original.replace("0003", "0080", 1).replace("0080", "0003", 1)
    with pytest.raises(InvalidFileContentError):
        corroborate_local([swapped], data)
    rows = grid()
    rows[1] = ("71", *rows[1][1:])
    with pytest.raises(InvalidFileContentError):
        read(source(rows))


@pytest.mark.parametrize("title", ["Extrato de conta corrente", "Extrato mensal de conta corrente"])
def test_account_title_keeps_its_own_period_and_negative_closing(title):
    rows = grid("ABRIL/2034", "11/04")
    rows[3:] = [
        ("01/04", "SALDO INICIAL", "", "", "10,00"),
        ("11/04", "COMPRA REF 02/10/2022", "0837", "16,25-", ""),
        ("30/04", "SALDO FINAL", "", "", "6,25-"),
    ]
    result = read(source([(title,), *rows], order="columns"))
    assert [(t.date, t.description, t.amount) for t in result.canonical_transactions] == [
        ("2034-04-11", "COMPRA REF 02/10/2022", -16.25)]
    assert result.parse_metrics["verified_closing_balance"] == -6.25


@pytest.mark.parametrize("title", ["Extrato de aplicações", "Extrato de conta poupança", "Emissão do extrato"])
def test_unrelated_title_cannot_authorize_a_current_account(title):
    with pytest.raises(InvalidFileContentError):
        read(source([(title,), *grid()]))


@pytest.mark.parametrize("x, valid", [(.767, True), (.770, False), (.772, False), (.779, False)])
def test_sign_crossing_a_divider_requires_unique_attachment(x, valid):
    data = source(grid())
    page = data.pages[0]
    # The middle between the two monetary labels is .775. The minus is .010 wide.
    moved = [replace(line, bbox={**line.bbox, "left": .719 if line.text == "17,50" else x})
             if line.text in ("17,50", "-") else line for line in page.lines]
    data = replace(data, pages=[replace(page, lines=moved)])
    if valid:
        assert [r.amount for r in read(data).canonical_transactions] == [-17.5, -17.5, 35]
    else:
        with pytest.raises(InvalidFileContentError):
            read(data)


@pytest.mark.parametrize("neighbor", ["amount", "balance"])
def test_protruding_sign_needs_a_close_amount_and_a_distant_balance(neighbor):
    data = source(grid())
    page = data.pages[0]
    positions = {"17,50": .703 if neighbor == "amount" else .719, "-": .767}
    if neighbor == "balance":
        positions["45,00"] = .789
    lines = [replace(line, bbox={**line.bbox, "left": positions[line.text]})
             if line.text in positions else line for line in page.lines]
    with pytest.raises(InvalidFileContentError):
        read(replace(data, pages=[replace(page, lines=lines)]))


@pytest.mark.parametrize("footer", [False, True])
@pytest.mark.parametrize("title", ["Extrato da conta", "Extrato mensal", ""])
def test_wide_titles_and_issue_outside_the_ledger(footer, title):
    rows = grid()
    issue = "Emissão 03/03/2033 09:40"
    if not footer:
        rows.insert(0, (issue,))
    else:
        rows.append((issue,))
    if title:
        rows.insert(0, (title,))
    data = source(rows, order="columns")
    page = data.pages[0]
    # These headings and their cells extend beyond the midpoint of the starts.
    widths = {"Data": .066, "29/02": .069, "Valor (R$)": .110}
    lines = []
    for line in page.lines:
        box = dict(line.bbox)
        if line.text in widths:
            box["width"] = widths[line.text]
        if line.text in ("17,50", "-", "35,00"):
            box["left"] = {"17,50": .727, "-": .780, "35,00": .745}[line.text]
        lines.append(replace(line, bbox=box))
    out = read(replace(data, pages=[replace(page, lines=lines)]))
    assert [(r.date, r.amount) for r in out.canonical_transactions] == [
        ("2032-02-29", -17.5), ("2032-02-29", -17.5), ("2032-02-29", 35)]


@pytest.mark.parametrize("suffix", ["02/03/2033", "02/03/2033 11:37"])
def test_emission_never_supplies_a_missing_period(suffix):
    with pytest.raises(InvalidFileContentError):
        read(source([("Emissão " + suffix,), *grid(month="")]))


def test_position_after_closing_must_be_distinct_from_a_later_posting():
    rows = grid()
    assert len(read(source([*rows, rows[4]])).canonical_transactions) == 3
    for tail in (rows[5], ("Emissão 03/03/2033 PIX 50,00",), ("29/02", "SALDO APLIC AUT MAIS", "", "1,00", "")):
        with pytest.raises(InvalidFileContentError):
            read(source([*rows, tail]))


def test_split_history_heading_in_reverse_order():
    data = source(grid(), order="reverse")
    page = data.pages[0]
    lines = []
    for line in page.lines:
        if line.text.startswith("Histórico"):
            lines.append(replace(line, id="title-end", text="Lançamentos", bbox={**line.bbox, "left": .29, "width": .11}))
            line = replace(line, text="Histórico de", bbox={**line.bbox, "width": .12})
        lines.append(line)
    lines = [replace(line, line_index=i) for i, line in enumerate(lines, 1)]
    result = read(replace(data, pages=[replace(page, lines=lines)]))
    assert [r.amount for r in result.canonical_transactions] == [-17.5, -17.5, 35]


@pytest.mark.parametrize("month", ["FEVEREIRO/2032", "MARÇO/2032"])
@pytest.mark.parametrize("only", ["footer", "heading", "position"])
def test_later_page_must_not_borrow_prior_closure(month, only):
    second = grid(month, "01/03" if month.startswith("MAR") else "29/02")
    tail = {"footer": ("Emissão 07/04/2032 15:30",), "heading": second[2], "position": second[4]}[only]
    with pytest.raises(InvalidFileContentError):
        read(source(grid(), [*second[:3], tail]))


def test_same_account_may_finish_on_continuation_page_with_issue_footer():
    rows = grid()
    result = read(source(rows[:-1], [*rows[:3], rows[-1], ("Emissão 01/03/2032",)]))
    assert len(result.canonical_transactions) == 3
    assert result.parse_metrics["verified_closing_balance"] == 80


def test_local_date_column_excludes_only_the_issue_footer():
    from app.application.parsers.pdf.history_grid import corroborate_local, parse_history_grid

    data = source([*grid(), ("Emitido em 15/03/2032 14:30",)])
    lines = sorted(data.pages[0].lines, key=lambda line: min(.68, line.bbox["left"]))
    text = "\n".join(line.text for line in lines)
    corroborate_local([text], data)
    assert len(parse_history_grid(data).rows) == 3
    with pytest.raises(InvalidFileContentError):
        corroborate_local([text.replace("29/02", "28/02", 1)], data)
