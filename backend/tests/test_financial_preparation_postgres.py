"""Lifecycle migration runs against real PostgreSQL with existing canonical data."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event
from time import sleep
from uuid import uuid4

import pytest

from app.application.canonical_movements import CanonicalRollout, MovementScope
from app.application.canonical_pro import CanonicalProService
from app.application.conversion.contracts.jobs import ConversionJobResultReference
from app.application.conversion.conversion_batch import ConversionBatch
from app.application.errors import AnalysisAccessDeniedError, AnalysisEditConflictError, AnalysisNotFoundError
from app.application.financial_center import FinancialCenterService
from app.application.financial_incorporations import FinancialIncorporations
from app.application.financial_preparation_schema import financial_preparation_schema
from tests.test_canonical_movements_postgres import DSN, enroll
from tests.test_canonical_movements_postgres import database as canonical_database

pytestmark = pytest.mark.skipif(not DSN, reason="Requires disposable local PostgreSQL")


@pytest.fixture
def database(tmp_path):
    yield from canonical_database.__wrapped__(tmp_path)


def test_inventory_preserves_identity_and_does_not_fabricate_consent(database):
    repo, scope, *_ = database
    before = enroll(database)
    with repo._connect() as conn:
        for statement in financial_preparation_schema(repo.schema):
            conn.execute(statement)
        lifecycle = conn.execute(f"SELECT * FROM {repo.p}canonical_analysis_lifecycle").fetchone()
        assert lifecycle["state"] == "legacy_accepted"
        assert lifecycle["accepted_version"] is None
        assert conn.execute(f"SELECT count(*) AS n FROM {repo.p}financial_acceptance_operations").fetchone()["n"] == 0
        assert conn.execute(f"SELECT count(*) AS n FROM {repo.p}financial_preparation_capabilities WHERE enabled").fetchone()["n"] == 0
    assert repo.read(scope)["movement_ids"] == before["movement_ids"]


def test_existing_job_intent_cannot_be_rewritten(database):
    repo, scope, *_ = database
    with pytest.raises(Exception, match="intent is immutable"), repo._connect() as conn:
        conn.execute(f"UPDATE {repo.p}conversion_jobs SET financial_intent='explicit' WHERE job_id=%s", (scope.job_id,))


def test_old_worker_cannot_alias_an_explicit_import_to_an_existing_source(database):
    repo, original_scope, _, _, batches, _ = database
    original = enroll(database)
    prepared, _ = prepare(database)
    key = uuid4().hex
    batch = ConversionBatch.create(identity_type="user", identity_id=prepared.actor_id, files_count=1, idempotency_key=key)
    job = replace(batches.get(prepared.job_id).job, job_id="job_"+key, batch_id=batch.batch_id, idempotency_key=key)
    batches.create(batch=batch, jobs=[job])
    # Old completion tries to reuse a result before the new job is adopted.
    with pytest.raises(Exception, match="cannot reuse another financial source"), repo._connect() as conn:
        conn.execute(f"UPDATE {repo.p}conversion_jobs SET result_analysis_id=%s WHERE job_id=%s",
                     (original_scope.analysis_id, job.job_id))
    assert batches.get(job.job_id).result is None
    assert repo.read(original_scope)["movement_ids"] == original["movement_ids"]
    assert CanonicalProService(repo, None).read(prepared)["financial_lifecycle"] == "candidate"


def test_explicit_capability_does_not_change_free_job_lifecycle(database):
    repo, scope, *_ = database
    with repo._connect() as conn:
        conn.execute(f'''INSERT INTO {repo.p}financial_preparation_capabilities(organization_id,capability,enabled)
            VALUES(%s,'explicit_v1',TRUE)''', (scope.organization_id,))
        assert conn.execute(f"SELECT product FROM {repo.p}conversion_jobs WHERE job_id=%s", (scope.job_id,)).fetchone()["product"] == "free"
    enroll(database)
    with repo._connect() as conn:
        assert conn.execute(f"SELECT state FROM {repo.p}canonical_analysis_lifecycle WHERE analysis_id=%s",
                            (scope.analysis_id,)).fetchone()["state"] == "legacy_accepted"


def test_enabling_central_does_not_change_late_converter_adoption(database):
    repo, scope, *_ = database
    with repo._connect() as conn:
        conn.execute(f"UPDATE {repo.p}conversion_jobs SET product='pro' WHERE job_id=%s", (scope.job_id,))
        conn.execute(f'''INSERT INTO {repo.p}financial_preparation_capabilities(organization_id,capability,enabled)
            VALUES(%s,'explicit_v1',TRUE)''', (scope.organization_id,))
    enroll(database)
    with repo._connect() as conn:
        assert conn.execute(f"SELECT financial_intent FROM {repo.p}conversion_jobs WHERE job_id=%s",
                            (scope.job_id,)).fetchone()["financial_intent"] == "legacy"
        assert conn.execute(f"SELECT state FROM {repo.p}canonical_analysis_lifecycle WHERE analysis_id=%s",
                            (scope.analysis_id,)).fetchone()["state"] == "legacy_accepted"
        conn.execute(f"UPDATE {repo.p}financial_preparation_capabilities SET enabled=FALSE")
        conn.execute(f"UPDATE {repo.p}canonical_analyses SET read_enabled=TRUE,edit_enabled=TRUE,ui_enabled=TRUE")
        flags = conn.execute(f"SELECT read_enabled,edit_enabled,ui_enabled FROM {repo.p}canonical_analyses").fetchone()
        assert all(flags.values())


def prepare(database, *, account=None):
    repo, original_scope, original, _, batches, organization = database
    actor = original_scope.actor_id
    repo.test_access.activate_user_plan(user_id=actor, plan_code="essencial")
    with repo._connect() as conn:
        conn.execute(f'''INSERT INTO {repo.p}financial_preparation_capabilities(organization_id,capability,enabled)
            VALUES(%s,'explicit_v1',TRUE) ON CONFLICT DO NOTHING''', (original_scope.organization_id,))
    identity = repo.test_access.resolve_identity(anonymous_fingerprint=None, user_token=repo.test_user.token)
    key = uuid4().hex
    batch = ConversionBatch.create(identity_type="user", identity_id=actor, files_count=1, idempotency_key=key)
    job = replace(batches.get(original_scope.job_id).job, job_id="job_"+key, batch_id=batch.batch_id,
                  idempotency_key=key, product="pro", identity=identity, financial_intent="explicit")
    batches.create(batch=batch, jobs=[job])
    organization.save_context(actor, job_id=job.job_id, client_id=original_scope.client_id, account_id=None,
                              period_ids=[], expected_version=0)
    for transition in (batches.mark_uploaded, batches.mark_queued, batches.mark_running):
        transition(job.job_id)
    content = deepcopy(original)
    content["analysis_id"] = "an_"+key
    batches.mark_completed(job.job_id, result=ConversionJobResultReference(
        analysis_id=content["analysis_id"], payload={"analysis": content}))
    scope = MovementScope(actor, original_scope.organization_id, job.job_id, content["analysis_id"], original_scope.client_id)
    repo.ingest(scope, content, currency="BRL", product="pro", new_analysis=True,
                rollout=CanonicalRollout(True, frozenset({scope.organization_id})))
    account = account or organization.save_account(actor, client_id=scope.client_id, name="Conta sintética",
                                                   bank_code="001", branch="0001", account_number=key[:6])["id"]
    with repo._connect() as conn:
        conn.execute(f"UPDATE {repo.p}bank_movements SET account_id=%s WHERE analysis_id=%s", (account, scope.analysis_id))
    return scope, account


def review(repo, scope):
    return repo.apply(scope, [], expected_version=repo.read(scope)["version"], operation_id=uuid4().hex,
                      channel="pro", mark_reviewed=True, editing_context="preparation")


def test_prepare_review_and_explicit_acceptance_preserve_uuid_and_retry(database):
    repo = database[0]
    scope, _ = prepare(database)
    api = FinancialIncorporations(repo)
    initial = CanonicalProService(repo, None).read(scope)
    assert initial["financial_lifecycle"] == "prepared"
    assert FinancialCenterService(repo).month(scope.actor_id, scope.client_id)["movements"] == []
    assert not api.preview(scope.actor_id, [scope.analysis_id])["can_confirm"]
    review(repo, scope)
    assert FinancialCenterService(repo).month(scope.actor_id, scope.client_id)["movements"] == []
    preview = api.preview(scope.actor_id, [scope.analysis_id])
    assert preview["can_confirm"]
    receipt = api.confirm(scope.actor_id, preview["token"], "accept-once")
    assert api.confirm(scope.actor_id, preview["token"], "accept-once") == receipt
    assert api.receipt(scope.actor_id, "accept-once") == receipt
    assert receipt["accepted_count"] == 1
    assert repo.read(scope)["movement_ids"] == initial["movement_ids"]
    assert len(FinancialCenterService(repo).month(scope.actor_id, scope.client_id)["movements"]) == 1
    with repo._connect() as conn:
        conn.execute(f"UPDATE {repo.p}financial_preparation_capabilities SET enabled=FALSE WHERE organization_id=%s",
                     (scope.organization_id,))
    assert api.receipt(scope.actor_id, "accept-once") == receipt
    with pytest.raises(AnalysisEditConflictError):
        review(repo, scope)
    with repo._connect() as conn:
        conn.execute(f"UPDATE {repo.p}canonical_analyses SET read_enabled=FALSE WHERE analysis_id=%s", (scope.analysis_id,))
    with pytest.raises(AnalysisEditConflictError):
        CanonicalProService(repo, None).read(scope)


def test_edit_invalidates_preview_and_requires_review_again(database):
    repo = database[0]
    scope, _ = prepare(database)
    api = FinancialIncorporations(repo)
    review(repo, scope)
    preview = api.preview(scope.actor_id, [scope.analysis_id])
    repo.apply(scope, [{"row_id": "stable", "description": "Correção", "date": "2026-04-01", "credit": 10}], expected_version=2,
               operation_id="edit-prepared", channel="pro", editing_context="preparation")
    with pytest.raises(AnalysisEditConflictError):
        api.confirm(scope.actor_id, preview["token"], "stale")
    assert not api.preview(scope.actor_id, [scope.analysis_id])["can_confirm"]


def test_other_acceptance_invalidates_preview_and_overlap_does_not_overwrite(database):
    repo = database[0]
    first, account = prepare(database)
    second, _ = prepare(database, account=account)
    api = FinancialIncorporations(repo)
    review(repo, first)
    review(repo, second)
    a = api.preview(first.actor_id, [first.analysis_id])
    b = api.preview(first.actor_id, [second.analysis_id])
    api.confirm(first.actor_id, a["token"], "first")
    with pytest.raises(AnalysisEditConflictError):
        api.confirm(first.actor_id, b["token"], "second")
    preview = api.preview(first.actor_id, [second.analysis_id])
    assert "ambiguous_overlap" in preview["documents"][0]["blockers"]
    assert repo.read(second)["preview_transactions"][0]["amount"] == 10


def test_preview_expiry_and_foreign_actor_fail_closed(database):
    repo = database[0]
    scope, _ = prepare(database)
    api = FinancialIncorporations(repo)
    review(repo, scope)
    preview = api.preview(scope.actor_id, [scope.analysis_id])
    with repo._connect() as conn:
        conn.execute(f"UPDATE {repo.p}financial_acceptance_previews SET expires_at=clock_timestamp() WHERE token=%s", (preview["token"],))
    with pytest.raises(AnalysisEditConflictError):
        api.confirm(scope.actor_id, preview["token"], "expired")
    with pytest.raises(AnalysisNotFoundError):
        api.preview(scope.actor_id, ["an_unknown"])
    foreign = repo.test_access.register_user(name="Other office", email="other-office@example.test", password="strong-password")
    repo.test_access.activate_user_plan(user_id=foreign.user_id, plan_code="essencial")
    database[-1].save_client(foreign.user_id, name="Foreign client", tax_id="98765432100")
    with repo._connect() as conn:
        conn.execute(f'''INSERT INTO {repo.p}financial_preparation_capabilities(organization_id,capability,enabled)
            SELECT id,'explicit_v1',TRUE FROM {repo.p}pro_organizations WHERE owner_user_id=%s''', (foreign.user_id,))
    with pytest.raises(AnalysisNotFoundError):
        api.preview(foreign.user_id, [scope.analysis_id])


@pytest.mark.parametrize("same_operation", [True, False])
def test_concurrent_confirmations_accept_once_and_retry_returns_receipt(database, same_operation):
    repo = database[0]
    scope, _ = prepare(database)
    api = FinancialIncorporations(repo)
    review(repo, scope)
    preview = api.preview(scope.actor_id, [scope.analysis_id])
    def confirm(operation):
        try:
            return api.confirm(scope.actor_id, preview["token"], operation)
        except AnalysisEditConflictError:
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        calls = [pool.submit(confirm, "concurrent" if same_operation else f"concurrent-{index}") for index in range(2)]
        receipts = [call.result(timeout=30) for call in calls]
    if same_operation:
        assert receipts[0] == receipts[1] and receipts[0] is not None
    else:
        assert sum(receipt is not None for receipt in receipts) == 1
    with repo._connect() as conn:
        assert conn.execute(f"SELECT count(*) AS n FROM {repo.p}financial_acceptance_members").fetchone()["n"] == 1
        with pytest.raises(Exception, match="immutable"):
            conn.execute(f"UPDATE {repo.p}financial_acceptance_operations SET response='{{}}'")


def test_reprocessing_candidate_and_old_visibility_writer_do_not_replace_financial(database):
    repo = database[0]
    scope, account = prepare(database)
    api = FinancialIncorporations(repo)
    review(repo, scope)
    api.confirm(scope.actor_id, api.preview(scope.actor_id, [scope.analysis_id])["token"], "original")
    before = repo.read(scope)
    candidate, _ = prepare(database, account=account)
    assert CanonicalProService(repo, None).read(candidate)["financial_lifecycle"] == "candidate"
    with repo._connect() as conn:
        conn.execute(f"UPDATE {repo.p}canonical_analyses SET read_enabled=TRUE,edit_enabled=TRUE,ui_enabled=TRUE WHERE analysis_id=%s",
                     (candidate.analysis_id,))
        flags = conn.execute(f"SELECT read_enabled,edit_enabled,ui_enabled FROM {repo.p}canonical_analyses WHERE analysis_id=%s",
                             (candidate.analysis_id,)).fetchone()
        assert not any(flags.values())
    review(repo, candidate)
    assert "ambiguous_overlap" in api.preview(scope.actor_id, [candidate.analysis_id])["documents"][0]["blockers"]
    assert repo.read(scope) == before
    assert len(FinancialCenterService(repo).month(scope.actor_id, scope.client_id)["movements"]) == 1


def test_gap_between_independent_statements_is_not_an_overlap(database):
    repo = database[0]
    first, account = prepare(database)
    second, _ = prepare(database, account=account)
    middle, _ = prepare(database, account=account)
    for scope, day in ((first, "01"), (second, "20"), (middle, "10")):
        repo.apply(scope, [{"row_id": "stable", "description": "Movimento", "date": f"2026-04-{day}", "credit": 10}],
                   expected_version=1, operation_id=uuid4().hex, channel="pro", editing_context="preparation")
        review(repo, scope)
    api = FinancialIncorporations(repo)
    for scope in (first, second):
        preview = api.preview(scope.actor_id, [scope.analysis_id])
        api.confirm(scope.actor_id, preview["token"], uuid4().hex)
    assert api.preview(middle.actor_id, [middle.analysis_id])["can_confirm"]


def test_destination_correction_is_atomic_audited_and_invalidates_review(database):
    repo, _, _, _, _, organization = database
    scope, account = prepare(database)
    api = FinancialIncorporations(repo)
    review(repo, scope)
    preview = api.preview(scope.actor_id, [scope.analysis_id])
    client = organization.save_client(scope.actor_id, name="Destino corrigido", tax_id="11222333000181")
    target = organization.save_account(scope.actor_id, client_id=client["id"], name="Conta correta",
                                       bank_code="001", branch="1234", account_number="12345")
    movement = preview["documents"][0]["movements"][0]["id"]
    args = dict(client_id=client["id"], accounts={movement: target["id"]}, expected_version=2,
                expected_context_version=1, operation_id="destination-once")
    result = api.identify(scope.actor_id, scope.analysis_id, **args)
    assert api.identify(scope.actor_id, scope.analysis_id, **args) == result
    corrected = replace(scope, client_id=client["id"])
    assert result["version"] == 3 and result["context_version"] == 2
    assert repo.read(corrected)["movement_ids"]["stable"] == movement
    assert not repo.read(corrected).get("reviewed_at")
    with repo._connect() as conn:
        row = conn.execute(f"SELECT * FROM {repo.p}bank_movements WHERE id=%s", (movement,)).fetchone()
        assert row["account_id"] == target["id"] and row["client_id"] == client["id"]
        assert row["review_state"] == "pending"
        audit = conn.execute(f"SELECT * FROM {repo.p}movement_revisions WHERE operation_id='destination-once'").fetchone()
        assert audit["before_value"]["account_id"] == account
        assert audit["after_value"]["account_id"] == target["id"]
    with pytest.raises(AnalysisEditConflictError):
        api.confirm(scope.actor_id, preview["token"], "old-destination")
    assert FinancialCenterService(repo).month(scope.actor_id, client["id"])["movements"] == []
    with pytest.raises(AnalysisEditConflictError):
        api.identify(scope.actor_id, scope.analysis_id, **{**args, "operation_id": "stale"})
    review(repo, corrected)
    api.confirm(scope.actor_id, api.preview(scope.actor_id, [scope.analysis_id])["token"], "corrected")
    with pytest.raises(AnalysisEditConflictError):
        api.identify(scope.actor_id, scope.analysis_id, **{**args, "expected_version": 4,
                     "expected_context_version": 2, "operation_id": "already-accepted"})


@pytest.mark.real_http
def test_destination_registers_client_and_account_once_with_the_document(database, monkeypatch):
    from app.dependencies import get_access_control_service
    from app.main import app
    from app.routers.financial_incorporations import service
    from tests.http_runtime import LoopbackClient, serve_http

    repo, _, _, _, _, organization = database
    scope, account = prepare(database)
    movement = repo.read(scope)["movement_ids"]["stable"]
    before = organization.catalog(scope.actor_id)
    args = dict(client_id=None, new_client={"name": "Empresa em identificação"},
                new_accounts={"draft-account": {"name": "Conta nova", "bank_code": "341",
                                                "branch": "0001", "account_number": "00123-4"}},
                accounts={movement: "draft-account"}, expected_version=1, expected_context_version=1,
                operation_id="create-destination")
    monkeypatch.setitem(app.dependency_overrides, get_access_control_service, lambda: repo.test_access)
    monkeypatch.setitem(app.dependency_overrides, service, lambda: FinancialIncorporations(repo))
    monkeypatch.setenv("CORS_ALLOW_ORIGINS", "http://localhost:3000")
    headers = {"Authorization": f"Bearer {repo.test_user.token}", "Origin": "http://localhost:3000", "X-OFX-Pro-Client": "web"}
    url = f"/api/pro/financial-incorporations/{scope.analysis_id}/destination"
    with serve_http(app) as base_url, LoopbackClient(base_url=base_url, headers=headers) as http:
        failed = http.post(url, json={**args, "accounts": {movement: account}, "new_accounts": {}})
        assert failed.status_code == 404, failed.text
        assert organization.catalog(scope.actor_id) == before
        first = http.post(url, json=args)
        assert first.status_code == 200, first.text
        saved = first.json()
        retry = http.post(url, json=args)
        assert retry.status_code == 200 and retry.json() == saved
    catalog = organization.catalog(scope.actor_id)
    assert len(catalog["clients"]) == len(before["clients"]) + 1
    assert len(catalog["accounts"]) == len(before["accounts"]) + 1
    assert organization.contexts(scope.actor_id, [scope.job_id])[scope.job_id]["client_id"] == saved["client_id"]
    assert repo.read(replace(scope, client_id=saved["client_id"]))["movement_ids"]["stable"] == movement


def test_destination_requires_complete_mapping_to_owned_company_accounts(database):
    repo, _, _, _, _, organization = database
    scope, account = prepare(database)
    api = FinancialIncorporations(repo)
    movement = repo.read(scope)["movement_ids"]["stable"]
    args = dict(client_id=scope.client_id, accounts={movement: account}, expected_version=1,
                expected_context_version=1, operation_id="identify")
    for changes in ({"accounts": {}}, {"accounts": {movement: "foreign"}}, {"client_id": "foreign"}):
        with pytest.raises((ValueError, AnalysisNotFoundError)):
            api.identify(scope.actor_id, scope.analysis_id, **{**args, **changes})
    assert repo.read(scope)["version"] == 1
    with pytest.raises(Exception, match="Canonical scope"), repo._connect() as conn:
        conn.execute(f"UPDATE {repo.p}canonical_analyses SET client_id=NULL WHERE analysis_id=%s", (scope.analysis_id,))
    with pytest.raises(Exception, match="versioned command"), repo._connect() as conn:
        conn.execute(f"UPDATE {repo.p}pro_conversion_contexts SET account_id=%s WHERE job_id=%s", (account, scope.job_id))


def test_import_intent_requires_capability_but_converter_intent_remains_legacy(database):
    repo, original, _, _, batches, _ = database
    scope, _ = prepare(database)
    explicit = batches.get(scope.job_id).job
    key = uuid4().hex
    batch = ConversionBatch.create(identity_type="user", identity_id=scope.actor_id, files_count=1, idempotency_key=key)
    converter = replace(explicit, job_id="job_"+key, batch_id=batch.batch_id, idempotency_key=key, financial_intent="legacy")
    batches.create(batch=batch, jobs=[converter])
    assert batches.get(converter.job_id).job.financial_intent == "legacy"
    with repo._connect() as conn:
        conn.execute(f"UPDATE {repo.p}financial_preparation_capabilities SET enabled=FALSE")
    key = uuid4().hex
    batch = ConversionBatch.create(identity_type="user", identity_id=scope.actor_id, files_count=1, idempotency_key=key)
    rejected = replace(explicit, job_id="job_"+key, batch_id=batch.batch_id, idempotency_key=key)
    with pytest.raises(ValueError, match="não está habilitada"):
        batches.create(batch=batch, jobs=[rejected])
    assert batches.get(rejected.job_id) is None


def test_preview_can_overlap_source_reads_and_autosave_without_deadlock(database):
    repo = database[0]
    scope, _ = prepare(database)
    api = FinancialIncorporations(repo)
    def read_or_preview(index):
        if index % 3 == 0:
            return CanonicalProService(repo, None).read(scope)
        if index % 3 == 1:
            return api.preview(scope.actor_id, [scope.analysis_id])
        current = repo.read(scope)
        try:
            return repo.apply(scope, [{"row_id": "stable", "description": f"Correção {index}", "date": "2026-04-01", "credit": 10}],
                expected_version=current["version"], operation_id=uuid4().hex, channel="pro", editing_context="preparation")
        except AnalysisEditConflictError:
            return "version conflict"
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(read_or_preview, range(24), timeout=45))
    assert len(results) == 24
    assert FinancialCenterService(repo).month(scope.actor_id, scope.client_id)["movements"] == []


def test_reading_first_document_while_worker_completes_next_in_same_batch(database):
    repo, original_scope, original, _, batches, organization = database
    prepared, _ = prepare(database)
    model = batches.get(prepared.job_id).job
    key = uuid4().hex
    batch = ConversionBatch.create(identity_type="user", identity_id=prepared.actor_id, files_count=2, idempotency_key=key)
    jobs = [replace(model, job_id=f"job_{key}_{i}", batch_id=batch.batch_id, idempotency_key=f"{key}_{i}") for i in range(2)]
    batches.create(batch=batch, jobs=jobs)
    scopes = []
    for job in jobs:
        organization.save_context(prepared.actor_id, job_id=job.job_id, client_id=prepared.client_id,
                                  account_id=None, period_ids=[], expected_version=0)
        for transition in (batches.mark_uploaded, batches.mark_queued, batches.mark_running):
            transition(job.job_id)
        scopes.append(replace(prepared, job_id=job.job_id, analysis_id="an_"+job.job_id))
    first = deepcopy(original)
    first["analysis_id"] = scopes[0].analysis_id
    batches.mark_completed(jobs[0].job_id, result=ConversionJobResultReference(
        analysis_id=first["analysis_id"], payload={"analysis": first}))
    repo.ingest(scopes[0], first, currency="BRL", product="pro", new_analysis=True,
                rollout=CanonicalRollout(True, frozenset({prepared.organization_id})))
    started, release = Event(), Event()
    def complete(conn, record):
        started.set()
        assert release.wait(5)
        repo._source(conn, scopes[1])
    batches.canonical_completion = complete
    with ThreadPoolExecutor(max_workers=2) as pool:
        completing = pool.submit(batches.mark_completed, jobs[1].job_id,
            result=ConversionJobResultReference(analysis_id=scopes[1].analysis_id, payload={"analysis": original}))
        assert started.wait(5)
        reading = pool.submit(CanonicalProService(repo, None).read, scopes[0])
        sleep(.15)  # Allow the reader to contend while completion holds the batch.
        release.set()
        assert completing.result(timeout=15).status.value == "completed"
        assert reading.result(timeout=15)["financial_lifecycle"] == "prepared"


def test_additive_downgrade_and_upgrade_preserve_consent(database, monkeypatch):
    from alembic import command
    from alembic.config import Config
    repo = database[0]
    scope, _ = prepare(database)
    api = FinancialIncorporations(repo)
    review(repo, scope)
    token = api.preview(scope.actor_id, [scope.analysis_id])["token"]
    receipt = api.confirm(scope.actor_id, token, "before-rollback")
    monkeypatch.setenv("DATABASE_URL", DSN)
    monkeypatch.setenv("DATABASE_SCHEMA", repo.schema)
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    command.downgrade(config, "20261128_01")
    assert api.receipt(scope.actor_id, "before-rollback") == receipt
    command.upgrade(config, "head")
    assert api.confirm(scope.actor_id, token, "before-rollback") == receipt
    assert CanonicalProService(repo, None).read(scope)["financial_lifecycle"] == "accepted"


def test_paid_grace_allows_read_but_blocks_writes_and_expired_access(database):
    repo = database[0]
    scope, _ = prepare(database)
    api = FinancialIncorporations(repo)
    review(repo, scope)
    receipt = api.confirm(scope.actor_id, api.preview(scope.actor_id, [scope.analysis_id])["token"], "retained")
    with pytest.raises(Exception, match="retained"), repo._connect() as conn:
        conn.execute(f"DELETE FROM {repo.p}conversion_jobs WHERE job_id=%s", (scope.job_id,))
    end = datetime.now(timezone.utc) - timedelta(days=1)
    with repo._connect() as conn:
        conn.execute(f"UPDATE {repo.p}user_plan_subscriptions SET status='ended',ended_at=%s WHERE user_id=%s",
                     (end.isoformat(), scope.actor_id))
    assert len(FinancialCenterService(repo).month(scope.actor_id, scope.client_id)["movements"]) == 1
    assert api.receipt(scope.actor_id, "retained") == receipt
    with pytest.raises(AnalysisAccessDeniedError):
        api.preview(scope.actor_id, [scope.analysis_id])
    with repo._connect() as conn:
        conn.execute(f"UPDATE {repo.p}user_plan_subscriptions SET ended_at=%s WHERE user_id=%s",
                     ((end - timedelta(days=31)).isoformat(), scope.actor_id))
    with pytest.raises(AnalysisAccessDeniedError):
        api.receipt(scope.actor_id, "retained")
    with pytest.raises(AnalysisAccessDeniedError):
        FinancialCenterService(repo).month(scope.actor_id, scope.client_id)
