"""Session continuity, asynchronous admission and privacy with synthetic identities."""
import json
import logging
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.application.access_control import AccessControlService
from app.application.conversion.conversion_batch_repository import InMemoryConversionBatchRepository
from app.application.conversion.conversion_batch_service import ConversionBatchService
from app.application.conversion.conversion_runtime_config import ConversionRuntimeConfig
from app.dependencies import get_access_control_service, get_conversion_batch_service, get_conversion_runtime_config
from app.main import app
from app.routers.access_control_common import ANONYMOUS_IDENTITY_COOKIE_NAME, SESSION_ACCESS_COOKIE_NAME
from tests.test_conversion_batches_api import FakeDirectUploadService, FakePublisher, _request_payload

SESSION = "/auth/session/conversion"
BATCH = "/api/conversion-batches"
FILES = {"files": _request_payload(1)["files"]}


@pytest.fixture
def journey(tmp_path, monkeypatch):
    access = AccessControlService(state_file=tmp_path / "access.json", token_secret="journey-fixture")
    service = ConversionBatchService(InMemoryConversionBatchRepository(), FakeDirectUploadService(), FakePublisher([]))
    runtime = ConversionRuntimeConfig.from_mapping({"CONVERSION_ARCHITECTURE_MODE": "async_aws"})

    def dependency(value):
        return lambda: value

    for dep, value in ((get_access_control_service, access), (get_conversion_batch_service, service),
                       (get_conversion_runtime_config, runtime)):
        monkeypatch.setitem(app.dependency_overrides, dep, dependency(value))
    with TestClient(app, base_url="https://testserver") as client:
        yield client, access, service
    access.close()


def bootstrap(client):
    assert client.post("/auth/anonymous-session", json={}).status_code == 200
    response = client.get(SESSION)
    assert "no-store" in response.headers["cache-control"]
    assert response.json()["identity_type"] == "anonymous"
    return response.json()["binding"]


def login(client, name):
    credentials = {"email": f"{name}@example.invalid", "password": "synthetic-pass"}
    assert client.post("/auth/register", json={**credentials, "name": name, "accepted_terms": True}).is_success
    assert client.post("/auth/session/login", json=credentials).is_success
    return client.get(SESSION).json()["binding"]


def create(client, binding, **headers):
    return client.post(BATCH, headers={"X-Conversion-Owner": binding, "Idempotency-Key": "first", **headers}, json=FILES)


def test_missing_and_invalid_cookie_are_not_anonymous_recovery(journey):
    client, _, service = journey
    assert client.get(SESSION).json() == {"identity_type": "missing"}
    token = bootstrap(client)
    client.cookies.clear()
    assert create(client, token).status_code == 401
    client.cookies.set(ANONYMOUS_IDENTITY_COOKIE_NAME, "bad-cookie")
    assert client.get(SESSION).json()["detail"]["code"] == "anonymous_invalid"
    refused = client.post("/auth/anonymous-session", headers={"X-Converter-Version": "free-42"}, json={})
    assert refused.status_code == 401 and "set-cookie" not in refused.headers
    assert service.direct_upload_service.counter == 0


def test_login_expiry_refresh_logout_and_exhausted_anonymous_quota(journey):
    client, access, service = journey
    visitor = bootstrap(client)
    cookie = client.cookies[ANONYMOUS_IDENTITY_COOKIE_NAME]
    identity = access.resolve_identity(anonymous_fingerprint=access.decode_anonymous_identity_token(token=cookie), user_token=None)
    access.consume_quota(identity, consumed_units=identity.quota_limit)
    assert create(client, visitor).status_code == 429
    owner = login(client, "owner")
    assert owner != visitor
    assert create(client, visitor).status_code == 403
    del client.cookies[SESSION_ACCESS_COOKIE_NAME]
    assert client.get(SESSION).status_code == 401
    assert create(client, owner).status_code in (401, 403)
    assert client.post("/auth/session/refresh").is_success
    assert client.get(SESSION).json()["binding"] == owner
    created = create(client, owner)
    assert created.status_code == 201
    assert client.post("/auth/session/logout").is_success
    assert client.get(SESSION).json()["binding"] == visitor
    assert client.get(f"{BATCH}/{created.json()['batch_id']}").status_code == 404
    assert create(client, visitor).json()["detail"]["code"] == "weekly_quota_exceeded"
    assert access.get_remaining_quota(identity) == 0
    assert service.direct_upload_service.counter == 1


