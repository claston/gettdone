"""Source-first checks with fictional monthly grids and PDF paths, no OCR service."""
import hashlib
import io
from dataclasses import replace

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

from app.application import pdf_parser
from app.application.document_extraction_models import ExtractedWord
from app.application.errors import InvalidFileContentError
from app.application.parsers.pdf.history_grid import parse_history_grid
from tests.test_history_grid import grid, read, source


def positions():
    day = "29/02"

    def row(label, value="", balance=""):
        return day, label, "", value, balance

    return [*grid()[:4], row("SALDO APLIC AUT MAIS", balance="93,00"),
            row("RES APLIC AUT MAIS", "40,00"), row("REND PAGO APLIC AUT MAIS", "1,25"),
            row("IOF", "0,25-", "121,00"), row("SALDO APLIC AUT MAIS", balance="53,00"),
            row("APL APLIC AUT MAIS", "97,00-", "24,00"), row("SALDO FINAL", balance="24,00"),
            row("SALDO APLIC AUT MAIS", balance="150,00")]


def test_same_day_components_keep_signed_cash_and_later_position():
    statement = parse_history_grid(source(positions()))
    assert [r.transaction.amount for r in statement.rows] == [40, 1.25, -.25, -97]
    assert statement.closing == 24 and statement.printed_balance_checks == 3
    assert [(p.role, p.after, p.change, p.links) for p in statement.positions] == [
        ("automatic_investment", 0, None, ()),
        ("automatic_investment", 3, -40, (1,)),
        ("automatic_investment", 4, 97, (4,)),
    ]
    assert all(p.refs and p.date == "2032-02-29" for p in statement.positions)
    metrics = read(source(positions())).parse_metrics
    assert metrics["investment_transitions_matched"] == 2
    assert metrics["financial_controls_validated"] == 1


def test_optional_diagnostics_reach_review_without_publishing_positions_as_cash():
    from app.application.conversion.contracts.payloads import PdfProcessingMetrics
    from app.application.default_conversion_pipeline import _build_pdf_processing_metrics

    def payload(metrics):
        raw = _build_pdf_processing_metrics(extension="pdf", parse_metrics=metrics, parse_ms=0, classify_ms=0,
                                            normalize_ms=0, reconcile_ms=0, total_ms=0)
        return PdfProcessingMetrics.model_validate(raw)

    assert payload({}).automatic_investment_positions is None
    parsed = payload(read(source(positions())).parse_metrics)
    assert parsed.automatic_investment_positions == 3
    assert parsed.investment_transitions_matched == 2
    assert parsed.investment_transitions_unexplained == 0
    assert parsed.printed_terminal_debits == 0


def test_position_change_is_never_a_missing_posting_or_a_yield():
    rows = positions()
    rows[8] = (*rows[8][:4], "51,00")
    result = read(source(rows))
    assert len(result.transactions) == 4
    assert result.parse_metrics["verified_closing_balance"] == 24
    assert result.parse_metrics["investment_transitions_unexplained"] == 2
    assert not any(p.links for p in parse_history_grid(source(rows)).positions)


@pytest.mark.parametrize("label", ["SALDO DISPONÍVEL", "SALDO BLOQUEADO", "SALDO CONSOLIDADO", "LIMITE DE CRÉDITO"])
def test_informational_positions_cannot_change_cash_or_close_an_account(label):
    rows = positions()
    rows.insert(7, ("29/02", label, "", "", "814,12"))
    assert read(source(rows)).parse_metrics["verified_closing_balance"] == 24
    with pytest.raises(InvalidFileContentError):
        read(source(rows[:11]))


