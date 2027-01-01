"""Exercise the actual H6 integration, without relying on a local lab or Git network access."""
import json
from copy import deepcopy
from pathlib import Path

import pytest

from tests import test_exp066a1_validation as pre_h6

audit = pre_h6.audit
frozen = pre_h6.frozen
history = pre_h6.history
other_reports = pre_h6.other_reports
pair = pre_h6.pair

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.pdf_acceptance


@pytest.fixture(scope="module")
def h6():
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(ROOT / "scripts"))
        import exp066a1_h6

        yield exp066a1_h6


@pytest.fixture(scope="module")
def approvals():
    return json.loads((ROOT / "docs/transaction-document-approvals.json").read_bytes())


def test_two_specific_approvals_bound_to_original_inventory(h6, approvals):
    a = h6.audit
    groups = approvals[40:42]
    assert len(groups) == 2
    assert a.digest(approvals[:40]) == a.MANIFEST
    assert [g["reference_commit"] for g in groups] == [a.BASE, a.FROZEN]
    assert all(g["candidate_app_tree"] == a.APP and g["approved_by"] and g["reason"]
               and g["approval_reference"] == "docs/exp066a1-h6.md#aceite-h6" for g in groups)
    assert [len(g["differences"]) for g in groups] == [17, 1]
    assert all(row["case"] == "santander_partial" and "2027" not in row["after"]
               for group in groups for row in group["differences"])
    assert all(g["candidate_app_tree"] != a.BASE_APP for g in groups)
    direct, frozen = [g["differences"] for g in groups]
    assert a.digest(direct) == "7dbadb2dae1ad6aedd182e97a3efe3a2004fec6303d561cc809289a16d5a5ca1"
    assert a.digest(frozen) == "6769a821349a3eafbf075a87c93a5e282e2381fceeee6bc061310b4a60ef92dc"
    assert a.digest(dict(app=a.APP, base=a.BASE, base_app_tree=a.BASE_APP, candidate=a.CANDIDATE,
                         tree=a.TREE, frozen=a.FROZEN, changes=dict(strict=direct, frozen=frozen))) == a.INVENTORY
    assert direct[2]["after"] == frozen[0]["after"]
    assert direct[2]["before"] != frozen[0]["before"]
    assert not any(g["candidate_app_tree"] == a.APP for g in approvals[:40])


@pytest.mark.parametrize("mutation", ["no_direct", "no_frozen", "former_f2", "duplicate", "new_case",
                                      "sign", "cent", "date", "fitid", "other_owner", "ref", "tree",
                                      "missing_history", "reordered", "copy_to_base", "scope"])
def test_approval_replay_or_mutation_is_blocked(h6, approvals, mutation):
    groups = deepcopy(approvals[:42])
    direct, frozen = groups[40:42]
    if mutation == "no_direct":
        groups.pop(40)
    if mutation == "no_frozen":
        groups.pop()
    if mutation == "former_f2":
        groups[41] = deepcopy(groups[16])
    if mutation == "duplicate":
        groups.append(deepcopy(frozen))
    if mutation == "new_case":
        direct["differences"][1]["case"] = "another_statement"
    if mutation in ("cent", "sign", "date", "fitid"):
        before, after = {"cent": ("50.00", "50.01"), "sign": ("-20.00", "20.00"),
                         "date": ("20260902", "20270902"), "fitid": ("<FITID>80d9", "<FITID>80d8")}[mutation]
        for item in (direct["differences"][2], frozen["differences"][0]):
            assert before in item["after"]
            item["after"] = item["after"].replace(before, after)
    if mutation == "other_owner":
        direct["approved_by"] = "someone else"
    if mutation == "ref":
        frozen["reference_commit"] = h6.audit.BASE
    if mutation == "tree":
        direct["candidate_app_tree"] = "0" * 40
    if mutation == "missing_history":
        groups.pop(16)
    if mutation == "reordered":
        direct["differences"].reverse()
    if mutation == "copy_to_base":
        groups.append({**frozen, "candidate_app_tree": h6.audit.BASE_APP})
    if mutation == "scope":
        direct["difference"] = groups[4]["differences"][0]
    with pytest.raises(ValueError):
        h6.check_authorizations(groups)


