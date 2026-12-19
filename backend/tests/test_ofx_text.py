"""REL-03.4. Check the actual artifacts, including successive native conversions."""

import csv
import re
import unicodedata
from html import escape
from io import BytesIO
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import InvalidFileContentError
from app.application.models import NormalizedTransaction
from app.application.ofx_writer import build_ofx_statement
from app.application.parsers.ofx import parse_ofx_transactions
from app.application.s3_analysis_storage import S3AnalysisStorage
from app.application.storage_service import TempAnalysisStorage
from app.dependencies import get_async_conversion_report_service, get_report_service
from app.main import app
from tests.ocr_conversion_http_helpers import public_client, worker_case
from tests.ofx_response_helpers import fixed_ofx_clock
from tests.test_ofx_accounts import OWNER, analyze, block, document, entry
from tests.test_passive_conversion import FIXTURES
from tests.test_s3_analysis_storage import FakeS3Client

HEADER = b"OFXHEADER:100\r\nDATA:OFXSGML\r\nVERSION:102\r\nSECURITY:NONE\r\nENCODING:USASCII\r\nCHARSET:1252\r\n"


def native(text, extra=""):
    posting = entry("T", memo=escape(text, quote=False)).replace("<MEMO>", extra + "<MEMO>")
    return document(block("000123", posting))


def exported(root, raw):
    storage = TempAnalysisStorage(root)
    data = analyze(raw)
    storage.save_analysis(data)
    return storage.get_convert_report_path(data.analysis_id, "ofx").read_bytes()


@pytest.mark.parametrize(
    "text",
    [
        "PAGAMENTO ÁGUA",
        "TRANSFERÊNCIA BANCÁRIA",
        "AÇÃO & CAFÉ",
        "SÃO PAULO",
        "JOÃO DA SILVA",
        "Ação & Café <PIX> €",
        "\"' </STMTTRN><TRNAMT>999 &amp; &copy; &",
    ],
)
def test_bytes_and_three_cycles(tmp_path, text):
    raw = native(text)
    identities = []
    for cycle in range(3):
        raw = exported(tmp_path / str(cycle), raw)
        assert raw.startswith(HEADER) and b"\r\n\r\n<OFX>" in raw
        assert b"\n" not in raw.replace(b"\r\n", b"") and b"\r\r" not in raw
        assert raw.count(b"<STMTTRN>") == raw.count(b"<TRNAMT>") == 1
        assert b"<MEMO>" + escape(text, quote=False).encode("cp1252") + b"\r\n" in raw
        (row,) = parse_ofx_transactions(raw)
        assert (row.description, row.amount, row.date) == (text, -9.9, "2026-11-01")
        identities.append(row.statement_account["ofx_source"]["fitid"])
    assert len(set(identities)) == 1


def test_declared_encoding_precedes_guess_and_legacy_without_header():
    body = native("CAFÉ €").decode().encode("cp1252")
    for prefix in (HEADER + b"\r\n", b""):
        assert parse_ofx_transactions(prefix + body)[0].description == "CAFÉ €"
    ambiguous = native("X").replace(b"<MEMO>X", b"<MEMO>\xc3\xa9")
    assert parse_ofx_transactions(HEADER + b"\r\n" + ambiguous)[0].description == "\xc3\xa9"
    assert parse_ofx_transactions(ambiguous)[0].description == "é"
    assert parse_ofx_transactions(b"\xef\xbb\xbf" + ambiguous)[0].description == "é"
    cp1251 = HEADER.replace(b"1252", b"1251") + b"\r\n" + native("Тест").decode().encode("cp1251")
    assert parse_ofx_transactions(cp1251)[0].description == "Тест"


def test_misdeclared_historical_utf8_requires_matching_v2():
    for text in ("Pagamento Água", "Ação & Café <PIX> €"):
        row = NormalizedTransaction("2026-11-01", text, -9.90, "outflow")
        raw = build_ofx_statement([row]).encode("utf-8")
        assert parse_ofx_transactions(raw)[0].description == text
    foreign = re.sub(rb"<FITID>\w+", b"<FITID>bank", raw)
    assert parse_ofx_transactions(foreign)[0].description == text.encode().decode("cp1252")


