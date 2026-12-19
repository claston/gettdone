"""REL-03.5.1. Independent expectations for source facts, never download policy."""
import json
import re
from copy import deepcopy
from dataclasses import asdict, replace
from datetime import datetime, timezone

import pytest

from app.application.ofx_evidence import diagnose_ofx
from app.application.review_commands import ReviewCommandService
from app.application.statement_account_export import statement_currency
from app.application.storage_service import TempAnalysisStorage
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
from tests.test_grouped_balance_controls import ORIGINAL, analyze, variant
from tests.test_image_statement_print_wrapper import bradesco_monthly_extraction, configure_gateway, printed_image_pdf
from tests.test_multi_period_statements import bb_month
from tests.test_ofx_accounts import FIRST, SAMPLE, block, document, entry
from tests.test_ofx_accounts import analyze as native
from tests.test_passive_conversion import FIXTURES
from tests.test_wise_statements import wise_lines


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def pdf(*pages):
    return asdict(analyze(generate_native_text_pdf(tuple(tuple(page) for page in pages))))


def one(content):
    result, = diagnose_ofx(content)
    return result


@pytest.mark.parametrize("name", ["Extrato-A.pdf", "Extrato-B.pdf"])
def test_header(name):
    data = asdict(analyze((FIXTURES / name).read_bytes()))
    d = one(data)
    assert d.missing == {"bank_code"}
    assert d.fields["currency"].value == "BRL"
    assert d.fields["currency"].origin == "document"
    assert d.fields["account_type"].value == "CHECKING"
    assert d.fields["bank_branch"].value == "0001"
    assert d.fields["account_number"].value == "00001234-5"
    assert d.fields["period_start"].value == "2026-11-01"
    assert d.fields["period_end"].value == "2026-11-30"
    assert d.fields["start_zone"].origin == "unknown"
    assert d.defaults["bank_code"].origin == "default"
    assert d.defaults["bank_code"].value == "000"
    assert "Empresa Fictícia" not in json.dumps(data["ofx_evidence"], ensure_ascii=False)


@pytest.mark.parametrize("currency", ["BRL", "USD"])
@pytest.mark.parametrize("empty", [False, True])
def test_currency_wise(currency, empty):
    d = one(pdf(wise_lines(currency, empty=empty)))
    assert d.fields["currency"].value == currency
    assert d.fields["account_number"].value == "12345678"
    assert d.fields["period_end"].value == "2026-04-30"
    assert d.fields["start_zone"].value == d.fields["end_zone"].value == "GMT-03:00"
    assert d.fields["ledger_asof"].value == "2026-04-30"
    assert d.ledger_eligible and bool(d.row_ids) != empty
    assert d.missing == {"bank_code", "account_type"}


def test_currency_no_promotion():
    data = asdict(native(document(FIRST.replace("<CURDEF>BRL", ""))))
    assert statement_currency(data) == "BRL"
    d = one(data)
    assert d.fields["currency"].origin == "unknown"
    assert d.defaults["currency"].origin == "default" and d.missing == {"currency"}
    for code in ("EUR", "CHF", "CAD", "ZZZ", "XXX"):
        d = one(asdict(native(document(block("001", entry("T"), currency=code)))))
        assert d.fields["currency"].value == code
        assert ("unknown_currency" in d.blocked) == (code in {"ZZZ", "XXX"})


def test_currency_conflict_and_symbol():
    d = one(asdict(analyze(variant(replace={"BRL": "BRL\nMoeda USD"}))))
    assert "currency_conflict" in d.blocked
    d = one(asdict(analyze(variant(replace={"BRL": "$"}))))
    assert "currency" in d.missing


