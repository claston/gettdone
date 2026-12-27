"""Observe the HTTP boundary without inspecting bodies or expanding business metrics."""
import json
import logging
import re
from contextvars import ContextVar
from time import monotonic

from fastapi.exception_handlers import http_exception_handler
from starlette.datastructures import Headers, MutableHeaders

from app.application.conversion.journey import reason, release, trace_id

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
_current = ContextVar("conversion_trace", default=None)
_STAGES = {
    "/auth/session/conversion": "session", "/auth/anonymous-session": "bootstrap",
    "/api/conversion-runtime": "runtime",
    "/auth/session/refresh": "refresh", "/api/conversion-batches": "create",
    "/api/conversions/upload": "upload", "/convert": "upload",
}
_PATTERNS = {
    r"/api/conversion-batches/[^/]+/submit": "submit",
    r"/api/conversion-batches/[^/]+/jobs/[^/]+/retry": "retry",
    r"/api/conversion-batches/[^/]+": "poll", r"/convert-edits/[^/]+(?:/operations/[^/]+)?": "edit",
    r"/(?:convert-report|report)/[^/]+": "export",
}
_ERRORS = {400: "invalid_request", 401: "identity_required", 403: "access_denied", 404: "not_available",
           409: "conflict", 413: "file_too_large", 429: "limited", 503: "unavailable"}


async def observe_http_error(request, exc):
    if _current.get() and isinstance(exc.detail, dict):
        request.state.journey_reason = exc.detail.get("code")
    return await http_exception_handler(request, exc)


def _emit(context, stage, status, code):
    correlation, version, started = context
    logger.info(json.dumps({"event": "conversion_journey", "trace_id": correlation, "stage": stage,
                            "status": status, "reason": code, "api": release(), "ui": version,
                            "duration_ms": int(1000 * (monotonic() - started))}, separators=(",", ":")))


def stream_outcome(data):
    if _current.get() and data.get("stage") in ("completed", "failed"):
        _emit(_current.get(), "processing", 200, reason(data.get("code"), data["stage"]))


class JourneyMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        stage = _STAGES.get(path) or next((v for k, v in _PATTERNS.items() if re.fullmatch(k, path)), None)
        if scope["type"] != "http" or not stage or scope["method"] == "OPTIONS":
            return await self.app(scope, receive, send)
        if stage == "export" and scope["method"] == "HEAD":
            stage = "restore"
        headers = Headers(scope=scope)
        correlation = trace_id(headers.get("x-request-id"))
        context = (correlation, "free-42" if headers.get("x-converter-version") == "free-42" else "unknown", monotonic())
        state = scope.setdefault("state", {})
        state["conversion_trace"] = correlation
        token = _current.set(context)

        async def observe(message):
            if message["type"] == "http.response.start":
                response = MutableHeaders(scope=message)
                response["X-Request-ID"] = correlation
                status = message["status"]
                default = _ERRORS.get(status, "infrastructure" if status >= 500 else "rejected" if status >= 400 else "ok")
                if response.get("content-type", "").startswith("text/event-stream"):
                    default = "stream_opened"
                _emit(context, stage, status, reason(state.get("journey_reason"), default))
            await send(message)

        try:
            await self.app(scope, receive, observe)
        except Exception:
            _emit(context, stage, 500, "infrastructure")
            raise
        finally:
            _current.reset(token)