def test_unicode_forms_do_not_renumber_repetitions(tmp_path):
    results = []
    for form in ("NFC", "NFD"):
        text = unicodedata.normalize(form, "AÇÃO & CAFÉ")
        raw = document(block("000123", *(entry(fid, memo=escape(text)) for fid in ("X", "Y"))))
        artifact = exported(tmp_path / form, raw)
        results.append(re.findall(rb"<FITID>([0-9a-f]{32})", artifact))
        assert artifact.count(b"<MEMO>A\xc7\xc3O &amp; CAF\xc9\r\n") == 2
    assert len(set(results[0])) == 2 and results[0] == results[1]


@pytest.mark.parametrize("size", [31, 32, 33, 254, 255])
def test_full_description_without_oversized_name(tmp_path, size):
    text = "X" * size
    raw = exported(tmp_path, native(text))
    assert parse_ofx_transactions(raw)[0].description == text
    assert re.findall(rb"<NAME>([^\r\n<]+)", raw) == ([text.encode()] if size <= 32 else [])
    assert b"<MEMO>" + text.encode() + b"\r\n" in raw


@pytest.mark.parametrize("name", ["LOJA", "PARCELA 2"])
def test_both_fields_and_both_references_survive_edits(tmp_path, name):
    extra = "<CHECKNUM>00001<REFNUM>AB12<NAME>" + name
    data = analyze(native("PARCELA 2", extra))
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(data)
    row = data.preview_transactions[0]
    before = storage.get_convert_report_path(data.analysis_id, "ofx").read_bytes()
    assert row.description == "PARCELA 2"
    assert re.findall(rb"<(CHECKNUM|REFNUM|NAME|MEMO)>([^\r\n<]+)", before) == [
        (b"CHECKNUM", b"00001"),
        (b"REFNUM", b"AB12"),
        (b"NAME", name.encode()),
        (b"MEMO", b"PARCELA 2"),
    ]
    for text in ("PAGAMENTO ÁGUA", row.description):
        storage.apply_convert_edits(
            data.analysis_id, [dict(row_id=row.transaction_id, date=row.date, description=text, debit=9.90)]
        )
        current = storage.get_convert_report_path(data.analysis_id, "ofx").read_bytes()
        (item,) = parse_ofx_transactions(current)
        assert item.description == text
        source = item.statement_account["ofx_source"]
        assert (source["checknum"], source["refnum"]) == ("00001", "AB12")
        assert source["name"] == (name if name == "LOJA" else text)
    assert re.findall(rb"<FITID>\w+", current) == re.findall(rb"<FITID>\w+", before)


@pytest.mark.parametrize(("tag", "size"), [("CHECKNUM", 11), ("CHECKNUM", 12), ("REFNUM", 31), ("REFNUM", 32)])
def test_reference_limits_before_escape(tag, size):
    value = "0" * (size - 2) + "&<"
    row = NormalizedTransaction("2026-11-01", "ÁGUA", -1, "outflow", value, tag)
    raw = build_ofx_statement([row]).encode("cp1252")
    assert f"<{tag}>{escape(value)}".encode() in raw
    assert parse_ofx_transactions(raw)[0].document_number == value


def test_multiline_stops_at_markup_and_preserves_source_and_other_postings():
    first = entry("X", memo="Linha 1\r\nLinha 2</MEMO>\r\nRODAPÉ")
    second = entry("Y", memo="COMPRA\nPARCELA 2")
    raw = document(block("000123", first, "CABEÇALHO", second, entry("Z", memo="COMPRA\nPARCELA 2")))
    rows = parse_ofx_transactions(raw)
    assert [r.description for r in rows] == ["Linha 1\r\nLinha 2", "COMPRA\nPARCELA 2", "COMPRA\nPARCELA 2"]
    assert [r.statement_account["ofx_source"]["memo"] for r in rows] == [r.description for r in rows]
    assert [(r.date, r.amount) for r in rows] == [("2026-11-01", -9.9)] * 3
    ids = re.findall(r"<FITID>(\w+)", build_ofx_statement(rows))
    assert ids[0] == "35791d179fdbc5c00a51ce0eaa0a2730" and len(set(ids)) == 3


