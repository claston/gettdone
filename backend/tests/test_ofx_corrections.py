"""REL-02.6.3 — synthetic observations in signed cents, independent of OFX export."""
import re
from decimal import Decimal

import pytest

from app.application.errors import InvalidFileContentError
from app.application.normalization.transaction_normalizer import normalize_transactions
from app.application.parsers.ofx import parse_ofx_transactions
from tests.ocr_conversion_http_helpers import public_client


def entry(fid, amount="-9.90", target=None, action=None, memo="TARIFA", date="20261101"):
    fields = {"TRNTYPE": "DEBIT" if amount.startswith("-") else "CREDIT", "DTPOSTED": date,
              "TRNAMT": amount, "FITID": fid, "CORRECTFITID": target, "CORRECTACTION": action, "MEMO": memo}
    return "<STMTTRN>" + "".join(f"<{k}>{v}" for k, v in fields.items() if v is not None) + "</STMTTRN>"


def statement(*entries, bank="033", account="000123", branch="01"):
    return (f"<STMTRS><BANKACCTFROM><BANKID>{bank}<BRANCHID>{branch}<ACCTID>{account}"
            "<ACCTTYPE>CHECKING</BANKACCTFROM><BANKTRANLIST>\n"
            + "\n".join(entries) + "\n</BANKTRANLIST></STMTRS>")


def document(*statements):
    return ("<OFX><BANKMSGSRSV1>" + "".join(f"<STMTTRNRS>{s}</STMTTRNRS>" for s in statements)
            + "</BANKMSGSRSV1></OFX>").encode()


ORIGINAL = entry("A")
REPLACE = entry("B", "-10.00", "A", "REPLACE", "TARIFA REVISTA", "20261102")
DELETE = entry("C", "-9.90", "A", "DELETE")
OWNER = {"anonymous_fingerprint": "synthetic-ofx-corrections"}


def cents(value):
    return Decimal(str(value)) * 100


@pytest.mark.real_http
@pytest.mark.parametrize(("instruction", "expected"), [(REPLACE, [-1000]), (DELETE, [])], ids=["replace", "delete"])
def test_original_fee_and_correction_http(tmp_path, instruction, expected):
    raw = document(statement(ORIGINAL, instruction))
    with public_client(tmp_path) as client:
        response = client.post("/convert", data=OWNER, files={"file": ("fee.ofx", raw, "application/x-ofx")})
        assert response.status_code == 200, response.text
        analysis = response.json()["analysis"]
        report = client.get(f"/convert-report/{analysis['analysis_id']}", params={**OWNER, "format": "ofx"})
        assert report.status_code == 200, report.text
        exported = [cents(v) for v in re.findall(r"<TRNAMT>([^<\r\n]+)", report.text)]
        assert (cents(analysis["net_total"]), exported) == (sum(expected), expected)
        assert analysis["transactions_total"] == len(expected)
        assert "CORRECT" not in report.text
        if not expected:
            # Unmarked, empty OFX files still have no evidence of activity.
            with pytest.raises(InvalidFileContentError, match="STMTTRN"):
                parse_ofx_transactions(report.content)


@pytest.mark.parametrize("bad", [
    entry("B", target="missing", action="DELETE"),
    entry("B", target="A"), entry("B", action="REPLACE"), entry("B", target="A", action="VOID"),
    entry("B", target="", action="DELETE"), entry("", target="A", action="REPLACE"),
    entry("A", target="A", action="DELETE"), REPLACE + DELETE,
    REPLACE + entry("B", "-20.00", "A", "REPLACE"), ORIGINAL + DELETE,
    entry("B", target="C", action="REPLACE") + entry("C", target="B", action="REPLACE"),
    DELETE + entry("D", target="C", action="REPLACE"),
    DELETE.replace("<CORRECTACTION>", "<CORRECTACTION>REPLACE<CORRECTACTION>"),
    DELETE.replace("<CORRECTFITID>A", "<CORRECTFITID/>"),
    DELETE.replace("</STMTTRN>", ""),
    REPLACE.replace("<TRNAMT>-10.00", "<TRNAMT>bad"),
], ids=["missing", "no-action", "no-target", "unknown", "blank-target", "blank-id", "self", "fork",
        "conflict", "ambiguous", "cycle", "after-delete", "two-actions", "empty-tag", "truncated", "bad-amount"])
def test_unresolved_never_returns_partial_rows(bad):
    with pytest.raises(InvalidFileContentError, match="correção"):
        parse_ofx_transactions(document(statement(entry("Z", "50"), ORIGINAL, bad)))


