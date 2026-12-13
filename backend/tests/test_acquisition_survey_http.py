"""Real HTTP checks: authorization, voluntary research, legacy feedback, and downloads."""

import pytest

from app.dependencies import get_access_control_service
from app.main import app
from tests.admin_setup import register_admin
from tests.http_runtime import LoopbackClient
from tests.ocr_conversion_http_helpers import public_client, worker_case
from tests.test_acquisition_survey import ANSWERS
from tests.test_followup_conversion_recovery import btg_native

pytestmark = pytest.mark.real_http


def test_research_ownership_admin_and_downloads(tmp_path):
    with public_client(tmp_path) as client:
        assert client.post("/auth/anonymous-session", json={}).status_code == 200
        raw = b"date,description,amount\n2026-12-13,SYNTHETIC CREDIT,40.00\n2026-12-13,SYNTHETIC DEBIT,-10.00\n"
        result = client.post("/convert", files={"file": ("synthetic.csv", raw, "text/csv")})
        assert result.status_code == 200, result.text
        identifier = result.json()["analysis"]["analysis_id"]
        path = f"/acquisition-survey/{identifier}"
        state = client.get(path)
        assert state.status_code == 200, state.text
        assert state.json()["eligible"] and len(state.json()["questions"]) == 5
        assert "no-store" in state.headers["cache-control"]
        assert client.put(path, json={}).status_code == 200
        assert client.get(f"/report/{identifier}").status_code == 200
        assert client.put(path, json={"answers": {"role": "accounting"}}).status_code == 200
        for _ in range(2):
            assert client.put(path, json={"answers": ANSWERS}).json()["complete"]
        assert client.get(path).json()["answers"] == ANSWERS
        assert client.put(path, json={"answers": {"role": "invalid"}}).status_code == 400
        assert client.put(path, json={"answers": {"email": "person@example.test"}}).status_code == 400
        assert client.get("/acquisition-survey/unknown").status_code == 404
        assert client.get(f"/convert-report/{identifier}?format=ofx").status_code == 200
        assert client.get("/report/nonexistent").status_code == 404
        # Current production contract: /analyze is retired; /convert is the supported happy path.
        assert client.post("/analyze").status_code == 405
        # Cached frontend versions retain their feedback contract and separate history.
        assert client.put(f"/conversion-feedback/{identifier}", json={"answer": "yes"}).status_code == 200
        with LoopbackClient(base_url=str(client.base_url)) as stranger:
            assert stranger.get(path).status_code == 401
            assert stranger.post("/auth/anonymous-session", json={}).status_code == 200
            assert stranger.get(path).status_code == 403
            assert stranger.put(path, json={"answers": ANSWERS}).status_code == 403
        assert client.get("/admin/acquisition-survey").status_code == 401
        service = app.dependency_overrides[get_access_control_service]()
        register_admin(service, name="Admin", email="research-admin@example.test", password="test-password")
        login = client.post("/admin/auth/login", json={"email": "research-admin@example.test", "password": "test-password"})
        assert login.status_code == 200
        summary = client.get("/admin/acquisition-survey?days=1")
        assert summary.status_code == 200, summary.text
        assert summary.json()["completed"] == 1
        assert summary.json()["segments"] == [{**ANSWERS, "count": 1}]
        assert "no-store" in summary.headers["cache-control"]
        assert client.get("/admin/acquisition-survey?identity_type=registered").json()["exposed"] == 0
        assert client.get("/admin/acquisition-survey?days=0").status_code == 400


def test_paid_async_conversion_does_not_offer_research(tmp_path, monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    with worker_case(tmp_path, btg_native()) as (client, job):
        response = client.put(f"/acquisition-survey/{job['analysis_id']}", json={"answers": ANSWERS})
        assert response.status_code == 403, response.text
        assert client.get(f"/acquisition-survey/{job['analysis_id']}").json() == {"eligible": False}
