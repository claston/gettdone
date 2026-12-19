"""Small adapters used by existing HTTP routes; no parallel financial writer."""
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone

from fastapi import HTTPException

from app.application.errors import AnalysisAccessDeniedError, AnalysisEditConflictError, AnalysisNotFoundError
from app.application.ofx_text import ExportTextError
from app.dependencies import get_canonical_pro_service


@contextmanager
def legacy_analysis_guard(identity, analysis_id):
    """Always deployed before enabling receipt recovery; Free has no SQL dependency."""
    service = (get_canonical_pro_service() if identity.identity_type == "user"
               and identity.batch_conversion_enabled else None)
    if service is None:
        yield
    else:
        with service.repository.legacy_guard(analysis_id):
            yield


def canonical_display_record(record, owner):
    """A repeated document cannot outlive its original authority or break its new batch."""
    if not record.result:
        return record
    repeated = bool((record.result.payload or {}).get("canonical_source_job_id"))
    try:
        if repeated and record.expires_at <= datetime.now(timezone.utc):
            raise HTTPException(404, "Analysis not found")
        payload = canonical_record_payload(record, owner)
        return replace(record, result=replace(record.result, payload=payload))
    except HTTPException as exc:
        if repeated and exc.status_code == 404:
            return replace(record, status=type(record.status)("expired"), result=None)
        raise


def canonical_record_payload(record, owner):
    payload = record.result.payload if record.result else None
    if not payload or payload.get("authority") != "postgres_v1":
        return payload
    service = get_canonical_pro_service()
    if service is None:
        raise HTTPException(503, "A revisão está temporariamente indisponível.")
    try:
        scope = service.resolve(owner, record.result.analysis_id)
        if scope is None:
            raise AnalysisNotFoundError
        analysis = {k: v for k, v in service.read(scope).items() if k != "ofx_evidence"}
        return {**payload, "analysis": analysis, "reviewed_at": analysis.get("reviewed_at")}
    except AnalysisNotFoundError:
        raise HTTPException(404, "Analysis not found") from None
    except AnalysisAccessDeniedError:
        raise HTTPException(403, "O acesso ativo ao PRO é necessário.") from None
    except AnalysisEditConflictError:
        raise HTTPException(409, "A leitura desta análise está suspensa.") from None


def export_canonical_record(record, owner, file_format, checks, expected_versions=None):
    if not record.result or (record.result.payload or {}).get("authority") != "postgres_v1":
        return None
    service = get_canonical_pro_service()
    if service is None:
        raise HTTPException(503, "A exportação está temporariamente indisponível.")
    try:
        scope = service.resolve(owner, record.result.analysis_id)
    except AnalysisNotFoundError:
        raise HTTPException(404, "Analysis not found") from None
    except AnalysisAccessDeniedError:
        raise HTTPException(403, "O acesso ativo ao PRO é necessário.") from None
    if scope is None:
        raise HTTPException(404, "Analysis not found")
    expected = (expected_versions or {}).get(scope.analysis_id, (record.result.payload["analysis"])["version"])
    data, version = canonical_bytes(service, scope, f"converted.{file_format}", expected_version=expected)
    checks.append((service, scope, version))
    return data


def validate_export_checks(checks):
    for service, scope, version in checks:
        try:
            if service.read(scope)["version"] != version:
                raise AnalysisEditConflictError
        except (AnalysisEditConflictError, AnalysisNotFoundError):
            raise HTTPException(409, "O lote mudou durante a exportação. Recarregue e tente novamente.") from None
        except AnalysisAccessDeniedError:
            raise HTTPException(403, "O acesso ativo ao PRO é necessário.") from None


def resolve_canonical(identity, analysis_id, *, access=None):
    # Anonymous and Free reads do not depend on the canonical schema or service.
    if identity.identity_type != "user":
        return None
    if not identity.batch_conversion_enabled:
        from app.application.document_retention import read_retention
        deadline = read_retention(access, identity.identity_id) if access is not None else None
        if deadline is None or deadline <= datetime.now(timezone.utc):
            return None
    service = get_canonical_pro_service()
    if service is None:
        return None
    try:
        scope = service.resolve(identity.identity_id, analysis_id)
        return CanonicalReportAdapter(service, scope) if scope else None
    except AnalysisNotFoundError:
        raise HTTPException(404, "Analysis not found") from None
    except AnalysisAccessDeniedError:
        raise HTTPException(403, "O acesso ativo ao PRO é necessário.") from None


class CanonicalReportAdapter:
    def __init__(self, service, scope):
        self.canonical, self.scope = service, scope

    def get_convert_edit_operation(self, analysis_id, operation_id):
        self.canonical.read(self.scope)
        return self.canonical.repository.confirm(self.scope, operation_id)

    def apply_convert_edits(self, analysis_id, edits, **options):
        # Old endpoints may use stable aliases and updated_at. Their translation
        # happens under the SQL lock. New clients always submit UUID + version.
        return self.canonical.edit(self.scope, edits, **options)

    def get_upload_filename(self, analysis_id):
        return self.canonical.read(self.scope).get("upload_filename")


def canonical_bytes(service, scope, name, *, expected_version=None):
    try:
        return service.download(scope, name, expected_version=expected_version)
    except ExportTextError as exc:
        raise HTTPException(400, str(exc)) from exc
    except AnalysisNotFoundError:
        raise HTTPException(404, "Analysis not found") from None
    except AnalysisAccessDeniedError:
        raise HTTPException(403, "O acesso ativo ao PRO é necessário.") from None
    except AnalysisEditConflictError:
        raise HTTPException(409, "A revisão mudou ou está suspensa. Recarregue antes de exportar.") from None
    except ValueError:
        raise HTTPException(400, "Não foi possível gerar o formato solicitado.") from None
    except Exception:
        raise HTTPException(503, "A revisão está salva. Tente gerar o arquivo novamente.") from None
