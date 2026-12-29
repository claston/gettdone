"""Date ownership is independent of the reconciliation result."""
from dataclasses import replace

import pytest

from app.application.errors import InvalidFileContentError
from app.application.parsers.pdf.bradesco_monthly_ocr import parse_bradesco_monthly
from app.application.parsers.pdf.bradesco_unified_ocr import parse_bradesco_unified
from app.application.parsers.pdf.followup_ocr import parse_bradesco_columns
from app.application.parsers.pdf.infinitepay_ocr import parse_infinitepay
from app.application.parsers.pdf.layout_specific.itau_monthly_ocr import parse_itau_monthly_ocr
from app.application.parsers.pdf.positional_monthly_statements import parse_banrisul_month
from app.application.parsers.pdf.sicoob_sisbr_ocr import parse_sicoob
from app.application.textract_extraction_mapper import map_textract_blocks_to_extraction
from tests.h3_finance.reader import observe
from tests.h3_finance.temporal import BOOK, monthly
from tests.test_itau_monthly_ocr_separators import _page
from tests.test_oct20_followup_ocr import bradesco
from tests.test_oct28_new_statement_failures import banrisul_month_source
from tests.test_oct28_reviewed_reports import bradesco_unified_source
from tests.test_recovery_first_layout_batch import banrisul_two_months, parse_banrisul
from tests.test_recovery_sweep_ocr import extraction, infinitepay
from tests.test_santander_ocr_controls import parse, santander_extraction


def source(**options):
    return map_textract_blocks_to_extraction(document_hash="synthetic", blocks=monthly(**options)[0][1])


@pytest.mark.parametrize("top", [.328, .333, .335, .336, .337, .34, .343, .344, .345, .347, .352])
def test_explicit_day_survives_balanced_offset(top):
    rows, owners = monthly(top=top)
    out = observe("ocr", rows)
    assert out.entries == out.parsed == BOOK
    assert out.checks == 2 and out.validated and out.advice == "safe_to_export"
    assert out.cells == owners


@pytest.mark.parametrize("options", [
    dict(missing=True), dict(top=.37), dict(top=.346, last=.352), dict(top=.28),
    dict(left=.135), dict(top=.31), dict(extra=[(1, "04", .08, .345)]),
    dict(extra=[(1, "Outubro/2026", .11, .37)], grouped=True),
])
def test_no_day_from_closed_interval_or_ambiguous_cell(options):
    assert observe("ocr", monthly(**options)[0]).blocked


def test_day_provenance_and_multiline_history_follow_their_own_posting():
    statement = parse_bradesco_monthly(source(top=.335, grouped=True, split=True, reverse=True,
                                              extra=[(1, "LOJA TESTE", .18, .365)]))
    first, second, third = statement.rows
    assert [r.transaction.date for r in statement.rows] == [f.day for f in BOOK]
    assert second.transaction.description == "PIX FREVO LOJA TESTE"
    assert (first.source_page, second.source_page, third.source_page) == (1, 1, 2)
    assert any(r.top == pytest.approx(.335) for r in second.source_regions)
    assert not any(r.top == pytest.approx(.335) for r in first.source_regions)
    assert set(second.source_line_refs) & set(third.source_line_refs)


def shift(page, text, dy):
    page.lines[:] = [replace(line, bbox={**line.bbox, "top": line.bbox["top"] + dy})
                     if line.text == text else line for line in page.lines]


def add_date(page, text, x, y):
    line = page.lines[0]
    page.lines.append(replace(line, id="new", line_index=999, text=text, bbox={**line.bbox, "left": x, "top": y}))


@pytest.mark.parametrize("text", ["PÁGINA 1 DE 2", "PAGINA: 1/2", "AGENCIA 0000 CONTA 000000-0", "DIA"])
def test_footer_or_header_never_finishes_a_description(text):
    out = observe("ocr", monthly(grouped=True, split=True, extra=[(1, text, .18, .36)])[0])
    assert out.entries == BOOK


