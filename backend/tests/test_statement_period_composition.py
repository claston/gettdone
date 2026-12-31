"""Cross-check the printed book where period, section and value evidence compete."""
from dataclasses import replace
from random import Random

import pytest

from app.application import pdf_parser
from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import InvalidFileContentError
from tests.fixtures.control_authority import textract
from tests.fixtures.positioned_cash_statements import positioned_pdf
from tests.test_control_authority import detached_snapshot
from tests.test_native_posting_columns import grid
from tests.test_period_authority import PROFILES, columns
from tests.test_sicoob_channel_pending import parse_pages, source_pages
from tests.test_sicoob_statement_context import modern_cells
from tests.test_sicoob_terminal_sections import source_with_tail


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")


def continued_book():
    cells = modern_cells(expiry=False)
    first = [c for c in cells if c[2] < .41]
    second = [c for c in cells if c[2] < .18 or .41 < c[2] < .64]
    second.extend((t, x, .36) for t, x, y in cells if y == .21)
    # The two carried rows cancel. Excluding both keeps every printed balance correct.
    second.extend([
        ("Emissão: 09/08/2028", .05, .20),
        ("02/07", .05, .24), ("PIX A", .24, .24), ("R$ 7,31C", .86, .24),
        ("02/07", .05, .29), ("PIX B", .24, .29), ("R$ 7,31D", .86, .29),
    ])
    for i, sheet in enumerate([first, second], 1):
        sheet.append((f"Página {i}/2", .05, .94))
        Random(70+i).shuffle(sheet)
    return [first, second]


@pytest.mark.parametrize("representation", ["native", "ocr"])
def test_balancing_pair_before_repeated_columns_survives_the_header(representation):
    parsed = parse_pages(continued_book(), representation)
    assert [(r.date, r.description, r.amount, r.source_page) for r in parsed.canonical_transactions] == [
        ("2026-07-01", "PIX RECEBIDO", 50, 1),
        ("2026-07-02", "PIX A", 7.31, 2),
        ("2026-07-02", "PIX B", -7.31, 2),
        ("2026-07-02", "PAGAMENTO TESTE", -10, 2),
        ("2026-07-02", "PAGAMENTO TESTE", -10, 2),
    ]
    assert parsed.parse_metrics["verified_closing_balance"] == 130
    assert parsed.parse_metrics["printed_balance_checks"] == 2


@pytest.mark.parametrize("representation", ["native", "ocr"])
@pytest.mark.parametrize("missing", ["PIX B", "R$ 7,31D", "02/07"])
def test_incomplete_carried_row_cannot_disappear_before_repeated_columns(representation, missing):
    sheets = continued_book()
    sheets[1] = [c for c in sheets[1] if (c[0], c[2]) != (missing, .29)]
    with pytest.raises(InvalidFileContentError):
        parse_pages(sheets, representation)


@pytest.mark.parametrize("conflict", [False, True])
def test_terminal_agenda_does_not_date_or_offset_postings_on_a_reordered_page_list(conflict):
    extra = [("Período: 01/07/2031 - 31/07/2031", .10, .085)] if conflict else []
    source = source_with_tail(future=True, extra=extra)
    source.pages.reverse()
    for page in source.pages:
        Random(203).shuffle(page.lines)
        page.lines[:] = [replace(line, line_index=i) for i, line in enumerate(page.lines, 1)]
    if conflict:
        with pytest.raises(InvalidFileContentError):
            pdf_parser._parse_scanned_pdf_with_textract_text_pages(source)
        return
    parsed = pdf_parser._parse_scanned_pdf_with_textract_text_pages(source)
    assert [(t.date, t.amount, t.source_page) for t in parsed.canonical_transactions] == [
        ("2026-07-01", 50, 1), ("2026-07-02", -10, 1), ("2026-07-02", -10, 1)]
    assert parsed.parse_metrics["scheduled_entries_excluded"] == 2


@pytest.mark.parametrize("conflict", [False, True])
def test_detached_query_amount_cannot_repair_monthly_turnover(conflict):
    lines = detached_snapshot()
    lines[7] = "R$ 301,17"
    if conflict:
        lines[10] = lines[12] = "R$ 301,17"
    source = textract(lines)
    page, = source.pages
    Random(317).shuffle(page.lines)
    page.lines[:] = [replace(line, line_index=i) for i, line in enumerate(page.lines, 1)]
    if conflict:
        with pytest.raises(InvalidFileContentError):
            pdf_parser._parse_scanned_pdf_with_textract_text_pages(source)
        return
    result = pdf_parser._parse_scanned_pdf_with_textract_text_pages(source)
    assert not result.transactions and result.parse_metrics["statement_no_activity"]
    assert result.parse_metrics["statement_period_end"] == "2034-12-31"
    assert "verified_closing_balance" not in result.parse_metrics