@pytest.mark.parametrize("rate", ["", "<CURRATE>0", "<CURRATE>5.50"])
def test_fx(rate):
    purchase = entry("A", "-55.00").replace("</STMTTRN>", f"<ORIGCURRENCY>{rate}<CURSYM>USD</ORIGCURRENCY></STMTTRN>")
    data = asdict(native(document(block("007", purchase))))
    d = one(data)
    assert ("incomplete_original_currency" in d.warnings) == (rate != "<CURRATE>5.50")
    assert not d.blocked and d.fields["currency"].value == "BRL"
    purchase, = d.postings.values()
    assert purchase["original_currency"].value == "USD"
    assert purchase["currate"].value == (rate.removeprefix("<CURRATE>") or None)
    assert data["net_total"] == -55 and data["report_transactions"][0]["statement_account"]["ofx_source"]["original_currency"] == "USD"


def test_native_optional_and_empty_block():
    empty = block("000000", balance="0").replace("<BRANCHID>01", "")
    a, b = diagnose_ofx(asdict(native(document(empty, FIRST))))
    assert a.status == b.status == "ready"
    assert a.fields["account_number"].value == "000000" and not a.row_ids
    assert a.fields["closing_balance"].value == 0 and len(b.row_ids) == 1
    assert a.fields["bank_branch"].origin == "unknown"


def test_period_instants_review_and_restore():
    timestamp = "20261101235959.001[-5:EST]"
    data = asdict(native(document(block("01", entry("T", date=timestamp)).replace("20261201", "20261102050000[0:GMT]"))))
    d = one(data)
    assert d.fields["period_end"].value == "20261102050000[0:GMT]"
    assert d.postings[d.row_ids[0]]["dtposted"].value == timestamp
    assert d.fields["end_zone"].value == "0:GMT" and d.fields["start_zone"].origin == "unknown"
    assert "posting_outside_period" not in d.warnings
    row = data["report_transactions"][0]
    edit = dict(row_id=row["transaction_id"], date="2026-11-03", debit=9.90, description="TARIFA")
    ReviewCommandService().apply(data, [edit])
    assert "period" in one(data).incomplete
    ReviewCommandService().apply(data, [dict(edit, date="2026-11-01")])
    assert one(data) == d
    assert data["report_transactions"][0]["statement_account"]["ofx_source"]["dtposted"] == timestamp


@pytest.mark.parametrize("end", ["", "<DTEND>20261101", "<DTEND>20261102"])
def test_period_partial_degenerate_or_apparent_conflict(end):
    raw = block("01", entry("A", date="20261102120000[-3:BRT]")).replace("<DTEND>20261201", end)
    d = one(asdict(native(document(raw))))
    assert ("period" in d.incomplete) == (end != "<DTEND>20261102")
    assert d.fields["period_start"].value == "20261101"
    if end == "<DTEND>20261102":
        assert "posting_outside_period" in d.warnings


def test_blocks_separate_local_controls_and_provenance():
    pages = bb_month(1) + bb_month(3, opening=1030)
    data = pdf(*(page.splitlines() for page in pages))
    a, b = diagnose_ofx(data)
    assert [x.fields["period_start"].value for x in (a, b)] == ["2025-01-01", "2025-03-01"]
    assert [x.fields["ledger_asof"].value for x in (a, b)] == ["2025-01-31", "2025-03-31"]
    assert [x.fields["closing_balance"].value for x in (a, b)] == [1030, 1060]
    assert all(x.ledger_eligible and "coverage_gap" in x.warnings and "currency" in x.missing for x in (a, b))
    assert [list(x.row_ids) for x in (a, b)] == [
        [r["transaction_id"] for r in data["report_transactions"] if r["source_page"] == p] for p in (1, 2)]
    assert data["closing_balance"] is None
    data["report_transactions"][0]["source_page"] = 2
    assert diagnose_ofx(data)[0].row_ids == a.row_ids
    data["report_transactions"].append(dict(data["report_transactions"][0], transaction_id="new", source_page=None))
    assert all("ambiguous_block" in x.blocked for x in diagnose_ofx(data))


def test_period_does_not_supply_balance_date():
    d = one(pdf(bb_month(1)[0].replace("31/01/2025 S A L D O", "29/01/2025 S A L D O").splitlines()))
    assert d.fields["period_end"].value == "2025-01-31"
    assert d.fields["ledger_asof"].value == "2025-01-29"
    assert d.missing == {"currency"}


