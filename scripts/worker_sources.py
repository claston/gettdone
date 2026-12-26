"""Preview the canonical worker's application sources and check the built inventory."""
import argparse
import json
import re
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKER = runpy.run_path(str(Path(__file__).with_name("check_worker_openssl.py")))


def packaged(root):
    """Support only the current literal COPY and Docker ignore rules. Refuse drift."""
    copies = []
    for line in (root / "Dockerfile.lambda").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or not re.match(r"(?i)(COPY|ADD)\s", line):
            continue
        if line.startswith(("COPY --from=build ", "COPY scripts/", "COPY backend/requirements-worker.txt ")):
            if "/var/task/app" not in line:
                continue
        match = re.fullmatch(r"COPY backend/app/([\w.-]+) /var/task/app/\1", line)
        if not match or match[1] in (".", ".."):
            raise ValueError(f"Unsupported worker copy: {line}")
        copies.append(root / "backend/app" / match[1])

    rules = []
    for line in (root / "Dockerfile.lambda.dockerignore").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line in {"**/*.pyc", "**/*.pyo", "**/__pycache__/"}:
            continue
        include = line.startswith("!")
        name = line.removeprefix("!")
        if name != "**" and not re.fullmatch(r"[\w./-]+(?:\*\*)?", name):
            raise ValueError(f"Unsupported worker ignore rule: {line}")
        rules.append((name.removesuffix("/**").rstrip("/"), include))
    if not rules or rules[0] != ("**", False):
        raise ValueError("Expected a deny-by-default worker build context")

    files = set()
    for source in copies:
        if not source.exists() or source.is_symlink():
            raise ValueError(f"Invalid worker source: {source}")
        for path in source.rglob("*") if source.is_dir() else [source]:
            if path.is_symlink():
                raise ValueError(f"Unsupported worker symlink: {path}")
            if not path.name.endswith(".py") or "__pycache__" in path.parts or not path.is_file():
                continue
            name = path.relative_to(root).as_posix()
            if next(enabled for prefix, enabled in reversed(rules)
                    if prefix == "**" or name == prefix or name.startswith(prefix + "/")):
                files.add(path)
    if not files:
        raise ValueError("No worker application sources selected")
    # A matching but incomplete inventory must not hide a missing runtime entry point.
    for name in ("__init__.py", "workers/worker_image_contract.py", "workers/conversion_lambda.py", "workers/ai_recovery_lambda.py",
                 "application/default_conversion_pipeline.py", "application/canonical_pro.py", "adapters/conversion/access.py",
                 "adapters/conversion/canonical_movements.py", "adapters/conversion/pro_fiscal_runtime.py"):
        if root / "backend/app" / name not in files:
            raise ValueError(f"Missing worker bootstrap source: {name}")
    return sorted(files)


def check(root, image=None):
    files = packaged(root)
    if image is None:
        CHECKER["verify_application_files"](files)
    proof = {"source_files": len(files), "source_sha256": CHECKER["source_digest"](root / "backend/app", files)}
    if image is not None and any(image.get(key) != value for key, value in proof.items()):
        raise ValueError("Worker source inventory differs from the built image or is missing")
    return proof


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path, help="Compare with the mandatory in-image OpenSSL report")
    args = parser.parse_args()
    try:
        evidence = json.loads(args.compare.read_text(encoding="utf-8")) if args.compare else None
        if args.compare and not isinstance(evidence, dict):
            raise ValueError("Invalid worker image evidence")
        print("Worker sources:", json.dumps(check(ROOT, evidence)))
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(str(error))
