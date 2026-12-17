"""Attach visually aligned description cells to the grouped movement above them."""

import re
from dataclasses import replace

from app.application.normalization.pdf_grouped_line_rules import should_ignore_grouped_line
from app.application.normalization.pdf_row_match_rules import is_amount_only_row
from app.application.normalization.text import normalize_upper_text
from app.application.parsers.pdf.models import _ParsedTransaction, _PdfLine

_COLUMN = re.compile(r"\S(?:.*?\S)?(?= {3,}|$)")
_CNPJ_BASE = re.compile(r"\b\d{2}\.\d{3}\.\d{3}$")
_CNPJ_BRANCH = re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-$")
_HEADINGS = {
    "DATA HISTORICO VALOR (R$) SALDO (R$)",
    "DATA DESCRICAO DOCUMENTO CREDITO (R$) DEBITO (R$) SALDO (R$)",
}


def repeated_column_indexes(lines: list[_PdfLine]) -> set[int]:
    """Only a repeated, complete column sequence establishes a table heading."""
    repeated = set()
    seen = set()
    for i, line in enumerate(lines):
        if not line.text.lstrip().upper().startswith("DATA"):
            continue
        heading = ""
        for j in range(i, len(lines)):
            if lines[j].page_number != line.page_number:
                break
            heading = (heading + " " + normalize_upper_text(lines[j].text)).strip()
            if heading in _HEADINGS:
                if heading in seen:
                    repeated.update(range(i, j + 1))
                seen.add(heading)
                break
            if not any(candidate.startswith(heading + " ") for candidate in _HEADINGS):
                break
    return repeated


def extend_grouped_description(
    row: _ParsedTransaction, lines: list[_PdfLine], index: int, structural: set[int]
) -> tuple[_ParsedTransaction, int]:
    anchor = lines[index]
    columns = list(_COLUMN.finditer(anchor.text))
    if len(columns) != 3 or not is_amount_only_row(columns[-1][0]):
        return row, index

    _, details, amount = columns
    description = row.transaction.description
    references = list(row.source_line_refs or ((anchor.page_number, anchor.line_number),))
    last = index
    for next_index in range(index + 1, len(lines)):
        line = lines[next_index]
        # The layout reader can insert one blank line between adjacent baselines.
        if next_index in structural or line.page_number != anchor.page_number or line.line_number - lines[last].line_number > 2:
            break
        cells = list(_COLUMN.finditer(line.text))
        if len(cells) != 1 or cells[0].start() != details.start() or cells[0].end() >= amount.start():
            break
        text = cells[0][0]
        if is_amount_only_row(text) or should_ignore_grouped_line(normalize_upper_text(text)):
            break
        # Text wrapping can split the branch or check digits of a printed CNPJ.
        split_cnpj = (_CNPJ_BASE.search(description) and re.match(r"^/\d{4}-", text)) or (
            _CNPJ_BRANCH.search(description) and re.match(r"^\d{2}\b", text)
        )
        description += text if split_cnpj else f" {text}"
        references.append((line.page_number, line.line_number))
        last = next_index

    if last == index:
        return row, index
    return replace(
        row,
        transaction=replace(row.transaction, description=description),
        source_line_refs=tuple(references),
    ), last


def apply_positioned_descriptions(
    original: list[_ParsedTransaction], positioned: list[_ParsedTransaction]
) -> list[_ParsedTransaction]:
    original_anchors = [(row.source_page, row.source_line) for row in original]
    positioned_anchors = [(row.source_page, row.source_line) for row in positioned]
    if (
        original_anchors != positioned_anchors
        or len(set(original_anchors)) != len(original_anchors)
        or not any(row.source_line_refs for row in positioned)
    ):
        return original

    # A description can influence inferred signs in the grouped parser. The
    # positioned pass supplies descriptions and their evidence only.
    return [
        replace(
            row,
            transaction=replace(row.transaction, description=details.transaction.description),
            source_line_refs=details.source_line_refs or row.source_line_refs,
        )
        for row, details in zip(original, positioned, strict=True)
    ]