def test_qualified_corpus_and_justification_are_exact(h6):
    raw = h6.qualified_password_pdf()
    assert h6.audit.sha(raw) == "a660ed6eaddb5fa4f153e85042bd6b86bca05066e8cd91ec3bdc31062d09a35e"
    cases = h6.audit.gate.make_corpus() + h6.guard.extra_cases(password_pdf=raw)
    h6.check_corpus(cases)
    assert len(cases) == 90
    for target in ("expected", "pdf", "ocr", "correction_reason"):
        altered = deepcopy(cases)
        case = next(c for c in altered if c["id"] == ("santander_partial" if target != "pdf" else "free_password_protected"))
        case[target] = "tampered"
        with pytest.raises(ValueError):
            h6.check_corpus(altered)


@pytest.fixture()
def workers(h6, other_reports, pair):
    baseline, candidate = deepcopy(other_reports), deepcopy(other_reports)
    for report, snapshot in zip((baseline, candidate), pair):
        report["cases"][h6.audit.CASE]["snapshot"] = snapshot
    return baseline, candidate


def official(h6, reference, workers, manifest):
    old, new = workers
    a = h6.audit
    strict = h6.guard.compare_snapshots(old["cases"], new["cases"], approvals=manifest,
                                        reference_commit=a.BASE, candidate_app_tree=a.APP)
    raw = h6.guard.compare_frozen_with_trusted_base(
        reference, old, new, approvals=manifest, reference_commit=a.FROZEN,
        base_app_tree=a.BASE_APP, candidate_app_tree=a.APP)
    return strict, raw


def test_rejected_base_is_visible_and_only_210_original_links_return(h6, approvals, workers, frozen):
    groups = approvals[:42]
    strict, raw = official(h6, frozen, workers, groups)
    result = h6.reconcile(frozen, *workers, groups, strict, raw)
    assert result["cases"] == strict["cases"] == raw["cases"] == 90
    assert not result["errors"] and not strict["errors"]
    assert len(raw["errors"]) == 60 and raw["inherited_approval_count"] == 0
    assert result["exp066a1"]["original"] == raw
    assert len(result["exp066a1"]["base_rejected"]) == 17
    assert result["base_approval_errors"] == raw["base_approval_errors"]
    assert result["inherited_approval_count"] == 210
    assert h6.digest([r for r in result["differences"] if "inherited_approval" in r]) == h6.audit.INHERITED
    assert [r["case"] for r in result["differences"] if "approval" in r] == [h6.audit.CASE]
    assert len(strict["differences"]) == 17
    for row in strict["differences"] + [r for r in result["differences"] if "approval" in r]:
        assert row["approval"]["approval_reference"] == "docs/exp066a1-h6.md#aceite-h6"


@pytest.mark.parametrize("mutation", ["same_2027", "reversed", "no_rejection", "other", "both", "missing",
                                      "removed_row", "new_row", "cent", "sign", "date", "fitid", "technical",
                                      "frozen_changed", "raw_error", "silent_base", "extra_geometry", "no_direct",
                                      "different_authority", "extra_case", "replayed_group", "swapped_links"])
