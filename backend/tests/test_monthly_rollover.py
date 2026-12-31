"""Opening days, physical sheets and calendar boundaries are separate evidence."""
from dataclasses import replace
from decimal import Decimal

import pytest

from app.application.errors import PdfFinancialValidationError
from app.application.parsers.pdf.bradesco_monthly_ocr import parse_bradesco_monthly
from app.application.parsers.pdf.statement_review import statement_review_scope
from tests.fixtures.monthly_rollover import BOOK, CLOSING, OPENING, extraction, graph
from tests.h3_finance.oracle import Fact
from tests.h3_finance.reader import observe


def signature(statement):
    return tuple((r.transaction.date, int(Decimal(str(r.transaction.amount)) * 100), r.transaction.description,
                  r.external_reference_id, r.source_page) for r in statement.rows)


@pytest.mark.parametrize("reverse", [False, True])
def test_monthly_graph_reaches_selection_and_preview_in_printed_order(reverse):
    expected = tuple(Fact(d, v, memo.replace("É", "E").replace("/", " "), ref) for d, v, memo, ref, _ in BOOK)
    result = observe("ocr", ("text", graph(reverse=reverse)))
    assert result.entries == result.parsed == expected
    assert result.pages == tuple(r[-1] for r in BOOK)
    assert (result.opening, result.closing, result.checks) == (OPENING, CLOSING, 2)
    assert result.validated and not result.balance_alerts


@pytest.mark.parametrize("dated", [False, True])
def test_only_an_undated_opening_can_precede_the_first_month(dated):
    blocks = tuple(b for b in graph(dated=dated, continuation=False)
                   if b["Page"] == 1 and b["Geometry"]["BoundingBox"]["Top"] not in (.14, .88))
    result = observe("ocr", ("text", blocks))
    if dated:
        assert result.blocked
    else:
        expected = tuple(Fact(d, v, memo.replace("É", "E").replace("/", " "), ref)
                         for d, v, memo, ref, _ in BOOK[:2])
        assert result.entries == result.parsed == expected
        assert result.validated and (result.opening, result.closing, result.checks) == (OPENING, 23400, 1)


@pytest.mark.parametrize("options", [{}, {"reverse": True}, {"dated": False}, {"continuation": False},
                                     {"scale": .84, "tilt": .012}, {"scale": 1.07, "tilt": -.009}])
def test_month_boundaries_do_not_truncate_cash_or_own_the_next_day(options):
    result = parse_bradesco_monthly(extraction(**options))
    assert signature(result) == BOOK
    assert (result.opening * 100, result.closing * 100) == (OPENING, CLOSING)
    assert result.printed_balance_checks == (3 if options.get("continuation") is False else 2)
    if options.get("continuation") is not False:
        assert {region.page for region in result.rows[1].source_regions} == {1, 2}
        assert set(result.rows[1].source_line_refs) & set(result.rows[2].source_line_refs)


@pytest.mark.parametrize("fault", ["account", "missing_month", "plausible", "opening", "pagination", "missing_day", "split"])
def test_no_carry_through_conflict_or_missing_evidence(fault):
    with statement_review_scope(), pytest.raises(PdfFinancialValidationError):
        parse_bradesco_monthly(extraction(fault=fault))


def test_arithmetic_review_changes_no_occurrence():
    with statement_review_scope() as warnings:
        result = parse_bradesco_monthly(extraction(fault="mismatch"))
    assert signature(result) == BOOK
    # The next interval starts from the changed printed checkpoint too.
    assert warnings == ["financial_validation_failed"] * 2
    assert result.printed_interval_discrepancies == 2


def test_low_confidence_on_continuation_stays_with_its_own_row():
    doc = extraction()
    words = doc.pages[1].words
    words[:] = [replace(w, confidence=60) if w.text == "LOJA" else w for w in words]
    result = parse_bradesco_monthly(doc)
    assert signature(result) == BOOK
    assert [i for i, row in enumerate(result.rows) if "ocr_description_confidence_unconfirmed" in row.warnings] == [1]


@pytest.mark.parametrize("extra", [
    (1, .23, (.23, "AGÊNCIA 5432 CONTA 555555-7")),
    (2, .31, (.23, "AGÊNCIA 5432 CONTA 555555-7")),
    (2, .28, (.40, "Janeiro/2034")),
])
def test_conflicting_context_even_after_the_first_heading(extra):
    with statement_review_scope(), pytest.raises(PdfFinancialValidationError):
        parse_bradesco_monthly(extraction(extra=[extra]))


