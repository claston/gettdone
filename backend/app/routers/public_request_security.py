import ipaddress
import logging
import os

from fastapi import HTTPException, Request

from app.application.errors import InvalidUserTokenError
from app.application.public_request_budget import PublicBudgetExceeded, enforce_public_budget
from app.routers.access_control_common import resolve_user_token_with_session

logger = logging.getLogger(__name__)
_RENDER_PRIVATE_NETWORK = ipaddress.ip_network("10.0.0.0/8")


def _public_budget_client_ip(request: Request) -> str | None:
    peer = request.client.host if request.client else None
    if os.getenv("RENDER") != "true" or not peer or not request.headers.get("rndr-id"):
        return peer

    # Render's public ingress overwrites CF-Connecting-IP. Restrict its use to
    # Render's private ingress connections and require a single public address.
    connecting_ips = request.headers.getlist("cf-connecting-ip")
    if len(connecting_ips) != 1 or "%" in connecting_ips[0]:
        return peer
    try:
        peer_ip = ipaddress.ip_address(peer)
        client_ip = ipaddress.ip_address(connecting_ips[0].strip())
    except ValueError:
        return peer

    if isinstance(peer_ip, ipaddress.IPv6Address):
        peer_ip = peer_ip.ipv4_mapped or peer_ip
    if isinstance(client_ip, ipaddress.IPv6Address):
        client_ip = client_ip.ipv4_mapped or client_ip
    if peer_ip not in _RENDER_PRIVATE_NETWORK or not client_ip.is_global or client_ip.is_multicast:
        return peer
    return str(client_ip)


def enforce_upload_budget(service, request, *, authorization, user_token, access_cookie_token):
    try:
        token = resolve_user_token_with_session(
            access_control_service=service, authorization=authorization,
            explicit_user_token=user_token, access_cookie_token=access_cookie_token,
        )
        if token:
            service.get_user_by_token(token)
            return
    except InvalidUserTokenError:
        # Invalid credentials must not exempt a request from the public budget.
        # The normal conversion authentication path still rejects the token.
        pass
    enforce_public_request(service, request, kind="conversion")


def enforce_public_request(service, request, *, kind, identity=None, units=1, operation_id=None):
    if identity is not None and identity.identity_type != "anonymous":
        return
    try:
        enforce_public_budget(
            service, kind=kind, ip_address=_public_budget_client_ip(request),
            units=units, operation_id=operation_id,
        )
    except PublicBudgetExceeded as exc:
        logger.warning("public_request_limit kind=%s scope=%s", kind, exc.scope)
        message = (
            "O limite de processamento gratuito desta rede foi atingido. Entre na sua conta ou aguarde a renovação do limite."
            if kind == "conversion" and exc.scope == "network"
            else "Há muitas solicitações no momento. Aguarde e tente novamente."
        )
        raise HTTPException(
            429, detail={"code": "public_request_limit", "message": message},
            headers={"Retry-After": str(exc.retry_after)},
        ) from None