def test_balance_manual_zero_never_borrows_date():
    content = asdict(analyze(variant("-335,00", "0,00")))
    d = one(content)
    assert d.ledger_eligible and d.fields["closing_balance"].value == 0
    assert d.fields["ledger_asof"].value == "2026-11-30"
    assert d.fields["calculated_closing_balance"].origin == "inferred"
    ReviewCommandService().apply(content, [], closing_balance=0)
    changed = one(content)
    assert changed.fields["closing_balance"].origin == "manual"
    assert changed.fields["ledger_asof"].origin == "unknown"
    assert changed.original["ledger_asof"] == d.fields["ledger_asof"]
    assert "ledger_date" in changed.incomplete
    assert one(asdict(analyze(variant(None)))).fields["opening_balance"].origin == "inferred"
    assert not one(asdict(analyze(variant(closing=None)))).ledger_eligible
    mismatch = one(asdict(analyze(variant(closing="1.335,01"))))
    assert mismatch.ledger_eligible and "balance_difference" in mismatch.warnings


def test_balance_available_and_earlier_observation():
    d = one(asdict(native(document(FIRST.replace("20261130", "20261030")))))
    assert d.fields["available_balance"].value == 0
    assert d.fields["available_asof"].value == "20261129"
    assert "earlier_ledger" in d.warnings and d.ledger_eligible
    only = FIRST.replace(FIRST[FIRST.index("<LEDGERBAL>"):FIRST.index("<AVAILBAL>")], "")
    d = one(asdict(native(document(only))))
    assert d.status == "incomplete" and not d.ledger_eligible and "ledger" in d.incomplete


def test_balance_rejected_ocr(monkeypatch):
    source = bradesco_monthly_extraction()
    page, = source.pages
    configure_gateway(monkeypatch, replace(source, pages=[replace(page, lines=[
        replace(line, text="0,00") if line.text == "100,00" else line for line in page.lines])]))
    d = one(asdict(analyze(printed_image_pdf())))
    assert not d.ledger_eligible and "rejected_control" in d.warnings


def test_destination():
    data = asdict(analyze(ORIGINAL))
    data["convert_bank_code"] = "033"
    d = one(data)
    assert d.fields["bank_code"].origin == "manual" and d.ledger_eligible
    data["convert_account_number"] = "0099"
    d = one(data)
    assert "destination_unconfirmed" in d.blocked and not d.ledger_eligible
    assert d.fields["period_start"].value is None and d.original["period_start"].value == "2026-11-01"
    assert d.fields["closing_balance"].value is None and d.original["closing_balance"].value == 1335
    assert d.fields["account_number"].value == "0099"


@pytest.mark.parametrize("tag,key,limit", [("BANKID", "bank_code", 9), ("BRANCHID", "bank_branch", 22),
    ("ACCTID", "account_number", 22), ("ACCTKEY", "account_key", 22), ("FID", "fid", 32), ("ORG", "org", 32)])
def test_identifier(tag, key, limit):
    for length in (limit, limit + 1):
        value = "0" * (length - 1) + "X"
        raw = FIRST.replace("</BANKACCTFROM>", "<ACCTKEY>K</BANKACCTFROM>")
        raw = document(raw).decode().replace("<OFX>", "<OFX><FI><ORG>T<FID>1</FI>")
        raw = re.sub(f"<{tag}>[^<]+", f"<{tag}>{value}", raw)
        d = one(asdict(native(raw.encode())))
        assert d.fields[key].value == value
        assert (f"unrepresentable_{key}" in d.blocked) == (length > limit)


def test_structure():
    def card(bank):
        return (f"<CCSTMTRS><CURDEF>BRL<CCACCTFROM><BANKID>{bank}<ACCTID>0001<ACCTKEY>K</CCACCTFROM>"
                f"<BANKTRANLIST>{entry('A')}</BANKTRANLIST></CCSTMTRS>")

    data = asdict(native(document(card("033"), card("341"))))
    assert all("scope_collision" in d.blocked and "card_bank_fields" in d.warnings for d in diagnose_ofx(data))
    d = one(asdict(native(document(FIRST).replace(b"<OFX>", b"<OFX><FI><FID>033</FI>"))))
    assert d.fields["fid"].value == "033" and "fid_without_org" in d.warnings


