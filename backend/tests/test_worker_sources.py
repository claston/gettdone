import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def sources():
    return runpy.run_path(str(ROOT / "scripts/worker_sources.py"))


@pytest.fixture
def app(tmp_path):
    (tmp_path / "Dockerfile.lambda").write_text(
        "".join(f"COPY backend/app/{name} /var/task/app/{name}\n"
                for name in ("__init__.py", "workers", "application", "adapters", "core")))
    (tmp_path / "Dockerfile.lambda.dockerignore").write_text(
        "**\n!backend/app/__init__.py\n!backend/app/workers/**\n!backend/app/application/**\n!backend/app/adapters/**\n"
        "!backend/app/core/**\nbackend/app/core/web/**\nbackend/app/core/old.py\n**/__pycache__/\n")
    root = tmp_path / "backend/app"
    for name in ("workers/worker_image_contract.py", "workers/conversion_lambda.py", "workers/ai_recovery_lambda.py",
                 "application/default_conversion_pipeline.py", "application/canonical_pro.py", "adapters/conversion/access.py",
                 "adapters/conversion/canonical_movements.py", "adapters/conversion/pro_fiscal_runtime.py"):
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text("pass")
    for name in ("__init__.py", "core/included.py", "core/web/block.py", "core/old.py", "http.py", "core/__pycache__/file.py"):
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text("pass" if name in ("__init__.py", "core/included.py") else "x.bind()", encoding="utf-8")
    return root


def test_preflight_uses_original_rule_only_for_packaged_files(app, tmp_path):
    check = sources()["check"]
    proof = check(tmp_path)
    assert proof["source_files"] == 10
    (app / "core/included.py").write_text("cells.bind(row)")
    with pytest.raises(RuntimeError, match="requires review"):
        check(tmp_path)
    (app / "core/included.py").write_text("sock.listen()")
    with pytest.raises(RuntimeError, match="requires review"):
        check(tmp_path)


def test_image_proof_checks_paths_bytes_and_count(app, tmp_path):
    check = sources()["check"]
    proof = check(tmp_path)
    check(tmp_path, proof)
    for wrong in ({}, proof | {"source_files": 3}, proof | {"source_sha256": "0" * 64}):
        with pytest.raises(ValueError):
            check(tmp_path, wrong)
    path = app / "core/included.py"
    path.write_text("pass\n")
    with pytest.raises(ValueError):
        check(tmp_path, proof)
    path.write_text("pass")
    path.rename(path.with_name("renamed.py"))
    with pytest.raises(ValueError):
        check(tmp_path, proof)


@pytest.mark.parametrize("filename, line", [
    ("Dockerfile.lambda", "COPY backend/app/application /var/task/app/application\n"),
    ("Dockerfile.lambda.dockerignore", "!backend/app/workers/**\n"),
])
def test_partial_bootstrap_does_not_pass(app, tmp_path, filename, line):
    path = tmp_path / filename
    path.write_text(path.read_text().replace(line, ""))
    with pytest.raises(ValueError, match="bootstrap"):
        sources()["check"](tmp_path)


def test_individual_handler_cannot_be_excluded(app, tmp_path):
    with (tmp_path / "Dockerfile.lambda.dockerignore").open("a") as ignore:
        ignore.write("backend/app/workers/ai_recovery_lambda.py\n")
    with pytest.raises(ValueError, match="ai_recovery_lambda"):
        sources()["check"](tmp_path)


def test_unrecognized_rules_or_empty_package_do_not_pass(app, tmp_path):
    check = sources()["check"]
    ignore = tmp_path / "Dockerfile.lambda.dockerignore"
    for rule in ("**\n!backend/app/*/bad?.py\n", "**\n"):
        ignore.write_text(rule)
        with pytest.raises(ValueError):
            check(tmp_path)
    (tmp_path / "Dockerfile.lambda").write_text("COPY backend/app/core /var/task/app/other\n")
    with pytest.raises(ValueError):
        check(tmp_path)


def test_real_manifest_matches_packaging_boundaries_and_image_step():
    module = sources()
    files = module["packaged"](ROOT)
    app = ROOT / "backend/app"
    assert app / "__init__.py" in files
    assert app / "workers/conversion_lambda.py" in files
    assert app / "application/admin_dashboard_service.py" not in files
    assert app / "main.py" not in files
    assert not any("access_control" in path.parts for path in files)
    workflow = (ROOT / ".github/workflows/worker-debian-candidate.yml").read_text(encoding="utf-8")
    assert "worker_sources.py --compare artifacts/openssl-runtime.json" in workflow
