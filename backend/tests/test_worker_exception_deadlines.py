"""Calendar alerts cannot authorize a worker image."""
import json
import runpy
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/worker_exception_deadlines.py"


def sample_rule():
    return dict(id="CVE-2026-12345", package="sample", version="1.0", severity="HIGH",
                runtime="1", reason="synthetic", references=["https://example.org"])


@pytest.mark.parametrize(("days", "lead", "count"), [
    (8, 7, 0), (7, 7, 2), (2, 1, 0), (1, 1, 2), (0, 7, 2), (-1, 7, 0),
])
def test_utc_deadline_window_excludes_old_rules(days, lead, count):
    check = runpy.run_path(str(SCRIPT))["upcoming"]
    rule = sample_rule()
    today = date(2027, 1, 2)
    deadline = (today + timedelta(days=days)).isoformat()
    rules = [dict(rule, package=name, expires_at=deadline) for name in ("libc6", "libc-gconv-modules-extra")]
    policy = {"schema_version": 1, "exceptions": [dict(rule, expires_at="2026-01-01"), *rules]}
    assert check(policy, today, lead) == rules[:count]


def test_only_standalone_monitor_signals_deadline_and_never_edits_policy(tmp_path):
    rule = dict(sample_rule(), expires_at="2099-01-01", package="test\n::error::%0A")
    policy = {"schema_version": 1, "exceptions": [rule]}
    path = tmp_path / "policy.json"
    original = json.dumps(policy)
    path.write_text(original)
    cmd = [sys.executable, "-I", str(SCRIPT), "--policy", str(path), "--days", "50000"]
    for extra, status in [([], 0), (["--alert"], 1)]:
        result = subprocess.run(cmd + extra, capture_output=True, text=True)
        assert result.returncode == status
        assert "2099-01-01" in result.stdout and "UTC" in result.stdout
        assert "\n::error::" not in result.stdout and "%0A" not in result.stdout
        assert path.read_text() == original
    assert subprocess.run(cmd + ["--days", "-1"]).returncode == 2
    path.write_text("{}")
    assert subprocess.run(cmd).returncode != 0


def test_daily_alert_is_separate_from_candidate_and_precedes_heavy_tests():
    workflows = ROOT / ".github/workflows"
    monitor = (workflows / "worker-exception-deadlines.yml").read_text(encoding="utf-8")
    candidate = (workflows / "worker-debian-candidate.yml").read_text(encoding="utf-8")
    assert "schedule:" in monitor and "contents: read" in monitor and "write" not in monitor
    assert "--alert" in monitor and "--alert" not in candidate
    assert candidate.index("worker_exception_deadlines.py") < candidate.index("python -m pytest")
    for workflow in (monitor, candidate):
        assert "vars.WORKER_EXCEPTION_WARNING_DAYS" in workflow
        assert 'worker_exception_deadlines.py --days "$DAYS"' in workflow
