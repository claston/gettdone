from dataclasses import replace

import pytest

from app.application import pdf_parser
from app.application.document_extraction_models import ExtractedLine, ExtractedPage, ExtractedWord, RawDocumentExtraction
from app.application.errors import PdfFinancialValidationError
from app.application.parsers.pdf.sicredi_visual_cash import parse_sicredi_visual_cash
from app.application.parsers.pdf.statement_review import statement_review_scope


def tilted(*, slopes=(.012, .022), offset=0, fault="", weak=False):
    pages = []
    for number, tilt in enumerate(slopes, 1):
        words, lines = [], []
        def add(text, x, y, width=.052, confidence=99):
            idx = len(words)
            box = {"left": x+offset, "top": y+tilt*x, "height": .010, "width": width}
            word = ExtractedWord(f"p{number}w{idx}", number, idx, text, confidence, box)
            words.append(word)
            lines.append(ExtractedLine("l"+word.id, number, idx, text, confidence, box, (word.id,)))

        if number == 1:
            add("04/04/2026, 09:52", .08, .01)
            add("Sicredi", .12, .03)
            add("Cooperativa: 8901", .12, .05)
            add("Conta corrente: 45901-9", .12, .07)
            add("Dados referentes ao período 01/03/2026 a 31/03/2026", .12, .09)
        if number == 2 and fault.startswith("section:"):
            add(fault.removeprefix("section:"), .13, .10)
        if number == 2 and fault == "account":
            add("Conta corrente: 99999-1", .12, .07)
        if number == 2 and fault == "header_payment":
            add("01/03/2026 Débito R$ 8,00", .12, .07)
        for label, x, width in [("Data", .16, .03), ("Descrição", .35, .06), ("Documento", .62, .068),
                                ("Valor(R$)", .74, .06), ("Saldo(R$)", .83, .06)]:
            add(label, x, .14, width)
        if number == 1:
            add("Saldo", .225, .166)
            add("250,00", .84, .166, .05)
        for i in range(2):
            y = .194+.019*i
            balanced = 240 if i == 0 else 250
            if fault == "mismatch" and number == 2 and i == 1:
                balanced = 249
            if fault != "lost_date" or (number, i) != (2,0):
                add(f"0{number}/03/2026", .142, y, .066)
            add("Depósito" if i else "Débito", .224, y, confidence=70 if weak and number == 2 and i else 99)
            add("Exemplo", .29, y)
            if not i:
                add("000017", .617, y, .047, 70 if weak and number == 1 else 99)
            if number == 2 and not i:
                if fault == "loose":
                    add("-", .704, y, .01)
                if fault == "second_doc":
                    add("1234", .675, y, .03)
                if fault == "extra_value":
                    add("20,00", .751, y+.001, .049)
                if fault == "shift":
                    y += .011
            if number == 2 and i and fault.startswith("sign:"):
                add(fault.removeprefix("sign:"), .687, y, .012)
                add("10,00", .701, y, .099)
            else:
                add("10,00" if i else "-10,00", .75, y, .05)
            add(f"{balanced},00", .84, y, .05)
        if number == 2:
            add("Saldo da Conta", .22, .27)
            add("Valores atualizados em 01/04/2026", .19, .292)
            add("Saldo atual", .22, .31)
            add("R$ 456,00", .82, .31)
            if fault == "summary_orphan":
                add("R$ 28,00", .82, .36)
            if fault == "tail":
                add("08/03/2026", .142, .34, .066)
                add("22,00", .75, .34, .05)
        add(f"{number}/2", .92, .94, .03)
        pages.append(ExtractedPage(number, lines=lines, words=words))
    return RawDocumentExtraction("aws_textract", "fictional", pages, {})


