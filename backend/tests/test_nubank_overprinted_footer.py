"""Only a completely identified final contact page can be set aside."""
from dataclasses import replace

import pytest

from app.application.document_extraction_models import ExtractedLine, ExtractedPage
from app.application.errors import OcrFinancialAmbiguityError
from app.application.parsers.pdf.layout_specific.nubank_daily import _parse
from tests.test_nubank_ocr_daily_blocks import nubank_extraction


def with_footer(*, pagination="4 de 4", suffix=(), same_layer=True, provider="native_pdfium_text"):
    source = nubank_extraction()
    records = [
        ("Caso a solução não atenda, fale com a ouvidoria", .09, .20),
        ("Atendimento em dias úteis", .09, .218),
        ("Extrato gerado dia 01 de outubro de 2026", .18, .24),
        (pagination, .86, .24), *suffix,
    ]
    lines = [replace(line, page_number=4) for line in source.pages[2].lines[:3]]
    for n, (text, x, y) in enumerate(records, 4):
        doubled = "".join(letter*2 if not letter.isspace() else letter for letter in text)
        lines.append(ExtractedLine(f"p4-{n}", 4, n, doubled if same_layer or n != 5 else text,
                                   bbox={"left": x, "top": y, "width": .09, "height": .009}))
    return replace(source, pages=[*source.pages, ExtractedPage(4, lines)], provider=provider)


@pytest.mark.parametrize("extra", ["29 SET 2026", "99,00", "Pagamento", "Outra conta"])
def test_the_prefix_before_the_currency_cannot_hide_a_posting_or_another_owner(extra):
    source = with_footer()
    page = source.pages[-1]
    cells = [*page.lines[:2], replace(page.lines[1], id="extra", text=extra), *page.lines[2:]]
    lines = [replace(c, line_index=i) for i, c in enumerate(cells, 1)]
    with pytest.raises(OcrFinancialAmbiguityError):
        _parse(replace(source, pages=[*source.pages[:-1], replace(page, lines=lines)]), native=True)


def test_repeated_glyphs_on_the_contact_page_leave_all_daily_rows_and_checks_intact():
    rows, checks = _parse(with_footer(), native=True)
    expected, controls = _parse(nubank_extraction(), native=True)
    assert [r.transaction for r in rows] == [r.transaction for r in expected]
    assert len(rows) == 5 and checks == controls
    assert checks["document_start"] == "2026-09-01"
    assert checks["document_end"] == "2026-09-30"
    assert checks["posting_currency"] == "BRL"
    assert not any(4 in {p for p, _ in row.source_line_refs} for row in rows)


@pytest.mark.parametrize("options", [
    {"pagination": "4 de 5"}, {"suffix": [("29 SET 2026", .10, .32), ("12,50", .86, .32)]},
    {"same_layer": False}, {"provider": "aws_textract"},
    {"suffix": [("Pagamento recebido pelo Pix", .20, .31)]},
])
def test_unconfirmed_footers_cannot_mask_a_possible_later_block(options):
    with pytest.raises(OcrFinancialAmbiguityError):
        _parse(with_footer(**options), native=True)
