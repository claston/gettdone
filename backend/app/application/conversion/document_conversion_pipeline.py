from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from dataclasses import dataclass, replace
from pathlib import Path
from time import monotonic
from uuid import uuid4

from app.application import prepaid_delivery as delivery
from app.application.bank_catalog import resolve_bank_code_from_name
from app.application.bank_identity import resolve_bank_name, resolve_conversion_model_label
from app.application.conversion.canonical_layout_capture import (
    CanonicalLayoutCaptureResult,
    CanonicalLayoutCaptureService,
)
from app.application.conversion.contracts.access import ConversionAccessPort
from app.application.conversion.contracts.documents import ConversionDocumentReference
from app.application.conversion.contracts.preflight import DocumentPreflightPolicy, DocumentPreflightResult
from app.application.conversion.conversion_job import ConversionExecutionHooks, ConversionJob
from app.application.conversion.conversion_job_factory import resolve_conversion_identity
from app.application.conversion.conversion_pipeline_result import (
    ConversionPipelineResult,
)
from app.application.conversion.document_extractor import (
    DocumentExtractor,
    LegacyParsingServiceDocumentExtractor,
    resolve_legacy_parsed_document,
)
from app.application.conversion.document_preflight_service import DocumentPreflightService
from app.application.conversion.persisted_conversion_result import PersistedConversionResult
from app.application.conversion.quota_validator_service import QuotaValidatorService
from app.application.conversion.result_payload import build_convert_response_payload
from app.application.conversion.result_persistence import persist_conversion_result
from app.application.conversion.statement_parser import (
    LegacyExtractedDocumentStatementParser,
    StatementParser,
    resolve_legacy_parsed_statement,
)
from app.application.conversion.uploaded_document import UploadedDocument
from app.application.conversion_pipeline import ConversionPipeline
from app.application.document_routing_policy import enforce_initial_document_routing
from app.application.document_type_classifier import DocumentTypeClassification, classify_document_type
from app.application.errors import (
    CrossPageTransactionSplitError,
    FileTooLargeError,
    InvalidFileContentError,
    InvalidUserTokenError,
    MaxPagesPerFileExceededError,
    OcrFinancialAmbiguityError,
    PdfFinancialValidationError,
    QuotaExceededError,
    UnsupportedDocumentContentError,
    UnsupportedFileTypeError,
)
from app.application.layout_profiles.registry import layout_family_and_statement_type
from app.application.parsers.service import ParsedDocument
from app.application.pdf_representation_classifier import classify_pdf_representation
from app.application.prepaid import CODE as PREPAID_INDIVIDUAL
from app.application.report_service import ReportService
from app.application.repositories import AnalysisRepository
from app.application.statement_period_history import (
    statement_period_from_analysis,
    statement_period_from_failed_pdf,
    statement_period_from_text,
)

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class DocumentConversionRuntime:
    started_at: float
    file_digest: str | None
    ocr_engine: str
    identity: object | None = None
    ocr_pages_processed: int = 0
    ocr_started_logged: bool = False
    attempt_processing_id: str | None = None
    attempt_anonymous_event_id: str | None = None
    pdf_representation_classification: object | None = None
    document_type_classification: DocumentTypeClassification | None = None
    parsed_document: ParsedDocument | None = None

    @classmethod
    def from_job(cls, job: ConversionJob) -> "DocumentConversionRuntime":
        job_digest = hashlib.sha256(job.job_id.encode("utf-8")).hexdigest()
        is_async_batch = job.batch_id is not None
        return cls(
            started_at=monotonic(),
            file_digest=job.document.sha256_hex or None,
            ocr_engine=os.getenv("PDF_OCR_ENGINE", "").strip().lower() or "tesseract",
            attempt_processing_id=f"an_{job_digest[:12]}" if is_async_batch else None,
            attempt_anonymous_event_id=f"anon_evt_{job_digest[:24]}" if is_async_batch else None,
        )

    def build_ocr_progress_callback(
        self,
        *,
        job: ConversionJob,
        hooks: ConversionExecutionHooks,
    ):
        job_contract = getattr(job, "job", job)

        def telemetry_ocr_progress(current_page: int, total_page_count: int) -> None:
            if not self.ocr_started_logged:
                logger.info(
                    "conversion_ocr_started job_id=%s batch_id=%s estimated_pages_count=%s ocr_engine=%s",
                    job_contract.job_id,
                    job_contract.batch_id or "",
                    job.preflight_result.estimated_pages_count,
                    self.ocr_engine,
                )
                self.ocr_started_logged = True
            self.ocr_pages_processed = max(
                self.ocr_pages_processed,
                max(1, min(int(current_page or 1), max(1, int(total_page_count or 0)))),
            )
            if hooks.on_ocr_progress is not None:
                hooks.on_ocr_progress(current_page, total_page_count)

        return telemetry_ocr_progress

    def duration_ms(self) -> int:
        return int((monotonic() - self.started_at) * 1000)


@dataclass(frozen=True, slots=True)
class PreparedDocumentConversion:
    job: MaterializedConversionJob
    identity: object
    preflight_policy: DocumentPreflightPolicy


@dataclass(frozen=True, slots=True)
class MaterializedConversionJob:
    job: ConversionJob
    document: UploadedDocument

    @property
    def identity(self):
        return self.job.identity

    @property
    def preflight_result(self):
        return self.job.preflight_result


