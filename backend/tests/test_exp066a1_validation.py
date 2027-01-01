"""Permanent counterexamples for the local, pre-H6 EXP-066A1 inventory."""
import json
import re
from copy import deepcopy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.pdf_acceptance


@pytest.fixture(scope="module")
def audit():
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(ROOT / "scripts"))
        import exp066a1_validation

        yield exp066a1_validation


@pytest.fixture(scope="module")
def history():
    return json.loads((ROOT / "docs/transaction-document-approvals.json").read_bytes())[:40]


@pytest.fixture(scope="module")
def frozen():
    return json.loads((ROOT / "backend/tests/fixtures/free_converter_document_baseline.json").read_bytes())


@pytest.fixture()
def pair(audit, frozen, history):
    # Independently recover 2026 from the frozen rows and the original F2 export.
    snapshot = deepcopy(frozen["cases"]["santander_partial"]["snapshot"])
    f2 = next(item for group in history if group["reference_commit"] == audit.FROZEN
              and group["candidate_app_tree"] == "8c0f0caf59481abbfb979083daef1c2f43d42f37"
              for item in group["differences"] if item["case"] == "santander_partial")
    assert snapshot["artifacts"]["converted.ofx"] == f2["before"]
    snapshot["artifacts"]["converted.ofx"] = f2["after"]
    old = deepcopy(snapshot)
    for field in ("canonical", "rows", "persisted_rows", "preview", "persisted_preview"):
        for row in old[field]:
            row["date"] = row["date"].replace("2026", "2027")
    for row in old["artifacts"]["converted.csv"][1:]:
        row[0] = row[0].replace("2026", "2027")
    for field in ("converted.xlsx", "report.xlsx"):
        for row in old["artifacts"][field][0]["rows"][1:3]:
            row[0]["value"] = row[0]["value"].replace("2026", "2027")
    old["artifacts"]["converted.ofx"] = (
        f2["after"].replace("<DTPOSTED>2026", "<DTPOSTED>2027")
        .replace("80d99c716614ae7d3a98b20cc833d0f7", "a1b86ec5346d177b429b89d6017720a2")
        .replace("b963084f2f1692f3bde5d424c0b89165", "c0b104bd1ce3c1853dfd94d1e27eb8e3")
    )
    return old, snapshot


def test_exact_inventory_is_still_blocked_without_both_h6_decisions(audit, pair, frozen, history):
    old, new = pair
    record = audit.santander(old, new, frozen, history)
    assert record["inventory_sha256"] == "5c4af2b6e7a4efe6c948b1a03efdd81acb68bffcbcc8c38e63df092232ba339f"
    assert len(record["base_rejected"]) == len(record["pending"]["strict"]) == 17
    assert len(record["pending"]["frozen"]) == 1
    assert record["pending"]["frozen"][0]["after"] == new["artifacts"]["converted.ofx"]
    assert record["pending"]["frozen"][0]["before"] != old["artifacts"]["converted.ofx"]
    assert len(record["errors"]) == 2
    assert old["rows"][0]["date"] == "2027-09-01"
    assert new["rows"][0]["date"] == "2026-09-01"
    assert "partial_statement" in new["rows"][0]["warning_types"]


@pytest.mark.parametrize("field", ["canonical", "rows", "persisted_rows", "preview", "persisted_preview",
                                  "converted.csv", "converted.xlsx", "report.xlsx"])
@pytest.mark.parametrize("index", [0, 1])
def test_each_of_sixteen_dates_is_required(audit, pair, frozen, history, field, index):
    old, new = pair
    if field == "converted.csv":
        new["artifacts"][field][index + 1][0] = old["artifacts"][field][index + 1][0]
    elif field.endswith("xlsx"):
        new["artifacts"][field][0]["rows"][index + 1][0] = old["artifacts"][field][0]["rows"][index + 1][0]
    else:
        new[field][index]["date"] = old[field][index]["date"]
    with pytest.raises(ValueError):
        audit.santander(old, new, frozen, history)