@pytest.mark.parametrize("memo", ["FOLHA 13 SALARIO", "FOLHA 012345", "FOLHA 09/2026"])
def test_pagination_word_in_history_does_not_cut_off_a_neutral_pair(memo):
    rows, _ = monthly(extra=[(1, "CONTA DE LUZ", .18, .368)])
    for line in rows[1]:
        if line["Text"] == "PIX FREVO":
            line["Text"] = memo
    expected = (BOOK[0], replace(BOOK[1], memo=memo.replace("/", " ") + " CONTA DE LUZ"), BOOK[2])
    assert observe("ocr", rows).entries == expected


@pytest.mark.parametrize("label", ["CENTRAL DE ATENDIMENTO", "SAC BRADESCO"])
def test_contact_footer_does_not_enter_the_last_posting(label):
    out = observe("ocr", monthly(split=True, grouped=True, extra=[
        (1, label, .18, .36), (1, "PAGINA: 1/2", .18, .367)])[0])
    assert out.entries == out.parsed == BOOK


def test_narrow_date_column_accepts_a_day_overlapping_the_heading_axis():
    doc = source(top=.335, left=.059)
    for line in doc.pages[0].lines:
        if line.bbox["left"] == .18:
            line.bbox["left"] = .12
        if line.text in ("02", "03", "DIA"):
            line.bbox["width"] = .027
    assert [r.transaction.date for r in parse_bradesco_monthly(doc).rows] == [r.day for r in BOOK]


def test_displaced_day_must_not_vanish_inside_an_open_group():
    doc = source(grouped=True, extra=[(1, "04", .135, .40), (1, "04", .08, .42),
                                     (1, "PIX CAFE", .18, .42), (1, "4000003", .55, .42), (1, "7,00", .79, .42)])
    page = doc.pages[0]
    page.lines[:] = [replace(line, text={"03/09": "04/09", "1.046,95": "1.053,95"}.get(line.text, line.text))
                     if line.bbox["top"] == .44 else line for line in page.lines]
    with pytest.raises(InvalidFileContentError):
        parse_bradesco_monthly(doc)


def test_colliding_values_cannot_duplicate_a_posting_even_if_balance_agrees():
    doc = source(grouped=True, extra=[(1, "4,24", .79, .40)])
    page = doc.pages[0]
    page.lines[:] = [replace(line, text="1.051,19") if line.text == "1.046,95" and line.bbox["top"] == .44 else line
                     for line in page.lines]
    with pytest.raises(InvalidFileContentError):
        parse_bradesco_monthly(doc)


@pytest.mark.parametrize("perspective,merged,doc_x,short", [
    (True, False, .55, None), (True, True, .55, None), (False, False, .55, None),
    (True, False, .67, .0075), (True, False, .55, .005),
])
def test_header_slope_or_tall_date_must_not_reassign_a_close_pair(perspective, merged, doc_x, short):
    doc = source(grouped=True, extra=[(1, "04", .08, .40 if perspective else .4035), (1, "PIX CAFE", .18, .411),
                                     (1, "4000003", .55, .411), (1, "7,00", .79, .411)])
    if merged:
        page = doc.pages[0]
        page.lines[:] = [replace(line, text="PIX FREVO 4000001") if line.text == "PIX FREVO" else line
                         for line in page.lines if line.text != "4000001"]
    for line in doc.pages[0].lines:
        box = line.bbox
        if merged and box["left"] == .18 and box["top"] > .16:
            box["left"] = .26
        if perspective:
            box["height"] = .01
            if short and box["left"] in (.18, .55) and box["top"] > .15:
                box["height"] = short
            if box["left"] == .55:
                box["left"] = doc_x
            if not short and box["top"] == .14:
                box["top"] += box["left"] * .0101
        elif line.text == "04":
            box["height"] = .012
        elif box["top"] == .411:
            box["top"] = .41
    for line in doc.pages[0].lines:
        if line.bbox["top"] == .44:
            doc.pages[0].lines[doc.pages[0].lines.index(line)] = replace(
                line, text={"03/09": "04/09", "1.046,95": "1.053,95"}.get(line.text, line.text))
    if not perspective:
        with pytest.raises(InvalidFileContentError):
            parse_bradesco_monthly(doc)
        return
    rows = parse_bradesco_monthly(doc).rows
    assert [(r.transaction.date, r.transaction.description) for r in rows[-2:]] == [
        ("2026-09-04", "PIX CEDRO"), ("2026-09-04", "PIX CAFE")]


