"""REL-02.6.5.1. V2 oracles transcribed independently and hashed with Node crypto."""
import re
from dataclasses import replace
from decimal import Decimal

import pytest

from app.application.errors import InvalidFileContentError
from app.application.models import NormalizedTransaction
from app.application.normalization.text import normalize_description_text
from app.application.ofx_identity import build_stable_fit_id
from app.application.ofx_writer import build_ofx_statement
from app.application.parsers.ofx import parse_ofx_transactions

FEE = NormalizedTransaction("2026-11-06", " Tarífa--bancária ", -9.90, "outflow")
ACCOUNT = dict(bank_id="033", bank_branch="01", account_number="000123", currency="BRL")
NOVEMBER_V2 = [
    "7a805644c1a5d44cf61dbae21e538d5d", "647894ea441b1d6c10601f70c433b22d",
    "778ee6ed4dd22e89a23e9ac572d73633", "f75fe1bc5e5bad3beb9c9b72026a780a",
    "e59651bab06c6541a0f3a384c3cced54", "23084fcb5994ada7949f7b900d780306",
]


def ids(text):
    return re.findall(r"<FITID>([^<\r\n]+)", text)


NOVEMBER_BRL_V2 = [
    "b1a411409f30a3ea9ef80062813a45c7", "4ab6fbeff9cc239b303221fdf4f9dd69",
    "48739409c21940cce61b808839c58aad", "3e06bd9567e1431fe381703fa60968f4",
    "6ea80c48f245d07822e37fc149fb4d0e", "067a9bdc52475b8d862a9fed311dab0d",
]


def test_both_november_scopes_preserve_the_v2_vectors():
    from tests.test_passive_conversion import MOVEMENTS, SOURCE_DESCRIPTIONS

    rows = [NormalizedTransaction("2026-11-" + day, memo, value / 100, "inflow" if value >= 0 else "outflow")
            for (day, value), memo in zip(MOVEMENTS, SOURCE_DESCRIPTIONS, strict=True)]
    account = dict(bank_id="000", bank_branch="0001", account_number="000012345")
    assert ids(build_ofx_statement(rows, **account)) == NOVEMBER_V2
    assert ids(build_ofx_statement(rows, **account, currency="BRL")) == NOVEMBER_BRL_V2


def test_v2_account_vectors_and_occurrences():
    def export(**changes):
        return ids(build_ofx_statement([FEE], **{**ACCOUNT, **changes}))[0]

    assert export() == "7e3f0e19cd8b35d423e295a60a54a83d"
    assert export(currency="USD") == "0821a1dda5b622bed7a9c8493af3852c"
    assert export(account_number="00123") == "5cd921680cc92b6bdebd05f266830240"
    assert len({export(), export(bank_id="33"), export(bank_branch="1"), export(currency=None),
                export(account_type="credit_card")}) == 5


@pytest.mark.parametrize("field,value", [
    ("bank_id", "033"), ("bank_branch", "01"), ("account_number", "000123"), ("currency", "BRL"),
])
def test_newly_extracted_scope_changes_every_id_even_for_the_same_postings(field, value):
    rows = [FEE, replace(FEE, amount=30, type="inflow", description="PIX")]
    before = ids(build_ofx_statement(rows))
    after = ids(build_ofx_statement(rows, **{field: value}))
    assert len(before) == len(after) == 2 and set(before).isdisjoint(after)


def test_improved_history_changes_only_the_affected_class():
    other = replace(FEE, description="PIX")
    before = ids(build_ofx_statement([FEE, other]))
    assert ids(build_ofx_statement([replace(FEE, description="TARIFA BANCARIA"), other])) == before
    after = ids(build_ofx_statement([replace(FEE, description="TARIFA BANCARIA 001"), other]))
    assert after[0] != before[0] and after[1] == before[1]


def test_secret_changes_and_absence_are_neutral(monkeypatch):
    for token, legacy in [(None, None), ("test-a", None), ("test-b", "first"), ("test-b", "second")]:
        for key, value in (("ACCESS_CONTROL_TOKEN_SECRET", token), ("OFX_FITID_SECRET", legacy)):
            if value is None:
                monkeypatch.delenv(key, raising=False)
            else:
                monkeypatch.setenv(key, value)
        assert ids(build_ofx_statement([FEE], **ACCOUNT)) == ["7e3f0e19cd8b35d423e295a60a54a83d"]


