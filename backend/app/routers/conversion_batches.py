from __future__ import annotations

import base64
import binascii
import json
import logging
import re
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Literal
from urllib.parse import quote
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from app.application import AccessControlService, InvalidUserTokenError, QuotaExceededError, ReportService
from app.application.balance_checks import enrich_legacy_conversion_result
from app.application.conversion.async_conversion_rollout import AsyncConversionRolloutPolicy
from app.application.conversion.contracts.batches import ConversionBatchSnapshot
from app.application.conversion.contracts.documents import ConversionDocumentStore
from app.application.conversion.conversion_batch_service import (
    ConversionBatchFile,
    ConversionBatchService,
    PreparedConversionBatch,
)
from app.application.conversion.conversion_job_factory import resolve_conversion_identity
from app.application.conversion.conversion_runtime_config import (
    ConversionArchitectureMode,
    ConversionExecutionMode,
    ConversionRuntimeConfig,
    ConversionUploadMode,
)
from app.application.conversion.journey import quota_reason
from app.application.conversion.journey import trace_id as safe_trace_id
from app.application.conversion.quota_rejection_history import record_batch_quota_rejection
from app.application.errors import AnalysisEditConflictError, AnalysisNotFoundError
from app.application.ofx_text import ExportTextError
from app.application.prepaid import html_identity
from app.application.review_commands import ReviewCommandService
from app.dependencies import (
    get_access_control_service,
    get_async_conversion_report_service,
    get_async_conversion_rollout_policy,
    get_conversion_batch_document_store,
    get_conversion_batch_service,
    get_conversion_runtime_config,
    get_report_service,
)
from app.routers.auth_session import (
    ANONYMOUS_IDENTITY_COOKIE_NAME,
    SESSION_ACCESS_COOKIE_NAME,
    resolve_anonymous_fingerprint_with_cookie,
    resolve_user_token_with_session,
)
from app.routers.canonical_pro import canonical_display_record, export_canonical_record, resolve_canonical, validate_export_checks
from app.routers.conversion_session import check_browser_owner, identity_error
from app.routers.pro_security import require_pro_browser_request
from app.routers.public_request_security import enforce_public_request
from app.routers.workspace_refresh import unchanged_workspace

router = APIRouter()
logger = logging.getLogger(__name__)


class ConversionBatchFileRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=150)
    size_bytes: int = Field(ge=1)
    sha256_hex: str = Field(pattern=r"^[a-fA-F0-9]{64}$")


class CreateConversionBatchRequest(BaseModel):
    purpose: Literal["conversion", "financial_import"] = "conversion"
    files: list[ConversionBatchFileRequest] = Field(min_length=1, max_length=12)
    anonymous_fingerprint: str | None = Field(default=None, max_length=500)
    user_token: str | None = Field(default=None, max_length=500)
    ocr_mode: Literal["standard", "pro"] = "standard"


class ConversionBatchIdentityRequest(BaseModel):
    editing_context: Literal["preparation", "financial"] | None = None
    preparation_context_version: int | None = Field(default=None, ge=1, strict=True)
    expected_version: int | None = Field(default=None, ge=1, strict=True)
    operation_id: str | None = Field(default=None, max_length=100)
    expected_updated_at: str | None = None
    anonymous_fingerprint: str | None = Field(default=None, max_length=500)
    user_token: str | None = Field(default=None, max_length=500)


class SubmitConversionBatchRequest(ConversionBatchIdentityRequest):
    failed_upload_job_ids: list[str] = Field(default_factory=list, max_length=12)


class ConversionUploadResponse(BaseModel):
    job_id: str
    filename: str
    url: str
    fields: dict[str, str]
    expires_in_seconds: int


class ConversionBatchJobResponse(BaseModel):
    job_id: str
    filename: str
    status: str
    ocr_mode: str = "standard"
    analysis_id: str | None = None
    failure_reason: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    result: dict[str, object] | None = None
    reviewed_at: str | None = None


class ConversionJobReviewResponse(BaseModel):
    job_id: str
    reviewed_at: str


class ConversionBatchResponse(BaseModel):
    batch_id: str
    status: str
    created_at: str | None = None
    created: bool | None = None
    uploads: list[ConversionUploadResponse] | None = None
    jobs: list[ConversionBatchJobResponse]


class ConversionBatchSummaryResponse(BaseModel):
    batch_id: str
    status: str
    created_at: datetime
    expires_at: datetime
    is_expired: bool
    files_count: int
    completed_count: int
    failed_count: int
    pending_count: int
    first_job_id: str | None


class ConversionBatchListResponse(BaseModel):
    items: list[ConversionBatchSummaryResponse]
    next_cursor: str | None = None


class ConversionRuntimeResponse(BaseModel):
    architecture_mode: str
    upload_mode: str
    execution_mode: str
    batch_max_files: int
    direct_batch_enabled: bool
    fallback_endpoint: str


def get_runtime_access_control_service(
    runtime: ConversionRuntimeConfig = Depends(get_conversion_runtime_config),
    rollout_policy: AsyncConversionRolloutPolicy = Depends(get_async_conversion_rollout_policy),
) -> AccessControlService | None:
    if not _direct_batch_enabled(runtime) and not rollout_policy.enabled:
        return None
    return get_access_control_service()