@pytest.mark.parametrize("before,after", [
    ("20260901", "20270901"), ("20260902", "20270902"),
    ("80d99c716614ae7d3a98b20cc833d0f7", "a1b86ec5346d177b429b89d6017720a2"),
    ("b963084f2f1692f3bde5d424c0b89165", "c0b104bd1ce3c1853dfd94d1e27eb8e3"),
    ("<TRNAMT>50.00", "<TRNAMT>50.01"), ("<TRNAMT>-20.00", "<TRNAMT>20.00"),
    ("<BANKID>033", "<BANKID>001"), ("</STMTRS>", "<LEDGERBAL></LEDGERBAL></STMTRS>"),
])
def test_each_ofx_change_is_checked_even_with_historical_ids(audit, pair, frozen, history, before, after):
    old, new = pair
    ofx = new["artifacts"]["converted.ofx"]
    assert before in ofx
    new["artifacts"]["converted.ofx"] = ofx.replace(before, after)
    with pytest.raises(ValueError):
        audit.santander(old, new, frozen, history)


@pytest.mark.parametrize("mutation", ["2027", "ofx", "reverse", "swap", "drop", "repeat", "cent", "sign",
                                      "type", "coverage", "review", "base_cent", "both", "base_date"])
def test_direction_and_unchanged_data_are_pinned(audit, pair, frozen, history, mutation):
    old, new = pair
    rows = new["rows"]
    if mutation == "2027":
        new = deepcopy(old)
    if mutation == "ofx":
        new["artifacts"]["converted.ofx"] = old["artifacts"]["converted.ofx"]
    if mutation == "reverse":
        old, new = new, old
    if mutation == "swap":
        a, b = "80d99c716614ae7d3a98b20cc833d0f7", "b963084f2f1692f3bde5d424c0b89165"
        ofx = new["artifacts"]["converted.ofx"]
        new["artifacts"]["converted.ofx"] = ofx.replace(a, "TEMP").replace(b, a).replace("TEMP", b)
    if mutation == "drop":
        rows.pop()
    if mutation == "repeat":
        rows.append(deepcopy(rows[0]))
    if mutation in ("cent", "both"):
        rows[0]["amount_cents"] += 1
    if mutation in ("base_cent", "both"):
        old["rows"][0]["amount_cents"] += 1
    if mutation == "base_date":
        old["rows"][1]["date"] = "2028-09-02"
    if mutation == "sign":
        rows[1]["amount_cents"] *= -1
    if mutation == "type":
        rows[0]["amount_cents"] = float(rows[0]["amount_cents"])
    if mutation == "coverage":
        rows[0]["warning_types"].remove("partial_statement")
    if mutation == "review":
        new["status"] = "ok"
    with pytest.raises(ValueError):
        audit.santander(old, new, frozen, history)


@pytest.mark.parametrize("mutation", ["missing", "owner", "reason", "reference", "tree", "case", "path",
                                      "before", "after", "transplant", "duplicate", "order"])
def test_no_historical_authority_can_be_reassigned(audit, history, frozen, pair, mutation):
    records = deepcopy(history)
    f2 = next(group for group in records if group["reference_commit"] == audit.FROZEN
              and group["candidate_app_tree"] == "8c0f0caf59481abbfb979083daef1c2f43d42f37")
    item = next(row for row in f2["differences"] if row["case"] == audit.CASE)
    if mutation == "missing":
        records.remove(f2)
    if mutation == "owner":
        f2["approved_by"] = ""
    if mutation == "reason":
        f2["reason"] = ""
    if mutation == "reference":
        f2["reference_commit"] = audit.BASE
    if mutation == "tree":
        f2["candidate_app_tree"] = audit.APP
    if mutation in ("case", "path", "before", "after"):
        item[mutation] += "x"
    if mutation == "transplant":
        records.append({**f2, "candidate_app_tree": audit.APP, "differences": [item]})
    if mutation == "duplicate":
        records.append(deepcopy(f2))
    if mutation == "order":
        records.reverse()
    with pytest.raises(ValueError, match="authorizations"):
        audit.santander(*pair, frozen, records)