class DocumentConversionPipeline:
    def __init__(
        self,
        *,
        report_service: ReportService,
        access_control_service: ConversionAccessPort,
        document_preflight_service: DocumentPreflightService | None = None,
        quota_validator_service: QuotaValidatorService | None = None,
        processing_pipeline: ConversionPipeline | None = None,
        analysis_repository: AnalysisRepository | None = None,
        document_extractor: DocumentExtractor | None = None,
        statement_parser: StatementParser | None = None,
        canonical_layout_capture_service: CanonicalLayoutCaptureService | None = None,
        ai_recovery_dispatcher=None,
        pdf_representation_classifier=classify_pdf_representation,
        legacy_conversion_runner=None,
    ) -> None:
        self.report_service = report_service
        self.access_control_service = access_control_service
        self.document_preflight_service = document_preflight_service or DocumentPreflightService()
        self.quota_validator_service = quota_validator_service or QuotaValidatorService(
            access_control_service=access_control_service
        )
        self.processing_pipeline = processing_pipeline
        self.analysis_repository = analysis_repository
        self.document_extractor = document_extractor or LegacyParsingServiceDocumentExtractor(
            parsing_service=getattr(processing_pipeline, "parser", None)
        )
        self.statement_parser = statement_parser or LegacyExtractedDocumentStatementParser()
        self.canonical_layout_capture_service = canonical_layout_capture_service or CanonicalLayoutCaptureService(
            enabled=False
        )
        self.ai_recovery_dispatcher = ai_recovery_dispatcher
        self.pdf_representation_classifier = pdf_representation_classifier
        self.legacy_conversion_runner = legacy_conversion_runner

    def run(
        self,
        *,
        document: UploadedDocument,
        anonymous_fingerprint: str | None,
        user_token: str | None,
        authorization: str | None,
        access_cookie_token: str | None,
        on_ocr_progress=None,
        scanned_likely: bool | None = None,
        estimated_pages_count: int | None = None,
    ) -> ConversionPipelineResult:
        identity = resolve_conversion_identity(
            access_control_service=self.access_control_service,
            anonymous_fingerprint=anonymous_fingerprint,
            user_token=user_token,
            authorization=authorization,
            access_cookie_token=access_cookie_token,
        )
        job = ConversionJob.create(
            document=ConversionDocumentReference.from_document(
                document,
                storage_key=f"doc_{uuid4().hex[:24]}",
            ),
            identity=identity,
            scanned_likely=scanned_likely,
            estimated_pages_count=estimated_pages_count,
        )
        return self.run_job(
            job=job,
            document=document,
            hooks=ConversionExecutionHooks(on_ocr_progress=on_ocr_progress),
        )

    def run_job(
        self, *, job: ConversionJob, document: UploadedDocument, hooks: ConversionExecutionHooks,
    ) -> ConversionPipelineResult:
        from app.application.office_scope import document_scope

        if getattr(job.identity, "plan_code", None) == PREPAID_INDIVIDUAL or delivery.active():
            delivery.validate_execution(job, document)
        with document_scope(job.product == 'pro' and job.identity.identity_type == 'user'
                            and job.identity.batch_conversion_enabled):
            return self._run_job(job=job, document=document, hooks=hooks)

    def _run_job(
        self,
        *,
        job: ConversionJob,
        document: UploadedDocument,
        hooks: ConversionExecutionHooks,
    ) -> ConversionPipelineResult:
        request = MaterializedConversionJob(job=job, document=document)
        runtime = DocumentConversionRuntime.from_job(job)
        try:
            prepared = self._prepare_conversion(request=request, runtime=runtime)
            request = prepared.job
            ocr_max_pages = prepared.preflight_policy.ocr_max_pages
            logger.info(
                (
                    "conversion_analyze_started job_id=%s batch_id=%s identity_type=%s scanned_likely=%s "
                    "estimated_pages_count=%s max_upload_size_bytes=%s ocr_max_pages=%s"
                ),
                request.job.job_id,
                request.job.batch_id or "",
                getattr(prepared.identity, "identity_type", "unknown"),
                request.preflight_result.scanned_likely,
                request.preflight_result.estimated_pages_count,
                prepared.preflight_policy.max_upload_size_bytes,
                ocr_max_pages,
            )
            page_texts: tuple[str, ...] | None = None
            source_layout_lines = None
            source_extraction = None
            initial_document_type = classify_document_type(
                filename=request.document.filename,
                raw_bytes=request.document.raw_bytes,
            )
            runtime.document_type_classification = initial_document_type
            enforce_initial_document_routing(
                initial_document_type, filename=request.document.filename, raw_bytes=request.document.raw_bytes,
            )
            if request.job.ocr_mode not in {"standard", "pro"}:
                raise InvalidFileContentError("Modo de conversão desconhecido.")
            if self.legacy_conversion_runner is not None and request.job.ocr_mode == "standard":
                conversion_response = self.legacy_conversion_runner(
                    filename=request.document.filename,
                    raw_bytes=request.document.raw_bytes,
                    on_ocr_progress=runtime.build_ocr_progress_callback(job=request, hooks=hooks),
                    max_ocr_pages=ocr_max_pages,
                    analysis_id=runtime.attempt_processing_id,
                )
            elif self.processing_pipeline is None or self.analysis_repository is None:
                raise RuntimeError(
                    "DocumentConversionPipeline requires both processing_pipeline and analysis_repository."
                )
            else:
                document = request.document
                logger.info(
                    "analyze_start job_id=%s batch_id=%s extension=%s size_bytes=%d",
                    request.job.job_id,
                    request.job.batch_id or "",
                    document.file_type,
                    document.size_bytes,
                )
                resolved_analysis_id = (runtime.attempt_processing_id or "").strip() or f"an_{uuid4().hex[:12]}"
                parse_started_at = monotonic()
                parser_options = {}
                if request.job.ocr_mode == "pro":
                    if document.file_type != "pdf":
                        raise InvalidFileContentError("A Conversão PRO aceita apenas PDF.")
                    from app.application.conversion.pro_pdf_parser import make_pro_pdf_parser

                    parser_options["pdf_parser"] = make_pro_pdf_parser(access=self.access_control_service, job=request.job)
                extracted_document = self.document_extractor.extract(
                    document=document,
                    on_ocr_progress=runtime.build_ocr_progress_callback(job=request, hooks=hooks),
                    max_ocr_pages=ocr_max_pages,
                    **parser_options,
                )
                runtime.parsed_document = resolve_legacy_parsed_document(extracted_document)
                parsed_statement = self.statement_parser.parse(extracted_document=extracted_document)
                parse_ms = round((monotonic() - parse_started_at) * 1000, 3)
                parsed_document = resolve_legacy_parsed_statement(parsed_statement)
                runtime.parsed_document = parsed_document
                page_texts = parsed_document.source_page_texts
                source_layout_lines = parsed_document.source_layout_lines
                source_extraction = parsed_document.source_extraction
                legacy_pipeline_result = self.processing_pipeline.run_parsed_document(
                    document=document,
                    parsed_document=parsed_document,
                    analysis_id=resolved_analysis_id,
                    parse_ms=parse_ms,
                )
                classification = getattr(legacy_pipeline_result, "document_type_classification", None)
                if classification is not None and classification.document_type != "unknown":
                    runtime.document_type_classification = classification
                if delivery.active():
                    delivery.record_processing(self.access_control_service, request.job,
                                               legacy_pipeline_result.analysis_data, runtime.attempt_processing_id)
                persisted_result = persist_conversion_result(
                    storage=self.analysis_repository,
                    pipeline_result=legacy_pipeline_result,
                )
                analysis_data = persisted_result.analysis_data
                logger.info(
                    "analyze_done analysis_id=%s extension=%s total_ms=%.3f parse_ms=%.3f tx_count=%d layout=%s parser=%s",
                    analysis_data.analysis_id,
                    document.file_type,
                    _metrics_get(analysis_data.pdf_processing_metrics, "total_ms", 0.0),
                    legacy_pipeline_result.parse_ms,
                    analysis_data.transactions_total,
                    analysis_data.layout_inference_name or "",
                    _metrics_get(analysis_data.pdf_processing_metrics, "selected_parser", ""),
                )
                conversion_response = persisted_result
            return self._finalize_success(
                prepared=prepared,
                runtime=runtime,
                conversion_response=conversion_response,
                page_texts=page_texts,
                source_layout_lines=source_layout_lines,
                source_extraction=source_extraction,
            )
        except MaxPagesPerFileExceededError as exc:
            _apply_ocr_limit_context(
                exc,
                scanned_likely=request.preflight_result.scanned_likely,
                document_preflight_service=self.document_preflight_service,
            )
            self._finalize_failure(request=request, runtime=runtime, exc=exc)
            raise
        except InvalidFileContentError as exc:
            original_error = exc
            detail = str(exc).lower()
            if (
                request.document.file_type == "pdf"
                and request.preflight_result.estimated_pages_count is not None
                and ("text" in detail or "ocr" in detail)
            ):
                ocr_max_pages = self.document_preflight_service.resolve_ocr_max_pages_per_file(prepared.identity)
                if int(request.preflight_result.estimated_pages_count) > ocr_max_pages:
                    self.document_preflight_service._log_pages_limit_exceeded_attempt(
                        identity=prepared.identity,
                        filename=request.document.filename,
                        pages_count=int(request.preflight_result.estimated_pages_count),
                        max_pages_per_file=ocr_max_pages,
                        scanned_likely=request.preflight_result.scanned_likely,
                    )
                    exc = MaxPagesPerFileExceededError(
                        pages_count=int(request.preflight_result.estimated_pages_count),
                        max_pages_per_file=ocr_max_pages,
                        ocr_context=self.document_preflight_service.resolve_ocr_limit_context(
                            scanned_likely=request.preflight_result.scanned_likely
                        ),
                    )
            self._finalize_failure(request=request, runtime=runtime, exc=exc, original_error=original_error)
            raise exc
        except Exception as exc:
            self._finalize_failure(request=request, runtime=runtime, exc=exc)
            raise

    def _prepare_conversion(
        self,
        *,
        request: MaterializedConversionJob,
        runtime: DocumentConversionRuntime,
    ) -> PreparedDocumentConversion:
        request = self._materialize_missing_preflight(request)
        identity = request.identity
        runtime.identity = identity
        logger.info(
            "conversion_analyze_precheck job_id=%s batch_id=%s identity_type=%s scanned_likely=%s estimated_pages_count=%s",
            request.job.job_id,
            request.job.batch_id or "",
            getattr(identity, "identity_type", "unknown"),
            request.preflight_result.scanned_likely,
            request.preflight_result.estimated_pages_count,
        )
        staged_size_bytes = (
            request.document.staging.size_bytes if request.document.staging is not None else request.document.size_bytes
        )
        preflight_policy = self.document_preflight_service.build_policy(
            identity=identity,
            filename=request.document.filename,
            staged_upload_size_bytes=staged_size_bytes,
            preflight_result=request.preflight_result,
        )
        try:
            self.access_control_service.assert_upload_size(
                request.document.raw_bytes,
                max_upload_size_bytes=preflight_policy.max_upload_size_bytes,
            )
        except FileTooLargeError as exc:
            setattr(exc, "_max_upload_size_bytes", preflight_policy.max_upload_size_bytes)
            raise
        billing_options = {'file_type': request.document.file_type, 'product': 'pro'} if request.job.product == 'pro' else {}
        if getattr(identity, "plan_code", None) == PREPAID_INDIVIDUAL:
            pages = request.preflight_result.estimated_pages_count
            if (request.job.product != "free" or request.job.batch_id or request.job.ocr_mode != "standard"
                    or request.document.file_type != "pdf" or not pages or pages < 1):
                raise InvalidFileContentError("Confira se o arquivo é um PDF individual com páginas legíveis.")
            runtime.attempt_processing_id = "an_paid_" + uuid4().hex
        else:
            self.quota_validator_service.ensure_conversion_quota_available(identity=identity, **billing_options)
        if request.document.file_type == "pdf":
            try:
                runtime.pdf_representation_classification = self.pdf_representation_classifier(
                    request.document.raw_bytes
                )
                classification = runtime.pdf_representation_classification
                logger.info(
                    "pdf_representation_shadow_classified representation=%s creation_method=%s confidence=%.2f classifier_version=%s",
                    getattr(classification, "representation", "unknown_no_text"),
                    getattr(classification, "creation_method", "unknown"),
                    float(getattr(classification, "confidence", 0.0) or 0.0),
                    getattr(classification, "classifier_version", "unknown"),
                )
            except Exception as classification_exc:
                logger.warning(
                    "pdf_representation_shadow_classification_failed error_class=%s",
                    type(classification_exc).__name__,
                )
        # The private ledger tracks work in flight. A history entry is visible
        # only for a terminal outcome, never as a stale processing placeholder.
        if not delivery.active():
            self._record_processing_started(request=request, runtime=runtime, identity=identity)
        return PreparedDocumentConversion(
            job=request,
            identity=identity,
            preflight_policy=preflight_policy,
        )

    def _materialize_missing_preflight(self, request: MaterializedConversionJob) -> MaterializedConversionJob:
        current = request.preflight_result
        needs_scan_detection = current.scanned_likely is None
        needs_page_count = request.document.file_type == "pdf" and current.estimated_pages_count is None
        if not needs_scan_detection and not needs_page_count:
            return request

        inspected = self.document_preflight_service.inspect_raw_bytes(
            filename=request.document.filename,
            raw_bytes=request.document.raw_bytes,
        )
        resolved = DocumentPreflightResult(
            scanned_likely=current.scanned_likely if current.scanned_likely is not None else inspected.scanned_likely,
            estimated_pages_count=(
                current.estimated_pages_count
                if current.estimated_pages_count is not None
                else inspected.estimated_pages_count
            ),
        )
        if resolved == current:
            return request
        return MaterializedConversionJob(
            job=replace(request.job, preflight_result=resolved),
            document=request.document,
        )

    def _record_processing_started(
        self,
        *,
        request: MaterializedConversionJob,
        runtime: DocumentConversionRuntime,
        identity,
    ) -> None:
        if identity.identity_type == "user":
            runtime.attempt_processing_id = runtime.attempt_processing_id or f"an_{uuid4().hex[:12]}"
            _safe_record_user_conversion(
                self.access_control_service,
                user_id=identity.identity_id,
                processing_id=runtime.attempt_processing_id,
                filename=request.document.filename or f"{runtime.attempt_processing_id}.pdf",
                model="Nao identificado",
                conversion_type=_resolve_conversion_type_from_filename(request.document.filename),
                status="Processando",
                transactions_count=0,
                pages_count=request.preflight_result.estimated_pages_count,
                scanned_likely=request.preflight_result.scanned_likely,
                ocr_used=False,
                ocr_pages_processed=0,
                duration_ms=0,
                error_code=None,
                error_stage=None,
                error_subcode=None,
                exception_class=None,
                layout_inference_name=None,
                layout_inference_confidence=None,
                selected_parser=None,
                parser_selection_reason=None,
                pdf_page_count=request.preflight_result.estimated_pages_count,
                extracted_char_count=None,
                ocr_attempted=False,
                ocr_engine=runtime.ocr_engine,
                file_sha256=runtime.file_digest,
                canonical_warning_transactions_count=0,
                balance_consistency_failed=0,
                document_processing_decision="processing",
                **_pdf_representation_record_kwargs(runtime),
                expires_at=None,
            )
        elif identity.identity_type == "anonymous":
            runtime.attempt_anonymous_event_id = runtime.attempt_anonymous_event_id or f"anon_evt_{uuid4().hex[:24]}"
            _safe_record_anonymous_conversion_event(
                self.access_control_service,
                event_id=runtime.attempt_anonymous_event_id,
                anonymous_fingerprint=identity.identity_id,
                filename=request.document.filename or "unknown.pdf",
                model="Nao identificado",
                conversion_type=_resolve_conversion_type_from_filename(request.document.filename),
                status="Processando",
                transactions_count=None,
                pages_count=request.preflight_result.estimated_pages_count,
                scanned_likely=request.preflight_result.scanned_likely,
                ocr_used=False,
                ocr_pages_processed=0,
                duration_ms=0,
                canonical_warning_transactions_count=0,
                balance_consistency_failed=0,
                document_processing_decision="processing",
                **_pdf_representation_record_kwargs(runtime),
                error_code=None,
                error_stage=None,
                error_subcode=None,
                exception_class=None,
                layout_inference_name=None,
                layout_inference_confidence=None,
                selected_parser=None,
                parser_selection_reason=None,
                pdf_page_count=request.preflight_result.estimated_pages_count,
                extracted_char_count=None,
                ocr_attempted=False,
                ocr_engine=runtime.ocr_engine,
                file_sha256=runtime.file_digest,
            )

    def _finalize_success(
        self,
        *,
        prepared: PreparedDocumentConversion,
        runtime: DocumentConversionRuntime,
        conversion_response,
        page_texts: tuple[str, ...] | None,
        source_layout_lines=None,
        source_extraction=None,
    ) -> ConversionPipelineResult:
        request = prepared.job
        identity = prepared.identity
        if isinstance(conversion_response, PersistedConversionResult):
            persisted_result = conversion_response
            analysis = persisted_result.analysis_data
        else:
            persisted_result = None
            analysis = conversion_response
        prepaid = getattr(identity, "plan_code", None) == PREPAID_INDIVIDUAL
        if prepaid and self.legacy_conversion_runner is not None:
            delivery.record_processing(self.access_control_service, request.job, analysis, runtime.attempt_processing_id)
        if not prepaid:
            self.report_service.set_convert_owner(
                analysis_id=analysis.analysis_id,
                identity_type=identity.identity_type,
                identity_id=identity.identity_id,
            )
        pages_count = _resolve_processed_pages(analysis)
        warning_rows_count, balance_failed_count = _resolve_warning_metrics(analysis)
        parse_meta = _resolve_parse_observability_metrics(analysis)
        effective_ocr_used, effective_ocr_attempted, effective_ocr_engine = _resolve_effective_ocr_observability(
            parse_meta=parse_meta,
            ocr_pages_processed=runtime.ocr_pages_processed,
            default_ocr_engine=runtime.ocr_engine,
        )
        canonical_capture_result = self._capture_canonical_layout(
            document=request.document,
            status="Sucesso",
            conversion_type=_resolve_conversion_type_from_filename(request.document.filename),
            transactions_count=int(analysis.transactions_total),
            layout_name=parse_meta["layout_inference_name"],
            layout_confidence=parse_meta["layout_inference_confidence"],
            selected_parser=parse_meta["selected_parser"],
            warning_count=warning_rows_count,
            balance_failed=balance_failed_count,
            bank_name=getattr(analysis, "bank_name", None),
            bank_code=getattr(analysis, "bank_code", None),
            page_texts=page_texts,
            page_text_source="ocr" if effective_ocr_used else "parser",
            source_layout_lines=source_layout_lines,
        )
        self._dispatch_ai_recovery(
            document=request.document,
            analysis=analysis,
            page_texts=page_texts,
            source_layout_lines=source_layout_lines,
            source_extraction=source_extraction,
            pdf_representation_classification=runtime.pdf_representation_classification,
        )
        statement_period = None
        if request.document.file_type == "pdf":
            multi_period = sum(bool(part.get("included_in_statement")) for part in analysis.document_parts) > 1
            statement_period = (statement_period_from_analysis(analysis) if multi_period else
                statement_period_from_text("\n".join((page_texts or ())[:2])) or statement_period_from_analysis(analysis))
        conversion_model_label = resolve_conversion_model_label(
            layout_inference_name=getattr(analysis, "layout_inference_name", None),
            bank_name=getattr(analysis, "bank_name", None),
        )
        logger.info(
            "conversion_result_persist_started job_id=%s batch_id=%s identity_type=%s status=Sucesso analysis_id=%s",
            request.job.job_id,
            request.job.batch_id or "",
            getattr(identity, "identity_type", "unknown"),
            analysis.analysis_id,
        )
        quota_result = self.quota_validator_service.consume_quota_for_conversion(
            identity=identity,
            analysis=analysis,
            idempotency_key=request.job.job_id,
            **({'product': 'pro'} if request.job.product == 'pro' else {}),
        )
        quota_remaining = quota_result.quota_remaining
        if prepaid:
            # A failed debit must not publish the stored result, even with a known processing ID.
            self.report_service.set_convert_owner(
                analysis_id=analysis.analysis_id,
                identity_type=identity.identity_type,
                identity_id=identity.identity_id,
            )
            delivery.verify_result(self.report_service, identity, analysis.analysis_id)
        if identity.identity_type == "user":
            file_type = str(analysis.file_type or "").strip().lower()
            conversion_type = f"{file_type}-conversion" if file_type else "pdf-conversion"
            record = delivery.stage_history if prepaid else self.access_control_service.record_user_conversion
            record(
                user_id=identity.identity_id,
                processing_id=runtime.attempt_processing_id or analysis.analysis_id,
                **({"team_charge": (identity.team_subscription_id, request.job.job_id)}
                   if getattr(identity, "team_subscription_id", None) else {}),
                filename=request.document.filename or f"{analysis.analysis_id}.pdf",
                model=conversion_model_label,
                conversion_type=conversion_type,
                status="Sucesso",
                transactions_count=int(analysis.transactions_total),
                pages_count=pages_count,
                scanned_likely=request.preflight_result.scanned_likely,
                ocr_used=effective_ocr_used,
                ocr_pages_processed=runtime.ocr_pages_processed,
                duration_ms=runtime.duration_ms(),
                error_code=None,
                error_stage=None,
                error_subcode=None,
                exception_class=None,
                layout_inference_name=parse_meta["layout_inference_name"],
                layout_inference_confidence=parse_meta["layout_inference_confidence"],
                selected_parser=parse_meta["selected_parser"],
                parser_selection_reason=parse_meta["parser_selection_reason"],
                pdf_page_count=parse_meta["pdf_page_count"],
                extracted_char_count=parse_meta["extracted_char_count"],
                ocr_attempted=effective_ocr_attempted,
                ocr_engine=effective_ocr_engine,
                file_sha256=runtime.file_digest,
                statement_period=statement_period,
                canonical_warning_transactions_count=warning_rows_count,
                balance_consistency_failed=balance_failed_count,
                parser_confidence_band=parse_meta["parser_confidence_band"],
                parser_coverage_rate=parse_meta["parser_coverage_rate"],
                warning_types=parse_meta["warning_types"],
                quality_issues=list(getattr(analysis, "quality_issues", []) or []),
                canonical_capture_status=canonical_capture_result.status,
                canonical_capture_reason=canonical_capture_result.reason,
                document_type=getattr(analysis, "document_type", None),
                document_type_confidence=getattr(analysis, "document_type_confidence", None),
                document_classification_version=getattr(analysis, "document_classification_version", None),
                document_processing_decision="accepted",
                document_classification_evidence=list(
                    getattr(analysis, "document_type_evidence", None) or []
                ),
                **_pdf_representation_record_kwargs(runtime),
                expires_at=(persisted_result.expires_at if persisted_result is not None else getattr(analysis, "expires_at", None)),
            )
        elif identity.identity_type == "anonymous":
            _safe_record_anonymous_conversion_event(
                self.access_control_service,
                event_id=runtime.attempt_anonymous_event_id or f"anon_evt_{uuid4().hex[:24]}",
                anonymous_fingerprint=identity.identity_id,
                filename=request.document.filename or f"{analysis.analysis_id}.pdf",
                model=conversion_model_label,
                conversion_type=_resolve_conversion_type_from_filename(request.document.filename),
                status="Sucesso",
                transactions_count=int(analysis.transactions_total),
                pages_count=pages_count,
                scanned_likely=request.preflight_result.scanned_likely,
                ocr_used=effective_ocr_used,
                ocr_pages_processed=runtime.ocr_pages_processed,
                duration_ms=runtime.duration_ms(),
                canonical_warning_transactions_count=warning_rows_count,
                balance_consistency_failed=balance_failed_count,
                error_code=None,
                error_stage=None,
                error_subcode=None,
                exception_class=None,
                layout_inference_name=parse_meta["layout_inference_name"],
                layout_inference_confidence=parse_meta["layout_inference_confidence"],
                selected_parser=parse_meta["selected_parser"],
                parser_selection_reason=parse_meta["parser_selection_reason"],
                pdf_page_count=parse_meta["pdf_page_count"],
                extracted_char_count=parse_meta["extracted_char_count"],
                ocr_attempted=effective_ocr_attempted,
                ocr_engine=effective_ocr_engine,
                file_sha256=runtime.file_digest,
                statement_period=statement_period,
                parser_confidence_band=parse_meta["parser_confidence_band"],
                parser_coverage_rate=parse_meta["parser_coverage_rate"],
                warning_types=parse_meta["warning_types"],
                quality_issues=list(getattr(analysis, "quality_issues", []) or []),
                canonical_capture_status=canonical_capture_result.status,
                canonical_capture_reason=canonical_capture_result.reason,
                document_type=getattr(analysis, "document_type", None),
                document_type_confidence=getattr(analysis, "document_type_confidence", None),
                document_classification_version=getattr(analysis, "document_classification_version", None),
                document_processing_decision="accepted",
                document_classification_evidence=list(
                    getattr(analysis, "document_type_evidence", None) or []
                ),
                **_pdf_representation_record_kwargs(runtime),
            )
        if persisted_result is not None:
            payload = build_convert_response_payload(
                persisted_result=persisted_result,
                quota_remaining=quota_remaining,
                quota_limit=identity.quota_limit,
                quota_mode=identity.quota_mode,
                identity_type=identity.identity_type,
            )
        else:
            payload = {
                "processing_id": analysis.analysis_id,
                "quota_remaining": quota_remaining,
                "quota_limit": identity.quota_limit,
                "quota_mode": identity.quota_mode,
                "identity_type": identity.identity_type,
                "analysis": analysis.model_dump(),
            }
        from app.application.statement_identity import identify_native_statement, identify_statement

        storage = self.analysis_repository or getattr(self.report_service, 'storage', None)
        if request.job.product == 'pro' and hasattr(storage, 'retain_pro_analysis'):
            payload['analysis']['expires_at'] = storage.retain_pro_analysis(analysis.analysis_id, request.job.job_id)

        identity_pages = page_texts or ["\n".join(line.text for line in page.lines)
                                       for page in getattr(source_extraction, "pages", ())]
        if request.document.filename.lower().endswith(".pdf") and not effective_ocr_used:
            payload["organization_source"] = identify_native_statement(
                payload.get("analysis") or {}, raw_bytes=request.document.raw_bytes, page_texts=identity_pages,
            )
        else:
            payload["organization_source"] = identify_statement(
                payload.get("analysis") or {}, page_texts=identity_pages,
                representation="ocr" if effective_ocr_used else "native",
            )
        return ConversionPipelineResult.completed(
            payload=payload,
            metadata=_build_conversion_pipeline_metadata(
                analysis=analysis,
                scanned_likely=request.preflight_result.scanned_likely,
                quota_remaining=quota_remaining,
                ocr_used=effective_ocr_used,
                extractor_used=parse_meta["selected_parser"],
            ),
        )

    def _finalize_failure(
        self,
        *,
        request: MaterializedConversionJob,
        runtime: DocumentConversionRuntime,
        exc: Exception,
        original_error: Exception | None = None,
    ) -> None:
        identity = runtime.identity
        error_stage, error_subcode, exception_class = _resolve_error_observability(exc)
        error_code = _resolve_failed_conversion_code(exc)
        document_processing_decision = (
            "rejected" if error_code == "unsupported_document_type" else "failed"
        )
        failure_diagnostics = _build_failure_diagnostics(exc)
        statement_period = statement_period_from_failed_pdf(request.document, exc) if error_stage in {"parse", "extraction"} else None
        ocr_context = str(getattr(exc, "ocr_context", "") or "")
        if ocr_context:
            failure_diagnostics["ocr_fallback_attempted"] = True
            failure_diagnostics["ocr_fallback_reason"] = ocr_context
            if isinstance(exc, MaxPagesPerFileExceededError):
                failure_diagnostics["ocr_max_pages"] = exc.max_pages_per_file
        duration_ms = runtime.duration_ms()
        parse_observability = dict(getattr(exc, "_parse_observability", {}) or {})
        document_classification = getattr(original_error or exc, "_document_type_classification", None)
        source_extraction = getattr(exc, "_ocr_source_extraction", None)
        has_failure_evidence = source_extraction is not None or bool(parse_observability.get("layout_inference_name"))
        if document_classification is None and (runtime.parsed_document is not None or not has_failure_evidence):
            document_classification = runtime.document_type_classification
        if document_classification is None or document_classification.document_type == "unknown":
            try:
                ocr_text = "\n".join(
                    line.text for page in getattr(source_extraction, "pages", ()) for line in page.lines
                )
                document_classification = classify_document_type(
                    filename=request.document.filename,
                    raw_bytes=request.document.raw_bytes,
                    extracted_text=ocr_text or None,
                    layout_inference_name=parse_observability.get("layout_inference_name"),
                    layout_inference_confidence=parse_observability.get("layout_inference_confidence"),
                )
            except Exception as classification_exc:
                logger.warning(
                    "document_type_failure_classification_failed error_class=%s",
                    type(classification_exc).__name__,
                )
        if document_classification is None or document_classification.document_type == "unknown":
            prior = runtime.document_type_classification
            if prior is not None and prior.document_type != "unknown":
                document_classification = prior
        canonical_capture_result = CanonicalLayoutCaptureResult(
            "not_attempted",
            "pre_parser_failure",
        )
        failure_capture_enabled = bool(
            getattr(self.canonical_layout_capture_service, "failure_capture_enabled", False)
        )
        if parse_observability or (
            failure_capture_enabled
            and _is_canonical_failure_capture_eligible(
                document=request.document,
                error_stage=error_stage,
            )
        ):
            canonical_capture_result = self._capture_canonical_layout(
                document=request.document,
                status="Falha",
                conversion_type=_resolve_conversion_type_from_filename(request.document.filename),
                transactions_count=0,
                layout_name=parse_observability.get("layout_inference_name"),
                layout_confidence=parse_observability.get("layout_inference_confidence"),
                selected_parser=parse_observability.get("selected_parser"),
                warning_count=0,
                balance_failed=0,
            )
        self._dispatch_ai_recovery_failure(
            document=request.document,
            analysis_id=(
                runtime.attempt_processing_id
                or f"an_{hashlib.sha256(request.document.raw_bytes).hexdigest()[:12]}"
            ),
            page_count=request.preflight_result.estimated_pages_count,
            error_stage=error_stage,
            error_subcode=error_subcode,
            exception_class=exception_class,
            parse_observability=parse_observability,
            source_extraction=source_extraction,
            document_classification=document_classification,
            document_processing_decision=document_processing_decision,
            pdf_representation_classification=runtime.pdf_representation_classification,
        )
        # History can use a completed parse or the error replaced by an OCR page limit.
        # Neither may turn a previously ineligible failure into a document capture.
        history_metrics = _failure_history_metrics(
            runtime=runtime, error=original_error or exc, diagnostics=failure_diagnostics,
            estimated_pages=request.preflight_result.estimated_pages_count, ocr_context=ocr_context,
        )
        failed_event_id: str | None = None
        logger.info(
            "conversion_result_persist_started job_id=%s batch_id=%s identity_type=%s status=Falha error_code=%s error_stage=%s",
            request.job.job_id,
            request.job.batch_id or "",
            getattr(identity, "identity_type", "unknown"),
            error_code,
            error_stage or "",
        )
        if identity is not None and identity.identity_type == "anonymous":
            failed_event_id = runtime.attempt_anonymous_event_id or f"anon_evt_{uuid4().hex[:24]}"
            _safe_record_anonymous_conversion_event(
                self.access_control_service,
                event_id=failed_event_id,
                anonymous_fingerprint=identity.identity_id,
                filename=request.document.filename or "unknown.pdf",
                model="Nao identificado",
                conversion_type=_resolve_conversion_type_from_filename(request.document.filename),
                status="Falha",
                transactions_count=None,
                pages_count=request.preflight_result.estimated_pages_count,
                scanned_likely=request.preflight_result.scanned_likely,
                ocr_pages_processed=runtime.ocr_pages_processed,
                duration_ms=duration_ms,
                error_code=error_code,
                error_stage=error_stage,
                error_subcode=error_subcode,
                exception_class=exception_class,
                **history_metrics,
                file_sha256=runtime.file_digest,
                statement_period=statement_period,
                canonical_warning_transactions_count=0,
                balance_consistency_failed=0,
                failure_diagnostics=failure_diagnostics,
                canonical_capture_status=canonical_capture_result.status,
                canonical_capture_reason=canonical_capture_result.reason,
                document_type=getattr(document_classification, "document_type", None),
                document_type_confidence=getattr(document_classification, "confidence", None),
                document_classification_version=getattr(document_classification, "classifier_version", None),
                document_processing_decision=document_processing_decision,
                document_classification_evidence=list(
                    getattr(document_classification, "evidence", None) or []
                ),
                **_pdf_representation_record_kwargs(runtime),
            )
        elif identity is not None and identity.identity_type == "user":
            _safe_record_user_conversion(
                self.access_control_service,
                user_id=identity.identity_id,
                processing_id=runtime.attempt_processing_id or f"an_{uuid4().hex[:12]}",
                filename=request.document.filename or "unknown.pdf",
                model="Nao identificado",
                conversion_type=_resolve_conversion_type_from_filename(request.document.filename),
                status="Falha",
                transactions_count=0,
                pages_count=request.preflight_result.estimated_pages_count,
                scanned_likely=request.preflight_result.scanned_likely,
                ocr_pages_processed=runtime.ocr_pages_processed,
                duration_ms=duration_ms,
                error_code=error_code,
                error_stage=error_stage,
                error_subcode=error_subcode,
                exception_class=exception_class,
                **history_metrics,
                file_sha256=runtime.file_digest,
                statement_period=statement_period,
                canonical_warning_transactions_count=0,
                balance_consistency_failed=0,
                failure_diagnostics=failure_diagnostics,
                canonical_capture_status=canonical_capture_result.status,
                canonical_capture_reason=canonical_capture_result.reason,
                document_type=getattr(document_classification, "document_type", None),
                document_type_confidence=getattr(document_classification, "confidence", None),
                document_classification_version=getattr(document_classification, "classifier_version", None),
                document_processing_decision=document_processing_decision,
                document_classification_evidence=list(
                    getattr(document_classification, "evidence", None) or []
                ),
                **_pdf_representation_record_kwargs(runtime),
                expires_at=None,
            )
        _log_conversion_failure(
            identity=identity,
            job_id=request.job.job_id,
            batch_id=request.job.batch_id,
            event_id=failed_event_id,
            error_code=error_code,
            error_stage=error_stage,
            error_subcode=error_subcode,
            exception_class=exception_class,
            scanned_likely=request.preflight_result.scanned_likely,
            estimated_pages_count=request.preflight_result.estimated_pages_count,
            ocr_pages_processed=runtime.ocr_pages_processed,
            duration_ms=duration_ms,
            failure_diagnostics=failure_diagnostics,
        )
        setattr(exc, "_convert_identity", identity)

    def _capture_canonical_layout(
        self,
        *,
        document: UploadedDocument,
        **quality_values: object,
    ) -> CanonicalLayoutCaptureResult:
        if delivery.active():
            return CanonicalLayoutCaptureResult("not_attempted", "individual")
        try:
            result = self.canonical_layout_capture_service.capture(
                document=document,
                **quality_values,
            )
        except Exception as exc:  # defensive boundary: auxiliary capture cannot fail conversion
            logger.warning("canonical_layout_capture_boundary_failed error_type=%s", exc.__class__.__name__)
            result = CanonicalLayoutCaptureResult("boundary_failed", exc.__class__.__name__)
        status = str(result.status or "unknown")
        reason = str(result.reason or "")
        log_level = logging.WARNING if status.endswith("failed") or status == "skipped_privacy" else logging.INFO
        logger.log(
            log_level,
            "canonical_layout_capture_result status=%s reason=%s storage=s3 sse=AES256",
            status,
            reason,
        )
        return result

    def _dispatch_ai_recovery(
        self,
        *,
        document: UploadedDocument,
        analysis,
        page_texts: tuple[str, ...] | None,
        source_layout_lines,
        pdf_representation_classification=None,
        source_extraction=None,
    ) -> None:
        if delivery.active() or self.ai_recovery_dispatcher is None:
            return
        try:
            result = self.ai_recovery_dispatcher.dispatch(
                document=document,
                analysis=analysis,
                page_texts=page_texts,
                source_layout_lines=source_layout_lines,
                pdf_representation_classification=pdf_representation_classification,
                source_extraction=source_extraction,
            )
        except Exception as exc:  # shadow analysis must never change the conversion result
            logger.warning("ai_recovery_dispatch_failed error_type=%s", exc.__class__.__name__)
            return
        logger.info(
            "ai_recovery_dispatch_result status=%s reason=%s idempotency_key=%s",
            result.status,
            result.reason,
            result.idempotency_key or "",
        )

    def _dispatch_ai_recovery_failure(
        self,
        *,
        document: UploadedDocument,
        analysis_id: str,
        page_count: int | None,
        error_stage: str | None,
        error_subcode: str | None,
        exception_class: str,
        parse_observability: dict[str, object],
        source_extraction=None,
        document_classification=None,
        document_processing_decision: str | None = None,
        pdf_representation_classification=None,
    ) -> None:
        if delivery.active() or self.ai_recovery_dispatcher is None:
            return
        try:
            result = self.ai_recovery_dispatcher.dispatch_failure(
                document=document,
                analysis_id=analysis_id,
                page_count=page_count,
                error_stage=error_stage,
                error_subcode=error_subcode,
                exception_class=exception_class,
                parse_observability=parse_observability,
                document_classification=document_classification,
                document_processing_decision=document_processing_decision,
                pdf_representation_classification=pdf_representation_classification,
                **({"source_extraction": source_extraction} if source_extraction is not None else {}),
            )
        except Exception as exc:  # recovery capture must never change the conversion failure
            logger.warning("ai_recovery_failure_dispatch_failed error_type=%s", exc.__class__.__name__)
            return
        logger.info(
            "ai_recovery_failure_dispatch_result status=%s reason=%s idempotency_key=%s",
            result.status,
            result.reason,
            result.idempotency_key or "",
        )


