"""E3 commands reuse the canonical revision and incorporation authorities."""
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.application.canonical_pro import CanonicalProService
from app.application.document_work import DocumentWork
from app.routers.financial_incorporations import invoke, service
from app.routers.pro_organization import organization_owner
from app.routers.pro_security import require_pro_browser_request
from app.schemas import ConvertEditPatch

router = APIRouter(prefix='/api/pro/document-work', tags=['Document work'])


@router.get('')
def queue(search: str = Query('', max_length=200), client: str = Query('', max_length=128),
          status: Literal['all','pending','identity','reviewed','sent'] = 'all',
          offset: int = Query(0, ge=0, le=100000), limit: int = Query(50, ge=1, le=100),
          owner=Depends(organization_owner), adapter=Depends(service)):
    return invoke(lambda: DocumentWork(adapter.repo).list(owner, search=search, client=client,
                                                        status=status, offset=offset, limit=limit))


@router.get('/{analysis_id}')
def document(analysis_id: str, owner=Depends(organization_owner), adapter=Depends(service)):
    def read():
        with adapter.repo._connect() as conn:
            org = adapter._owner(conn, owner, write=False)
            documents, _ = adapter._collect(conn, owner, org, [analysis_id])
            history = conn.execute(f'''SELECT operation_id,version,channel,metadata_change,created_at,actor_id
                FROM {adapter.repo.p}movement_operations WHERE analysis_id=%s ORDER BY version DESC LIMIT 100''',
                (analysis_id,)).fetchall()
            revisions = conn.execute(f"""SELECT operation_id,before_value,after_value FROM {adapter.repo.p}movement_revisions
                WHERE analysis_id=%s AND operation_id=ANY(%s) ORDER BY created_at,movement_id""",
                (analysis_id,[row['operation_id'] for row in history])).fetchall()
            for event in history:
                event['changes'] = [r for r in revisions if r['operation_id']==event['operation_id']]
            return {**documents[0], 'history': history}
    return invoke(read)


class SaveRequest(BaseModel):
    expected_version: int = Field(ge=1)
    operation_id: str = Field(min_length=1, max_length=100)
    editing_context: Literal['preparation','financial']
    reason: str = Field('', max_length=1000)
    edits: list[ConvertEditPatch] = Field(default_factory=list, max_length=100000)
    reviewed: bool = False


@router.post('/{analysis_id}', dependencies=[Depends(require_pro_browser_request)])
def save(analysis_id: str, request: SaveRequest, owner=Depends(organization_owner), adapter=Depends(service)):
    def edit():
        canonical = CanonicalProService(adapter.repo, None)
        scope = canonical.resolve(owner, analysis_id)
        if scope is None:
            from app.application.errors import AnalysisNotFoundError
            raise AnalysisNotFoundError
        if request.editing_context == 'financial' and request.edits and not request.reason.strip():
            raise ValueError('Informe o motivo da correção antes de confirmar.')
        return canonical.edit(scope, [patch.model_dump(exclude_none=True) for patch in request.edits],
            expected_version=request.expected_version, operation_id=request.operation_id,
            editing_context=request.editing_context, mark_reviewed=request.reviewed,
            correction_reason=request.reason.strip())
    return invoke(edit)