@pytest.mark.parametrize("reverse", [True, False])
def test_quoted_date_in_crowded_detail_cannot_move_native_amount_or_position(reverse):
    sheets, _ = grid(reverse=reverse)
    for page in sheets:
        page[:] = [(x, y, "COMPRA DE MATERIAIS CONTRATO 07/02/2030" if t.startswith("FERRAMENTAS") else t)
                   for x, y, t in page]
    result = build_default_conversion_pipeline().run(
        filename="grade.pdf", raw_bytes=positioned_pdf(sheets, shuffled=True), analysis_id="datas")
    result.publication.check(result.analysis_data)
    expected = [("2033-05-02", -9, 91), ("2033-05-03", -2.5, 88.5),
                ("2033-05-03", 3.25, 91.75), ("2033-05-04", -3.25, 88.5)]
    if reverse:
        expected.reverse()
    for rows in (result.analysis_data.preview_transactions, result.analysis_data.report_transactions):
        assert [(r.date, r.amount, r.running_balance) for r in rows] == expected
        assert [r.source_page for r in rows] == [1, 1, 2, 2]
        assert [r.source_sequence for r in rows] == [1, 2, 3, 4]
        assert all("07 02 2030" in r.description for r in rows if r.amount in (-9, 3.25))


@pytest.mark.parametrize("representation", ["native", "ocr"])
@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("form", ["wrapped", "inline", "unresolved"])
def test_second_ledger_cannot_disappear_behind_first_summary(representation, profile, form):
    title = "Período: 01/07/2038 a 31/07/2038"
    first = columns(profile, title, "PIX A", "03/07") + [("RESUMO", .25, .65)]
    second = [(t, x, y) for t, x, y in columns(profile, title, "PIX B", "03/08") if y != .12]
    second = [({"100,00": "150,00", "50,00": "70,00", "150,00": "220,00"}.get(t, t), x, y)
              for t, x, y in second]
    if form == "inline":
        second.append(("Período: 01/08/2038 a 31/08/2038  Emissão: 05/09/2040", .04, .12))
    else:
        second.extend([("Período:", .04, .11),
                       ("01/08/2038 a 31/08/2038" if form == "wrapped" else "ilegível", .04, .129)])
    Random(17).shuffle(second)
    if form == "unresolved":
        with pytest.raises(InvalidFileContentError):
            parse_pages([first, second], representation)
        return
    result = parse_pages([first, second], representation)
    assert [(r.date, r.amount, r.source_page) for r in result.canonical_transactions] == [
        ("2038-07-03", 50, 1), ("2038-08-03", 70, 2)]
    assert result.parse_metrics["verified_closing_balance"] == 220


@pytest.mark.parametrize("representation", ["native", "ocr"])
@pytest.mark.parametrize("location", ["before", "after", "untitled"])
@pytest.mark.parametrize("other_account", [True, False])
def test_repeated_columns_are_not_the_period_or_owner_boundary(representation, location, other_account):
    page = modern_cells(year=2038, expiry=False)
    first = [c for c in page if c[2] < .41] + [("Página 1/2", .05, .94)]
    later = [(t.replace("12345-6", "77777-8") if other_account else t, x, y)
             for t, x, y in page if y < .17 or (y == .21 and location != "untitled") or .41 < y < .64]
    later += [("Período: 01/07/2039 a 31/07/2039", .05, .17 if location == "before" else .245),
              ("Página 2/2", .05, .94)]
    later.sort(key=lambda c: (c[2], c[1]))
    Random(524).shuffle(later)

    def parse():
        if representation == "native":
            return parse_pages([first, later], representation)
        source = source_pages([first, later])
        source.pages.reverse()
        return pdf_parser._parse_scanned_pdf_with_textract_text_pages(source)

    if other_account:
        with pytest.raises(InvalidFileContentError):
            parse()
        return
    result = parse()
    assert [(r.date, r.amount, r.source_page) for r in result.canonical_transactions] == [
        ("2038-07-01", 50, 1), ("2039-07-02", -10, 2), ("2039-07-02", -10, 2)]
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("changed", [True, False])
def test_account_label_cannot_move_behind_a_column_in_storage(profile, changed):
    first = columns(profile, "Período: 01/07/2038 a 31/07/2038", "PIX A", "03/07/2038")
    second = columns(profile, "Período: 01/08/2038 a 31/08/2038", "PIX B", "03/08/2038")
    second = [(t.replace("123456-7", "777777-8") if changed else t, x, y) for t, x, y in second]
    second[2], second[6] = second[6], second[2]
    if changed:
        with pytest.raises(InvalidFileContentError):
            parse_pages([first, second], "ocr")
        return
    assert [t.date for t in parse_pages([first, second], "ocr").transactions] == ["2038-07-03", "2038-08-03"]


