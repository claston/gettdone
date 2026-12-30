"""Private order operations. No public catalog, payment instructions, notifications or gateway."""
from typing import Annotated, Literal

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool

from app.application import InvalidSessionTokenError
from app.application import assisted_offer as sale
from app.application import prepaid_delivery as delivery
from app.application.conversion.contracts.payloads import FinancialDocumentPayload, PdfProcessingMetrics, TransactionPreview
from app.application.errors import (
    AnalysisAccessDeniedError,
    AnalysisEditConflictError,
    AnalysisNotFoundError,
    QuotaExceededError,
)
from app.application.pdf_review_guidance import build_pdf_review_guidance, review_metrics
from app.dependencies import get_access_control_service, get_conversion_job_repository, get_report_service
from app.routers.access_control_common import SESSION_ACCESS_COOKIE_NAME, require_admin_user, resolve_admin_token
from app.schemas import ConvertEditsResponse

router = APIRouter(include_in_schema=False)


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")


class Reservation(Command):
    accepted_version: str = Field(max_length=80)


class Confirmation(Command):
    action: Literal["confirm"]
    reference: str = Field(pattern=r"^[a-f0-9]{32}$")
    bank_id: str = Field(pattern=r"^[Ee][A-Za-z0-9]{31}$")
    receiver: str = Field(min_length=1, max_length=128)
    amount_cents: int = Field(strict=True, gt=0)
    currency: Literal["BRL"]
    settled_at: AwareDatetime
    settled: StrictBool


class Activation(Command):
    action: Literal["activate"]


class Closure(Command):
    action: Literal["cancel", "release", "refund", "reverse"]
    reason: Literal["withdrawal", "no_credit", "duplicate", "operator_error", "bank_return"]
    refund_id: str = Field(default="", max_length=64)
    reconciled: StrictBool = False


def context(request: Request, response: Response, access=Depends(get_access_control_service),
            authorization: str | None = Header(None),
            cookie: str | None = Cookie(None, alias=SESSION_ACCESS_COOKIE_NAME)):
    response.headers["Cache-Control"] = "no-store"
    if not access._use_postgres:
        raise HTTPException(404, "Oferta indisponível.")
    if request.method != "GET" and request.headers.get("X-OFX-Order") != "web":
        raise HTTPException(403, "A solicitação não pôde ser confirmada.")
    if request.url.path.startswith("/admin/"):
        user = require_admin_user(x_admin_token=None, authorization=authorization, access_cookie_token=cookie,
                                  access_control_service=access)
    else:
        token = resolve_admin_token(x_admin_token=None, authorization=authorization, access_cookie_token=cookie)
        try:
            user = access.get_user_by_session_access_token(token)
        except InvalidSessionTokenError:
            raise HTTPException(401, "Entre na sua conta para consultar o pedido.") from None
    if request.headers.get("X-OFX-Account", user.user_id) != user.user_id:
        raise HTTPException(403, "A conta mudou. Atualize a página antes de continuar.")
    return access, user.user_id


def _call(command, *args, **kwargs):
    try:
        return command(*args, **kwargs)
    except sale.Conflict as exc:
        raise HTTPException(409, str(exc), headers={"Cache-Control": "no-store"}) from None


@router.get("/client/assisted-orders")
def terms(session=Depends(context)):
    return _call(sale.terms, *session)


@router.post("/client/assisted-orders")
def reserve(payload: Reservation, session=Depends(context)):
    return _call(sale.reserve, *session, payload.operation_id, payload.accepted_version)


@router.get("/client/assisted-orders/overview")
def overview(session=Depends(context)):
    return _call(sale.overview, *session)


@router.get("/client/assisted-orders/{order_id}")
def status(order_id: str, session=Depends(context)):
    return _call(sale.status, *session, order_id)


