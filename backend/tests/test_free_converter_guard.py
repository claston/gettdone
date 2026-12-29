"""OFX-67: prove the release gate detects silent financial regressions."""
import importlib.util
import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import pytest
from openpyxl import Workbook

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/free_converter_guard.py"
spec = importlib.util.spec_from_file_location("free_converter_guard", SCRIPT)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)
pytestmark = pytest.mark.pdf_acceptance


@pytest.mark.parametrize("reference,digest", [
    ("ffefd92961429d0832bab6f954aa53b4668eacef", "b8c529eb40c54ef868e5b334aadaded77e8e3260ccc4d3ef1b3d1ac733f4878a"),
    ("26d1b7b231daa09d69d68ee0fcfed515cef8ec4b", "4e1cba978d40dc6c23d5dcfb3dc4555aa441e57dddeb237669eb77b1b781ff6e"),
])
def test_period_approval_is_limited_to_the_exact_ledger_and_reference(reference, digest):
    tree = "dfd5529b579493e80f66cecda680137c3bf78416"
    key = "bradesco_separate_section_opening"
    manifest = json.loads((SCRIPT.parents[1] / "docs/transaction-document-approvals.json").read_bytes())
    groups = [item for item in manifest if item["candidate_app_tree"] == tree and item["reference_commit"] == reference]
    if reference == "ffefd92961429d0832bab6f954aa53b4668eacef":
        group, supplement = groups
        assert supplement["approval_reference"] == "docs/statement-period-compatibility.md#complemento-h6"
    else:
        group, = groups
    changes = group["differences"]
    assert len(changes) == 50 and {d["case"] for d in changes} == {key}
    encoded = json.dumps(changes, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    assert sha256(encoded).hexdigest() == digest

    previous = {key: {"snapshot": {"closing_balance_cents": -249250}}}
    selected = {key: {"snapshot": {"closing_balance_cents": 108000}}}
    options = dict(approvals=[group], reference_commit=reference, candidate_app_tree=tree)
    assert not guard.compare_snapshots(previous, selected, **options)["errors"]
    for field in ("reference_commit", "candidate_app_tree"):
        assert guard.compare_snapshots(previous, selected, **{**options, field: "0" * 40})["errors"]
    for update in ({"closing_balance_cents": 108001}, {"extra": 1}):
        changed = deepcopy(selected)
        changed[key]["snapshot"].update(update)
        assert guard.compare_snapshots(previous, changed, **options)["errors"]
    assert guard.compare_snapshots({"other": previous[key]}, {"other": selected[key]}, **options)["errors"]


def test_period_supplement_only_covers_exact_removed_rows_with_the_same_provenance():
    tree = "dfd5529b579493e80f66cecda680137c3bf78416"
    reference = "ffefd92961429d0832bab6f954aa53b4668eacef"
    manifest = json.loads((SCRIPT.parents[1] / "docs/transaction-document-approvals.json").read_bytes())
    original, supplement = [
        item for item in manifest if item["candidate_app_tree"] == tree and item["reference_commit"] == reference
    ]
    changes = supplement["differences"]
    encoded = json.dumps(changes, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    assert sha256(encoded).hexdigest() == "9ca3096648f95f1c34f89984a84b314c1e3ebc0dc6e8c49055ec2ac756f49b05"
    earlier = {d["path"]: d for d in original["differences"]}
    stages = ("canonical", "persisted_preview", "persisted_rows", "preview", "rows")
    assert [d["path"] for d in changes] == [f"$.{stage}[{i}]" for stage in stages for i in (2, 3)]
    for change in changes:
        assert change["change"] == "removed" and change["after"] is None
        assert {d["path"] for d in guard.diff_values(earlier[change["path"]], change)} == {
            f"$.before.source_regions[0].{axis}" for axis in ("left", "top", "width", "height")
        }

    key = "bradesco_separate_section_opening"
    old = {stage: [{}, {}, *(d["before"] for d in changes if d["path"].startswith(f"$.{stage}["))] for stage in stages}
    selected = {key: {"snapshot": {stage: [{}, {}] for stage in stages}}}

    def compare(snapshot, groups):
        return guard.compare_snapshots(
            {key: {"snapshot": snapshot}}, selected, approvals=groups, reference_commit=reference, candidate_app_tree=tree,
        )

    assert compare(old, [original])["errors"]
    assert not compare(old, [original, supplement])["errors"]
    for field, value in (("amount_cents", -1251), ("source_page", 2), ("source_line", 14), ("document_number", "1004")):
        altered = deepcopy(old)
        altered["rows"][2][field] = value
        assert compare(altered, [original, supplement])["errors"]
    shifted = deepcopy(old)
    shifted["rows"][2]["source_regions"][0]["left"] += 0.000001
    assert compare(shifted, [original, supplement])["errors"]


@pytest.mark.parametrize("path,value", [
    (("status",), "success"),
    (("rows", 0, "description"), "PIX DIFERENTE"),
    (("rows", 0, "amount_cents"), -2001),
    (("rows", 0, "date"), "2026-09-02"),
    (("rows", 0, "source_page"), 2),
    (("rows", 0, "transaction_id"), "changed"),
    (("rows", 0, "warnings"), []),
    (("closing_balance_cents",), 9999),
    (("ofx",), "<FITID>changed"),
    (("csv", 1, 2), "-20.01"),
    (("xlsx", "Conversao", 1, 2), "20.01"),
])
def test_strict_diff_identifies_exact_changed_path(path, value):
    old = {"status": "review", "rows": [{"description": "PIX", "amount_cents": -2000,
           "date": "2026-09-01", "source_page": 1, "transaction_id": "stable", "warnings": ["review"]}],
           "closing_balance_cents": 10000, "ofx": "<FITID>stable",
           "csv": [["date", "description", "amount"], ["2026-09-01", "PIX", "-20.0"]],
           "xlsx": {"Conversao": [["Data", "Historico", "Debito"], ["01-09-2026", "PIX", "20.0"]]}}
    new = deepcopy(old)
    target = new
    for part in path[:-1]:
        target = target[part]
    target[path[-1]] = value
    differences = guard.diff_values(old, new)
    assert differences
    expected_path = "$" + "".join(f"[{p}]" if isinstance(p, int) else f".{p}" for p in path)
    assert differences[0]["path"] == expected_path + ("[0]" if path[-1] == "warnings" else "")
    assert differences[0]["before"] != differences[0]["after"]


def test_order_duplicates_and_missing_cases_are_not_normalized_away():
    assert guard.diff_values([1, 2, 2], [2, 1, 2])
    assert guard.diff_values([1, 2, 2], [1, 2])
    assert guard.compare_snapshots({"a": {"success": False, "snapshot": {"status": "rejected"}}}, {})["errors"]
    assert guard.compare_snapshots({}, {})["errors"]


def test_rejection_to_acceptance_and_crash_on_rejected_fixture_fail_closed():
    old = {"a": {"success": False, "snapshot": {"status": "rejected"}}}
    assert guard.compare_snapshots(old, {"a": {"snapshot": {"status": "success"}}})["errors"]
    broken = deepcopy(old)
    broken["a"]["technical_failure"] = True
    assert guard.compare_snapshots(old, broken)["errors"]


@pytest.mark.parametrize("grouped", [False, True])
def test_approval_is_bound_to_exact_values_revisions_and_owner_evidence(grouped):
    old = {"a": {"snapshot": {"amount_cents": 20000}}}
    new = {"a": {"snapshot": {"amount_cents": 2000}}}
    approval = {"difference": {"case": "a", "path": "$.amount_cents", "before": 20000, "after": 2000, "change": "changed"},
                "approved_by": "product-owner", "approval_reference": "review-url", "reason": "Source reads 20.00",
                "reference_commit": "reference", "candidate_app_tree": "tree"}
    if grouped:
        approval["differences"] = [approval.pop("difference")]
    kwargs = {"approvals": [approval], "reference_commit": "reference", "candidate_app_tree": "tree"}
    assert not guard.compare_snapshots(old, new, **kwargs)["errors"]
    assert guard.compare_snapshots(old, new, **{**kwargs, "candidate_app_tree": "another-tree"})["errors"]
    wrong = deepcopy(new)
    wrong["a"]["snapshot"]["amount_cents"] = 2001
    assert guard.compare_snapshots(old, wrong, **kwargs)["errors"]
    approval["approved_by"] = ""
    assert guard.compare_snapshots(old, new, **kwargs)["errors"]


def test_frozen_gate_inherits_only_historically_approved_differences_on_base():
    frozen = {"platform": "linux", "cases": {"a": {"snapshot": {"amount_cents": 100}}}}
    base = {"platform": "linux", "cases": {"a": {"snapshot": {"amount_cents": 200}}}}
    candidate = deepcopy(base)
    approval = {
        "difference": {"case": "a", "path": "$.amount_cents", "before": 100, "after": 200, "change": "changed"},
        "approved_by": "product-owner", "approval_reference": "review-url", "reason": "Source reads 2.00",
        "reference_commit": "frozen-ref", "candidate_app_tree": "base-tree",
    }
    kwargs = {"approvals": [approval], "reference_commit": "frozen-ref",
              "base_app_tree": "base-tree", "candidate_app_tree": "new-tree"}

    inherited = guard.compare_frozen_with_trusted_base(frozen, base, candidate, **kwargs)
    assert not inherited["errors"]
    assert inherited["inherited_approval_count"] == 1

    changed = deepcopy(candidate)
    changed["cases"]["a"]["snapshot"]["amount_cents"] = 201
    assert guard.compare_frozen_with_trusted_base(frozen, base, changed, **kwargs)["errors"]
    rebased = guard.compare_frozen_with_trusted_base(
        frozen, base, candidate, **{**kwargs, "base_app_tree": "other-tree"},
    )
    assert not rebased["errors"]
    assert rebased["inherited_approval_count"] == 1
    assert rebased["differences"][0]["inherited_approval"]["approved_app_tree"] == "base-tree"
    unapproved_base = deepcopy(base)
    unapproved_base["cases"]["a"]["snapshot"]["amount_cents"] = 201
    assert guard.compare_frozen_with_trusted_base(frozen, unapproved_base, candidate, **kwargs)["errors"]
    assert guard.compare_frozen_with_trusted_base(
        frozen, base, candidate, **{**kwargs, "approvals": []},
    )["errors"]


def test_cent_conversion_is_exact_and_never_rounds_a_regression_away():
    assert guard.cents("-0.01") == -1
    assert guard.cents(1234.56) == 123456
    with pytest.raises(ValueError, match="cent"):
        guard.cents("20.001")


def test_frozen_geometry_drift_is_catalogued_only_between_known_different_platforms():
    old = {"a": {"snapshot": {"rows": [{"amount_cents": 2000, "source_page": 1,
           "source_regions": [{"page": 1, "left": 0.0825042019371225}]}]}}}
    new = deepcopy(old)
    new["a"]["snapshot"]["rows"][0]["source_regions"][0]["left"] = 0.08236974507820706
    frozen = {"platform": "win32", "cases": old}
    candidate = {"platform": "linux", "cases": new}
    comparison = guard.compare_frozen_snapshots(frozen, candidate)
    assert not comparison["errors"]
    assert comparison["platform_geometry_differences"][0]["path"] == "$.rows[0].source_regions[0].left"
    assert guard.compare_snapshots(old, new)["errors"]  # Git pre/post stays exact.
    assert guard.compare_frozen_snapshots(frozen, {**candidate, "platform": "win32"})["errors"]
    assert guard.compare_frozen_snapshots({"cases": old}, candidate)["errors"]


@pytest.mark.parametrize("field,value", [("left", 0.0845), ("page", 2), ("amount_cents", 2001), ("source_page", 2)])
def test_cross_platform_geometry_policy_preserves_financial_and_source_regression_gates(field, value):
    old = {"a": {"snapshot": {"rows": [{"amount_cents": 2000, "source_page": 1,
           "source_regions": [{"page": 1, "left": 0.0825}]}]}}}
    new = deepcopy(old)
    row = new["a"]["snapshot"]["rows"][0]
    (row["source_regions"][0] if field in {"left", "page"} else row)[field] = value
    assert guard.compare_frozen_snapshots({"platform": "win32", "cases": old}, {"platform": "linux", "cases": new})["errors"]


def test_csv_platform_newlines_preserve_every_financial_cell_and_duplicate():
    unix = 'date,description,amount\n2026-09-01,"PIX, CLIENTE",-0.01\n2026-09-01,"PIX, CLIENTE",-0.01\n'
    windows = unix.replace("\n", "\r\r\n")
    assert guard.snapshot_csv(unix) == guard.snapshot_csv(windows)
    assert len(guard.snapshot_csv(windows)) == 3
    assert guard.snapshot_csv(windows)[1][2] == "-0.01"


def test_workbook_snapshot_compares_cells_and_formulas_without_zip_timestamps(tmp_path):
    book = Workbook()
    book.active.append(["Data", "Histórico", "Valor"])
    book.active.append(["01-09-2026", "Transferência", -20.01])
    book.active.append([None, None, "=C2"])
    first = tmp_path / "first.xlsx"
    second = tmp_path / "second.xlsx"
    book.save(first)
    book.properties.modified = None
    book.save(second)
    assert guard.snapshot_workbook(first) == guard.snapshot_workbook(second)
    book.active["C2"] = -20.02
    book.save(second)
    assert guard.diff_values(guard.snapshot_workbook(first), guard.snapshot_workbook(second))
    book.close()


def test_ofx_only_empty_ledger_generation_date_is_dynamic():
    raw = "<LEDGERBAL>\n<DTASOF>20261101000000[-3:BRT]\n<BALAMT>150.00\n<FITID>stable"
    assert "<generation-date>" in guard.normalize_ofx(raw, empty=True)
    assert guard.normalize_ofx(raw, empty=False) == raw
    assert "<FITID>stable" in guard.normalize_ofx(raw, empty=True)


def test_performance_gate_checks_each_representation_and_resource_budget():
    base = {"environment": {"profile": "local"}, "repeat": 5, "process_peak_rss_bytes": 100,
            "groups": {"native": {"p95_ms": 100, "cpu_p95_ms": 100, "export_p95_ms": 100,
                                  "technical_failures": 0, "timeouts": 0}}}
    assert not guard.compare_performance(base, deepcopy(base))["errors"]
    for field in ("p95_ms", "cpu_p95_ms", "export_p95_ms", "technical_failures", "timeouts"):
        candidate = deepcopy(base)
        candidate["groups"]["native"][field] = 120
        assert guard.compare_performance(base, candidate)["errors"]
    candidate = deepcopy(base)
    candidate["process_peak_rss_bytes"] = 120
    assert guard.compare_performance(base, candidate)["errors"]
    candidate = deepcopy(base)
    candidate["repeat"] = 1
    assert guard.compare_performance(base, candidate)["errors"]
    candidate = deepcopy(base)
    candidate["environment"]["profile"] = "other"
    assert guard.compare_performance(base, candidate)["errors"]


def test_real_pipeline_exports_match_independent_oracle_and_frozen_baseline(tmp_path, monkeypatch):
    for name, value in {"TEXTRACT_ENABLED": "false", "PDF_OCR_ENABLED": "false", "AI_RECOVERY_MODE": "off",
                        "CANONICAL_LAYOUT_CAPTURE_ENABLED": "false", "PDF_MULTI_ACCOUNT_ENABLED": "true"}.items():
        monkeypatch.setenv(name, value)
    cases = [case for case in guard.extra_cases() if case["id"] in {
        "free_catalog_inline_signed_values", "free_long_multiline_transfer", "free_empty_statement",
        "free_invalid_pdf", "free_password_protected"}]
    output = tmp_path / "report.json"
    guard.worker(SCRIPT.parents[1] / "backend", cases, output)
    candidate = json.loads(output.read_text(encoding="utf-8"))
    actual = candidate["cases"]
    frozen = json.loads(guard.FROZEN_BASELINE.read_text(encoding="utf-8"))
    frozen["cases"] = {case["id"]: frozen["cases"][case["id"]] for case in cases}
    comparison = guard.compare_frozen_snapshots(frozen, candidate)
    # Without approvals, require the full three audited OFXs, including every FITID.
    empty = frozen["cases"]["free_empty_statement"]["snapshot"]["artifacts"]["converted.ofx"]
    old_ledger = (
        "        <LEDGERBAL>\n          <BALAMT>150.00\n"
        "          <DTASOF><generation-date>[-3:BRT]\n        </LEDGERBAL>\n"
    )
    replacements = {
        "free_catalog_inline_signed_values": ("OFXS-FEEC60183526B7B6", "b572375f99ffb09ce2e974aadff94769"),
        "free_long_multiline_transfer": ("OFXS-30FCC94824A98117", "ae5097d5d34a7dc767779050140302ae"),
    }
    expected = {"free_empty_statement": empty.replace(old_ledger, "")}
    for name, (old, new) in replacements.items():
        original = frozen["cases"][name]["snapshot"]["artifacts"]["converted.ofx"]
        expected[name] = original.replace("<FITID>" + old, "<FITID>" + new).replace(
            "<FITID>OFXS-2A9C78C9D745268B", "<FITID>4fb86406faa313e1e4f00d437ef1c438",
        )
    # REL-03.4. Only the redundant overlength NAME goes away. Keep the
    # complete MEMO and every other byte of the previous expectation.
    long_name = (
        "            <NAME>TRANSFERENCIA ENTRE CONTAS PROPRIAS CLIENTE FICTICIO ALFA E BETA "
        "CANAL INTERNET REFERENCIA OPERACIONAL DO DOCUMENTO FICTICIO XYZ\n"
    )
    assert expected["free_long_multiline_transfer"].count(long_name) == 1
    expected["free_long_multiline_transfer"] = expected["free_long_multiline_transfer"].replace(long_name, "")
    # REL-03.3. Require the exact response and the existing PDF fixture clock.
    status = "      <STATUS>\n        <CODE>0\n        <SEVERITY>INFO\n      </STATUS>\n"
    signon = (
        "  <SIGNONMSGSRSV1>\n    <SONRS>\n"
        f"{status}      <DTSERVER>20260101000000[0:GMT]\n      <LANGUAGE>POR\n"
        "    </SONRS>\n  </SIGNONMSGSRSV1>\n"
    )
    for name, original in expected.items():
        expected[name] = original.replace("<OFX>\n", "<OFX>\n" + signon).replace(
            "    <STMTTRNRS>\n", "    <STMTTRNRS>\n      <TRNUID>0\n" + status,
        )
    # EXP-033. The two active PDFs print July 1–31. The empty PDF prints
    # September 1–30. Require both civil boundaries and every other byte.
    for name, (start, stop) in {
        "free_catalog_inline_signed_values": ("20260701", "20260801"),
        "free_long_multiline_transfer": ("20260701", "20260801"),
        "free_empty_statement": ("20260901", "20261001"),
    }.items():
        marker = "        <BANKTRANLIST>\n"
        assert expected[name].count(marker) == 1
        expected[name] = expected[name].replace(
            marker, marker + f"          <DTSTART>{start}000000[-3:BRT]\n          <DTEND>{stop}000000[-3:BRT]\n",
        )
    assert comparison["errors"] == [f"{name}: 1 unapproved characterization differences" for name in sorted(expected)]
    assert comparison["differences"] == [{
        "case": name, "path": "$.artifacts.converted.ofx", "change": "changed",
        "before": frozen["cases"][name]["snapshot"]["artifacts"]["converted.ofx"], "after": expected[name],
    } for name in sorted(expected)]
    for case in cases:
        assert not guard.source_checks(case, actual[case["id"]])
    case = next(case for case in cases if case["id"] == "free_catalog_inline_signed_values")
    bad = deepcopy(actual[case["id"]])
    bad["snapshot"]["artifacts"]["converted.csv"][1][2] = "1250.01"
    assert guard.source_checks(case, bad)


def test_strict_ofx_artifact_reader_and_historical_exception(tmp_path):
    path = tmp_path / "converted.ofx"
    header = "OFXHEADER:100\r\nDATA:OFXSGML\r\nVERSION:102\r\nENCODING:USASCII\r\nCHARSET:1252\r\n\r\n"
    text = header + "<OFX><MEMO>ÁGUA E CAFÉ €</OFX>\r\n"
    path.write_bytes(text.encode("cp1252"))
    assert guard.read_ofx_artifact(path) == text.replace("\r\n", "\n")
    with pytest.raises(UnicodeDecodeError):
        guard.read_ofx_artifact(path, baseline_tree=guard.LEGACY_UTF8_TREE)
    path.write_bytes(text.encode("utf-8"))
    assert guard.read_ofx_artifact(path, baseline_tree=guard.LEGACY_UTF8_TREE) == text.replace("\r\n", "\n")
    for bad in (text.encode(), text.replace("ÁGUA", "CAFÉ").encode(), text.replace("1252", "65001").encode(),
                text.replace("102", "103").encode(), text.replace("USASCII", "UNICODE").encode(),
                text.replace("1252", "1252\r\nCHARSET:1252").encode(), text.encode("cp1252") + b"\x81",
                text.encode("cp1252").replace(b"CAF\xc9", b"CAF\xc3\xa9"), b"\xef\xbb\xbf" + text.encode("cp1252"),
                text.replace("\r\n", "\n").encode("cp1252")):
        path.write_bytes(bad)
        with pytest.raises(ValueError):
            guard.read_ofx_artifact(path, baseline_tree="unknown")


def test_ofx_artifact_comparison_still_rejects_financial_mutations(tmp_path):
    path = tmp_path / "converted.ofx"
    header = "OFXHEADER:100\r\nDATA:OFXSGML\r\nVERSION:102\r\nENCODING:USASCII\r\nCHARSET:1252\r\n\r\n"
    row = "<STMTTRN><DTPOSTED>20261101<TRNAMT>-9.90<FITID>A<MEMO>CAFÉ</STMTTRN>"
    second = row.replace("FITID>A", "FITID>B")

    def snapshot(content):
        path.write_bytes((header + "<OFX>" + content + "</OFX>\r\n").encode("cp1252"))
        return {"sample": {"snapshot": {"converted.ofx": guard.read_ofx_artifact(path)}}}

    original = snapshot(row + second)
    for changed in [row, second + row, row + row, *[row.replace(a, b) + second for a, b in (
            ("CAFÉ", "CAFE"), ("-9.90", "-9.91"), ("-9.90", "9.90"), ("20261101", "20261102"), ("FITID>A", "FITID>C"))]]:
        assert guard.compare_snapshots(original, snapshot(changed))["errors"]
