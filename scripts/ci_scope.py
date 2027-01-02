"""Select additional PR workflows from immutable Git objects, without a file limit."""
import os
import subprocess
from fnmatch import fnmatchcase

PATTERNS = {
    "api": (
        "Dockerfile", ".dockerignore", "backend/**", "frontend/**", "marketing/templates/ofx-content-series/**",
        "scripts/check_api_image.py", "scripts/smoke_api_http.py", ".github/workflows/api-image.yml",
    ),
    "worker": (
        "Dockerfile.lambda*", "backend/requirements-worker*.txt", "backend/app/**", "backend/tests/**",
        ".github/workflows/deploy-worker-ecr.yml", "scripts/verify_worker_release_gates.py", "scripts/smoke_worker_candidate_image.py",
        "scripts/check_api_image.py", "scripts/check_worker_zlib.py", "scripts/check_worker_glibc.py", "scripts/check_worker_openssl.py",
        "scripts/check_worker_vulnerabilities.py", "scripts/worker_sources.py", ".github/worker-vulnerability-exceptions.json",
        "scripts/worker_exception_deadlines.py",
        ".github/workflows/worker-debian-candidate.yml",
    ),
    "shadow": (
        "receita-worker/**", "scripts/*classification_shadow*.py", "scripts/build_receita_worker.py",
        ".github/workflows/*classification-shadow.yml", "infra/classification-shadow*.yaml",
    ),
}


def select(paths):
    # fnmatchcase also matches nested paths for '*', conservatively widening coverage.
    return {key for key, patterns in PATTERNS.items() if any(fnmatchcase(path, pattern) for path in paths for pattern in patterns)}


def git(*args):
    return subprocess.check_output(["git", *args]).decode("utf-8", errors="surrogateescape")


def changed(base, head, merge, run=git):
    if run("rev-list", "--parents", "-1", "HEAD").split() != [merge, base, head]:
        raise ValueError("Checkout does not match the PR merge and both event parents")
    paths = set()
    # Cover both the PR's three-dot diff and what the simulated merge actually changes.
    for revision in (f"{base}...{head}", f"{base}..{merge}"):
        names = run("diff", "--name-only", "--no-renames", "-z", revision, "--")
        paths.update(names.split("\0"))
    paths.discard("")
    return paths


if __name__ == "__main__":
    paths = changed(os.environ["BASE"], os.environ["HEAD_SHA"], os.environ["GITHUB_SHA"])
    # GitHub also runs path-filtered workflows for very large pushes.
    selected = set(PATTERNS) if int(os.environ["COMMITS"]) >= 1000 else select(paths)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        for name in PATTERNS:
            print(f"{name}={str(name in selected).lower()}", file=output)
    print(f"Compared {len(paths)} paths. Additional checks: {sorted(selected)}")
