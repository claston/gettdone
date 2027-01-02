"""Run the backend suite or plan a partial development check by filename."""
import argparse
import ctypes
import hashlib
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    try:
        result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True)
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr + exc.stdout).decode("utf-8", errors="replace").strip() or f"exit {exc.returncode}"
        raise ValueError(f"Cannot plan impacted tests: git {' '.join(args)} failed: {detail}") from exc
    except OSError as exc:
        raise ValueError(f"Cannot run Git to plan impacted tests: {exc}") from exc
    return result.stdout.decode("utf-8", errors="surrogateescape")


def changed_files(base):
    # Compare each layer separately so a local edit cannot mask a committed change.
    fork = git("merge-base", "--", base, "HEAD").strip()
    changed = set()
    for revisions in [(fork, "HEAD"), ("--cached", "HEAD"), ()]:
        # Treat renames as deletion + addition to cover both module families.
        changed.update(git("diff", "--name-only", "--no-renames", "-z", *revisions, "--").split("\0"))
    changed.update(git("ls-files", "--others", "--exclude-standard", "-z").split("\0"))
    changed.discard("")
    return fork, sorted(changed)


def global_input(path):
    return (
        path.as_posix() in {"scripts/test_backend.py", "scripts/test-backend.ps1"}
        or path.name in {"conftest.py", "pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini",
                         "setup.py", "Pipfile", "Pipfile.lock", "poetry.lock", "uv.lock", "pdm.lock",
                         "package.json", "package-lock.json"}
        or path.name.startswith(("requirements", "constraints"))
        or "requirements" in path.parts
    )


def select_tests(changed, explicit):
    files = git("ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", "backend/tests")
    modules = {
        name: Path(name).stem for name in files.split("\0")
        if name.endswith(".py") and (Path(name).name.startswith("test_") or name.endswith("_test.py"))
        and (ROOT / name).is_file()
    }
    reasons = defaultdict(list)
    unmatched, global_changes = [], []
    for name in changed:
        path = Path(name)
        if global_input(path):
            global_changes.append(name)
        if name in modules:
            reasons[name].append("changed test")
            continue
        matched = False
        if path.suffix == ".py" and not name.startswith("backend/tests/"):
            for module, stem in modules.items():
                if stem in (f"test_{path.stem}", f"{path.stem}_test"):
                    reasons[module].append(f"exact: {name}")
                elif stem.startswith(f"test_{path.stem}_"):
                    reasons[module].append(f"family: {name}")
                else:
                    continue
                matched = True
        if not matched:
            unmatched.append(name)

    for arg in sorted(set(explicit)):
        filename, separator, node = arg.partition("::")
        module = (ROOT / filename).resolve().relative_to(ROOT).as_posix()
        if module not in modules:
            raise ValueError(f"Expected a backend test file or node ID with --impacted: {arg}")
        reasons[module + separator + node].append("explicit")
    # A selected module or class already covers its explicitly requested nodes.
    selected = {}
    for key in sorted(reasons):
        if "::" in key and any(key.startswith(parent + "::") for parent in selected):
            continue
        selected[key] = reasons[key]
    return selected, unmatched, global_changes


def check_local(*args):
    if subprocess.run([sys.executable, "-I", "-B", *args], cwd=ROOT).returncode:
        raise ValueError(f"Preflight failed: {' '.join(args[:2])}")


def preflight(fork, paths):
    started = time.perf_counter()
    for revisions in [(fork, "HEAD"), ("--cached", "HEAD"), ()]:
        git("diff", "--check", *revisions, "--")
    checks = ["git diff --check"]
    python = [name for name in paths if name.startswith("backend/") and name.endswith(".py") and (ROOT / name).is_file()]
    if python or "backend/pyproject.toml" in paths:
        checks.append("Ruff")
        check_local("-m", "ruff", "check", "--", *(python if python and len(python) <= 100 else ["backend"]))
    if any((name.startswith("backend/app/") and name.endswith(".py"))
           or name.startswith(("Dockerfile.lambda", "backend/requirements-worker"))
           or name in {"scripts/worker_sources.py", "scripts/check_worker_openssl.py"} for name in paths):
        checks.append("worker sources")
        check_local("scripts/worker_sources.py")
    select = runpy.run_path(str(Path(__file__).with_name("ci_scope.py")))["select"]
    if "worker" in select(paths):
        checks.append("worker exception deadlines")
        check_local("scripts/worker_exception_deadlines.py")
    print(f"Preflight: {', '.join(checks)} ({time.perf_counter() - started:.3f}s). Full validation still required.", flush=True)


