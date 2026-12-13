"""Document review uses the same versioned authority as converter review."""
import pytest

from app.application.canonical_pro import CanonicalProService
from app.application.financial_center import FinancialCenterService
from app.application.financial_incorporations import FinancialIncorporations
from tests.test_financial_preparation_postgres import DSN, prepare, review
from tests.test_financial_preparation_postgres import database as preparation_database

database = preparation_database
pytestmark = pytest.mark.skipif(not DSN, reason='Requires disposable PostgreSQL')


def test_review_returns_full_snapshot_and_owner_scoped_receipt(database):
    from fastapi import HTTPException

    from app.routers.document_work import SaveRequest, operation, review_document, save
    scope, _ = prepare(database)
    adapter = FinancialIncorporations(database[0])
    result = review_document(scope.analysis_id, owner=scope.actor_id, adapter=adapter)
    assert result['analysis']['preview_transactions'][0]['transaction_id'] == 'stable'
    assert result['analysis']['opening_balance'] == 100
    assert result['analysis']['version'] == result['version']
    request = SaveRequest(expected_version=result['version'], operation_id='full-review',
                          editing_context='preparation', edits=[{
                              'movement_id': result['analysis']['movement_ids']['stable'],
                              'date': '2026-04-01', 'description': 'Conferido', 'credit': 10,
                              'document_number': '000123',
                          }])
    saved = save(scope.analysis_id, request, owner=scope.actor_id, adapter=adapter)
    assert save(scope.analysis_id, request, owner=scope.actor_id, adapter=adapter) == saved
    assert operation(scope.analysis_id, 'full-review', owner=scope.actor_id, adapter=adapter) == saved
    assert review_document(scope.analysis_id, owner=scope.actor_id, adapter=adapter)['analysis'][
        'preview_transactions'][0]['document_number'] == '000123'
    for callback in [lambda: review_document(scope.analysis_id, owner='other', adapter=adapter),
                     lambda: operation(scope.analysis_id, 'full-review', owner='other', adapter=adapter)]:
        with pytest.raises(HTTPException) as exc:
            callback()
        assert exc.value.status_code == 404


@pytest.mark.parametrize('accepted', [False, True])
def test_insert_inherits_explicit_anchor_destination_without_fabricating_source(database, accepted):
    from app.routers.document_work import SaveRequest, save
    scope, account = prepare(database)
    repo = database[0]
    adapter = FinancialIncorporations(repo)
    if accepted:
        review(repo, scope)
        adapter.confirm(scope.actor_id, adapter.preview(scope.actor_id, [scope.analysis_id])['token'], 'accept')
    before = CanonicalProService(repo, None).read(scope)
    save(scope.analysis_id, SaveRequest(expected_version=before['version'], operation_id='insert',
         editing_context='financial' if accepted else 'preparation', reason='Movimento omitido no extrato',
         edits=[{'action': 'insert', 'transaction_id': 'manual', 'anchor_transaction_id': 'stable',
                 'date': '2026-04-02', 'description': 'Incluído manualmente', 'credit': 20}]),
         owner=scope.actor_id, adapter=adapter)
    with repo._connect() as conn:
        row = conn.execute(f"SELECT * FROM {repo.p}bank_movements WHERE analysis_id=%s AND legacy_id='manual'",
                           (scope.analysis_id,)).fetchone()
        assert row['account_id'] == account
        assert not row['provenance'].get('source_regions')
        assert not row['provenance'].get('source_page')
    financial = FinancialCenterService(repo).month(scope.actor_id, scope.client_id)
    assert len(financial['movements']) == (2 if accepted else 0)


def test_accepted_document_type_change_cannot_remove_financial_movements(database):
    from fastapi import HTTPException

    from app.routers.document_work import SaveRequest, save
    scope, _ = prepare(database)
    repo = database[0]
    adapter = FinancialIncorporations(repo)
    review(repo, scope)
    adapter.confirm(scope.actor_id, adapter.preview(scope.actor_id, [scope.analysis_id])['token'], 'accept')
    before = CanonicalProService(repo, None).read(scope)
    with pytest.raises(HTTPException) as exc:
        save(scope.analysis_id, SaveRequest(expected_version=before['version'], operation_id='change-type',
             editing_context='financial', reason='Tipo incorreto', document_type='bank_receipt'),
             owner=scope.actor_id, adapter=adapter)
    assert exc.value.status_code == 400
    assert CanonicalProService(repo, None).read(scope)['version'] == before['version']


def test_prepared_type_change_can_restore_same_rows_and_requires_new_review(database):
    from app.routers.document_work import SaveRequest, review_document, save
    scope, _ = prepare(database)
    repo = database[0]
    adapter = FinancialIncorporations(repo)
    original = CanonicalProService(repo, None).read(scope)
    for index, kind in enumerate(['bank_receipt', 'bank_statement']):
        save(scope.analysis_id, SaveRequest(expected_version=index + 1, operation_id='type-'+kind,
             editing_context='preparation', document_type=kind), owner=scope.actor_id, adapter=adapter)
        current = review_document(scope.analysis_id, owner=scope.actor_id, adapter=adapter)
        assert not current['reviewed']
        assert len(current['movements']) == index
        assert current['analysis']['document_type'] == kind
    assert current['analysis']['movement_ids'] == original['movement_ids']
    assert current['analysis']['preview_transactions'][0]['amount'] == 10
    assert len(current['analysis']['document_type_history']) == 2


