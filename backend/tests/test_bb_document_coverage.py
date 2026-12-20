"""EXP-038. Synthetic BB five-column statements, no remote OCR."""
import csv
import re
from dataclasses import replace
from io import BytesIO, StringIO

import pytest
from openpyxl import load_workbook

from app.application import pdf_parser
from app.application.errors import InvalidFileContentError
from tests.fixtures.recovery_acceptance import grid_pdf
from tests.ocr_conversion_http_helpers import configure_ocr, public_client, worker_case
from tests.ofx_qualification import inspect_profile, snapshot_difference
from tests.ofx_response_helpers import response_tree
from tests.test_bank_association import save
from tests.test_oct20_followup_ocr import ocr
from tests.test_ofx_accounts import analyze as reimport
from tests.test_ofx_accounts import fields
from tests.test_postdeploy_ocr_columns import bb_signed
from tests.test_recovery_case_ocr import bb_source
from tests.test_statement_review_parity import convert

FIRST = [(line.text, line.bbox["left"], line.bbox["top"]) for line in bb_signed().pages[0].lines]
NEXT = {
    "30/06/2026": "02/07/2026", "01/07/2026": "03/07/2026", "02/07/2026": "04/07/2026",
    "100,00 (+)": "130,00 (+)", "130,00 (+)": "160,00 (+)", "10001": "10003", "10002": "10004",
}
SECOND = [(NEXT.get(text, text), x, y) for text, x, y in FIRST]
EXPECTED = [(f"2026-07-0{i}", amount) for i, amount in enumerate([50, -20, 50, -20], 1)]


def parse(*pages):
    return pdf_parser._parse_scanned_pdf_with_textract_text_pages(ocr(pages))


def assert_coverage(result, origin=(1, 1, 2, 2)):
    assert [(t.date, t.amount) for t in result.transactions] == EXPECTED
    rows = result.canonical_transactions
    assert [r.source_page for r in rows] == list(origin)
    assert [r.external_reference_id for r in rows] == ["10001", "10002", "10003", "10004"]
    assert all(r.source_regions and r.source_line_refs for r in rows)
    for row in rows:
        assert {region.page for region in row.source_regions} == {row.source_page}
        assert {page for page, _ in row.source_line_refs} == {row.source_page}
    assert [t.description for t in result.transactions] == ["Pix Recebido CLIENTE TESTE", "Pagamento de Boleto"] * 2
    assert result.parse_metrics["statement_blocks_count"] == 2
    assert [(p["opening_balance"], p["closing_balance"]) for p in result.document_parts] == [(100, 130), (130, 160)]
    assert [p["ledger_date"] for p in result.block_evidence] == ["2026-07-02", "2026-07-04"]
    assert result.parse_metrics["export_recommendation"] == "review_recommended"
    assert result.parse_metrics["financial_controls_validated"] == 0


def test_s01():
    assert_coverage(parse(FIRST, SECOND))


def test_m7_unreadable_later_movement():
    damaged = [("ilegível" if text == "20,00 (-)" else text, x, y) for text, x, y in SECOND]
    with pytest.raises(InvalidFileContentError):
        parse(FIRST, damaged)


def check_delivery(client, data, owner):
    identifier = data["analysis_id"]
    assert data["transactions_total"] == 4
    assert data["pdf_processing_metrics"]["export_recommendation"] == "review_recommended"
    assert data["review_guidance"]

    def download(fmt):
        response = client.get(f"/convert-report/{identifier}", params={**owner, "format": fmt})
        assert response.status_code == 200, response.text
        return response

    rows = list(csv.DictReader(StringIO(download("csv").text)))
    assert [(r["date"], float(r["amount"])) for r in rows] == EXPECTED
    histories = ["PIX RECEBIDO CLIENTE TESTE", "PAGAMENTO DE BOLETO"] * 2
    assert [r["description"] for r in rows] == histories
    book = load_workbook(BytesIO(download("xlsx").content), data_only=True)
    sheet = list(book["Conversao"].values)
    assert [(r[2] or 0) - (r[3] or 0) for r in sheet[1:]] == [50, -20] * 2, sheet
    assert [r[1] for r in sheet[1:]] == histories
    book.close()
    raw = download("ofx").content
    root = response_tree(raw.decode("cp1252"), banks=2)
    assert [r.text for r in root.iter("TRNAMT")] == ["50.00", "-20.00"] * 2
    assert [r.text for r in root.iter("BALAMT")] == ["130.00", "160.00"]
    assert [r.text[:8] for r in root.iter("DTASOF")] == ["20260702", "20260704"]
    assert [r.text[:8] for r in root.iter("DTPOSTED")] == [day.replace("-", "") for day, _ in EXPECTED]
    assert [r.text.upper() for r in root.iter("MEMO")] == histories
    assert [(r.date, r.amount) for r in reimport(raw).report_transactions] == EXPECTED
    return [r.text for r in root.iter("FITID")]


