"""Synthetic text gateway. No image recognition, AWS access or live storage."""

import pytest

from app.application.errors import InvalidFileContentError
from app.application.pdf_parser import parse_pdf_transactions
from tests.h3_finance.ocr_columns import HEAD, columns, extraction, second
from tests.ocr_conversion_http_helpers import configure_ocr
from tests.test_passive_conversion import cents
from tests.test_review_balances import change, review


def cells():
    return list(columns("columns", 1, 2137).rows)


def parse(monkeypatch, rows):
    return parse_pdf_transactions(configure_ocr(monkeypatch, extraction(rows)))


def test_visual_coverage_requires_both_exclusion_and_review(monkeypatch):
    from dataclasses import replace

    from app.application.pdf_parser import _original_visual_provenance

    result = parse(monkeypatch, cells() + second())
    assert result.excluded_grid_pages == (2,)
    assert result.parse_metrics["statement_row_coverage_rate"] == .6
    assert [part["included_in_statement"] for part in result.document_parts] == [True, False]
    excluded = result.document_parts[1]
    assert excluded["document_type"] == "additional_entries"
    assert [item["date"] for item in excluded["occurrences"]] == [None, "2032-06-06"]
    assert len(_original_visual_provenance(result, b"source", b"visual").transactions) == 3
    for unsafe in (replace(result, excluded_grid_pages=()), replace(result, parse_metrics={}),
                   replace(result, canonical_transactions=[replace(r, warnings=[]) for r in result.canonical_transactions])):
        with pytest.raises(InvalidFileContentError):
            _original_visual_provenance(unsafe, b"source", b"visual")


def test_distinct_opening_resets_date_and_retains_both_dated_tables(monkeypatch):
    parsed = parse(monkeypatch, cells() + second(True))
    assert [r.amount for r in parsed.transactions] == [21.37, -8.25, -8.25, 21.37, -3]
    assert parsed.parse_metrics["financial_controls_validated"] == 0
    assert parsed.parse_metrics["export_recommendation"] == "review_recommended"


@pytest.mark.parametrize("title", [
    "Agência 1234 / Conta 98765-4", "Conta: 98765-4", "Ag. 1234 Conta Corrente: 98765-4",
    "Conta Corrente nº 98765-4", "Período: de 01/07/2032 a 31/07/2032", "Período: Julho/2032",
    "Período: 01/07/2032 - 31/07/2032",
    "Lançamentos futuros", "Agendamentos", "Período de 01/07/2032 a 31/07/2032", "Posição patrimonial",
])
def test_continuation_cannot_inherit_another_scope(monkeypatch, title):
    with pytest.raises(InvalidFileContentError):
        parse(monkeypatch, [*columns("columns", 3, 2137).rows, (2, title, .07, .09)])


def test_fiscal_heading_cannot_hide_continuation(monkeypatch):
    source = [*columns("columns", 3, 2137).rows, (2, "DANFE", .07, .59),
              (2, "Documento auxiliar da nota fiscal eletronica", .07, .62),
              (2, "Emitente Destinatario", .07, .65), (2, "Protocolo de autorizacao de uso", .07, .68)]
    with pytest.raises(InvalidFileContentError):
        parse(monkeypatch, source)
    mixed = [r for r in cells() if r[3] < .31] + source[-4:]
    with pytest.raises(InvalidFileContentError):
        parse(monkeypatch, [*mixed, (2, "05/06/2032 PIX SOL 000080 10,00 134,87", .07, .15)])
    result = parse(monkeypatch, [*mixed, (2, "Valor total da nota", .07, .2), (2, "122,90", .7, .2)])
    assert len(result.transactions) == 3


def test_investment_heading_does_not_prove_position(monkeypatch):
    appendix = [(1, "Saldos de investimentos", .07, .36), (1, "05/06/2032", .07, .4), (1, "8,00", .85, .4)]
    result = parse(monkeypatch, [*cells(), *appendix, (1, "SALDO INVESTIMENTO", .19, .4)])
    assert len(result.transactions) == 3
    with pytest.raises(InvalidFileContentError):
        parse(monkeypatch, [*cells(), *appendix, (1, "PIX AREIA", .19, .4)])


