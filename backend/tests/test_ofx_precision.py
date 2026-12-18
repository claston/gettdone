"""REL-03.2. Synthetic wire amounts and independent signed-cent oracles."""
import json
import re
from decimal import Decimal

import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import InvalidFileContentError
from app.application.models import NormalizedTransaction
from app.application.normalization.money import monetary_totals
from app.application.ofx_writer import build_ofx_statement
from app.application.parsers.ofx import parse_ofx_document, parse_ofx_transactions
from tests.test_ofx_accounts import block
from tests.test_ofx_corrections import DELETE, ORIGINAL, REPLACE, document, entry, statement


def encoded(*blocks, xml):
    raw = document(*blocks)
    if xml:
        return re.sub(rb"<(\w+)>([^<\r\n]+)(?=<)", rb"<\1>\2</\1>", raw)
    return raw


@pytest.mark.parametrize("xml", [False, True], ids=["sgml", "xml"])
@pytest.mark.parametrize("raw", [
    pytest.param("-2.675", id="22"), "2.675", pytest.param("90071992547409.93", id="27"),
    pytest.param("-90071992547409.93", id="cent"), pytest.param("-0.004", id="33-milli"), "0.004",
    "NaN", "-Infinity", "+Infinity", "100.10000000000000000000000000001", "1e-3",
    "70368744177664.01", "-70368744177664.01", "100000000000000.02", "10000000000000000",
])
def test_refuse_loss_before_normalization(raw, xml):
    with pytest.raises(InvalidFileContentError, match="centavos") as error:
        parse_ofx_document(encoded(statement(ORIGINAL), statement(entry("B", raw), account="999"), xml=xml))
    assert raw not in str(error.value)


@pytest.mark.parametrize("xml", [False, True], ids=["sgml", "xml"])
@pytest.mark.parametrize("extra", ["<TRNAMT>999", "<DTPOSTED>20261102", "<DTPOSTED>20261101130000"])
def test_35_conflict_is_local_to_a_posting(extra, xml):
    conflicting = ORIGINAL.replace("</STMTTRN>", extra + "</STMTTRN>")
    for postings in [(ORIGINAL, conflicting), (conflicting, REPLACE), (conflicting, DELETE)]:
        with pytest.raises(InvalidFileContentError, match="conflitantes"):
            parse_ofx_document(encoded(statement(*postings), xml=xml))


@pytest.mark.parametrize("xml", [False, True], ids=["sgml", "xml"])
@pytest.mark.parametrize("wire,expected", [
    ("100.00", 10000), ("100.10", 10010), ("100.100", 10010), ("1,23", 123), ("\u2212.01", -1),
    ("-0.01", -1), ("0.00", 0), ("70368744177663.99", 7036874417766399), ("9999999999999998.00", 999999999999999800),
    ("-70368744177663.99", -7036874417766399), ("70368744177664.00", 7036874417766400),
])
def test_conservation_round_trip_and_extra_zeroes(wire, expected, xml):
    for suffix in ("", "0000"):
        rows, sources, _ = parse_ofx_document(encoded(statement(entry("A", wire + suffix)), xml=xml))
        text = build_ofx_statement(rows)
        assert re.findall(r"<TRNAMT>([^\r\n<]+)", text) == [format(Decimal(expected) / 100, ".2f")]
        for item in [*rows, *sources, *parse_ofx_transactions(text.encode())]:
            assert Decimal(str(item.amount)) * 100 == expected
            assert item.type == ("outflow" if expected < 0 else "inflow")


@pytest.mark.parametrize("xml", [False, True], ids=["sgml", "xml"])
def test_repeated_fees_equivalent_fields_and_corrections_are_independent(xml):
    repeated = ORIGINAL.replace("</STMTTRN>", "<TRNAMT>-9,900<DTPOSTED>20261101</STMTTRN>")
    data = encoded(statement(repeated, ORIGINAL), statement(ORIGINAL, REPLACE, account="002"),
                   statement(ORIGINAL, DELETE, account="003"), xml=xml)
    rows, _, parts = parse_ofx_document(data)
    assert len(parts) == 3
    assert [(r.statement_account["account_number"], Decimal(str(r.amount)) * 100) for r in rows] == [
        ("000123", -990), ("000123", -990), ("002", -1000)]


@pytest.mark.parametrize("value", [0.004, -2.675, float("nan"), float("inf"), Decimal("90071992547409.93")])
def test_projection_never_rounds_even_with_precomputed_ids(value):
    row = NormalizedTransaction("2026-11-01", "PIX", value, "inflow")
    with pytest.raises(InvalidFileContentError, match="centavos"):
        build_ofx_statement([row], fit_ids=["A"])
    row.amount = 1
    with pytest.raises(InvalidFileContentError, match="centavos"):
        build_ofx_statement([row], closing_balance=value, closing_date="2026-11-01")


def test_one_cent_delta_survives_cancellation_and_unrepresentable_sum_is_refused():
    pipeline = build_default_conversion_pipeline()

    def convert(*amounts):
        raw = document(statement(*(entry(str(i), value) for i, value in enumerate(amounts))))
        return pipeline.run(filename="fees.ofx", raw_bytes=raw, analysis_id="an_precision").analysis_data

    for cents in (0, 1, 2):
        result = convert("70000000000000.00", f"0.0{cents}", "-70000000000000.00")
        assert Decimal(str(result.net_total)) * 100 == cents
    with pytest.raises(InvalidFileContentError, match="centavos"):
        convert("70368744177664.00", "0.01")


def test_empty_sums_keep_their_json_representation():
    rows = parse_ofx_transactions(document(statement(entry("A", "0.00"), entry("B", "1.00"), entry("C", "-1.00"))))
    assert json.dumps(monetary_totals([])) == "[0, 0, 0]"
    assert json.dumps(monetary_totals(rows[:1])) == "[0, 0, 0]"
    assert json.dumps(monetary_totals(rows[:2])) == "[1.0, 0, 1.0]"
    assert json.dumps(monetary_totals(rows)) == "[1.0, -1.0, 0.0]"


@pytest.mark.parametrize("xml", [False, True], ids=["sgml", "xml"])
@pytest.mark.parametrize("tag", ["LEDGERBAL", "AVAILBAL"])
def test_dated_balances_keep_zero_and_reject_precision_loss(xml, tag):
    original = block("001", ORIGINAL, balance="0.000")
    rows, _, parts = parse_ofx_document(encoded(original, xml=xml))
    scope = parts[0]["statement_account"]
    assert re.findall(r"<BALAMT>([^\r\n<]+)", build_ofx_statement(rows, native_scope=scope)) == ["0.00", "0.00"]
    for value in ("-0.004", "90071992547409.93", "NaN"):
        bad = re.sub(rf"<{tag}><BALAMT>[^<]+", f"<{tag}><BALAMT>{value}", original)
        with pytest.raises(InvalidFileContentError, match="centavos"):
            parse_ofx_document(encoded(bad, xml=xml))
