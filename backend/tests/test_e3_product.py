from dataclasses import asdict, replace
from datetime import date
from uuid import uuid4

import pytest
from fastapi import HTTPException
from psycopg.types.json import Jsonb

from app.application.canonical_pro import CanonicalProService
from app.application.document_work import DocumentWork
from app.application.financial_center import FinancialCenterService
from app.application.financial_incorporations import FinancialIncorporations
from tests.test_financial_preparation_postgres import DSN, prepare
from tests.test_financial_preparation_postgres import database as preparation_database

database = preparation_database

pytestmark = pytest.mark.skipif(not DSN, reason='Requires disposable PostgreSQL')


def test_global_queue_and_confirmed_finance_use_same_source(database):
    scope, snapshot = prepare(database)
    repo = database[0]
    work = DocumentWork(repo)
    queue = work.list(scope.actor_id)
    assert queue['total'] == 1
    assert queue['items'][0]['analysis_id'] == scope.analysis_id
    assert queue['counts']['pending'] == 1
    assert work.list(scope.actor_id, search='missing-file')['total'] == 0
    financial = FinancialCenterService(repo)
    assert financial.month(scope.actor_id, scope.client_id, month=date(2026,4,1))['total'] == 0


def test_queue_distinguishes_unverified_pdf_balance_from_extraction_divergence(database):
    repo = database[0]
    scope, _ = prepare(database)
    work = DocumentWork(repo)
    for metadata, expected in (
        ({}, 'unverified'),
        ({'balance_validation_status': 'review_required'}, 'review_required'),
        ({'financial_controls_validated': 1}, None),
    ):
        with repo._connect() as conn:
            conn.execute(f"""UPDATE {repo.p}canonical_analyses SET metadata=metadata||
                jsonb_build_object('file_type','pdf','pdf_processing_metrics',%s::jsonb)
                WHERE analysis_id=%s""", (Jsonb(metadata), scope.analysis_id))
        assert work.list(scope.actor_id)['items'][0]['balance_status'] == expected


def test_queue_classifies_failed_jobs_without_exposing_worker_messages(database):
    from app.application.conversion.conversion_batch import ConversionBatch

    repo, _, _, _, batches, _ = database
    scope, _ = prepare(database)
    example = batches.get(scope.job_id).job
    failures = [
        ('QuotaExceededError', 'pages', 'page_quota'),
        ('QuotaExceededError', 'document_conversion', 'conversion_quota'),
        ('monthly_pages_quota_exceeded', 'pages', 'page_quota'),
        ('pro_monthly_pages_quota_exceeded', 'document_conversion', 'page_quota'),
        ('MaxPagesPerFileExceededError', 'pages', 'file_page_limit'),
        ('InvalidFileContentError', 'pages', None),
    ]
    key = uuid4().hex
    batch = ConversionBatch.create(
        identity_type='user', identity_id=scope.actor_id, files_count=len(failures), idempotency_key=key,
    )
    jobs = [
        replace(example, job_id=f'job_{key}_{i}', batch_id=batch.batch_id,
                idempotency_key=f'{key}:{i}', identity=replace(example.identity, quota_mode=mode))
        for i, (_, mode, _) in enumerate(failures)
    ]
    batches.create(batch=batch, jobs=jobs)
    for job, (code, _, _) in zip(jobs, failures, strict=True):
        batches.mark_failed(job.job_id, code=code, message='Private worker error detail')

    items = {item['job_id']: item for item in DocumentWork(repo).list(scope.actor_id)['items']}
    assert items[scope.job_id]['failure_reason'] is None
    for job, (_, _, expected) in zip(jobs, failures, strict=True):
        assert items[job.job_id]['failure_reason'] == expected
        assert 'failure_message' not in items[job.job_id]


