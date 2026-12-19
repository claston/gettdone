"""Synthetic signed cents and independent reads of the exported SGML."""
import json
import re
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import InvalidFileContentError
from app.application.ofx_writer import build_ofx_statement
from app.application.parsers.bank_statement import parse_bank_statement_rows
from app.application.parsers.ofx import parse_ofx_transactions
from app.application.statement_account_export import statement_currency
from app.application.storage_service import TempAnalysisStorage
from app.application.structured_conversion import build_structured_conversion_result_from_analysis_data
from tests.ocr_conversion_http_helpers import public_client
from tests.ofx_response_helpers import fixed_ofx_clock, response_tree
from tests.test_ofx_corrections import DELETE, ORIGINAL, OWNER, REPLACE, cents, document, entry, statement
from tests.test_passive_conversion import read_export


def block(number, *items, balance="90.10", currency="BRL", **kwargs):
    return (statement(*items, account=number, **kwargs)
            .replace("<STMTRS>", f"<STMTRS><CURDEF>{currency}")
            .replace("<BANKTRANLIST>", "<BANKTRANLIST><DTSTART>20261101<DTEND>20261201")
            .replace("</STMTRS>", f"<LEDGERBAL><BALAMT>{balance}<DTASOF>20261130235959[-3:BRT]</LEDGERBAL>"
                     "<AVAILBAL><BALAMT>0.00<DTASOF>20261129</AVAILBAL></STMTRS>"))


FIRST = block("12345", ORIGINAL)
SECOND = block("67890", ORIGINAL, balance="190.10")
SAMPLE = document(FIRST, SECOND)


def analyze(raw):
    return build_default_conversion_pipeline().run(filename="test.ofx", raw_bytes=raw, analysis_id="an_test").analysis_data


def fields(text, name):
    return re.findall(rf"<{name}>([^<\r\n]+)", text)


def matrix(raw):
    return [(fields(s, "ACCTID"), [cents(v) for v in fields(s, "TRNAMT")], fields(s, "BALAMT"))
            for s in re.findall(r"<STMTRS>(.*?)</STMTRS>", raw, re.S)]


@pytest.mark.real_http
@fixed_ofx_clock
def test_free_cycle(tmp_path):
    with public_client(tmp_path) as client:
        def upload(raw):
            response = client.post("/convert", data=OWNER, files={"file": ("accounts.ofx", raw, "application/x-ofx")})
            assert response.status_code == 200, response.text
            return response.json()["analysis"]

        original = upload(SAMPLE)
        exported = verify_accounts(client, original, OWNER)
        imported = upload(exported)
        assert [row["statement_account"]["account_number"] for row in imported["preview_transactions"]] == ["12345", "67890"]
        ids = [row["statement_account"]["ofx_source"]["fitid"] for row in imported["preview_transactions"]]
        assert ids == fields(exported.decode(), "FITID")


