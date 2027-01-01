"""Local EXP-066A1 pre-H6 assessment. No release, approval or baseline-capture mode."""
import argparse
import hashlib
import io
import json
import math
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import check_pdf_compatibility as gate
import free_converter_guard as guard

ROOT = Path(__file__).resolve().parents[1]
BASE = "b2b329e5a778fb474a139db0d7e32df3c98842c2"
CANDIDATE = "4b88f270bc96f52df3c7070773b363eea929e2ba"
TREE = "6fcd10b172953120eaf4567b00ba48897ff3d88c"
BASE_APP = "dace81d73b114bd42061de1588fec5ebcc09a698"
APP = "56401374d4a4943cf67f075f5bb35eb05e90cc25"
FROZEN = "26d1b7b231daa09d69d68ee0fcfed515cef8ec4b"
FROZEN_CONTENT = "4c1d3fdaf472edadca5929718423dad9836fcefd43b9a0c54ac8478d04a61b2f"
SANTANDER_REFERENCE = "7ebbb558a5c2b36510d645827e3ee8b504ec93f32220e614dcd25d351963bb66"
CASE = "santander_partial"
REASON = "The partial statement header identifies September 2026 for both postings on page 2/17, independently of processing time."
INVENTORY = "5c4af2b6e7a4efe6c948b1a03efdd81acb68bffcbcc8c38e63df092232ba339f"
REJECTED = "b3431c736f77f3f0da218dbad3e12ce48022f0511f97e0ae605689204129ceae"
HISTORY = "05145499d2b55521279441ec9804f755564db84730ad642debea8ddf22e782b5"
INHERITED = "344bcc17230640cad568f4ce3b849d61a68dd5c1aacf08ff5285dd5e3c903f20"
MANIFEST = "b424ad03be151f30325be5d8d326ca691d38bc0bbf4837aa48a35bdf38359da1"
ORIGINAL = "515ff5900a1f6a01a132ac6cb8708914c7c6e0355511733dea35398e3533e51f"
CORRECTED = "c8bf53befb97149b766654d16c601ad1b107bd9604bf2baf0e90e76a05f40e4a"
# Both complete reports, including input conditions. Exclude only worker timings.
BASE_RESULTS = "65c42d4ddcabb589aa5005faac5b1f542f265a80fc0b25f67cc827b15b1a2e82"
CANDIDATE_RESULTS = "4282717cda6c4da4d69491115f790a90d5830b0d8973899a0aafd8f54ed2ba08"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(value):
    return sha(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def prepare(raw):
    """Use the qualified bytes, including the randomized synthetic password fixture."""
    require(sha(raw) == ORIGINAL, "Unqualified corpus")
    cases = json.loads(raw)
    case = next(c for c in cases if c["id"] == CASE)
    require("correction_reason" not in case, "Unexpected correction metadata")
    case["correction_reason"] = REASON
    require(sha(json.dumps(cases).encode()) == CORRECTED, "Unexpected metadata change")
    return cases


def santander(old, new, frozen, approvals):
    """Three directed comparisons. Never pass rejected changes as inherited approvals."""
    require(digest(approvals) == MANIFEST, "Changed historical authorizations or attempted approval replay")
    require(digest(frozen["cases"][CASE]["snapshot"]) == SANTANDER_REFERENCE, "Changed Santander reference")
    origin = {CASE: frozen["cases"][CASE]}
    baseline = {CASE: {"snapshot": old}}
    candidate = {CASE: {"snapshot": new}}
    rejected = guard.compare_snapshots(origin, baseline, approvals=approvals, reference_commit=FROZEN,
                                       candidate_app_tree=BASE_APP, allow_historical_approvals=True)
    strict = guard.compare_snapshots(baseline, candidate, approvals=approvals, reference_commit=BASE,
                                     candidate_app_tree=APP)
    historical = guard.compare_snapshots(origin, candidate, approvals=approvals, reference_commit=FROZEN,
                                         candidate_app_tree=APP)
    require(digest(rejected["differences"]) == REJECTED, "Unexpected base defect")
    changes = {"strict": strict["differences"], "frozen": historical["differences"]}
    record = dict(app=APP, base=BASE, frozen=FROZEN, changes=changes, base_app_tree=BASE_APP,
                  candidate=CANDIDATE, tree=TREE)
    require(digest(record) == INVENTORY, "Outside the authorized financial inventory")
    require(digest(new) == "3d3fa65feb15fef936b212f60ee661c9d7a3c4496f8d4e69d3cac5a56580ae3c",
            "Unexpected Santander content")
    for result, count in ((rejected, 17), (strict, 17), (historical, 1)):
        require(result["errors"] == [f"{CASE}: {count} unapproved characterization differences"]
                and not result["platform_geometry_differences"] and result["cases"] == 1,
                "Unexpected isolated diagnosis")
    return {"inventory_sha256": digest(record), "base_rejected": rejected["differences"], "pending": changes,
            "errors": [f"{scope}: {err}" for scope, comparison in (("strict", strict), ("frozen", historical))
                       for err in comparison["errors"]]}


def _other_documents(frozen, baseline, candidate, approvals):
    identity = dict(app=APP, base=BASE, frozen=FROZEN, base_app_tree=BASE_APP, candidate=CANDIDATE, tree=TREE)
    require(digest(identity) == "12863e742df427eb6257ac19e281b71d6f5152c8c5bc1edb152968e5a0011f81"
            and digest(approvals) == MANIFEST and digest(frozen) == FROZEN_CONTENT,
            "Unexpected validation identity, reference or manifest")

    def remaining(report):
        return {**report, "cases": {k: v for k, v in report["cases"].items() if k != CASE}}

    other = guard.compare_frozen_with_trusted_base(
        remaining(frozen), remaining(baseline), remaining(candidate), approvals=approvals,
        reference_commit=FROZEN, base_app_tree=BASE_APP, candidate_app_tree=APP,
    )
    entries = other["differences"]
    require(other["cases"] == 89 and not other["errors"] and not other["platform_geometry_differences"],
            "Unexpected change outside Santander")
    require(other["inherited_approval_count"] == 210 and digest(entries) == INHERITED,
            "Changed individual historical authorizations")
    require(digest([{k: v for k, v in row.items() if k != "inherited_approval"} for row in entries]) == HISTORY,
            "Changed historical content")
    return other


def check_report(report, platform, expected):
    require(set(report) == {"schema_version", "platform", "cases", "performance"}
            and report["platform"] == platform and type(report["schema_version"]) is int
            and report["schema_version"] == guard.SCHEMA_VERSION, "Unqualified report envelope")
    results = {k: {n: v for n, v in c.items() if n != "performance"} for k, c in report["cases"].items()}
    require(digest(results) == expected, "Unexpected input, result or comparison direction")
    for case in report["cases"].values():
        samples = case.get("performance")
        require(isinstance(samples, list) and len(samples) == 1, "Missing or repeated sample")
        sample = samples[0]
        fields = ("total_ms", "cpu_ms", "export_ms")
        require(set(sample) == {*fields, "artifact_bytes", "technical_failure", "rejected"}
                and sample["technical_failure"] is False and sample["rejected"] is (not case["success"])
                and type(sample["artifact_bytes"]) is int and sample["artifact_bytes"] >= 0
                and all(type(sample[k]) in (int, float) and math.isfinite(sample[k]) and sample[k] >= 0 for k in fields),
                "Inconsistent worker sample")
    measured = report["performance"]
    peak = measured["process_peak_rss_bytes"]
    summary = guard.performance_report(report["cases"], repeat=1, profile="offline-local")
    require(type(peak) is int and peak > 0
            and digest(measured) == digest({**summary, "process_peak_rss_bytes": peak}),
            "Inconsistent worker totals, failures or timeouts")


def check_comparisons(strict, original, contaminated, other):
    # Pin every diagnostic, geometry list, approval provenance and change in report order.
    require(digest([strict, original, contaminated, other]) ==
            "1b12296ea336958ee61677543b2896a84912de6c8abe0fb4ad544a8e62ca8d02",
            "Unexpected full comparison or diagnosis")


def check_truth(truth, checks):
    expected = {"cases": 90, "errors": [], "documented_corrections": [{"case": CASE, "reason": REASON}]}
    require(digest(truth) == digest(expected) and not checks, "Independent source check failed")


def assess(cases, baseline, candidate, frozen, approvals):
    require(sha(json.dumps(cases).encode()) == CORRECTED, "Invalid qualified inputs")
    require(digest(frozen) == FROZEN_CONTENT,
            "Changed frozen reference")
    require(digest(approvals) == MANIFEST, "Changed historical authorizations")
    for report, expected in ((baseline, BASE_RESULTS), (candidate, CANDIDATE_RESULTS)):
        check_report(report, frozen["platform"], expected)

    old, new = baseline["cases"], candidate["cases"]
    truth = gate.compare_reports(cases, old, new)
    checks = [error for case in cases for error in guard.source_checks(case, new[case["id"]])]
    check_truth(truth, checks)
    strict = guard.compare_snapshots(old, new, approvals=approvals, reference_commit=BASE, candidate_app_tree=APP)
    original = guard.compare_frozen_with_trusted_base(
        frozen, baseline, candidate, approvals=approvals, reference_commit=FROZEN,
        base_app_tree=BASE_APP, candidate_app_tree=APP,
    )
    contaminated = guard.compare_frozen_snapshots(
        frozen, baseline, approvals=approvals, reference_commit=FROZEN,
        candidate_app_tree=BASE_APP, allow_historical_approvals=True,
    )
    isolated = santander(old[CASE]["snapshot"], new[CASE]["snapshot"], frozen, approvals)
    other = _other_documents(frozen, baseline, candidate, approvals)
    check_comparisons(strict, original, contaminated, other)
    require(strict["differences"] == isolated["pending"]["strict"] and not original["inherited_approval_count"]
            and original["base_approval_errors"] == contaminated["errors"], "Inconsistent comparison scopes")
    return {"status": "blocked_pending_h6", "base": BASE, "candidate": CANDIDATE, "tree": TREE,
            "base_app_tree": BASE_APP, "candidate_app_tree": APP, "reference_commit": FROZEN,
            "original_corpus_sha256": ORIGINAL, "corpus_sha256": CORRECTED,
            "documents_sha256": digest([[c["id"], c["pdf"], c["ocr"]] for c in cases]),
            "expectations_sha256": digest([[c["id"], c["expected"]] for c in cases]),
            "source": truth, "strict": strict, "frozen": original, "base_comparison": contaminated,
            "other_documents": other, **isolated}


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT)