def _pdf_representation_record_kwargs(runtime: DocumentConversionRuntime) -> dict[str, object]:
    classification = runtime.pdf_representation_classification
    if classification is None:
        return {}
    return {
        "pdf_representation": getattr(classification, "representation", None),
        "pdf_creation_method": getattr(classification, "creation_method", None),
        "pdf_representation_confidence": getattr(classification, "confidence", None),
        "pdf_classification_version": getattr(classification, "classifier_version", None),
        "pdf_classification_evidence": list(getattr(classification, "evidence", None) or []),
    }


def _resolve_processed_pages(analysis) -> int | None:
    metrics = getattr(analysis, "pdf_processing_metrics", None)
    if metrics is None:
        return None
    page_count = (
        int(metrics.get("page_count", 0) or 0)
        if isinstance(metrics, dict)
        else int(getattr(metrics, "page_count", 0) or 0)
    )
    return max(1, page_count)


def _apply_ocr_limit_context(
    exc: MaxPagesPerFileExceededError,
    *,
    scanned_likely: bool | None,
    document_preflight_service: DocumentPreflightService,
) -> None:
    if not getattr(exc, "ocr_context", None):
        exc.ocr_context = document_preflight_service.resolve_ocr_limit_context(scanned_likely=scanned_likely)


def _resolve_failed_conversion_code(exc: Exception) -> str:
    metadata = getattr(exc, "_parse_observability", {}) or {}
    if metadata.get("error_subcode") in {"pro_ocr_configuration", "pro_ocr_upload", "pro_ocr_analysis"}:
        return "ocr_service_unavailable"
    if isinstance(exc, FileTooLargeError):
        return "file_too_large"
    if isinstance(exc, MaxPagesPerFileExceededError):
        return "pages_limit_exceeded"
    if isinstance(exc, InvalidUserTokenError):
        return "invalid_identity_context"
    if isinstance(exc, QuotaExceededError):
        return "quota_exceeded"
    if isinstance(exc, UnsupportedFileTypeError):
        return "unsupported_type"
    if isinstance(exc, UnsupportedDocumentContentError):
        return "unsupported_document_type"
    if isinstance(exc, CrossPageTransactionSplitError):
        return "cross_page_transaction_split"
    if isinstance(exc, InvalidFileContentError):
        detail = str(exc).lower()
        if "password" in detail or "senha" in detail:
            return "password_protected_pdf"
        if "text" in detail or "ocr" in detail:
            return "insufficient_text"
        return "invalid_pdf_content"
    detail = str(exc).lower()
    if "password" in detail or "senha" in detail:
        return "password_protected_pdf"
    if "text" in detail or "ocr" in detail:
        return "insufficient_text"
    return "processing_failed"