def plan_impact(base, explicit, explain, *, dry_run):
    started = time.perf_counter()
    fork, changed = changed_files(base)
    selected, unmatched, global_changes = select_tests(changed, explicit)
    count = len({key.partition("::")[0] for key in selected})
    elapsed = time.perf_counter() - started
    print(f"Impact: base={base} ({fork[:12]}) changed={len(changed)} modules={count} planning={elapsed:.3f}s")
    print("Partial selection by filename only; full suite required before delivery.")
    if global_changes:
        print("Global changes:", ", ".join(global_changes))
    if unmatched:
        print("Unmatched:", ", ".join(unmatched))
    if explain:
        for key, reasons in selected.items():
            print(f"  {key} <- {', '.join(reasons)}")
    if not dry_run:
        preflight(fork, changed)
    return list(selected)


def print_impact_result(report, exit_code):
    try:
        cases = ET.parse(report / "junit.xml").findall(".//testcase")
        skipped = sum(case.find("skipped") is not None for case in cases)
    except (ET.ParseError, OSError):
        print(f"Impact: pytest exit={exit_code}, JUnit unavailable, skipped=unknown")
        return
    state = "partial pass" if len(cases) > skipped else "no tests executed"
    if exit_code:
        state = "unsuccessful"
    print(f"Impact: {state}, pytest exit={exit_code}, skipped={skipped} (including xfail, see JUnit)")