def test_report_totals_do_not_depend_on_page_size(database):
    from tests.test_financial_center import add_document, adopt, query
    repo, scope, *_ = database
    repo.test_access.activate_user_plan(user_id=scope.actor_id, plan_code='essencial')
    adopt(database)
    record, content = add_document(database, suffix='second')
    adopt(database, record, content)
    result = query(database, limit=1)
    assert len(result['movements']) == 1
    assert result['total'] > 1
    assert sum(row['count'] for row in result['reports']) == result['total']
    assert result['next_cursor']
    empty = query(database, search='no such movement')
    assert empty['reports'] == [] and empty['statements'] == [] and empty['total'] == 0


def test_financial_dates_and_source_filter_match_totals_and_movements(database):
    from tests.test_financial_center import add_document, adopt
    repo, scope, *_ = database
    repo.test_access.activate_user_plan(user_id=scope.actor_id, plan_code='essencial')
    adopt(database)
    record, content = add_document(database, suffix='other-source')
    adopt(database, record, content)
    service = FinancialCenterService(repo)
    included = service.month(scope.actor_id, scope.client_id, start_date=date(2026,4,1),
                             end_date=date(2026,4,1), source=scope.analysis_id)
    assert included['total'] > 0
    assert included['total'] == sum(r['count'] for r in included['reports'])
    assert {m['source']['analysis_id'] for m in included['movements']} == {scope.analysis_id}
    assert included['period'] == {'start':'2026-04-01','end':'2026-04-01'}
    same_currency = service.month(scope.actor_id, scope.client_id, start_date=date(2026,4,1),
                                  end_date=date(2026,4,1), source=scope.analysis_id, currency='BRL')
    assert same_currency['total'] == included['total']
    wrong_currency = service.month(scope.actor_id, scope.client_id, start_date=date(2026,4,1),
                                   end_date=date(2026,4,1), currency='USD')
    assert wrong_currency['total'] == 0 and wrong_currency['reports'] == []
    excluded = service.month(scope.actor_id, scope.client_id, start_date=date(2026,4,2), end_date=date(2026,4,2))
    assert excluded['total'] == 0 and excluded['statements'] == []
    with pytest.raises(ValueError):
        service.month(scope.actor_id, scope.client_id, start_date=date(2026,4,2), end_date=date(2026,4,1))


def test_financial_correction_requires_reason_at_e3_boundary(database):
    from fastapi import HTTPException

    from app.routers.document_work import SaveRequest, save
    scope, snapshot = prepare(database)
    adapter = FinancialIncorporations(database[0])
    snapshot = CanonicalProService(database[0], None).read(scope)
    with pytest.raises(HTTPException) as exc:
        save(scope.analysis_id, SaveRequest(expected_version=snapshot['version'], operation_id='reason-test',
             editing_context='financial', edits=[{'movement_id':next(iter(snapshot['movement_ids'].values())),
                                                  'description':'Correction'}]),
             owner=scope.actor_id, adapter=adapter)
    assert exc.value.status_code == 400


def test_work_detail_is_owner_scoped(database):
    from fastapi import HTTPException

    from app.routers.document_work import document
    scope, _ = prepare(database)
    adapter=FinancialIncorporations(database[0])
    own=document(scope.analysis_id, owner=scope.actor_id, adapter=adapter)
    assert own['analysis_id']==scope.analysis_id
    with pytest.raises(HTTPException) as exc:
        document(scope.analysis_id, owner='different-owner', adapter=adapter)
    assert exc.value.status_code==404