def test_account_change_and_invalid_access_block_both_upload_paths(journey):
    client, _, service = journey
    bootstrap(client)
    first = login(client, "first")
    assert client.post("/auth/session/logout").is_success
    assert login(client, "second") != first
    assert create(client, first).status_code == 403
    response = client.post("/api/conversions/upload", headers={"X-Conversion-Owner": first},
                           files={"file": ("test.pdf", b"%PDF-1.4", "application/pdf")})
    assert response.status_code == 403
    del client.cookies[SESSION_ACCESS_COOKIE_NAME]
    client.cookies.set(SESSION_ACCESS_COOKIE_NAME, "broken")
    assert client.get(SESSION).status_code == 401
    assert create(client, first).status_code == 401
    assert not service.direct_upload_service.counter


def test_sanitized_stage_and_worker_correlation(journey, caplog):
    client, _, service = journey
    caplog.set_level(logging.INFO, logger="app.conversion_journey")
    trace = str(uuid4())
    rejected = client.post(BATCH, headers={"Idempotency-Key": "secret", "X-Request-ID": "secret@example.invalid"}, json=FILES)
    assert rejected.status_code == 401
    assert UUID(rejected.headers["X-Request-ID"]).version == 4
    owner = bootstrap(client)
    created = create(client, owner, **{"X-Request-ID": trace})
    batch_id = created.json()["batch_id"]
    submitted = []
    service.queue_publisher.publish = lambda **event: submitted.append(event) or "synthetic-message"
    response = client.post(f"{BATCH}/{batch_id}/submit", headers={"X-Request-ID": trace}, json={})
    assert [event["trace_id"] for event in submitted] == [trace]
    assert response.status_code == 202
    assert service.repository.get(response.json()["jobs"][0]["job_id"])
    assert client.get(f"{BATCH}/{batch_id}", headers={"X-Request-ID": trace}).is_success
    events = [json.loads(r.message) for r in caplog.records if r.name == "app.conversion_journey"]
    assert any(e["reason"] == "identity_missing" for e in events)
    assert {e["stage"] for e in events if e["trace_id"] == trace} >= {"create", "submit", "poll"}
    for value in ("secret", owner, batch_id, "extrato", FILES["files"][0]["sha256_hex"]):
        assert value not in json.dumps(events)


def test_restoration_requires_original_cookie_and_does_not_count_as_download(journey, tmp_path, monkeypatch):
    from app.application.default_conversion_pipeline import build_default_conversion_pipeline
    from app.application.report_service import ReportService
    from app.application.storage_service import TempAnalysisStorage
    from app.dependencies import get_analysis_repository, get_conversion_processing_pipeline, get_report_service

    client, access, _ = journey
    storage = TempAnalysisStorage(root_dir=tmp_path / "reports")
    monkeypatch.setitem(app.dependency_overrides, get_analysis_repository, lambda: storage)
    monkeypatch.setitem(app.dependency_overrides, get_conversion_processing_pipeline, lambda: build_default_conversion_pipeline())
    monkeypatch.setitem(app.dependency_overrides, get_report_service, lambda: ReportService(storage))
    binding = bootstrap(client)
    raw = b"date,description,amount\n2026-09-01,PIX,100\n"
    uploaded = client.post("/convert", headers={"X-Conversion-Owner": binding},
                           files={"file": ("test.csv", raw, "text/csv")})
    assert uploaded.status_code == 200
    path = "/convert-report/" + uploaded.json()["analysis"]["analysis_id"]
    events = []
    monkeypatch.setattr(access, "record_product_event", lambda **event: events.append(event))
    assert client.head(path, headers={"X-Conversion-Owner": binding}).status_code == 204
    assert not events
    client.cookies.clear()
    assert client.head(path).status_code == 401
    assert bootstrap(client) != binding
    assert client.head(path).status_code == 404
    assert not events


def test_worker_quota_reason_and_untrusted_diagnostic(journey, caplog):
    from time import monotonic

    from app.workers.conversion_lambda import ConversionLambdaProcessor

    client, _, service = journey
    owner = bootstrap(client)
    created = create(client, owner).json()
    job_id = created["jobs"][0]["job_id"]
    path = f"{BATCH}/{created['batch_id']}"
    assert client.post(path + "/submit", json={}).status_code == 202
    service.repository.mark_running(job_id)
    service.repository.mark_failed(job_id, code="QuotaExceededError")
    job = client.get(path).json()["jobs"][0]
    assert job["failure_reason"] == "weekly_quota_exceeded" and job["error_code"] == "QuotaExceededError"
    record = service.repository.get(job_id)
    ConversionLambdaProcessor._log_outcome(record.job, trace_id="private@example.invalid", outcome="failed",
                                           started_at=monotonic(), error_code="unexpected-private-value")
    events = [r.message for r in caplog.records if "conversion_worker_result" in r.message]
    assert len(events) == 1
    assert record.job.document.sha256_hex not in events[0] and "private" not in events[0]
    assert json.loads(events[0])["reason"] == "failed"
