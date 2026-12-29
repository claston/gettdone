import json
import logging
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BeforeValidator

from app.application import (
    AccessControlService,
    AnalysisAccessDeniedError,
    AnalysisEditConflictError,
    AnalysisNotFoundError,
    InvalidUserTokenError,
    ReportService,
)
from app.application import prepaid_delivery as delivery
from app.application.conversion.async_conversion_rollout import AsyncConversionRolloutPolicy
from app.application.conversion.conversion_batch_service import ConversionBatchService
from app.application.conversion.conversion_runtime_config import (
    ConversionArchitectureMode,
    ConversionRuntimeConfig,
)
from app.application.conversion_feedback import save_feedback
from app.application.errors import InvalidFileContentError
from app.application.normalization.money import money_float
from app.application.ofx_text import ExportTextError
from app.dependencies import (
    get_access_control_service,
    get_async_conversion_report_service,
    get_async_conversion_rollout_policy,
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
from app.routers.canonical_pro import canonical_bytes, legacy_analysis_guard, resolve_canonical
from app.routers.pro_security import require_pro_browser_request
from app.schemas import ConversionFeedbackRequest, ConvertEditsRequest, ConvertEditsResponse

router = APIRouter()
logger = logging.getLogger(__name__)


def require_retained_document_write(access, identity, analysis_id):
    if identity.identity_type != 'user' or not access._use_postgres:
        return
    with access.db.connect() as conn:
        retained = access.db.fetchone(conn, """SELECT 1 FROM conversion_jobs WHERE result_analysis_id=?
            AND product='pro' AND identity->>'identity_id'=? LIMIT 1""", (analysis_id, identity.identity_id))
    from app.application.document_retention import can_edit_documents
    if retained and not can_edit_documents(access, identity.identity_id):
        raise HTTPException(403, 'Renove seu plano para editar. Durante o prazo de retenção, você pode consultar e baixar os documentos.')


@router.put("/conversion-feedback/{processing_id}")
def put_conversion_feedback(
    processing_id: str,
    payload: ConversionFeedbackRequest,
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    anonymous_cookie_token: str | None = Cookie(default=None, alias=ANONYMOUS_IDENTITY_COOKIE_NAME),
    service: ReportService = Depends(get_report_service),
    async_service: ReportService | None = Depends(get_async_conversion_report_service),
    runtime: ConversionRuntimeConfig = Depends(get_conversion_runtime_config),
    rollout_policy: AsyncConversionRolloutPolicy = Depends(get_async_conversion_rollout_policy),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> dict:
    try:
        user_token = resolve_user_token_with_session(
            access_control_service=access_control_service, authorization=authorization,
            explicit_user_token=None, access_cookie_token=access_cookie_token,
        )
        fingerprint = resolve_anonymous_fingerprint_with_cookie(
            access_control_service=access_control_service, anonymous_cookie_token=anonymous_cookie_token,
            legacy_fingerprint=None,
        )
        identity = access_control_service.resolve_identity(anonymous_fingerprint=fingerprint, user_token=user_token or None)
        delivery.require_receipt(access_control_service, identity, processing_id)
        _select_convert_report_service(
            analysis_id=processing_id, legacy_service=service, async_service=async_service,
            runtime=runtime, rollout_policy=rollout_policy, identity=identity, access_control_service=access_control_service,
        )
    except InvalidUserTokenError:
        raise HTTPException(status_code=401, detail="A product identity is required.") from None
    except AnalysisNotFoundError:
        raise HTTPException(status_code=404, detail="Analysis not found") from None
    except AnalysisAccessDeniedError:
        raise HTTPException(status_code=403, detail="Access denied for this analysis.") from None
    return save_feedback(access_control_service, identity=identity, processing_id=processing_id, answer=payload.answer)


def _record_download_safely(
    access_control_service: AccessControlService,
    *,
    identity,
    processing_id: str,
    download_format: str,
) -> None:
    try:
        access_control_service.record_product_event(
            identity=identity,
            event_type="download",
            processing_id=processing_id,
            download_format=download_format,
        )
    except Exception:
        logger.warning(
            "product_download_telemetry_failed processing_id=%s format=%s",
            processing_id,
            download_format,
            exc_info=True,
        )

@router.get("/report/{analysis_id}", response_model=None)
def get_report(
    analysis_id: str,
    anonymous_fingerprint: str | None = Query(default=None),
    authorization: str | None = Header(default=None),
    user_token: str | None = Query(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    anonymous_cookie_token: str | None = Cookie(default=None, alias=ANONYMOUS_IDENTITY_COOKIE_NAME),
    service: ReportService = Depends(get_report_service),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> FileResponse:
    try:
        resolved_user_token = resolve_user_token_with_session(
            access_control_service=access_control_service,
            authorization=authorization,
            explicit_user_token=user_token,
            access_cookie_token=access_cookie_token,
        )
        resolved_anonymous_fingerprint = resolve_anonymous_fingerprint_with_cookie(
            access_control_service=access_control_service,
            anonymous_cookie_token=anonymous_cookie_token,
            legacy_fingerprint=anonymous_fingerprint,
        )
        identity = access_control_service.resolve_identity(
            anonymous_fingerprint=resolved_anonymous_fingerprint,
            user_token=resolved_user_token or None,
        )
        delivery.require_receipt(access_control_service, identity, analysis_id)
        service.assert_report_owner(
            analysis_id=analysis_id,
            identity_type=identity.identity_type,
            identity_id=identity.identity_id,
            allow_unowned=False,
        )
        report_path = service.get_report_path(analysis_id)
    except ExportTextError as exc:
        raise HTTPException(400, str(exc)) from exc
    except AnalysisEditConflictError:
        canonical = resolve_canonical(identity, analysis_id, access=access_control_service)
        if canonical is None:
            raise HTTPException(409, "O resultado ou seu acesso mudou. Atualize o documento antes de continuar.") from None
        data, version = canonical_bytes(canonical.canonical, canonical.scope, "report.xlsx")
        return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Cache-Control": "private, no-store", "X-Analysis-Version": str(version),
                                 "Content-Disposition": f'attachment; filename="ofxsimples_report_{analysis_id}.xlsx"'})
    except AnalysisNotFoundError:
        raise HTTPException(status_code=404, detail="Analysis not found")
    except AnalysisAccessDeniedError:
        raise HTTPException(status_code=403, detail="Access denied for this analysis.")
    except InvalidUserTokenError:
        raise HTTPException(
            status_code=400,
            detail="Missing or invalid identity context. Start an anonymous session or authenticate.",
        )

    _record_download_safely(
        access_control_service,
        identity=identity,
        processing_id=analysis_id,
        download_format="xlsx",
    )
    return FileResponse(
        path=report_path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"ofxsimples_report_{analysis_id}.xlsx",
    )


@router.get("/reconcile-report/{analysis_id}")
def get_reconcile_report(
    analysis_id: str,
    file_format: Literal["xlsx", "csv"] = Query(default="xlsx", alias="format"),
    anonymous_fingerprint: str | None = Query(default=None),
    authorization: str | None = Header(default=None),
    user_token: str | None = Query(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    anonymous_cookie_token: str | None = Cookie(default=None, alias=ANONYMOUS_IDENTITY_COOKIE_NAME),
    service: ReportService = Depends(get_report_service),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> FileResponse:
    try:
        resolved_user_token = resolve_user_token_with_session(
            access_control_service=access_control_service,
            authorization=authorization,
            explicit_user_token=user_token,
            access_cookie_token=access_cookie_token,
        )
        resolved_anonymous_fingerprint = resolve_anonymous_fingerprint_with_cookie(
            access_control_service=access_control_service,
            anonymous_cookie_token=anonymous_cookie_token,
            legacy_fingerprint=anonymous_fingerprint,
        )
        identity = access_control_service.resolve_identity(
            anonymous_fingerprint=resolved_anonymous_fingerprint,
            user_token=resolved_user_token or None,
        )
        service.assert_reconcile_owner(
            analysis_id=analysis_id,
            identity_type=identity.identity_type,
            identity_id=identity.identity_id,
            allow_unowned=False,
        )
        report_path = service.get_reconcile_report_path(analysis_id=analysis_id, file_format=file_format)
    except AnalysisNotFoundError:
        raise HTTPException(status_code=404, detail="Analysis not found")
    except AnalysisAccessDeniedError:
        raise HTTPException(status_code=403, detail="Access denied for this analysis.")
    except InvalidUserTokenError:
        raise HTTPException(
            status_code=400,
            detail="Missing or invalid identity context. Start an anonymous session or authenticate.",
        )

    media_type = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if file_format == "xlsx"
        else "text/csv; charset=utf-8"
    )
    filename = f"ofxsimples_reconcile_{analysis_id}.{file_format}"
    _record_download_safely(
        access_control_service,
        identity=identity,
        processing_id=analysis_id,
        download_format=file_format,
    )
    return FileResponse(path=report_path, media_type=media_type, filename=filename)


def _checked_balance(value):
    try:
        return money_float(value) if value is not None else None
    except InvalidFileContentError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.head("/convert-report/{processing_id}")
def confirm_conversion_access(
    processing_id: str,
    request: Request,
    service: ReportService = Depends(get_report_service),
    async_service: ReportService | None = Depends(get_async_conversion_report_service),
    runtime: ConversionRuntimeConfig = Depends(get_conversion_runtime_config),
    rollout_policy: AsyncConversionRolloutPolicy = Depends(get_async_conversion_rollout_policy),
    access: AccessControlService = Depends(get_access_control_service),
):
    """Authorize a cached preview without generating a report or counting a download."""
    from app.routers.conversion_session import browser_identity, check_browser_owner

    check_browser_owner(request, access, None, None)
    kind = browser_identity(request, access)["identity_type"]
    if kind == "missing":
        raise HTTPException(401)
    try:
        token = resolve_user_token_with_session(
            access_control_service=access, authorization=None, explicit_user_token=None,
            access_cookie_token=request.cookies.get(SESSION_ACCESS_COOKIE_NAME),
        )
        fingerprint = resolve_anonymous_fingerprint_with_cookie(
            access_control_service=access, anonymous_cookie_token=request.cookies.get(ANONYMOUS_IDENTITY_COOKIE_NAME),
            legacy_fingerprint=None,
        )
        identity = access.resolve_identity(anonymous_fingerprint=fingerprint, user_token=token or None)
        delivery.require_receipt(access, identity, processing_id)
        _select_convert_report_service(
            analysis_id=processing_id, legacy_service=service, async_service=async_service, runtime=runtime,
            rollout_policy=rollout_policy, identity=identity, access_control_service=access,
        )
    except InvalidUserTokenError:
        raise HTTPException(401) from None
    except (AnalysisAccessDeniedError, AnalysisNotFoundError):
        raise HTTPException(404) from None
    return Response(status_code=204)


@router.get("/convert-report/{processing_id}", response_model=None)
def get_convert_report(
    processing_id: str,
    file_format: Literal["ofx", "csv", "xlsx"] = Query(default="ofx", alias="format"),
    expected_version: int | None = Query(default=None, ge=1),
    closing_balance: Annotated[float | None, Query(), BeforeValidator(_checked_balance)] = None,
    bank_branch: str | None = Query(default=None),
    account_number: str | None = Query(default=None),
    bank_code: str | None = Query(default=None),
    anonymous_fingerprint: str | None = Query(default=None),
    authorization: str | None = Header(default=None),
    user_token: str | None = Query(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    anonymous_cookie_token: str | None = Cookie(default=None, alias=ANONYMOUS_IDENTITY_COOKIE_NAME),
    service: ReportService = Depends(get_report_service),
    async_service: ReportService | None = Depends(get_async_conversion_report_service),
    runtime: ConversionRuntimeConfig = Depends(get_conversion_runtime_config),
    rollout_policy: AsyncConversionRolloutPolicy = Depends(get_async_conversion_rollout_policy),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> FileResponse:
    try:
        resolved_user_token = resolve_user_token_with_session(
            access_control_service=access_control_service,
            authorization=authorization,
            explicit_user_token=user_token,
            access_cookie_token=access_cookie_token,
        )
        resolved_anonymous_fingerprint = resolve_anonymous_fingerprint_with_cookie(
            access_control_service=access_control_service,
            anonymous_cookie_token=anonymous_cookie_token,
            legacy_fingerprint=anonymous_fingerprint,
        )
        identity = access_control_service.resolve_identity(
            anonymous_fingerprint=resolved_anonymous_fingerprint,
            user_token=resolved_user_token or None,
        )
        delivery.require_receipt(access_control_service, identity, processing_id)
        with legacy_analysis_guard(identity, processing_id):
            active_service = _select_convert_report_service(
                analysis_id=processing_id,
                legacy_service=service,
                async_service=async_service,
                runtime=runtime,
                rollout_policy=rollout_policy,
                identity=identity,
                access_control_service=access_control_service,
            )
            if hasattr(active_service, "canonical"):
                if any(value is not None for value in (closing_balance, bank_branch, account_number, bank_code)):
                    raise HTTPException(409, "Salve os ajustes antes de baixar o arquivo.")
                data, version = canonical_bytes(active_service.canonical, active_service.scope,
                                                f"converted.{file_format}", expected_version=expected_version)
                filename = _build_convert_download_filename(processing_id, active_service.get_upload_filename(processing_id), file_format)
                from urllib.parse import quote
                return Response(data, media_type={"ofx": "application/x-ofx", "csv": "text/csv; charset=utf-8",
                                "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}[file_format],
                                headers={"Cache-Control": "private, no-store", "X-Analysis-Version": str(version),
                                         "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"})
            if any(value is not None for value in (closing_balance, bank_branch, account_number, bank_code)):
                require_retained_document_write(access_control_service, identity, processing_id)
            report_path = active_service.get_convert_report_path(
                processing_id,
                file_format=file_format,
                closing_balance=closing_balance if file_format == "ofx" else None,
                bank_branch=bank_branch if file_format == "ofx" else None,
                account_number=account_number if file_format == "ofx" else None,
                bank_code=bank_code if file_format == "ofx" else None,
            )
            upload_filename = active_service.get_upload_filename(processing_id)
    except AnalysisEditConflictError:
        raise HTTPException(409, "O resultado ou seu acesso mudou. Atualize o documento antes de continuar.") from None
    except InvalidFileContentError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except AnalysisNotFoundError:
        raise HTTPException(status_code=404, detail="Analysis not found")
    except AnalysisAccessDeniedError:
        raise HTTPException(status_code=403, detail="Access denied for this analysis.")
    except InvalidUserTokenError:
        raise HTTPException(
            status_code=400,
            detail="Missing or invalid identity context. Start an anonymous session or authenticate.",
        )

    if file_format == "ofx":
        media_type = "application/x-ofx"
    elif file_format == "xlsx":
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        media_type = "text/csv; charset=utf-8"
    download_filename = _build_convert_download_filename(
        analysis_id=processing_id,
        upload_filename=upload_filename,
        file_format=file_format,
    )
    _record_download_safely(
        access_control_service,
        identity=identity,
        processing_id=processing_id,
        download_format=file_format,
    )
    return FileResponse(
        path=report_path,
        media_type=media_type,
        filename=download_filename,
    )


async def validate_edit_amounts(request: Request):
    # The framework decodes JSON numbers as floats before model validation.
    # Check the original tokens too, including values sent as numeric strings.
    if not (raw := await request.body()):
        return
    try:
        body = json.loads(raw, parse_float=str, parse_int=str)
    except (UnicodeError, json.JSONDecodeError):
        return  # Leave invalid request bodies to FastAPI's normal validation.
    try:
        if not isinstance(body, dict):
            return
        for key in ("opening_balance", "closing_balance"):
            if body.get(key) is not None:
                money_float(body[key])
        if isinstance(body.get("edits"), list):
            for edit in body["edits"]:
                for key in ("credit", "debit"):
                    if isinstance(edit, dict) and edit.get(key) is not None:
                        money_float(edit[key])
    except InvalidFileContentError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/convert-edits/{processing_id}", response_model=ConvertEditsResponse, response_model_exclude_unset=True,
             dependencies=[Depends(validate_edit_amounts)])
@router.get("/convert-edits/{processing_id}/operations/{operation_id}",
            response_model=ConvertEditsResponse, response_model_exclude_unset=True)
@router.get(
    "/api/pro/convert-edits/{processing_id}/operations/{operation_id}",
    response_model=ConvertEditsResponse,
    response_model_exclude_unset=True,
)
@router.post(
    "/api/pro/convert-edits/{processing_id}",
    response_model=ConvertEditsResponse,
    response_model_exclude_unset=True,
    dependencies=[Depends(require_pro_browser_request), Depends(validate_edit_amounts)],
)
def apply_convert_edits(
    processing_id: str,
    request: Request,
    payload: ConvertEditsRequest | None = None,
    service: ReportService = Depends(get_report_service),
    async_service: ReportService | None = Depends(get_async_conversion_report_service),
    runtime: ConversionRuntimeConfig = Depends(get_conversion_runtime_config),
    rollout_policy: AsyncConversionRolloutPolicy = Depends(get_async_conversion_rollout_policy),
    anonymous_fingerprint: str | None = Query(default=None),
    authorization: str | None = Header(default=None),
    user_token: str | None = Query(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    anonymous_cookie_token: str | None = Cookie(default=None, alias=ANONYMOUS_IDENTITY_COOKIE_NAME),
    access_control_service: AccessControlService = Depends(get_access_control_service),
    batch_service: ConversionBatchService | None = Depends(get_conversion_batch_service),
    operation_id: str | None = None,
) -> ConvertEditsResponse:
    try:
        confirming = request.method == "GET"
        if confirming:
            payload = ConvertEditsRequest(edits=[], operation_id=operation_id)
        elif payload is None:
            raise HTTPException(status_code=400, detail="Edit payload is required.")
        resolved_user_token = resolve_user_token_with_session(
            access_control_service=access_control_service,
            authorization=authorization,
            explicit_user_token=user_token,
            access_cookie_token=access_cookie_token,
        )
        resolved_anonymous_fingerprint = resolve_anonymous_fingerprint_with_cookie(
            access_control_service=access_control_service,
            anonymous_cookie_token=anonymous_cookie_token,
            legacy_fingerprint=anonymous_fingerprint,
        )
        identity = access_control_service.resolve_identity(
            anonymous_fingerprint=resolved_anonymous_fingerprint,
            user_token=resolved_user_token or None,
        )
        batch_updated_at = None
        if payload.batch_id or payload.job_id:
            snapshot = batch_service.repository.get_for_owner(
                payload.batch_id or "", identity_type=identity.identity_type, identity_id=identity.identity_id,
            ) if batch_service else None
            record = next((item for item in snapshot.jobs if item.job.job_id == payload.job_id), None) if snapshot else None
            if record is None or record.result is None or record.result.analysis_id != processing_id:
                raise HTTPException(status_code=404, detail="Conversion job not found.")
            batch_updated_at = ((record.result.payload or {}).get("analysis") or {}).get("updated_at")
        delivery.require_receipt(access_control_service, identity, processing_id)
        with legacy_analysis_guard(identity, processing_id):
            active_service = _select_convert_report_service(
                analysis_id=processing_id,
                legacy_service=service,
                async_service=async_service,
                runtime=runtime,
                rollout_policy=rollout_policy,
                identity=identity,
                access_control_service=access_control_service,
            )
            if confirming:
                result = active_service.get_convert_edit_operation(processing_id, operation_id)
                if result is None:
                    raise HTTPException(status_code=404, detail="Edit operation not found.")
                return _edit_response(result)
            require_retained_document_write(access_control_service, identity, processing_id)
            operation_options = {"operation_id": payload.operation_id} if payload.operation_id else {}
            if payload.document_type is not None:
                if (not request.url.path.startswith('/api/pro/') or identity.identity_type != 'user'
                        or not identity.batch_conversion_enabled or not payload.job_id or not payload.batch_id):
                    raise HTTPException(403, 'A alteração de tipo exige acesso ativo ao PRO e um documento do seu lote.')
                if not payload.operation_id or not payload.expected_updated_at:
                    raise HTTPException(400, 'Recarregue o documento antes de alterar seu tipo.')
                operation_options.update(document_type=payload.document_type, actor_id=identity.identity_id)
            if hasattr(active_service, "canonical"):
                operation_options.update(expected_version=payload.expected_version,
                                         editing_context=payload.editing_context,
                                         expected_movement_versions=payload.expected_movement_versions)
            elif payload.expected_version is not None or any(item.movement_id for item in payload.edits):
                raise AnalysisEditConflictError
            result = active_service.apply_convert_edits(
                analysis_id=processing_id,
                edits=[{
                    **item.model_dump(exclude_none=True),
                    **({"document_number": item.document_number} if "document_number" in item.model_fields_set else {}),
                } for item in payload.edits],
                expected_updated_at=payload.expected_updated_at,
                opening_balance=payload.opening_balance,
                closing_balance=payload.closing_balance,
                bank_branch=payload.bank_branch,
                account_number=payload.account_number,
                bank_code=payload.bank_code,
                **operation_options,
            )
            # Project only a new edit revision. Updating the job also clears
            # its review confirmation, even if the posted edits were empty.
            if (payload.job_id and batch_service and result.get("authority") != "postgres_v1"
                    and result.get("updated_at") != batch_updated_at):
                try:
                    projection = ConvertEditsResponse(**result).model_dump(exclude_unset=True)
                    # Keep the existing analysis fields in the job in step with the
                    # committed revision, without expanding the public edit response.
                    if "document_parts" in result:
                        projection["document_parts"] = result["document_parts"]
                        previous = record.result.payload["analysis"].get("pdf_processing_metrics") or {}
                        projection["pdf_processing_metrics"] = {
                            key: result["pdf_processing_metrics"].get(key, value) for key, value in previous.items()
                        }
                    batch_service.repository.update_analysis(payload.job_id, analysis=projection)
                except Exception:
                    # Artifacts are already committed. Never report a failed save after success,
                    # which would make a retry conflict with the newly persisted version.
                    logger.exception("conversion_batch_analysis_sync_failed job_id=%s", payload.job_id)
            logger.info("conversion_edit_saved processing_id=%s job_id=%s operation_id=%s version=%s",
                        processing_id, payload.job_id, payload.operation_id, result.get("updated_at"))
            return _edit_response(result)
    except AnalysisNotFoundError:
        raise HTTPException(status_code=404, detail="Analysis not found")
    except AnalysisAccessDeniedError:
        raise HTTPException(status_code=403, detail="Access denied for this analysis.")
    except AnalysisEditConflictError:
        raise HTTPException(status_code=409, detail="Analysis changed since last load. Refresh and try again.")
    except (ValueError, InvalidFileContentError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except InvalidUserTokenError:
        raise HTTPException(
            status_code=400,
            detail="Missing or invalid identity context. Start an anonymous session or authenticate.",
        )


def _select_convert_report_service(
    *,
    analysis_id: str,
    legacy_service: ReportService,
    async_service: ReportService | None,
    runtime: ConversionRuntimeConfig,
    rollout_policy: AsyncConversionRolloutPolicy,
    identity,
    access_control_service: AccessControlService,
) -> ReportService:
    use_async = runtime.architecture_mode == ConversionArchitectureMode.ASYNC_AWS or rollout_policy.allows(
        identity=identity,
        access_control_service=access_control_service,
    )
    candidates: list[ReportService] = []
    if use_async and async_service is not None:
        candidates.append(async_service)
    if all(candidate is not legacy_service for candidate in candidates):
        candidates.append(legacy_service)

    for candidate in candidates:
        try:
            candidate.assert_convert_owner(
                analysis_id=analysis_id,
                identity_type=identity.identity_type,
                identity_id=identity.identity_id,
            )
            return candidate
        except AnalysisEditConflictError:
            canonical = resolve_canonical(identity, analysis_id, access=access_control_service)
            if canonical is not None:
                return canonical
            raise
        except AnalysisNotFoundError:
            continue
    raise AnalysisNotFoundError


def _edit_response(result):
    legacy = ConvertEditsResponse(**result)
    if result.get("authority") == "postgres_v1":
        return JSONResponse({**legacy.model_dump(mode="json", exclude_unset=True), **{key: result[key] for key in
                            ("authority", "version", "movement_ids", "movement_versions")}})
    return legacy


def _build_convert_download_filename(analysis_id: str, upload_filename: str | None, file_format: str) -> str:
    if upload_filename:
        safe_name = Path(upload_filename).name.strip()
        stem = Path(safe_name).stem.strip()
        if stem:
            return f"{stem}.{file_format}"
    return f"ofxsimples_convert_{analysis_id}.{file_format}"