def verify_accounts(client, analysis, owner, context=None, currency="BRL"):
    identifier = analysis["analysis_id"]
    path = "/convert-report/" + identifier

    def download():
        response = client.get(path, params={**owner, "format": "ofx"})
        assert response.status_code == 200, response.text
        response_tree(response.text, banks=2)
        return response.text

    original = download()
    expected = [(["12345"], [-990], ["90.10", "0.00"]), (["67890"], [-990], ["190.10", "0.00"])]
    assert matrix(original) == expected
    assert fields(original, "DTASOF") == ["20261130235959[-3:BRT]", "20261129"] * 2
    assert fields(original, "DTEND") == ["20261201"] * 2
    assert fields(original, "CURDEF") == [currency] * 2
    assert len(set(fields(original, "FITID"))) == 2
    assert all(re.fullmatch("[0-9a-f]{32}", fid) for fid in fields(original, "FITID"))
    assert analysis["closing_balance"] is None and analysis["account_number"] is None
    assert analysis["reconciliation"]["potential_duplicates"] == 0
    rows = analysis["preview_transactions"]
    assert [row["statement_account"]["ofx_source"]["fitid"] for row in rows] == ["A", "A"]
    assert [row["statement_account"]["account_number"] for row in rows] == ["12345", "67890"]
    assert client.get(path, params={**owner, "format": "ofx", "account_number": "000000"}).status_code == 400
    edit_path = ("/api/pro" if context else "") + "/convert-edits/" + identifier
    for action, value, amounts in [("update", 12, [-1200]), ("delete", None, []), ("restore", 9.90, [-990])]:
        edit = {"action": action, "row_id": rows[0]["transaction_id"], "date": "2026-11-01", "description": "TARIFA", "debit": value}
        saved = client.post(edit_path, params=owner, json={**(context or {}), "edits": [edit]})
        assert saved.status_code == 200, saved.text
        assert saved.json()["preview_transactions"][0]["statement_account"]["ofx_source"]["fitid"] == "A"
        ofx = download()
        assert matrix(ofx) == [(["12345"], amounts, expected[0][2]), expected[1]]
        for name in ("DTASOF", "DTSTART", "DTEND"):
            assert fields(ofx, name) == fields(original, name)
        first, second = (r["statement_account"] for r in saved.json()["preview_transactions"])
        assert "ofx_review" not in second
        if action == "restore":
            assert "ofx_review" not in first
        else:
            assert first["ofx_review"]["net_change"] == (-2.10 if action == "update" else 9.90)
        assert ofx.split("<STMTRS>")[2] == original.split("<STMTRS>")[2]
        csv = read_export(client, identifier, owner, "csv")
        assert [(row["account_number"], cents(row["amount"]), row["currency"]) for row in csv] == [
            *(("12345", a, currency) for a in amounts), ("67890", -990, currency)]
        xlsx = read_export(client, identifier, owner, "xlsx")
        report = client.get("/report/" + identifier, params=owner)
        workbook = load_workbook(BytesIO(report.content))
        for summary in (xlsx["Resumo"], list(workbook["Resumo"].values)):
            assert [r[7] for r in summary[1:]] == [90.10, 190.10]
            assert [r[11] for r in summary[1:]] == [0, 0]
            assert summary[1][summary[0].index("Variação líquida")] == {"update": -2.1, "delete": 9.9, "restore": None}[action]
            assert ("diverge" in summary[1][8]) == (action != "restore")
            assert summary[2][8] == "Sem conferência independente"
        for sheet in (xlsx["Conversao"], list(workbook["Transacoes"].values)):
            assert [r[7] for r in sheet[1:]] == ["12345"] * len(amounts) + ["67890"]
            assert all(r[sheet[0].index("Moeda")] == currency for r in sheet[1:])
    assert download() == original
    return original.encode()


@pytest.mark.parametrize("variant", ["bank", "branch", "account", "type", "key"])
def test_identity_and_corrections(variant):
    different = {"bank": ("<BANKID>033", "<BANKID>33"), "branch": ("<BRANCHID>01", "<BRANCHID>1"),
                 "account": ("<ACCTID>12345", "<ACCTID>012345"), "type": ("CHECKING", "SAVINGS"),
                 "key": ("</BANKACCTFROM>", "<ACCTKEY>K</BANKACCTFROM>")}[variant]
    second = block("12345", ORIGINAL, REPLACE).replace(*different)
    first = block("12345", ORIGINAL, DELETE, entry("Z"))
    for raw in (document(first, second), document(second, first)):
        for source in (raw, re.sub(rb"<(\w+)>([^<\s][^<]*)", rb"<\1>\2</\1>", raw)):
            rows = analyze(source).preview_transactions
            assert len({r.statement_account["account_id"] for r in rows}) == 2
            assert sorted((r.statement_account["ofx_source"]["fitid"], cents(r.amount)) for r in rows) == [("B", -1000), ("Z", -990)]
            sources = [r.statement_account["ofx_source"] for r in rows]
            assert next(s for s in sources if s["fitid"] == "B")["correctfitid"] == "A"
    with pytest.raises(InvalidFileContentError):
        parse_ofx_transactions(document(FIRST, block("12345", DELETE).replace(*different)))


@pytest.mark.parametrize("bad", [
    SECOND.replace("<ACCTID>67890", ""), SECOND.replace("<BANKID>033", ""),
    SECOND.replace("<ACCTID>67890", "<ACCTID>1<ACCTID>2"), SECOND.replace("BANKACCTFROM", "BANKACCTTO"),
    SECOND + ORIGINAL, SECOND.replace("</STMTTRN>", ""), SECOND.replace("</STMTRS>", ""),
    SECOND.replace("<LEDGERBAL>", "<LEDGERBAL><BALAMT>4"),
], ids=["missing-account", "missing-bank", "double", "destination", "orphan", "truncated", "open", "balance"])
def test_unbound_never_returns_partial_result(bad):
    with pytest.raises(InvalidFileContentError):
        analyze(document(FIRST, bad))


