"""One H6 decision for the contaminated EXP-066A1 base. No caller-defined exceptions."""
import base64
import json
import re
import sys
from copy import deepcopy

import exp066a1_validation as audit
import free_converter_guard as guard
from exp066a1_validation import digest, require

VALIDATION = "b76804d425dcdafb3ce72ba4c14aba121963ad29"
VALIDATION_TREE = "898ac4b11857cc44566f89e3bc4cebaeb215aa13"
MANIFEST = "9e72d5b0e562078d4d719d09352d98684e243d2b3e9ef2b07c9e045a0e0378e8"
COMPARISONS = "da3e49655e9027b8c074a5bb93782f1c256d4ca98cfd3490772ad295a955e2d4"
PASSWORD_FIXTURE = "backend/tests/fixtures/exp066a1_password.b64"
PATHS = {
    PASSWORD_FIXTURE, "backend/tests/test_exp066a1_h6.py", "docs/exp066a1-h6.md",
    "docs/transaction-document-approvals.json", "scripts/check_pdf_compatibility.py",
    "scripts/free_converter_guard.py", "scripts/exp066a1_h6.py",
}


# Protect the official comparator and its invocation, not just their filenames.
HARNESS = {"scripts/free_converter_guard.py": "f58d0bea678e493886488cd4e5e897ed513e8b6a",
           "scripts/check_pdf_compatibility.py": "51c59fb8a44676f0a084b9d73ab1d76cfd3a244e"}


def is_scope(base, app):
    return base == audit.BASE and app == audit.APP


def ordinary_approvals(approvals):
    # Later PRs keep the original F2 provenance for the identical historical OFX.
    return [entry for entry in approvals if entry.get("approval_reference") != "docs/exp066a1-h6.md#aceite-h6"]


def verify_checkout(base, base_app, head, app):
    require((base, base_app, app) == (audit.BASE, audit.BASE_APP, audit.APP), "Wrong H6 direction")
    revisions = audit.git("rev-parse", "HEAD", "HEAD:backend/app", f"{base}:backend/app",
                          f"{VALIDATION}^{{tree}}", f"{VALIDATION}^", f"{audit.CANDIDATE}^{{tree}}",
                          f"{audit.CANDIDATE}:backend/app").decode().splitlines()
    require(revisions == [head, app, base_app, VALIDATION_TREE, audit.CANDIDATE, audit.TREE, app]
            and audit.git("merge-base", base, audit.CANDIDATE).decode().strip() == base
            and audit.git("merge-base", VALIDATION, head).decode().strip() == VALIDATION,
            "Unqualified Git lineage or tree")
    require(set(audit.git("diff", "--no-renames", "--name-only", VALIDATION, head).decode().splitlines()) == PATHS,
            "Unrelated changes after validation")
    require(not audit.git("status", "--porcelain", "--untracked-files=all", "--",
                          "backend/app", "backend/tests", "scripts", "docs"),
            "Modified qualification inputs")
    for path, blob in HARNESS.items():
        require(audit.git("rev-parse", f"{head}:{path}").decode().strip() == blob, "Changed official harness")
    check_authorizations(json.loads(audit.git("show", f"{head}:docs/transaction-document-approvals.json")))
    for path in PATHS | {"scripts/exp066a1_validation.py"}:
        require((audit.ROOT / path).read_bytes().replace(b"\r\n", b"\n") == audit.git("show", f"{head}:{path}"),
                f"Uncommitted H6 input: {path}")


def check_authorizations(approvals):
    require(digest(approvals) == MANIFEST and digest(approvals[:40]) == audit.MANIFEST,
            "Missing or changed H6 decision or historical approval")
    direct, frozen = approvals[40:]
    record = dict(app=audit.APP, base=audit.BASE, base_app_tree=audit.BASE_APP, candidate=audit.CANDIDATE,
                  tree=audit.TREE, frozen=audit.FROZEN,
                  changes=dict(strict=direct["differences"], frozen=frozen["differences"]))
    require(digest(record) == audit.INVENTORY, "Unexpected financial inventory")


def qualified_password_pdf():
    # The normal generator randomizes this synthetic PDF. Reuse the exact qualified input.
    return base64.b64decode((audit.ROOT / PASSWORD_FIXTURE).read_bytes().strip(), validate=True)


def check_corpus(cases):
    raw = json.dumps(cases).encode()
    require(audit.sha(raw) == audit.CORRECTED, "Unqualified documents or expectations")
    original = json.loads(raw)
    next(c for c in original if c["id"] == audit.CASE).pop("correction_reason")
    require(audit.prepare(json.dumps(original).encode()) == json.loads(raw), "Invalid correction metadata")


