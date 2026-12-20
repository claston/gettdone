"""EXP-034. Exercise the same controls and guard in Windows and Linux CI."""
import pytest

from app.application.storage_service import TempAnalysisStorage
from tests.ofx_qualification import cases, inspect_profile, prepare_body, snapshot_difference
from tests.ofx_response_helpers import response_tree
from tests.test_ofx_accounts import analyze


@pytest.mark.parametrize("case", cases(), ids=lambda c: c.name)
def test_sensitivity(case, tmp_path):
    path = tmp_path / "sample.ofx"
    path.write_bytes(case.raw)
    assert inspect_profile(path) == case.expected
    assert path.read_bytes() == case.raw
    if case.category == "financial":
        assert snapshot_difference(case.reference, case.raw)
        assert not snapshot_difference(case.reference, case.reference)


def test_adapter_is_reversible_and_rejects_declarations():
    data = b"<OFX>A\xe7\xe3o &amp; &lt; &gt; \x80 &bad;</OFX>"
    assert prepare_body(data) == "<OFX>Ação &#38; &#60; &#62; € &bad;</OFX>".encode()
    for invalid in (b'<!DOCTYPE OFX SYSTEM "file:///test">', b"<?xml?>", b"\x81"):
        with pytest.raises(ValueError):
            prepare_body(data + invalid)


def test_complete_service_artifact(tmp_path):
    source = next(case.raw for case in cases() if case.name == "multi")
    storage = TempAnalysisStorage(tmp_path)
    data = analyze(source)
    storage.save_analysis(data)
    path = storage.get_convert_report_path(data.analysis_id, "ofx")
    assert inspect_profile(path) == "ok"
    root = response_tree(path.read_bytes().decode("cp1252"), banks=2)
    first, second = root.iter("STMTRS")
    assert [s.findtext("BANKACCTFROM/ACCTID") for s in (first, second)] == ["000123", "000456"]
    for statement in (first, second):
        assert statement.findtext("CURDEF") == "BRL"
        assert statement.findtext("BANKACCTFROM/BANKID") == "033"
        assert statement.findtext("BANKTRANLIST/DTSTART") == "20261101"
        assert statement.findtext("BANKTRANLIST/DTEND") == "20261201"
        assert statement.findtext("LEDGERBAL/DTASOF") == "20261130"
    assert [s.findtext("LEDGERBAL/BALAMT") for s in (first, second)] == ["80.20", "0.00"]
    assert first.findtext("AVAILBAL/BALAMT") == "70.00"
    assert first.findtext("AVAILBAL/DTASOF") == "20261129"
    assert second.find("AVAILBAL") is None
    assert [t.text for t in root.iter("DTPOSTED")] == ["20261103", "20261106", "20261106", "20261106"]
    assert [t.text for t in first.iter("TRNAMT")] == ["100.00", "-9.90", "-9.90"]
    assert [t.text for t in second.iter("TRNAMT")] == ["-5.00"]
    assert len({t.text for t in root.iter("FITID")}) == 4
    assert first.findtext(".//MEMO") == "Ação & Café <PIX> €"
    assert first.findtext(".//REFNUM") == "AB12"
    assert first.findtext(".//CHECKNUM") == "00001"