def test_passive(tmp_path):
    clock = datetime(2026, 12, 1, tzinfo=timezone.utc)
    storage = TempAnalysisStorage(tmp_path, now_provider=lambda: clock)
    data = analyze(ORIGINAL)
    storage.save_analysis(data)
    folder = tmp_path / data.analysis_id
    before = {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}
    content = json.loads(before["analysis.json"])
    saved = deepcopy(content)
    assert one(content).fields["currency"].origin == "document"
    assert content == saved and all((folder / k).read_bytes() == v for k, v in before.items())
    assert b"<CURDEF>BRL" in before["converted.ofx"]
    data.ofx_evidence.pop("capture_revision")
    storage.save_analysis(data)
    historical = (folder / "converted.ofx").read_bytes()
    assert b"<CURDEF>" not in historical and b"<DTSTART>" not in historical
    data.ofx_evidence = None
    storage.save_analysis(data)
    assert (folder / "converted.ofx").read_bytes() == historical
    assert (folder / "converted.csv").read_bytes() == before["converted.csv"]
    legacy = json.loads((folder / "analysis.json").read_bytes())
    assert "ofx_evidence" not in legacy and one(legacy).fields["currency"].origin == "unknown"


def test_canonical_legacy_defaults():
    legacy = {"file_type": "csv", "currency": "BRL", "authority": "postgres_v1", "version": 3}
    d = one(legacy)
    assert d.fields["currency"].origin == "unknown" and d.status == "confirmation_required"
    assert d.defaults["currency"].value == "BRL"
    assert d.missing == {"bank_code", "account_number", "account_type", "currency"}
    assert len(diagnose_ofx(asdict(native(SAMPLE)))) == 2


def test_balance_outside_grouped_control_is_not_promoted():
    d = one(asdict(analyze(variant(closing="1.336,00", replace={"30/11/2026": "01/12/2026"}))))
    assert d.fields["ledger_asof"].value == "2026-12-01"
    assert not d.ledger_eligible and "rejected_control" in d.warnings


def test_passive_s3_and_reopened_review(tmp_path):
    from app.application.s3_analysis_storage import S3AnalysisStorage
    from tests.test_s3_analysis_storage import FakeS3Client

    client = FakeS3Client()
    data = analyze(ORIGINAL)
    S3AnalysisStorage(root_dir=tmp_path / "source", bucket="synthetic", s3_client=client).save_analysis(data)
    reader = S3AnalysisStorage(root_dir=tmp_path / "review", bucket="synthetic", s3_client=client)
    first = data.preview_transactions[0]
    edit = {"row_id": first.transaction_id, "date": first.date, "description": first.description, "credit": 351.50}
    saved = reader.apply_convert_edits(data.analysis_id, [edit])
    assert "ofx_evidence" not in saved
    reopened = S3AnalysisStorage(root_dir=tmp_path / "reopened", bucket="synthetic", s3_client=client)
    raw = reopened.get_convert_report_path(data.analysis_id, "ofx").read_bytes()
    assert b"<CURDEF>BRL" in raw and b"<DTEND>20261201000000[-3:BRT]" in raw and b"<BALAMT>1335.00" in raw
    content = json.loads((tmp_path / "reopened" / data.analysis_id / "analysis.json").read_bytes())
    d = one(content)
    assert "balance_difference" in d.warnings and d.ledger_eligible
    assert d.fields["currency"].value == "BRL"
    assert d.fields["closing_balance"].value == 1335


