"""Fictitious OCR tables with dated controls and future entries on a separate page."""
from dataclasses import replace

import pytest

from app.application import pdf_parser
from app.application.errors import InvalidFileContentError
from tests.test_recovery_sweep_ocr import extraction
from tests.test_sicoob_statement_context import modern_cells


def source_with_tail(*, future=False, extra=()):
    first = [cell for cell in modern_cells(descending=True, expiry=False) if cell[2] < .64]
    second = [("02/08/2026, 16:45", .04, .02), ("SICOOB", .48, .02)]
    if future:
        second.append(("Lançamentos futuros", .12, .06))
    else:
        first = [cell for cell in first if cell[2] < .53]
    second.extend([
        ("Data", .06, .11), ("Documento", .12, .11), ("Histórico", .23, .11), ("Valor", .9, .11),
    ])
    if future:
        second.extend([
            ("04/07", .06, .16), ("DOC", .12, .16), ("Parcela prevista", .25, .16), ("R$ 12,00D", .84, .16),
            ("05/08", .06, .21), ("DOC", .12, .21), ("Recebimento previsto", .25, .21), ("R$ 12,00C", .84, .21),
        ])
    else:
        second.extend([
            ("30/06", .06, .16), ("SALDO BLOQUEADO ANTERIOR", .23, .16), ("R$ 0,00*", .84, .16),
            ("30/06", .06, .21), ("SALDO ANTERIOR", .23, .21), ("R$ 100,00 C", .84, .21),
        ])
    second.extend([("RESUMO", .13, .37), ("Saldo em conta", .08, .41), ("130,00C", .84, .41), *extra])
    s = extraction(first)
    return replace(s, pages=[s.pages[0], extraction(second, page=2).pages[0]])


def visual(source):
    result = pdf_parser._parse_scanned_pdf_with_textract_text_pages(source)
    return pdf_parser._original_visual_provenance(result, b"synthetic", b"render")


@pytest.mark.parametrize("future", [True, False])
def test_dated_non_posting_rows_are_accounted_for_individually(future):
    result = visual(source_with_tail(future=future))
    assert [t.amount for t in result.transactions] == [50, -10, -10]
    assert result.parse_metrics["verified_opening_balance"] == 100
    assert result.parse_metrics["verified_closing_balance"] == 130
    assert result.parse_metrics["scheduled_entries_excluded"] == (2 if future else 0)
    assert all(t.source_page == 1 for t in result.canonical_transactions)
    if future:
        assert "scheduled_transactions_excluded" in result.canonical_transactions[0].warnings


@pytest.mark.parametrize("extra", [
    [("01/07", .06, .49), ("Pix recebido", .25, .49), ("R$ 95,00C", .84, .49)],
    [("Lançamentos efetivados", .08, .25), ("02/07", .06, .30), ("Crédito", .25, .30), ("R$ 9,00C", .84, .30)],
    [("Conta: 88888-8", .08, .08)],
    [("Conta corrente: 88888-8", .08, .08)],
    [("AG: 9999", .08, .08)],
    [("COOP.: 8888-8", .08, .08)],
    [("O1/07", .06, .49), ("Pix recebido", .25, .49), ("R$ 95,00 C", .84, .49)],
    [("O1/07", .06, .118), ("Pix recebido", .25, .118), ("R$ 95,00 C", .84, .118)],
    [("R$ 8,80D", .85, .29)],
    [("02/07", .06, .33)],
])
def test_future_title_cannot_authorize_orphan_or_resumed_cash(extra):
    with pytest.raises(InvalidFileContentError):
        visual(source_with_tail(future=True, extra=extra))


@pytest.mark.parametrize("future", [False, True])
@pytest.mark.parametrize("text", ["R$ 95.00 C", "R$ 95,0O C", "95,00 C"])
def test_unreadable_amount_below_summary_is_not_a_control(future, text):
    extra = [("O1/07", .06, .49), ("Pix recebido", .25, .49), (text, .84, .49)]
    with pytest.raises(InvalidFileContentError):
        visual(source_with_tail(future=future, extra=extra))


def test_glued_signs_cannot_hide_an_unmatched_terminal_row():
    source = source_with_tail(extra=[("O1/07", .06, .49), ("PIX", .25, .49), ("R$ 95,00C", .84, .49)])
    first, last = source.pages
    last = replace(last, lines=[replace(line, text=line.text.replace(",00 C", ",00C")) for line in last.lines])
    with pytest.raises(InvalidFileContentError):
        visual(replace(source, pages=[first, last]))