@pytest.mark.parametrize("left", [.78, .72])
def test_lost_decimal_pair_cannot_hide_in_the_previous_description(left):
    def pair(separator):
        return extraction(extra=[
            (2, .116, (.23, "TAXA"), (.53, "6100101"), (left, "12" + separator + "00-")),
            (2, .133, (.23, "DEVOLUÇÃO"), (.53, "6100102"), (left, "12" + separator + "00")),
        ])

    valid = signature(parse_bradesco_monthly(pair(",")))
    assert valid[:2] + valid[4:] == BOOK
    assert [r[1] for r in valid[2:4]] == [-1200, 1200]
    with statement_review_scope(), pytest.raises(PdfFinancialValidationError):
        parse_bradesco_monthly(pair(" "))


@pytest.mark.parametrize("token", ["30", "Janeiro/2033", "14,00-"])
def test_critical_word_cannot_hide_behind_confident_line(token):
    doc = extraction()
    for page in doc.pages:
        page.words[:] = [replace(w, confidence=52) if w.text == token else w for w in page.words]
    with statement_review_scope(), pytest.raises(PdfFinancialValidationError):
        parse_bradesco_monthly(doc)


def test_merged_reference_is_not_a_memo_warning():
    doc = extraction()
    words = doc.pages[0].words
    words[:] = [replace(w, confidence=50) if w.text == "5012346" else w for w in words]
    assert parse_bradesco_monthly(doc).rows[1].warnings == ["ocr_reference_confidence_unconfirmed"]


@pytest.mark.parametrize("sign", ["-", "−", "–", "—", "D", "("])
def test_detached_direction_cannot_be_lost_on_both_posting_and_control(sign):
    doc = extraction(extra=[(1, .40, (.85, sign)), (1, .49, (.85, sign))], continuation=False)
    page = doc.pages[0]
    changes = {"210,00": "38,00-", "14,00-": "14,00", "234,00": "14,00"}
    for cells in (page.lines, page.words):
        cells[:] = [replace(c, text=changes.get(c.text, c.text)) for c in cells]
    with statement_review_scope(), pytest.raises(PdfFinancialValidationError):
        parse_bradesco_monthly(replace(doc, pages=[page]))


def test_date_and_dotted_account_above_heading_are_not_values():
    doc = extraction(extra=[(1, .055, (.78, "12.02.2033")), (1, .10, (.78, "123.456-9"))])
    assert signature(parse_bradesco_monthly(doc)) == BOOK


def test_calendar_gap_retains_readable_rows_under_review():
    assert parse_bradesco_monthly(extraction(fault="gap")).partial


def test_prefix_lines_keep_reading_order_after_repeated_account():
    doc = extraction(extra=[(2, .065, (.13, "AGÊNCIA 5432 CONTA 123456-9")), (2, .12, (.23, "CONTA DE LUZ"))])
    assert signature(parse_bradesco_monthly(doc))[1][2] == BOOK[1][2] + " CONTA DE LUZ"


def test_printed_counter_at_top_does_not_end_the_ledger():
    doc = extraction()
    for page in doc.pages:
        for cell in [*page.lines, *page.words]:
            if cell.bbox["top"] == .88:
                cell.bbox["top"] = .012
    assert signature(parse_bradesco_monthly(doc)) == BOOK


def test_final_sheet_with_no_repeated_columns_inherits_only_the_open_month():
    doc = extraction()
    second = doc.pages[1]
    for cells in (second.lines, second.words):
        cells[:] = [c for c in cells if not .25 < c.bbox["top"] < .5]
    statement = parse_bradesco_monthly(doc)
    assert signature(statement) == BOOK[:3]
    assert statement.closing == Decimal("248.00")


@pytest.mark.parametrize("mutation", ["omit", "invert", "swap", "redate", "reassign"])
def test_occurrence_oracle_rejects_mutations_that_keep_the_net(mutation):
    actual = list(signature(parse_bradesco_monthly(extraction())))
    if mutation == "omit":
        del actual[1:3]
    elif mutation == "invert":
        for i in (1, 2):
            actual[i] = (actual[i][0], -actual[i][1], *actual[i][2:])
    elif mutation == "swap":
        actual[0] = (actual[0][0], BOOK[1][1], *actual[0][2:])
        actual[1] = (actual[1][0], BOOK[0][1], *actual[1][2:])
    elif mutation == "redate":
        actual[2] = ("2032-12-31", *actual[2][1:])
    else:
        actual[1] = (*actual[1][:2], *actual[2][2:4], actual[1][4])
    assert sum(t[1] for t in actual) == CLOSING - OPENING
    assert tuple(actual) != BOOK