def available_memory_mb():
    """Available RAM, also bounded by commit/cgroup headroom when known."""
    try:
        if sys.platform == "win32":
            class MemoryStatus(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                    (name, ctypes.c_ulonglong) for name in (
                        "total_physical", "available_physical", "total_pagefile", "available_pagefile",
                        "total_virtual", "available_virtual", "available_extended_virtual",
                    )
                ]
            status = MemoryStatus()
            status.length = ctypes.sizeof(status)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return None
            return min(status.available_physical, status.available_pagefile) // (1024 * 1024)
        values = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
        available = int(values["MemAvailable"].split()[0]) // 1024
        maximum = Path("/sys/fs/cgroup/memory.max")
        current = Path("/sys/fs/cgroup/memory.current")
        if maximum.exists() and current.exists():
            limit = maximum.read_text().strip()
            if limit != "max":
                available = min(available, max(0, int(limit) - int(current.read_text())) // (1024 * 1024))
        return available
    except (OSError, ValueError, KeyError, AttributeError):
        return None


def choose_workers(requested, *, cpu_count, available_mb):
    if requested != "auto":
        if not str(requested).isdigit() or int(requested) < 1:
            raise ValueError("PYTEST_WORKERS/--workers must be 'auto' or a positive integer")
        return int(requested)
    if available_mb is None:
        return 1
    # Reserve 512 MiB for the controller/OS and 640 MiB per worker. Serial mode
    # avoids an extra pytest controller when the machine cannot afford workers.
    return max(1, min(4, cpu_count or 1, (available_mb - 512) // 640))


@contextmanager
def suite_lock(path):
    """An OS lock is released even if the runner crashes; no stale PID cleanup."""
    with path.open("a+b") as handle:
        if path.stat().st_size == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("A backend test suite is already running for this checkout; wait for it to finish") from exc
        try:
            yield
        finally:
            handle.seek(0)
            if sys.platform == "win32":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)


def cleanup_temp(path, temp_root):
    resolved = path.resolve()
    if path.is_symlink() or resolved.parent != temp_root.resolve() or not resolved.name.startswith("gettdone-pytest-run-"):
        raise ValueError("Refusing to delete a directory not owned by this test run")
    if resolved.exists():
        shutil.rmtree(resolved)


def run(argv=None, *, execute=subprocess.run):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--workers", default=os.getenv("PYTEST_WORKERS", "auto"), help="auto (default) or an explicit process count")
    parser.add_argument("--report-dir", type=Path, default=ROOT / "tmp" / "test-runs")
    parser.add_argument("--impacted", action="store_true", help="select related tests plus any explicit test files or node IDs")
    parser.add_argument("--preflight", action="store_true", help="run the change-specific local checks without pytest")
    parser.add_argument("--base", help="Git reference for --impacted or --preflight (default: origin/main)")
    parser.add_argument("--dry-run", action="store_true", help="show impact plan without running pytest")
    parser.add_argument("--explain", action="store_true", help="explain each inclusion in the impact plan")
    options, pytest_args = parser.parse_known_args(argv)
    if options.preflight:
        if options.impacted or options.dry_run or options.explain or pytest_args:
            parser.error("--preflight runs checks only and accepts --base")
        preflight(*changed_files(options.base or "origin/main"))
        return 0
    if not options.impacted and (options.base is not None or options.dry_run or options.explain):
        parser.error("--base, --dry-run and --explain require --impacted")
    owned = ("--basetemp", "--junitxml", "--junit-xml", "-n", "--numprocesses")
    if any(arg.split("=", 1)[0] in owned or arg.startswith("-n") for arg in pytest_args):
        parser.error("Use --workers and --report-dir; the runner owns worker count, temporary storage and JUnit output")
    if options.impacted:
        base_ref = options.base if options.base is not None else "origin/main"
        pytest_args = plan_impact(base_ref, pytest_args, options.explain, dry_run=options.dry_run)
        if not pytest_args:
            print("Impact: empty selection, pytest not run.")
            return 5
        if options.dry_run:
            if not options.explain:
                print(*pytest_args, sep="\n")
            print("Impact: dry-run, pytest not run.")
            return 0
    memory = available_memory_mb()
    workers = choose_workers(options.workers, cpu_count=os.cpu_count(), available_mb=memory)
    temp_root = Path(tempfile.gettempdir()).resolve()
    lock_id = hashlib.sha256(str(ROOT).encode()).hexdigest()[:12]
    with suite_lock(temp_root / f"gettdone-pytest-{lock_id}.lock"):
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
        report = options.report_dir.resolve() / run_id
        report.mkdir(parents=True)
        base = Path(tempfile.mkdtemp(prefix="gettdone-pytest-run-", dir=temp_root))
        command = [sys.executable, "-m", "pytest", "-q", "-n", str(workers if workers > 1 else 0),
                   "--dist=worksteal", "--durations=20", "--junitxml", str(report / "junit.xml"), "--basetemp", str(base),
                   *pytest_args]
        selection = "impacted (partial)" if options.impacted else pytest_args or "complete suite"
        print(f"Backend tests: {workers} process(es); available memory: {memory} MiB; "
              f"selection: {selection}", flush=True)
        print(f"Results: {report}", flush=True)
        if options.workers != "auto" and workers > choose_workers("auto", cpu_count=os.cpu_count(), available_mb=memory):
            print("Explicit worker override exceeds the automatic memory budget.", flush=True)
        started = time.perf_counter()
        exit_code = 1
        try:
            exit_code = execute(command, cwd=ROOT).returncode
            return exit_code
        except KeyboardInterrupt:
            exit_code = 130
            return exit_code
        finally:
            result = {"workers": workers, "available_memory_mb": memory, "command": command,
                      "exit_code": exit_code, "elapsed_seconds": round(time.perf_counter() - started, 3)}
            try:
                (report / "run.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
                if options.impacted:
                    print_impact_result(report, exit_code)
            finally:
                cleanup_temp(base, temp_root)


if __name__ == "__main__":
    try:
        raise SystemExit(run())
    except (RuntimeError, ValueError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(2) from error
