"""Visible outlines can confirm a missing OCR cell. Balances cannot vote."""
import hashlib
import io
from dataclasses import replace

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

from app.application import pdf_parser
from app.application.document_extraction_models import ExtractedWord
from app.application.errors import PdfFinancialValidationError
from app.application.parsers.pdf.bb_cash_ocr import parse_bb_cash_ocr
from app.application.parsers.pdf.bb_printed_marks import recover_printed_marks
from tests.test_recovery_sweep_ocr import extraction


def sample(*, dissent=False, covered=False, mismatch=False, count=4, shift=0, stray=False, hidden_balance=False, overlay=None):
    cells = [
        ("Cliente Conta atual Dt. balancete Dt. movimento Ag. origem", .1, .02),
        ("Histórico", .4, .05), ("Documento", .69, .05), ("Valor R$", .81, .05), ("Saldo", .88, .05),
        ("31/01/2025", .1, .1), ("Saldo Anterior", .4, .1), ("0,00 C", .88, .1),
    ]
    commands = []
    for i in range(count):
        top = .20 + i * .06
        tag = "D" if i == 1 and dissent else "C"
        amount = "12,50" if i == 0 else "12,50 " + tag
        cells.extend([(f"0{i+1}/02/2025", .1, top), ("333 Operação", .4, top),
                      (str(200+i), .68, top), (amount, .81, top)])
        if i == 0 and hidden_balance:
            cells.append(("C", .907, top))
        y = round(1000*(1-top))-8
        # The symbols are synthetic, their meaning is given by other visible
        # occurrences on this page. All digits are intentionally different.
        def digits(x):
            return " ".join(f"{x+6*j} {y} m {x+7*j+1} {y} l {x+6*j} {y+7} l h" for j in range(5))
        pos = 861 + (shift if i == 0 else 0)
        path = f"{digits(814)} {pos} {y} m {pos+8} {y} l {pos} {y+8} l h"
        if i == 0 and hidden_balance:
            path += f" {digits(875)} 908 {y} m 916 {y} l 908 {y+8} l h"
        commands.append(path+" f")
        if i == 0 and covered:
            commands.append(f"q 1 g 859 {y-1} 14 12 re f Q")
        if i == 0 and stray:
            commands.append(path+" f")
        if i == 0 and overlay:
            commands.append(f"{overlay} {y} m {overlay+2} {y} l {overlay} {y+7} l h f")
    total = count * 12.5 + int(mismatch)
    cells.extend([("28/02/2025", .1, .8), ("999 SALDO", .4, .8), (f"{total:.2f} C".replace(".", ","), .88, .8)])
    writer = PdfWriter()
    page = writer.add_blank_page(width=1000, height=1000)
    stream = DecodedStreamObject()
    stream.set_data("\n".join(commands).encode())
    page[NameObject("/Contents")] = writer._add_object(stream)
    output = io.BytesIO()
    writer.write(output)
    raw = output.getvalue()
    source = extraction(cells)
    page = source.pages[0]
    words, lines = [], []
    for n, line in enumerate(page.lines):
        box = dict(line.bbox)
        if box["left"] == .81:
            box["width"] = .059 if line.text.endswith(("C", "D")) else .046
        word = ExtractedWord(f"w{n}", 1, n, line.text, 98, box, "PRINTED")
        words.append(word)
        lines.append(replace(line, word_ids=(word.id,), bbox=box))
    return raw, replace(source, document_hash=hashlib.sha256(raw).hexdigest(),
                        pages=[replace(page, words=words, lines=lines)])


@pytest.mark.parametrize("hidden_balance", [False, True])
def test_printed_marks_require_multiple_visible_matching_witnesses(hidden_balance):
    raw, source = sample(hidden_balance=hidden_balance)
    with pytest.raises(PdfFinancialValidationError):
        parse_bb_cash_ocr(source)
    result = recover_printed_marks(raw, source)
    assert [row.transaction.amount for row in result.rows] == [12.5] * 4
    assert result.printed_balance_checks == 1 + int(hidden_balance)
    assert "ocr_direction_from_printed_shape" in result.rows[0].warnings
    assert ("ocr_position_from_printed_shape" in result.rows[0].warnings) == hidden_balance
    assert all(not row.warnings for row in result.rows[1:])
    assert all(row.source_regions and row.source_line_refs for row in result.rows)
    assert any(line.text == "12,50" for line in source.pages[0].lines)