def test_opposites_and_repetitions():
    items = [entry("T", "-20", memo="PIX"), entry("R", "-7"), ORIGINAL]
    other = [entry("T", "20", memo="PIX"), entry("R", "7", memo="ESTORNO"), ORIGINAL]
    separated = analyze(document(statement(*items), statement(*other, account="2")))
    together = analyze(document(statement(*items, *other), statement(account="2")))
    assert (separated.matched_groups, separated.reversed_entries, separated.potential_duplicates) == (0, 0, 0)
    assert (together.matched_groups, together.reversed_entries, together.potential_duplicates) == (1, 2, 1)
    assert together.transactions_total == separated.transactions_total == 6


def test_unscoped_reconciliation_cannot_pool_accounts():
    with pytest.raises(InvalidFileContentError):
        parse_bank_statement_rows("accounts.ofx", SAMPLE)


def test_native_identity_does_not_replace_document_or_converter_identity():
    raw = document(statement(entry("00x&amp;a").replace("<MEMO>", "<REFNUM>001<CHECKNUM>002<MEMO>")))
    data = analyze(raw)
    row = data.preview_transactions[0]
    assert row.statement_account["ofx_source"]["fitid"] == "00x&a"
    assert row.statement_account["ofx_source"]["checknum"] == "002"
    assert row.document_number == "001" and row.transaction_id != "00x&a"
    structured = build_structured_conversion_result_from_analysis_data(data)
    assert structured.transactions[0].statement_account == row.statement_account


@pytest.mark.parametrize("currency", ["USD", "EUR"])
def test_single_currency_across_blocks_and_edit(tmp_path, currency):
    raw = document(block("A-01", ORIGINAL, currency=currency), block("A01", ORIGINAL, balance="0", currency=currency))
    data = analyze(raw)
    assert statement_currency(vars(data)) == currency
    assert data.net_total == -19.8 and data.potential_duplicates == 0
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(data)
    for step in (0, 1):
        if step:
            storage.apply_convert_edits(data.analysis_id, [{"row_id": data.preview_transactions[0].transaction_id,
                "date": "2026-11-02", "description": "TESTE", "debit": 123}])
        exported = storage.get_convert_report_path(data.analysis_id, "ofx").read_text(encoding="cp1252")
        assert fields(exported, "CURDEF") == [currency, currency]
        assert fields(exported, "ACCTID") == ["A-01", "A01"]
        assert fields(exported, "TRNAMT") == ["-123.00" if step else "-9.90", "-9.90"]
        assert fields(exported, "BALAMT")[-2:] == ["0.00", "0.00"]
        assert [r.statement_account["ofx_source"]["currency"] for r in analyze(exported.encode()).preview_transactions] == [currency] * 2


def test_international_card_already_billed_in_brl(tmp_path):
    original = "<ORIGCURRENCY><CURRATE>5.5000<CURSYM>USD</ORIGCURRENCY>"
    purchase = entry("001", "-55.00", memo="COMPRA USD 10").replace("</STMTTRN>", original + "</STMTTRN>")
    raw = document("<CCSTMTRS><CURDEF>BRL<CCACCTFROM><ACCTID>0001</CCACCTFROM>"
                   f"<BANKTRANLIST>{purchase}{ORIGINAL}</BANKTRANLIST></CCSTMTRS>")
    for _ in range(2):
        data = analyze(raw)
        assert cents(data.net_total) == -6490
        assert data.preview_transactions[0].statement_account["ofx_source"]["original_currency"] == "USD"
        assert data.preview_transactions[0].statement_account["ofx_source"]["currate"] == "5.5000"
        assert statement_currency(vars(data)) == "BRL"
        storage = TempAnalysisStorage(tmp_path)
        storage.save_analysis(data)
        raw = storage.get_convert_report_path(data.analysis_id, "ofx").read_bytes()
        assert b"<CCACCTFROM>" in raw and b"<CURDEF>BRL" in raw and b"<ORIGCURRENCY>" in raw
        assert fields(raw.decode(), "TRNAMT") == ["-55.00", "-9.90"]


@pytest.mark.parametrize("different", ["<CURRENCY><CURRATE>5.0<CURSYM>USD</CURRENCY>", None])
def test_no_exchange_or_mixed_total(different):
    raw = (document(block("1", ORIGINAL, ORIGINAL.replace("</STMTTRN>", different + "</STMTTRN>"))) if different
           else document(FIRST, block("12345", ORIGINAL, currency="USD")))
    rows = parse_ofx_transactions(raw)
    assert [row.statement_account["ofx_source"]["currency"] for row in rows] == ["BRL", "USD"]
    with pytest.raises(InvalidFileContentError):
        build_ofx_statement(rows)
    with pytest.raises(InvalidFileContentError, match="por moeda"):
        analyze(raw)
    with pytest.raises(InvalidFileContentError, match="por moeda"):
        parse_bank_statement_rows("mixed.ofx", raw)


