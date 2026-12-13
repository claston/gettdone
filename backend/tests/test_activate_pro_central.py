import runpy
from pathlib import Path

import pytest

rollout = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/activate_pro_central.py"))
FLAG, activate = rollout["FLAG"], rollout["activate"]


def test_activation_updates_only_central_flags_and_waits_for_live():
    calls, sleeps = [], []
    states = iter(("update_in_progress", "live"))

    def request(path, **options):
        calls.append((path, options))
        if path.endswith("/deploys/dep-release"):
            return {"status": next(states)}
        if path.endswith("/deploys"):
            return {"id": "dep-release"}
        if "/env-vars/" in path:
            return {"value": "true"}
        return {"type": "web_service"}

    assert activate("srv-api", enabled=True, request=request, sleep=sleeps.append) == "dep-release"
    assert [call for call in calls if call[1].get("method") == "PUT"] == [
        ("services/srv-api/env-vars/PRO_FINANCIAL_CENTER_ENABLED", {"method": "PUT", "payload": {"value": "true"}}),
        (f"services/srv-api/env-vars/{FLAG}", {"method": "PUT", "payload": {"value": "true"}})]
    assert sleeps == [10]


def test_activation_failure_does_not_report_success():
    def request(path, **options):
        if path.endswith("/deploys/dep-release"):
            return {"status": "update_failed"}
        if path.endswith("/deploys"):
            return {"id": "dep-release"}
        if "/env-vars/" in path:
            return {"value": "false"}
        return {"type": "web_service"}

    with pytest.raises(RuntimeError, match="update_failed"):
        activate("srv-api", enabled=False, request=request)
