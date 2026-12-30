from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import sha256
from typing import Protocol

from app.application import prepaid_delivery as delivery
from app.application.conversion.contracts.documents import ConversionDocumentStore
from app.application.conversion.contracts.jobs import ConversionJobRepository
from app.application.conversion.conversion_job import ConversionJob
from app.application.conversion.conversion_job_cleanup_service import ConversionJobCleanupService
from app.application.conversion.uploaded_document import UploadedDocument
from app.application.errors import InvalidSessionTokenError, InvalidUserTokenError, QuotaExceededError
from app.application.prepaid import html_identity


class ConversionIdentityResolver(Protocol):
    def get_user_by_session_access_token(self, token: str): ...

    def resolve_identity(self, anonymous_fingerprint: str | None, user_token: str | None): ...


@dataclass(frozen=True, slots=True)
class ConversionJobFactory:
    access_control_service: ConversionIdentityResolver
    document_store: ConversionDocumentStore
    job_repository: ConversionJobRepository
    cleanup_service: ConversionJobCleanupService | None = None

    def admit(self, stage, key, *, expected_period=None, **credentials):
        access = self.access_control_service
        if getattr(access, "_use_postgres", False) is not True:
            if expected_period not in (None, "standard"):
                raise delivery.Unavailable
            return stage
        identity = html_identity(access, resolve_conversion_identity(access_control_service=access, **credentials))
        if expected_period is not None and expected_period != (identity.prepaid_subscription_id or "standard"):
            raise delivery.Unavailable
        try:
            ticket = delivery.prepare(access, identity, key, stage.sha256_hex)
        except QuotaExceededError as exc:
            exc._convert_identity = identity
            raise
        return replace(stage, prepaid_ticket=ticket, meter_checked=True)

    def create(
        self,
        *,
        document: UploadedDocument,
        anonymous_fingerprint: str | None,
        user_token: str | None,
        authorization: str | None,
        access_cookie_token: str | None,
        scanned_likely: bool | None = None,
        estimated_pages_count: int | None = None,
        idempotency_key: str | None = None,
    ) -> ConversionJob:
        stage = document.staging
        ticket = stage.prepaid_ticket if stage else None
        access = self.access_control_service
        identity = None
        document_reference = None
        try:
            identity = resolve_conversion_identity(
                access_control_service=access, anonymous_fingerprint=anonymous_fingerprint,
                user_token=user_token, authorization=authorization, access_cookie_token=access_cookie_token,
            )
            if document.file_type == "pdf":
                identity = html_identity(access, identity)
                digest = sha256(document.raw_bytes).hexdigest()
                if not stage or not stage.meter_checked:
                    ticket = delivery.prepare(access, identity, idempotency_key, digest)
                if ticket:
                    if (ticket.user_id != identity.identity_id or ticket.subscription_id != identity.prepaid_subscription_id
                            or stage and stage.sha256_hex != digest):
                        raise QuotaExceededError
                    if ticket.replay:
                        record = self.job_repository.get(ticket.job_id)
                        if (not record or not record.result or record.job.identity != identity
                                or record.job.document.sha256_hex != digest):
                            raise delivery.Unavailable
                        return replace(record.job, batch_id=None)
                    pages = delivery.check_pdf(identity, scanned_likely, estimated_pages_count, document.size_bytes)
                    delivery.allocate(access, identity, ticket, pages, digest)
                elif getattr(identity, "prepaid_subscription_id", None):
                    raise QuotaExceededError
            if self.cleanup_service is not None:
                self.cleanup_service.cleanup_expired()
            document_reference = self.document_store.store(document)
            job = ConversionJob.create(
                document=document_reference, identity=identity,
                scanned_likely=scanned_likely, estimated_pages_count=estimated_pages_count,
                job_id=ticket.job_id if ticket else None,
                idempotency_key=ticket.job_id if ticket else idempotency_key,
            )
            submission = self.job_repository.submit(job)
            if not submission.created:
                self.document_store.delete(document_reference)
                document_reference = None
                if ticket:
                    raise delivery.Unavailable
            if ticket:
                # PostgreSQL wraps even a single inline upload in an internal batch.
                return replace(submission.record.job, batch_id=None)
            return submission.record.job
        except Exception as exc:
            if identity is not None:
                exc._convert_identity = identity
            if ticket and not ticket.replay:
                delivery.release_unstarted(access, ticket.job_id, ticket.user_id)
            if document_reference is not None:
                self.document_store.delete(document_reference)
            raise


def resolve_conversion_identity(
    *,
    access_control_service: ConversionIdentityResolver,
    anonymous_fingerprint: str | None,
    user_token: str | None,
    authorization: str | None,
    access_cookie_token: str | None,
):
    resolved_token = _resolve_header_or_query_token(
        authorization=authorization,
        query_token=user_token,
    )
    if not resolved_token:
        cookie_token = (access_cookie_token or "").strip()
        if cookie_token:
            try:
                resolved_token = access_control_service.get_user_by_session_access_token(cookie_token).token
            except InvalidSessionTokenError:
                raise InvalidUserTokenError from None
    return access_control_service.resolve_identity(
        anonymous_fingerprint=anonymous_fingerprint,
        user_token=resolved_token,
    )


def _resolve_header_or_query_token(*, authorization: str | None, query_token: str | None) -> str:
    auth_header = (authorization or "").strip()
    if auth_header.lower().startswith("bearer "):
        bearer = auth_header[7:].strip()
        if bearer:
            return bearer
    return (query_token or "").strip()