def test_actual_comparisons_fail_closed(h6, workers, approvals, frozen, mutation):
    a = h6.audit
    groups = deepcopy(approvals[:42])
    old, new = workers
    target = new["cases"][a.CASE]["snapshot"]
    unrelated = next(k for k in new["cases"] if k != a.CASE)
    if mutation == "same_2027":
        new["cases"][a.CASE] = deepcopy(old["cases"][a.CASE])
    if mutation == "reversed":
        workers = new, old
    if mutation == "no_rejection":
        old["cases"][a.CASE] = deepcopy(new["cases"][a.CASE])
    if mutation in {"other", "both"}:
        new["cases"][unrelated]["snapshot"]["unexpected"] = 0
        if mutation == "both":
            old["cases"][unrelated]["snapshot"]["unexpected"] = 0
    if mutation == "missing":
        new["cases"].pop(unrelated)
    if mutation == "extra_case":
        new["cases"]["new"] = deepcopy(new["cases"][unrelated])
    if mutation == "removed_row":
        target["rows"].pop()
    if mutation == "new_row":
        target["canonical"].append(deepcopy(target["canonical"][0]))
    if mutation in {"cent", "sign", "date", "fitid"}:
        before, after = {"cent": ("50.00", "50.01"), "sign": ("-20.00", "20.00"),
                         "date": ("20260901", "20270901"), "fitid": ("<FITID>80d9", "<FITID>80dc")}[mutation]
        ofx = target["artifacts"]["converted.ofx"]
        assert before in ofx
        target["artifacts"]["converted.ofx"] = ofx.replace(before, after)
    if mutation == "technical":
        old["cases"][unrelated]["technical_failure"] = True
    if mutation == "frozen_changed":
        frozen = deepcopy(frozen)
        frozen["cases"][unrelated]["snapshot"]["extra"] = True
    if mutation == "replayed_group":
        groups[41] = deepcopy(groups[16])
    strict, raw = official(h6, frozen, workers, groups)
    if mutation == "raw_error":
        raw["errors"].append("technical failure")
    if mutation == "silent_base":
        raw["base_approval_errors"].clear()
    if mutation == "extra_geometry":
        raw["platform_geometry_differences"].append({})
    if mutation == "no_direct":
        strict["differences"].clear()
    if mutation == "different_authority":
        strict["differences"][0]["approval"]["approved_by"] = "historical"
    if mutation == "swapped_links":
        groups[0], groups[1] = groups[1], groups[0]
    with pytest.raises(ValueError):
        h6.reconcile(frozen, *workers, groups, strict, raw)


@pytest.mark.parametrize("mutation", ["base", "base_app", "app", "head", "validator", "parent", "lineage",
                                      "other_path", "dirty", "worktree", "new_manifest", "guard", "exact"])
def test_checkout_is_bound_to_qualified_history(h6, mutation, monkeypatch, approvals):
    a = h6.audit
    head = "a" * 40
    altered = "b" * 40
    args = [a.BASE, a.BASE_APP, head, a.APP]
    if mutation in {"base", "base_app", "head", "app"}:
        args[["base", "base_app", "head", "app"].index(mutation)] = altered

    def git(*cmd):
        if cmd[0] == "rev-parse" and len(cmd) == 2:
            return (altered if mutation == "guard" else h6.HARNESS[cmd[1].split(":", 1)[1]]).encode()
        if cmd[0] == "rev-parse":
            return "\n".join([head, a.APP, a.BASE_APP, altered if mutation == "validator" else h6.VALIDATION_TREE,
                              altered if mutation == "parent" else a.CANDIDATE, a.TREE, a.APP]).encode()
        if cmd[0] == "merge-base":
            return (altered if mutation == "lineage" else cmd[1]).encode()
        if cmd[0] == "diff":
            return "\n".join(sorted(h6.PATHS | ({"another.py"} if mutation == "other_path" else set()))).encode()
        if cmd[0] == "status":
            return b" M scripts/exp066a1_h6.py" if mutation == "dirty" else b""
        assert cmd[0] == "show"
        if cmd[1].endswith(":docs/transaction-document-approvals.json"):
            groups = approvals[:42] + ([{}] if mutation == "new_manifest" else [])
            return json.dumps(groups).encode()
        if mutation == "worktree":
            return b"unexpected bytes"
        return (ROOT / cmd[1].split(":", 1)[1]).read_bytes().replace(b"\r\n", b"\n")

    monkeypatch.setattr(a, "git", git)
    read_bytes = Path.read_bytes

    def read_at_h6(path):
        if path == ROOT / "docs/transaction-document-approvals.json":
            return json.dumps(approvals[:42]).encode()
        return read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", read_at_h6)
    if mutation == "exact":
        h6.verify_checkout(*args)
    else:
        with pytest.raises(ValueError):
            h6.verify_checkout(*args)


