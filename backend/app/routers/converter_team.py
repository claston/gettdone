import re

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import AliasChoices, BaseModel, Field

from app.application import ContactDeliveryError, ContactProviderNotConfiguredError, InvalidUserTokenError
from app.application import converter_team as teams
from app.application.purchase_email_service import site_url
from app.dependencies import get_access_control_service, get_contact_service
from app.routers.auth_session import SESSION_ACCESS_COOKIE_NAME, resolve_user_token_with_session
from app.security_baseline import is_production_env, read_bool_env

router = APIRouter(prefix="/client/team")
INVITATION_COOKIE = "ofx_team_invitation"
INVITATION_PATTERN = r"^[0-9a-f]{32}\.[0-9a-f]{48}$"


class InvitationContext(BaseModel):
    invitation: str = Field(pattern=INVITATION_PATTERN, max_length=81)


class Invitation(BaseModel):
    email: str = Field(max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class Acceptance(BaseModel):
    ticket: str | None = Field(default=None, min_length=1, max_length=64,
                               validation_alias=AliasChoices("ticket", "code"))


class SeatLimit(BaseModel):
    cap: int | None = Field(ge=0)


def session(request: Request, access=Depends(get_access_control_service),
            cookie: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
            authorization: str | None = Header(default=None)):
    if not teams.enabled(access):
        raise HTTPException(404, "Equipe indisponível.")
    if request.method != "GET" and request.headers.get("X-OFX-Equipe") != "web":
        raise HTTPException(403, "Abra a Área do Cliente para gerenciar a equipe.")
    try:
        token = resolve_user_token_with_session(access_control_service=access, authorization=authorization,
                                                explicit_user_token=None, access_cookie_token=cookie)
        user = access.get_user_by_token(user_token=token)
    except InvalidUserTokenError:
        raise HTTPException(401, "Entre na sua conta para acessar a equipe.") from None
    return access, user


def local_preview(request):
    return bool(read_bool_env("CONVERTER_TEAM_LOCAL_PREVIEW", default=False) and not is_production_env()
                and request.client and request.client.host in {"127.0.0.1", "::1"})


def invitation_cookie(response, value="", *, clear=False):
    response.set_cookie(INVITATION_COOKIE, value, max_age=0 if clear else 3 * 24 * 60 * 60,
                        httponly=True, secure=is_production_env() or read_bool_env("SESSION_COOKIE_SECURE", default=False),
                        samesite="strict", path="/client/team")
    response.headers["Cache-Control"] = "no-store"


@router.post("/invitation-context", status_code=204)
def preserve_invitation(payload: InvitationContext, request: Request, access=Depends(get_access_control_service)):
    if not teams.enabled(access):
        raise HTTPException(404, "Equipe indisponível.")
    if request.headers.get("X-OFX-Equipe") != "web":
        raise HTTPException(403, "Abra o link do convite para continuar.")
    response = Response(status_code=204)
    invitation_cookie(response, payload.invitation)
    return response


@router.post("/invitation-context/accept")
def accept_saved_invitation(request: Request, context=Depends(session)):
    saved = request.cookies.get(INVITATION_COOKIE, "")
    if not saved:
        # Another tab may already have completed the acceptance.
        return {"accepted": False}
    try:
        if not re.fullmatch(INVITATION_PATTERN, saved):
            raise teams.TeamError("Este convite está indisponível. Peça um novo convite à pessoa titular.", status=410)
        seat, ticket = saved.split(".")
        teams.accept(*context, seat, ticket)
    except teams.TeamError as error:
        response = JSONResponse({"detail": str(error)}, status_code=error.status)
        if error.status != 403:
            invitation_cookie(response, clear=True)
        return response
    response = JSONResponse({"accepted": True})
    invitation_cookie(response, clear=True)
    return response


@router.get("")
def overview(request: Request, context=Depends(session)):
    data = teams.overview(*context)
    if request.cookies.get(INVITATION_COOKIE):
        data["invitation_pending"] = True
    if data.get("invitations") and local_preview(request):
        data["local_preview"] = True
    return data


@router.post("/invitations", status_code=201)
async def invite(payload: Invitation, request: Request, context=Depends(session), mail=Depends(get_contact_service)):
    access, user = context
    base = site_url()
    seat, ticket = teams.invite(access, user, payload.email)
    try:
        delivery = await mail.send_text_email(to_email=payload.email, subject="Convite para o plano Equipe",
            text=(f"{user.name} convidou você para o plano Equipe do OFX Simples.\n\n"
                  "Abra o link abaixo e entre com este endereço de e-mail. Se for seu primeiro acesso, "
                  "você pode criar sua conta na página de entrada.\n\n"
                  f"{base}/login.html#equipe={seat}.{ticket}\n\nO convite é válido por três dias."))
    except (ContactDeliveryError, ContactProviderNotConfiguredError):
        raise HTTPException(503, "O convite ficou pendente, mas o e-mail não foi entregue. "
                                  "Cancele o convite e tente novamente.") from None
    if delivery.delivery_mode == "dry_run":
        if local_preview(request):
            return {"id": seat, "local_preview": True}
        raise HTTPException(503, "O envio de e-mail está desativado. Cancele o convite e contate o suporte.")
    return {"id": seat}


@router.post("/invitations/{seat}/accept")
def accept(seat: str, payload: Acceptance, request: Request, context=Depends(session)):
    teams.accept(*context, seat, payload.ticket, local_preview=local_preview(request))
    return {"accepted": True}


@router.put("/seats/{seat}")
def set_cap(seat: str, payload: SeatLimit, context=Depends(session)):
    teams.manage_seat(*context, seat, cap=payload.cap)
    return {"updated": True}


@router.delete("/seats/{seat}")
def remove(seat: str, context=Depends(session)):
    teams.manage_seat(*context, seat, remove=True)
    return {"removed": True}
