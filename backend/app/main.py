import logging
import os
import re
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.application.converter_team import TeamError
from app.conversion_journey import JourneyMiddleware, observe_http_error
from app.dependencies import (
    close_access_control_service,
    close_conversion_capacity_controller,
    get_report_service,
)
from app.posthog_analytics import AnalyticsMiddleware
from app.routers import (
    admin_auth_router,
    auth_router,
    banks_router,
    checkout_router,
    client_router,
    contact_router,
    conversion_batches_router,
    convert_router,
    health_router,
    plans_router,
    pro_organization_router,
    reconcile_router,
    report_router,
    telemetry_router,
)
from app.routers.acquisition_survey import router as acquisition_survey_router
from app.routers.assisted_offer import router as assisted_offer_router
from app.routers.classification_shadow import router as classification_shadow_router
from app.routers.conversion_pro import router as conversion_pro_router
from app.routers.converter_team import router as converter_team_router
from app.routers.document_conference import router as document_conference_router
from app.routers.document_preparation import router as document_preparation_router
from app.routers.document_work import router as document_work_router
from app.routers.financial_center import router as financial_center_router
from app.routers.financial_incorporations import router as financial_incorporations_router
from app.routers.marketing import router as marketing_router
from app.routers.office_documents import router as office_documents_router
from app.routers.pro_conversions import router as pro_conversions_router
from app.routers.pro_documents import router as pro_documents_router
from app.routers.pro_fiscal import router as pro_fiscal_router
from app.routers.public_config import router as public_config_router
from app.routers.received_statements import router as received_statements_router
from app.routers.statement_works import router as statement_works_router
from app.security_baseline import (
    is_production_env,
    parse_cors_allow_origins,
    read_bool_env,
    validate_production_security_baseline,
)
from app.upload_limits import UploadBodyLimitMiddleware

logger = logging.getLogger(__name__)
EARLY_CONVERT_UPLOAD_MAX_BYTES = 10 * 1024 * 1024
EARLY_CONVERT_UPLOAD_TOLERANCE_BYTES = 128 * 1024
EARLY_CONVERT_UPLOAD_PATHS = frozenset(
    {
        "/convert",
        "/conversions/upload",
        "/api/conversions/upload",
    }
)


def is_api_docs_enabled() -> bool:
    default = not is_production_env()
    return read_bool_env("ENABLE_API_DOCS", default=default)


validate_production_security_baseline()


app = FastAPI(
    title="OFX Simples API",
    version="0.1.0",
    docs_url="/docs" if is_api_docs_enabled() else None,
    redoc_url="/redoc" if is_api_docs_enabled() else None,
    openapi_url="/openapi.json" if is_api_docs_enabled() else None,
)


@app.on_event("shutdown")
def _shutdown_services() -> None:
    close_conversion_capacity_controller()
    close_access_control_service()


def get_cors_allow_origins() -> list[str]:
    configured_origins = os.getenv("CORS_ALLOW_ORIGINS", "").strip()
    if configured_origins:
        return parse_cors_allow_origins(configured_origins)

    if is_production_env():
        raise RuntimeError("CORS_ALLOW_ORIGINS must be configured when APP_ENV=production.")

    return [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]


app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_allow_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["ETag", "X-Request-ID"],
)
app.add_middleware(UploadBodyLimitMiddleware)
app.add_middleware(AnalyticsMiddleware)

app.include_router(health_router)
app.include_router(pro_fiscal_router)
app.include_router(classification_shadow_router)
app.include_router(banks_router)
app.include_router(plans_router)
app.include_router(public_config_router)
app.include_router(admin_auth_router)
app.include_router(marketing_router)
app.include_router(convert_router)
app.include_router(auth_router)
app.include_router(client_router)
app.include_router(converter_team_router)
app.include_router(checkout_router)
app.include_router(assisted_offer_router)
app.include_router(contact_router)
app.include_router(conversion_batches_router)
app.include_router(conversion_pro_router)
app.include_router(pro_organization_router)
app.include_router(pro_documents_router)
app.include_router(office_documents_router)
app.include_router(document_preparation_router)
app.include_router(pro_conversions_router)
app.include_router(statement_works_router)
app.include_router(received_statements_router)
app.include_router(financial_center_router)
app.include_router(financial_incorporations_router)
app.include_router(document_work_router)
app.include_router(document_conference_router)
app.include_router(reconcile_router)
app.include_router(report_router)
app.include_router(acquisition_survey_router)
app.include_router(telemetry_router)

frontend_dir = Path(__file__).resolve().parents[2] / "frontend"
if frontend_dir.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    if re.fullmatch(r"/api/(?:pro/)?conversion-batches/[^/]+/jobs/[^/]+/document", request.url.path):
        allowed_frames = " ".join(get_cors_allow_origins())
        response.headers["Content-Security-Policy"] = f"frame-ancestors 'self' {allowed_frames}".strip()
    else:
        response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith(("/auth/", "/admin/", "/client/", "/report/", "/convert-report/",
                                    "/convert-edits/", "/reconcile-report/", "/api/")) or request.url.path in {"/convert", "/reconcile"}:
        if "no-store" not in response.headers.get("Cache-Control", "").lower():
            response.headers["Cache-Control"] = "private, no-store"
    if request.url.path in {"/primeiro-acesso.html", "/pagamento.html", "/auth/initial-access", "/checkout/payment-page"}:
        response.headers["Cache-Control"] = "no-store"
    if is_production_env():
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.middleware("http")
async def early_convert_upload_size_guard(request: Request, call_next):
    if request.method.upper() == "POST" and request.url.path in EARLY_CONVERT_UPLOAD_PATHS:
        raw_content_length = request.headers.get("content-length", "").strip()
        if raw_content_length:
            try:
                content_length = int(raw_content_length)
            except ValueError:
                content_length = 0
            early_limit = EARLY_CONVERT_UPLOAD_MAX_BYTES + EARLY_CONVERT_UPLOAD_TOLERANCE_BYTES
            if content_length > early_limit:
                logger.warning(
                    "conversion_upload_rejected_early_size path=%s content_length=%s limit_bytes=%s",
                    request.url.path,
                    content_length,
                    EARLY_CONVERT_UPLOAD_MAX_BYTES,
                )
                return JSONResponse(
                    status_code=413,
                    content={"detail": "File exceeds maximum size of 10 MB."},
                )
    return await call_next(request)


app.add_middleware(JourneyMiddleware)
app.add_exception_handler(StarletteHTTPException, observe_http_error)


@app.exception_handler(TeamError)
async def team_error(_request: Request, exc: TeamError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": str(exc)})


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    if "/assisted-orders" in _request.url.path:
        return JSONResponse(status_code=400, headers={"Cache-Control": "no-store"}, content={
            "detail": "Confira os dados do pedido e tente novamente."
        })
    if _request.url.path in {"/auth/forgot-password", "/auth/reset-password", "/auth/initial-access", "/checkout/payment-page"}:
        return JSONResponse(status_code=400, headers={"Cache-Control": "no-store"}, content={
            "detail": "Confira os campos informados. A senha deve ter entre 8 e 256 caracteres."
        })
    return JSONResponse(
        status_code=400,
        content={
            "detail": "Validation failed",
            "errors": jsonable_encoder(exc.errors()),
        },
    )


__all__ = [
    "app",
    "get_report_service",
    "get_cors_allow_origins",
]
