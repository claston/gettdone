"""E3 commands reuse the canonical revision and incorporation authorities."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg.errors import DeadlockDetected, LockNotAvailable
from pydantic import BaseModel, Field

from app.application.canonical_pro import CanonicalProService
from app.application.document_work import DocumentDeletionBlocked, DocumentWork
from app.application.errors import AnalysisAccessDeniedError, AnalysisNotFoundError
from app.dependencies import get_async_conversion_report_service, get_conversion_batch_service, get_report_service
from app.routers.financial_incorporations import invoke, service
from app.routers.pro_organization import organization_owner, organization_service
from app.routers.pro_security import require_pro_browser_request
from app.schemas import ConvertEditPatch

router = APIRouter(prefix='/api/pro/document-work', tags=['Document work'])

DELETION_MESSAGES = {
    'sent': 'Este documento já foi enviado ao Financeiro. A exclusão está bloqueada.',
    'linked': 'Este documento está vinculado a um lançamento e precisa permanecer disponível para consulta.',
    'processing': 'Aguarde o processamento terminar para excluir este documento.',
    'updated': 'O documento mudou. Atualize a consulta e confira antes de excluir.',
    'busy': 'O documento está em uso. Atualize a consulta e tente excluir novamente.',
}


class DeleteDocumentRequest(BaseModel):
    expected_version: int | None = Field(ge=1, strict=True)


@router.post('/jobs/{job_id}/delete', dependencies=[Depends(require_pro_browser_request)])
def delete_document(job_id: str, request: DeleteDocumentRequest, owner=Depends(organization_owner), adapter=Depends(service)):
    try:
        DocumentWork(adapter.repo).delete(owner, job_id, expected_version=request.expected_version)
    except DocumentDeletionBlocked as exc:
        code = str(exc)
        raise HTTPException(409, detail={'code': code, 'message': DELETION_MESSAGES[code]}) from None
    except (DeadlockDetected, LockNotAvailable):
        raise HTTPException(409, detail={'code': 'busy', 'message': DELETION_MESSAGES['busy']}) from None
    except AnalysisNotFoundError:
        raise HTTPException(404, 'O documento não está disponível. Atualize a consulta.') from None
    except AnalysisAccessDeniedError:
        raise HTTPException(403, 'Seu acesso permite consultar o documento. A exclusão exige acesso ativo.') from None
    return {'deleted': True}

@router.get('')
def queue(search: str = Query('', max_length=200), client: str = Query('', max_length=128),
          status: Literal['all','pending','identity','reviewed','sent'] = 'all',
          offset: int = Query(0, ge=0, le=100000), limit: int = Query(50, ge=1, le=100),
          owner=Depends(organization_owner), adapter=Depends(service)):
    return invoke(lambda: DocumentWork(adapter.repo).list(owner, search=search, client=client,
                                                        status=status, offset=offset, limit=limit))


@router.get('/{analysis_id}')
def document(analysis_id: str, owner=Depends(organization_owner), adapter=Depends(service)):
    return read_document(analysis_id, owner, adapter)


@router.get('/{analysis_id}/review')
def review_document(analysis_id: str, owner=Depends(organization_owner), adapter=Depends(service),
                    batches=Depends(get_conversion_batch_service), organization=Depends(organization_service),
                    report=Depends(get_report_service), async_report=Depends(get_async_conversion_report_service)):
    try:
        return read_document(analysis_id, owner, adapter, full=True)
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
    # Receipts, invoices and specialized reports retain their existing document
    # authority. They are never adopted as artificial bank movements.
    with adapter.repo._connect() as conn:
        row = conn.execute(f'''SELECT j.job_id,j.created_at FROM {adapter.repo.p}conversion_jobs j
            JOIN {adapter.repo.p}conversion_batches b ON b.batch_id=j.batch_id
            WHERE j.result_analysis_id=%s AND j.financial_intent='explicit' AND j.status='completed'
                AND b.identity_id=%s AND b.identity_type='user' AND j.identity->>'identity_id'=%s
                AND j.identity->>'identity_type'='user'
                AND j.pro_document_purged_at IS NULL AND LEAST(j.expires_at,b.expires_at)>clock_timestamp()
                AND NOT EXISTS(SELECT 1 FROM {adapter.repo.p}canonical_analyses a WHERE a.analysis_id=j.result_analysis_id)''',
                (analysis_id, owner, owner)).fetchone()
        blocker = DocumentWork(adapter.repo).deletion_blocker(conn, row['job_id']) if row else None
    if row is None:
        raise HTTPException(404, 'Documento não disponível para revisão.')
    from app.routers.office_documents import current_record, owned_record
    record = current_record(owned_record(batches, owner, row['job_id']), owner, (async_report, report))
    payload = record.result.payload if record.result else {}
    analysis = payload.get('analysis') or {}
    if not analysis.get('financial_document') or analysis.get('authority'):
        raise HTTPException(404, 'A leitura deste documento não está disponível para revisão.')
    context = organization.contexts(owner, [row['job_id']]).get(row['job_id'], {
        'client_id': None, 'account_id': None, 'period_ids': [], 'version': 0})
    reviewed = bool(payload.get('reviewed_at') and
                    (not context.get('updated_at') or context['updated_at'] <= payload['reviewed_at']))
    return {'review_only': True, 'analysis_id': analysis_id, 'job_id': row['job_id'],
            'batch_id': record.job.batch_id, 'filename': record.job.document.filename,
            'analysis': analysis, 'context': context, 'reviewed': reviewed, 'imported_at': row['created_at'],
            'delete_blocker': blocker}


def read_document(analysis_id, owner, adapter, *, full=False):
    def read():
        with adapter.repo._connect() as conn:
            org = adapter._owner(conn, owner, write=False)
            documents, _ = adapter._collect(conn, owner, org, [analysis_id])
            history = conn.execute(f'''SELECT m.operation_id,m.version,m.channel,m.metadata_change,m.created_at,m.actor_id,
                u.name AS actor_name FROM {adapter.repo.p}movement_operations m
                LEFT JOIN {adapter.repo.p}users u ON u.id=m.actor_id
                WHERE m.analysis_id=%s ORDER BY m.version DESC LIMIT 100''',
                (analysis_id,)).fetchall()
            revisions = conn.execute(f"""SELECT operation_id,before_value,after_value FROM {adapter.repo.p}movement_revisions
                WHERE analysis_id=%s AND operation_id=ANY(%s) ORDER BY created_at,movement_id""",
                (analysis_id,[row['operation_id'] for row in history])).fetchall()
            for event in history:
                event['changes'] = [r for r in revisions if r['operation_id']==event['operation_id']]
            result = {**documents[0], 'history': history}
            result['imported_at'] = conn.execute(f'SELECT created_at FROM {adapter.repo.p}conversion_jobs WHERE job_id=%s',
                                                 (result['job_id'],)).fetchone()['created_at']
            if full:
                # _collect holds the source and analysis locks until this transaction
                # ends: balances, row IDs, deleted rows and revision share one version.
                analysis = conn.execute(f'SELECT * FROM {adapter.repo.p}canonical_analyses WHERE analysis_id=%s',
                                        (analysis_id,)).fetchone()
                result['analysis'] = adapter.repo._snapshot(conn, analysis)
                result['delete_blocker'] = DocumentWork(adapter.repo).deletion_blocker(conn, result['job_id'])
                movements = {row['legacy_id']: row for row in adapter.repo._movements(conn, analysis_id)}
                for row in result['analysis']['preview_transactions']:
                    baseline = movements[row['transaction_id']]['baseline'] or {}
                    row['edited_fields'] = [key for key in ('date', 'description', 'document_number', 'amount')
                                            if row.get(key) != baseline.get(key)]
            return result
    return invoke(read)


@router.get('/{analysis_id}/operations/{operation_id}')
def operation(analysis_id: str, operation_id: str, owner=Depends(organization_owner), adapter=Depends(service)):
    def receipt():
        canonical = CanonicalProService(adapter.repo, None)
        scope = canonical.resolve(owner, analysis_id)
        if scope is None:
            raise AnalysisNotFoundError
        canonical.read(scope)
        result = adapter.repo.confirm(scope, operation_id)
        if result is None:
            raise AnalysisNotFoundError
        return result
    return invoke(receipt)


class SaveRequest(BaseModel):
    expected_version: int = Field(ge=1)
    operation_id: str = Field(min_length=1, max_length=100)
    editing_context: Literal['preparation','financial']
    reason: str = Field('', max_length=1000)
    edits: list[ConvertEditPatch] = Field(default_factory=list, max_length=100000)
    reviewed: bool = False
    expected_movement_versions: dict[str, int] | None = None
    document_type: Literal['bank_statement', 'bank_receipt', 'fiscal_invoice'] | None = None


@router.post('/{analysis_id}', dependencies=[Depends(require_pro_browser_request)])
def save(analysis_id: str, request: SaveRequest, owner=Depends(organization_owner), adapter=Depends(service)):
    def edit():
        canonical = CanonicalProService(adapter.repo, None)
        scope = canonical.resolve(owner, analysis_id)
        if scope is None:
            raise AnalysisNotFoundError
        if request.editing_context == 'financial' and request.edits and not request.reason.strip():
            raise ValueError('Informe o motivo da correção antes de confirmar.')
        options = {}
        if request.document_type:
            options.update(document_type=request.document_type, actor_id=owner)
        return canonical.edit(scope, [patch.model_dump(exclude_none=True) for patch in request.edits],
            expected_version=request.expected_version, operation_id=request.operation_id,
            editing_context=request.editing_context, mark_reviewed=request.reviewed,
            expected_movement_versions=request.expected_movement_versions,
            correction_reason=request.reason.strip(), **options)
    return invoke(edit)