def _is_canonical_failure_capture_eligible(
    *,
    document: UploadedDocument,
    error_stage: str | None,
) -> bool:
    return document.file_type == "pdf" and str(error_stage or "").strip().casefold() in {"parse", "ocr"}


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
        "corrupt",
        "corrompid",
    )
    return any(marker in normalized for marker in corrupted_markers)


def _safe_record_anonymous_conversion_event(access_control_service: ConversionAccessPort, **kwargs) -> None:
    try:
        access_control_service.record_anonymous_conversion_event(**kwargs)
    except Exception as exc:
        logger.warning(
            "conversion_anonymous_telemetry_persist_failed error_class=%s",
            type(exc).__name__,
        )


def _safe_record_user_conversion(access_control_service: ConversionAccessPort, **kwargs) -> None:
    try:
        access_control_service.record_user_conversion(**kwargs)
    except Exception as exc:
        logger.warning(
            "conversion_user_telemetry_persist_failed error_class=%s",
            type(exc).__name__,
        )


def _log_conversion_failure(
    *,
    identity,
    job_id: str,
    batch_id: str | None,
    event_id: str | None,
    error_code: str,
    error_stage: str | None,
    error_subcode: str | None,
    exception_class: str,
    scanned_likely: bool | None,
    estimated_pages_count: int | None,
    ocr_pages_processed: int,
    duration_ms: int,
    failure_diagnostics: dict[str, str | int | bool | list[str]],
) -> None:
    logger.error(
        (
            "conversion_processing_failed event_id=%s job_id=%s batch_id=%s identity_type=%s "
            "error_code=%s error_stage=%s error_subcode=%s exception_class=%s scanned_likely=%s "
            "estimated_pages_count=%s ocr_pages_processed=%s duration_ms=%s failure_diagnostics=%s"
        ),
        event_id or "",
        job_id,
        batch_id or "",
        getattr(identity, "identity_type", "unknown"),
        error_code,
        error_stage or "",
        error_subcode or "",
        exception_class,
        scanned_likely,
        estimated_pages_count,
        ocr_pages_processed,
        duration_ms,
        json.dumps(failure_diagnostics, ensure_ascii=False),
    )