@pytest.mark.parametrize("kwargs", [
    {"covered": True}, {"dissent": True}, {"count": 3}, {"shift": -16},
    {"mismatch": True}, {"stray": True},
    {"overlay": 808}, {"hidden_balance": True, "overlay": 870}, {"hidden_balance": True, "overlay": 877},
])
def test_balance_equation_does_not_license_a_missing_or_ambiguous_mark(kwargs):
    raw, source = sample(**kwargs)
    assert recover_printed_marks(raw, source) is None


def test_ocr_must_describe_the_same_original():
    raw, source = sample()
    assert recover_printed_marks(raw+b"\n", source) is None
    assert recover_printed_marks(raw, replace(source, provider="native_pdfium_text")) is None


def edit_source(source, edits, extra=()):
    page = source.pages[0]
    lines = [replace(line, text=edits.get(n, line.text)) for n, line in enumerate(page.lines)]
    words = [replace(word, text=edits.get(n, word.text)) for n, word in enumerate(page.words)]
    for text, x, y in extra:
        n = len(lines)
        box = {"left": x, "top": y, "width": .058 if len(text) > 1 else .01, "height": .008}
        word = ExtractedWord(f"extra{n}", 1, n, text, 98, box, "PRINTED")
        words.append(word)
        lines.append(replace(lines[-1], id=f"new{n}", line_index=n, text=text, bbox=box, word_ids=(word.id,)))
    return replace(source, pages=[replace(page, lines=lines, words=words)])


@pytest.mark.parametrize("edits, extra", [
    ({11: "2,50", 15: "22,50"}, ()),
    ({15: "12,50"}, [("D", .861, .2055)]),
    ({15: "12,50"}, [("D", .876, .20)]),
    ({}, [("06/02/2025 821 Pix Recebido", .1, .56), ("20,00 C", .81, .56),
          ("07/02/2025 144 Pix Enviado", .1, .62), ("20,00 D", .81, .62)]),
])
def test_compensating_errors_or_unassigned_cells_prevent_recovery(edits, extra):
    raw, source = sample(count=5)
    assert recover_printed_marks(raw, edit_source(source, edits, extra)) is None


@pytest.mark.parametrize("mark,left", [("d", .861), ("D", .756), ("d", .756)])
def test_a_separate_direction_is_not_lost_outside_the_outline_window(mark, left):
    raw, source = sample(count=5)
    source = edit_source(source, {15: "12,50"}, [(mark, left, .2064)])
    page = source.pages[0]
    def shifted(items):
        return [replace(c, bbox={**c.bbox, "top": .2015}) if i == 11 else c for i, c in enumerate(items)]
    source = replace(source, pages=[replace(page, lines=shifted(page.lines), words=shifted(page.words))])
    assert recover_printed_marks(raw, source) is None


@pytest.mark.parametrize("evidence", ["12,50 D", "112,50", "-12,50"])
def test_words_cannot_contradict_their_line_during_outline_recovery(evidence):
    raw, source = sample(count=5)
    page = source.pages[0]
    words = [replace(word, text=evidence) if index == 11 else word for index, word in enumerate(page.words)]
    assert recover_printed_marks(raw, replace(source, pages=[replace(page, words=words)])) is None


@pytest.mark.parametrize("magnitude", ["20.00", "20 00", "1.020.00"])
def test_unassigned_pairs_cannot_disappear_when_their_separators_are_degraded(magnitude):
    raw, source = sample(count=5)
    altered = edit_source(source, {}, [
        ("06 / 02 / 2025 821 Pix Recebido", .1, .56), (magnitude + " C", .81, .56),
        ("07 / 02 / 2025 144 Pix Enviado", .1, .62), (magnitude + " D", .81, .62),
    ])
    assert recover_printed_marks(raw, altered) is None


