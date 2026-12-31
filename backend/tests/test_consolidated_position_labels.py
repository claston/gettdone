"""A printed position controls the cash rows, independently of indentation."""

from decimal import Decimal

import pytest

from app.application import pdf_parser
from app.application.errors import PdfFinancialValidationError
from tests.fixtures.position_labels import DAYS, inventory, pages, sample
from tests.fixtures.recovery_acceptance import grid_pdf
from tests.test_sicoob_channel_pending import parse_pages


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def _check_rows(result, expected):
    actual = [
        (row.date, Decimal(str(row.amount)) * 100, row.description, row.external_reference_id,
         row.source_page, row.running_balance)
        for row in result.canonical_transactions
    ]
    assert actual == expected
    assert all(row.source_regions and row.source_line_refs for row in result.canonical_transactions)
    assert result.parse_metrics["scheduled_entries_excluded"] == 7
    assert "scheduled_transactions_excluded" in result.parse_metrics["canonical_warning_types"]


def _check_controls(result):
    metrics = result.parse_metrics
    assert metrics["verified_opening_balance"] == 23.10
    assert metrics["verified_closing_balance"] == 22.71
    assert metrics["printed_balance_checks"] == 17
    assert metrics["financial_controls_validated"] == 1


def test_native_openings_are_not_postings():
    raw, expected = sample()
    assert len(expected) == 39
    assert sum(max(row[1], 0) for row in expected) == 28305
    assert sum(min(row[1], 0) for row in expected) == -28344
    for (start, amounts), (end, _) in zip(DAYS, DAYS[1:]):
        assert start + sum(amounts) == end
    result = pdf_parser.parse_pdf_transactions(raw)
    _check_rows(result, expected)
    _check_controls(result)


@pytest.mark.parametrize("indent,scale", [(.180, 1), (.109, 1), (.14, .8), (.26, 1.25)])
def test_width_and_indent_do_not_move_the_description_into_the_date(indent, scale):
    sheets = pages(indent)
    if scale != 1:
        sheets[0] = [(t, .153 if t == "PIX DEBITO" else x, y) for t, x, y in sheets[0]]
    result = pdf_parser.parse_pdf_transactions(grid_pdf(sheets, scale))
    _check_rows(result, list(inventory()))
    _check_controls(result)


@pytest.mark.parametrize("representation", ["native", "ocr"])
def test_position_fragments_stay_in_their_own_row_in_physical_order(representation):
    sheets = pages()
    for sheet in sheets:
        for i, (text, x, y) in reversed(list(enumerate(sheet))):
            if text == "SALDO ANTERIOR":
                sheet[i:i+1] = [("ANTERIOR", .32, y), ("SALDO", x, y)]
            elif text.startswith("LANÇAMENTOS FUTUROS"):
                sheet[i:i+1] = [("LANÇAMENTOS", .14, y), ("FUTUROS/PENDENTES", .31, y), ("Valor", .87, y+.014)]
    result = parse_pages(sheets, representation)
    _check_rows(result, list(inventory()))
    _check_controls(result)


def test_ocr_whole_line_left_of_old_cutoff_still_belongs_to_the_date():
    result = parse_pages(pages(), "ocr")
    _check_rows(result, list(inventory()))
    _check_controls(result)


def test_dates_follow_the_printed_heading_after_a_horizontal_shift():
    sheets = [[(t, .15 + x * .8, y) for t, x, y in sheet] for sheet in pages()]
    result = parse_pages(sheets, "native")
    _check_rows(result, list(inventory()))
    _check_controls(result)


@pytest.mark.parametrize("prefix", [True, False])
def test_unsettled_title_in_a_dated_memo_does_not_end_the_cash_section(prefix):
    sheets = pages()
    first = next(cell for cell in sheets[0] if cell[0] == "PIX CREDITO")
    sheets[0].append(("LANÇAMENTOS FUTUROS", .145 if prefix else .45, first[2]))
    expected = list(inventory())
    date, amount, label, *details = expected[0]
    memo = "LANÇAMENTOS FUTUROS " + label if prefix else label + " LANÇAMENTOS FUTUROS"
    expected[0] = (date, amount, memo, *details)
    result = parse_pages(sheets, "ocr")
    _check_rows(result, expected)
    _check_controls(result)


def test_future_section_keeps_authority_across_a_repeated_table_heading():
    sheets = pages()
    future = [cell for cell in sheets[1] if .79 < cell[2] < .96]
    sheets[1] = [cell for cell in sheets[1] if cell not in future]
    sheets.append([cell for cell in sheets[0] if cell[2] == .10] + future)
    result = parse_pages(sheets, "ocr")
    _check_rows(result, list(inventory()))


@pytest.mark.parametrize("representation", ["native", "ocr"])
@pytest.mark.parametrize("same_page", [True, False])
def test_explicit_posted_section_after_a_summary_and_a_schedule_resumes_the_ledger(representation, same_page):
    sheets = pages()
    if same_page:
        sheets[0] = [(t, x, y+.12 if .22 < y < .9 else y) for t, x, y in sheets[0]]
        top, balance = .225, "49,83 C"
    else:
        top, balance = .80, "12,93 C"
    # Move one actual scheduled row between the two posting sections.
    future = [cell for cell in sheets[1] if cell[2] == .80]
    sheets[1] = [cell for cell in sheets[1] if cell not in future]
    sheets[0] += [("(=) SALDO:", .55, top), (balance, .87, top), ("LANÇAMENTOS FUTUROS", .14, top+.02)]
    sheets[0] += [(t, x, top+.04) for t, x, _ in future]
    if same_page:
        sheets[0].append(("LANÇAMENTOS EFETIVADOS", .14, top+.06))
        sheets[0] += [(t, x, top+.08) for t, x, y in sheets[0] if y == .10]
    else:
        sheets[1].append(("LANÇAMENTOS EFETIVADOS", .14, .076))
    result = parse_pages(sheets, representation)
    _check_rows(result, list(inventory()))
    assert result.parse_metrics["verified_closing_balance"] == 22.71
    assert result.parse_metrics["financial_controls_validated"] == 1