def _resolve_warning_metrics(analysis) -> tuple[int, int]:
    metrics = getattr(analysis, "pdf_processing_metrics", None)
    if metrics is None:
        return 0, 0
    if isinstance(metrics, dict):
        warning_rows = int(metrics.get("canonical_warning_transactions_count", 0) or 0)
        balance_failed = int(metrics.get("balance_consistency_failed", 0) or 0)
    else:
        warning_rows = int(getattr(metrics, "canonical_warning_transactions_count", 0) or 0)
        balance_failed = int(getattr(metrics, "balance_consistency_failed", 0) or 0)
    return max(0, warning_rows), max(0, balance_failed)


def _resolve_parse_observability_metrics(analysis) -> dict[str, object]:
    metrics = getattr(analysis, "pdf_processing_metrics", None)
    if metrics is None:
        return {
            "layout_inference_name": getattr(analysis, "layout_inference_name", None) or None,
            "layout_inference_confidence": getattr(analysis, "layout_inference_confidence", None),
            "selected_parser": None,
            "parser_selection_reason": None,
            "pdf_page_count": None,
            "extracted_char_count": None,
            "extraction_provider": None,
            "textract_used": 0,
            "textract_attempted": 0,
            "textract_error_type": None,
            "native_text_detected": 0,
            "parser_confidence_band": None,
            "parser_coverage_rate": None,
            "warning_types": [],
        }
    if isinstance(metrics, dict):
        selected_parser = metrics.get("selected_parser")
        parser_selection_reason = metrics.get("parser_selection_reason")
        page_count = metrics.get("page_count")
        extracted_char_count = metrics.get("extracted_char_count")
        extraction_provider = metrics.get("extraction_provider")
        textract_used = metrics.get("textract_used")
        textract_attempted = metrics.get("textract_attempted")
        textract_error_type = metrics.get("textract_error_type")
        native_text_detected = metrics.get("native_text_detected")
        parser_confidence_band = metrics.get("confidence_band")
        warning_types = metrics.get("canonical_warning_types_list")
    else:
        selected_parser = getattr(metrics, "selected_parser", None)
        parser_selection_reason = getattr(metrics, "parser_selection_reason", None)
        page_count = getattr(metrics, "page_count", None)
        extracted_char_count = getattr(metrics, "extracted_char_count", None)
        extraction_provider = getattr(metrics, "extraction_provider", None)
        textract_used = getattr(metrics, "textract_used", None)
        textract_attempted = getattr(metrics, "textract_attempted", None)
        textract_error_type = getattr(metrics, "textract_error_type", None)
        native_text_detected = getattr(metrics, "native_text_detected", None)
        parser_confidence_band = getattr(metrics, "confidence_band", None)
        warning_types = getattr(metrics, "canonical_warning_types_list", None)
    return {
        "layout_inference_name": getattr(analysis, "layout_inference_name", None) or None,
        "layout_inference_confidence": getattr(analysis, "layout_inference_confidence", None),
        "selected_parser": str(selected_parser).strip() if selected_parser is not None else None,
        "parser_selection_reason": str(parser_selection_reason).strip() if parser_selection_reason is not None else None,
        "pdf_page_count": int(page_count) if page_count is not None else None,
        "extracted_char_count": int(extracted_char_count) if extracted_char_count is not None else None,
        "extraction_provider": str(extraction_provider).strip() if extraction_provider is not None else None,
        "textract_used": int(textract_used or 0),
        "textract_attempted": int(textract_attempted or 0),
        "textract_error_type": str(textract_error_type).strip() if textract_error_type is not None else None,
        "native_text_detected": int(native_text_detected or 0),
        "parser_confidence_band": str(parser_confidence_band).strip() if parser_confidence_band else None,
        "parser_coverage_rate": _resolve_selected_parser_coverage(metrics, selected_parser),
        "warning_types": [str(item).strip() for item in warning_types or [] if str(item).strip()]
        if isinstance(warning_types, (list, tuple))
        else [],
    }


