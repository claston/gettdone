import pytest

from app.application.document_extraction_models import (
    ExtractedCell,
    ExtractedLine,
    ExtractedPage,
    ExtractedTable,
    RawDocumentExtraction,
)
from app.application.errors import InvalidFileContentError
from app.application.textract_transaction_adapter import adapt_textract_extraction_to_transactions


def test_adapter_extracts_transactions_from_table_header_with_accents() -> None:
    extraction = RawDocumentExtraction(
        provider="aws_textract",
        document_hash="h1",
        pages=[
            ExtractedPage(
                page_number=1,
                tables=[
                    ExtractedTable(
                        id="t1",
                        page_number=1,
                        table_index=1,
                        rows=[
                            [
                                ExtractedCell(1, 1, "Data"),
                                ExtractedCell(1, 2, "Descrição"),
                                ExtractedCell(1, 3, "Crédito"),
                                ExtractedCell(1, 4, "Débito"),
                            ],
                            [
                                ExtractedCell(2, 1, "01/04/2026", bbox={"left": 0.1, "top": 0.3, "width": 0.1, "height": 0.02}),
                                ExtractedCell(2, 2, "PIX RECEBIDO", bbox={"left": 0.2, "top": 0.3, "width": 0.3, "height": 0.04}),
                                ExtractedCell(2, 3, "10,00", bbox={"left": 0.7, "top": 0.3, "width": 0.1, "height": 0.02}),
                                ExtractedCell(2, 4, ""),
                            ],
                        ],
                    )
                ],
            )
        ],
        metrics={},
    )
    result = adapt_textract_extraction_to_transactions(extraction)

    assert len(result.transactions) == 1
    assert result.transactions[0].amount == 10.0
    assert result.canonical_transactions[0].source_parser == "textract_table"
    assert len(result.canonical_transactions[0].source_regions) == 3
    assert result.canonical_transactions[0].source_regions[1].height == 0.04


def test_adapter_extracts_transactions_from_table_header_without_accents() -> None:
    extraction = RawDocumentExtraction(
        provider="aws_textract",
        document_hash="h1b",
        pages=[
            ExtractedPage(
                page_number=1,
                tables=[
                    ExtractedTable(
                        id="t1b",
                        page_number=1,
                        table_index=1,
                        rows=[
                            [
                                ExtractedCell(1, 1, "Data"),
                                ExtractedCell(1, 2, "Descricao"),
                                ExtractedCell(1, 3, "Valor"),
                            ],
                            [
                                ExtractedCell(2, 1, "02/04/2026"),
                                ExtractedCell(2, 2, "TED ENVIADA"),
                                ExtractedCell(2, 3, "-25,00"),
                            ],
                        ],
                    )
                ],
            )
        ],
        metrics={},
    )
    result = adapt_textract_extraction_to_transactions(extraction)

    assert len(result.transactions) == 1
    assert result.transactions[0].amount == -25.0
    assert result.canonical_transactions[0].source_parser == "textract_table"


def test_adapter_falls_back_to_table_row_candidate_when_header_missing() -> None:
    extraction = RawDocumentExtraction(
        provider="aws_textract",
        document_hash="h2",
        pages=[
            ExtractedPage(
                page_number=1,
                tables=[
                    ExtractedTable(
                        id="t2",
                        page_number=1,
                        table_index=1,
                        rows=[
                            [
                                ExtractedCell(1, 1, "05/04/2026"),
                                ExtractedCell(1, 2, "TARIFA BANCARIA"),
                                ExtractedCell(1, 3, "-8,90"),
                            ]
                        ],
                    )
                ],
            )
        ],
        metrics={},
    )
    result = adapt_textract_extraction_to_transactions(extraction)

    assert len(result.transactions) == 1
    assert result.canonical_transactions[0].source_parser == "textract_table_row"
    assert "textract_table_row_candidate" in result.canonical_transactions[0].warnings