@pytest.mark.parametrize("scope", [{"account": "123"}, {"bank": "33"}, {"branch": "02"}])
def test_scope_prevents_cross_account_match_even_across_statements(scope):
    with pytest.raises(InvalidFileContentError):
        parse_ofx_transactions(document(statement(ORIGINAL), statement(DELETE, **scope)))
    rows = parse_ofx_transactions(document(statement(ORIGINAL), statement(entry("A", "13"), DELETE, **scope)))
    assert [cents(r.amount) for r in rows] == [-990]


def test_chain_out_of_order_replay_and_independent_fees():
    final = entry("D", "2.25", "B", "REPLACE", "CREDITO", "20261103").replace("<MEMO>", "<REFNUM>00042<MEMO>")
    raw = document(statement(final, entry("a"), REPLACE), statement(ORIGINAL, entry("E"), REPLACE))
    rows = parse_ofx_transactions(raw)
    assert [(cents(r.amount), r.date, r.description, r.document_number) for r in rows] == [
        (225, "2026-11-03", "CREDITO", "00042"),
        (-990, "2026-11-01", "TARIFA", None),
        (-990, "2026-11-01", "TARIFA", None),
    ]
    remove = entry("F", "999.00", "D", "DELETE", memo=None)
    assert parse_ofx_transactions(document(statement(remove, REPLACE, ORIGINAL, remove, final))) == []


def test_xml_and_sgml_preserve_opaque_ids():
    sgml = document(statement(entry("00X"), entry("00x"), entry("d", target="00X", action="DELETE")))
    xml = re.sub(rb"<(\w+)>([^<\s][^<]*)", rb"<\1>\2</\1>", sgml)
    for raw in (sgml, xml):
        assert [cents(r.amount) for r in parse_ofx_transactions(raw)] == [-990]
        with pytest.raises(InvalidFileContentError):
            parse_ofx_transactions(raw.replace(b"<CORRECTFITID>00X", b"<CORRECTFITID>X"))


def test_xml_references_cannot_disguise_duplicate_ids():
    correction = entry("C", target="A&amp;B", action="DELETE")
    assert parse_ofx_transactions(document(statement(entry("A&#38;B"), correction))) == []
    with pytest.raises(InvalidFileContentError):
        parse_ofx_transactions(document(statement(entry("A&#38;B"), entry("A&amp;B"), correction)))


def test_conventional_ofx_keeps_even_missing_and_repeated_identifiers():
    rows = parse_ofx_transactions(document(statement(ORIGINAL, ORIGINAL, entry(None))))
    assert [cents(r.amount) for r in rows] == [-990] * 3


def test_replacement_amount_sign_takes_precedence_over_transaction_type():
    raw = document(statement(ORIGINAL, REPLACE.replace("DEBIT", "CREDIT")))
    assert [cents(r.amount) for r in normalize_transactions(parse_ofx_transactions(raw))] == [-1000]


def test_card_corrections_require_institution_and_never_reach_a_bank_account():
    card = "<CCSTMTRS><CCACCTFROM><ACCTID>000123</CCACCTFROM><BANKTRANLIST>{}</BANKTRANLIST></CCSTMTRS>"
    fi = "<FI><ORG>TEST<FID>033</FI>"
    with pytest.raises(InvalidFileContentError):
        parse_ofx_transactions(document(card.format(ORIGINAL + DELETE)))
    with pytest.raises(InvalidFileContentError):
        parse_ofx_transactions(document(fi, statement(ORIGINAL), card.format(DELETE)))
    assert parse_ofx_transactions(document(fi, card.format(ORIGINAL + DELETE))) == []


@pytest.mark.parametrize("raw", [
    document(statement(ORIGINAL, DELETE, bank="")), document(statement(ORIGINAL, DELETE, account="")),
    document(statement(ORIGINAL)) + b"<CORRECTACTION>DELETE",
    document(statement(ORIGINAL, DELETE)).replace(b"<ACCTID>", b"<ACCTID>other<ACCTID>"),
    document(statement(ORIGINAL, DELETE)).replace(b"<FITID>A", b"<FITID>A<FITID>X"),
    document(statement(ORIGINAL, DELETE)).replace(b"<CORRECTACTION>", b"<x:CORRECTACTION>"),
    document(statement(ORIGINAL, DELETE)).replace(b"<FITID>A", b"<FITID>A<FITID >X"),
    document(statement(ORIGINAL, DELETE)).replace(b"<ACCTID>", b"<ACCTID /> <ACCTID>"),
    document(statement(ORIGINAL)) + document(statement(DELETE)),
    document(statement(ORIGINAL, DELETE)).replace(b"<CORRECTFITID>", b"</CORRECTACTION><CORRECTFITID>"),
], ids=["bank", "account", "orphan", "accounts", "ids", "namespace", "extra-id", "extra-account", "two-files", "orphan-close"])
def test_ambiguous_scope_or_malformed_tags_fail_closed(raw):
    with pytest.raises(InvalidFileContentError, match="correção"):
        parse_ofx_transactions(raw)