def _resolve_selected_parser_coverage(metrics: object, selected_parser: object) -> float | None:
    parser = str(selected_parser or "").strip()
    if not parser:
        return None
    if parser == "grouped":
        count = _metrics_value(metrics, "grouped_transactions_count")
        return 1.0 if count > 0 else None
    candidates = _metrics_value(metrics, f"{parser}_candidates_count")
    transactions = _metrics_value(metrics, f"{parser}_transactions_count")
    if candidates <= 0:
        return None
    return round(max(0.0, min(1.0, transactions / candidates)), 4)


def _metrics_value(metrics: object, key: str) -> int:
    raw = metrics.get(key, 0) if isinstance(metrics, dict) else getattr(metrics, key, 0)
    try:
        return max(0, int(raw or 0))
    except (TypeError, ValueError):
        return 0


def _resolve_effective_ocr_observability(
    *,
    parse_meta: dict[str, object],
    ocr_pages_processed: int,
    default_ocr_engine: str,
) -> tuple[bool, bool, str]:
    textract_used = int(parse_meta.get("textract_used", 0) or 0) > 0
    local_ocr_used = max(0, int(ocr_pages_processed or 0)) > 0
    effective_ocr_used = textract_used or local_ocr_used
    if textract_used:
        provider = str(parse_meta.get("extraction_provider") or "").strip()
        return effective_ocr_used, True, provider or "aws_textract"
    return effective_ocr_used, local_ocr_used, default_ocr_engine