def test_future_period_cannot_supply_missing_year_of_postings():
    source = source_with_tail(future=True, extra=[("Período: 01/07/2025 - 31/07/2025", .1, .09)])
    first, last = source.pages
    first = replace(first, lines=[line for line in first.lines if line.bbox["top"] != .17])
    with pytest.raises(InvalidFileContentError):
        visual(replace(source, pages=[first, last]))


def test_future_memo_in_posted_row_is_not_a_section_heading():
    source = extraction([("Lançamentos futuros" if t == "PIX RECEBIDO" else t, x, y)
                         for t, x, y in modern_cells()])
    assert [row.amount for row in visual(source).transactions] == [50, -10, -10]


def references(second=.15, witness=True):
    cells = modern_cells()
    if witness:
        cells.append(("72 8", .114, .435))
    cells.extend([("14", .114, .325), ("2", second, .325)])
    source = extraction(cells)
    page = source.pages[0]
    lines = [replace(line, bbox={**line.bbox, "width": .018}) if line.text in {"14", "2"} else line
             for line in page.lines]
    return replace(source, pages=[replace(page, lines=lines)])


def test_reference_fragments_require_one_column_one_row_and_a_matching_printed_pattern():
    result = visual(references())
    row = result.canonical_transactions[0]
    assert row.external_reference_id == "14 2"
    assert "manual_review_recommended" in row.warnings
    assert len(row.source_line_refs) >= 5


@pytest.mark.parametrize("changes", [{"second": .20}, {"second": .12}, {"witness": False}])
def test_ambiguous_or_unwitnessed_references_remain_blocked(changes):
    with pytest.raises(InvalidFileContentError):
        visual(references(**changes))


@pytest.mark.parametrize("top", [.27, .38, .440])
def test_control_or_unassigned_reference_is_not_a_witness(top):
    source = references()
    page = source.pages[0]
    lines = [replace(line, bbox={**line.bbox, "top": top}) if line.text == "72 8" else line for line in page.lines]
    with pytest.raises(InvalidFileContentError):
        visual(replace(source, pages=[replace(page, lines=lines)]))


def split_header(*extra, first_label="Cooperativa:"):
    cells = [c for c in modern_cells() if not c[0].startswith(("Cooperativa:", "Conta:"))]
    cells += [(first_label, .05, .11), ("0012 - 3 / COOPERATIVA DE TESTE", .26, .11),
              ("Conta:", .05, .14), ("1.234-5 / EMPRESA DE TESTE", .26, .14), *extra]
    return extraction(sorted(cells, key=lambda c: c[2]))


def test_split_labels_are_bound_by_geometry_and_the_period_by_the_reader():
    from app.application.parsers.pdf.ofx_evidence import statement_headers
    from app.application.parsers.service import ParsedDocument

    source = split_header(("Cooperativa: 0567-8", .05, .195), first_label="Agência:")
    result = visual(source)
    parsed = ParsedDocument(file_type="pdf", transactions=result.transactions, source_extraction=source,
                            layout_inference_name=result.layout.layout_name, parse_metrics=result.parse_metrics,
                            extracted_text=result.extracted_text)
    facts = statement_headers(parsed)["statement-1"]
    assert (facts["bank_branch"], facts["account_number"]) == ("0012-3", "1.234-5")
    assert result.parse_metrics["document_start"] == "2026-07-01"
    assert result.parse_metrics["document_end"] == "2026-07-31"
    assert facts["currencies"] == ["BRL"]


@pytest.mark.parametrize("extra", [
    [("8.765-4 / OUTRA EMPRESA", .75, .14)],
    [("Conta:", .05, .19), ("8.765-4 / OUTRA EMPRESA", .24, .19)],
    [("Conta: 8.765-4", .05, .19)],
    [("Conta corrente: 8.765-4 / OUTRO", .05, .19)],
    [("CC: 8.765-4", .05, .19)],
    [("Coop.: 5544-3", .05, .19)],
])
def test_conflicting_split_account_must_not_select_a_destination(extra):
    from app.application.parsers.pdf.sicoob_sections import split_account

    with pytest.raises(InvalidFileContentError):
        split_account(split_header(*extra))


