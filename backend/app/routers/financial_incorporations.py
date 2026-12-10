from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.application.errors import AnalysisAccessDeniedError, AnalysisEditConflictError, AnalysisNotFoundError
from app.application.financial_incorporations import FinancialIncorporations
from app.dependencies import get_canonical_pro_service
from app.routers.pro_organization import DocumentClientDraft, organization_owner
from app.routers.pro_security import require_pro_browser_request

router = APIRouter(prefix="/api/pro/financial-incorporations", tags=["Financial incorporation"])


class PreviewRequest(BaseModel):
    analysis_ids: list[str] = Field(min_length=1, max_length=100)


class ConfirmRequest(BaseModel):
    token: str = Field(min_length=1, max_length=100)
    operation_id: str = Field(min_length=1, max_length=128)


class DocumentAccountDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=160)
    bank_code: str = Field(default="", max_length=20)
    branch: str = Field(default="", max_length=30)
    account_number: str = Field(min_length=1, max_length=80)


class DestinationRequest(BaseModel):
    client_id: str | None = Field(default=None, min_length=1, max_length=128)
    accounts: dict[str, str] = Field(max_length=100000)
    expected_version: int = Field(ge=1)
    expected_context_version: int = Field(ge=0)
    operation_id: str = Field(min_length=1, max_length=128)
    new_client: DocumentClientDraft | None = None
    new_accounts: dict[str, DocumentAccountDraft] = Field(default_factory=dict, max_length=1000)


def service():
    canonical = get_canonical_pro_service()
    if canonical is None:
        raise HTTPException(503, "Não foi possível preparar a incorporação. Tente novamente.")
    return FinancialIncorporations(canonical.repository)


def invoke(action):
    try:
        return action()
    except AnalysisNotFoundError:
        raise HTTPException(404, "Resultado não disponível para incorporação.") from None
    except AnalysisAccessDeniedError:
        raise HTTPException(403, "Não foi possível confirmar seu acesso a esta operação. "
                            "Verifique sua sessão e seu plano.") from None
    except AnalysisEditConflictError:
        raise HTTPException(409, "Os dados ou a disponibilidade mudaram. Gere uma nova prévia antes de confirmar.") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@router.post("/preview", dependencies=[Depends(require_pro_browser_request)])
def preview(request: PreviewRequest, owner=Depends(organization_owner), adapter=Depends(service)):
    return invoke(lambda: adapter.preview(owner, request.analysis_ids))


@router.post("/{analysis_id}/destination", dependencies=[Depends(require_pro_browser_request)])
def destination(analysis_id: str, request: DestinationRequest, owner=Depends(organization_owner), adapter=Depends(service)):
    return invoke(lambda: adapter.identify(owner, analysis_id, **request.model_dump()))


@router.post("/confirm", dependencies=[Depends(require_pro_browser_request)])
def confirm(request: ConfirmRequest, owner=Depends(organization_owner), adapter=Depends(service)):
    return invoke(lambda: adapter.confirm(owner, request.token, request.operation_id))


@router.get("/receipts/{operation_id}")
def receipt(operation_id: str, owner=Depends(organization_owner), adapter=Depends(service)):
    return invoke(lambda: adapter.receipt(owner, operation_id))
