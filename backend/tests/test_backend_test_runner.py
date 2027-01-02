import importlib.util
import json
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("backend_test_runner", ROOT / "scripts" / "test_backend.py")
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


@pytest.mark.parametrize("memory", [None, 256, 790, 1400])
def test_low_or_unknown_memory_uses_one_process(memory):
    assert runner.choose_workers("auto", cpu_count=8, available_mb=memory) == 1


def test_parallelism_respects_both_memory_and_cpu_budget():
    assert runner.choose_workers("auto", cpu_count=8, available_mb=2048) == 2
    assert runner.choose_workers("auto", cpu_count=2, available_mb=16384) == 2
    assert runner.choose_workers("auto", cpu_count=8, available_mb=16384) == 4
    assert runner.choose_workers("2", cpu_count=8, available_mb=790) == 2


@pytest.mark.parametrize("value", ["-1", "0", "all", "bad"])
def test_invalid_worker_configuration_fails_before_running_tests(value):
    with pytest.raises(ValueError):
        runner.choose_workers(value, cpu_count=8, available_mb=4096)


@pytest.mark.parametrize("exit_code", [0, 1, 5])
def test_runner_keeps_full_selection_records_results_and_cleans_its_temp(tmp_path, monkeypatch, exit_code):
    monkeypatch.delenv("PYTEST_WORKERS", raising=False)
    monkeypatch.setattr(runner, "available_memory_mb", lambda: 790)
    monkeypatch.setattr(runner.tempfile, "gettempdir", lambda: str(tmp_path))
    calls = []

    def execute(command, **kwargs):
        calls.append((command, kwargs))
        base = Path(command[command.index("--basetemp") + 1])
        assert base.parent == tmp_path
        (base / "nested").mkdir()
        (base / "nested" / "artifact.txt").write_text("temporary", encoding="utf-8")
        return subprocess.CompletedProcess(command, exit_code)

    report = tmp_path / "reports"
    assert runner.run(["--report-dir", str(report)], execute=execute) == exit_code
    command, options = calls[0]
    assert command[command.index("-n") + 1] == "0"
    assert "-m" not in command[3:] and "-k" not in command
    assert options["cwd"] == ROOT
    assert not Path(command[command.index("--basetemp") + 1]).exists()
    result = json.loads(next(report.glob("*/run.json")).read_text(encoding="utf-8"))
    assert result["exit_code"] == exit_code and result["workers"] == 1
    assert result["available_memory_mb"] == 790
    assert result["elapsed_seconds"] >= 0


def test_explicit_selection_and_environment_worker_override_are_preserved(tmp_path, monkeypatch):
    monkeypatch.setattr(runner.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setenv("PYTEST_WORKERS", "2")
    seen = []
    def execute(command, **kwargs):
        seen.extend(command)
        return subprocess.CompletedProcess(command, 0)
    assert runner.run(["--report-dir", str(tmp_path / "reports"), "backend/tests/test_access_control.py", "-k", "quota"],
                      execute=execute) == 0
    assert seen[seen.index("-n") + 1] == "2"
    assert seen[-3:] == ["backend/tests/test_access_control.py", "-k", "quota"]


def test_second_suite_cannot_compete_for_the_same_machine_resources(tmp_path):
    with runner.suite_lock(tmp_path / "suite.lock"):
        with pytest.raises(RuntimeError, match="already running"):
            with runner.suite_lock(tmp_path / "suite.lock"):
                pytest.fail("second runner must not start")
    with runner.suite_lock(tmp_path / "suite.lock"):
        pass


def test_runner_refuses_to_delete_a_temp_path_outside_its_owned_directory(tmp_path):
    victim = tmp_path / "keep-me"
    victim.mkdir()
    with pytest.raises(ValueError):
        runner.cleanup_temp(victim, tmp_path)
    assert victim.exists()


def test_interrupted_run_records_exit_status_and_removes_owned_temporary_files(tmp_path, monkeypatch):
    monkeypatch.setattr(runner.tempfile, "gettempdir", lambda: str(tmp_path))

    def interrupted(command, **kwargs):
        raise KeyboardInterrupt

    report = tmp_path / "reports"
    assert runner.run(["--report-dir", str(report)], execute=interrupted) == 130
    result = json.loads(next(report.glob("*/run.json")).read_text())
    assert result["exit_code"] == 130
    assert not list(tmp_path.glob("gettdone-pytest-run-*"))


@pytest.mark.parametrize("args", [["-nauto"], ["-n", "4"], ["--basetemp=unsafe"], ["--junitxml=lost.xml"]])
def test_pytest_arguments_cannot_override_runner_memory_or_cleanup_configuration(args):
    with pytest.raises(SystemExit) as error:
        runner.run(args, execute=lambda *a, **kw: pytest.fail("must fail before starting pytest"))
    assert error.value.code == 2


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    # TemporaryDirectory handles read-only Git objects on Windows before runner cleanup.
    with tempfile.TemporaryDirectory(dir=tmp_path) as directory:
        yield init_checkout(Path(directory).resolve(), tmp_path, monkeypatch)


def init_checkout(root, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "ROOT", root)
    monkeypatch.setattr(runner.tempfile, "gettempdir", lambda: str(tmp_path))

    def git(*args):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)

    git("init", "-b", "main")
    git("config", "user.email", "runner@example.invalid")
    git("config", "user.name", "Runner")
    git("config", "commit.gpgsign", "false")
    for name in ("app/pdf.py", "app/old.py", "app/gone.py", "tests/test_pdf.py", "tests/test_pdf_bank.py",
                 "tests/test_pdfx.py", "tests/test_old.py", "tests/test_new.py", "tests/test_gone.py",
                 "tests/test_extra.py", "tests/test_deleted.py"):
        path = root / "backend" / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.touch()
    git("add", ".")
    git("commit", "-m", "base")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    git("switch", "-c", "task")
    return root, git