def verify_checkout():
    revs = git("rev-parse", BASE, f"{BASE}:backend/app", CANDIDATE, f"{CANDIDATE}^{{tree}}",
               f"{CANDIDATE}:backend/app", "HEAD:backend/app", "HEAD").decode().splitlines()
    require(revs[:-1] == [BASE, BASE_APP, CANDIDATE, TREE, APP, APP], "Unexpected Git identity")
    require(git("merge-base", BASE, CANDIDATE).decode().strip() == BASE
            and git("merge-base", CANDIDATE, "HEAD").decode().strip() == CANDIDATE, "Unrelated Git history")
    require(not git("status", "--porcelain", "--untracked-files=all"), "Dirty validation checkout")
    changed = set(git("diff", "--name-only", CANDIDATE, "HEAD").decode().splitlines())
    require(changed == {"scripts/exp066a1_validation.py", "backend/tests/test_exp066a1_validation.py"},
            "Only the isolated pre-H6 assessment and tests may differ")
    require(git("rev-list", "--parents", "-n", "1", "HEAD").decode().split() == [revs[-1], CANDIDATE],
            "Validation must be a direct, single-parent extension of the qualified revision")
    for path in changed:
        require((ROOT / path).read_bytes().replace(b"\r\n", b"\n") == git("show", f"HEAD:{path}"),
                f"Modified validation source: {path}")
    for path in ("scripts/check_pdf_compatibility.py", "scripts/free_converter_guard.py",
                 "backend/tests/fixtures/free_converter_document_baseline.json", "docs/transaction-document-approvals.json"):
        require((ROOT / path).read_bytes().replace(b"\r\n", b"\n") == git("show", f"{CANDIDATE}:{path}"),
                f"Modified source or reference: {path}")
    return revs[-1]


