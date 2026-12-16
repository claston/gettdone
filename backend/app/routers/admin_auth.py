import csv
import io
from datetime import date

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse

from app.application import (
    AccessControlService,
    EmailVerificationRequiredError,
    InvalidCredentialsError,
    InvalidUserTokenError,
)
from app.application.admin_dashboard_service import AdminDashboardService
from app.application.admin_overview import AdminOverviewService
from app.dependencies import get_access_control_service
from app.routers.access_control_common import (
    SESSION_ACCESS_COOKIE_NAME,
    clear_session_cookies,
    require_admin_user,
    set_session_cookies,
)
from app.routers.password_login_security import enforce_login_limit
from app.schemas import (
    AdminActiveUserListResponse,
    AdminDashboardResponse,
    AdminLoginRequest,
    AdminLoginResponse,
    AdminMarketingContactItem,
    AdminMarketingContactListResponse,
    AdminMeResponse,
    AdminOverviewResponse,
    AdminSetUserRoleRequest,
    AdminSetUserStatusRequest,
    AdminUserItem,
    AdminUserListResponse,
    AdminUserLoginEventItem,
    AdminUserLoginHistoryResponse,
    AdminUserRoleEventItem,
    AdminUserRoleHistoryResponse,
)

router = APIRouter()

ATTENTION_EXPORT_COLUMNS = (
    ("data_hora", "created_at"),
    ("identificador", "processing_id"),
    ("tipo_pessoa", "identity_type"),
    ("banco_modelo", "model"),
    ("tipo_conversao", "conversion_type"),
    ("status", "status"),
    ("paginas", "pages_count"),
    ("usa_ocr", "ocr_used"),
    ("representacao_pdf", "pdf_representation"),
    ("metodo_criacao_pdf", "pdf_creation_method"),
    ("confianca_representacao_pdf", "pdf_representation_confidence"),
    ("transacoes", "transactions_count"),
    ("layout_reconhecido", "layout_name"),
    ("confianca_layout", "layout_confidence"),
    ("parser", "selected_parser"),
    ("codigo_erro", "error_code"),
    ("etapa_erro", "error_stage"),
    ("status_qualidade", "quality_status"),
    ("motivos_qualidade", "quality_reason_codes"),
    ("motivo_atencao", "issue_reason"),
    ("status_coleta_canonica", "canonical_capture_status"),
    ("motivo_coleta_canonica", "canonical_capture_reason"),
    ("tipo_documento", "document_type"),
    ("confianca_tipo_documento", "document_type_confidence"),
    ("decisao_processamento", "document_processing_decision"),
    ("versao_regra_qualidade", "quality_rule_version"),
    ("origem_avaliacao_qualidade", "quality_assessment_source"),
    ("confianca_parser", "parser_confidence_band"),
    ("cobertura_parser", "parser_coverage_rate"),
    ("tipos_alerta", "warning_types"),
    ("sha256_arquivo", "file_sha256"),
    ("inicio_periodo_documento", "statement_period_start"),
    ("fim_periodo_documento", "statement_period_end"),
    ("origem_periodo_documento", "statement_period_basis"),
    ("codigo_bancario", "bank_code"),
    ("origem_codigo_bancario", "bank_code_source"),
    ("parser_concluido", "parser_completed"),
    ("ocr_tentado", "ocr_attempted"),
    ("motor_ocr", "ocr_engine"),
    ("subcodigo_erro", "error_subcode"),
    ("recomendacao_revisao", "review_recommendation"),
    ("sinais_ausentes", "missing_signals"),
)


