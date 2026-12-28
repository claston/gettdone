"""A change in indentation cannot move a documented continuation across postings."""
import re

import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import PdfFinancialValidationError
from app.application.pdf_parser import parse_pdf_transactions
from app.application.storage_service import TempAnalysisStorage
from tests.test_bradesco_statement_periods import MODEL, statement


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


@pytest.mark.parametrize("refs", [("9101", "9102"), ("0031", "00310"), ("1234", "234")])
@pytest.mark.parametrize("owner", [0, 1])
def test_document_owner(refs, owner):
    model = tuple((*row[:3], ref) for row, ref in zip(MODEL, refs, strict=True))
    detail = "REM RUBI DOC " + refs[owner]
    histories = ["TAXA NORTE " + detail, "RECEBIMENTO"] if owner == 0 else [
        "TAXA NORTE", detail + " RECEBIMENTO"]
    for indent, wrap in [(17, 14), (-6, 14), (0, 12), (0, 14), (3, 10), (5, 12)]:
        result = parse_pdf_transactions(statement(model, detail=detail, indent=indent, wrap=wrap))
        rows = result.canonical_transactions
        assert [(t.description, t.external_reference_id, round(t.amount * 100), t.date) for t in rows] == [
            (histories[i], ref, cents, "-".join(reversed(day.split("/"))))
            for i, (day, _, cents, ref) in enumerate(model)]
        assert result.parse_metrics["export_recommendation"] == "safe_to_export"
        region = rows[owner].source_regions[0]
        assert rows[owner].source_page == 1 and rows[owner].source_line_refs
        assert region.top <= (150 + wrap) / 800 <= region.top + region.height


@pytest.mark.parametrize("detail", ["DOC 0047 DOC 0048", "DOC 00470", "DOC 047", "DOC 9000",
                                    "DOC - 0047 DOC: 0048", "DCTO.-9000"])
def test_conflicting_or_unmatched_document_is_not_assigned_by_distance(detail):
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(statement(detail=detail, wrap=14, indent=0))


def test_shared_reference_cannot_resolve_a_tie():
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(statement((MODEL[0], (*MODEL[1][:3], "0047")), detail="DOC 0047", wrap=12))


def test_reference_cannot_override_a_printed_row_boundary():
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(statement(detail="DOC 0048", wrap=12, indent=0, shade=True))


def test_reference_cannot_pull_a_detail_into_a_printed_row():
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(statement(detail="DOC - 0047", wrap=17, indent=0, shade=(643, 14)))


@pytest.mark.parametrize("crossed", [False, True])
def test_consecutive_details_must_admit_a_single_cut(monkeypatch, crossed):
    from tests import test_bradesco_statement_periods as grid

    render = grid.positioned_pdf
    labels = ["DOC 0047", "DOC 0048"]
    if crossed:
        labels.reverse()

    def add_details(pages):
        pages[0].extend([(99, 642, labels[0]), (99, 634, labels[1])])
        return render(pages)

    monkeypatch.setattr(grid, "positioned_pdf", add_details)
    if crossed:
        with pytest.raises(PdfFinancialValidationError):
            parse_pdf_transactions(statement())
    else:
        rows = parse_pdf_transactions(statement()).canonical_transactions
        assert [r.description for r in rows] == ["TAXA NORTE DOC 0047", "DOC 0048 RECEBIMENTO"]


@pytest.mark.parametrize("detail", ["AG 0047", "0047", "DOC 0047A", "ADOC 0047", "DOC 0047/01",
                                    "LOTE - 0047", "ADOC-0047", "DOC - 0047-2", "DOC - 0047/01",
                                    "DOC - 0047 / 01", "DOC - 0047 - 2"])
def test_other_numbers_do_not_override_structure(detail):
    rows = parse_pdf_transactions(statement(detail=detail, wrap=14, indent=0)).canonical_transactions
    assert [r.description for r in rows] == ["TAXA NORTE", detail + " RECEBIMENTO"]


@pytest.mark.parametrize("detail", ["DOC - 0047", "DOC: 0047", "DCTO.-0047", "DOCUMENTO – 0047", "DOC—0047"])
def test_separator_keeps_the_document_owner(detail):
    result = parse_pdf_transactions(statement(detail=detail, wrap=14, indent=0))
    assert [r.description for r in result.transactions] == ["TAXA NORTE " + detail, "RECEBIMENTO"]
    assert result.parse_metrics["export_recommendation"] == "safe_to_export"


@pytest.mark.parametrize("owner", [0, 1])
def test_wrapped_reference_stays_together(monkeypatch, owner):
    from tests import test_bradesco_statement_periods as grid

    render = grid.positioned_pdf
    ref = MODEL[owner][3]

    def wrap(pages):
        pages[0].extend([(99, 642, "DOC -"), (99, 634, ref)])
        return render(pages)

    monkeypatch.setattr(grid, "positioned_pdf", wrap)
    rows = parse_pdf_transactions(statement()).transactions
    assert [r.description for r in rows] == (
        ["TAXA NORTE DOC - 0047", "RECEBIMENTO"] if owner == 0 else ["TAXA NORTE", "DOC - 0048 RECEBIMENTO"])