def check_worker(report, comparison, expected):
    # Only the official cross-OS comparator can designate a glyph as equivalent.
    # Reverse these coordinates on a private copy solely for the Windows report hash.
    # Both real reports and the strict same-OS comparison stay untouched.
    projection = deepcopy(report)
    for change in comparison["platform_geometry_differences"]:
        require(report["platform"] in {"linux", "darwin"}
                and guard._SOURCE_GEOMETRY_PATH.fullmatch(change["path"])
                and abs(change["after"] - change["before"]) <= guard.PLATFORM_GEOMETRY_TOLERANCE,
                "Unexpected geometry diagnostic")
        row, index, region, field = re.findall(r"\w+", change["path"].replace("source_regions", ""))
        target = projection["cases"][change["case"]]["snapshot"][row][int(index)]["source_regions"][int(region)]
        require(digest(target[field]) == digest(change["after"]), "Stale geometry diagnostic")
        target[field] = change["before"]
    audit.check_report(projection, sys.platform, expected)


def reconcile(frozen, baseline, candidate, approvals, strict, raw):
    """Retain the full failed comparison. Restore only the individually proven 89-document history."""
    check_authorizations(approvals)
    require(digest(frozen) == audit.FROZEN_CONTENT, "Changed frozen reference")
    contaminated = guard.compare_frozen_snapshots(
        frozen, baseline, approvals=approvals, reference_commit=audit.FROZEN,
        candidate_app_tree=audit.BASE_APP, allow_historical_approvals=True,
    )
    rejected = [row for row in contaminated["differences"] if "approval" not in row]
    require(digest(rejected) == audit.REJECTED, "Unexpected base defects")

    def remaining(report):
        return {**report, "cases": {k: v for k, v in report["cases"].items() if k != audit.CASE}}

    other = guard.compare_frozen_with_trusted_base(
        remaining(frozen), remaining(baseline), remaining(candidate), approvals=approvals[:40],
        reference_commit=audit.FROZEN, base_app_tree=audit.BASE_APP, candidate_app_tree=audit.APP,
    )
    require(not other["errors"] and digest(other["differences"]) == audit.INHERITED,
            "Changed historical differences or authority")
    inherited = [{"difference": {k: v for k, v in item.items() if k != "inherited_approval"},
                  "approval": item["inherited_approval"]} for item in other["differences"]]
    final = guard.compare_frozen_snapshots(
        frozen, candidate, approvals=approvals, reference_commit=audit.FROZEN,
        candidate_app_tree=audit.APP, inherited_approved_differences=inherited,
    )
    geometry = "platform_geometry_differences"
    require(not strict[geometry] and contaminated[geometry] == raw[geometry] == final[geometry]
            and other[geometry] == [d for d in final[geometry] if d["case"] != audit.CASE],
            "Inconsistent platform comparison")
    # Include all errors, ordered changes, provenance and counts, even the failed raw diagnosis.
    require(digest([{k: v for k, v in result.items() if k != geometry}
                    for result in (strict, raw, contaminated, other, final)]) == COMPARISONS,
            "Unexpected official comparison or diagnostic")
    return {**final, "inherited_approval_count": len(inherited), "base_approval_errors": contaminated["errors"],
            "exp066a1": {"original": raw, "base_rejected": rejected, "inventory_sha256": audit.INVENTORY,
                         "validation_commit": VALIDATION, "history_sha256": audit.INHERITED}}


def apply(summary, frozen, baseline, candidate, approvals):
    verify_checkout(summary["baseline_commit"], summary["base_app_tree"],
                    summary["candidate_commit"], summary["candidate_app_tree"])
    require(summary["corpus_sha256"] == audit.CORRECTED, "Changed worker corpus")
    audit.check_truth({key: summary[key] for key in ("cases", "errors", "documented_corrections")}, [])
    resolved = reconcile(frozen, baseline, candidate, approvals, summary["strict"], summary["frozen"])
    check_worker(baseline, resolved, audit.BASE_RESULTS)
    check_worker(candidate, resolved, audit.CANDIDATE_RESULTS)
    summary["frozen"] = resolved
    summary["exp066a1_h6"] = {"inventory_sha256": audit.INVENTORY, "base_rejected": 17, "direct": 17,
                              "frozen": 1, "inherited": resolved["inherited_approval_count"]}
