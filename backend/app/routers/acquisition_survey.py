from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Query, Response

from app.application import AnalysisAccessDeniedError, AnalysisNotFoundError, InvalidUserTokenError
from app.application.acquisition_survey import SurveyUpdate, read_survey, save_survey, survey_summary
from app.dependencies import (
    get_access_control_service,
    get_async_conversion_report_service,
    get_async_conversion_rollout_policy,
    get_conversion_runtime_config,
    get_report_service,
)
from app.routers.access_control_common import require_admin_user
from app.routers.auth_session import (
    ANONYMOUS_IDENTITY_COOKIE_NAME,
    SESSION_ACCESS_COOKIE_NAME,
    resolve_anonymous_fingerprint_with_cookie,
    resolve_user_token_with_session,
)
from app.routers.report import _select_convert_report_service

router = APIRouter()


def survey_identity(
    processing_id: str,
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    anonymous_cookie_token: str | None = Cookie(default=None, alias=ANONYMOUS_IDENTITY_COOKIE_NAME),
    access=Depends(get_access_control_service),
    reports=Depends(get_report_service),
    async_reports=Depends(get_async_conversion_report_service),
    runtime=Depends(get_conversion_runtime_config),
    rollout=Depends(get_async_conversion_rollout_policy),
):
    try:
        token = resolve_user_token_with_session(access_control_service=access, authorization=authorization,
                                               explicit_user_token=None, access_cookie_token=access_cookie_token)
        fingerprint = resolve_anonymous_fingerprint_with_cookie(access_control_service=access,
                                                               anonymous_cookie_token=anonymous_cookie_token, legacy_fingerprint=None)
        identity = access.resolve_identity(anonymous_fingerprint=fingerprint, user_token=token or None)
        _select_convert_report_service(analysis_id=processing_id, legacy_service=reports, async_service=async_reports,
                                       runtime=runtime, rollout_policy=rollout, identity=identity, access_control_service=access)
    except InvalidUserTokenError:
        raise HTTPException(401, "Não foi possível identificar sua sessão. Você pode continuar sem responder à pesquisa.") from None
    except AnalysisNotFoundError:
        raise HTTPException(404, "Não foi possível encontrar esta conversão para responder à pesquisa.") from None
    except AnalysisAccessDeniedError:
        raise HTTPException(403, "Esta pesquisa não está disponível nesta sessão.") from None
    return identity


def eligible(identity):
    return identity.quota_mode == "conversion" and identity.plan_code in (None, "free")


@router.get("/acquisition-survey/{processing_id}")
def get_survey(response: Response, identity=Depends(survey_identity), access=Depends(get_access_control_service)):
    response.headers["Cache-Control"] = "private, no-store"
    if not eligible(identity):
        return {"eligible": False}
    return {"eligible": True, **read_survey(access, identity=identity)}


@router.put("/acquisition-survey/{processing_id}")
def put_survey(update: SurveyUpdate, response: Response, identity=Depends(survey_identity), access=Depends(get_access_control_service)):
    response.headers["Cache-Control"] = "private, no-store"
    if not eligible(identity):
        raise HTTPException(403, "Esta pesquisa não está disponível para o seu plano.")
    return {"eligible": True, **save_survey(access, identity=identity, update=update)}


@router.get("/admin/acquisition-survey")
def get_summary(
    response: Response,
    days: int = Query(default=30, ge=1, le=90),
    identity_type: str = Query(default="all", pattern="^(all|registered|anonymous)$"),
    x_admin_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    access_cookie_token: str | None = Cookie(default=None, alias=SESSION_ACCESS_COOKIE_NAME),
    access=Depends(get_access_control_service),
):
    require_admin_user(x_admin_token=x_admin_token, authorization=authorization,
                       access_cookie_token=access_cookie_token, access_control_service=access)
    response.headers["Cache-Control"] = "private, no-store"
    return survey_summary(access, days=days, identity_type=identity_type)
