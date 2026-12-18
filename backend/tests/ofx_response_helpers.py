"""Read the emitted SGML subset without using the application parser."""
import re
from datetime import datetime, timezone
from unittest.mock import patch
from xml.etree import ElementTree as ET


def fixed_ofx_clock(test):
    """Compare complete regenerated files, including their technical timestamp."""
    instant = datetime(2026, 12, 18, 12, 8, 7, tzinfo=timezone.utc)
    return patch("app.application.ofx_writer._generation_time", new=lambda: instant)(test)


def tags(node):
    return [child.tag for child in node]


def success(node):
    assert tags(node) == ["CODE", "SEVERITY"]
    assert [child.text for child in node] == ["0", "INFO"]


def response_tree(text, *, banks=0, cards=0, institution=False):
    header, body = re.split(r"\r?\n\r?\n", text, maxsplit=1)
    assert header.splitlines()[:3] == ["OFXHEADER:100", "DATA:OFXSGML", "VERSION:102"]
    # Close only scalar values on the writer's SGML lines. ET checks nesting.
    root = ET.fromstring(re.sub(r"(?m)<(\w+)>([^<\r\n]+)(?=\r?$)", r"<\1>\2</\1>", body))
    assert root.tag == "OFX"
    groups = [("BANK", "", banks), ("CREDITCARD", "CC", cards)]
    assert tags(root) == ["SIGNONMSGSRSV1"] + [name + "MSGSRSV1" for name, _, n in groups if n]
    assert tags(root[0]) == ["SONRS"]
    signon = root[0][0]
    assert tags(signon) == ["STATUS", "DTSERVER", "LANGUAGE"] + (["FI"] if institution else [])
    success(signon[0])
    assert re.fullmatch(r"\d{14}\[0:GMT\]", signon[1].text)
    assert signon[2].text == "POR"
    for name, prefix, count in groups:
        if count:
            group = root.find(name + "MSGSRSV1")
            assert tags(group) == [prefix + "STMTTRNRS"] * count
            for response in group:
                assert tags(response) == ["TRNUID", "STATUS", prefix + "STMTRS"]
                assert response[0].text == "0"
                success(response[1])
                account = "CCACCTFROM" if prefix else "BANKACCTFROM"
                assert len(response[2].findall(account)) == 1
    return root