@pytest.fixture(scope="module")
def other_reports(audit, frozen, history):
    # Test-only reconstruction, without reading local lab artifacts. Apply the latest
    # recorded value per protected path and check against the independent 210-row pin.
    other = deepcopy(frozen)
    by_path = {(item["case"], item["path"]): item for group in history
               if group["reference_commit"] == audit.FROZEN for item in group["differences"]
               if item["case"] != audit.CASE}
    assert len(by_path) == 210
    for (case, path), row in sorted(by_path.items(), reverse=True):
        dest = other["cases"][case]["snapshot"]
        parts = re.findall(r"converted\.\w+|report\.xlsx|\w+", path)
        for field in parts[:-1]:
            dest = dest[int(field) if isinstance(dest, list) else field]
        leaf = int(parts[-1]) if isinstance(dest, list) else parts[-1]
        if row["change"] == "removed":
            assert dest.pop(leaf) == row["before"]
        elif isinstance(dest, list) and row["change"] == "added":
            dest.insert(leaf, row["after"])
        else:
            dest[leaf] = row["after"]
    return other


def test_original_approvals_remain_individually_traceable(audit, frozen, history, other_reports):
    result = audit._other_documents(frozen, other_reports, other_reports, history)
    assert not result["errors"] and result["cases"] == 89
    assert len(result["differences"]) == result["inherited_approval_count"] == 210
    assert len({r["case"] for r in result["differences"]}) == 59
    assert all(r["case"] != audit.CASE and r["inherited_approval"]["base_app_tree"] == audit.BASE_APP
               and r["inherited_approval"]["approved_app_tree"] != audit.APP for r in result["differences"])


@pytest.mark.parametrize("mutation", ["cent", "both", "base", "missing", "extra", "failure", "ofx", "origin",
                                      "revoked", "new_approval", "wrong_ref"])
def test_no_contagion_to_other_documents(audit, frozen, history, other_reports, mutation):
    key = "bb_displaced_history"
    def fork():
        cases = {**other_reports["cases"], key: deepcopy(other_reports["cases"][key])}
        return {**other_reports, "cases": cases}, cases[key]

    old, prior = fork()
    new, current = fork()
    if mutation in ("cent", "both"):
        current["snapshot"]["metrics"]["printed_closing_balance"] += 0.01
    if mutation in ("base", "both"):
        prior["snapshot"]["metrics"]["printed_closing_balance"] += 0.01
    if mutation == "missing":
        new["cases"].pop(key)
    if mutation == "extra":
        new["cases"]["extra"] = deepcopy(current)
    if mutation == "failure":
        current["technical_failure"] = True
    if mutation == "ofx":
        current["snapshot"]["artifacts"]["converted.ofx"] = frozen["cases"][audit.CASE]["snapshot"]["artifacts"]["converted.ofx"]
    if mutation == "origin":
        prior["snapshot"]["metrics"].pop("printed_closing_balance")
    if mutation in ("revoked", "new_approval", "wrong_ref"):
        history = deepcopy(history)
        for group in history:
            if group["reference_commit"] == audit.FROZEN and any(
                r["case"] == key and r["path"] == "$.metrics.printed_closing_balance" for r in group["differences"]
            ):
                if mutation == "revoked":
                    group["approved_by"] = ""
                elif mutation == "new_approval":
                    group["candidate_app_tree"] = audit.APP
                else:
                    group["reference_commit"] = audit.BASE
    with pytest.raises(ValueError):
        audit._other_documents(frozen, old, new, history)