@pytest.mark.parametrize("representation", ["native", "ocr"])
@pytest.mark.parametrize("extra", ["balance", "left", "amount", "broken", "missing"])
@pytest.mark.parametrize("year,titles", [(2026, False), (2026, True), (2027, False), (2027, True)])
def test_continuation_header_must_account_for_earlier_amounts(representation, extra, year, titles):
    page = modern_cells(expiry=False)
    first = [c for c in page if c[2] < .41]
    second = [c for c in page if c[2] < .17 or .41 < c[2] < .64]
    second += [(f"Período: 01/07/{year} a 31/07/{year}", .05, .26), ("R$ 73,40C", .86, .207)]
    if titles:
        second.extend((t, x, .31) for t, x, y in page if y == .21)
    balance = extra in {"balance", "left"}
    if extra != "amount":
        second.append(("Saldo disponível" if balance else "PIX RECEBIDO", .05 if extra == "left" else .24, .207))
    if extra == "broken":
        second.append(("0?/07", .05, .207))
    if balance:
        parsed = parse_pages([first, second], representation)
        assert [r.amount for r in parsed.transactions] == [50, -10, -10]
        assert [r.date for r in parsed.transactions] == ["2026-07-01", f"{year}-07-02", f"{year}-07-02"]
        if year == 2026:
            assert parsed.parse_metrics["verified_closing_balance"] == 130
        else:
            assert parsed.parse_metrics["export_recommendation"] == "review_recommended"
    else:
        with pytest.raises(InvalidFileContentError):
            parse_pages([first, second], representation)


@pytest.mark.parametrize("representation", ["native", "ocr"])
def test_status_split_over_a_carried_row_prevents_a_false_posting(representation):
    pages = continued_book()
    pages[1] = [("PIX NÃO" if t == "PIX B" else t, x, y) for t, x, y in pages[1]]
    pages[1].append(("EFETIVADO", .24, .313))
    with pytest.raises(InvalidFileContentError):
        parse_pages(pages, representation)


@pytest.mark.parametrize("representation", ["native", "ocr"])
@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("damaged", [False, True])
@pytest.mark.parametrize("full", [False, True])
def test_new_grid_after_summary_keeps_full_days_without_borrowing_coverage(representation, profile, damaged, full):
    first = columns(profile, "Período: 01/07/2038 a 31/07/2038", "PIX A", "03/07/2038") + [("RESUMO", .26, .69)]
    second = columns(profile, "Período: 01/08/20?? a 31/08/20??", "PIX B", "03/08/2038" if full else "03/07")
    second = [({"100,00": "150,00", "50,00": "70,00", "150,00": "220,00"}.get(t, t), x, y)
              for t, x, y in second if y != .12 or damaged]
    Random(19).shuffle(second)
    if not full:
        with pytest.raises(InvalidFileContentError):
            parse_pages([first, second], representation)
        return
    parsed = parse_pages([first, second], representation)
    assert [(r.date, r.amount, r.running_balance, r.source_page) for r in parsed.canonical_transactions] == [
        ("2038-07-03", 50, 150, 1), ("2038-08-03", 70, 220, 2)]
    assert parsed.parse_metrics["export_recommendation"] == "review_recommended"
    assert parsed.parse_metrics["statement_blocks_count"] == 2
    assert not parsed.parse_metrics["financial_controls_validated"]
    assert not {"verified_opening_balance", "verified_closing_balance"}.intersection(parsed.parse_metrics)


@pytest.mark.parametrize("representation", ["native", "ocr"])
@pytest.mark.parametrize("include_first", [True, False])
def test_undated_coverage_never_inherits_a_neighbouring_range(representation, include_first):
    sheets = []
    for month, title in (("07", "Período: 01/07/2038 a 31/07/2038"), ("08", "Extrato"),
                         ("09", "Período: 01/09/2038 a 30/09/2038")):
        sheet = columns("pagme", title, "PIX " + month, f"03/{month}/2038")
        sheets.append(sheet + [("RESUMO", .26, .65)])
    parsed = parse_pages(sheets if include_first else sheets[1:], representation)
    months = ["07", "08", "09"] if include_first else ["08", "09"]
    assert [(r.date, r.source_page) for r in parsed.canonical_transactions] == [
        (f"2038-{month}-03", i) for i, month in enumerate(months, 1)]
    assert [part["period"] is None for part in parsed.document_parts] == [month == "08" for month in months]
    assert not parsed.parse_metrics["financial_controls_validated"]
    assert parsed.parse_metrics["export_recommendation"] == "review_recommended"