@pytest.mark.parametrize("alignment", [0, .5, .96, 1, 1.04])
@pytest.mark.parametrize("tilt", [-.01, 0, .01])
@pytest.mark.parametrize("merged", [False, True])
@pytest.mark.parametrize("printed_on", [.40, .411])
def test_body_skew_with_mixed_font_sizes_and_dense_groups(alignment, tilt, merged, printed_on):
    doc = source(grouped=True, extra=[(1, "04", .08, printed_on), (1, "PIX CAFE", .18, .411),
                                     (1, "4000003", .55, .411), (1, "7,00", .79, .411)])
    page = doc.pages[0]
    cells = []
    for line in page.lines:
        if merged and line.text == "4000001":
            continue
        if merged and line.text == "PIX FREVO":
            line = replace(line, text="PIX FREVO 4000001")
        b = line.bbox
        if b["top"] == .44:
            line = replace(line, text={"03/09": "04/09", "1.046,95": "1.053,95"}.get(line.text, line.text))
        b["height"] = .01
        if b["top"] > .15:
            b["top"] += tilt * b["left"]
            if b["left"] in (.18, .55):
                b["height"] = .0075
                b["top"] += alignment * .0025
        cells.append(line)
    page.lines[:] = cells
    result = parse_bradesco_monthly(doc)
    assert [row.transaction.date[-2:] for row in result.rows] == ["02", "03", "04" if printed_on == .40 else "03", "04"]
    assert result.printed_balance_checks == 2


def test_date_on_continuation_page_beats_inheritance():
    doc = bradesco()
    assert parse_bradesco_columns(doc).rows[-1].transaction.date == "2026-05-04"
    add_date(doc.pages[1], "05/05/2026", .1, .087)
    assert parse_bradesco_columns(doc).rows[-1].transaction.date == "2026-05-05"


@pytest.mark.parametrize("top, label_y", [(.055, .055), (.073, .073), (.073, .0699)])
def test_issue_date_is_not_a_posting_on_a_continuation_page(top, label_y):
    doc = bradesco()
    page = doc.pages[1]
    add_date(page, "30/05/2026", .1, top)
    page.lines.append(replace(page.lines[0], id="issue", text="Emissão:",
                              bbox={**page.lines[0].bbox, "left": .03, "top": label_y}))
    assert parse_bradesco_columns(doc).rows[-1].transaction.date == "2026-05-04"


@pytest.mark.parametrize("header", ["AGENCIA 0000 CONTA 111111-1", "AGENCIA 1111 CONTA 000000-0"])
def test_inheritance_stops_at_another_account_even_in_reverse_object_order(header):
    rows, _ = monthly(split=True, grouped=True, reverse=True, top=.335)
    for block in rows[1]:
        if block["Page"] == 2 and block["Text"].startswith("AGENCIA"):
            block["Text"] = header
    assert observe("ocr", rows).blocked


def test_issue_word_in_memo_does_not_cancel_a_posting_date():
    doc = bradesco()
    page = doc.pages[1]
    add_date(page, "05/05/2026", .1, .08)
    page.lines[:] = [replace(line, text="EMISSÃO") if line.text == "PIX ENVIADO" else line for line in page.lines]
    assert parse_bradesco_columns(doc).rows[-1].transaction.date == "2026-05-05"