@pytest.mark.parametrize("heading", HEAD)
def test_damaged_header_cannot_authorize_serial_fallback(monkeypatch, heading):
    with pytest.raises(InvalidFileContentError):
        parse(monkeypatch, [cell for cell in cells() if cell[1] != heading])


def test_blank_unused_side_and_optional_fields(monkeypatch):
    source = [c for c in cells() if c[3] <= .22 and c[1] != "000071"]
    total = [(1, "Total", .07, .31), (1, "21,37", .57, .31), (1, "141,37", .85, .31)]
    for suffix in (total, [], [(1, "Impresso em 05/06/2032", .07, .92)]):
        result = parse(monkeypatch, source + suffix)
        assert [r.amount for r in result.transactions] == [21.37]


def test_control_disagreement_is_review_not_inference(monkeypatch):
    result = parse(monkeypatch, [(p, "141,36" if t == "141,37" else t, x, y) for p, t, x, y in cells()])
    assert [r.amount for r in result.transactions] == [21.37, -8.25, -8.25]
    assert result.parse_metrics["financial_controls_validated"] == 0
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


def test_wrapped_continuation_needs_a_first_line_at_the_financial_anchor(monkeypatch):
    source = [c for c in cells() if c[3] <= .22]
    continuation = (1, "NORTE", .19, .233)
    assert parse(monkeypatch, [continuation, *source]).transactions[0].description == "PIX FAROL NORTE"
    with pytest.raises(InvalidFileContentError):
        parse(monkeypatch, [continuation, *(c for c in source if c[1] != "PIX FAROL")])
    with pytest.raises(InvalidFileContentError):
        parse(monkeypatch, [*source, (1, "SOLTO", .28, .233)])


def test_fragments_on_same_baseline_need_distinct_horizontal_positions(monkeypatch):
    source = [r for r in cells() if r[1] not in ("PAGAMENTO", "LAGO")]
    source.extend([(1, "LAGO", .30, .25), (1, "PAGAMENTO", .19, .25)])
    assert parse(monkeypatch, source).transactions[1].description == "PAGAMENTO LAGO"
    source[-2] = (1, "LAGO", .19, .25)
    with pytest.raises(InvalidFileContentError):
        parse(monkeypatch, source)


@pytest.mark.parametrize("change_case", ["tie", "shift", "future", "control", "double", "loss", "owner", "after", "unclear"])
def test_no_fallback_on_material_loss(monkeypatch, change_case):
    source = cells()
    if change_case == "tie":
        source.append((1, "SEM DONO", .19, .235))
    if change_case == "shift":
        source = [(p, t, x, y+.008 if x >= .44 and y == .25 else y) for p, t, x, y in source]
    if change_case == "future":
        source = [(p, "09/06/2032" if t == "03/06/2032" else t, x, y) for p, t, x, y in source]
    if change_case == "control":
        source = [(p, "SUBTOTAL" if t == "PIX FAROL" else t, x, y) for p, t, x, y in source]
    if change_case == "double":
        source.append((1, "8,25", .57, .25))
    if change_case == "loss":
        source = [r for r in source if r[2] != .85]
    if change_case == "owner":
        source.extend([(2, "Extrato de: Ag: 1234 | CC: 56789-0", .07, .03), *second()])
    if change_case == "after":
        source.extend([*second(), (2, "Saldos de investimentos", .07, .4), (2, "-2,00", .70, .45)])
    if change_case == "unclear":
        source.extend(second())
        source.remove((1, "21,37", .57, .31))
    with pytest.raises(InvalidFileContentError):
        parse(monkeypatch, source)