def run(corpus, output):
    head = verify_checkout()
    cases = prepare(corpus.read_bytes())
    manifest = ROOT / "docs/transaction-document-approvals.json"
    approvals = json.loads(manifest.read_bytes())
    frozen = json.loads(guard.FROZEN_BASELINE.read_bytes())
    require(digest(approvals) == MANIFEST, "Unexpected approvals")
    output.mkdir(parents=True, exist_ok=False)
    replay = output / "corpus.json"
    replay.write_bytes(json.dumps(cases).encode())
    hashes = {}
    with tempfile.TemporaryDirectory(prefix="gettdone-exp066a1-") as tmp:
        for side, revision in (("baseline", BASE), ("candidate", CANDIDATE)):
            # Execute each archived application, never a caller-selected checkout or saved report.
            source = Path(tmp) / side
            archive = git("archive", "--format=tar", revision, "backend/app")
            with tarfile.open(fileobj=io.BytesIO(archive)) as files:
                files.extractall(source, filter="data")
            report = output / f"{side}.json"
            subprocess.run([sys.executable, "-E", "-s", "-B", "-X", "utf8", str(ROOT / "scripts/check_pdf_compatibility.py"),
                            "--worker", str(source / "backend"), "--corpus", str(replay), "--report", str(report),
                            *(["--baseline-tree", BASE_APP] if side == "baseline" else [])],
                           cwd=ROOT, env={**os.environ, "AWS_EC2_METADATA_DISABLED": "true"}, check=True, timeout=180)
            hashes[side] = sha(report.read_bytes())
    require(sha(replay.read_bytes()) == CORRECTED and verify_checkout() == head, "Inputs changed during replay")
    reports = []
    for side, expected in hashes.items():
        raw = (output / f"{side}.json").read_bytes()
        require(sha(raw) == expected, "Worker report changed during replay")
        reports.append(json.loads(raw))
    result = assess(cases, *reports, frozen, approvals)
    result["worker_sha256"] = hashes
    result["validation_commit"] = head
    (output / "comparison.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("status", "inventory_sha256", "errors")}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        run(args.corpus.resolve(), args.output_dir.resolve())
    except (ValueError, OSError, subprocess.SubprocessError, AttributeError, KeyError, TypeError, IndexError) as exc:
        print(f"EXP-066A1 blocked: {exc}", file=sys.stderr)
        return 2
    return 1  # The inventory cannot grant either financial approval.


if __name__ == "__main__":
    sys.exit(main())
