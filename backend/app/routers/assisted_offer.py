"""Private order operations. No public catalog, payment instructions, notifications or gateway."""
from typing import Annotated, Literal

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool

from app.application import InvalidSessionTokenError
from app.application import assisted_offer as sale
from app.application import prepaid_delivery as delivery
from app.application.errors import QuotaExceededError
from app.dependencies import get_access_control_service, get_report_service
from app.routers.access_control_common import SESSION_ACCESS_COOKIE_NAME, require_admin_user, resolve_admin_token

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


@router.get("/client/assisted-orders/{order_id}")
def status(order_id: str, session=Depends(context)):
    return _call(sale.status, *session, order_id)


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