@pytest.mark.parametrize("field", ["BASE", "BASE_APP", "CANDIDATE", "APP", "TREE", "FROZEN"])
def test_no_revision_or_tree_substitution(audit, pair, frozen, history, monkeypatch, field):
    monkeypatch.setattr(audit, field, "0" * 40)
    with pytest.raises(ValueError):
        audit.santander(*pair, frozen, history)


def test_only_authenticated_corpus_and_no_release_mode(audit, monkeypatch, tmp_path):
    import sys

    with pytest.raises(ValueError, match="corpus"):
        audit.prepare(b'[{"id":"santander_partial"}]')
    monkeypatch.setattr(sys, "argv", ["pre-h6", "--corpus", "missing", "--output-dir", str(tmp_path)])
    monkeypatch.setattr(audit, "run", lambda *args: None)
    assert audit.main() == 1
    for flag in ("--approvals", "--base-ref", "--candidate", "--capture-baseline", "--allow-2027"):
        monkeypatch.setattr(sys, "argv", ["pre-h6", "--corpus", "x", "--output-dir", "y", flag, "z"])
        with pytest.raises(SystemExit) as exc:
            audit.main()
        assert exc.value.code == 2


@pytest.mark.parametrize("side", ["rejected", "strict", "frozen"])
@pytest.mark.parametrize("field", ["errors", "platform_geometry_differences"])
def test_unexpected_diagnoses_never_become_h6(audit, frozen, history, pair, monkeypatch, side, field):
    original = audit.guard.compare_snapshots
    order = iter(("rejected", "strict", "frozen"))

    def tamper(*args, **kwargs):
        result = original(*args, **kwargs)
        if next(order) == side:
            result[field] = ["unrelated technical failure"]
        return result

    monkeypatch.setattr(audit.guard, "compare_snapshots", tamper)
    with pytest.raises(ValueError, match="diagnosis"):
        audit.santander(*pair, frozen, history)


@pytest.mark.parametrize("mutation", ["schema", "commit", "clock", "sample", "failure", "rejected",
                                      "timeout", "aggregate", "repeats", "condition", "document", "other", "zero"])
def test_worker_provenance_and_failures_are_binding(audit, mutation):
    result = {"success": True, "input": {"strategy": "native", "sha256": "source", "conditions": {"expected": 1}},
              "snapshot": {"amount_cents": 100}}
    fingerprint = audit.digest({"other_case": result})
    sample = {"total_ms": 1.5, "cpu_ms": 1, "export_ms": 0, "artifact_bytes": 222,
              "technical_failure": False, "rejected": False}
    result["performance"] = [sample]
    cases = {"other_case": result}
    metrics = audit.guard.performance_report(cases, repeat=1, profile="offline-local")
    # Some systems do not provide peak RSS. The local replay requires a measured positive integer.
    metrics["process_peak_rss_bytes"] = 123
    report = {"schema_version": 1, "platform": "win32", "cases": cases, "performance": metrics}
    audit.check_report(report, "win32", fingerprint)
    if mutation == "schema":
        report["schema_version"] = True
    if mutation == "commit":
        report["candidate_commit"] = "0" * 40
    if mutation == "clock":
        report["clock"] = "2025-01-01"
    if mutation == "sample":
        result.pop("performance")
    if mutation == "failure":
        sample["technical_failure"] = True
    if mutation == "rejected":
        sample["rejected"] = True
    if mutation == "timeout":
        metrics["groups"]["native"]["timeouts"] = 1
    if mutation == "aggregate":
        metrics["groups"]["native"]["technical_failures"] = 1
    if mutation == "repeats":
        result["performance"].append(sample)
    if mutation == "condition":
        result["input"]["conditions"]["expected"] = True
    if mutation == "document":
        result["input"]["sha256"] = "another"
    if mutation == "other":
        result["snapshot"]["amount_cents"] += 1
    if mutation == "zero":
        metrics["process_peak_rss_bytes"] = 0
    with pytest.raises(ValueError):
        audit.check_report(report, "win32", fingerprint)


