"""Release access is explicit, idempotent and limited to existing PRO entitlement."""
import pytest

from app.application.central_rollout import provision_central
from tests.test_canonical_movements_postgres import DSN
from tests.test_canonical_pro import database as paid_database

pytestmark = pytest.mark.skipif(not DSN, reason="Requires disposable PostgreSQL")
database = paid_database


def test_rollout_preserves_conversions_and_respects_an_explicit_pause(database, monkeypatch):
    repo, scope, *_ = database
    monkeypatch.delenv("PRO_CENTRAL_ROLLOUT_ENABLED", raising=False)
    assert not provision_central(repo, scope.actor_id)
    monkeypatch.setenv("PRO_CENTRAL_ROLLOUT_ENABLED", "true")
    assert provision_central(repo, scope.actor_id)
    assert provision_central(repo, scope.actor_id)
    with repo._connect() as conn:
        assert conn.execute(f"SELECT count(*) AS n FROM {repo.p}financial_preparation_capabilities").fetchone()["n"] == 1
        assert conn.execute(f"SELECT financial_intent FROM {repo.p}conversion_jobs WHERE job_id=%s",
                            (scope.job_id,)).fetchone()["financial_intent"] == "legacy"
        assert conn.execute(f"SELECT ingestion_enabled,ui_enabled FROM {repo.p}canonical_pro_cohorts").fetchone() == {
            "ingestion_enabled": True, "ui_enabled": True}
        conn.execute(f"UPDATE {repo.p}financial_preparation_capabilities SET enabled=FALSE")
    assert not provision_central(repo, scope.actor_id)


def test_rollout_does_not_grant_access_to_free_or_inactive_users(database, monkeypatch):
    repo, scope, *_ = database
    monkeypatch.setenv("PRO_CENTRAL_ROLLOUT_ENABLED", "true")
    assert not provision_central(repo, "unknown-user")
    with repo._connect() as conn:
        conn.execute(f"UPDATE {repo.p}user_plan_subscriptions SET status='cancelled' WHERE user_id=%s", (scope.actor_id,))
    assert not provision_central(repo, scope.actor_id)
    with repo._connect() as conn:
        assert conn.execute(f"SELECT count(*) AS n FROM {repo.p}financial_preparation_capabilities").fetchone()["n"] == 0


def test_new_pro_subscriber_needs_no_manual_registration(database, monkeypatch):
    repo = database[0]
    user = repo.test_access.register_user(name="New PRO", email="new-pro@example.test", password="strong-password")
    monkeypatch.setenv("PRO_CENTRAL_ROLLOUT_ENABLED", "true")
    assert not provision_central(repo, user.user_id)
    repo.test_access.activate_user_plan(user_id=user.user_id, plan_code="essencial")
    assert provision_central(repo, user.user_id)
    with repo._connect() as conn:
        organization = conn.execute(f"SELECT id FROM {repo.p}pro_organizations WHERE owner_user_id=%s", (user.user_id,)).fetchone()
        assert organization
        assert conn.execute(f"SELECT count(*) AS n FROM {repo.p}pro_clients WHERE organization_id=%s",
                            (organization["id"],)).fetchone()["n"] == 0


def test_explicit_import_completes_without_enabling_legacy_adoption(database, monkeypatch, tmp_path):
    import json

    from app.application.canonical_pro import CanonicalCompletion
    from app.application.document_work import DocumentWork
    from app.application.storage_service import TempAnalysisStorage
    from tests.test_financial_center import add_document

    repo, scope, original, *_ = database
    monkeypatch.setenv("PRO_CENTRAL_ROLLOUT_ENABLED", "true")
    assert provision_central(repo, scope.actor_id)
    storage = TempAnalysisStorage(tmp_path / "explicit-import")
    for suffix in ("imported", "converted"):
        path = storage.root_dir / ("an_" + suffix) / "analysis.json"
        path.parent.mkdir()
        path.write_text(json.dumps({**original, "analysis_id": "an_" + suffix}), encoding="utf-8")
    completion = CanonicalCompletion(repo, storage, explicit_only=True)
    imported, _ = add_document(database, suffix="imported", context=False, completion=completion, financial_import=True)
    add_document(database, suffix="converted", context=False, completion=completion)
    queue = DocumentWork(repo).list(scope.actor_id)
    assert [item["analysis_id"] for item in queue["items"]] == [imported.result.analysis_id]
    with repo._connect() as conn:
        assert conn.execute(f"SELECT analysis_id,state FROM {repo.p}canonical_analysis_lifecycle").fetchall() == [
            {"analysis_id": imported.result.analysis_id, "state": "prepared"}]


@pytest.mark.real_http
def test_authenticated_entry_provisions_only_the_current_pro_account(database, monkeypatch):
    from app import dependencies
    from app.application.canonical_pro import CanonicalProService
    from app.main import app
    from app.routers import financial_incorporations
    from tests.http_runtime import LoopbackClient
    from tests.test_convert_edits_http_real_api import _run_http_server

    repo, scope, *_ = database
    monkeypatch.setenv("PRO_CENTRAL_ROLLOUT_ENABLED", "true")
    monkeypatch.setattr(dependencies, "get_canonical_pro_service", lambda: CanonicalProService(repo, None))
    monkeypatch.setattr(financial_incorporations, "get_canonical_pro_service", lambda: CanonicalProService(repo, None))

    def configure(_):
        app.dependency_overrides[dependencies.get_access_control_service] = lambda: repo.test_access

    with _run_http_server(configure) as base, LoopbackClient(base_url=base, timeout=30) as client:
        assert client.get("/api/pro/organization/catalog").status_code == 401
        with repo._connect() as conn:
            assert conn.execute(f"SELECT count(*) AS n FROM {repo.p}financial_preparation_capabilities").fetchone()["n"] == 0
        client.headers["Authorization"] = f"Bearer {repo.test_user.token}"
        assert client.get("/api/pro/organization/catalog").status_code == 200
        assert client.get("/api/pro/document-work").status_code == 200
        assert client.get("/api/pro/document-work/nonexistent").status_code == 404
    with repo._connect() as conn:
        assert conn.execute(f"SELECT organization_id FROM {repo.p}financial_preparation_capabilities").fetchall() == [
            {"organization_id": scope.organization_id}]