def test_unknown_anchor_rejected_without_leaving_manual_rows(database):
    from fastapi import HTTPException

    from app.routers.document_work import SaveRequest, save
    scope, _ = prepare(database)
    repo = database[0]
    adapter = FinancialIncorporations(repo)
    with pytest.raises(HTTPException) as exc:
        save(scope.analysis_id, SaveRequest(expected_version=1, operation_id='bad-anchor', editing_context='preparation',
             edits=[{'action': 'insert', 'transaction_id': 'manual', 'anchor_transaction_id': 'another-document',
                     'date': '2026-04-01', 'description': 'Manual', 'credit': 5}]), owner=scope.actor_id, adapter=adapter)
    assert exc.value.status_code == 400
    assert CanonicalProService(repo, None).read(scope)['version'] == 1


def test_evidence_documents_are_reviewable_but_never_selectable_for_bank_incorporation(database, monkeypatch):
    from dataclasses import replace
    from types import SimpleNamespace
    from uuid import uuid4

    from fastapi import HTTPException

    from app.application.conversion.contracts.jobs import ConversionJobResultReference
    from app.application.conversion.conversion_batch import ConversionBatch
    from app.application.document_work import DocumentWork
    from app.routers import office_documents
    from app.routers.document_work import review_document

    scope, _ = prepare(database)
    repo, _, _, _, batches, organization = database
    key = uuid4().hex
    batch = ConversionBatch.create(identity_type='user', identity_id=scope.actor_id, files_count=1, idempotency_key=key)
    job = replace(batches.get(scope.job_id).job, batch_id=batch.batch_id, job_id='job_'+key, idempotency_key=key)
    batches.create(batch=batch, jobs=[job])
    for transition in (batches.mark_uploaded, batches.mark_queued, batches.mark_running):
        transition(job.job_id)
    analysis = {'analysis_id': 'an_'+key, 'document_type': 'bank_receipt', 'preview_transactions': [],
                'financial_document': {'document_type': 'bank_receipt', 'observations': []}}
    batches.mark_completed(job.job_id, result=ConversionJobResultReference(
        analysis_id=analysis['analysis_id'], payload={'analysis': analysis}))
    monkeypatch.setattr(office_documents, 'current_record', lambda record, *args: record)
    adapter = FinancialIncorporations(repo)
    details = review_document(analysis['analysis_id'], owner=scope.actor_id, adapter=adapter,
                              batches=SimpleNamespace(repository=batches), organization=organization)
    assert details['review_only'] and details['analysis']['financial_document'] == analysis['financial_document']
    queue = DocumentWork(repo).list(scope.actor_id)
    item = next(item for item in queue['items'] if item['job_id'] == job.job_id)
    assert item['analysis_id'] == analysis['analysis_id'] and not item['can_send']
    assert item['work_status'] == 'identity'
    with pytest.raises(HTTPException) as exc:
        review_document(analysis['analysis_id'], owner='other', adapter=adapter,
                        batches=SimpleNamespace(repository=batches), organization=organization)
    assert exc.value.status_code == 404


def test_restore_after_identification_preserves_a_valid_financial_destination(database):
    scope, account = prepare(database)
    repo = database[0]
    adapter = FinancialIncorporations(repo)
    repo.apply(scope, [{'action': 'insert', 'transaction_id': 'manual', 'anchor_transaction_id': 'stable',
                       'date': '2026-04-02', 'description': 'Manual', 'credit': 20}], expected_version=1,
               operation_id='insert', channel='pro', editing_context='preparation')
    deleted = repo.apply(scope, [{'row_id': 'stable', 'action': 'delete'}], expected_version=2,
                         operation_id='delete', channel='pro', editing_context='preparation')
    adapter.identify(scope.actor_id, scope.analysis_id, client_id=scope.client_id,
                     accounts={deleted['movement_ids']['manual']: account}, expected_version=3,
                     expected_context_version=1, operation_id='identify')
    review(repo, scope)
    adapter.confirm(scope.actor_id, adapter.preview(scope.actor_id, [scope.analysis_id])['token'], 'accept')
    repo.apply(scope, [{'row_id': 'stable', 'action': 'restore', 'date': '2026-04-01', 'description': 'Original',
                        'credit': 10}], expected_version=5, operation_id='restore', channel='pro',
               editing_context='financial', correction_reason='Conferido no original')
    with repo._connect() as conn:
        restored = conn.execute(f"SELECT account_id FROM {repo.p}bank_movements WHERE analysis_id=%s AND legacy_id='stable'",
                                (scope.analysis_id,)).fetchone()
        assert restored['account_id'] == account
    assert len(FinancialCenterService(repo).month(scope.actor_id, scope.client_id)['movements']) == 2
