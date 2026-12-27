"""Read-only browser continuity. A binding cannot authenticate a request."""
import hmac
import re

from fastapi import HTTPException, Request

from app.application.errors import InvalidSessionTokenError, InvalidUserTokenError
from app.routers.access_control_common import (
    ANONYMOUS_IDENTITY_COOKIE_NAME,
    SESSION_ACCESS_COOKIE_NAME,
    SESSION_REFRESH_COOKIE_NAME,
)


def identity_error(code: str) -> HTTPException:
    return HTTPException(401, {"code": code, "message": "Não foi possível confirmar sua sessão."})


def browser_identity(request: Request, service) -> dict[str, str]:
    cookies = request.cookies
    if SESSION_ACCESS_COOKIE_NAME in cookies:
        try:
            key = service.get_user_by_session_access_token(cookies[SESSION_ACCESS_COOKIE_NAME]).user_id
        except (InvalidSessionTokenError, InvalidUserTokenError):
            raise identity_error("access_invalid") from None
        kind = "user"
    elif SESSION_REFRESH_COOKIE_NAME in cookies:
        # Refresh is HttpOnly and scoped to /auth/session. Resolve it before
        # considering a coexisting anonymous cookie.
        raise identity_error("access_missing")
    elif ANONYMOUS_IDENTITY_COOKIE_NAME in cookies:
        try:
            key = service.decode_anonymous_identity_token(token=cookies[ANONYMOUS_IDENTITY_COOKIE_NAME])
        except InvalidUserTokenError:
            raise identity_error("anonymous_invalid") from None
        kind = "anonymous"
    else:
        return {"identity_type": "missing"}
    material = f"conversion-owner-v1:{kind}:{key}".encode()
    binding = hmac.digest(service.token_secret, material, "sha256").hex()[:32]
    return {"identity_type": kind, "binding": binding}


def check_browser_owner(request: Request, service, user_token: str | None, fingerprint: str | None) -> None:
    expected = request.headers.get("X-Conversion-Owner")
    if expected is None:
        return  # Existing clients still use the normal identity and authorization checks.
    actual = browser_identity(request, service)
    if actual["identity_type"] == "missing":
        raise identity_error("identity_missing")
    if (user_token or fingerprint or request.headers.get("authorization")
            or not re.fullmatch("[0-9a-f]{32}", expected)
            or not hmac.compare_digest(expected, actual["binding"])):
        raise HTTPException(403, {"code": "identity_changed", "message": "Volte à sessão usada para converter."})