@pytest.mark.parametrize("text", ["Linha 1\nLinha 2", "Linha 1\r\nLinha 2", "Linha 1\tLinha 2"])
def test_formatting_and_identity_in_three_cycles(tmp_path, text):
    raw = native(text)
    assert analyze(raw).preview_transactions[0].description == text
    for cycle in range(3):
        raw = exported(tmp_path / str(cycle), raw)
        assert b"<MEMO>Linha 1 Linha 2\r\n" in raw
        assert b"<FITID>35791d179fdbc5c00a51ce0eaa0a2730\r\n" in raw
        assert parse_ofx_transactions(raw)[0].description == "Linha 1 Linha 2"


def test_lines_control_has_its_own_account_and_complementary_payee(tmp_path):
    raw = native("COMPRA\nPARCELA 2", "<NAME>LOJA").replace(b"<BRANCHID>01", b"")
    assert analyze(raw).preview_transactions[0].description == "COMPRA\nPARCELA 2"
    for cycle in range(3):
        raw = exported(tmp_path / str(cycle), raw)
        assert b"<NAME>LOJA\r\n" in raw and b"<MEMO>COMPRA PARCELA 2\r\n" in raw
        assert b"<FITID>a3f696652a51936f843035cc6a61736c\r\n" in raw
        (row,) = parse_ofx_transactions(raw)
        assert (row.amount, row.date, row.statement_account["account_number"]) == (-9.9, "2026-11-01", "000123")


@pytest.mark.parametrize(
    ("text", "extra", "reason"),
    [
        ("X" * 256, "", "255"),
        ("東京", "", "caractere"),
        ("A\x01B", "", "controle"),
        ("TARIFA", "<REFNUM>" + "0" * 33, "32"),
        ("TARIFA", "<CHECKNUM>" + "0" * 13, "12"),
        ("TARIFA", "<NAME>" + "A" * 33, "32"),
    ],
)
def test_format_limits_do_not_drop_rows_or_prevent_review(tmp_path, text, extra, reason):
    raw = native(text, extra).replace(b"</BANKTRANLIST>", entry("Y").encode() + b"</BANKTRANLIST>")
    data = analyze(raw)
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(data)
    assert [r.description for r in data.preview_transactions] == [text, "TARIFA"]
    with pytest.raises(InvalidFileContentError, match=reason):
        storage.get_convert_report_path(data.analysis_id, "ofx")
    assert not (tmp_path / data.analysis_id / "converted.ofx").exists()
    content = storage.get_convert_report_path(data.analysis_id, "csv").read_text(encoding="utf8")
    assert text in content and extra.split(">")[-1] in content
    if "\x01" not in text:
        rows = list(load_workbook(storage.get_convert_report_path(data.analysis_id, "xlsx")).active.values)
        assert len(rows) == 3 and rows[1][1] == text
        if extra:
            assert extra.split(">")[-1] in rows[1]
    else:
        with pytest.raises(InvalidFileContentError, match="CSV"):
            storage.get_convert_report_path(data.analysis_id, "xlsx")


def test_recover_export_after_edit_across_s3_reloads(tmp_path):
    client = FakeS3Client()

    def storage(name):
        return S3AnalysisStorage(root_dir=tmp_path / name, bucket="synthetic", s3_client=client)

    data = analyze(native("ÁGUA"))
    (row,) = data.preview_transactions
    storage("worker").save_analysis(data)
    for i, text in enumerate(["東京", "ÁGUA"]):
        storage(f"api{i}").apply_convert_edits(
            data.analysis_id, [dict(row_id=row.transaction_id, date=row.date, description=text, debit=9.90)]
        )
        reopened = storage(f"read{i}")
        if not i:
            with pytest.raises(InvalidFileContentError, match="OFX"):
                reopened.get_convert_report_path(data.analysis_id, "ofx")
            assert text in reopened.get_convert_report_path(data.analysis_id, "csv").read_text(encoding="utf8")
        else:
            assert b"<MEMO>\xc1GUA\r\n" in reopened.get_convert_report_path(data.analysis_id, "ofx").read_bytes()