@pytest.mark.parametrize("base,app", [("another", "same"), ("same", "another"), ("another", "another")])
def test_later_comparisons_cannot_use_either_h6_record(h6, approvals, base, app):
    later = {"approval_reference": "docs/future.md"}
    groups = h6.ordinary_approvals(approvals[:42] + [later])
    assert groups == approvals[:40] + [later]
    a = h6.audit
    assert not h6.is_scope(a.BASE if base == "same" else "another", a.APP if app == "same" else "another")
    assert h6.is_scope(a.BASE, a.APP)


def test_next_pr_uses_the_original_f2_history(h6, approvals, frozen, workers):
    a = h6.audit
    _, good = workers
    result = h6.guard.compare_frozen_with_trusted_base(
        frozen, good, good, approvals=h6.ordinary_approvals(approvals[:42]),
        reference_commit=a.FROZEN, base_app_tree=a.APP, candidate_app_tree="a" * 40)
    assert not result["errors"]
    item, = (row for row in result["differences"] if row["case"] == a.CASE)
    assert item["inherited_approval"]["approval_reference"] == approvals[16]["approval_reference"]
    assert item["inherited_approval"]["approved_app_tree"] == approvals[16]["candidate_app_tree"]


@pytest.mark.parametrize("mutation", ["missing_source", "technical", "new_corpus", "changed_report", "pass"])
def test_official_summary_changes_only_after_all_checks(h6, workers, approvals, frozen, mutation, monkeypatch):
    a = h6.audit
    groups = approvals[:42]
    strict, raw = official(h6, frozen, workers, groups)
    summary = dict(cases=90, baseline_commit=a.BASE, candidate_commit="a" * 40, base_app_tree=a.BASE_APP,
                   candidate_app_tree=a.APP, corpus_sha256=a.CORRECTED, errors=[], strict=strict, frozen=raw,
                   documented_corrections=[{"case": a.CASE, "reason": a.REASON}])
    checked = []

    def check_report(report, platform, expected):
        checked.append(expected)
        if mutation == "changed_report" and expected == a.CANDIDATE_RESULTS:
            raise ValueError("Post-comparison mutation")

    monkeypatch.setattr(h6, "verify_checkout", lambda *args: checked.append(args))
    monkeypatch.setattr(a, "check_report", check_report)
    if mutation == "missing_source":
        summary["documented_corrections"] = []
    if mutation == "technical":
        summary["errors"].append("unrelated source error")
    if mutation == "new_corpus":
        summary["corpus_sha256"] = a.ORIGINAL
    if mutation == "pass":
        h6.apply(summary, frozen, *workers, groups)
        assert not summary["frozen"]["errors"] and summary["exp066a1_h6"]["inventory_sha256"] == a.INVENTORY
        assert checked == [(a.BASE, a.BASE_APP, "a" * 40, a.APP), a.BASE_RESULTS, a.CANDIDATE_RESULTS]
    else:
        with pytest.raises(ValueError):
            h6.apply(summary, frozen, *workers, groups)
        assert summary["frozen"] is raw and raw["errors"]
        assert "exp066a1_h6" not in summary


@pytest.mark.parametrize("mutation", ["single", "magnitude", "field", "different_os", "permitted"])
def test_geometry_is_projected_only_on_an_independent_copy(h6, monkeypatch, mutation):
    path = "$.rows[0].source_regions[0].left"
    report = {"platform": "linux", "cases": {"x": {"snapshot": {"rows": [{"source_regions": [{"left": 0.4}]}]}}}}
    before = deepcopy(report)
    change = dict(path=path, case="x", before=0.40001, after=0.4)
    if mutation == "single":
        change["after"] = 0.40002
    if mutation == "magnitude":
        change["before"] = 0.402
    if mutation == "field":
        change["path"] = "$.rows[0].amount"
    if mutation == "different_os":
        report["platform"] = "win32"
    comparison = {"platform_geometry_differences": [change]}
    seen = []
    monkeypatch.setattr(h6.audit, "check_report", lambda copy, *args: seen.append(copy))
    if mutation == "permitted":
        h6.check_worker(report, comparison, "digest")
        assert report == before
        assert seen[0]["cases"]["x"]["snapshot"]["rows"][0]["source_regions"][0]["left"] == 0.40001
    else:
        with pytest.raises(ValueError):
            h6.check_worker(report, comparison, "digest")
        assert not seen