@pytest.mark.parametrize("slopes,offset", [((.012,.022),0), ((-.017,.016),-.02), ((.026,-.023),.015)])
def test_rotated_pages_keep_document_cells_and_each_duplicate(slopes,offset):
    statement = parse_sicredi_visual_cash(tilted(slopes=slopes, offset=offset))
    assert [t.transaction.amount for t in statement.rows] == [-10, 10, -10, 10]
    assert [t.external_reference_id for t in statement.rows] == ["000017", None]*2
    assert [t.transaction.description for t in statement.rows] == ["Débito Exemplo", "Depósito Exemplo"]*2
    assert [t.source_page for t in statement.rows] == [1,1,2,2]
    assert all(t.source_regions for t in statement.rows)
    assert statement.document_period == ("2026-03-01", "2026-03-31")
    assert statement.opening == statement.closing == 250 and statement.closing_from_posting
    assert statement.printed_balance_checks == 4


@pytest.mark.parametrize("fault", ["lost_date", "shift", "loose", "second_doc", "extra_value", "tail",
                                   "summary_orphan", "account", "header_payment"])
def test_body_or_appendix_conflicts_cannot_hide_in_review(fault):
    with statement_review_scope(), pytest.raises(PdfFinancialValidationError):
        parse_sicredi_visual_cash(tilted(fault=fault))


@pytest.mark.parametrize("slopes", [(0,0), (.012,.022)])
@pytest.mark.parametrize("title", ["Lançamentos futuros", "Transações futuras", "Agendamentos", "Operações pendentes",
                                   "CC: 12345-0", "C/C: 12345-0", "Ag.: 7777 CC: 12345-0", "Cta. 12345-6"])
def test_unsettled_section_or_other_identity_is_not_a_continuation(slopes, title):
    with statement_review_scope(), pytest.raises(PdfFinancialValidationError):
        parse_sicredi_visual_cash(tilted(slopes=slopes, fault="section:" + title))


@pytest.mark.parametrize("sign", ["−", "–", "—", "﹣", "＋", "-"])
def test_floating_signs_are_not_document_references(sign):
    with statement_review_scope(), pytest.raises(PdfFinancialValidationError):
        parse_sicredi_visual_cash(tilted(fault="sign:" + sign))


def test_mismatch_preserves_signs_and_recommends_review():
    with statement_review_scope() as warnings:
        statement = parse_sicredi_visual_cash(tilted(fault="mismatch"))
    assert warnings and statement.validation_failed
    assert statement.rows[-1].transaction.amount == 10 and statement.closing == 249


def test_weak_words_mark_only_their_own_text_fields():
    result = pdf_parser._parse_textract_text_pages(tilted(weak=True))
    rows = result.canonical_transactions
    assert [i for i,t in enumerate(rows) if "ocr_reference_confidence_unconfirmed" in t.warnings] == [0]
    assert [i for i,t in enumerate(rows) if "ocr_description_confidence_unconfirmed" in t.warnings] == [3]
    assert result.parse_metrics["ocr_review_fields_count"] == result.parse_metrics["ocr_review_rows_count"] == 2
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


def test_cooperative_is_not_an_agency_and_number_is_bound_only_to_the_header():
    from app.application.parsers.pdf.ofx_evidence import statement_headers
    from app.application.parsers.service import ParsedDocument

    source = tilted()
    result = pdf_parser._parse_textract_text_pages(source)
    parsed = ParsedDocument(file_type="pdf", transactions=result.transactions, source_extraction=source,
                            layout_inference_name=result.layout.layout_name, parse_metrics=result.parse_metrics,
                            source_page_texts=result.source_page_texts, extracted_text=result.extracted_text)
    facts = statement_headers(parsed)["statement-1"]
    assert facts["account_number"] == "45901-9" and "bank_branch" not in facts


def test_continuation_cannot_disappear_or_inherit_a_different_ledger():
    source = tilted()
    with pytest.raises(PdfFinancialValidationError):
        parse_sicredi_visual_cash(replace(source, pages=source.pages[:1]))
    with pytest.raises(PdfFinancialValidationError):
        parse_sicredi_visual_cash(replace(source, pages=[source.pages[0], source.pages[0]]))