def outlined_grid(style="minus"):
    """Each small rectangle stands for one OCR character. Use a single painted path per cell."""
    rows = grid()
    for i in (5, 6):
        rows[i] = (*rows[i][:3], "17,50", rows[i][4])
    data = source(rows)
    page = data.pages[0]
    commands, lines, words = [], [], []
    for line in page.lines:
        if line.text != "17,50":
            lines.append(line)
            continue
        box = line.bbox
        key = f"word-{line.id}"
        words.append(ExtractedWord(key, 1, len(words), line.text, bbox=box, text_type="PRINTED"))
        lines.append(replace(line, word_ids=(key,)))
        x, y = box["left"] * 600, (1 - box["top"] - box["height"]) * 800
        digits = " ".join(f"{x + j * 5.5} {y + 1} 5 8 re" for j in range(5))
        stroke = f"{x + 31} {y + 4} 3 1 re"
        if style == "far_prefix":
            digits += f" {x - 17} {y + 4} 3 1 re {x - 16} {y + 3} 1 3 re"
        if style == "prefix":
            digits += f" {x - 7} {y + 4} 3 1 re {x - 6} {y + 3} 1 3 re"
        if style == "twice":
            stroke += f" {x + 44} {y + 4} 3 1 re"
        if style == "near_balance":
            digits = f"1 0 0 1 20 0 cm {digits}"
            stroke += f" {445.1} {y + 1} 5 8 re"
        if style == "other_path":
            digits += " f"
        if style == "plus":
            stroke += f" {x + 32} {y + 3} 1 3 re"
        if style == "blank":
            stroke = ""
        commands.append(f"{digits} {stroke} f")
        if style == "near_balance":
            commands.append("1 0 0 1 -20 0 cm")
            words[-1] = replace(words[-1], bbox={**box, "left": (x + 20) / 600})
            lines[-1] = replace(lines[-1], bbox=words[-1].bbox)
        if style == "masked":
            commands.append(f"1 g {stroke} f 0 g")
        if style == "overprint":
            commands.append(f"{x + 32} {y + 3} 1 3 re f")
    writer = PdfWriter()
    sheet = writer.add_blank_page(600, 800)
    stream = DecodedStreamObject()
    stream.set_data("\n".join(commands).encode())
    sheet[NameObject("/Contents")] = writer._add_object(stream)
    buf = io.BytesIO()
    writer.write(buf)
    raw = buf.getvalue()
    return raw, replace(data, document_hash=hashlib.sha256(raw).hexdigest(),
                        pages=[replace(page, lines=lines, words=words)])


def gateway(monkeypatch, raw, data):
    monkeypatch.setattr(pdf_parser, "TextractGateway", lambda: type(
        "Stub", (), {"analyze_pdf": lambda **kwargs: {"metrics": {"textract_mode": "text"}}}))
    monkeypatch.setattr(pdf_parser, "map_textract_blocks_to_extraction", lambda **kwargs: data)
    return pdf_parser._parse_scanned_pdf_with_textract_gateway(raw)


def test_missing_minus_is_read_from_the_same_visible_path_not_the_equation(monkeypatch):
    raw, data = outlined_grid()
    assert [t.amount for t in read(data).canonical_transactions] == [17.5, 17.5, 35]
    result = gateway(monkeypatch, raw, data)
    assert [t.amount for t in result.canonical_transactions] == [-17.5, -17.5, 35]
    assert result.parse_metrics["printed_terminal_debits"] == 2
    assert result.parse_metrics["financial_controls_validated"] == 1
    assert result.source_extraction == data
    assert len(result.canonical_transactions[0].source_regions) == 5
    from app.application.parsers.pdf import history_grid

    # A page without any terminal mark does not spend the rendering budget.
    budget = history_grid.OutlineBudget(pixels=1)
    with monkeypatch.context() as m:
        m.setattr(history_grid, "OutlineBudget", lambda: budget)
        assert gateway(m, *outlined_grid("blank")).canonical_transactions[0].amount == 17.5
        assert budget.pixels == 1
    page = data.pages[0]
    wrong = [replace(line, text="81,00") if line.text == "80,00" else line for line in page.lines]
    result = gateway(monkeypatch, raw, replace(data, pages=[replace(page, lines=wrong)]))
    assert [t.amount for t in result.canonical_transactions] == [-17.5, -17.5, 35]
    assert result.parse_metrics["financial_controls_validated"] == 0


@pytest.mark.parametrize("style", ["blank", "plus", "masked", "other_path", "overprint", "wrong_document",
                                     "prefix", "far_prefix", "twice", "near_balance"])
def test_balance_does_not_choose_a_sign(monkeypatch, style):
    raw, data = outlined_grid(style)
    if style == "wrong_document":
        data = replace(data, document_hash="another")
    result = gateway(monkeypatch, raw, data)
    assert [t.amount for t in result.canonical_transactions] == [17.5, 17.5, 35]
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


