import logging

from fastapi import HTTPException

from app.application import (
    AccessControlService,
    AnalysisAccessDeniedError,
    AnalysisNotFoundError,
    CrossPageTransactionSplitError,
    FileTooLargeError,
    InvalidFileContentError,
    InvalidUserTokenError,
    MaxPagesPerFileExceededError,
    QuotaExceededError,
    UnsupportedDocumentContentError,
    UnsupportedFileTypeError,
)
from app.application.conversion.document_preflight_service import (
    OCR_CONTEXT_SCANNED_PDF,
    OCR_CONTEXT_UNIDENTIFIED_MODEL_FALLBACK,
)
from app.application.prepaid import CODE as PREPAID_INDIVIDUAL
from app.application.prepaid_delivery import Unavailable

logger = logging.getLogger(__name__)
CORRUPTED_PDF_USER_MESSAGE = "Parece que seu arquivo PDF está corrompido."
PASSWORD_PROTECTED_PDF_USER_MESSAGE = "O arquivo parece estar protegido por senha."


def _build_pages_limit_user_message(exc: MaxPagesPerFileExceededError) -> str:
    context = str(getattr(exc, "ocr_context", "") or "")
    if context == OCR_CONTEXT_SCANNED_PDF:
        return (
            "Identificamos que este arquivo parece ser um documento escaneado. "
            "Ele é um pouco grande para esse tipo de processamento. "
            "Você pode dividir o PDF em arquivos menores e tentar a conversão novamente, "
            "ou enviar o arquivo para analisarmos."
        )
    if context == OCR_CONTEXT_UNIDENTIFIED_MODEL_FALLBACK:
        return (
            "Não identificamos automaticamente o modelo deste extrato. "
            "Tentamos ler o arquivo como um documento escaneado, mas ele é um pouco grande "
            "para esse tipo de processamento. Você pode enviar o arquivo para analisarmos "
            "o modelo ou dividir o PDF em arquivos menores e tentar a conversão novamente."
        )
    return "Este PDF é um pouco grande para o processamento. Divida o arquivo em partes menores e tente novamente."


def _build_pages_limit_detail(exc: MaxPagesPerFileExceededError) -> dict[str, str | int]:
    detail: dict[str, str | int] = {
        "code": "pages_limit_exceeded",
        "message": _build_pages_limit_user_message(exc),
        "pages_count": exc.pages_count,
        "max_pages_per_file": exc.max_pages_per_file,
    }
    context = str(getattr(exc, "ocr_context", "") or "")
    if context:
        detail["ocr_context"] = context
    return detail


def _build_quota_exceeded_detail(
    *,
    identity,
    access_control_service: AccessControlService | None = None,
) -> dict[str, str | int | None]:
    identity_type = str(getattr(identity, "identity_type", "anonymous") or "anonymous").strip().lower()
    quota_mode = str(getattr(identity, "quota_mode", "conversion") or "conversion").strip().lower()
    is_pages_mode = quota_mode == "pages"
    if getattr(identity, "plan_code", None) == PREPAID_INDIVIDUAL:
        try:
            remaining = access_control_service.get_remaining_quota(identity) if access_control_service else None
        except QuotaExceededError:
            remaining = None
        return {
            "code": "prepaid_pages_unavailable", "identity_type": identity_type, "quota_mode": quota_mode,
            "quota_limit": identity.quota_limit, "quota_remaining": remaining, "reset_at": None,
            "message": "Não foi possível usar a franquia individual para este PDF. "
                       "Confira a validade e o saldo com o atendimento.",
            "upgrade_url": None, "support_url": "./contato.html?reason=quota", "plan_name": identity.plan_name,
        }
    if identity_type == "anonymous":
        upgrade_url = "./signup.html?next=%2Fofx-convert.html&reason=quota"
    elif is_pages_mode:
        upgrade_url = None
    else:
        upgrade_url = "./planos.html?reason=quota"
    detail = {
        "code": "monthly_pages_quota_exceeded" if is_pages_mode else "weekly_quota_exceeded",
        "message": "Voce atingiu o limite mensal de páginas."
        if is_pages_mode
        else "Voce atingiu o limite semanal de conversões.",
        "identity_type": identity_type,
        "quota_mode": quota_mode,
        "quota_limit": int(getattr(identity, "quota_limit", 0) or 0),
        "quota_remaining": 0,
        "reset_at": access_control_service.get_quota_reset_at(identity)
        if access_control_service is not None
        and hasattr(access_control_service, "get_quota_reset_at")
        and identity is not None
        else None,
        "upgrade_url": upgrade_url,
        "support_url": "./contato.html?reason=quota",
        "plan_name": getattr(identity, "plan_name", None),
    }
    if getattr(identity, "plan_code", None) == "equipe":
        detail.update(code="team_pages_unavailable", quota_remaining=None,
                      message="Não foi possível usar a franquia da equipe para este arquivo. "
                              "Confira seu acesso e o saldo disponível na Área do Cliente.")
    if quota_mode == 'document_conversion':
        detail.update(code='monthly_document_quota_exceeded', upgrade_url=None,
                      message='O limite de conversões do plano foi atingido. OFX, CSV e Excel continuam sem consumo no Escritório.')
    return detail


