"""Bind both synthetic OFX comparisons to the exact reviewed scope."""
import hashlib
import json
import re
from pathlib import Path

import pytest


@pytest.mark.parametrize("tree,anchor", [
    ("ee9b77484a7dca2f12d7a46a5a21494a9030c681", "aceite-h6"),
    ("3017870f2e5ab3cb70da34d510d5883c325538d9", "aceite-h6-adicional"),
])
@pytest.mark.parametrize("reference,digest", [
    ("af402306a4208cc9561ef8297b9f3432d44e69db", "080108458be5daea64546684d19e473b0995e92699f836d92bd6358796d64bbb"),
    ("26d1b7b231daa09d69d68ee0fcfed515cef8ec4b", "0fe91f7a965d10530eed88b0e088008f4ca2d25946f98bacdd96fcbc57cb6c3d"),
])
def test_sicoob_approval_is_limited_to_the_four_ofx_artifacts(reference, digest, tree, anchor):
    manifest = Path(__file__).resolve().parents[2] / "docs/transaction-document-approvals.json"
    group, = [entry for entry in json.loads(manifest.read_bytes())
              if entry["reference_commit"] == reference
              and entry["candidate_app_tree"] == tree
              and entry["approval_reference"] == f"docs/sicoob-statement-scope.md#{anchor}"]
    changes = group["differences"]
    assert hashlib.sha256(json.dumps(changes, sort_keys=True, separators=(",", ":")).encode()).hexdigest() == digest
    assert len(changes) == 4
    assert {c["case"] for c in changes} == {
        f"sicoob_period_direction_{direction}_{kind}" for direction in (False, True) for kind in ("native", "ocr")
    }
    for change in changes:
        assert change["path"] == "$.artifacts.converted.ofx" and change["change"] == "changed"
        old, new = change["before"], change["after"]
        assert "<CURDEF>" not in old and new.count("<CURDEF>BRL") == 1
        if reference == "af402306a4208cc9561ef8297b9f3432d44e69db":
            tags = r"(?m)^.*<(?:CURDEF|FITID)>.*\n"
            assert re.sub(tags, "", old) == re.sub(tags, "", new)
            ids = r"<FITID>([0-9a-f]{32})"
            before, after = set(re.findall(ids, old)), set(re.findall(ids, new))
            assert len(before) == len(after) == 3 and before.isdisjoint(after)