@pytest.mark.real_http
@pytest.mark.parametrize("mode", ["free", "worker"])
def test_s01_http(mode, tmp_path, monkeypatch):
    raw = configure_ocr(monkeypatch, ocr([FIRST, SECOND]))
    if mode == "free":
        with public_client(tmp_path) as client:
            owner = {"anonymous_fingerprint": "fp-s01-coverage"}
            response = client.post("/convert", data=owner, files={"file": ("s01.pdf", raw, "application/pdf")})
            assert response.status_code == 200, response.text
            data = response.json()["analysis"]
            ids = check_delivery(client, data, owner)
            saved = client.post(f"/convert-edits/{data['analysis_id']}", params=owner, json={"edits": []})
            assert saved.status_code == 200, saved.text
            assert saved.json()["transactions_total"] == 4
            assert check_delivery(client, {**data, **saved.json()}, owner) == ids
    else:
        with worker_case(tmp_path, raw, include_batch_id=True) as (client, job, batch):
            ids = check_delivery(client, job["result"]["analysis"], {})
            url = f"/api/pro/conversion-batches/{batch}"
            reviewed = client.post(f"{url}/jobs/{job['job_id']}/review", json={})
            assert reviewed.status_code == 200, reviewed.text
            reopened = client.get(url).json()["jobs"][0]
            assert reopened["reviewed_at"]
            assert check_delivery(client, reopened["result"]["analysis"], {}) == ids
    assert len(set(ids)) == 4


def export(tmp_path, monkeypatch, *pages):
    raw = configure_ocr(monkeypatch, ocr(pages))
    return convert(tmp_path, raw)


HEADER = FIRST[:6]
FOOTER = [("Atendimento até 31/12/2026 · tarifa a partir de R$ 9,99", .08, .9)]
AD = [("Conheça nossos serviços", .1, .14), ("Oferta até 01/08/2026 por R$ 30,00", .75, .35)]


@pytest.mark.parametrize("pages,origin", [
    pytest.param([FIRST, SECOND[:15], SECOND[15:]], (1, 1, 2, 3), id="M1"),
    pytest.param([FIRST, HEADER + [("02/07/2026 Saldo Anterior", .08, .15)] + SECOND[8:]],
                 (1, 1, 2, 2), id="M2-inline"),
    pytest.param([FIRST, SECOND[:7] + [("Saldo", .45, .15), ("Anterior", .55, .15)] + SECOND[8:]],
                 (1, 1, 2, 2), id="M2-cells"),
    pytest.param([FIRST, [], AD, SECOND, AD], (1, 1, 4, 4), id="M3"),
    pytest.param([FIRST + FOOTER, HEADER + SECOND + FOOTER], (1, 1, 2, 2), id="M4"),
    pytest.param([FIRST, SECOND[:7] + [("Saldo", .45, .14), ("Anterior", .45, .16)] + SECOND[8:]],
                 (1, 1, 2, 2), id="M5"),
    pytest.param([FIRST + [(t, x, y + .45) for t, x, y in SECOND]], (1, 1, 1, 1), id="M6"),
])
def test_equivalent_presentations(tmp_path, monkeypatch, pages, origin):
    assert_coverage(parse(*pages), origin)
    _, reference = export(tmp_path / "original", monkeypatch, FIRST, SECOND)
    _, actual = export(tmp_path / "transformed", monkeypatch, *pages)
    before, after = [p.read_text(encoding="cp1252") for p in (reference, actual)]
    for name in ("BANKID", "BRANCHID", "ACCTID", "CURDEF", "DTPOSTED", "TRNAMT", "MEMO", "CHECKNUM",
                 "FITID", "BALAMT", "DTASOF"):
        assert fields(before, name) == fields(after, name)


def test_m7_continuation_without_opening_or_header():
    result = parse(FIRST, SECOND[9:])
    assert [(t.date, t.amount) for t in result.transactions] == EXPECTED
    assert result.parse_metrics["verified_closing_balance"] == 160
    assert result.parse_metrics["ledger_date"] == "2026-07-04"
    assert result.parse_metrics["printed_balance_checks"] == 4
    unfinished = parse(FIRST, SECOND[9:15])
    assert len(unfinished.transactions) == 3
    assert unfinished.parse_metrics["balance_bounds_unavailable"]
    assert "ledger_date" not in unfinished.parse_metrics
    assert unfinished.parse_metrics["export_recommendation"] == "review_recommended"


