"""Physical cells, independent of content-stream order and balance agreement."""
import re

import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import PdfFinancialValidationError
from app.application.pdf_parser import parse_pdf_transactions
from app.application.storage_service import TempAnalysisStorage
from tests import test_bradesco_statement_periods as grid


@pytest.fixture(autouse=True)
def native_only(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def render(monkeypatch, *, label="Ag: 4321 | CC: 00976-1", late=False, replace=None, extra=(), **options):
    def layout(pages):
        p = pages[0]
        x, y, header = p[1]
        p[1] = (x, y, header.replace("Ag: 4321 | CC: 00976-1 | ", ""))
        p.insert(len(p) if late else 2, (x, 750, label))
        pages[0] = [(x, y, (replace or {}).get((x, y), text)) for x, y, text in p
                    if (replace or {}).get((x, y), text)]
        pages[0].extend(extra)
        return positioned_pdf(pages)

    with monkeypatch.context() as patch:
        from tests.fixtures.positioned_cash_statements import positioned_pdf
        patch.setattr(grid, "positioned_pdf", layout)
        return grid.statement(**options)


@pytest.mark.parametrize("label", ["Agência: 4321 | Conta Corrente: 00976-1", "Ag 4321 | CC 00976-1",
                                   "Ag: 4321 | C/C: 00976-1"])
def test_physical_owner_and_date_reach_the_published_scope(monkeypatch, tmp_path, label):
    storage = TempAnalysisStorage(tmp_path)
    pipeline = build_default_conversion_pipeline()
    ids = []
    for i in range(2):
        raw = render(monkeypatch, label=label, late=bool(i), section="Últimos Lançamentos",
                     replace={(24, 626): "02.01.2031"})
        data = pipeline.run(filename="table.pdf", raw_bytes=raw, analysis_id=f"an_{i}").analysis_data
        assert (data.bank_code, data.bank_branch, data.account_number) == ("237", "4321", "00976-1")
        storage.save_analysis(data)
        text = storage.get_convert_report_path(data.analysis_id, "ofx").read_text(encoding="cp1252")
        assert "<BRANCHID>4321\n" in text and "<ACCTID>009761\n" in text
        assert re.findall(r"<DTPOSTED>(\d{8})", text) == ["20301228", "20310102"]
        ids.append(re.findall(r"<FITID>(\w+)", text))
    assert len(ids[0]) == 2 and ids[0] == ids[1]


@pytest.mark.parametrize("value", ["02.01.2031", "02-01-2031", "02/01/31", "02/01"])
def test_unambiguous_visible_date_is_not_blank(monkeypatch, value):
    result = parse_pdf_transactions(render(monkeypatch, replace={(24, 626): value}))
    assert [r.date for r in result.transactions] == ["2030-12-28", "2031-01-02"]


@pytest.mark.parametrize("value", ["02.01.203?", "02/0X/2031", "??", "02.01/2031", "02/01/203", "31/02/2031"])
def test_unreadable_date_never_inherits_a_previous_day(monkeypatch, value):
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(render(monkeypatch, replace={(24, 626): value}))


@pytest.mark.parametrize("value", ["1.234,56D", "1.234,56 D", "- 1.234,56", "1.234,56-"])
def test_concordant_signs_and_optional_reference(monkeypatch, value):
    rows = parse_pdf_transactions(render(monkeypatch, replace={(433, 650): value, (264, 650): ""}))
    assert [(r.amount, r.external_reference_id) for r in rows.canonical_transactions] == [
        (-1234.56, None), (1234.56, "0048")]


@pytest.mark.parametrize("value", ["1.234,56C", "+ 1.234,56", "-1.234,56-", "1.234,5"])
def test_contradictory_or_damaged_amount_is_not_repaired_from_balance(monkeypatch, value):
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(render(monkeypatch, replace={(433, 650): value}))


@pytest.mark.parametrize("detail", ["DOC: 0047", "DCTO. 0047", "DOCUMENTO 0047", "DOC Nº 0047"])
def test_detached_reference_owns_its_history(monkeypatch, detail):
    rows = parse_pdf_transactions(render(monkeypatch, extra=[(99, 636, detail)]))
    assert [r.description for r in rows.transactions] == ["TAXA NORTE " + detail, "RECEBIMENTO"]


def test_opening_word_in_an_actual_debit_does_not_remove_it(monkeypatch):
    rows = parse_pdf_transactions(render(monkeypatch, replace={(99, 650): "SALDO ANTERIOR FINANCIADO"}))
    assert [r.amount for r in rows.transactions] == [-1234.56, 1234.56]


@pytest.mark.parametrize("extra", [[(24, 395, "Conta Corrente: 00321-8")], [(24, 395, "Ag: 5432 | CC: 00976-1")],
                                   [(24, 641, "29/12/2030")], [(433, 641, "-2,2")]])
def test_unowned_evidence_suspends_selection(monkeypatch, extra):
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(render(monkeypatch, section="Últimos Lançamentos", extra=extra))


def test_new_period_cannot_be_hidden_as_an_appendix(monkeypatch):
    extra = [(24, 395, "Extrato de: Ag: 4321 | CC: 00976-1 | Entre 11/01/2031 e 31/01/2031")]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(render(monkeypatch, section="Últimos Lançamentos", extra=extra))


def test_independent_balance_line_is_not_a_third_movement(monkeypatch):
    raw = render(monkeypatch, replace={(524, 650): ""}, extra=[(524, 640, "-1.214,56")])
    rows = parse_pdf_transactions(raw).canonical_transactions
    assert [(r.amount, r.running_balance) for r in rows] == [(-1234.56, -1214.56), (1234.56, 20)]


def test_row_band_owns_unindented_detail():
    raw = grid.statement(detail="DETALHE EXTRA", indent=0, wrap=14, shade=True)
    assert [r.description for r in parse_pdf_transactions(raw).transactions] == [
        "TAXA NORTE DETALHE EXTRA", "RECEBIMENTO"]


def test_only_printed_document_owns_detail(monkeypatch):
    raw = render(monkeypatch, replace={(264, 626): ""}, detail="DOC 0047", wrap=10)
    assert [r.description for r in parse_pdf_transactions(raw).transactions] == [
        "TAXA NORTE DOC 0047", "RECEBIMENTO"]


@pytest.mark.parametrize("x", [254, 255, 256, 260])
def test_document_does_not_leak_into_history(monkeypatch, x):
    raw = render(monkeypatch, replace={(264, 626): ""}, extra=[(x, 626, "0048")])
    row = parse_pdf_transactions(raw).canonical_transactions[1]
    assert (row.description, row.external_reference_id) == ("RECEBIMENTO", "0048")


def test_counterparty_on_continuation_is_not_the_issuer(monkeypatch):
    original = grid.positioned_pdf

    def continuation(pages):
        pages[0][0] = (24, 780, "Extrato Mensal / Por Período")
        columns = [(x, y, s) for x, y, s in pages[0] if y == 713]
        pages[1][:0] = columns
        return original(pages)

    monkeypatch.setattr(grid, "positioned_pdf", continuation)
    model = (grid.MODEL[0], ("", "BANCO DO BRASIL", *grid.MODEL[1][2:]))
    data = build_default_conversion_pipeline().run(
        filename="table.pdf", raw_bytes=grid.statement(model, continuation=True), analysis_id="an_grid").analysis_data
    assert (data.bank_code, data.bank_branch, data.account_number) == ("237", "4321", "00976-1")
    assert data.preview_transactions[-1].description == "BANCO DO BRASIL"


@pytest.mark.parametrize("x", [264, 254])
def test_reference_margin_does_not_truncate_another_history(monkeypatch, x):
    label = "PAGAMENTO DO FORNECEDOR ALFA"
    raw = render(monkeypatch, replace={(99, 650): "", (264, 626): ""}, extra=[(111, 650, label), (x, 626, "0048")])
    assert [(row.description, row.external_reference_id) for row in parse_pdf_transactions(raw).canonical_transactions] == [
        (label, "0047"), ("RECEBIMENTO", "0048")]


def test_date_below_the_baseline_belongs_to_its_row(monkeypatch):
    model = grid.MODEL + (("", "MESMO DIA", 100, "0049"),)
    raw = render(monkeypatch, model=model, replace={(24, 626): ""}, extra=[(24, 622, "02/01/2031")])
    assert [r.date for r in parse_pdf_transactions(raw).transactions] == ["2030-12-28", "2031-01-02", "2031-01-02"]


def test_total_accepts_concordant_direction_suffixes(monkeypatch):
    raw = render(monkeypatch, replace={(351, 520): "1.234,56C", (433, 520): "1.234,56D"})
    assert parse_pdf_transactions(raw).parse_metrics["financial_controls_validated"] == 1


@pytest.mark.parametrize("label", ["Ag: 7777 | CC: 00976-1", "Conta Corrente: 98765-4"])
def test_continuation_with_a_different_owner_is_not_merged(monkeypatch, label):
    original = grid.positioned_pdf

    def other(pages):
        pages[1][:0] = [(24, 740, label), (24, 720, "Folha 2 / 2")]
        return original(pages)

    monkeypatch.setattr(grid, "positioned_pdf", other)
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(grid.statement(continuation=True))


@pytest.mark.parametrize("separate", [False, True])
def test_continuation_keeps_source_offsets_and_review(monkeypatch, separate):
    original = grid.positioned_pdf

    def within(pages):
        pages[-1] = [(x, y, {"10/01/2031": "03/01/2031", "11/01/2031": "04/01/2031"}.get(s, s))
                     for x, y, s in pages[-1]]
        return original(pages)

    monkeypatch.setattr(grid, "positioned_pdf", within)
    result = parse_pdf_transactions(grid.statement(section="Últimos Lançamentos", separate=separate))
    assert [t.amount for t in result.transactions] == [-1234.56, 1234.56, 2]
    assert result.parse_metrics["financial_controls_validated"] == 0
    assert result.parse_metrics["export_recommendation"] == "review_recommended"
    assert [block["posting_currency"] for block in result.block_evidence] == ["BRL", "BRL"]
    assert "OUTRO" in result.extracted_text
    for row in result.canonical_transactions:
        page, line = row.source_line_refs[0]
        assert row.description in result.source_page_texts[page - 1].splitlines()[line - 1]