@pytest.mark.parametrize("inline", [False, True])
def test_cooperative_is_not_an_agency_even_if_the_header_has_a_single_location(inline):
    from app.application.parsers.pdf.ofx_evidence import statement_headers
    from app.application.parsers.service import ParsedDocument

    source = extraction(modern_cells()) if inline else split_header()
    result = visual(source)
    parsed = ParsedDocument(file_type="pdf", transactions=result.transactions, source_extraction=source,
                            layout_inference_name=result.layout.layout_name, parse_metrics=result.parse_metrics,
                            extracted_text=result.extracted_text)
    facts = statement_headers(parsed)["statement-1"]
    assert "bank_branch" not in facts
    assert facts["cooperative"] == ("1234-0" if inline else "0012-3")
    assert facts["account_number"] == ("12345-6" if inline else "1.234-5")


def test_agency_alone_keeps_its_spaced_check_digit_in_the_alternate_reader():
    from app.application.parsers.pdf.ofx_evidence import statement_headers
    from app.application.parsers.service import ParsedDocument

    source = split_header(first_label="Agência:")
    result = visual(source)
    parsed = ParsedDocument(file_type="pdf", transactions=result.transactions, source_extraction=source,
                            layout_inference_name=result.layout.layout_name, parse_metrics=result.parse_metrics,
                            extracted_text=result.extracted_text)
    facts = statement_headers(parsed)["statement-1"]
    assert (facts["bank_branch"], facts["account_number"]) == ("0012-3", "1.234-5")
    assert "cooperative" not in facts and "conflicts" not in facts


def test_cooperative_and_explicit_agency_have_distinct_roles():
    from app.application.parsers.pdf.sicoob_sections import split_account

    assert split_account(split_header(("Agência: 0600-5", .05, .195))) == {
        "bank_branch": "0600-5", "cooperative": "0012-3", "account_number": "1.234-5",
    }


@pytest.mark.parametrize("branch", ["0600", "ilegível"])
def test_incomplete_agency_does_not_hide_conflicting_accounts(branch):
    from app.application.parsers.pdf.sicoob_sections import split_account

    source = split_header((f"Agência: {branch}", .05, .18), ("Conta corrente: 8.765-4 / OUTRO", .05, .20))
    with pytest.raises(InvalidFileContentError):
        split_account(source)


def test_incomplete_first_header_cannot_hide_conflicting_accounts_on_the_next_page():
    from app.application.parsers.pdf.sicoob_sections import split_account

    first = split_header(("Agência: ilegível", .05, .18))
    second = replace(extraction(modern_cells()).pages[0], page_number=2)
    with pytest.raises(InvalidFileContentError):
        split_account(replace(first, pages=[*first.pages, second]))


@pytest.mark.parametrize("layout", ["sicoob_modern_printed_cash_columns_v1", "sicoob_extrato_conta_corrente_moderno_v1"])
def test_agency_guidance_keeps_the_balance_warning_and_respects_manual_destination(layout):
    from app.application.pdf_review_guidance import build_pdf_review_guidance

    analysis = {"file_type": "pdf", "layout_inference_name": layout,
                "pdf_processing_metrics": {"balance_consistency_failed": 1}}
    result = build_pdf_review_guidance(analysis)
    assert result["category"] == "financial_discrepancy"
    assert "agência" in result["message"]
    analysis["convert_bank_branch"] = "0300"
    assert "agência" not in build_pdf_review_guidance(analysis)["message"]


def test_excluded_annex_cannot_supply_statement_identity():
    from app.application.parsers.pdf.ofx_evidence import statement_headers
    from app.application.parsers.service import ParsedDocument

    first = extraction([c for c in modern_cells() if not c[0].startswith(("Conta:", "Cooperativa:"))])
    annex = replace(split_header().pages[0], page_number=2)
    source = replace(first, pages=[*first.pages, annex])
    parsed = ParsedDocument(file_type="pdf", transactions=[], source_extraction=source,
                            source_page_texts=["Extrato", "Anexo"], layout_inference_name="sicoob_modern_printed_cash_columns_v1",
                            document_parts=[{"id": "main", "pages": [1], "included_in_statement": True},
                                            {"id": "extra", "pages": [2], "included_in_statement": False}])
    facts = statement_headers(parsed)["main"]
    assert "bank_branch" not in facts and "account_number" not in facts


def test_incomplete_identity_does_not_use_history_or_ambiguous_digits():
    from app.application.parsers.pdf.sicoob_sections import split_account

    source = split_header()
    page = source.pages[0]
    lines = [replace(line, text="1.234-56 / TESTE") if line.text.startswith("1.234-") else line
             for line in page.lines]
    assert split_account(replace(source, pages=[replace(page, lines=lines)])) is None