def test_currency_cannot_redirect_a_correction():
    for action in (DELETE, REPLACE):
        with pytest.raises(InvalidFileContentError, match="correção"):
            parse_ofx_transactions(document(FIRST, block("12345", action, currency="EUR")))


def test_multiple_periods_repetitions_empty_blocks_and_anchored_insert(tmp_path):
    later = block("12345", entry("B", date="20261201"), balance="80.20").replace(
        "20261101<DTEND>20261201", "20261201<DTEND>20270101").replace("20261130", "20261231")
    raw = document(later, block("2", ORIGINAL, DELETE, balance="0"), FIRST)
    data = analyze(raw)
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(data)
    a, b = data.preview_transactions
    assert a.statement_account["account_id"] == b.statement_account["account_id"]
    assert a.statement_account["block_id"] != b.statement_account["block_id"]
    path = storage.get_convert_report_path(data.analysis_id, "ofx")
    exported = path.read_text(encoding="cp1252")
    assert fields(exported, "DTSTART") == ["20261201", "20261101", "20261101"]
    assert fields(exported, "ACCTID") == ["12345", "2", "12345"]
    assert fields(exported, "BALAMT")[::2] == ["80.20", "0.00", "90.10"]
    assert len(analyze(exported.encode()).document_parts) == 3
    patch = {"action": "insert", "insert_position": 0, "date": "2026-11-02", "description": "AJUSTE", "credit": 10}
    with pytest.raises(InvalidFileContentError):
        storage.apply_convert_edits(data.analysis_id, [patch])
    saved = storage.apply_convert_edits(data.analysis_id, [{**patch, "anchor_transaction_id": b.transaction_id}])
    assert "ofx_source" not in saved["preview_transactions"][0]["statement_account"]
    assert saved["preview_transactions"][0]["statement_account"]["ofx_review"]["net_change"] == 10
    assert "ofx_review" not in saved["preview_transactions"][1]["statement_account"]
    assert fields(path.read_text(encoding="cp1252"), "DTSTART") == fields(exported, "DTSTART")
    assert matrix(path.read_text(encoding="cp1252")) == [
        (["12345"], [-990], ["80.20", "0.00"]), (["2"], [], ["0.00", "0.00"]), (["12345"], [1000, -990], ["90.10", "0.00"])]


def test_edit_cannot_leave_a_stale_transfer_or_change_another_pair(tmp_path):
    pair = [entry("A", "-20", memo="PIX"), entry("B", "20", memo="PIX")]
    data = analyze(document(statement(*pair, account="1"), statement(*pair, account="2")))
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(data)
    for value, expected in [(15, "unmatched"), (20, "matched_transfer")]:
        result = storage.apply_convert_edits(data.analysis_id, [{
            "row_id": data.preview_transactions[0].transaction_id, "description": "PIX", "date": "2026-11-01", "debit": value,
        }])
        assert [r["reconciliation_status"] for r in result["preview_transactions"]] == [expected] * 2 + ["matched_transfer"] * 2


@pytest.mark.real_http
def test_http_refuses_unbound_and_mixed_without_a_partial_analysis(tmp_path):
    with public_client(tmp_path) as client:
        for raw, detail in [(document(FIRST, SECOND.replace("<ACCTID>67890", "")), "origem"),
                            (document(FIRST, SECOND.replace("BRL", "EUR")), "por moeda")]:
            response = client.post("/convert", data=OWNER, files={"file": ("test.ofx", raw, "application/x-ofx")})
            assert response.status_code == 400 and detail in response.json()["detail"]
        assert not list((tmp_path / "analyses").glob("*/analysis.json"))


def test_mixed_bank_and_card_do_not_share_an_identity(tmp_path):
    card = ("<CCSTMTRS><CURDEF>BRL<CCACCTFROM><ACCTID>12345</CCACCTFROM>"
            f"<BANKTRANLIST>{ORIGINAL}</BANKTRANLIST></CCSTMTRS>")
    raw = document(FIRST, card).replace(b"<OFX>", b"<OFX><FI><ORG>TEST<FID>033</FI>")
    for _ in range(2):
        data = analyze(raw)
        assert data.potential_duplicates == 0 and data.bank_code is None
        assert [r.statement_account["ofx_kind"] for r in data.preview_transactions] == ["BANKACCTFROM", "CCACCTFROM"]
        storage = TempAnalysisStorage(tmp_path)
        storage.save_analysis(data)
        raw = storage.get_convert_report_path(data.analysis_id, "ofx").read_bytes()
        assert raw.count(b"<FID>033") == 1 and raw.count(b"<ACCTID>12345") == 2


