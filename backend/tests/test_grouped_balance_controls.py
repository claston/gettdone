"""Independent changes to the text layer of the synthetic REL-01 statement."""
from io import BytesIO

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader, PdfWriter
from pypdf.generic import TextStringObject

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.models import TransactionRow
from app.application.normalization.balance import opening_from_posting
from app.application.pdf_parser import parse_pdf_transactions
from app.application.pdf_review_guidance import build_pdf_review_guidance
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
from tests.ocr_conversion_http_helpers import public_client
from tests.test_passive_conversion import FIXTURES, MOVEMENTS, cents, read_export

ORIGINAL = (FIXTURES / "Extrato-A.pdf").read_bytes()
POSITIONS = [135050, 123020, 122030, 121040, 141040, 133500]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def original_cells():
    # The synthetic source draws exactly one cell per Tj. Keep mutations
    # independent of the reader's choice of spaces or line breaks.
    operations = PdfReader(BytesIO(ORIGINAL)).pages[0].get_contents().operations
    return [str(args[0]) for args, op in operations if op == b"Tj"]


def variant(opening="1.000,00", closing="1.335,00", *, reverse=False, replace=None):
    writer = PdfWriter(clone_from=PdfReader(BytesIO(ORIGINAL)))
    page = writer.pages[0]
    stream = page.get_contents()
    text = [args for args, op in stream.operations if op == b"Tj"]
    changes = {"1.000,00": opening, "1.335,00": closing, **(replace or {})}
    if opening is None:
        changes.update({"01/11/2026": None, "SALDO ANTERIOR": None})
    if closing is None:
        changes.update({"30/11/2026": None, "SALDO FINAL": None})
    if reverse:
        start = next(i for i, args in enumerate(text) if args[0] == "01/11/2026")
        triples = [[a[0] for a in text[i:i+3]] for i in range(start, start + 24, 3)]
        for args, value in zip(text[start:start+24], sum(reversed(triples), []), strict=True):
            args[0] = value
    stream.operations = [(args, op) for args, op in stream.operations
                         if op != b"Tj" or changes.get(str(args[0]), "") is not None]
    for args, op in stream.operations:
        if op == b"Tj" and str(args[0]) in changes:
            args[0] = TextStringObject(changes[str(args[0])])
    page.replace_contents(stream)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def analyze(raw):
    return build_default_conversion_pipeline().run(
        filename="synthetic.pdf", raw_bytes=raw, analysis_id="an_synthetic").analysis_data


def test_original_controls_are_not_individual_balances():
    result = parse_pdf_transactions(ORIGINAL)
    assert result.source_page_texts[0].splitlines() == original_cells()
    assert [r.running_balance for r in result.canonical_transactions] == [None] * 6
    controls = result.document_parts[0]["balance_controls"]
    assert [(c["kind"], c["date"], cents(c["amount"]), c["page"], c["line"]) for c in controls] == [
        ("opening", "2026-11-01", 100000, 1, 18), ("closing", "2026-11-30", 133500, 1, 39)]
    assert all(c["origin"] == "printed" and c["nature"] == "ledger" for c in controls)


@pytest.mark.parametrize("start,end,opening,closing,difference", [
    ("1.000,00", "1.335,00", 100000, 133500, None),
    ("5.000,00", "1.335,00", 500000, 133500, -400000),
    ("1.000,00", "1.335,01", 100000, 133501, 1),
    ("0,00", "335,00", 0, 33500, None),
    ("-1.000,00", "-665,00", -100000, -66500, None),
    ("1.000,00", None, 100000, None, None),
    (None, "1.335,00", 100000, 133500, None),
    (None, None, None, None, None),
])
def test_independent_bounds(start, end, opening, closing, difference):
    a = analyze(variant(start, end))
    assert [cents(r.amount) for r in a.preview_transactions] == [value for _, value in MOVEMENTS]
    assert (cents(a.opening_balance), cents(a.closing_balance)) == (opening, closing)
    metrics = a.pdf_processing_metrics
    assert cents(metrics.get("printed_opening_balance")) == (opening if start else None)
    assert cents(metrics.get("printed_closing_balance")) == closing
    expected = [p + opening - 100000 for p in POSITIONS] if opening is not None else [None] * 6
    for rows in (a.preview_transactions, a.report_transactions):
        assert [cents(row.running_balance) for row in rows] == expected
    if start or end:
        part = a.document_parts[0]
        assert part["opening_origin"] == ("printed" if start else "inferred")
        assert cents(part["calculated_closing_balance"]) == expected[-1]
        assert len(part["balance_controls"]) == bool(start) + bool(end)
    if difference is None:
        assert a.statement_balance_check is None
    else:
        check = a.statement_balance_check
        assert (cents(check.difference), cents(check.reported_balance), cents(check.expected_balance)) == (
            difference, closing, expected[-1])
        assert build_pdf_review_guidance(a)["category"] == "financial_discrepancy"
        assert metrics["export_recommendation"] == "review_recommended"
        assert not metrics["financial_controls_validated"]


def test_descending_accounting_order_preserves_physical_rows():
    a = analyze(variant(reverse=True))
    assert [cents(r.amount) for r in a.preview_transactions] == [value for _, value in reversed(MOVEMENTS)]
    assert [cents(r.running_balance) for r in a.preview_transactions] == POSITIONS[::-1]
    assert (a.opening_balance, a.closing_balance) == (1000, 1335)


