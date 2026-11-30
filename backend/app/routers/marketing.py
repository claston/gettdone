import logging
import os
from html import escape
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict

from app.application.access_control import AccessControlService
from app.application.contact_service import ContactService
from app.application.errors import ContactDeliveryError, ContactDeliveryRejectedError, ContactProviderNotConfiguredError
from app.application.marketing_campaign_service import CAMPAIGN_ID, MarketingCampaignConflict, MarketingCampaignService
from app.application.marketing_email_service import (
    BLACK_FRIDAY_TEMPLATE_ID,
    TEST_TEMPLATE_ID,
    InvalidMarketingUnsubscribeTokenError,
    MarketingConfigurationError,
    MarketingEmailService,
    MarketingRecipientUnavailableError,
)
from app.dependencies import get_access_control_service, get_contact_service
from app.routers.access_control_common import SESSION_ACCESS_COOKIE_NAME, require_admin_user

router = APIRouter()
logger = logging.getLogger(__name__)


class PrepareMarketingCampaignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_eligible: int


class SendMarketingCampaignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: Literal[True]


def campaign_service(
    request: Request,
    response: Response,
    x_admin_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    access_control: AccessControlService = Depends(get_access_control_service),
):
    admin = require_admin_user(
        x_admin_token=x_admin_token, authorization=authorization, access_cookie_token=access_cookie_token,
        access_control_service=access_control,
    )
    response.headers["Cache-Control"] = "no-store"
    key = request.path_params.get("campaign_key", "statement-guide")
    campaign_id = {"statement-guide": CAMPAIGN_ID, "black-friday-last-day": BLACK_FRIDAY_TEMPLATE_ID}.get(key)
    if campaign_id is None:
        raise HTTPException(404, "Campanha não encontrada. Selecione uma campanha disponível no painel.")
    return MarketingCampaignService(access_control, admin.user_id, campaign_id)


def campaign_error(exc):
    if isinstance(exc, MarketingCampaignConflict):
        return HTTPException(409, str(exc))
    if isinstance(exc, ContactDeliveryRejectedError):
        return HTTPException(502, "O provedor recusou esta tentativa. Confira a cota e a configuração no Resend e retome após resolver.")
    if isinstance(exc, ContactDeliveryError):
        return HTTPException(502, "Envio interrompido. O provedor pode ter aceitado a mensagem. Retome para verificar sem duplicar.")
    return HTTPException(503, "Campanha indisponível. Confira a migração do banco, os dados do remetente, "
                         "o Resend e CONTACT_RESEND_DRY_RUN=false no backend.")


@router.get("/admin/marketing/statement-guide")
@router.get("/admin/marketing/campaigns/{campaign_key}")
def get_statement_guide_campaign(service: MarketingCampaignService = Depends(campaign_service)):
    try:
        return service.summary()
    except MarketingConfigurationError as exc:
        raise campaign_error(exc) from exc


@router.post("/admin/marketing/statement-guide/prepare")
@router.post("/admin/marketing/campaigns/{campaign_key}/prepare")
def prepare_statement_guide_campaign(
    payload: PrepareMarketingCampaignRequest,
    service: MarketingCampaignService = Depends(campaign_service),
    mailer: ContactService = Depends(get_contact_service),
):
    try:
        return service.prepare(mailer=mailer, expected_eligible=payload.expected_eligible)
    except (MarketingConfigurationError, ContactProviderNotConfiguredError, MarketingCampaignConflict) as exc:
        raise campaign_error(exc) from exc


@router.post("/admin/marketing/statement-guide/send-next")
@router.post("/admin/marketing/campaigns/{campaign_key}/send-next")
async def send_next_statement_guide_email(
    payload: SendMarketingCampaignRequest,
    service: MarketingCampaignService = Depends(campaign_service),
    mailer: ContactService = Depends(get_contact_service),
):
    try:
        return await service.send_next(mailer=mailer)
    except (MarketingConfigurationError, ContactProviderNotConfiguredError, MarketingCampaignConflict, ContactDeliveryError) as exc:
        raise campaign_error(exc) from exc


class MarketingTestEmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    template_id: Literal["marketing-test-v1", "01-organizacao", "black-friday-last-day-2026"] = TEST_TEMPLATE_ID


class MarketingTestEmailResponse(BaseModel):
    recipient: str
    template_id: str
    delivery_mode: str
    provider_message_id: str | None