def test_merged_line_requires_complete_child_geometry():
    from dataclasses import replace

    from app.application.document_extraction_models import ExtractedWord
    from app.application.parsers.pdf.ocr_positioned_ledger import parse_positioned_ledger

    source = extraction(cells())
    page = source.pages[0]
    memo, ref = [line for line in page.lines if line.text in {"PIX FAROL", "000071"}]
    merged = replace(memo, text="PIX FAROL 000071", bbox={**memo.bbox, "width": .325}, word_ids=("m", "n", "r"))
    lines = [line for line in page.lines if line not in (memo, ref)] + [merged]
    words = [ExtractedWord("r", 1, 3, ref.text, bbox=ref.bbox),
             ExtractedWord("n", 1, 2, "FAROL", bbox={**memo.bbox, "left": .28}),
             ExtractedWord("m", 1, 1, "PIX", bbox=memo.bbox)]
    complete = replace(source, pages=[replace(page, lines=lines, words=words)])
    first = parse_positioned_ledger(complete).rows[0]
    assert first.transaction.description == "PIX FAROL" and first.external_reference_id == "000071"
    with pytest.raises(InvalidFileContentError):
        parse_positioned_ledger(replace(source, pages=[replace(page, lines=lines, words=words[:1])]))


@pytest.mark.parametrize("variant", range(4))
def test_geometric_order_and_evidence(monkeypatch, variant):
    doc = columns("columns", variant, 2137)
    result = parse(monkeypatch, doc.rows)
    assert [(r.description, cents(r.amount)) for r in result.transactions] == [(f.memo, f.cents) for f in doc.expected]
    for row, page in zip(result.canonical_transactions, doc.pages, strict=True):
        assert row.source_page == page
        assert row.source_regions and {r.page for r in row.source_regions} == {page}
        assert (page, row.source_line) in row.source_line_refs


@pytest.mark.real_http
@pytest.mark.parametrize("pro", [False, True])
@pytest.mark.parametrize("partial", [False, True])
def test_downloads(tmp_path, monkeypatch, pro, partial):
    source = cells() + ([(2, "Últimos lançamentos", .07, .06), *second()] if partial else [])
    raw = configure_ocr(monkeypatch, extraction(source))
    with review(tmp_path, raw, pro) as (initial, save, export, reopen):
        first = initial["preview_transactions"][0]

        def check(memo):
            state = reopen()
            if partial:
                main, extra = state["document_parts"]
                assert main["pages"] == [1] and extra["pages"] == [2]
                assert extra["document_type"] == "additional_entries" and extra["role"] == "recent"
                assert not extra["included_in_statement"] and extra["requires_review"]
                assert state["pdf_processing_metrics"]["partial_statement"]
                assert state["pdf_processing_metrics"]["statement_row_coverage_rate"] == .6
                assert not state["pdf_processing_metrics"]["financial_controls_validated"]
                assert "somente a primeira tabela" in initial["review_guidance"]["message"]
            expected = [(memo, 2137), ("PAGAMENTO LAGO", -825), ("PAGAMENTO LAGO", -825)]
            for rows in (state["preview_transactions"], state["report_transactions"], export("csv")):
                assert [(r["description"], cents(r["amount"])) for r in rows] == expected
            sheet = export("xlsx")["Conversao"][1:]
            assert [(r[1], cents(r[2] or 0)-cents(r[3] or 0)) for r in sheet] == expected
            assert [cents(r[4]) for r in sheet] == [14137, 13312, 12487]
            ofx = export("ofx")
            assert ofx["MEMO"] == [r[0] for r in expected]
            assert [cents(v) for v in ofx["TRNAMT"]] == [r[1] for r in expected]
            assert [d[:8] for d in ofx["DTPOSTED"]] == ["20320604"] * 3
            assert ofx["ACCTID"] == ["123456"]
            assert ofx["CURDEF"] == ["BRL"]
            assert len(set(ofx["FITID"])) == 3
            return ofx

        original = check("PIX FAROL")
        save([change(first, credit=21.37, description="PIX REVISTO")])
        edited = check("PIX REVISTO")
        assert original["FITID"][0] != edited["FITID"][0]
        assert original["FITID"][1:] == edited["FITID"][1:]
        save([change(first, credit=21.37, action="restore")])
        assert check("PIX FAROL") == original