@pytest.mark.parametrize("x", [.139, .14, .141])
def test_day_inside_a_memo_is_not_a_group_heading(x):
    doc = bradesco_unified_source()
    add_date(doc.pages[0], "02/09", x, .311)
    event = parse_bradesco_unified(doc)["events"][-1]
    assert event["dates"]["transaction"] == "2026-09-01"
    assert event["description"] == "PIX ENVIADO 02/09"


@pytest.mark.parametrize("x", [.1235, .124, .127, .129])
def test_aligned_day_between_columns_cannot_disappear_on_an_indented_row(x):
    doc = bradesco_unified_source()
    page = doc.pages[0]
    for line in page.lines:
        if line.text == "PIX ENVIADO":
            line.bbox["left"] = .18
    add_date(page, "02/09", x, .30)
    page.lines[-1].bbox.update(width=.032, height=.010)
    event = parse_bradesco_unified(doc)["events"][-1]
    assert event["dates"]["transaction"] == "2026-09-02"
    assert event["description"] == "PIX ENVIADO"


def test_unified_day_without_clear_column_cannot_be_consumed_as_history():
    doc = bradesco_unified_source()
    page = doc.pages[0]
    for line in page.lines:
        if line.text == "PIX ENVIADO":
            line.bbox["left"] = .18
    add_date(page, "02/09", .145, .30)
    page.lines[-1].bbox.update(width=.032, height=.010)
    with pytest.raises(InvalidFileContentError):
        parse_bradesco_unified(doc)


def test_aligned_unified_keeps_document_history_and_value_references():
    doc = bradesco_unified_source()
    lines = {line.line_index: line.text for line in doc.pages[0].lines}
    event = parse_bradesco_unified(doc)["events"][0]
    assert [lines[ref["line"]] for ref in event["source_refs"]] == ["0001234", "PIX RECEBIDO", "50,00"]


@pytest.mark.parametrize("tilt,top", [(-.01, .194), (-.008, .1949), (0, .194), (0, .20), (.01, .194)])
@pytest.mark.parametrize("amount,valid", [("150,00", True), ("151,00", False)])
def test_date_alignment_never_hides_an_intermediate_balance(tilt, top, amount, valid):
    doc = bradesco_unified_source()
    page = doc.pages[0]
    for line in page.lines:
        if line.bbox["top"] == .1:
            line.bbox["top"] += tilt * line.bbox["left"]
    page.lines.append(replace(page.lines[0], id="control", line_index=501, text=amount,
                              bbox={"left": .88, "top": top, "height": .010, "width": .065}))
    result = parse_bradesco_unified(doc)
    assert len(result["validations"]) == 5
    assert result["validations"][0]["status"] == ("passed" if valid else "failed")
    assert result["validations"][0]["source_refs"] == [{"page": 1, "line": 501}]
    assert ("ofx" in result["export"]["available_formats"]) == valid


def test_unified_balance_between_opening_and_postings_requires_review():
    doc = bradesco_unified_source()
    add_date(doc.pages[0], "151,00", .88, .17)
    with pytest.raises(InvalidFileContentError):
        parse_bradesco_unified(doc)


def test_opening_does_not_supply_the_posting_date():
    doc = bradesco_unified_source()
    doc.pages[0].lines[:] = [line for line in doc.pages[0].lines if line.text != "01/09"]
    with pytest.raises(InvalidFileContentError):
        parse_bradesco_unified(doc)


def test_unified_days_stay_in_their_product():
    doc = bradesco_unified_source(savings=True)
    add_date(doc.pages[1], "02/09", .1, .309)
    events = parse_bradesco_unified(doc)["events"]
    assert [(e["attributes"]["product_account"], e["dates"]["transaction"]) for e in events] == [
        ("checking", "2026-09-01"), ("checking", "2026-09-01"),
        ("savings", "2026-09-01"), ("savings", "2026-09-02")]