@router.post("/admin/marketing/test-email", response_model=MarketingTestEmailResponse)
async def send_marketing_test_email(
    payload: MarketingTestEmailRequest,
    response: Response,
    x_admin_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    access_control: AccessControlService = Depends(get_access_control_service),
    mailer: ContactService = Depends(get_contact_service),
) -> MarketingTestEmailResponse:
    admin = require_admin_user(
        x_admin_token=x_admin_token, authorization=authorization,
        access_cookie_token=access_cookie_token, access_control_service=access_control,
    )
    service = MarketingEmailService(access_control)
    try:
        delivery = await service.send_test(
            mailer=mailer,
            public_base_url=os.getenv("MARKETING_PUBLIC_BASE_URL", "https://www.ofxsimples.com.br").strip(),
            request_id=str(payload.request_id),
            template_id=payload.template_id,
        )
    except MarketingRecipientUnavailableError:
        raise HTTPException(
            409, "O destinatário configurado precisa existir, estar ativo, ter e-mail verificado e consentimento de marketing. "
            "O guia do extrato e o lembrete Black Friday exigem consentimento versão 2.",
        )
    except (ContactProviderNotConfiguredError, MarketingConfigurationError):
        raise HTTPException(
            503, "O envio de marketing não está configurado. Verifique o destinatário, o Resend, "
            "a URL pública de descadastro e o modelo. Para o guia e o lembrete Black Friday, configure também "
            "MARKETING_SENDER_COMPANY e MARKETING_SENDER_CNPJ no backend.",
        )
    except ContactDeliveryError:
        logger.warning("marketing_test_delivery_failed admin_id=%s template_id=%s", admin.user_id, payload.template_id)
        raise HTTPException(502, "Não foi possível confirmar o envio pelo Resend. Tente novamente para verificar o mesmo disparo.")
    response.headers["Cache-Control"] = "no-store"
    logger.info("marketing_test_delivery_finished admin_id=%s template_id=%s mode=%s provider_message_id=%s",
                admin.user_id, payload.template_id, delivery.delivery_mode, delivery.provider_message_id)
    return MarketingTestEmailResponse(
        recipient=service.test_recipient, template_id=payload.template_id,
        delivery_mode=delivery.delivery_mode, provider_message_id=delivery.provider_message_id,
    )


def _unsubscribe_page(*, token: str | None = None, status_code: int = 200, message: str = "") -> HTMLResponse:
    content = f"<p>{escape(message)}</p>" if message else (
        '<p>Confirme para deixar de receber conteúdos, novidades e ofertas do OFX Simples.</p>'
        f'<form method="post" action="?token={escape(token or "", quote=True)}">'
        '<button type="submit">Não quero receber mais e-mails</button></form>'
    )
    return HTMLResponse(
        '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="robots" content="noindex,nofollow"><title>Preferências de e-mail | OFX Simples</title>'
        '<link rel="stylesheet" href="/admin.css">'
        '</head><body><main class="admin-page"><section class="card"><h1>Preferências de e-mail</h1>'
        + content + '</section></main></body></html>',
        status_code=status_code,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                 "Content-Security-Policy": "default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'"},
    )


@router.get("/marketing/unsubscribe", response_class=HTMLResponse)
def confirm_marketing_unsubscribe(
    token: str = Query(min_length=1, max_length=256),
    access_control: AccessControlService = Depends(get_access_control_service),
) -> HTMLResponse:
    try:
        MarketingEmailService(access_control).validate_unsubscribe_token(token)
    except InvalidMarketingUnsubscribeTokenError:
        return _unsubscribe_page(status_code=400, message="Link de cancelamento inválido. Use o link do e-mail mais recente.")
    # GET never changes consent: email security scanners may open links automatically.
    return _unsubscribe_page(token=token)


@router.post("/marketing/unsubscribe", response_class=HTMLResponse)
def unsubscribe_marketing(
    token: str = Query(min_length=1, max_length=256),
    access_control: AccessControlService = Depends(get_access_control_service),
) -> HTMLResponse:
    try:
        MarketingEmailService(access_control).unsubscribe(token)
    except InvalidMarketingUnsubscribeTokenError:
        return _unsubscribe_page(status_code=400, message="Link de cancelamento inválido. Use o link do e-mail mais recente.")
    return _unsubscribe_page(
        message="Recebimento de e-mails de marketing cancelado. As mensagens necessárias à sua conta continuam disponíveis.",
    )