@pytest.mark.parametrize("change", ["dirty", "base", "candidate", "app", "tree", "unrelated", "extra",
                                    "merge", "wrong_parent", "comparator", "reference", "manifest"])
def test_only_the_exact_history_and_isolated_changes_are_allowed(audit, change, monkeypatch):
    head = "f" * 40
    ids = [audit.BASE, audit.BASE_APP, audit.CANDIDATE, audit.TREE, audit.APP, audit.APP, head]
    if change in ("base", "candidate", "app", "tree"):
        ids[{"base": 0, "candidate": 2, "app": 5, "tree": 3}[change]] = "0" * 40

    def fake_git(cmd, *args):
        if cmd == "rev-parse":
            return "\n".join(ids).encode()
        if cmd == "merge-base":
            return ("0" * 40 if change == "unrelated" else args[0]).encode()
        if cmd == "status":
            return b" M scripts/check_pdf_compatibility.py" if change == "dirty" else b""
        if cmd == "diff":
            files = ["scripts/exp066a1_validation.py", "backend/tests/test_exp066a1_validation.py"]
            return "\n".join(files + (["scripts/free_converter_guard.py"] if change == "extra" else [])).encode()
        if cmd == "rev-list":
            parents = [head, audit.CANDIDATE if change != "wrong_parent" else audit.BASE]
            return " ".join(parents + ([audit.BASE] if change == "merge" else [])).encode()
        assert cmd == "show"
        path = args[0].split(":", 1)[1]
        if ((change == "comparator" and path.endswith("guard.py"))
                or (change == "reference" and path.endswith("baseline.json"))
                or (change == "manifest" and path.endswith("approvals.json"))):
            return b"changed"
        return (ROOT / path).read_bytes().replace(b"\r\n", b"\n")

    monkeypatch.setattr(audit, "git", fake_git)
    with pytest.raises(ValueError):
        audit.verify_checkout()


@pytest.mark.parametrize("change", ["unrelated_tree", "rename_clean_case", "frozen_input"])
def test_unchanged_cases_cannot_be_used_to_substitute_the_cohort(audit, frozen, other_reports, history, monkeypatch, change):
    reference = {**frozen, "cases": dict(frozen["cases"])}
    other = {**other_reports, "cases": dict(other_reports["cases"])}
    key = "bb_conflicting_opening_copies"
    if change == "unrelated_tree":
        monkeypatch.setattr(audit, "APP", "0" * 40)
    if change == "rename_clean_case":
        for report in (reference, other):
            report["cases"]["outside_activity"] = report["cases"].pop(key)
    if change == "frozen_input":
        reference["cases"][key] = {**reference["cases"][key], "input": {}}
    with pytest.raises(ValueError, match="identity"):
        audit._other_documents(reference, other, other, history)


@pytest.mark.parametrize("change", ["cases", "errors", "reason", "extra", "unsupported", "geometry"])
def test_all_source_diagnostics_are_required(audit, change):
    truth = {"cases": 90, "errors": [], "documented_corrections": [{"case": audit.CASE, "reason": audit.REASON}]}
    audit.check_truth(truth, [])
    if change == "cases":
        truth["cases"] = 0
    if change == "errors":
        truth["errors"].append("technical failure")
    if change == "reason":
        truth["documented_corrections"][0]["reason"] += "x"
    if change == "extra":
        truth["documented_corrections"].append({"case": "other", "reason": audit.REASON})
    if change == "geometry":
        truth["platform_geometry_differences"] = []
    with pytest.raises(ValueError, match="source"):
        audit.check_truth(truth, ["not supported"] if change == "unsupported" else [])


@pytest.mark.parametrize("position", range(4))
def test_aggregate_must_include_the_raw_failures_and_all_comparisons(audit, position):
    reports = [{"errors": [], "platform_geometry_differences": []} for _ in range(4)]
    reports[position]["errors"] = ["unexpected approval or refusal"]
    with pytest.raises(ValueError, match="comparison"):
        audit.check_comparisons(*reports)