def test_day_column_is_independent_of_opening_indent():
    doc = bradesco_unified_source()
    page = doc.pages[0]
    page.lines[:] = [replace(line, bbox={**line.bbox, "left": .115}) if line.text == "Saldo Anterior" else line
                     for line in page.lines]
    add_date(page, "02/09", .105, .30)
    events = parse_bradesco_unified(doc)["events"]
    assert [(e["dates"]["transaction"], e["description"]) for e in events] == [
        ("2026-09-01", "PIX RECEBIDO"), ("2026-09-02", "PIX ENVIADO")]


def test_itau_terminal_day_is_not_a_posting():
    page = _page("20.000,00-")
    page.lines[:] = [line for line in page.lines if line.id != "investment"]
    page.words[:] = [word for word in page.words if word.id != "investment-balance"]
    shift(page, "Saldo em C/C", -.09)
    add_date(page, "30/06", .25, .359)
    assert [row.transaction.date for row in parse_itau_monthly_ocr([page]).rows] == ["2026-06-08"] + ["2026-06-09"] * 5


def test_santander_terminal_day_is_not_a_posting():
    doc = santander_extraction()
    page = doc.pages[2]
    page.lines[:] = [replace(line, bbox={**line.bbox, "top": line.bbox["top"] - .03})
                     if .28 <= line.bbox["top"] < .29 else line for line in page.lines]
    add_date(page, "31/07", .075, .249)
    assert [r.date for r in parse(doc).transactions][-2:] == ["2026-07-08"] * 2


def test_itau_dense_rows_are_horizontal_even_if_header_is_tilted():
    page = _page("20.000,00-")
    for item in [*page.lines, *page.words]:
        box = item.bbox
        if box["top"] == .1:
            box["top"] += .03 * box["left"]
        if item.id in ("description-1", "description-2"):
            box["left"] = .48
        if abs(box["top"] - .26) < .001:
            box["top"] = .24
    result = parse_itau_monthly_ocr([page])
    assert result.unresolved_rows == 0
    assert [r.transaction.date for r in result.rows] == ["2026-06-08"] + ["2026-06-09"] * 5


def test_itau_does_not_delay_group_change():
    page = _page("20.000,00-")
    shift(page, "09/06", .007)
    rows = parse_itau_monthly_ocr([page]).rows
    assert [r.transaction.date for r in rows] == ["2026-06-08"] + ["2026-06-09"] * 5


def test_santander_preserves_neutral_day_and_its_details():
    doc = santander_extraction()
    shift(doc.pages[1], "03/07", .006)
    assert [r.date for r in parse(doc).transactions] == ["2026-07-01"] * 3 + ["2026-07-03"] * 2 + ["2026-07-08"] * 2