def test_neutral_representation_and_financial_changes():
    same = replace(FEE, description="TARIFA BANCARIA", amount=Decimal("-9.900"), document_number="001")
    assert build_stable_fit_id(FEE) == build_stable_fit_id(same)
    assert len({build_stable_fit_id(row) for row in (
        FEE, replace(FEE, amount=-9.91), replace(FEE, amount=9.9), replace(FEE, date="2026-11-07"),
        replace(FEE, description="TARIFA BANCARIA EXTRA"),
    )}) == 5
    zero = replace(FEE, description="Á&B | 01", amount=Decimal("-0.00"))
    assert build_stable_fit_id(zero) == build_stable_fit_id(replace(zero, amount=0)) == "febdb5a3189117191db3f2c0d8a6e09e"


def test_exact_decimal_and_published_precision_are_distinct_boundaries():
    assert build_stable_fit_id(replace(FEE, amount=Decimal("-1.001"))) != build_stable_fit_id(
        replace(FEE, amount=Decimal("-1.002")))
    with pytest.raises(InvalidFileContentError, match="centavos"):
        build_ofx_statement([replace(FEE, amount=-2.675)], **ACCOUNT)
    text = build_ofx_statement([replace(FEE, amount=-2.67)], **ACCOUNT)
    assert "<TRNAMT>-2.67\n" in text
    assert ids(build_ofx_statement(parse_ofx_transactions(text.encode()))) == ids(text)


def test_reordering_overlap_and_split_of_identical_fees():
    def export(*rows):
        return ids(build_ofx_statement(list(rows), **ACCOUNT))

    a, b = replace(FEE, amount=1), replace(FEE, amount=2)
    first, x, y, last = export(a, FEE, FEE, b)
    assert len({first, x, y, last}) == 4
    assert export(b, FEE, a, FEE) == [last, x, first, y]
    assert export(a, FEE, FEE) == [first, x, y]
    assert export(FEE, FEE, b) == [x, y, last]
    assert export(FEE, b) == [x, last]  # The surviving fee alone cannot be mapped to y.
    assert export(FEE, FEE, FEE)[:2] == [x, y]


@pytest.mark.parametrize(("tag", "length"), [("CHECKNUM", 12), ("CHECKNUM", 13), ("REFNUM", 32), ("REFNUM", 33)])
def test_document_round_trip_keeps_history_and_both_fees(tag, length):
    document = "0&<" + "1" * (length - 3)
    fee = replace(FEE, description="TARIFA | Documento: ORIGINAL")
    rows = [replace(fee, document_number=document, document_reference_type=tag), fee]
    if length > {"CHECKNUM": 12, "REFNUM": 32}[tag]:
        with pytest.raises(InvalidFileContentError, match="limite"):
            build_ofx_statement(rows, **ACCOUNT)
        # A generic document of exactly the same length is still recoverable.
        rows[0] = replace(rows[0], document_reference_type=None)
    text = build_ofx_statement(rows, **ACCOUNT)
    initial = ids(text)
    for _ in range(3):
        parsed = parse_ofx_transactions(text.encode())
        assert [r.description for r in parsed] == [fee.description] * 2
        assert [r.document_number for r in parsed] == [document, None]
        assert [r.statement_account["ofx_source"]["fitid"] for r in parsed] == initial
        text = build_ofx_statement(parsed)
        assert ids(text) == initial


def test_bank_memo_that_looks_like_a_document_is_not_split():
    bank = build_ofx_statement([replace(FEE, description="TARIFA", document_number="0" * 13)], **ACCOUNT)
    for fid in ["bank", "a" * 32]:
        parsed = parse_ofx_transactions(bank.replace(ids(bank)[0], fid).encode())
        assert parsed[0].description == "TARIFA | Documento: " + "0" * 13
        assert parsed[0].document_number is None