@router.get("/api/conversion-runtime", response_model=ConversionRuntimeResponse)
def conversion_runtime(
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    anonymous_cookie_token: str | None = Cookie(default=None, alias=ANONYMOUS_IDENTITY_COOKIE_NAME),
    runtime: ConversionRuntimeConfig = Depends(get_conversion_runtime_config),
    rollout_policy: AsyncConversionRolloutPolicy = Depends(get_async_conversion_rollout_policy),
    access_control_service: AccessControlService | None = Depends(get_runtime_access_control_service),
) -> ConversionRuntimeResponse:
    effective_runtime = runtime
    identity = None
    if access_control_service is not None:
        identity = _resolve_optional_identity(
            access_control_service=access_control_service,
            authorization=authorization,
            access_cookie_token=access_cookie_token,
            anonymous_cookie_token=anonymous_cookie_token,
        )
        effective_runtime = _effective_runtime(
            runtime=runtime,
            rollout_policy=rollout_policy,
            identity=identity,
            access_control_service=access_control_service,
        )
        if identity and html_identity(access_control_service, identity) is not identity:
            # Use the existing single-document endpoint even on direct-upload deployments.
            effective_runtime = ConversionRuntimeConfig.from_mapping({"CONVERSION_BATCH_MAX_FILES": "1"})
    return ConversionRuntimeResponse(
        architecture_mode=effective_runtime.architecture_mode.value,
        upload_mode=effective_runtime.upload_mode.value,
        execution_mode=effective_runtime.execution_mode.value,
        batch_max_files=_runtime_batch_max_files(effective_runtime, identity),
        direct_batch_enabled=_direct_batch_enabled(effective_runtime),
        fallback_endpoint="/api/conversions/upload",
    )