def _is_likely_corrupted_pdf_detail(detail: str) -> bool:
    normalized = str(detail or "").strip().lower()
    if not normalized:
        return False
    corrupted_markers = (
        "wrong pointing object",
        "broken xref",
        "startxref",
        "eof marker",
        "malformed pdf",
        "invalid pdf",
        "unable to extract native pdf text",
        "corrupt",
        "corrompid",
    )
    return any(marker in normalized for marker in corrupted_markers)


def _raise_http_convert_error(exc: Exception, *, identity, access_control_service: AccessControlService) -> None:
    if identity is None:
        identity = getattr(exc, "_convert_identity", None)
    if isinstance(exc, FileTooLargeError):
        max_bytes = int(
            getattr(
                exc,
                "_max_upload_size_bytes",
                int(identity.max_upload_size_bytes) if identity is not None else 5 * 1024 * 1024,
            )
        )
        max_mb = max(1, int(max_bytes // (1024 * 1024)))
        raise HTTPException(status_code=413, detail=f"File exceeds maximum size of {max_mb} MB.")
    if isinstance(exc, MaxPagesPerFileExceededError):
        raise HTTPException(
            status_code=400,
            detail=_build_pages_limit_detail(exc),
        )
    if isinstance(exc, InvalidUserTokenError):
        raise HTTPException(
            status_code=400,
            detail="Missing or invalid identity context. Start an anonymous session or authenticate.",
        )
    if isinstance(exc, Unavailable):
        raise HTTPException(409, detail={"code": "individual_unavailable", "message": exc.message})
    if isinstance(exc, QuotaExceededError):
        raise HTTPException(
            status_code=429,
            detail=_build_quota_exceeded_detail(identity=identity, access_control_service=access_control_service),
        )
    if isinstance(exc, UnsupportedFileTypeError):
        raise HTTPException(status_code=400, detail="Unsupported file type. Use CSV, XLSX, OFX, or PDF.")
    if isinstance(exc, UnsupportedDocumentContentError):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "unsupported_document_type",
                "document_type": exc.document_type,
                "message": str(exc),
            },
        )
    if isinstance(exc, CrossPageTransactionSplitError):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "cross_page_transaction_split",
                "message": str(exc),
            },
        )
    if isinstance(exc, InvalidFileContentError):
        detail = str(exc)
        if "password" in detail.lower() or "senha" in detail.lower():
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "password_protected_pdf",
                    "message": PASSWORD_PROTECTED_PDF_USER_MESSAGE,
                },
            )
        if _is_likely_corrupted_pdf_detail(detail):
            logger.warning("conversion_invalid_pdf_content_likely_corrupted detail=%s", detail)
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "invalid_pdf_content",
                    "message": CORRUPTED_PDF_USER_MESSAGE,
                },
            )
        raise HTTPException(status_code=400, detail=detail)
    if isinstance(exc, AnalysisNotFoundError):
        raise HTTPException(status_code=404, detail="Analysis not found")
    if isinstance(exc, AnalysisAccessDeniedError):
        raise HTTPException(status_code=403, detail="Access denied for this analysis.")
    raise exc