@pytest.mark.parametrize("extra", [
    [("03/07/2026", .08, .2), ("PIX", .45, .2), ("10,00", .9, .2)],
    [("03/07/2026 PIX 10,00 (+)", .08, .2)],
    [("03/07/2026 PIX 10,00", .08, .2)],
    [("10,00 (+)", .9, .2)],
    [("03/07/2026", .08, .2), ("PIX", .45, .2)],
])
def test_m7_ambiguous_continuation(extra):
    with pytest.raises(InvalidFileContentError):
        parse(FIRST, extra)


def test_m7_ambiguous_tail_on_same_page():
    with pytest.raises(InvalidFileContentError):
        parse(FIRST + [("03/07/2026 PIX 10,00", .08, .6)])


def test_three_independent_openings_without_period():
    third = [(t.replace("04/07", "06/07").replace("03/07", "05/07").replace("02/07", "04/07")
              .replace("160,00", "190,00").replace("130,00", "160,00"), x, y) for t, x, y in SECOND]
    result = parse(FIRST, SECOND, third)
    assert [t.amount for t in result.transactions] == [50, -20] * 3
    assert [p["closing_balance"] for p in result.document_parts] == [130, 160, 190]
    assert [p["pages"] for p in result.document_parts] == [[1], [2], [3]]
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


def test_one_page_and_non_financial_appendices(tmp_path, monkeypatch):
    alone, first = export(tmp_path / "alone", monkeypatch, FIRST)
    assert alone.transactions_total == 2
    assert alone.pdf_processing_metrics["export_recommendation"] == "safe_to_export"
    assert parse(FIRST + FOOTER, [], AD).parse_metrics["export_recommendation"] == "safe_to_export"
    _, both = export(tmp_path / "both", monkeypatch, FIRST, SECOND)
    assert fields(first.read_text(encoding="cp1252"), "FITID") == fields(both.read_text(encoding="cp1252"), "FITID")[:2]


def scoped(page, period, account="98765-4"):
    return [("Agência: 1234 Conta: " + account, .08, .045), ("Moeda: BRL", .08, .055),
            ("Período: " + period, .08, .068)] + page


def test_declared_periods_and_identity(tmp_path, monkeypatch):
    first = scoped(FIRST, "01/07/2026 a 02/07/2026")
    second = scoped(SECOND, "03/07/2026 a 04/07/2026")
    data, path = export(tmp_path / "complete", monkeypatch, first, second)
    assert data.pdf_processing_metrics["financial_controls_validated"] == 1
    assert data.closing_balance == 160
    assert inspect_profile(path) == "ok"
    text = path.read_text(encoding="cp1252")
    assert fields(text, "CURDEF") == ["BRL"] * 2
    assert fields(text, "ACCTID") == ["987654"] * 2
    assert fields(text, "BALAMT") == ["130.00", "160.00"]
    again = save(tmp_path / "roundtrip", reimport(path.read_bytes()))
    for name in ("CURDEF", "ACCTID", "TRNAMT", "DTPOSTED", "BALAMT", "DTASOF", "FITID"):
        assert fields(again, name) == fields(text, name)
    for start in ("02", "04"):
        result = parse(first, scoped(SECOND, start + "/07/2026 a 04/07/2026"))
        assert result.parse_metrics["export_recommendation"] == "review_recommended"
        assert len(result.transactions) == 4
    with pytest.raises(InvalidFileContentError):
        parse(first, scoped(SECOND, "03/07/2026 a 04/07/2026", "12345-6"))


def test_divergence_does_not_publish_rejected_control(tmp_path, monkeypatch):
    damaged = SECOND[:-1] + [("160,01 (+)", .9, .4)]
    result = parse(FIRST, damaged)
    assert [p["validated"] for p in result.block_evidence] == [True, False]
    data, path = export(tmp_path, monkeypatch, FIRST, damaged)
    assert data.transactions_total == 4
    assert data.pdf_processing_metrics["export_recommendation"] == "review_recommended"
    assert fields(path.read_text(encoding="cp1252"), "BALAMT") == ["130.00"]


def test_zero_and_unknown_opening():
    zero = [(t.replace("100,00", "0,00").replace("130,00", "30,00"), x, y) for t, x, y in FIRST]
    assert parse(zero).parse_metrics["verified_opening_balance"] == 0
    unknown = parse(HEADER + FIRST[9:])
    assert len(unknown.transactions) == 2
    assert unknown.parse_metrics["balance_bounds_unavailable"] == 1
    assert unknown.parse_metrics["export_recommendation"] == "review_recommended"