def test_available_snapshot_is_not_a_ledger_closing():
    a = analyze(variant(replace={"SALDO FINAL": "SALDO FINAL DISPONÍVEL"}))
    assert (a.opening_balance, a.closing_balance, a.statement_balance_check) == (1000, None, None)
    assert a.document_parts[0]["balance_controls"][-1]["nature"] == "available"
    assert not a.pdf_processing_metrics["financial_controls_validated"]


def test_undated_terminal_does_not_borrow_last_movement_date_or_prove_opening():
    a = analyze(variant(None, replace={"30/11/2026": None}))
    assert (a.opening_balance, a.closing_balance) == (None, 1335)
    assert a.document_parts[0]["balance_controls"][0]["date"] is None


def test_control_outside_printed_period_is_preserved_without_comparison():
    a = analyze(variant(closing="1.336,00", replace={"30/11/2026": "01/12/2026"}))
    assert a.document_parts[0]["balance_controls"][-1]["date"] == "2026-12-01"
    assert a.document_parts[0]["requires_review"]
    assert a.statement_balance_check is None
    assert not a.pdf_processing_metrics["printed_balance_checks"]


def test_discontinuous_blocks_retain_separate_page_references():
    writer = PdfWriter()
    for raw in (ORIGINAL, variant(replace={
        str(a[0]): str(a[0]).replace("/11/2026", "/09/2026")
        for a, op in PdfReader(BytesIO(ORIGINAL)).pages[0].get_contents().operations
        if op == b"Tj" and "/11/2026" in str(a[0])
    })):
        writer.append(BytesIO(raw))
    data = BytesIO()
    writer.write(data)
    a = analyze(data.getvalue())
    assert len(a.preview_transactions) == 12
    assert a.opening_balance is a.closing_balance is None
    assert [[(c["page"], c["date"]) for c in p["balance_controls"]] for p in a.document_parts] == [
        [(1, "2026-11-01"), (1, "2026-11-30")], [(2, "2026-09-01"), (2, "2026-09-30")]]


@pytest.mark.parametrize("printed", [True, False])
def test_late_position_in_grouped_pdf(printed):
    lines = original_cells()
    if not printed:
        del lines[lines.index("01/11/2026"):lines.index("03/11/2026")]
    lines.insert(lines.index("19/11/2026"), "1.210,40")
    a = analyze(generate_native_text_pdf((lines,)))
    assert [cents(row.running_balance) for row in a.preview_transactions] == POSITIONS
    part = a.document_parts[0]
    assert part["opening_origin"] == ("printed" if printed else "inferred")
    assert part["printed_position_sequences"] == [4]
    assert a.opening_balance == 1000
    if not printed:
        assert "fechamento" not in build_pdf_review_guidance(a)["message"]


@pytest.mark.parametrize("before,position,index,amount", [
    ("04/11/2026", "1.340,50", 0, 134050),
    ("19/11/2026", "1.200,40", 3, 120040),
])
def test_conflicting_individual_position_is_not_overwritten_by_a_matching_summary(before, position, index, amount):
    lines = original_cells()
    lines.insert(lines.index(before), position)
    a = analyze(generate_native_text_pdf((lines,)))
    assert cents(a.preview_transactions[index].running_balance) == amount
    assert cents(a.preview_transactions[index].balance_check.difference) == -1000
    assert a.statement_balance_check is None
    assert build_pdf_review_guidance(a)["category"] == "financial_discrepancy"


@pytest.mark.parametrize("index", [0, 1, 2, 5])
def test_late_posting_balance_includes_entire_prefix(index):
    rows = [TransactionRow("2026-11-" + day, "PIX", value / 100, "", "") for day, value in MOVEMENTS]
    rows[index].running_balance = POSITIONS[index] / 100
    assert cents(opening_from_posting(rows, descending=False)) == 100000


@pytest.mark.real_http
@pytest.mark.parametrize("start,end,printed,calculated", [
    ("5.000,00", "1.335,00", 133500, 533500),
    ("1.000,00", "1.335,01", 133501, 133500),
    ("1.000,00", None, None, 133500),
])
def test_passive_exports_keep_printed_and_calculated_separate(tmp_path, start, end, printed, calculated):
    with public_client(tmp_path) as client:
        owner = {"anonymous_fingerprint": "synthetic-grouped"}
        response = client.post("/convert", data=owner, files={"file": ("case.pdf", variant(start, end), "application/pdf")})
        assert response.status_code == 200
        analysis = response.json()["analysis"]
        identifier = analysis["analysis_id"]
        if printed is not None:
            assert analysis["review_guidance"]["category"] == "financial_discrepancy"
            assert cents(analysis["statement_balance_check"]["difference"]) == printed - calculated
        report = client.get(f"/report/{identifier}", params=owner)
        assert report.status_code == 200
        rows = list(load_workbook(BytesIO(report.content), data_only=True)["Transacoes"].values)
        assert [cents(r[2]) for r in rows[1:]] == [amount for _, amount in MOVEMENTS]
        for _ in range(2):
            xlsx = read_export(client, identifier, owner, "xlsx")
            assert cents(xlsx["Conversao"][-1][4]) == calculated
            summary = dict(xlsx["Resumo"][1:])
            assert cents(summary["Saldo final informado no PDF"]) == printed
            assert cents(summary["Saldo final calculado na conversão"]) == calculated
            ofx = read_export(client, identifier, owner, "ofx")
            assert [cents(x) for x in ofx["BALAMT"]] == ([] if printed is None else [printed])
            assert [cents(x) for x in ofx["TRNAMT"]] == [amount for _, amount in MOVEMENTS]