def _diagnostic_identifier(value: object) -> str | None:
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_.:-]{0,127}", value.strip()):
        return value.strip()
    return None


def _record_failure_layout_details(
    diagnostics: dict, *, layout: str | None, parser: str | None, bank_code: object, bank_name: object,
) -> None:
    if not bank_code and isinstance(bank_name, str):
        bank_code = resolve_bank_code_from_name(bank_name)
    if isinstance(bank_code, str) and re.fullmatch(r"[0-9]{3}", bank_code):
        diagnostics["bank_code"] = bank_code
    if not layout:
        return
    try:
        family, _ = layout_family_and_statement_type(layout)
        if family:
            diagnostics["layout_family"] = family
        if not bank_code and not bank_name and parser:
            # A profile identifies its bank, not necessarily the document issuer.
            layout_bank = resolve_bank_code_from_name(resolve_bank_name(layout_inference_name=layout))
            if layout_bank:
                diagnostics["layout_bank_code"] = layout_bank
    except (OSError, ValueError) as exc:
        logger.warning("failure_layout_metadata_unavailable error_class=%s", type(exc).__name__)


def _failure_history_metrics(
    *, runtime: DocumentConversionRuntime, error: Exception, diagnostics: dict,
    estimated_pages: int | None, ocr_context: str,
) -> dict[str, object]:
    # A returned parse takes precedence over later exception hints. Keep the
    # layout/confidence and parser/reason pairs together, never use candidates.
    parsed = runtime.parsed_document
    observed = getattr(error, "_parse_observability", None) or {}
    completed = (parsed.parse_metrics or {}) if parsed else {}
    metrics = {**observed, **completed}
    completed_layout = getattr(error, "_completed_layout", None)
    if parsed and parsed.layout_inference_name:
        layout, confidence = parsed.layout_inference_name, parsed.layout_inference_confidence
    elif completed_layout:
        layout, confidence = completed_layout.layout_name, completed_layout.confidence
    else:
        layout, confidence = observed.get("layout_inference_name"), observed.get("layout_inference_confidence")
    layout = _diagnostic_identifier(layout)
    if not layout or not isinstance(confidence, (float, int)) or isinstance(confidence, bool) or not 0 <= confidence <= 1:
        confidence = None
    selection = completed if completed.get("selected_parser") else observed
    parser = _diagnostic_identifier(selection.get("selected_parser"))
    # Absence means selection alone. Only a returned result or a reader's
    # explicit failure boundary can attest that the selected parser ran.
    if parser and completed.get("selected_parser"):
        diagnostics["parser_completed"] = True
    elif parser and selection.get("parser_completed") in (0, 1):
        diagnostics["parser_completed"] = bool(selection["parser_completed"])
    _record_failure_layout_details(
        diagnostics, layout=layout, parser=parser,
        bank_name=(parsed.bank_name if parsed else None) or metrics.get("bank_name"),
        bank_code=(parsed.bank_code if parsed else None) or metrics.get("bank_code"),
    )

    source = (parsed.source_extraction if parsed else None) or getattr(error, "_ocr_source_extraction", None)
    textract_used = metrics.get("textract_used") in (1, "1") or getattr(source, "provider", None) == "aws_textract"
    textract_attempted = textract_used or metrics.get("textract_attempted") in (1, "1")
    progress = runtime.ocr_pages_processed > 0
    engine = runtime.ocr_engine if progress else None
    if textract_used or (textract_attempted and not progress):
        engine = "aws_textract"
    pages = metrics.get("page_count")
    chars = metrics.get("extracted_char_count")
    return {
        "layout_inference_name": layout,
        "layout_inference_confidence": confidence,
        "selected_parser": parser,
        "parser_selection_reason": _diagnostic_identifier(selection.get("parser_selection_reason")) if parser else None,
        "pdf_page_count": pages if type(pages) is int and pages > 0 else estimated_pages,
        "extracted_char_count": chars if type(chars) is int and chars >= 0 else None,
        "ocr_used": progress or textract_used,
        "ocr_attempted": progress or textract_attempted or bool(ocr_context),
        "ocr_engine": engine,
    }


