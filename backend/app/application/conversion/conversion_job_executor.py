from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

from app.application import prepaid_delivery as delivery
from app.application.conversion.contracts.documents import ConversionDocumentStore
from app.application.conversion.contracts.jobs import ConversionJobRepository, ConversionJobResultReference
from app.application.conversion.conversion_job import ConversionExecutionHooks, ConversionJob
from app.application.conversion.conversion_pipeline_result import ConversionPipelineResult, ConversionPipelineStatus


class ConversionJobExecutor(Protocol):
    def execute(
        self,
        *,
        job: ConversionJob,
        hooks: ConversionExecutionHooks,
    ) -> ConversionPipelineResult: ...


class ConversionJobRunner(Protocol):
    def run_job(
        self,
        *,
        job: ConversionJob,
        hooks: ConversionExecutionHooks,
    ) -> ConversionPipelineResult: ...


@dataclass(frozen=True, slots=True)
class InlineConversionJobExecutor:
    document_conversion_pipeline: ConversionJobRunner
    document_store: ConversionDocumentStore
    job_repository: ConversionJobRepository

    def execute(
        self,
        *,
        job: ConversionJob,
        hooks: ConversionExecutionHooks,
    ) -> ConversionPipelineResult:
        if getattr(job.identity, "prepaid_subscription_id", None):
            pipeline = self.document_conversion_pipeline
            access = pipeline.access_control_service
            try:
                record = self.job_repository.get(job.job_id)
                if not record or record.job.identity != job.identity or record.job.document != job.document:
                    raise delivery.Unavailable
                if record.result:
                    payload = delivery.replay(access, job, record, pipeline.report_service)
                    return ConversionPipelineResult.completed(payload=payload)
                with delivery.execution(access, job) as history:
                    result = self._execute(job, hooks)
                    stored = self.job_repository.get(job.job_id)
                    if (not stored or not stored.result or not stored.result.payload
                            or stored.job.identity != job.identity
                            or stored.result.analysis_id != result.payload["processing_id"]
                            or stored.result.payload.get("processing_id") != stored.result.analysis_id):
                        raise delivery.Unavailable
                    delivery.deliver(access, job.identity, job.job_id, stored.result.analysis_id,
                                     stored.result.payload["analysis"]["expires_at"])
                    try:
                        access.record_user_conversion(**history)
                    except Exception as exc:
                        logging.getLogger(__name__).warning("individual_history_unavailable job_id=%s error_class=%s",
                                                            job.job_id, type(exc).__name__)
                    return result
            except Exception as exc:
                exc._convert_identity = job.identity
                if delivery.release_unstarted(access, job.job_id, job.identity.identity_id):
                    self.document_store.delete(job.document)
                raise
        return self._execute(job, hooks)

    def _execute(self, job, hooks):
        try:
            self.job_repository.mark_running(job.job_id)
            document = self.document_store.load(job.document)
            result = self.document_conversion_pipeline.run_job(
                job=job,
                document=document,
                hooks=hooks,
            )
            self._persist_result(job, result)
            return result
        except Exception as exc:
            self.job_repository.mark_failed(
                job.job_id,
                code=type(exc).__name__,
                message=None if delivery.active() else str(exc),
            )
            raise
        finally:
            self.document_store.delete(job.document)

    def _persist_result(self, job: ConversionJob, result: ConversionPipelineResult) -> None:
        payload = result.payload or {}
        if result.status == ConversionPipelineStatus.COMPLETED:
            analysis_id = str(payload.get("processing_id") or payload.get("analysis_id") or "").strip()
            persisted = result.payload
            if delivery.active():
                from app.application.conversion.contracts.payloads import ConvertResponse

                # Store only the HTTP response, without internal organization metadata.
                persisted = ConvertResponse.model_validate(payload).model_dump(mode="json")
            self.job_repository.mark_completed(
                job.job_id,
                result=ConversionJobResultReference(analysis_id=analysis_id, payload=persisted),
            )
            return
        if result.status == ConversionPipelineStatus.REJECTED:
            self.job_repository.mark_failed(
                job.job_id,
                code=result.rejection_reason or "rejected",
                message=result.message,
            )
            return
        self.job_repository.mark_failed(
            job.job_id,
            code="conversion_failed",
            message=result.message,
        )
