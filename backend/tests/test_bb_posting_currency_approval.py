"""Each H6 decision binds the same two BB exports to its own qualified tree."""
import hashlib
import json
import re
from pathlib import Path

import pytest


def _digest(value):
    payload = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@pytest.mark.parametrize(
    "base, base_app_tree, candidate, tree, app, anchor, inventory_digest",
    [
        pytest.param(
            "349fe4a48955395163024d473cc7732fc0029ac1",
            "ab634b88f92ea54afdf1732b8c841df637c5fd67",
            "f8f9fd4fa7cbfbba87124af52bd337367d7c0483",
            "15b3d919cd56cc3f4035c8a58c42ea9508bbe0a9",
            "0067898f30784762ac003ec16b24c85a82447a2c",
            "aceite-h6",
            "9d9806c558f18899b2801ebb07a1313d874ef1827c303e8bf9b0d9cb7ea77b2d",
            id="after-789",
        ),
        pytest.param(
            "ea0fbb21bc22ec4d0e39d119da9a6cedfedc2729",
            "890c51ce6e5c3a9ed06e13789c3ca3d2f5de5925",
            "0968fd6e1f1e0ff92944c0f35b0dd30fea10224d",
            "9a84a0f9f70decd27021555971b1a86ca526a971",
            "7bc0499689c50e411bd9bd2b08c64b0d64745f54",
            "aceite-h6-da-d3-sobre-a-pr-790",
            "a2c37688a75b9f50bc2aa3bea0266d3f4ccc781a7675ae98f219203ee8462b13",
            id="after-790",
        ),
    ],
)
def test_bb_currency_approval_matches_the_signed_inventory(
    base, base_app_tree, candidate, tree, app, anchor, inventory_digest,
):
    frozen = "26d1b7b231daa09d69d68ee0fcfed515cef8ec4b"
    manifest = Path(__file__).resolve().parents[2] / "docs/transaction-document-approvals.json"
    groups = [entry for entry in json.loads(manifest.read_bytes()) if entry["candidate_app_tree"] == app]
    assert len(groups) == 2
    assert {entry["reference_commit"] for entry in groups} == {base, frozen}
    changes = {}
    for entry in groups:
        assert entry["approval_reference"] == f"docs/bb-posting-currency.md#{anchor}"
        assert "difference" not in entry
        key = "strict" if entry["reference_commit"] == base else "frozen"
        changes[key] = entry["differences"]
        assert [item["case"] for item in changes[key]] == [
            "bb_native_pending_marker_balance", "bb_value_before_page_break",
        ]
        assert all(item["path"] == "$.artifacts.converted.ofx" for item in changes[key])

    assert _digest(changes["strict"]) == "634b7fef6a5880d8d7f5cc4badfecda90853ba8cb038ef04db777772e26084fe"
    assert _digest(changes["frozen"]) == "a23303f1696d33e4ffb087594a47fc79ca3d30bf46b4b6e2d568b5895d6c7d9a"
    assert _digest({
        "app": app, "base": base, "frozen": frozen, "changes": changes,
        "base_app_tree": base_app_tree, "candidate": candidate, "tree": tree,
    }) == inventory_digest

    for direct, historical in zip(changes["strict"], changes["frozen"], strict=True):
        old, new = direct["before"], direct["after"]
        assert new == historical["after"]
        assert "<CURDEF>" not in old and new.count("<CURDEF>BRL") == 1
        ids = r"<FITID>([0-9a-f]{32})"
        before, after = set(re.findall(ids, old)), set(re.findall(ids, new))
        assert len(before) == len(after) == 2 and before.isdisjoint(after)
        assert re.sub(ids, "", old) == re.sub(ids, "", re.sub(r"(?m)^ +<CURDEF>BRL\n", "", new))