class CurrentReview(ConvertEditsResponse):
    """Only fields consumed by the existing editor. Never return storage metadata."""
    analysis_id: str
    file_type: str
    expires_at: AwareDatetime
    review_guidance: dict[str, str] | None
    pdf_processing_metrics: PdfProcessingMetrics | None
    financial_document: FinancialDocumentPayload | None = None
    document_parts: list[dict[str, object]]
    layout_inference_name: str | None = None
    layout_inference_confidence: float | None = None
    ofx_account_type: str | None = None
    bank_name: str | None = None
    bank_branch: str | None = None
    bank_code: str | None = None
    account_number: str | None = None


@router.get("/client/assisted-orders/{order_id}/results/{job_id}")
def recover(order_id: str, job_id: str, session=Depends(context), reports=Depends(get_report_service),
            jobs=Depends(get_conversion_job_repository)):
    access, owner = session
    order = _call(sale.status, access, owner, order_id)
    receipt = next((r for r in order.get("receipts", []) if r["job_id"] == job_id), None)
    if not receipt:
        raise HTTPException(404, "Resultado indisponível.")
    if receipt["result_until"] and access.now_provider() >= receipt["result_until"]:
        raise HTTPException(410, "O prazo para consultar este resultado terminou.")
    analysis_id = receipt["analysis_id"]
    try:
        reports.assert_convert_owner(analysis_id, "user", owner)
        data = reports.storage.read_canonical_candidate(analysis_id)
        if data.get("authority") or data.get("analysis_id") != analysis_id:
            raise AnalysisEditConflictError
        overrides = reports.storage._extract_convert_overrides(data)
        review = CurrentReview.model_validate({
            **data, **{k: v for k, v in overrides.items() if v is not None},
            "processing_id": analysis_id, "pdf_processing_metrics": review_metrics(data),
            "review_guidance": build_pdf_review_guidance(data),
        })
    except (AnalysisAccessDeniedError, AnalysisNotFoundError):
        raise HTTPException(404, "Resultado indisponível.") from None
    except (AnalysisEditConflictError, ValueError):
        raise HTTPException(409, "Não foi possível confirmar a revisão atual.") from None
    originals = []
    record = jobs.get(job_id)
    if (record and record.result and record.result.analysis_id == analysis_id
            and record.job.identity.identity_id == owner
            and record.job.identity.prepaid_subscription_id == order["subscription_id"]):
        source = (record.result.payload or {}).get("analysis") or {}
        if source.get("analysis_id") == analysis_id:
            originals = [TransactionPreview.model_validate(row) for row in source["preview_transactions"]]
    return {"analysis": review, "originals": originals, "processing_id": analysis_id,
            "identity_type": "user", "quota_mode": "pages",
            "quota_remaining": order["available_pages"], "quota_limit": order["pages"]}


@router.get("/admin/assisted-orders/{order_id}")
def inspect_order(order_id: str, session=Depends(context)):
    return _call(sale.status, *session, order_id, admin=True)


@router.post("/admin/assisted-orders/{order_id}")
def transition(order_id: str, payload: Annotated[Confirmation | Activation | Closure, Field(discriminator="action")],
               session=Depends(context)):
    return _call(sale.transition, *session, order_id, payload.operation_id, payload.action,
                 **payload.model_dump(exclude={"operation_id", "action"}))


class Reconciliation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["settle", "interrupt", "lost"]
    verified: StrictBool
    amount: int | None = Field(default=None, strict=True, ge=0, lt=2**63)


@router.post("/admin/assisted-attempts/{job_id}")
def reconcile(job_id: str, payload: Reconciliation, session=Depends(context), reports=Depends(get_report_service)):
    try:
        if not payload.verified:
            raise QuotaExceededError
        if payload.action == "lost":
            if payload.amount is not None:
                raise QuotaExceededError
            return delivery.compensate_loss(*session, job_id, reports)
        return delivery.reconcile(*session, job_id, payload.action, payload.amount)
    except QuotaExceededError:
        raise HTTPException(409, "Confira a tentativa e a confirmação antes de continuar.") from None