def never_execute(*args, **kwargs):
    pytest.fail("planning must not start pytest")


def test_dry_run_uses_fork_point_and_all_local_layers(checkout, capsys):
    root, git = checkout
    git("switch", "main")
    (root / "unrelated.txt").touch()
    git("add", ".")
    git("commit", "-m", "upstream")
    git("switch", "task")
    (root / "backend/app/pdf.py").write_text("changed")
    git("commit", "-am", "task")
    git("mv", "backend/app/old.py", "backend/app/new.py")
    (root / "backend/app/gone.py").unlink()
    (root / "backend/tests/test_deleted.py").unlink()
    (root / "backend/tests/test_extra.py").write_text("changed")
    (root / "backend/tests/test_fresh.py").touch()
    (root / "sem par ç.md").touch()
    assert runner.run(["--impacted", "--dry-run", "--base", "main", "--explain"], execute=never_execute) == 0
    output = capsys.readouterr().out
    assert "base=main" in output and "changed=8" in output and "modules=7" in output
    assert "planning=" in output and "dry-run" in output and "full suite required" in output
    assert "unrelated" not in output and "test_pdfx" not in output
    assert "test_pdf.py <- exact" in output and "test_pdf_bank.py <- family" in output
    for stem in ("old", "new", "gone", "extra", "fresh"):
        assert f"test_{stem}.py <-" in output
    assert "test_deleted.py" in output and "test_deleted.py <-" not in output
    assert "sem par ç.md" in output
    assert not (root / "tmp").exists()


@pytest.mark.parametrize("args", [[], ["--dry-run"]])
def test_empty_impact_is_never_success(checkout, capsys, args):
    assert runner.run(["--impacted", *args], execute=never_execute) == 5
    assert "empty" in capsys.readouterr().out


def test_invalid_base_aborts_even_with_an_explicit_test(checkout):
    with pytest.raises(ValueError, match="missing-ref"):
        runner.run(["--impacted", "--base", "missing-ref", "backend/tests/test_pdf.py"], execute=never_execute)


def test_unmatched_only_is_reported_without_starting_the_full_suite(checkout, capsys, monkeypatch):
    root, _ = checkout
    calls = []
    monkeypatch.setattr(runner, "preflight", lambda fork, paths: calls.append(paths))
    (root / "backend/app/indirect.py").touch()
    assert runner.run(["--impacted"], execute=never_execute) == 5
    assert calls == [["backend/app/indirect.py"]]
    assert "Unmatched: backend/app/indirect.py" in capsys.readouterr().out