@router.post("/admin/auth/login", response_model=AdminLoginResponse)
def admin_login(
    payload: AdminLoginRequest,
    request: Request,
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> JSONResponse:
    enforce_login_limit(access_control_service, request, payload.email)
    try:
        user = access_control_service.authenticate_user(email=payload.email, password=payload.password)
    except EmailVerificationRequiredError:
        raise HTTPException(status_code=403, detail="Confirme seu e-mail antes de acessar o painel.")
    except InvalidCredentialsError:
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    if not access_control_service.is_user_admin(user_id=user.user_id):
        raise HTTPException(status_code=403, detail="Admin access required.")

    session_bundle = access_control_service.create_user_session(
        user_id=user.user_id,
        ip_address=None,
        user_agent=None,
    )
    payload_model = AdminLoginResponse(
        user_id=user.user_id,
        name=user.name,
        email=user.email,
        access_expires_at=session_bundle.access_expires_at,
        refresh_expires_at=session_bundle.refresh_expires_at,
    )
    response = JSONResponse(content=payload_model.model_dump())
    response.headers["Cache-Control"] = "no-store"
    set_session_cookies(
        response,
        access_token=session_bundle.access_token,
        refresh_token=session_bundle.refresh_token,
    )
    return response


@router.get("/admin/me", response_model=AdminMeResponse)
def admin_me(
    x_admin_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> AdminMeResponse:
    user = require_admin_user(
        x_admin_token=x_admin_token,
        authorization=authorization,
        access_cookie_token=access_cookie_token,
        access_control_service=access_control_service,
    )

    return AdminMeResponse(
        user_id=user.user_id,
        name=user.name,
        email=user.email,
    )


@router.get("/admin/dashboard/overview", response_model=AdminOverviewResponse)
def get_admin_overview(
    response: Response,
    course_id: str = Query(default="dcne", pattern="^(dcne|powerbi|reforma)$"),
    days: int = Query(default=30, ge=1, le=90),
    identity_type: str = Query(default="all", pattern="^(all|registered|anonymous)$"),
    x_admin_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> AdminOverviewResponse:
    require_admin_user(x_admin_token=x_admin_token, authorization=authorization,
                       access_cookie_token=access_cookie_token, access_control_service=access_control_service)
    payload = AdminOverviewService(access_control_service).get_overview(days=days, identity_type=identity_type, course_id=course_id)
    response.headers["Cache-Control"] = "private, no-store"
    return AdminOverviewResponse(**payload)


@router.get("/admin/dashboard", response_model=AdminDashboardResponse)
def get_admin_dashboard(
    response: Response,
    course_id: str = Query(default="dcne", pattern="^(dcne|powerbi|reforma)$"),
    days: int = Query(default=30, ge=1, le=90),
    identity_type: str = Query(default="all", pattern="^(all|registered|anonymous)$"),
    x_admin_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> AdminDashboardResponse:
    require_admin_user(
        x_admin_token=x_admin_token,
        authorization=authorization,
        access_cookie_token=access_cookie_token,
        access_control_service=access_control_service,
    )
    payload = AdminDashboardService(access_control_service).get_dashboard(
        course_id=course_id,
        days=days,
        identity_type=identity_type,
    )
    response.headers["Cache-Control"] = "no-store"
    return AdminDashboardResponse(**payload)


@router.get("/admin/dashboard/attention.csv")
def download_admin_dashboard_attention(
    local_date: date | None = Query(default=None, alias="date", lt=date.max, description="Dia em America/Sao_Paulo (AAAA-MM-DD)"),
    identity_type: str = Query(default="all", pattern="^(all|registered|anonymous)$"),
    x_admin_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> Response:
    require_admin_user(
        x_admin_token=x_admin_token,
        authorization=authorization,
        access_cookie_token=access_cookie_token,
        access_control_service=access_control_service,
    )
    rows = AdminDashboardService(access_control_service).get_attention_export_rows(
        days=7,
        local_date=local_date,
        identity_type=identity_type,
    )
    period = local_date.isoformat() if local_date else "ultimos-7-dias"
    output = io.StringIO(newline="")
    writer = csv.writer(output, delimiter=";", lineterminator="\n")
    writer.writerow(column_name for column_name, _key in ATTENTION_EXPORT_COLUMNS)
    for row in rows:
        writer.writerow(
            _attention_csv_value(key, row.get(key))
            for _column_name, key in ATTENTION_EXPORT_COLUMNS
        )

    return Response(
        content=output.getvalue().encode("utf-8-sig"),
        media_type="text/csv",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": f'attachment; filename="conversoes-atencao-{period}.csv"',
        },
    )


@router.get("/admin/active-users", response_model=AdminActiveUserListResponse)
def list_active_users_for_admin(
    response: Response,
    course_id: str = Query(default="dcne", pattern="^(dcne|powerbi|reforma)$"),
    days: int = Query(default=30, ge=1, le=90),
    identity_type: str = Query(default="all", pattern="^(all|registered|anonymous)$"),
    prospect_only: bool = Query(default=False),
    course_interest: str = Query(default="all", pattern="^(all|visited|outbound)$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    x_admin_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> AdminActiveUserListResponse:
    require_admin_user(
        x_admin_token=x_admin_token,
        authorization=authorization,
        access_cookie_token=access_cookie_token,
        access_control_service=access_control_service,
    )
    payload = AdminDashboardService(access_control_service).get_active_users(
        course_id=course_id,
        days=days,
        identity_type=identity_type,
        prospect_only=prospect_only,
        course_interest=course_interest,
        limit=limit,
        offset=offset,
    )
    response.headers["Cache-Control"] = "no-store"
    return AdminActiveUserListResponse(**payload)


def _attention_csv_value(key: str, value: object) -> str:
    if key == "identity_type":
        text = "cadastrada" if value == "registered" else "anônima"
    elif key in {"ocr_used", "ocr_attempted", "parser_completed"} and value is not None:
        text = "sim" if value else "não"
    elif key in {"quality_reason_codes", "warning_types", "missing_signals"}:
        text = " | ".join(str(item) for item in value) if isinstance(value, list) else ""
    elif key == "layout_confidence" and value is not None:
        text = f"{float(value) * 100:.1f}%"
    else:
        text = str(value) if value is not None else ""
    return f"'{text}" if text.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else text


@router.post("/admin/auth/logout")
def admin_logout(
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    service: AccessControlService = Depends(get_access_control_service),
) -> JSONResponse:
    if access_cookie_token:
        service.session.revoke_user_session_by_access_token(access_cookie_token)
    response = JSONResponse(content={"status": "ok"})
    response.headers["Cache-Control"] = "no-store"
    clear_session_cookies(response)
    return response


@router.get("/admin/users", response_model=AdminUserListResponse)
def list_users_for_admin(
    query: str = Query(default=""),
    only_admin: bool | None = Query(default=None),
    only_active: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    x_admin_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> AdminUserListResponse:
    require_admin_user(
        x_admin_token=x_admin_token,
        authorization=authorization,
        access_cookie_token=access_cookie_token,
        access_control_service=access_control_service,
    )
    items, total = access_control_service.list_users_for_admin(
        query=query,
        only_admin=only_admin,
        only_active=only_active,
        limit=limit,
        offset=offset,
    )
    return AdminUserListResponse(
        items=[AdminUserItem(**item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/admin/marketing-contacts", response_model=AdminMarketingContactListResponse)
def list_marketing_contacts_for_admin(
    response: Response,
    query: str = Query(default=""),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    x_admin_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> AdminMarketingContactListResponse:
    require_admin_user(
        x_admin_token=x_admin_token,
        authorization=authorization,
        access_cookie_token=access_cookie_token,
        access_control_service=access_control_service,
    )
    items, total = access_control_service.list_marketing_contacts_for_admin(
        query=query,
        limit=limit,
        offset=offset,
    )
    response.headers["Cache-Control"] = "no-store"
    return AdminMarketingContactListResponse(
        items=[AdminMarketingContactItem(**item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/admin/users/role", response_model=AdminUserItem)
def set_user_role_for_admin(
    payload: AdminSetUserRoleRequest,
    x_admin_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> AdminUserItem:
    actor_user = require_admin_user(
        x_admin_token=x_admin_token,
        authorization=authorization,
        access_cookie_token=access_cookie_token,
        access_control_service=access_control_service,
    )
    target_user_id = payload.user_id.strip()
    if not target_user_id:
        raise HTTPException(status_code=400, detail="user_id is required.")
    if actor_user.user_id == target_user_id and not payload.is_admin:
        raise HTTPException(status_code=400, detail="You cannot remove your own admin access.")
    try:
        updated = access_control_service.set_user_admin_role_with_actor(
            user_id=target_user_id,
            is_admin=payload.is_admin,
            actor_user_id=actor_user.user_id,
        )
    except InvalidUserTokenError:
        raise HTTPException(status_code=404, detail="User not found.")
    return AdminUserItem(**updated)


@router.post("/admin/users/status", response_model=AdminUserItem)
def set_user_status_for_admin(
    payload: AdminSetUserStatusRequest,
    x_admin_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> AdminUserItem:
    actor_user = require_admin_user(
        x_admin_token=x_admin_token,
        authorization=authorization,
        access_cookie_token=access_cookie_token,
        access_control_service=access_control_service,
    )
    target_user_id = payload.user_id.strip()
    if not target_user_id:
        raise HTTPException(status_code=400, detail="user_id is required.")
    if actor_user.user_id == target_user_id and not payload.is_active:
        raise HTTPException(status_code=400, detail="You cannot deactivate your own user.")
    try:
        updated = access_control_service.set_user_active_status_with_actor(
            user_id=target_user_id,
            is_active=payload.is_active,
            actor_user_id=actor_user.user_id,
        )
    except InvalidUserTokenError:
        raise HTTPException(status_code=404, detail="User not found.")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return AdminUserItem(**updated)


@router.get("/admin/users/{user_id}/history", response_model=AdminUserRoleHistoryResponse)
def list_user_role_history_for_admin(
    user_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    x_admin_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> AdminUserRoleHistoryResponse:
    require_admin_user(
        x_admin_token=x_admin_token,
        authorization=authorization,
        access_cookie_token=access_cookie_token,
        access_control_service=access_control_service,
    )
    clean_user_id = user_id.strip()
    if not clean_user_id:
        raise HTTPException(status_code=400, detail="user_id is required.")
    items = access_control_service.list_user_role_events_for_admin(
        user_id=clean_user_id,
        limit=limit,
    )
    return AdminUserRoleHistoryResponse(
        user_id=clean_user_id,
        items=[AdminUserRoleEventItem(**item) for item in items],
    )


@router.get("/admin/users/{user_id}/login-history", response_model=AdminUserLoginHistoryResponse)
def list_user_login_history_for_admin(
    user_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    x_admin_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    access_control_service: AccessControlService = Depends(get_access_control_service),
) -> AdminUserLoginHistoryResponse:
    require_admin_user(
        x_admin_token=x_admin_token,
        authorization=authorization,
        access_cookie_token=access_cookie_token,
        access_control_service=access_control_service,
    )
    clean_user_id = user_id.strip()
    if not clean_user_id:
        raise HTTPException(status_code=400, detail="user_id is required.")
    items = access_control_service.list_user_login_events_for_admin(
        user_id=clean_user_id,
        limit=limit,
    )
    return AdminUserLoginHistoryResponse(
        user_id=clean_user_id,
        items=[AdminUserLoginEventItem(**item) for item in items],
    )
