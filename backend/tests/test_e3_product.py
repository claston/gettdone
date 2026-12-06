from datetime import date

import pytest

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