@router.post("/api/conversion-batches", response_model=ConversionBatchResponse, status_code=201)
@router.post(
    "/api/pro/conversion-batches",
    response_model=ConversionBatchResponse,
    status_code=201,
    dependencies=[Depends(require_pro_browser_request)],
)
def create_conversion_batch(
    http_request: Request,
    request: CreateConversionBatchRequest,
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=200),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    anonymous_cookie_token: str | None = Cookie(default=None, alias=ANONYMOUS_IDENTITY_COOKIE_NAME),
    runtime: ConversionRuntimeConfig = Depends(get_conversion_runtime_config),
    rollout_policy: AsyncConversionRolloutPolicy = Depends(get_async_conversion_rollout_policy),
    service: ConversionBatchService | None = Depends(get_conversion_batch_service),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> ConversionBatchResponse:
    check_browser_owner(http_request, access_control_service, request.user_token, request.anonymous_fingerprint)
    identity = _resolve_identity(
        access_control_service=access_control_service,
        anonymous_cookie_token=anonymous_cookie_token,
        anonymous_fingerprint=request.anonymous_fingerprint,
        user_token=request.user_token,
        authorization=authorization,
        access_cookie_token=access_cookie_token,
    )
    _require_batch_entitlement(
        identity,
        files_count=len(request.files),
        pro_endpoint=_is_pro_batch_request(http_request),
        access=access_control_service,
    )
    if (any(item.filename.strip().lower().endswith(".pdf") for item in request.files)
            and html_identity(access_control_service, identity) is not identity):
        raise HTTPException(409, "Atualize a página do conversor para enviar o PDF com sua franquia individual.")
    active_service = _require_direct_batch(
        runtime,
        service,
        rollout_policy=rollout_policy,
        identity=identity,
        access_control_service=access_control_service,
        files_count=len(request.files),
    )
    files = [ConversionBatchFile(**item.model_dump()) for item in request.files]
    enforce_public_request(
        access_control_service, http_request, kind="conversion", identity=identity, units=len(files),
        operation_id=f"{identity.identity_id}:{idempotency_key}",
    )
    mode_options = {}
    if _is_pro_batch_request(http_request):
        mode_options['product'] = 'pro'
    if request.ocr_mode == "pro":
        from app.application.conversion.pro_conversion import ConversionProAccessError, ConversionProQuota

        budget = ConversionProQuota(access_control_service)
        try:
            budget.require_access(identity)
        except ConversionProAccessError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if len(request.files) != 1 or not request.files[0].filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="A Conversão PRO aceita um único PDF por solicitação.")
        if budget.remaining(identity) < 1:
            record_batch_quota_rejection(
                access_control_service=access_control_service, identity=identity, files=files,
                idempotency_key=idempotency_key, quota_code="pro_monthly_pages_quota_exceeded", ocr_mode=request.ocr_mode,
            )
            raise HTTPException(status_code=429, detail="O limite mensal da Conversão PRO foi atingido.")
        mode_options["ocr_mode"] = "pro"
    if request.purpose == "financial_import":
        if mode_options.get("product") != "pro":
            raise HTTPException(400, "A importação financeira exige acesso à Central.")
        from app.application.central_rollout import provision_central
        from app.dependencies import get_canonical_pro_service

        canonical = get_canonical_pro_service()
        if canonical is not None:
            provision_central(canonical.repository, identity.identity_id)
        mode_options["financial_intent"] = "explicit"
    try:
        required_units = len(request.files) if identity.quota_mode == "conversion" else 1
        from app.application.office_billing import STRUCTURED_FORMATS, office_billing

        if office_billing(identity, mode_options.get('product', 'free')):
            required_units = sum(Path(item.filename).suffix.lower().lstrip('.') not in STRUCTURED_FORMATS for item in request.files)
        if required_units:
            access_control_service.ensure_quota_available(identity, required_units=required_units)
        prepared = active_service.create(
            identity=identity,
            files=files,
            idempotency_key=idempotency_key,
            **mode_options,
        )
    except QuotaExceededError as exc:
        quota_code = "monthly_pages_quota_exceeded" if identity.quota_mode == "pages" else "weekly_quota_exceeded"
        record_batch_quota_rejection(
            access_control_service=access_control_service, identity=identity, files=files,
            idempotency_key=idempotency_key, quota_code=quota_code, ocr_mode=request.ocr_mode,
            exception_class=type(exc).__name__,
        )
        try:
            remaining = None if identity.plan_code == "equipe" else access_control_service.get_remaining_quota(identity)
            reset_at = access_control_service.get_quota_reset_at(identity)
        except QuotaExceededError:
            remaining, reset_at = None, None
        raise HTTPException(
            status_code=429,
            detail={
                "code": quota_reason(identity),
                "message": "O saldo do plano não é suficiente para esta conversão.",
                "identity_type": identity.identity_type,
                "quota_mode": identity.quota_mode,
                "quota_limit": identity.quota_limit,
                "quota_remaining": remaining,
                "reset_at": reset_at,
            },
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _log_batch_error("conversion_batch_create_failed", exc)
        raise HTTPException(
            status_code=503,
            detail={"code": "conversion_batch_temporarily_unavailable", "message": "Tente novamente em alguns segundos."},
            headers={"Retry-After": "5"},
        ) from exc
    _log_batch_event(
        "conversion_batch_created" if prepared.created else "conversion_batch_reused",
        batch_id=prepared.snapshot.batch.batch_id,
        status=prepared.snapshot.batch.status.value,
        files_count=len(prepared.snapshot.jobs),
    )
    if prepared.created and mode_options.get('product') == 'pro':
        from app.application.office_telemetry import office_event
        office_event(access_control_service, identity.identity_id, 'office_upload')
    return _prepared_response(prepared)


@router.post("/api/conversion-batches/{batch_id}/submit", response_model=ConversionBatchResponse, status_code=202)
@router.post(
    "/api/pro/conversion-batches/{batch_id}/submit",
    response_model=ConversionBatchResponse,
    status_code=202,
    dependencies=[Depends(require_pro_browser_request)],
)
def submit_conversion_batch(
    http_request: Request,
    batch_id: str,
    request: SubmitConversionBatchRequest,
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    anonymous_cookie_token: str | None = Cookie(default=None, alias=ANONYMOUS_IDENTITY_COOKIE_NAME),
    runtime: ConversionRuntimeConfig = Depends(get_conversion_runtime_config),
    rollout_policy: AsyncConversionRolloutPolicy = Depends(get_async_conversion_rollout_policy),
    service: ConversionBatchService | None = Depends(get_conversion_batch_service),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> ConversionBatchResponse:
    identity = _resolve_identity(
        access_control_service=access_control_service,
        anonymous_cookie_token=anonymous_cookie_token,
        anonymous_fingerprint=request.anonymous_fingerprint,
        user_token=request.user_token,
        authorization=authorization,
        access_cookie_token=access_cookie_token,
    )
    if _is_pro_batch_request(http_request):
        _require_batch_entitlement(identity, pro_endpoint=True, access=access_control_service)
    active_service = _require_direct_batch(
        runtime,
        service,
        rollout_policy=rollout_policy,
        identity=identity,
        access_control_service=access_control_service,
    )
    existing = active_service.repository.get_for_owner(
        batch_id,
        identity_type=identity.identity_type,
        identity_id=identity.identity_id,
    )
    if existing is None:
        raise HTTPException(status_code=404, detail="Conversion batch not found.")
    _require_batch_entitlement(
        identity,
        files_count=len(existing.jobs),
        pro_endpoint=_is_pro_batch_request(http_request) or any(item.job.product == 'pro' for item in existing.jobs),
        access=access_control_service,
    )
    trace_id = getattr(http_request.state, "conversion_trace", None) or safe_trace_id(x_request_id)
    try:
        snapshot = active_service.submit(
            batch_id=batch_id, identity=identity, trace_id=trace_id,
            failed_upload_job_ids=request.failed_upload_job_ids,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Conversion batch not found.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        _log_batch_error("conversion_batch_submit_failed", exc, batch_id=batch_id)
        error_response = getattr(exc, "response", None)
        error_payload = error_response.get("Error") if isinstance(error_response, dict) else {}
        error_code = str(error_payload.get("Code") or "") if isinstance(error_payload, dict) else ""
        if error_code in {"404", "NoSuchKey", "NotFound"}:
            raise HTTPException(
                status_code=409,
                detail={"code": "conversion_upload_not_ready", "message": "Um ou mais uploads ainda não foram concluídos."},
            ) from exc
        raise HTTPException(
            status_code=503,
            detail={"code": "conversion_queue_temporarily_unavailable",
                    "message": "Não foi possível confirmar o processamento. Consulte o andamento antes de reenviar."},
            headers={"Retry-After": "5"},
        ) from exc
    _log_batch_event(
        "conversion_batch_submitted",
        batch_id=snapshot.batch.batch_id,
        status=snapshot.batch.status.value,
        files_count=len(snapshot.jobs),
    )
    return _snapshot_response(snapshot)


@router.get("/api/pro/conversion-batches", response_model=ConversionBatchListResponse)
def list_conversion_batches(
    response: Response,
    limit: int = Query(default=20, ge=1, le=50),
    cursor: str | None = Query(default=None, max_length=500),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    runtime: ConversionRuntimeConfig = Depends(get_conversion_runtime_config),
    rollout_policy: AsyncConversionRolloutPolicy = Depends(get_async_conversion_rollout_policy),
    service: ConversionBatchService | None = Depends(get_conversion_batch_service),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> ConversionBatchListResponse:
    identity = _resolve_identity(access_control_service=access_control_service, anonymous_cookie_token=None,
                                 anonymous_fingerprint=None, user_token=None, authorization=authorization,
                                 access_cookie_token=access_cookie_token)
    if identity.identity_type != "user":
        raise HTTPException(status_code=401, detail="An authenticated user session is required.")
    active = _require_async_service(runtime, service, rollout_policy=rollout_policy,
                                   identity=identity, access_control_service=access_control_service)
    before = None
    if cursor:
        try:
            raw = base64.b64decode(cursor + "=" * (-len(cursor) % 4), altchars=b"-_", validate=True)
            created, batch_id = json.loads(raw)
            created_at = datetime.fromisoformat(created)
            if created_at.tzinfo is None or not re.fullmatch(r"batch_[A-Za-z0-9_-]{1,80}", batch_id):
                raise ValueError("Invalid cursor")
            before = (created_at.astimezone(timezone.utc), batch_id)
        except (ValueError, TypeError, binascii.Error):
            raise HTTPException(status_code=400, detail="Invalid pagination cursor.") from None
    summaries = active.repository.list_for_owner(identity_type=identity.identity_type, identity_id=identity.identity_id,
                                                 limit=limit + 1, before=before, active_only=True)
    now = datetime.now(timezone.utc)
    items = []
    for summary in summaries[:limit]:
        expired = summary.expires_at <= now or summary.first_job_id is None
        items.append(ConversionBatchSummaryResponse(
            batch_id=summary.batch_id, status="expired" if expired else summary.status,
            created_at=summary.created_at, expires_at=summary.expires_at, is_expired=expired,
            files_count=summary.files_count, completed_count=summary.completed_count,
            failed_count=summary.failed_count, pending_count=summary.pending_count,
            first_job_id=None if expired else summary.first_job_id,
        ))
    next_cursor = None
    if len(summaries) > limit:
        last = summaries[limit - 1]
        next_cursor = base64.urlsafe_b64encode(json.dumps([last.created_at.isoformat(), last.batch_id]).encode()).decode().rstrip("=")
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Cookie, Authorization"
    return ConversionBatchListResponse(items=items, next_cursor=next_cursor)


@router.get("/api/conversion-batches/{batch_id}", response_model=ConversionBatchResponse)
@router.get("/api/pro/conversion-batches/{batch_id}", response_model=ConversionBatchResponse)
def get_conversion_batch(
    batch_id: str,
    request: Request,
    response: Response,
    if_none_match: str | None = Header(default=None),
    anonymous_fingerprint: str | None = Query(default=None, max_length=500),
    user_token: str | None = Query(default=None, max_length=500),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    anonymous_cookie_token: str | None = Cookie(default=None, alias=ANONYMOUS_IDENTITY_COOKIE_NAME),
    runtime: ConversionRuntimeConfig = Depends(get_conversion_runtime_config),
    rollout_policy: AsyncConversionRolloutPolicy = Depends(get_async_conversion_rollout_policy),
    service: ConversionBatchService | None = Depends(get_conversion_batch_service),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> ConversionBatchResponse:
    identity = _resolve_identity(
        access_control_service=access_control_service,
        anonymous_cookie_token=anonymous_cookie_token,
        anonymous_fingerprint=anonymous_fingerprint,
        user_token=user_token,
        authorization=authorization,
        access_cookie_token=access_cookie_token,
    )
    active_service = _require_async_service(
        runtime,
        service,
        rollout_policy=rollout_policy,
        identity=identity,
        access_control_service=access_control_service,
    )
    if request.url.path.startswith("/api/pro/") and identity.identity_type == "user" and identity.batch_conversion_enabled:
        unchanged = unchanged_workspace(active_service.repository, response, if_none_match,
                                        owner=identity.identity_id, batch_id=batch_id)
        if unchanged is not None:
            return unchanged
    snapshot = active_service.repository.get_for_owner(
        batch_id,
        identity_type=identity.identity_type,
        identity_id=identity.identity_id,
    )
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Conversion batch not found.")
    request.state.journey_reason = snapshot.batch.status.value
    return _snapshot_response(snapshot)


@router.get("/api/conversion-batches/{batch_id}/jobs/{job_id}/document")
@router.get("/api/pro/conversion-batches/{batch_id}/jobs/{job_id}/document")
def get_conversion_job_document(
    batch_id: str,
    job_id: str,
    download: bool = Query(default=False),
    anonymous_fingerprint: str | None = Query(default=None, max_length=500),
    user_token: str | None = Query(default=None, max_length=500),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    anonymous_cookie_token: str | None = Cookie(default=None, alias=ANONYMOUS_IDENTITY_COOKIE_NAME),
    runtime: ConversionRuntimeConfig = Depends(get_conversion_runtime_config),
    rollout_policy: AsyncConversionRolloutPolicy = Depends(get_async_conversion_rollout_policy),
    service: ConversionBatchService | None = Depends(get_conversion_batch_service),
    document_store: ConversionDocumentStore = Depends(get_conversion_batch_document_store),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> Response:
    identity = _resolve_identity(
        access_control_service=access_control_service,
        anonymous_cookie_token=anonymous_cookie_token,
        anonymous_fingerprint=anonymous_fingerprint,
        user_token=user_token,
        authorization=authorization,
        access_cookie_token=access_cookie_token,
    )
    snapshot = _owned_snapshot(
        batch_id=batch_id,
        identity=identity,
        runtime=runtime,
        rollout_policy=rollout_policy,
        service=service,
        access_control_service=access_control_service,
    )
    record = next((item for item in snapshot.jobs if item.job.job_id == job_id), None)
    if (
        record is None
        or (record.job.document.file_type != "pdf" and not download)
        or record.expires_at <= datetime.now(timezone.utc)
    ):
        raise HTTPException(status_code=404, detail="Conversion document not found.")
    try:
        document = document_store.load(record.job.document)
    except Exception as exc:
        logger.warning(
            "conversion_workspace_document_unavailable",
            extra={"batch_id": batch_id, "job_id": job_id, "error_class": type(exc).__name__},
        )
        raise HTTPException(status_code=404, detail="Conversion document not found.") from exc
    filename = Path(document.filename).name or "extrato.pdf"
    return Response(
        content=document.raw_bytes,
        media_type="application/octet-stream" if download else "application/pdf",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f"{'attachment' if download else 'inline'}; filename*=UTF-8''{quote(filename)}",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/api/conversion-batches/{batch_id}/jobs/{job_id}/review",
    response_model=ConversionJobReviewResponse,
)
@router.post(
    "/api/pro/conversion-batches/{batch_id}/jobs/{job_id}/review",
    response_model=ConversionJobReviewResponse,
    dependencies=[Depends(require_pro_browser_request)],
)
def review_conversion_job(
    batch_id: str,
    job_id: str,
    request: ConversionBatchIdentityRequest,
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    anonymous_cookie_token: str | None = Cookie(default=None, alias=ANONYMOUS_IDENTITY_COOKIE_NAME),
    runtime: ConversionRuntimeConfig = Depends(get_conversion_runtime_config),
    rollout_policy: AsyncConversionRolloutPolicy = Depends(get_async_conversion_rollout_policy),
    service: ConversionBatchService | None = Depends(get_conversion_batch_service),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> ConversionJobReviewResponse:
    identity = _resolve_identity(
        access_control_service=access_control_service,
        anonymous_cookie_token=anonymous_cookie_token,
        anonymous_fingerprint=request.anonymous_fingerprint,
        user_token=request.user_token,
        authorization=authorization,
        access_cookie_token=access_cookie_token,
    )
    snapshot = _owned_snapshot(
        batch_id=batch_id,
        identity=identity,
        runtime=runtime,
        rollout_policy=rollout_policy,
        service=service,
        access_control_service=access_control_service,
    )
    if not any(item.job.job_id == job_id for item in snapshot.jobs):
        raise HTTPException(status_code=404, detail="Conversion job not found.")
    if service is None:  # protected by _owned_snapshot
        raise HTTPException(status_code=404, detail="Conversion batch not found.")
    try:
        record = next(item for item in snapshot.jobs if item.job.job_id == job_id)
        from app.application.document_retention import can_edit_documents
        if record.job.product == 'pro' and not can_edit_documents(access_control_service, identity.identity_id):
            raise HTTPException(403, 'Renove seu plano para revisar. '
                                'Seus documentos continuam disponíveis para consulta e download durante o prazo de retenção.')
        if request.preparation_context_version is not None:
            from app.application.pro_organization import OrganizationService
            from app.routers.office_documents import current_record
            context = OrganizationService(access_control_service.db).contexts(identity.identity_id, [job_id]).get(job_id, {})
            if not context.get('client_id') or context.get('version') != request.preparation_context_version:
                raise HTTPException(409, 'A associação ao cliente mudou. Confira o cliente antes de confirmar a importação.')
            current = current_record(record, identity.identity_id,
                (get_async_conversion_report_service(), get_report_service()))
            updated = ((current.result.payload or {}).get('analysis') or {}).get('updated_at') if current.result else None
            if request.expected_updated_at and updated and request.expected_updated_at != updated:
                raise AnalysisEditConflictError
        canonical = resolve_canonical(identity, record.result.analysis_id) if record.result else None
        if canonical:
            saved = canonical.canonical.edit(canonical.scope, [], mark_reviewed=True,
                editing_context=request.editing_context,
                expected_version=request.expected_version, expected_updated_at=request.expected_updated_at,
                operation_id=request.operation_id)
            return Response(content=json.dumps({"job_id": job_id, "reviewed_at": saved["reviewed_at"],
                            "version": saved["version"], "updated_at": saved["updated_at"],
                            "movement_versions": saved["movement_versions"]}), media_type="application/json")
        reviewed_at = ReviewCommandService().mark_reviewed(service.repository, job_id)
    except AnalysisEditConflictError:
        raise HTTPException(409, "Este documento foi alterado em outra sessão ou está com a revisão suspensa.") from None
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return ConversionJobReviewResponse(job_id=job_id, reviewed_at=reviewed_at)


@router.post("/api/conversion-batches/{batch_id}/jobs/{job_id}/retry", response_model=ConversionBatchResponse)
@router.post(
    "/api/pro/conversion-batches/{batch_id}/jobs/{job_id}/retry",
    response_model=ConversionBatchResponse,
    dependencies=[Depends(require_pro_browser_request)],
)
def retry_conversion_job(
    http_request: Request,
    batch_id: str,
    job_id: str,
    request: ConversionBatchIdentityRequest,
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    anonymous_cookie_token: str | None = Cookie(default=None, alias=ANONYMOUS_IDENTITY_COOKIE_NAME),
    runtime: ConversionRuntimeConfig = Depends(get_conversion_runtime_config),
    rollout_policy: AsyncConversionRolloutPolicy = Depends(get_async_conversion_rollout_policy),
    service: ConversionBatchService | None = Depends(get_conversion_batch_service),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> ConversionBatchResponse:
    identity = _resolve_identity(
        access_control_service=access_control_service,
        anonymous_cookie_token=anonymous_cookie_token,
        anonymous_fingerprint=request.anonymous_fingerprint,
        user_token=request.user_token,
        authorization=authorization,
        access_cookie_token=access_cookie_token,
    )
    active_service = _require_async_service(
        runtime,
        service,
        rollout_policy=rollout_policy,
        identity=identity,
        access_control_service=access_control_service,
    )
    try:
        retry_record = active_service.repository.get(job_id)
        from app.application.document_retention import can_edit_documents
        if (retry_record and retry_record.job.identity.identity_id == identity.identity_id
                and retry_record.job.product == 'pro' and not can_edit_documents(access_control_service, identity.identity_id)):
            raise HTTPException(403, 'Renove seu plano para processar documentos novamente.')
        snapshot = active_service.retry(
            batch_id=batch_id,
            job_id=job_id,
            identity=identity,
            trace_id=getattr(http_request.state, "conversion_trace", None) or safe_trace_id(x_request_id),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Conversion job not found.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _snapshot_response(snapshot)


@router.get("/api/conversion-batches/{batch_id}/export")
@router.get("/api/pro/conversion-batches/{batch_id}/export")
def export_conversion_batch(
    batch_id: str,
    expected_versions: str | None = Query(default=None, max_length=10000),
    anonymous_fingerprint: str | None = Query(default=None, max_length=500),
    user_token: str | None = Query(default=None, max_length=500),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    anonymous_cookie_token: str | None = Cookie(default=None, alias=ANONYMOUS_IDENTITY_COOKIE_NAME),
    runtime: ConversionRuntimeConfig = Depends(get_conversion_runtime_config),
    rollout_policy: AsyncConversionRolloutPolicy = Depends(get_async_conversion_rollout_policy),
    service: ConversionBatchService | None = Depends(get_conversion_batch_service),
    report_service: ReportService = Depends(get_report_service),
    async_report_service: ReportService | None = Depends(get_async_conversion_report_service),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> Response:
    identity = _resolve_identity(
        access_control_service=access_control_service,
        anonymous_cookie_token=anonymous_cookie_token,
        anonymous_fingerprint=anonymous_fingerprint,
        user_token=user_token,
        authorization=authorization,
        access_cookie_token=access_cookie_token,
    )
    snapshot = _owned_snapshot(
        batch_id=batch_id,
        identity=identity,
        runtime=runtime,
        rollout_policy=rollout_policy,
        service=service,
        access_control_service=access_control_service,
    )
    try:
        versions = json.loads(expected_versions) if expected_versions else {}
        if not isinstance(versions, dict):
            raise ValueError
    except (ValueError, TypeError):
        raise HTTPException(400, "Invalid export versions") from None
    checks = []
    candidates = [item for item in (async_report_service, report_service) if item is not None]
    buffer = BytesIO()
    exported = 0
    used_names: set[str] = set()
    with ZipFile(buffer, mode="w", compression=ZIP_DEFLATED) as archive:
        for record in snapshot.jobs:
            record = canonical_display_record(record, identity.identity_id)
            if record.result is None:
                continue
            analysis = (record.result.payload or {}).get("analysis") or {}
            file_format = "xlsx" if analysis.get("financial_document") is not None else "ofx"
            data = export_canonical_record(record, identity.identity_id, file_format, checks, versions)
            report_path = None if data is not None else _find_convert_report(
                record.result.analysis_id,
                candidates=candidates,
                file_format=file_format,
            )
            if report_path is None and data is None:
                continue
            archive_name = _unique_export_name(
                filename=record.job.document.filename,
                analysis_id=record.result.analysis_id,
                used_names=used_names,
                file_format=file_format,
            )
            archive.writestr(archive_name, data if data is not None else report_path.read_bytes())
            exported += 1
    validate_export_checks(checks)
    if exported == 0:
        raise HTTPException(status_code=409, detail="No completed conversion is available for export.")
    return Response(
        content=buffer.getvalue(),
        media_type="application/zip",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f'attachment; filename="lote-{batch_id}.zip"',
            "X-Conversion-Count": str(exported),
            "X-Content-Type-Options": "nosniff",
        },
    )


def _owned_snapshot(
    *,
    batch_id: str,
    identity,
    runtime: ConversionRuntimeConfig,
    rollout_policy: AsyncConversionRolloutPolicy,
    service: ConversionBatchService | None,
    access_control_service: AccessControlService,
) -> ConversionBatchSnapshot:
    active_service = _require_async_service(
        runtime,
        service,
        rollout_policy=rollout_policy,
        identity=identity,
        access_control_service=access_control_service,
    )
    snapshot = active_service.repository.get_for_owner(
        batch_id,
        identity_type=identity.identity_type,
        identity_id=identity.identity_id,
    )
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Conversion batch not found.")
    return snapshot


def _find_convert_report(analysis_id: str, *, candidates: list[ReportService], file_format: str = "ofx") -> Path | None:
    for candidate in candidates:
        try:
            return candidate.get_convert_report_path(analysis_id, file_format=file_format)
        except ExportTextError as exc:
            raise HTTPException(400, f"O lote não foi baixado. {exc}") from exc
        except AnalysisNotFoundError:
            continue
    return None


def _unique_export_name(*, filename: str, analysis_id: str, used_names: set[str], file_format: str = "ofx") -> str:
    stem = Path(filename).stem.strip() or analysis_id
    sanitized = "".join(character if character.isalnum() or character in {"-", "_"} else "-" for character in stem)
    base = sanitized.strip("-") or analysis_id
    candidate = f"{base}.{file_format}"
    suffix = 2
    while candidate.lower() in used_names:
        candidate = f"{base}-{suffix}.{file_format}"
        suffix += 1
    used_names.add(candidate.lower())
    return candidate


def _resolve_identity(
    *,
    access_control_service: AccessControlService,
    anonymous_cookie_token: str | None,
    anonymous_fingerprint: str | None,
    user_token: str | None,
    authorization: str | None,
    access_cookie_token: str | None,
):
    resolved_anonymous_fingerprint = resolve_anonymous_fingerprint_with_cookie(
        access_control_service=access_control_service,
        anonymous_cookie_token=anonymous_cookie_token,
        legacy_fingerprint=anonymous_fingerprint,
    )
    try:
        return resolve_conversion_identity(
            access_control_service=access_control_service,
            anonymous_fingerprint=resolved_anonymous_fingerprint,
            user_token=user_token,
            authorization=authorization,
            access_cookie_token=access_cookie_token,
        )
    except InvalidUserTokenError as exc:
        if authorization or user_token or access_cookie_token:
            raise identity_error("access_invalid") from exc
        raise identity_error("anonymous_invalid" if anonymous_cookie_token else "identity_missing") from exc


def _direct_batch_enabled(runtime: ConversionRuntimeConfig) -> bool:
    return (
        runtime.architecture_mode == ConversionArchitectureMode.ASYNC_AWS
        and runtime.upload_mode == ConversionUploadMode.DIRECT_S3
        and runtime.execution_mode == ConversionExecutionMode.SQS_LAMBDA
    )


def _resolve_optional_identity(
    *,
    access_control_service: AccessControlService,
    authorization: str | None,
    access_cookie_token: str | None,
    anonymous_cookie_token: str | None,
):
    try:
        user_token = resolve_user_token_with_session(
            access_control_service=access_control_service,
            authorization=authorization,
            explicit_user_token=None,
            access_cookie_token=access_cookie_token,
        )
        if user_token:
            return access_control_service.resolve_identity(
                anonymous_fingerprint=None,
                user_token=user_token,
            )
        anonymous_fingerprint = resolve_anonymous_fingerprint_with_cookie(
            access_control_service=access_control_service,
            anonymous_cookie_token=anonymous_cookie_token,
            legacy_fingerprint=None,
        )
        if anonymous_fingerprint:
            return access_control_service.resolve_identity(
                anonymous_fingerprint=anonymous_fingerprint,
                user_token=None,
            )
        return None
    except InvalidUserTokenError:
        return None


def _effective_runtime(
    *,
    runtime: ConversionRuntimeConfig,
    rollout_policy: AsyncConversionRolloutPolicy,
    identity,
    access_control_service: AccessControlService,
) -> ConversionRuntimeConfig:
    if _direct_batch_enabled(runtime):
        return runtime
    rollout_batch_max_files = rollout_policy.batch_max_files(
        identity=identity,
        access_control_service=access_control_service,
        configured_max=runtime.batch_max_files,
    )
    if rollout_batch_max_files is not None:
        return ConversionRuntimeConfig(
            architecture_mode=ConversionArchitectureMode.ASYNC_AWS,
            upload_mode=ConversionUploadMode.DIRECT_S3,
            execution_mode=ConversionExecutionMode.SQS_LAMBDA,
            batch_max_files=rollout_batch_max_files,
        )
    return runtime


def _runtime_batch_max_files(runtime: ConversionRuntimeConfig, identity) -> int:
    configured_max = max(1, int(runtime.batch_max_files))
    if not _direct_batch_enabled(runtime):
        return configured_max
    if identity is None or identity.identity_type != "user" or not identity.batch_conversion_enabled:
        return 1
    return min(configured_max, max(1, int(identity.batch_max_files)))


def _require_direct_batch(
    runtime: ConversionRuntimeConfig,
    service: ConversionBatchService | None,
    *,
    rollout_policy: AsyncConversionRolloutPolicy,
    identity,
    access_control_service: AccessControlService,
    files_count: int | None = None,
) -> ConversionBatchService:
    effective_runtime = _effective_runtime(
        runtime=runtime,
        rollout_policy=rollout_policy,
        identity=identity,
        access_control_service=access_control_service,
    )
    if not _direct_batch_enabled(effective_runtime) or service is None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "async_conversion_disabled",
                "message": "A conversão assíncrona está desativada; use o fluxo atual.",
                "fallback_endpoint": "/api/conversions/upload",
            },
        )
    if files_count is not None and files_count > effective_runtime.batch_max_files:
        raise HTTPException(
            status_code=400,
            detail="Percentage rollout conversions accept only one file per batch.",
        )
    return service


def _is_pro_batch_request(request: Request) -> bool:
    return request.url.path.startswith("/api/pro/conversion-batches")


def _require_batch_entitlement(
    identity,
    *,
    files_count: int | None = None,
    pro_endpoint: bool = False,
    access: AccessControlService | None = None,
) -> None:
    is_multi_file = files_count is not None and files_count > 1
    if not pro_endpoint and not is_multi_file:
        return
    from app.application.document_retention import can_edit_documents
    current_plan = identity.identity_type == 'user' and identity.batch_conversion_enabled and (
        access is None or can_edit_documents(access, identity.identity_id))
    if identity.identity_type != "user" or not current_plan:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "batch_plan_required",
                "message": "A conversão em lote requer um plano com esse recurso habilitado.",
            },
        )
    plan_batch_max_files = max(1, int(identity.batch_max_files))
    if files_count is not None and files_count > plan_batch_max_files:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "batch_file_limit_exceeded",
                "message": f"Este plano permite no máximo {plan_batch_max_files} arquivos por lote.",
                "batch_max_files": plan_batch_max_files,
            },
        )


def _require_async_service(
    runtime: ConversionRuntimeConfig,
    service: ConversionBatchService | None,
    *,
    rollout_policy: AsyncConversionRolloutPolicy,
    identity,
    access_control_service: AccessControlService,
) -> ConversionBatchService:
    effective_runtime = _effective_runtime(
        runtime=runtime,
        rollout_policy=rollout_policy,
        identity=identity,
        access_control_service=access_control_service,
    )
    if effective_runtime.architecture_mode != ConversionArchitectureMode.ASYNC_AWS or service is None:
        raise HTTPException(status_code=404, detail="Conversion batch not found.")
    return service


def _prepared_response(prepared: PreparedConversionBatch) -> ConversionBatchResponse:
    response = _snapshot_response(prepared.snapshot)
    response.created = prepared.created
    response.uploads = [
        ConversionUploadResponse(
            job_id=item.job_id,
            filename=item.document.filename,
            url=item.upload_url,
            fields=item.upload_fields,
            expires_in_seconds=item.expires_in_seconds,
        )
        for item in prepared.uploads
    ]
    return response


def _snapshot_response(snapshot: ConversionBatchSnapshot) -> ConversionBatchResponse:
    records = [canonical_display_record(record, snapshot.batch.identity_id) for record in snapshot.jobs]
    return ConversionBatchResponse(
        batch_id=snapshot.batch.batch_id,
        status=snapshot.batch.status.value,
        created_at=snapshot.batch.created_at.isoformat(),
        jobs=[
            ConversionBatchJobResponse(
                job_id=record.job.job_id,
                filename=record.job.document.filename,
                status=record.status.value,
                ocr_mode=record.job.ocr_mode,
                analysis_id=record.result.analysis_id if record.result else None,
                failure_reason=(quota_reason(record.job.identity)
                                if record.failure and record.failure.code in ("QuotaExceededError", "quota_exceeded")
                                else None),
                error_code=record.failure.code if record.failure else None,
                error_message=record.failure.message if record.failure else None,
                result=enrich_legacy_conversion_result(record.result.payload) if record.result else None,
                reviewed_at=(
                    str(record.result.payload.get("reviewed_at") or "").strip() or None
                    if record.result and record.result.payload
                    else None
                ),
            )
            for record in records
        ],
    )


def _log_batch_error(event: str, exc: Exception, *, batch_id: str | None = None) -> None:
    logger.error(
        json.dumps(
            {
                "event": event,
                "batch_id": batch_id,
                "error_class": type(exc).__name__,
            },
            separators=(",", ":"),
            sort_keys=True,
        )
    )


def _log_batch_event(
    event: str,
    *,
    batch_id: str,
    status: str,
    files_count: int,
) -> None:
    logger.info(
        json.dumps(
            {
                "event": event,
                "batch_id": batch_id,
                "status": status,
                "files_count": files_count,
            },
            separators=(",", ":"),
            sort_keys=True,
        )
    )
