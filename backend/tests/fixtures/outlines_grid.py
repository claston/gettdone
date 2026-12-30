"""Generate synthetic print paths from the standard PDF Helvetica font."""

import ctypes
from io import BytesIO

import pypdfium2 as pdfium
import pypdfium2.raw as lib
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject


def _glyph(font, char):
    glyph = lib.FPDFFont_GetGlyphPath(font, ord(char), 10)
    x, y, width = ctypes.c_float(), ctypes.c_float(), ctypes.c_float()
    assert lib.FPDFFont_GetGlyphWidth(font, ord(char), 1, width)
    segments = []
    for i in range(lib.FPDFGlyphPath_CountGlyphSegments(glyph)):
        segment = lib.FPDFGlyphPath_GetGlyphPathSegment(glyph, i)
        assert lib.FPDFPathSegment_GetPoint(segment, x, y)
        segments.append((lib.FPDFPathSegment_GetType(segment), x.value, y.value))
    return width.value, segments


def _word(font, text, x, y, color, other=None, ratio=0.86):
    for char in text:
        if char == " ":
            x += 2.7
            continue
        alternate = char == "B" and other is not None
        width, path = _glyph(other if alternate else font, char)
        if alternate:
            width *= ratio
            path = [(kind, ratio * a, b) for kind, a, b in path]
        tokens = [color]
        curves = 0
        for kind, a, b in path:
            tokens.append(f"{x + 9 * a:.4f} {y + 9 * b:.4f}")
            if kind == lib.FPDF_SEGMENT_BEZIERTO:
                curves += 1
                if curves == 3:
                    tokens.append("c")
                    curves = 0
            else:
                tokens.append("m" if kind == lib.FPDF_SEGMENT_MOVETO else "l")
        yield " ".join([*tokens, "f"])
        x += 9 * width


def print_grid(*, scale=1, fault="", two=False):
    grid = [
        ("05/03/2031", "PIX", "EXEMPLO", "000.000.000-00", "11,00", ""),
        ("04/03/2031", "SALDO TOTAL DISPONIVEL DIA", "", "", "", "95,00"),
        ("04/03/2031", "COMPRA", "EMPRESA TESTE", "000.000.000-00", "-5,00", ""),
        ("03/03/2031", "SALDO TOTAL DISPONIVEL DIA", "", "", "", "100,00"),
        ("03/03/2031", "RECEBIMENTO", "", "", "20,00", ""),
        ("02/03/2031", "SALDO TOTAL DISPONIVEL DIA", "", "", "", "80,00"),
        ("02/03/2031", "PIX", "", "", "7,00", ""),
    ]
    if fault == "apostrophe":
        grid[0] = (*grid[0][:4], "11'00", "")
    serif = fault.startswith("serif")
    if serif:
        grid[4] = (*grid[4][:4], "30,00", "")
        grid[5] = (*grid[5][:-1], "70,00")
    if fault in {"letter", "serif"}:
        grid[0] = (*grid[0][:4], "11,0B", "")
    if fault in {"letter_date", "serif_date"}:
        grid[0] = ("0B/03/2031", *grid[0][1:])
    if fault.startswith("heading:"):
        grid.insert(0, ("05/03/2031", fault.removeprefix("heading:"), "", "", "11,00", ""))
    if fault == "missing":
        grid.pop(2)
    if fault == "duplicate":
        grid.insert(2, grid[2])
    if fault == "balance":
        grid[3] = (*grid[3][:-1], "100,01")
    if fault == "future":
        grid[0] = (grid[0][0], "AGENDAMENTO", *grid[0][2:])
    writer = PdfWriter()
    edges = (24, 90, 246, 375, 478, 538, 598)
    with pdfium.PdfDocument.new() as document:
        font = lib.FPDFText_LoadStandardFont(document, b"Helvetica")
        other = lib.FPDFText_LoadStandardFont(document, b"Times-Roman" if serif else b"Helvetica-Oblique")
        try:
            for page_no, group in enumerate((grid[:3], grid[3:]) if two else [grid]):
                commands = []
                for i, row in enumerate(group):
                    y = 720 - i * 18
                    for j, text in enumerate(row):
                        start = edges[j]
                        commands.append(f".82 g {start} {y - 5} {edges[j + 1] - start} .7 re f")
                        color = "0 g"
                        if j == 4 and text:
                            color = ".6 0 0 rg" if text.startswith("-") else "0 .35 0 rg"
                            if i == 2 and fault == "color":
                                color = "0 .35 0 rg"
                            if i == 0 and fault == "black":
                                color = "0 g"
                        if i == 0 and j == 4 and fault == "clip":
                            commands.append("q 0 0 460 780 re W n")
                        delta = 14 if i == 0 and j == 4 and fault in {"detached", "divided"} else 0
                        alternate = other if (serif or fault.startswith("letter")) and j in {0, 4} else None
                        commands.extend(_word(font, text, start + 2, y + delta, color, alternate, 0.77 if serif else 0.86))
                        if i == 0 and j == 4 and fault == "clip":
                            commands.append("Q")
                if fault == "divided":
                    commands.append(".82 g 90 729 508 .7 re f")
                if fault == "strike":
                    commands.append(".82 g 478 722.35 60 2.2 re f")
                if not page_no and fault == "overlay":
                    commands.append("1 g 478 715 60 16 re f")
                if not page_no and fault == "orphan":
                    commands.extend(_word(font, "-1,00", 480, 520, ".6 0 0 rg"))
                if not page_no and fault == "mask_sign":
                    commands.append(".82 g 479 686 5 1 re f")
                if fault == "tail":
                    commands.extend(_word(font, "OUTRA CONTA", 92, 480, "0 g"))
                page = writer.add_blank_page(width=620, height=790)
                stream = DecodedStreamObject()
                stream.set_data("\n".join(commands).encode("ascii"))
                page[NameObject("/Contents")] = writer._add_object(stream)
                page.scale_by(scale)
        finally:
            lib.FPDFFont_Close(other)
            lib.FPDFFont_Close(font)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()