@pytest.mark.parametrize("change", [
    "same", "repeated", "conflict", "next_month", "missing_page", "orphan",
    "account", "branch", "same_account", "spaced", "loose", "unclear", "single",
    "footer", "padded_footer", "local", "history", "detail", "single_footer",
])
def test_banrisul_standalone_day_needs_a_continuation_in_the_same_period(change):
    doc = banrisul_two_months()
    page = doc.pages[0]
    first = replace(page, lines=[line for line in page.lines if line.bbox["top"] < .55
                                 or line.bbox["top"] == .55 and line.text == "01"])
    number = 3 if change == "missing_page" else 2
    second = replace(page, page_number=number, lines=[
        replace(line, id="next-" + line.id, page_number=number, bbox={**line.bbox, "top": line.bbox["top"] - .45})
        for line in page.lines if line.bbox["top"] >= .55 and line.text != "01"])
    if change in ("conflict", "same"):
        add_date(second, "02" if change == "conflict" else "01", .06, .10)
    if change in ("next_month", "repeated"):
        add_date(second, "MOVIMENTOS JUN/2026" if change == "next_month" else "MOVIMENTOS MAI/2026", .11, .05)
    if change in ("account", "branch", "same_account"):
        add_date(first, "AGENCIA 0001 CONTA 111111-1", .11, .035)
        header = {"account": "AGENCIA 0001 CONTA 222222-2", "branch": "AGENCIA 0002 CONTA 111111-1"}
        add_date(second, header.get(change, "AGENCIA 0001 CONTA 111111-1"), .11, .03)
    if change in ("spaced", "loose"):
        add_date(second, "PERIODO : JUNHO/2026" if change == "spaced" else "PERIODO JUNHO/2026", .11, .05)
    if change in ("unclear", "single"):
        add_date(second, "O2" if change == "unclear" else "2", .06, .10)
    if change in ("footer", "padded_footer", "local", "single_footer"):
        first.lines[:] = [line for line in first.lines if line.bbox["top"] != .55]
        for text, x in (("PAGINA", .01), ("01" if change == "padded_footer" else "1", .06), ("DE 2", .079)):
            if change != "single_footer" or text == "1":
                first.lines.append(replace(first.lines[0], id="footer-" + text, text=text,
                                           bbox={**first.lines[0].bbox, "left": x, "top": .96}))
        if change == "local":
            add_date(second, "03", .06, .10)
    if change == "history":
        second.lines[:] = [replace(line, text="TARIFA PERIODO JUN/2026") if line.text == "PIX TESTE" else line
                           for line in second.lines]
    if change == "detail":
        add_date(second, "PERIODO JUN/2026", .11, .115)
    source_doc = replace(doc, pages=[first] if change == "orphan" else [first, second])
    if change in ("same", "repeated", "same_account", "local", "history", "detail"):
        transaction = parse_banrisul_month(source_doc).blocks[-1][0].rows[-1].transaction
        assert transaction.date == ("2026-05-03" if change == "local" else "2026-05-01")
        if change in ("history", "detail"):
            assert "PERIODO JUN/2026" in transaction.description
    else:
        with pytest.raises(InvalidFileContentError):
            parse_banrisul_month(source_doc)


@pytest.mark.parametrize("representation", ["native", "ocr"])
@pytest.mark.parametrize("label", ["PERIODO: MAIO/2026", "PERIODO : MAIO /2026", "PERIODO MAIO/2026"])
@pytest.mark.parametrize("opening,day", [(True, "03"), (False, "01"), (False, "03")])
def test_banrisul_period_after_balance_starts_month(representation, label, opening, day):
    source_doc = banrisul_two_months(repeated_opening=opening)
    for i, line in enumerate(source_doc.pages[0].lines):
        if line.text.startswith("++ MOVIMENTOS"):
            source_doc.pages[0].lines[i] = replace(line, text=label)
        elif line.bbox["top"] == .55 and line.text == "01":
            source_doc.pages[0].lines[i] = replace(line, text=day)
    result = parse_banrisul(source_doc, representation)
    assert len(result.document_parts) == 2
    assert [(r.date, r.amount) for r in result.transactions] == [
        ("2026-04-01", -20), ("2026-04-01", 50), ("2026-04-02", .01), ("2026-05-" + day, -10)]


def test_banrisul_day_above_a_section_cannot_move_into_next_month():
    doc = banrisul_month_source()
    page = doc.pages[0]
    shift(page, "02", -.012)
    add_date(page, "MOVIMENTOS MAI/2026", .11, .389)
    with pytest.raises(InvalidFileContentError):
        parse_banrisul_month(doc)


def test_banrisul_respects_day_after_checkpoint():
    doc = banrisul_month_source()
    shift(doc.pages[0], "02", .009)
    assert [r.transaction.date for r in parse_banrisul_month(doc).rows] == ["2026-04-01"] * 2 + ["2026-04-02"]