def test_native_scope_and_bank_provenance_across_blocks(tmp_path):
    from tests.test_ofx_corrections import document, entry, statement
    from tests.test_statement_review_parity import convert

    def block(fid, **changes):
        return statement(entry(fid, memo="TARIFA BANCARIA", date="20261106"), **changes)

    x, y = block("X"), block("Y")
    raw = document(x, block("X", account="00123"), y)
    data, path = convert(tmp_path, raw, "ofx")
    assert [r.statement_account["ofx_source"]["fitid"] for r in data.preview_transactions] == ["X", "X", "Y"]
    a, b, c = ids(path.read_text(encoding="cp1252"))
    assert len({a, b, c}) == 3
    # Two indistinguishable rows swap ownership, even though the sequence is unchanged.
    reversed_data, path = convert(tmp_path / "swap", document(y, x), "ofx")
    assert [r.statement_account["ofx_source"]["fitid"] for r in reversed_data.preview_transactions] == ["Y", "X"]
    assert ids(path.read_text(encoding="cp1252")) == [a, c]
    _, path = convert(tmp_path / "partial", document(y), "ofx")
    assert ids(path.read_text(encoding="cp1252")) == [a]
    variations = [x.replace("CHECKING", "SAVINGS"), x.replace("CHECKING", "CHECKING<ACCTKEY>01"),
                  x.replace("<BRANCHID>01", ""), x.replace("<ACCTTYPE>CHECKING", "")]
    _, path = convert(tmp_path / "scopes", document(x, *variations), "ofx")
    assert len(set(ids(path.read_text(encoding="cp1252")))) == 5


@pytest.mark.real_http
@pytest.mark.parametrize("pro", [False, True], ids=["free-sync", "pro-worker"])
def test_pdf_review_across_process_settings(tmp_path, monkeypatch, pro):
    from tests.test_passive_conversion import FIXTURES
    from tests.test_review_balances import review

    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    monkeypatch.setenv("OFX_FITID_SECRET", "synthetic-worker")
    raw = (FIXTURES / "Extrato-A.pdf").read_bytes()
    with review(tmp_path, raw, pro) as (initial, save, export, reopen):
        assert export("ofx")["FITID"] == NOVEMBER_BRL_V2
        monkeypatch.setenv("OFX_FITID_SECRET", "synthetic-api")
        row = initial["preview_transactions"][2]
        edit = {"row_id": row["transaction_id"], "date": row["date"], "description": "Tarifa bancária", "debit": 9.90}
        save([{**edit, "document_number": "0001234567890"}])
        assert reopen()["preview_transactions"][2]["document_number"] == "0001234567890"
        assert export("ofx")["FITID"] == NOVEMBER_BRL_V2
        save([{"row_id": row["transaction_id"], "action": "delete"}])
        assert export("ofx")["FITID"] == NOVEMBER_BRL_V2[:3] + NOVEMBER_BRL_V2[4:]
        save([{**edit, "action": "restore", "description": row["description"]}])
        assert export("ofx")["FITID"] == NOVEMBER_BRL_V2


def test_pdf_and_native_bank_snapshot_across_three_reimports(tmp_path, monkeypatch):
    from app.application.storage_service import TempAnalysisStorage
    from tests.test_passive_conversion import DESCRIPTIONS, FIXTURES, MOVEMENTS, SOURCE_DESCRIPTIONS, cents
    from tests.test_statement_review_parity import convert

    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    raw = (FIXTURES / "Extrato-B.pdf").read_bytes()
    data, path = convert(tmp_path, raw)
    assert ids(path.read_text(encoding="cp1252")) == NOVEMBER_BRL_V2
    row = data.preview_transactions[2]
    TempAnalysisStorage(tmp_path).apply_convert_edits(data.analysis_id, [
        {"row_id": row.transaction_id, "date": row.date, "description": row.description, "debit": 9.90,
         "document_number": "0001234567890"},
    ])
    for cycle in range(3):
        data, path = convert(tmp_path / str(cycle), path.read_bytes(), "ofx")
        rows = data.preview_transactions
        assert [(r.date, cents(r.amount)) for r in rows] == [("2026-11-" + d, v) for d, v in MOVEMENTS]
        assert tuple(r.description for r in rows) == SOURCE_DESCRIPTIONS
        assert tuple(normalize_description_text(r.description) for r in rows) == DESCRIPTIONS
        assert rows[2].document_number == "0001234567890" and rows[3].document_number is None
        assert [r.statement_account["ofx_source"]["fitid"] for r in rows] == NOVEMBER_BRL_V2
        assert ids(path.read_text(encoding="cp1252")) == NOVEMBER_BRL_V2