def through_gateway(monkeypatch, raw, source):
    calls = []

    def saved(self, *, raw_bytes):
        calls.append(raw_bytes == raw)
        return {"document_hash": source.document_hash, "page_count": 1, "metrics": {"textract_mode": "text"}}

    monkeypatch.setattr(pdf_parser.TextractGateway, "__init__", lambda self: None)
    monkeypatch.setattr(pdf_parser.TextractGateway, "analyze_pdf", saved)
    monkeypatch.setattr(pdf_parser, "map_textract_blocks_to_extraction", lambda **kwargs: source)
    result = pdf_parser._parse_scanned_pdf_with_textract_gateway(raw)
    assert calls == [True]
    return result


def test_only_the_unreadable_direction_can_trigger_recovery(monkeypatch):
    raw, source = sample(hidden_balance=True)
    result = through_gateway(monkeypatch, raw, source)
    assert result.source_extraction is source
    assert result.parse_metrics["printed_ocr_cells_recovered"] == 2
    assert result.parse_metrics["export_recommendation"] == "review_recommended"
    assert "ocr_position_from_printed_shape" in result.canonical_transactions[0].warnings
    assert "manual_review_recommended" in result.canonical_transactions[0].warnings
    mixed = edit_source(source, {}, [("C6 Data contábil Data lançamento Tipo Descrição Valor", .1, .87),
                                    ("06/02 06/02 CR PIX entregue 20,00", .1, .91)])
    with pytest.raises(PdfFinancialValidationError):
        through_gateway(monkeypatch, raw, mixed)


@pytest.mark.parametrize("sign", ["C", "D"])
def test_merged_leading_direction_must_agree_with_the_printed_mark(monkeypatch, sign):
    raw, source = sample(hidden_balance=True)
    page = source.pages[0]
    source = replace(source, pages=[replace(page, lines=page.lines[:12]+page.lines[13:],
                                             words=page.words[:12]+page.words[13:])])
    with_balance = edit_source(source, {}, [(sign + "12,50 C", .861, .20)])
    if sign == "D":
        assert recover_printed_marks(raw, with_balance) is None
    else:
        result = through_gateway(monkeypatch, raw, with_balance)
        assert result.parse_metrics["printed_balance_checks"] == 2
        assert "ocr_merged_direction_separated" in result.canonical_transactions[0].warnings


@pytest.mark.parametrize("field", ["pixels", "segments"])
def test_budget_exhaustion_cannot_authorize_a_partial_grid(monkeypatch, field):
    from app.application.parsers.pdf import bb_printed_marks
    from app.application.parsers.pdf.printed_outlines import OutlineBudget

    raw, source = sample()
    monkeypatch.setattr(bb_printed_marks, "OutlineBudget", lambda: OutlineBudget(**{field: 1}))
    assert recover_printed_marks(raw, source) is None


def with_header(source, *, account="9.876-5EMPRESA TESTE", month="2 2025", extra=()):
    return edit_source(source, {}, [
        ("Agência", .10, .026), ("5678-X", .25, .026),
        ("Conta corrente", .10, .035), (account, .25, .035),
        ("Período do extrato", .10, .044), (month, .25, .044), *extra,
    ])


@pytest.mark.parametrize("month", ["02/2025", "2 2025"])
def test_labelled_header_paired_above_the_grid_only(month, monkeypatch):
    from app.application.parsers.pdf.bb_cash_ocr import labelled_header

    raw, source = sample()
    source = with_header(source, month=month)
    assert labelled_header(source) == {"bank_branch": "5678-X", "account_number": "9.876-5",
                                       "period": ("2025-02-01", "2025-02-28")}
    result = through_gateway(monkeypatch, raw, source)
    assert result.parse_metrics["document_start"] == "2025-02-01"
    assert result.parse_metrics["document_end"] == "2025-02-28"


@pytest.mark.parametrize("kwargs", [
    {"account": "9.8**-5"}, {"account": "9.876-55 EMPRESA"}, {"account": "9.876-XEMPRESA"},
    {"extra": [("4.321-0", .37, .035)]}, {"extra": [("Conta corrente", .1, .031)]},
    {"extra": [("Conta corrente", .1, .45), ("9.111-0", .25, .45)]},
])
def test_masked_ambiguous_or_conflicting_account_cannot_supply_an_identity(kwargs):
    from app.application.parsers.pdf.bb_cash_ocr import labelled_header

    _, source = sample()
    assert "account_number" not in labelled_header(with_header(source, **kwargs))
