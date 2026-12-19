"""OFX 1.0.2 response contracts, independent of the production reader."""
from datetime import datetime, timedelta, timezone
from xml.etree import ElementTree as ET

import pytest

from app.application.models import NormalizedTransaction
from app.application.ofx_writer import build_ofx_statement
from app.application.storage_service import TempAnalysisStorage
from tests.ofx_response_helpers import response_tree, tags
from tests.test_ofx_accounts import FIRST, SECOND, analyze, block, document, entry

NOW = datetime(2026, 12, 18, 9, 8, 7, tzinfo=timezone(timedelta(hours=-3)))
CARD = ("<CCSTMTRS><CURDEF>BRL<CCACCTFROM><ACCTID>0001<ACCTKEY>K</CCACCTFROM>"
        f"<BANKTRANLIST><DTSTART>20261101<DTEND>20261201{entry('C', '-55.00')}</BANKTRANLIST>"
        "<LEDGERBAL><BALAMT>-55.00<DTASOF>20261130</LEDGERBAL></CCSTMTRS>")


@pytest.mark.parametrize("card", [False, True])
@pytest.mark.parametrize("balance", [None, 0, 90.1])
def test_single_response_and_empty_list(card, balance):
    text = build_ofx_statement([], currency="BRL", account_type="card" if card else "bank",
                               closing_balance=balance, closing_date="2026-11-30",
                               statement_period={"start_date": "2026-11-01", "end_date": "2026-12-01"})
    root = response_tree(text, banks=int(not card), cards=int(card))
    statement = root[1][0][2]
    assert tags(statement) == ["CURDEF", "CCACCTFROM" if card else "BANKACCTFROM", "BANKTRANLIST"] + (
        ["LEDGERBAL"] if balance is not None else [])
    assert tags(statement[2]) == ["DTSTART", "DTEND"]
    assert [v.text for v in statement[2]] == ["20261101000000", "20261201000000"]
    if balance is not None:
        assert [v.text for v in statement[3]] == [f"{balance:.2f}", "20261130000000[-3:BRT]"]


def test_native_card_uses_its_own_response_without_a_type_hint():
    scope = analyze(document(CARD)).preview_transactions[0].statement_account
    root = response_tree(build_ofx_statement([], native_scope=scope, generated_at=NOW), cards=1)
    statement = root[1][0][2]
    assert tags(statement) == ["CURDEF", "CCACCTFROM", "BANKTRANLIST", "LEDGERBAL"]
    assert [v.text for v in statement[1]] == ["0001", "K"]
    assert root.findtext(".//LEDGERBAL/BALAMT") == "-55.00"


def test_interleaved_blocks_keep_occurrences_and_round_trip(tmp_path):
    raw = document(CARD, FIRST, CARD.replace("0001", "0002"), SECOND, block("12345", entry("B")))
    raw = raw.replace(b"<OFX>", b"<OFX><FI><ORG>TEST&amp;CO<FID>033</FI>")
    storage = TempAnalysisStorage(tmp_path, now_provider=lambda: NOW)
    for _ in range(2):
        data = analyze(raw)
        storage.save_analysis(data)
        text = storage.get_convert_report_path(data.analysis_id, "ofx").read_text(encoding="cp1252")
        root = response_tree(text, banks=3, cards=2, institution=True)
        assert tags(root[0][0][3]) == ["ORG", "FID"]
        assert [v.text for v in root[0][0][3]] == ["TEST&CO", "033"]
        assert [v.text for v in root.iter("ACCTID")] == ["12345", "67890", "12345", "0001", "0002"]
        assert [v.text for v in root.iter("TRNAMT")] == ["-9.90"] * 3 + ["-55.00"] * 2
        assert [v.text for v in root.findall(".//LEDGERBAL/BALAMT")] == ["90.10", "190.10", "90.10", "-55.00", "-55.00"]
        assert all(tags(a) == ["ACCTID", "ACCTKEY"] for a in root.iter("CCACCTFROM"))
        assert len({v.text for v in root.iter("FITID")}) == 5
        if raw.startswith(b"OFXHEADER"):
            assert text.encode("cp1252") == raw
        raw = text.encode("cp1252")


def test_generation_time_is_independent_of_review_and_restoration(tmp_path):
    now = NOW
    storage = TempAnalysisStorage(tmp_path, now_provider=lambda: now)
    data = analyze(document(FIRST, SECOND))
    storage.save_analysis(data)

    def read():
        root = response_tree(storage.get_convert_report_path(data.analysis_id, "ofx").read_text(encoding="cp1252"), banks=2)
        assert root.findtext(".//DTSERVER") == now.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S[0:GMT]")
        return root[1]

    original = read()
    for action, debit in [("update", 12), ("restore", 9.9)]:
        now += timedelta(minutes=1)
        saved = storage.apply_convert_edits(data.analysis_id, [dict(action=action, row_id=data.preview_transactions[0].transaction_id,
            date="2026-11-01", description="TARIFA", debit=debit)])
        current = read()
        assert ET.tostring(current[1]) == ET.tostring(original[1])
        assert current.findtext(".//TRNAMT") == f"-{debit:.2f}"
        assert current.findtext(".//LEDGERBAL/BALAMT") == "90.10"
        if action == "update":
            assert saved["preview_transactions"][0]["statement_account"]["ofx_review"]["net_change"] == -2.10
        else:
            assert ET.tostring(current) == ET.tostring(original)