def _resolve_error_observability(exc: Exception) -> tuple[str | None, str | None, str]:
    exception_class = exc.__class__.__name__
    metadata = getattr(exc, "_parse_observability", {}) or {}
    if metadata.get("error_subcode") in {"pro_ocr_configuration", "pro_ocr_upload", "pro_ocr_analysis"}:
        return "ocr", metadata["error_subcode"], exception_class
    if isinstance(exc, PdfFinancialValidationError):
        return "parse", "financial_validation_failed", exception_class
    if isinstance(exc, OcrFinancialAmbiguityError):
        return "parse", "ocr_financial_ambiguity", exception_class
    if isinstance(exc, FileTooLargeError):
        return "upload_validation", "upload_size_limit_exceeded", exception_class
    if isinstance(exc, MaxPagesPerFileExceededError):
        if getattr(exc, "ocr_context", None):
            return "ocr", "ocr_pages_limit_exceeded", exception_class
        return "upload_validation", "pdf_page_limit_exceeded", exception_class
    if isinstance(exc, UnsupportedDocumentContentError):
        return "parse", "unsupported_document_type", exception_class
    if isinstance(exc, CrossPageTransactionSplitError):
        return "parse", "cross_page_transaction_split", exception_class
    detail = str(exc).lower()
    if "password" in detail or "senha" in detail:
        return "native_pdf_read", "password_protected_pdf", exception_class
    if _is_likely_corrupted_pdf_detail(detail):
        return "native_pdf_read", "corrupted_pdf", exception_class
    if "unsupported table layout" in detail:
        return "parse", "unsupported_table_layout", exception_class
    if "no recognizable transaction row pattern" in detail:
        return "parse", "no_transaction_row_pattern", exception_class
    if "ocr supports files up to" in detail:
        return "ocr", "ocr_file_size_limit", exception_class
    if "ocr is busy" in detail:
        return "ocr", "ocr_busy", exception_class
    if "ocr timeout" in detail:
        return "ocr", "ocr_timeout", exception_class
    if "ocr dependencies" in detail or "tesseract" in detail or "paddleocr" in detail:
        return "ocr", "ocr_dependency_missing", exception_class
    if "text" in detail or "ocr" in detail:
        return "parse", "insufficient_text", exception_class
    return "processing", "processing_failed", exception_class


def _build_failure_diagnostics(exc: Exception) -> dict[str, str | int | bool | list[str]]:
    detail = str(exc or "").strip()
    detail_lower = detail.lower()
    parse_observability = dict(getattr(exc, "_parse_observability", {}) or {})
    missing_signals: list[str] = []
    pdf_structure_read_ok = getattr(exc, "_pdf_structure_read_ok", None)
    native_text_extraction_ok = getattr(exc, "_native_text_extraction_ok", None)
    native_text_error_type = str(getattr(exc, "_native_text_error_type", "") or "").strip()
    pdf_read_ok = (
        bool(pdf_structure_read_ok) and native_text_extraction_ok is not False
        if pdf_structure_read_ok is not None
        else "unable to read pdf bytes" not in detail_lower
    )
    text_extracted = (
        isinstance(exc, UnsupportedDocumentContentError)
        or "text was extracted" in detail_lower
        or "transa" in detail_lower
    )
    if native_text_extraction_ok is False:
        missing_signals.append("native_text_extraction")
    if "no recognizable transaction row pattern" in detail_lower:
        missing_signals.append("transaction_row_pattern")
    if "unsupported table layout" in detail_lower:
        missing_signals.append("supported_table_layout")
    if "text sufficient" in detail_lower or "insufficient text" in detail_lower:
        missing_signals.append("sufficient_text")
    if "ocr timeout" in detail_lower:
        missing_signals.append("ocr_completion")
    if "valor" in detail_lower or "amount" in detail_lower:
        missing_signals.append("amount_pattern")
    if "data" in detail_lower or "date" in detail_lower:
        missing_signals.append("date_pattern")
    parser_metrics: dict[str, int] = {}
    for key in ("inline_candidates", "tabular_candidates", "columnar_candidates", "multiline_candidates"):
        match = re.search(rf"{key}=(\d+)", detail_lower)
        if match:
            parser_metrics[key] = int(match.group(1))
    diagnostics: dict[str, str | int | bool | list[str]] = {
        "pdf_read_ok": pdf_read_ok,
        "text_extracted_likely": text_extracted,
        "missing_signals": sorted(set(missing_signals)),
        "error_detail_excerpt": detail[:240],
    }
    if isinstance(exc, UnsupportedDocumentContentError):
        diagnostics["unsupported_document_type"] = exc.document_type
    if parse_observability.get("unextracted_pages"):
        diagnostics["unextracted_pages"] = str(parse_observability["unextracted_pages"])
    if isinstance(exc, CrossPageTransactionSplitError):
        diagnostics["cross_page_split_kind"] = exc.split_kind
        diagnostics["cross_page_description_page"] = exc.description_page
        diagnostics["cross_page_amount_page"] = exc.amount_page
    if pdf_structure_read_ok is not None:
        diagnostics["pdf_structure_read_ok"] = bool(pdf_structure_read_ok)
    if native_text_extraction_ok is not None:
        diagnostics["native_text_extraction_ok"] = bool(native_text_extraction_ok)
    if native_text_error_type:
        diagnostics["native_text_error_type"] = native_text_error_type
    if parser_metrics:
        diagnostics["inline_candidates"] = parser_metrics.get("inline_candidates", 0)
        diagnostics["tabular_candidates"] = parser_metrics.get("tabular_candidates", 0)
        diagnostics["columnar_candidates"] = parser_metrics.get("columnar_candidates", 0)
        diagnostics["multiline_candidates"] = parser_metrics.get("multiline_candidates", 0)
    for key in ("textract_attempted", "textract_used", "native_text_detected"):
        if key in parse_observability:
            diagnostics[key] = int(parse_observability.get(key) or 0)
    textract_error_type = str(parse_observability.get("textract_error_type") or "").strip()
    if textract_error_type:
        diagnostics["textract_error_type"] = textract_error_type
    for key in ("ocr_provider_error_code", "ocr_provider_operation"):
        value = str(parse_observability.get(key) or "").strip()
        if value:
            diagnostics[key] = value[:100]
    return diagnostics


def _resolve_conversion_type_from_filename(filename: str) -> str:
    extension = Path(filename or "").suffix.lower().strip(".")
    return f"{extension}-conversion" if extension else "pdf-conversion"


def _build_conversion_pipeline_metadata(
    *,
    analysis,
    scanned_likely: bool | None,
    quota_remaining: int,
    ocr_used: bool,
    extractor_used: str | int | float | None,
) -> dict[str, str | int | bool | None]:
    parse_meta = _resolve_parse_observability_metrics(analysis)
    return {
        "page_count": _resolve_processed_pages(analysis),
        "is_scanned": scanned_likely,
        "required_quota": 1,
        "remaining_quota": quota_remaining,
        "extractor_used": str(extractor_used).strip() if extractor_used is not None else None,
        "ocr_used": ocr_used,
        "extractor_provider": parse_meta["extraction_provider"],
    }


def _metrics_get(metrics, key: str, default):
    if metrics is None:
        return default
    if isinstance(metrics, dict):
        return metrics.get(key, default)
    return getattr(metrics, key, default)