def test_scope_robust_to_missing_branch_and_escaped_ids(tmp_path):
    raw = document(block("X&amp;Y", entry("a", memo="A &amp; B")).replace("<BRANCHID>01", ""),
                   block("XY", entry("a", memo="A &amp; B")))
    for _ in range(2):
        data = analyze(raw)
        scope = data.preview_transactions[0].statement_account
        assert scope["bank_branch"] is None and scope["account_number"] == "X&Y"
        assert data.potential_duplicates == 0
        storage = TempAnalysisStorage(tmp_path)
        storage.save_analysis(data)
        raw = storage.get_convert_report_path(data.analysis_id, "ofx").read_bytes()
        assert fields(raw.decode(), "BRANCHID") == ["01"]
        assert fields(raw.decode(), "ACCTID") == ["X&amp;Y", "XY"]


def test_reimport_own_multi_account_output_preserves_signed_values_and_native_ids(tmp_path):
    first = block("000123", ORIGINAL.replace("DEBIT", "CREDIT"), ORIGINAL, entry(None))
    data = analyze(document(first, SECOND))
    assert [cents(row.amount) for row in data.preview_transactions] == [-990] * 4
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(data)
    raw = storage.get_convert_report_path(data.analysis_id, "ofx").read_bytes()
    assert fields(raw.decode(), "ACCTID") == ["000123", "67890"]
    ids = fields(raw.decode(), "FITID")
    assert len(set(ids)) == 4
    reimport = analyze(raw)
    assert [row.statement_account["ofx_source"]["fitid"] for row in reimport.preview_transactions] == ids
    assert [row.statement_account["account_number"] for row in reimport.preview_transactions] == ["000123"] * 3 + ["67890"]


@pytest.mark.parametrize("currency", ["USD", "EUR"])
def test_no_foreign_values_in_brl_only_sheet_flow(currency):
    raw = document(block("123", ORIGINAL, currency=currency))
    with pytest.raises(InvalidFileContentError, match="reais"):
        parse_bank_statement_rows("foreign.ofx", raw)
    assert analyze(raw).preview_transactions[0].statement_account["currency"] == currency


def test_single_response_writer_may_not_flatten_native_accounts():
    with pytest.raises(InvalidFileContentError, match="separados"):
        build_ofx_statement(parse_ofx_transactions(SAMPLE))
    raw = document(block("A-1", entry("X", date="20261101135705[-5:EST]"), currency="EUR"))
    statement_text = build_ofx_statement(parse_ofx_transactions(raw))
    assert fields(statement_text, "CURDEF") == ["EUR"]
    assert fields(statement_text, "DTPOSTED") == ["20261101135705[-5:EST]"]
    assert fields(statement_text, "ACCTID") == ["A-1"]
    assert "<LEDGERBAL>" not in statement_text


def test_reimport_converter_generated_consolidated_statement(tmp_path, monkeypatch):
    from tests.fixtures.positioned_cash_statements import positioned_pdf
    from tests.test_statement_account_blocks import consolidated_pages

    monkeypatch.setenv("PDF_MULTI_ACCOUNT_ENABLED", "true")
    data = build_default_conversion_pipeline().run(filename="synthetic.pdf", raw_bytes=positioned_pdf(consolidated_pages()),
                                                    analysis_id="an_consolidated").analysis_data
    storage = TempAnalysisStorage(tmp_path)
    for _ in range(3):
        storage.save_analysis(data)
        raw = storage.get_convert_report_path(data.analysis_id, "ofx").read_bytes()
        assert matrix(raw.decode()) == [(["123456"], [5000, -2000], ["130.00"]), (["987654"], [5000, -2000], ["230.00"])]
        assert fields(raw.decode(), "BRANCHID") == ["0017", "0039"]
        assert fields(raw.decode(), "DTASOF") == ["20260930000000[-3:BRT]"] * 2
        data = analyze(raw)
        assert data.potential_duplicates == 0