def test_explicit_only_dry_run_deduplicates_class_and_method(checkout, capsys):
    cls = "backend/tests/test_pdf.py::TestPdf"
    assert runner.run(["--impacted", "--dry-run", cls + "::test_page", cls], execute=never_execute) == 0
    output = capsys.readouterr().out
    assert output.count(cls) == 1 and "::test_page" not in output
    assert "changed=0 modules=1" in output


def test_all_skipped_is_not_a_partial_pass(tmp_path, capsys):
    (tmp_path / "junit.xml").write_text("<testsuites><testsuite><testcase><skipped/></testcase></testsuite></testsuites>")
    runner.print_impact_result(tmp_path, 0)
    output = capsys.readouterr().out
    assert "skipped=1" in output and "partial pass" not in output


def test_dry_run_without_impact_never_reaches_pytest():
    with pytest.raises(SystemExit) as error:
        runner.run(["--dry-run"], execute=never_execute)
    assert error.value.code == 2


def test_global_inputs_are_reported_even_with_matches(checkout, capsys):
    root, _ = checkout
    names = ["pytest.ini", "backend/tests/conftest.py", "scripts/test-backend.ps1", "scripts/test_backend.py",
             "backend/requirements-runtime.txt", "backend/pyproject.toml"]
    (root / "scripts").mkdir()
    for name in names:
        (root / name).touch()
    (root / "backend/tests/test_fresh.py").touch()
    assert runner.run(["--impacted", "--dry-run"], execute=never_execute) == 0
    output = capsys.readouterr().out
    assert "full suite required" in output
    assert all(name in output.split("Global changes:")[1].splitlines()[0] for name in names)


@pytest.mark.parametrize("code", [0, 1, 5])
def test_impact_combines_explicit_and_automatic_tests_once(checkout, capsys, code, monkeypatch):
    root, _ = checkout
    monkeypatch.setattr(runner, "preflight", lambda fork, paths: None)
    (root / "backend/app/pdf.py").write_text("changed")
    pdf = "backend/tests/test_pdf.py"
    extra = "backend/tests/test_extra.py::test_example"

    def execute(command, **kwargs):
        assert command[-3:] == [extra, pdf, "backend/tests/test_pdf_bank.py"]
        assert command.count(pdf) == command.count(extra) == 1
        assert "--impacted" not in command
        Path(command[command.index("--junitxml") + 1]).write_text(
            '<testsuites><testsuite tests="2" skipped="1"><testcase/><testcase><skipped/></testcase></testsuite></testsuites>'
        )
        return subprocess.CompletedProcess(command, code)

    assert runner.run(["--impacted", pdf, extra, extra, pdf + "::test_case"], execute=execute) == code
    output = capsys.readouterr().out
    assert "origin/main" in output and "modules=3" in output and "skipped=1" in output
    assert ("partial pass" in output) == (code == 0)
    report = json.loads(next((root / "tmp/test-runs").glob("*/run.json")).read_text())
    assert report["exit_code"] == code
    assert not list(root.parent.glob("gettdone-pytest-run-*"))


def test_preflight_selects_by_change_and_dry_run_never_executes(checkout, monkeypatch):
    root, _ = checkout
    calls = []
    monkeypatch.setattr(runner, "check_local", lambda *args: calls.append(args))
    (root / "guide.md").touch()
    assert runner.run(["--preflight"], execute=never_execute) == 0
    assert not calls
    (root / "backend/tests/test_pdf.py").touch()
    (root / "backend/app/pdf.py").write_text("pass")
    assert runner.run(["--impacted", "--dry-run"], execute=never_execute) == 0
    assert not calls
    assert runner.run(["--preflight"], execute=never_execute) == 0
    assert len(calls) == 3
    assert "ruff" in calls[0] and "scripts/worker_sources.py" in calls[1]
    assert calls[2] == ("scripts/worker_exception_deadlines.py",)


def test_failed_preflight_stops_before_tests(checkout, monkeypatch):
    root, _ = checkout
    (root / "backend/app/pdf.py").write_text("pass")

    def reject(*args):
        raise ValueError("failed early")

    monkeypatch.setattr(runner, "check_local", reject)
    with pytest.raises(ValueError, match="failed early"):
        runner.run(["--impacted"], execute=never_execute)