def test_sensitivity_to_lost_page_and_false_safe():
    # The remaining page is internally complete. Only the external oracle
    # knows that there should have been four movements.
    truncated = parse(FIRST)
    assert truncated.parse_metrics["export_recommendation"] == "safe_to_export"
    with pytest.raises(AssertionError):
        assert_coverage(truncated)
    result = parse(FIRST, SECOND)
    assert_coverage(result)
    with pytest.raises(AssertionError):
        assert_coverage(replace(result, parse_metrics={**result.parse_metrics, "export_recommendation": "safe_to_export"}))


def test_sensitivity_of_real_artifact(tmp_path, monkeypatch):
    # Two identical debits in the second scope, with both printed controls adjusted.
    repeated = SECOND[:20] + [(t, x, y + .03) for t, x, y in SECOND[15:20]] + [
        (t.replace("160,00", "140,00"), x, y) for t, x, y in SECOND[20:]]
    data, path = export(tmp_path, monkeypatch, FIRST, repeated)
    raw = path.read_bytes()
    assert data.transactions_total == 5
    root = response_tree(raw.decode("cp1252"), banks=2)
    assert [v.text for v in root.iter("TRNAMT")] == ["50.00", "-20.00", "50.00", "-20.00", "-20.00"]
    assert len({v.text for v in root.iter("FITID")}) == 5
    rows = re.findall(rb"<STMTTRN>.*?</STMTTRN>", raw, re.S)
    responses = re.findall(rb"<STMTTRNRS>.*?</STMTTRNRS>", raw, re.S)
    assert not snapshot_difference(raw, raw)
    for changed in (
        raw.replace(rows[0], b""), raw.replace(rows[-1], b""),
        raw.replace(b"<TRNAMT>50.00", b"<TRNAMT>50.01", 1),
        raw.replace(b"<TRNAMT>-20.00", b"<TRNAMT>20.00", 1),
        raw.replace(b"<BALAMT>140.00", b"<BALAMT>130.00"),
        raw.replace(responses[-1], b""),
    ):
        assert snapshot_difference(raw, changed)


@pytest.mark.parametrize("token", ["50,01 (+)", "50,00 (-)"])
def test_source_mutation_is_detected_by_printed_checks(token):
    changed = [(token if t == "50,00 (+)" else t, x, y) for t, x, y in SECOND]
    result = parse(FIRST, changed)
    assert len(result.transactions) == 4
    assert result.parse_metrics["statement_validation_failed"] == 1
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


def cash_pages():
    first = [(line.text, line.bbox["left"], line.bbox["top"]) for line in bb_source().pages[0].lines]
    following = {"30/06/2026": "31/07/2026", "01/07/2026": "01/08/2026", "31/07/2026": "31/08/2026",
                 "100,00 C": "80,00 C", "80,00 C": "60,00 C", "123.001": "123.002"}
    return first, [(following.get(t, t), x, y) for t, x, y in first]


@pytest.mark.parametrize("mode", ["ocr", "native"])
def test_cash_columns(mode, monkeypatch, tmp_path):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    pages = cash_pages()
    raw = grid_pdf(pages) if mode == "native" else configure_ocr(monkeypatch, ocr(pages))
    data, path = convert(tmp_path, raw)
    assert [(row.date, row.amount, row.source_page) for row in data.report_transactions] == [
        ("2026-07-01", -20, 1), ("2026-08-01", -20, 2)]
    assert data.pdf_processing_metrics["export_recommendation"] == "review_recommended"
    text = path.read_text(encoding="cp1252")
    assert fields(text, "BALAMT") == ["80.00", "60.00"]
    assert [value[:8] for value in fields(text, "DTASOF")] == ["20260731", "20260831"]


def test_cash_columns_continuation_and_ambiguity():
    first, second = cash_pages()
    assert parse(first, AD).parse_metrics["export_recommendation"] == "safe_to_export"
    result = parse(first, [], second[8:])
    assert [r.amount for r in result.transactions] == [-20, -20]
    assert result.parse_metrics["verified_closing_balance"] == 60
    with pytest.raises(InvalidFileContentError):
        parse(first, [(t if t != "20,00 D" else "ilegível", x, y) for t, x, y in second])


def test_cash_limit_summary_is_not_a_ledger_or_a_page_exemption():
    first, second = cash_pages()
    costs = [("Limite de crédito", .09, .5), ("900,00 C", .87, .5), ("CET ao mês", .09, .55),
             ("25,00", .87, .55), ("Data de vencimento", .09, .6), ("01/09/2026", .85, .6)]
    assert parse(first, costs).parse_metrics["export_recommendation"] == "safe_to_export"
    with pytest.raises(InvalidFileContentError):
        parse(first, costs + [("144 PIX ENVIADO", .35, .25), ("20,00 D", .75, .25)])
    assert len(parse(first, second + costs).transactions) == 2