def test_narrative_ending_in_doc_does_not_claim_next_line(monkeypatch):
    from tests import test_bradesco_statement_periods as grid

    render = grid.positioned_pdf

    def wrap(pages):
        pages[0].extend([(99, 642, "TARIFA DOC"), (99, 634, "0048 LOJA AZUL")])
        return render(pages)

    monkeypatch.setattr(grid, "positioned_pdf", wrap)
    rows = parse_pdf_transactions(statement()).transactions
    assert [r.description for r in rows] == ["TAXA NORTE TARIFA DOC", "0048 LOJA AZUL RECEBIMENTO"]


@pytest.mark.parametrize("detail", ["DOC - 0047", "DOC - 0047 / 01"])
def test_history_cut_cannot_move_a_printed_date(monkeypatch, detail):
    from tests import test_bradesco_statement_periods as grid

    model = (("28/12/2030", "TARIFA", -100, "0046"), ("", *MODEL[0][1:]), MODEL[1])
    render = grid.positioned_pdf

    def shift(pages):
        cells = [(x, 612 if x == 24 and y == 602 else y, s) for x, y, s in pages[0]]
        return render([cells + [(99, 612, detail)]])

    monkeypatch.setattr(grid, "positioned_pdf", shift)
    if detail == "DOC - 0047":
        with pytest.raises(PdfFinancialValidationError):
            parse_pdf_transactions(statement(model))
    else:
        rows = parse_pdf_transactions(statement(model)).transactions
        assert [r.date for r in rows] == ["2030-12-28", "2030-12-28", "2031-01-02"]


def test_label_for_following_row_cannot_delay_a_new_day(monkeypatch):
    from tests import test_bradesco_statement_periods as grid

    model = (("28/12/2030", "TARIFA", -100, "0046"), ("02/01/2031", *MODEL[0][1:]), ("", *MODEL[1][1:]))
    render = grid.positioned_pdf

    def shift(pages):
        cells = [(x, 613 if x == 24 and y == 626 else y, s) for x, y, s in pages[0]]
        return render([cells + [(99, 609, "DOC - 0048")]])

    monkeypatch.setattr(grid, "positioned_pdf", shift)
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(statement(model))


@pytest.mark.parametrize("refs", [("0047", "0047"), ("", ""), ("", "0048")])
def test_unresolved_detached_document_is_not_safe(refs):
    model = tuple((*row[:3], ref) for row, ref in zip(MODEL, refs, strict=True))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(statement(model, detail="DOC - 0047", wrap=14, indent=0))


@pytest.mark.parametrize("above", [False, True])
@pytest.mark.parametrize("conflict", [False, True])
def test_document_at_page_break_cannot_be_exported_with_the_wrong_neighbor(monkeypatch, above, conflict):
    from tests import test_bradesco_statement_periods as grid

    render = grid.positioned_pdf
    page = int(above)
    detail = "DOC - " + MODEL[1 - page if conflict else page][3]

    def add_detail(pages):
        pages[page].append((99, 640 if above else 636, detail))
        return render(pages)

    monkeypatch.setattr(grid, "positioned_pdf", add_detail)
    raw = statement(continuation=True)
    if conflict:
        with pytest.raises(PdfFinancialValidationError):
            parse_pdf_transactions(raw)
    else:
        rows = parse_pdf_transactions(raw).canonical_transactions
        assert [(r.description, r.source_page) for r in rows] == (
            [("TAXA NORTE", 1), (detail + " RECEBIMENTO", 2)] if above else
            [("TAXA NORTE " + detail, 1), ("RECEBIMENTO", 2)])


@pytest.mark.parametrize("label,following", [("TARIFA DOC", "0047 BANCO AZUL"), ("DOC -", "0047")])
def test_page_join_distinguishes_a_wrapped_label_from_a_narrative(monkeypatch, label, following):
    from tests import test_bradesco_statement_periods as grid

    render = grid.positioned_pdf

    def wrap(pages):
        pages[1].extend([(99, 650, label), (99, 640, following)])
        return render(pages)

    monkeypatch.setattr(grid, "positioned_pdf", wrap)
    raw = statement(continuation=True)
    if label == "DOC -":
        with pytest.raises(PdfFinancialValidationError):
            parse_pdf_transactions(raw)
    else:
        rows = parse_pdf_transactions(raw).canonical_transactions
        assert rows[1].description == "TARIFA DOC 0047 BANCO AZUL RECEBIMENTO"


def test_indent_preserves_both_exported_identities(tmp_path):
    pipeline = build_default_conversion_pipeline()
    storage = TempAnalysisStorage(tmp_path)
    ids = []
    for indent, detail in [(0, "REM DOC 0047"), (17, "REM DOC 0047"), (0, "REM DOC - 0047")]:
        raw = statement(detail=detail, wrap=14, indent=indent)
        data = pipeline.run(filename="grid.pdf", raw_bytes=raw, analysis_id=f"an_{len(ids)}").analysis_data
        storage.save_analysis(data)
        text = storage.get_convert_report_path(data.analysis_id, "ofx").read_text("cp1252")
        assert re.findall(r"<MEMO>([^\n<]+)", text) == ["TAXA NORTE " + detail, "RECEBIMENTO"]
        ids.append(re.findall(r"<FITID>([^\n<]+)", text))
    assert len(set(ids[0])) == 2 and ids[0] == ids[1] == ids[2]