@pytest.mark.real_http
@fixed_ofx_clock
def test_pdf_http_worker_zip_and_reimport_have_identical_bytes(tmp_path, monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    pdf = (FIXTURES / "Extrato-A.pdf").read_bytes()

    def downloads(client, identifier, owner):
        assert client.get("/report/" + identifier, params=owner).status_code == 200
        results = []
        for fmt in ("ofx", "csv", "xlsx", "ofx"):
            response = client.get("/convert-report/" + identifier, params={**owner, "format": fmt})
            assert response.status_code == 200
            if fmt == "ofx":
                assert response.headers["content-type"] == "application/x-ofx"
                assert response.content.startswith(HEADER)
                assert response.content.count(b"<MEMO>TARIFA BANC\xc1RIA\r\n") == 2
                results.append(response.content)
        assert results[0] == results[1]
        return results[0]

    with public_client(tmp_path / "free") as client:
        response = client.post("/convert", data=OWNER, files={"file": ("extrato.pdf", pdf, "application/pdf")})
        assert response.status_code == 200
        initial = downloads(client, response.json()["analysis"]["analysis_id"], OWNER)
        response = client.post("/convert", data=OWNER, files={"file": ("extrato.ofx", initial, "application/x-ofx")})
        assert response.status_code == 200
        assert downloads(client, response.json()["analysis"]["analysis_id"], OWNER) == initial
        invalid = native("TESTE").replace(b"-9.90", b"-9.901")
        assert (
            client.post("/convert", data=OWNER, files={"file": ("erro.ofx", invalid, "application/x-ofx")}).status_code
            == 400
        )
    with worker_case(tmp_path / "pro", pdf, include_batch_id=True) as (client, job, batch):
        app.dependency_overrides[get_report_service] = app.dependency_overrides[get_async_conversion_report_service]
        assert downloads(client, job["analysis_id"], {}) == initial
        response = client.get(f"/api/pro/conversion-batches/{batch}/export")
        assert response.status_code == 200
        with ZipFile(BytesIO(response.content)) as archive:
            (name,) = archive.namelist()
            assert name.endswith(".ofx") and archive.read(name) == initial
        identifier = job["analysis_id"]
        row = job["result"]["analysis"]["preview_transactions"][0]
        for text in ["Mercado 東京", row["description"]]:
            saved = client.post(
                f"/api/pro/convert-edits/{identifier}",
                json={
                    "batch_id": batch,
                    "job_id": job["job_id"],
                    "edits": [dict(row_id=row["transaction_id"], date=row["date"], description=text, credit=350.50)],
                },
            )
            assert saved.status_code == 200, saved.text
            direct = client.get(f"/convert-report/{identifier}", params={"format": "ofx"})
            package = client.get(f"/api/pro/conversion-batches/{batch}/export")
            if text == row["description"]:
                assert direct.content == initial and package.status_code == 200
            else:
                for rejected in (direct, package):
                    assert rejected.status_code == 400
                    assert "caractere" in rejected.json()["detail"] and "CSV" in rejected.json()["detail"]
                assert text.encode() in client.get(f"/convert-report/{identifier}", params={"format": "csv"}).content


@pytest.mark.real_http
def test_free_keeps_full_native_fields_when_only_ofx_is_ineligible(tmp_path):
    with public_client(tmp_path) as client:
        raw = native("X" * 260, "<CHECKNUM>00001<REFNUM>" + "0" * 40 + "<NAME>LOJA")
        response = client.post("/convert", data=OWNER, files={"file": ("limites.ofx", raw, "application/x-ofx")})
        assert response.status_code == 200
        result = response.json()["analysis"]
        (row,) = result["preview_transactions"]
        assert row["description"] == "X" * 260 and row["document_number"] == "0" * 40
        path = "/convert-report/" + result["analysis_id"]
        rejected = client.get(path, params={**OWNER, "format": "ofx"})
        assert rejected.status_code == 400 and "255" in rejected.json()["detail"]
        res = client.get(path, params={**OWNER, "format": "csv"})
        assert res.status_code == 200 and b"00001" in res.content and b"0" * 40 in res.content and b"X" * 260 in res.content
        assert client.get(path, params={**OWNER, "format": "xlsx"}).status_code == 200


@pytest.mark.parametrize("size", [32, 33, 80])
def test_generic_document_is_not_a_bank_reference(tmp_path, size):
    description = "X" * size
    document_number = "0" * (255 - size - len(" | Documento: "))

    def write(number):
        row = NormalizedTransaction("2026-11-01", description, -9.90, "outflow", number)
        return build_ofx_statement([row]).encode("cp1252")

    raw = write(document_number)
    assert (b"<NAME>" in raw) == (size <= 32)
    unrelated = re.sub(rb"<FITID>\w+", b"<FITID>" + b"a" * 32, raw)
    (bank_row,) = parse_ofx_transactions(unrelated)
    assert bank_row.document_number is None
    assert bank_row.description == f"{description} | Documento: {document_number}"
    for cycle in range(3):
        assert raw.count(b" | Documento: ") == 1 and b"<REFNUM>" not in raw
        (row,) = parse_ofx_transactions(raw)
        assert (row.description, row.document_number, row.document_reference_type) == (description, document_number, None)
        after = exported(tmp_path / str(cycle), raw)
        assert re.findall(rb"<FITID>\w+", after) == re.findall(rb"<FITID>\w+", raw)
        raw = after
    with pytest.raises(InvalidFileContentError, match="255"):
        write(document_number + "1")


def test_original_fields_are_not_formulas(tmp_path):
    data = analyze(native("COMPRA", "<NAME>=1+1"))
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(data)
    with storage.get_convert_report_path(data.analysis_id, "csv").open(encoding="utf-8-sig") as stream:
        assert "'=1+1" in list(csv.reader(stream))[1]
    sheet = load_workbook(storage.get_convert_report_path(data.analysis_id, "xlsx")).active
    cell = sheet[2][[c.value for c in sheet[1]].index("Nome de origem")]
    assert cell.data_type == "s" and cell.value == "=1+1"


@pytest.mark.parametrize("text", ["PAGAMENTO ÁGUA", "Mercado 東京", "T" * 256])
def test_csv_source_preserves_text_before_normalization(tmp_path, text):
    data = (
        build_default_conversion_pipeline()
        .run(
            filename="historico.csv",
            raw_bytes=f"date,description,amount\n2026-11-01,{text},-9.90\n".encode(),
            analysis_id="an_csv",
        )
        .analysis_data
    )
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(data)
    csv_content = storage.get_convert_report_path(data.analysis_id, "csv").read_text(encoding="utf8")
    if text == "PAGAMENTO ÁGUA":
        assert "PAGAMENTO AGUA" in csv_content
        assert list(data.source_descriptions.values()) == [text]
        assert b"<MEMO>PAGAMENTO \xc1GUA\r\n" in storage.get_convert_report_path(data.analysis_id, "ofx").read_bytes()
    else:
        assert text in csv_content
        assert data.preview_transactions[0].description == text
        with pytest.raises(InvalidFileContentError, match="OFX"):
            storage.get_convert_report_path(data.analysis_id, "ofx")


def test_no_ambiguous_generic_annotation_without_a_name():
    row = NormalizedTransaction("2026-11-01", "X" * 33 + " | Documento: ORIGINAL", -9.90, "outflow", "1" * 13)
    with pytest.raises(InvalidFileContentError, match="documento"):
        build_ofx_statement([row])


def test_long_wise_documents_survive_without_inventing_a_reference(tmp_path, monkeypatch):
    from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
    from tests.test_wise_statements import wise_lines

    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    pdf = generate_native_text_pdf((tuple(wise_lines()),))
    analysis = (
        build_default_conversion_pipeline().run(filename="wise.pdf", raw_bytes=pdf, analysis_id="an_wise").analysis_data
    )
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(analysis)
    raw = storage.get_convert_report_path(analysis.analysis_id, "ofx").read_bytes()
    expected = [
        (analysis.source_descriptions[row.transaction_id], row.document_number, row.amount, row.date)
        for row in analysis.report_transactions
    ]
    assert expected[1][:2] == ("Obtenção dos dados bancários da Wise", "BANK_DETAILS_ORDER_CHECKOUT-invoice-100002")
    identifiers = re.findall(rb"<FITID>\w+", raw)
    assert len(set(identifiers)) == len(expected) == 6
    for cycle in range(3):
        rows = parse_ofx_transactions(raw)
        assert [(r.description, r.document_number, r.amount, r.date) for r in rows] == expected
        assert raw.count(b" | Documento: ") == 6 and b"<REFNUM>" not in raw
        raw = exported(tmp_path / str(cycle), raw)
        assert re.findall(rb"<FITID>\w+", raw) == identifiers