def test_adapter_falls_back_to_line_window_candidate() -> None:
    extraction = RawDocumentExtraction(
        provider="aws_textract",
        document_hash="h3",
        pages=[
            ExtractedPage(
                page_number=1,
                lines=[
                    ExtractedLine(id="l1", page_number=1, line_index=1, text="06/04/2026"),
                    ExtractedLine(id="l2", page_number=1, line_index=2, text="TRANSFERENCIA CLIENTE"),
                    ExtractedLine(id="l3", page_number=1, line_index=3, text="+1.250,00"),
                ],
            )
        ],
        metrics={},
    )
    result = adapt_textract_extraction_to_transactions(extraction)

    assert len(result.transactions) == 1
    assert result.canonical_transactions[0].source_parser == "textract_line_window"
    assert "manual_review_recommended" in result.canonical_transactions[0].warnings


def test_adapter_raises_friendly_error_when_no_candidate_found() -> None:
    extraction = RawDocumentExtraction(provider="aws_textract", document_hash="h4", pages=[ExtractedPage(page_number=1)], metrics={})
    with pytest.raises(InvalidFileContentError):
        adapt_textract_extraction_to_transactions(extraction)


@pytest.mark.parametrize("title", ["Período: 31/12/1999 a 29/02/2000", "Emissão: 30/03/2000", ""])
def test_ocr_short_date_uses_the_period_above_its_own_grid(title):
    lines = [ExtractedLine("title", 1, 1, title)] if title else []
    lines += [ExtractedLine("day1", 1, 2, "31/12 PIX RECEBIDO 10,00"), ExtractedLine("day2", 1, 3, "29/02 TARIFA -2,00")]
    extraction = RawDocumentExtraction("synthetic", "dates", [ExtractedPage(1, lines=lines)], {})
    if title.startswith("Período"):
        result = adapt_textract_extraction_to_transactions(extraction)
        assert [(t.date, t.amount, t.source_line) for t in result.canonical_transactions] == [
            ("1999-12-31", 10, 2), ("2000-02-29", -2, 3)]
    else:
        with pytest.raises(InvalidFileContentError):
            adapt_textract_extraction_to_transactions(extraction)


@pytest.mark.parametrize("second", ["Período: 04/2025", "Período: ilegível",
                                    "Período: 01/04/2024 a 30/04/2024 05/04/2024 PIX RECEBIDO 30,00"])
def test_ocr_period_is_a_boundary_and_cannot_hide_a_posting(second):
    text = ("Período: 01/04/2024 a 30/04/2024", "01/04 PIX RECEBIDO 10,00", second, "02/04 TARIFA -2,00")
    lines = [ExtractedLine(str(i), 1, i, value) for i, value in enumerate(text, 1)]
    extraction = RawDocumentExtraction("synthetic", "dates", [ExtractedPage(1, lines=lines)], {})
    if second == "Período: 04/2025":
        result = adapt_textract_extraction_to_transactions(extraction)
        assert [(t.date, t.amount) for t in result.transactions] == [("2024-04-01", 10), ("2025-04-02", -2)]
    else:
        with pytest.raises(InvalidFileContentError):
            adapt_textract_extraction_to_transactions(extraction)


@pytest.mark.parametrize("interior", [True, False])
def test_ocr_grid_cannot_span_two_periods(interior):
    def box(top, left=0.1):
        return {"left": left, "top": top, "width": 0.10, "height": 0.02}

    titles = [ExtractedLine("a", 1, 1, "Período: 04/2024", bbox=box(0.04))]
    if interior:
        titles.append(ExtractedLine("b", 1, 2, "Período: 04/2025", bbox=box(0.35)))
    text = [["Data", "Descrição", "Valor"], ["01/04", "PIX RECEBIDO", "10,00"], ["02/04", "TARIFA", "-2,00"]]
    cells = [[ExtractedCell(i, j, v, bbox=box(0.10 + i * 0.1, 0.05 + 0.2 * j))
              for j, v in enumerate(row, 1)] for i, row in enumerate(text, 1)]
    page = ExtractedPage(1, lines=titles, tables=[ExtractedTable(id="t", page_number=1, table_index=1, rows=cells)])
    extraction = RawDocumentExtraction("synthetic", "dates", [page], {})
    if interior:
        with pytest.raises(InvalidFileContentError):
            adapt_textract_extraction_to_transactions(extraction)
    else:
        result = adapt_textract_extraction_to_transactions(extraction)
        assert [(t.date, t.amount) for t in result.transactions] == [("2024-04-01", 10), ("2024-04-02", -2)]