def combined_header(holder="OFICINA DA LUA", month="FEVEREIRO/2032"):
    data = source(grid())
    page = data.pages[0]
    labels, values = page.lines[0], page.lines[3]
    lines = [
        replace(labels, text="Agência    Conta    Nome", bbox={**labels.bbox, "width": .4}),
        replace(values, text=f"0080    00351-4    {holder}    {month}", bbox={**values.bbox, "width": .89}),
        *page.lines[8:],
    ]
    return replace(data, pages=[replace(page, lines=lines)])


def test_labelled_preamble_keeps_its_columns_when_ocr_groups_each_line():
    assert [r.amount for r in read(combined_header()).canonical_transactions] == [-17.5, -17.5, 35]
    for holder in ("LOJA EMISSÃO", "LOJA IMPRESSA EM", "LOJA GERADA EM", "CONTA CORRENTE",
                   "DATA DE CONSULTA", "IMPRIMIR    67890", "OFICINA 1234    00200-8", "JANEIRO/2031", "55555"):
        with pytest.raises(InvalidFileContentError):
            read(combined_header(holder))
    with pytest.raises(InvalidFileContentError):
        read(combined_header(month="MARÇO/2032"))
    data = combined_header()
    data.pages[0].lines[1] = replace(data.pages[0].lines[1], text="0080               123    LOJA    FEVEREIRO/2032")
    with pytest.raises(InvalidFileContentError):
        read(data)


@pytest.mark.parametrize("redeem_first", [True, False])
def test_intermediate_funding_matters_even_if_net_change_matches(redeem_first):
    day = "29/02"
    flows = [(day, "RES APLIC AUT MAIS", "", "32,00", ""), (day, "APL APLIC AUT MAIS", "", "30,00-", "")]
    rows = [*grid()[:4], (day, "SALDO APLIC AUT MAIS", "", "", "6,00"),
            *(flows if redeem_first else reversed(flows)), (day, "SALDO APLIC AUT MAIS", "", "", "4,00"),
            (day, "SALDO FINAL", "", "", "82,00")]
    result = read(source(rows))
    assert result.parse_metrics["investment_transitions_matched"] == int(not redeem_first)
    assert result.parse_metrics["investment_transitions_unexplained"] == int(redeem_first)
    assert result.parse_metrics["verified_closing_balance"] == 82


def test_conflicting_closing_remains_printed_only():
    rows = positions()
    rows[-2] = (*rows[-2][:4], "150,00")
    metrics = read(source(rows)).parse_metrics
    assert metrics["printed_closing_balance"] == 150 and "verified_closing_balance" not in metrics
    assert not metrics["financial_controls_validated"] and metrics["export_recommendation"] == "review_recommended"


def test_standalone_month_must_be_aligned_and_detached_from_administrative_context():
    data = source(grid())
    page = data.pages[0]
    month = page.lines[6]
    page.lines.pop(7)
    page.lines[6] = replace(month, bbox={**month.bbox, "left": .04, "top": .092})
    assert read(data).canonical_transactions[0].date == "2032-02-29"
    page.lines[6] = replace(month, bbox={**month.bbox, "left": .35, "top": .092})
    with pytest.raises(InvalidFileContentError):
        read(data)
    page.lines[6] = replace(month, bbox={**month.bbox, "left": .04, "top": .092})
    page.lines[5] = replace(page.lines[5], text="LOJA IMPRESSA EM")
    with pytest.raises(InvalidFileContentError):
        read(data)


def test_wide_document_heading_preserves_amount_and_original_reference():
    data = source(grid())
    page = data.pages[0]
    for i, line in enumerate(page.lines):
        if line.text == "Orig":
            page.lines[i] = replace(line, text="Documento", bbox={**line.bbox, "width": .146})
        if line.text in ("17,50", "35,00", "-"):
            page.lines[i] = replace(line, bbox={**line.bbox, "left": .656 if line.text == "-" else .602})
    assert [(r.amount, r.external_reference_id) for r in read(data).canonical_transactions] == [
        (-17.5, "0003"), (-17.5, "0003"), (35, None)]


def test_incomplete_path_scan_cannot_certify_an_unsigned_ledger(monkeypatch):
    from app.application.parsers.pdf import history_grid

    raw, data = outlined_grid()
    budget = history_grid.OutlineBudget(pixels=1)
    monkeypatch.setattr(history_grid, "OutlineBudget", lambda: budget)
    with pytest.raises(InvalidFileContentError, match="sinais"):
        gateway(monkeypatch, raw, data)