def test_missing_controls_are_not_inferred_from_response():
    row = NormalizedTransaction("2026-11-01", "PIX", -1, "outflow")
    root = response_tree(build_ofx_statement([row]), banks=1)
    assert tags(root[1][0][2]) == ["BANKACCTFROM", "BANKTRANLIST"]
    assert tags(root.find(".//BANKTRANLIST")) == ["STMTTRN"]
    assert root.findtext(".//DTPOSTED") == "20261101000000[-3:BRT]"


# F6 characterization. Each source is a complete 102 response except for the
# indicated identity defect. Expected V2 vectors were hashed outside the writer.
ORG = (("ORG", "TEST"),)
FID = (("FID", "033"),)
BANK = (("BANKID", "033"), ("BRANCHID", "01"), ("ACCTID", "12345"), ("ACCTTYPE", "CHECKING"))
CARD_ACCOUNT = (("ACCTID", "0001"), ("ACCTKEY", "K"))
VALID_SCOPES = {
    "bank": (False, (), BANK, "1e5ea7a6a3acf0b2abf8a99d7e969a9f"),
    "bank-org": (False, ORG, BANK, "eae3a53bf8d05a4dcc58e2fd58addaba"),
    "bank-fi": (False, ORG + FID, BANK, "e330556e274f2bb904057d628f366c79"),
    "card": (True, (), CARD_ACCOUNT, "bc0bef0ea8eaebdfaeb23b3e1ab59ce6"),
    "card-fi": (True, ORG + FID, CARD_ACCOUNT, "5ca5adaa372b0c5aafaadb6b049173c3"),
}
INVALID_SCOPES = {
    "fid-without-org": (False, FID, BANK, "b7814c9da6060632e5cdee0d84571ee2"),
    "card-bank": (True, (), (("BANKID", "033"),) + CARD_ACCOUNT, "8df83489187698d4c74778058d19bce8"),
    "card-branch": (True, (), (("BRANCHID", "01"),) + CARD_ACCOUNT, "9bbafa0b4ce0697b833429fdb7ccb882"),
    "card-type": (True, (), (("ACCTID", "0001"), ("ACCTTYPE", "CHECKING"), ("ACCTKEY", "K")),
                  "c7fca1d922ff20a228a95894db9fb5cd"),
    "card-all": (True, (), (("BANKID", "033"), ("BRANCHID", "01"), ("ACCTID", "0001"),
                            ("ACCTTYPE", "CHECKING"), ("ACCTKEY", "K")),
                 "4570cf449070773edb487b39cfc0c8dd"),
}


def native_response(card, institution, account):
    header = ("OFXHEADER:100\nDATA:OFXSGML\nVERSION:102\nSECURITY:NONE\nENCODING:USASCII\n"
              "CHARSET:1252\nCOMPRESSION:NONE\nOLDFILEUID:NONE\nNEWFILEUID:NONE\n\n")
    status = "<STATUS><CODE>0<SEVERITY>INFO</STATUS>"
    fi = "<FI>" + "".join(f"<{k}>{v}" for k, v in institution) + "</FI>" if institution else ""
    group, wrapper = ("CREDITCARDMSGSRSV1", "CCSTMTTRNRS") if card else ("BANKMSGSRSV1", "STMTTRNRS")
    statement = CARD.replace("<ACCTID>0001<ACCTKEY>K", "".join(f"<{k}>{v}" for k, v in account)) if card else FIRST
    return (f"{header}<OFX><SIGNONMSGSRSV1><SONRS>{status}<DTSERVER>20261201120000<LANGUAGE>POR"
            f"{fi}</SONRS></SIGNONMSGSRSV1><{group}><{wrapper}><TRNUID>0{status}{statement}"
            f"</{wrapper}></{group}></OFX>").encode()


@pytest.mark.parametrize("case", [*VALID_SCOPES, *INVALID_SCOPES])
def test_native_identity_fields_survive_export_and_reimport_without_invention(tmp_path, case):
    card, institution, expected, expected_id = (VALID_SCOPES | INVALID_SCOPES)[case]
    raw = native_response(card, institution, expected)
    storage = TempAnalysisStorage(tmp_path, now_provider=lambda: NOW)
    for cycle in range(2):
        data = analyze(raw)
        if cycle:
            assert data.preview_transactions[0].statement_account["ofx_source"]["fitid"] == expected_id
        storage.save_analysis(data)
        raw = storage.get_convert_report_path(data.analysis_id, "ofx").read_bytes()
        root = response_tree(raw.decode(), banks=int(not card), cards=int(card), institution=bool(institution))
        assert tuple((n.tag, n.text) for n in root.findall("./SIGNONMSGSRSV1/SONRS/FI/*")) == institution
        account = root[1][0][2][1]
        assert tuple((n.tag, n.text) for n in account) == expected
        assert [n.text for n in root.iter("FITID")] == [expected_id]
        assert root.findtext(".//TRNAMT") == ("-55.00" if card else "-9.90")
