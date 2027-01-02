"""PR validation must cover both sides of renames and the exact merge revision."""
import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"


def scope():
    return runpy.run_path(str(ROOT / "scripts/ci_scope.py"))


@pytest.mark.parametrize(("path", "expected"), [
    ("backend/app/example.py", {"api", "worker"}),
    ("backend/tests/sub/test_example.py", {"api", "worker"}),
    ("backend/requirements-worker.txt", {"api", "worker"}),
    ("backend/requirements.txt", {"api"}),
    ("Dockerfile", {"api"}),
    ("Dockerfile.lambda.debian", {"worker"}),
    (".dockerignore", {"api"}),
    ("frontend/odd\nfile", {"api"}),
    ("marketing/templates/ofx-content-series/page", {"api"}),
    (".github/worker-vulnerability-exceptions.json", {"worker"}),
    (".github/workflows/deploy-worker-ecr.yml", {"worker"}),
    ("scripts/check_api_image.py", {"worker", "api"}),
    ("scripts/check_worker_openssl.py", {"worker"}),
    ("scripts/worker_exception_deadlines.py", {"worker"}),
    ("scripts/verify_worker_release_gates.py", {"worker"}),
    ("scripts/smoke_api_http.py", {"api"}),
    ("scripts/build_receita_worker.py", {"shadow"}),
    ("receita-worker/src/test", {"shadow"}),
    ("scripts/verify_classification_shadow_release.py", {"shadow"}),
    ("infra/classification-shadow-bootstrap.yaml", {"shadow"}),
    (".github/workflows/deploy-classification-shadow.yml", {"shadow"}),
    ("docs/guide.md", set()),
])
def test_select(path, expected):
    assert scope()["select"](["docs/file"] * 301 + [path]) == expected


def test_diff_is_bound_to_event_parents_and_includes_deletions():
    base, head, merge = "b" * 40, "c" * 40, "d" * 40
    calls = []

    def git(*args):
        calls.append(args)
        if args[0] == "rev-list":
            return f"{merge} {base} {head}\n"
        assert "--no-renames" in args and "-z" in args
        if f"{base}..{merge}" in args:
            return "Dockerfile\x00"
        return "backend/app/deleted.py\x00docs/new.md\x00"

    changed = scope()["changed"]
    assert changed(base, head, merge, git) == {"backend/app/deleted.py", "docs/new.md", "Dockerfile"}
    assert any(f"{base}...{head}" in call for call in calls)
    with pytest.raises(ValueError):
        changed(base, "e" * 40, merge, git)
    with pytest.raises(ValueError):
        changed(base, head, "a" * 40, git)


def test_required_context_cannot_be_supplied_by_a_development_push():
    ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    assert "github.event_name == 'pull_request' && github.base_ref == 'main' && 'lint-and-tests' || 'pro-quality'" in ci
    assert "github.event_name == 'push' && github.ref == 'refs/heads/main' && 'lint-and-tests' || 'backend-tests'" in ci
    assert "cancel-in-progress" not in ci and "continue-on-error" not in ci
    assert 'pytest -m "not pdf_golden" -q -n 4 --dist=worksteal' in ci
    assert "pytest -m pdf_golden -q" in ci
    assert "test_canonical_movements_postgres.py" in ci
    assert 'ci_test_evidence.py "$RUNNER_TEMP/general.xml" test_h3_finance test_movement_conservation test_ofx_identity' in ci
    assert 'ci_test_evidence.py "$RUNNER_TEMP/golden.xml"' in ci
    assert 'ci_test_evidence.py "$RUNNER_TEMP/postgres.xml"' in ci
    assert "check_pdf_compatibility.py" in ci and "check_review_compatibility.py" in ci
    assert "github.event.pull_request.base.sha" in ci and "github.event.before" in ci
    assert 'test "$(git rev-parse HEAD)" = "$GITHUB_SHA"' in ci
    assert ci.count('baseline_ref="origin/main"') == 1
    assert "Missing comparison base" in ci and "GITHUB_STEP_SUMMARY" in ci
    for key, file in [("api", "api-image"), ("worker", "worker-debian-candidate"), ("shadow", "classification-shadow")]:
        assert f"uses: ./.github/workflows/{file}.yml" in ci
        assert f"needs.scope.outputs.{key} == 'true'" in ci
        called = (WORKFLOWS / f"{file}.yml").read_text(encoding="utf-8")
        assert "workflow_call:" in called and "validated:" in called
        assert "steps.completed.outputs.validated" in called and 'echo "validated=success"' in called
        assert "continue-on-error" not in called
        assert "pull_request:" not in called or "branches-ignore: [main]" in called
    assert "analyze:" in (WORKFLOWS / "codeql.yml").read_text(encoding="utf-8")