@pytest.mark.parametrize("multiple", [False, True], ids=["single", "multiple"])
@fixed_ofx_clock
def test_native_review_keeps_dated_observations_independent_from_net(tmp_path, multiple):
    first = block("12345", ORIGINAL, entry("C", "10.00"), balance="0")
    data = analyze(document(first, SECOND) if multiple else document(first))
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(data)
    path = storage.get_convert_report_path(data.analysis_id, "ofx")
    initial = path.read_text(encoding="cp1252")
    debit, credit = data.preview_transactions[:2]

    def save(amount=9.9, incoming=10, date="2026-11-01", memo="TARIFA", missing=()):
        edits = [{"row_id": debit.transaction_id, "date": date, "description": memo, "debit": amount},
                 {"row_id": credit.transaction_id, "date": credit.date, "description": credit.description, "credit": incoming}]
        result = storage.apply_convert_edits(data.analysis_id, edits)
        exported = path.read_text(encoding="cp1252")
        first_block = exported.split("<STMTRS>")[1]
        assert fields(first_block, "BALAMT") == ["0.00", "0.00"]
        assert fields(first_block, "DTASOF") == ["20261130235959[-3:BRT]", "20261129"]
        for tag in ("DTSTART", "DTEND"):
            assert fields(first_block, tag) == ([] if tag in missing else fields(initial.split("<STMTRS>")[1], tag))
        if multiple:
            assert exported.split("<STMTRS>")[2] == initial.split("<STMTRS>")[2]
        scope = result["preview_transactions"][0]["statement_account"]
        assert scope["opening_balance"] is None and scope["controls_validated"] is False
        assert scope["closing_balance"] == 0 and scope["period_end"] == "2026-12-01"
        stored = json.loads((tmp_path / data.analysis_id / "analysis.json").read_text(encoding="utf-8"))
        assert stored["structured_result"]["export"]["recommended_review"] == bool(scope.get("ofx_review"))
        assert stored["document_parts"][0]["statement_account"].get("ofx_review") == scope.get("ofx_review")
        return scope.get("ofx_review")

    assert save(memo="TARIFA REVISTA") is None
    change = save(12)
    assert (change["original_net"], change["reviewed_net"], change["net_change"]) == (0.1, -2, -2.1)
    assert save(12, memo="NOVO HISTÓRICO") == change
    assert save(12, 12.10)["net_change"] == 0
    assert save(date="2026-11-30")["net_change"] == 0
    assert save(date="2026-12-01", missing=("DTEND",))["outside_end"]
    assert save(date="2026-10-31", missing=("DTSTART",))["outside_start"]
    assert save() is None
    assert path.read_text(encoding="cp1252") == initial


def test_native_review_never_promotes_missing_or_rejected_controls(tmp_path):
    rejected = FIRST.replace("<DTASOF>20261129", "")
    with pytest.raises(InvalidFileContentError):
        analyze(document(rejected))
    raw = document(re.sub(r"<LEDGERBAL>.*?</LEDGERBAL>", "", FIRST))
    data = analyze(raw)
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(data)
    row = data.preview_transactions[0]
    storage.apply_convert_edits(data.analysis_id, [{"row_id": row.transaction_id, "date": row.date,
                                                     "description": row.description, "debit": 12}])
    text = storage.get_convert_report_path(data.analysis_id, "ofx").read_text(encoding="cp1252")
    assert "<LEDGERBAL>" not in text
    assert fields(text, "BALAMT") == ["0.00"] and fields(text, "DTASOF") == ["20261129"]


@pytest.mark.parametrize(("end", "retained"), [
    ("20261201000000[-5:EST]", True),
    ("20261201000000[-3:BRT]", False),
    ("20261201030000.001[0:GMT]", True),
])
def test_edited_date_compares_instants_at_exclusive_end(tmp_path, end, retained):
    data = analyze(document(FIRST.replace("DTEND>20261201", "DTEND>" + end)))
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(data)
    row = data.preview_transactions[0]
    storage.apply_convert_edits(data.analysis_id, [{"row_id": row.transaction_id, "date": "2026-12-01",
                                                     "description": row.description, "debit": 9.90}])
    text = storage.get_convert_report_path(data.analysis_id, "ofx").read_text(encoding="cp1252")
    assert fields(text, "DTPOSTED") == ["20261201000000[-3:BRT]"]
    assert fields(text, "DTEND") == ([end] if retained else [])
    assert fields(text, "DTSTART") == ["20261101"]
    assert fields(text, "DTASOF") == ["20261130235959[-3:BRT]", "20261129"]