def test_canonical_evidence_is_not_a_public_field(monkeypatch):
    from types import SimpleNamespace

    from app.routers import canonical_pro

    snapshot = {"ofx_evidence": {"version": 1}, "version": 2}
    service = SimpleNamespace(resolve=lambda *_: "scope", read=lambda _: snapshot)
    monkeypatch.setattr(canonical_pro, "get_canonical_pro_service", lambda: service)
    record = SimpleNamespace(result=SimpleNamespace(analysis_id="an_test", payload={"authority": "postgres_v1"}))
    assert canonical_pro.canonical_record_payload(record, "user")["analysis"] == {"version": 2}
    assert "ofx_evidence" in snapshot


def test_header_preserves_opaque_account_and_rejects_counterparty_fields():
    raw = variant(replace={"00001234-5": "A-001x", "PIX RECEBIDO ALFA": "PIX MOEDA USD CONTA 123456"})
    d = one(asdict(analyze(raw)))
    assert d.fields["account_number"].value == "A-001x"
    assert d.fields["currency"].value == "BRL"


def test_blocks_mismatched_row_cannot_supply_control(monkeypatch):
    from tests.fixtures.positioned_cash_statements import positioned_pdf
    from tests.test_statement_account_blocks import consolidated_pages

    monkeypatch.setenv("PDF_MULTI_ACCOUNT_ENABLED", "true")
    data = asdict(analyze(positioned_pdf(consolidated_pages())))
    blocks = diagnose_ofx(data)
    assert [d.value("closing_balance") for d in blocks] == [130, 230]
    assert all(d.missing == {"currency"} and d.ledger_eligible for d in blocks)
    for row in data["report_transactions"][:2]:
        row["statement_account"]["controls_validated"] = False
    assert [x.ledger_eligible for x in diagnose_ofx(data)] == [False, True]
    data["report_transactions"][0]["statement_account"]["account_id"] = "wrong"
    assert all("ambiguous_block" in d.blocked for d in diagnose_ofx(data))


def test_currency_incompatible_pdf_blocks_and_unconfirmed_coverage():
    data = pdf(*(page.splitlines() for page in bb_month(1) + bb_month(2, opening=1030)))
    for part, currency in zip(data["ofx_evidence"]["blocks"].values(), ("EUR", "USD"), strict=True):
        part["currencies"] = [currency]
    data["pdf_processing_metrics"]["partial_statement"] = 1
    a, b = diagnose_ofx(data)
    assert [d.value("currency") for d in (a, b)] == ["EUR", "USD"]
    assert all("currency_conflict" in d.blocked and "partial_statement" in d.warnings for d in (a, b))


def test_currency_layout_is_only_an_inference_for_legacy():
    d = one({"file_type": "pdf", "layout_inference_name": "wise_extrato_usd_v1"})
    assert d.fields["currency"].origin == "inferred"
    assert d.fields["currency"].value == "USD" and "currency" in d.missing
    assert "currency" not in d.defaults


def test_destination_single_override_cannot_resolve_two_blocks():
    data = asdict(native(SAMPLE))
    data["convert_closing_balance"] = 123
    a, b = diagnose_ofx(data)
    assert [d.value("closing_balance") for d in (a, b)] == [90.10, 190.10]
    assert all("ambiguous_override" in d.blocked for d in (a, b))


def test_period_movement_dates_and_unbound_legacy_are_not_documentary():
    data = asdict(analyze(ORIGINAL))
    data.pop("ofx_evidence")
    data["document_parts"][0]["period"]["basis"] = "movement_dates"
    assert "period" in one(data).incomplete
    data["document_parts"] = []
    data["report_transactions"][0]["statement_account"] = {"block_id": "lost"}
    assert "ambiguous_block" in one(data).blocked


def test_balance_manual_on_unidentified_legacy_does_not_become_documentary():
    d = one({"file_type": "pdf", "convert_closing_balance": 0, "closing_balance": 0,
             "original_closing_reference": {"amount": "bad", "date": "invalid"}})
    assert d.original["ledger_asof"].origin == "unknown"
    assert d.fields["closing_balance"].origin == "manual"
    assert not d.ledger_eligible or "ledger_date" in d.incomplete