def test_isolated_heading_below_the_previous_row_starts_the_next_group():
    doc = infinitepay()
    page = doc.pages[0]
    for line in list(page.lines):
        if line.bbox["top"] == .30:
            page.lines.append(replace(line, id="third-" + line.id, text="10:30" if line.text == "11:00" else line.text,
                                      bbox={**line.bbox, "top": .25}))
    add_date(page, "03 Jan, 2026", .05, .261)
    assert [r.transaction.date for r in parse_infinitepay(doc).rows] == ["2026-01-02", "2026-01-02", "2026-01-03"]


@pytest.mark.parametrize("top", [.26, .309])
def test_infinitepay_supports_separate_heading_and_aligned_date(top):
    doc = infinitepay()
    add_date(doc.pages[0], "03 Jan, 2026", .05, top)
    assert [r.transaction.date for r in parse_infinitepay(doc).rows] == ["2026-01-02", "2026-01-03"]


@pytest.mark.parametrize("missing,tilted", [(False, False), (True, False), (False, True)])
def test_sisbr_does_not_move_a_daily_control_or_split_the_history(missing, tilted):
    doc = extraction([
        ("SICOOB SISBR EXTRATO DE CONTA CORRENTE", .1, .02), ("Periodo: 01/12/2025 31/12/2025", .1, .06),
        ("Data", .05, .10), ("Documento", .15, .10), ("Histórico", .3, .10), ("Valor", .9, .10),
        ("30/11", .05, .20), ("SALDO ANTERIOR", .3, .20), ("100,00C", .88, .20),
        ("01/12", .05, .30), ("1001", .15, .30), ("PIX RECEBIDO", .3, .30), ("50,00C", .88, .30),
        ("SALDO DO DIA", .3, .35), ("150,00C", .88, .35),
        ("02/12", .05, .409), ("1002", .15, .40), ("PAGAMENTO", .3, .40), ("20,00D", .88, .40),
        ("LOJA", .3, .42), ("SALDO DO DIA", .3, .50), ("130,00C", .88, .50),
        ("RESUMO", .3, .60), ("Saldo em conta: R$ 130,00C", .3, .65),
    ])
    if tilted:
        page = doc.pages[0]
        balances = {"130,00C": "120,00C", "Saldo em conta: R$ 130,00C": "Saldo em conta: R$ 120,00C"}
        page.lines[:] = [replace(line, text=balances.get(line.text, line.text)) for line in page.lines if line.text != "LOJA"]
        for line in page.lines:
            if line.bbox["top"] == .10:
                line.bbox["top"] += .01 * line.bbox["left"]
            if line.text == "02/12":
                line.bbox["top"] = .40
        for text, x in (("1003", .15), ("TAXA", .3), ("10,00D", .88)):
            page.lines.append(replace(page.lines[0], text=text, id=f"extra-{len(page.lines)}",
                                      bbox={**page.lines[0].bbox, "left": x, "top": .412}))
        rows = parse_sicoob(doc).rows
        assert [r.transaction.date for r in rows] == ["2025-12-01", "2025-12-02", "2025-12-02"]
        return
    if missing:
        page = doc.pages[0]
        page.lines[:] = [line for line in page.lines if line.text != "02/12"]
        for text, x, top in (("1003", .15, .44), ("ESTORNO", .3, .44), ("20,00C", .88, .44),
                             ("02/12", .05, .47), ("1004", .15, .47), ("PIX", .30, .47), ("20,00D", .88, .47)):
            page.lines.append(replace(page.lines[0], text=text, id=f"extra-{len(page.lines)}",
                                      bbox={**page.lines[0].bbox, "left": x, "top": top}))
        with pytest.raises(InvalidFileContentError):
            parse_sicoob(doc)
        return
    rows = parse_sicoob(doc).rows
    assert [r.transaction.date for r in rows] == ["2025-12-01", "2025-12-02"]
    assert rows[-1].transaction.description == "PAGAMENTO LOJA"