def test_a_second_header_cannot_discard_earlier_movements():
    sheets = pages()
    sheets[0] = [(t, x, y+.04 if .22 < y < .9 else y) for t, x, y in sheets[0]]
    sheets[0] += [(t, x, .235) for t, x, y in sheets[0] if y == .10]
    result = parse_pages(sheets, "native")
    _check_rows(result, list(inventory()))
    _check_controls(result)


def test_dated_amount_below_a_summary_needs_a_section():
    sheets = pages()
    sheets[1] += [("17/04/2026", .065, .75), ("PIX DEBITO", .23, .75), ("1,51 D", .87, .75)]
    with pytest.raises(PdfFinancialValidationError):
        parse_pages(sheets, "native")


@pytest.mark.parametrize("label", ["ANTERIOR", "SALDO", "SALDO ANTERI?R", "SALDO DO DIA PIX DEBITO"])
def test_orphan_or_conflicting_control_fragments_suspend_selection(label):
    sheets = pages(.19)
    index = next(i for i, cell in enumerate(sheets[0]) if cell[0] == "SALDO ANTERIOR")
    sheets[0][index] = (label, .19, sheets[0][index][2])
    with pytest.raises(PdfFinancialValidationError):
        parse_pages(sheets, "ocr")


@pytest.mark.parametrize("fault", ["missing", "competing", "between"])
def test_a_position_never_supplies_a_missing_or_ambiguous_cash_amount(fault):
    sheets = pages()
    sheet = sheets[0]
    amount = next(cell for cell in sheet if cell[0] == "52,73 C")
    _, x, y = amount
    if fault != "competing":
        sheet.remove(amount)
    if fault == "competing":
        sheet.append(("52,72 C", .95, y))
    if fault == "between":
        sheet.append(("52,73 C", x, y - .021 / 2))
    with pytest.raises(PdfFinancialValidationError):
        parse_pages(sheets, "ocr")


@pytest.mark.parametrize("title", ["Pagamentos agendados", "Agendamentos futuros", "Agendamentos", "Próximos lançamentos",
                                  "Lançamentos futuros (R$)", "Lançamentos futuros - próximos 30 dias",
                                  "Lançamentos futuros e pendentes", "Lançamentos futuros / agendados"])
def test_schedule_does_not_depend_on_the_presence_of_a_summary(title):
    sheets = pages()
    sheets[1] = [(title if t.startswith("LANÇAMENTOS FUTUROS") else t, x, y)
                 for t, x, y in sheets[1] if not .70 < y < .76]
    _check_rows(parse_pages(sheets, "native"), list(inventory()))


def test_openings_without_a_closing_do_not_prove_the_last_balance():
    sheets = pages()
    sheets[1] = [cell for cell in sheets[1] if not .70 < cell[2] < .76]
    result = parse_pages(sheets, "native")
    _check_rows(result, list(inventory()))
    assert result.parse_metrics["printed_balance_checks"] == 16
    assert result.parse_metrics["financial_controls_validated"] == 0
    assert "verified_closing_balance" not in result.parse_metrics


@pytest.mark.parametrize("account", ["Agência 0142 Conta 033315-0", "Agência 0199 Conta 002371-4",
                                     "Agência 0142 Conta nº 033315-0", "Conta Corrente Nº 033315-0",
                                     "Agência 0142 C/C 033315-0"])
def test_matching_controls_never_authorize_combining_different_accounts(account):
    sheets = pages()
    sheets[1] = [(account if text.startswith("Agência") else text, x, y) for text, x, y in sheets[1]]
    sheets[0].extend([("Agendamentos", .16, .87), ("18/04/2026", .065, .90),
                      ("Pagamento Luz", .24, .90), ("9,00 D", .87, .90)])
    sheets[1].append(("Lançamentos contabilizados", .22, .076))
    with pytest.raises(PdfFinancialValidationError, match="contas diferentes"):
        parse_pages(sheets, "native")


def test_a_daily_closing_cannot_supply_an_absent_opening():
    sheets = pages()
    first = next(cell for cell in sheets[0] if cell[0] == "SALDO ANTERIOR")
    sheets[0][sheets[0].index(first)] = ("SALDO DO DIA", first[1], first[2])
    result = parse_pages(sheets, "ocr")
    _check_rows(result, list(inventory()))
    assert "verified_opening_balance" not in result.parse_metrics
    assert result.parse_metrics["financial_controls_validated"] == 0


@pytest.mark.parametrize("representation", ["native", "ocr"])
def test_one_wrong_position_changes_both_adjacent_intervals_even_if_the_total_matches(representation):
    sheets = pages()
    sheets[0] = [("49,84 C" if t == "49,83 C" else t, x, y) for t, x, y in sheets[0]]
    result = parse_pages(sheets, representation)
    _check_rows(result, list(inventory()))
    metrics = result.parse_metrics
    assert metrics["printed_interval_discrepancies"] == 2
    assert metrics["printed_balance_checks"] == 17
    assert metrics["financial_controls_validated"] == 0
    assert metrics["balance_validation_status"] == "review_required"
    assert "financial_validation_failed" in metrics["canonical_warning_types"]