def test_delete_exact_import_blocks_old_reads_and_reuses_physical_cleanup(database, tmp_path, monkeypatch):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from app.adapters.conversion.document_store import FilesystemConversionDocumentStore
    from app.application.canonical_artifacts import CanonicalCleanupService
    from app.application.canonical_pro import canonical_objects
    from app.application.conversion.uploaded_document import ingest_uploaded_document
    from app.application.paid_document_cleanup import PaidDocumentCleanup
    from app.application.storage_service import TempAnalysisStorage
    from app.routers.document_work import document
    repo, _, _, _, batches, _ = database
    scope, _ = prepare(database)
    other, _ = prepare(database)
    originals = FilesystemConversionDocumentStore(root_dir=tmp_path / 'originals')
    raw = ingest_uploaded_document('same.csv', b'date,description,amount\n2026-01-01,Teste,10\n')
    references = [originals.store(raw), originals.store(raw)]
    records = [batches.get(scope.job_id), batches.get(other.job_id)]
    with repo._connect() as conn:
        for record, ref in zip(records, references, strict=True):
            conn.execute(f"UPDATE {repo.p}conversion_jobs SET document=%s WHERE job_id=%s",
                         (Jsonb(asdict(ref)), record.job.job_id))
    storage = TempAnalysisStorage(tmp_path / 'results')
    for result in (scope, other):
        local = storage.root_dir / result.analysis_id
        local.mkdir()
        (local / 'converted.csv').write_bytes(b'test')
    work = DocumentWork(repo)
    assert work.delete(scope.actor_id, scope.job_id, expected_version=1) is None
    assert work.delete(scope.actor_id, scope.job_id, expected_version=1) is None
    assert [d['job_id'] for d in work.list(scope.actor_id)['items']] == [other.job_id]
    with pytest.raises(HTTPException) as unavailable:
        document(scope.analysis_id, owner=scope.actor_id, adapter=FinancialIncorporations(repo))
    assert unavailable.value.status_code == 404
    assert batches.get(scope.job_id).status.value == 'expired'
    assert originals.load(references[0]).raw_bytes == raw.raw_bytes

    monkeypatch.setenv('DATABASE_URL', DSN)
    monkeypatch.setenv('DATABASE_SCHEMA', repo.schema)
    config = Config()
    config.set_main_option('script_location', str(Path(__file__).resolve().parents[1] / 'alembic'))
    command.downgrade(config, '20261201_01')
    with repo._connect() as conn:
        conn.execute(f"""UPDATE {repo.p}conversion_jobs SET status='completed',
            expires_at=clock_timestamp()+interval '1 day' WHERE job_id=%s""", (scope.job_id,))
        conn.execute(f"DELETE FROM {repo.p}conversion_jobs WHERE job_id=%s", (scope.job_id,))
    assert batches.get(scope.job_id).status.value == 'expired'

    assert CanonicalCleanupService(repo, canonical_objects(storage), storage).run() == 1
    assert PaidDocumentCleanup(repo, originals, storage).run() == 1
    assert PaidDocumentCleanup(repo, originals, storage).run() == 0
    with pytest.raises(FileNotFoundError):
        originals.load(references[0])
    assert originals.load(references[1]).raw_bytes == raw.raw_bytes
    assert not (storage.root_dir / scope.analysis_id).exists()
    assert (storage.root_dir / other.analysis_id / 'converted.csv').exists()
    command.upgrade(config, 'head')
    assert work.delete(scope.actor_id, scope.job_id, expected_version=1) is None


def test_failed_job_deletion_keeps_other_files_in_same_batch(database):
    from app.application.conversion.conversion_batch import ConversionBatch
    from app.application.document_work import DocumentDeletionBlocked

    repo, _, _, _, batches, _ = database
    scope, _ = prepare(database)
    example = batches.get(scope.job_id).job
    key = uuid4().hex
    batch = ConversionBatch.create(
        identity_type='user', identity_id=scope.actor_id, files_count=2, idempotency_key=key,
    )
    jobs = [replace(example, job_id=f'job_{key}_{i}', batch_id=batch.batch_id,
                    idempotency_key=f'{key}:{i}') for i in range(2)]
    batches.create(batch=batch, jobs=jobs)
    batches.mark_failed(jobs[0].job_id, code='test', message='Test')
    work = DocumentWork(repo)
    with pytest.raises(DocumentDeletionBlocked, match='processing'):
        work.delete(scope.actor_id, jobs[1].job_id, expected_version=None)
    work.delete(scope.actor_id, jobs[0].job_id, expected_version=None)
    snapshot = batches.get_for_owner(batch.batch_id, identity_type='user', identity_id=scope.actor_id)
    assert {job.job.job_id: job.status.value for job in snapshot.jobs} == {
        jobs[0].job_id: 'expired', jobs[1].job_id: 'uploading',
    }
    assert [d['job_id'] for d in work.list(scope.actor_id)['items'] if d['batch_id'] == batch.batch_id] == [jobs[1].job_id]


def test_delete_rechecks_ownership_and_financial_incorporation(database):
    from app.application.document_work import DocumentDeletionBlocked
    from app.application.errors import AnalysisNotFoundError
    from app.routers.document_work import DeleteDocumentRequest, delete_document
    from tests.test_financial_preparation_postgres import review

    repo = database[0]
    scope, _ = prepare(database)
    adapter = FinancialIncorporations(repo)
    work = DocumentWork(repo)
    with pytest.raises(AnalysisNotFoundError):
        work.delete(scope.actor_id, 'job_unknown', expected_version=1)
    with pytest.raises(DocumentDeletionBlocked, match='updated'):
        work.delete(scope.actor_id, scope.job_id, expected_version=2)
    assert work.list(scope.actor_id)['items'][0]['delete_blocker'] is None

    with repo._connect() as conn:
        conn.execute(f"""INSERT INTO {repo.p}pro_document_movement_links
            (id,organization_id,client_id,job_id,movement_id,source,movement_version,state,actor_id,created_at,expires_at)
            SELECT 'link-before-delete',%s,%s,j.job_id,'linked-movement','source',1,'confirmed',%s,
                clock_timestamp()::text,j.expires_at::text FROM {repo.p}conversion_jobs j WHERE j.job_id=%s
        """, (scope.organization_id, scope.client_id, scope.actor_id, scope.job_id))
    assert work.list(scope.actor_id)['items'][0]['delete_blocker'] == 'linked'
    with pytest.raises(DocumentDeletionBlocked, match='linked'):
        work.delete(scope.actor_id, scope.job_id, expected_version=1)
    with repo._connect() as conn:
        conn.execute(f"UPDATE {repo.p}pro_document_movement_links SET state='undone' WHERE id='link-before-delete'")
    assert work.list(scope.actor_id)['items'][0]['delete_blocker'] is None

    review(repo, scope)
    preview = adapter.preview(scope.actor_id, [scope.analysis_id])
    adapter.confirm(scope.actor_id, preview['token'], 'accepted-before-delete')
    with pytest.raises(HTTPException) as conflict:
        delete_document(scope.job_id, DeleteDocumentRequest(expected_version=1), scope.actor_id, adapter)
    assert conflict.value.status_code == 409
    assert conflict.value.detail['code'] == 'sent'
    assert work.list(scope.actor_id)['items'][0]['delete_blocker'] == 'sent'
    assert FinancialCenterService(repo).month(scope.actor_id, scope.client_id, month=date(2026, 4, 1))['total'] == 1


def test_cleanup_removes_expired_preview_but_preserves_retained_receipt(database):
    from app.application.financial_preparation_cleanup import cleanup_financial_preparation
    from tests.test_financial_preparation_postgres import review
    repo=database[0]
    scope, _=prepare(database)
    review(repo, scope)
    service=FinancialIncorporations(repo)
    preview=service.preview(scope.actor_id,[scope.analysis_id])
    receipt=service.confirm(scope.actor_id,preview['token'],'cleanup-retention-test')
    with repo._connect() as conn:
        conn.execute(f"UPDATE {repo.p}financial_acceptance_previews SET expires_at=clock_timestamp()-interval '1 second'")
    result=cleanup_financial_preparation(repo)
    assert result=={'expired_previews_removed':1,'expired_receipts_removed':0}
    assert service.receipt(scope.actor_id,'cleanup-retention-test')==receipt
    assert cleanup_financial_preparation(repo)['expired_previews_removed']==0
