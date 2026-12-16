import logging
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.application.access_control import IdentityContext
from app.application.conversion.conversion_document_store import ConversionDocumentReference
from app.application.conversion.conversion_job import ConversionExecutionHooks, ConversionJob
from app.application.conversion.conversion_pipeline_result import ConversionPipelineStatus
from app.application.conversion.document_conversion_pipeline import (
    DocumentConversionPipeline,
    DocumentConversionRuntime,
)
from app.application.conversion.document_extractor import ExtractedDocument
from app.application.conversion.document_preflight_service import DocumentPreflightResult, DocumentPreflightService
from app.application.conversion.statement_parser import ParsedBankStatement, ParsedTransaction
from app.application.conversion.uploaded_document import UploadedDocument, UploadedDocumentStage
from app.application.conversion_pipeline import ConversionPipelineResult, OperationalPipelineSummary
from app.application.conversion_quality import sanitize_failure_diagnostics
from app.application.document_extraction_models import ExtractedLine
from app.application.document_type_classifier import FISCAL_INVOICE, DocumentTypeClassification
from app.application.errors import (
    InvalidFileContentError,
    MaxPagesPerFileExceededError,
    PdfFinancialValidationError,
    QuotaExceededError,
    UnsupportedDocumentContentError,
)
from app.application.models import AnalysisData, NormalizedTransaction, TransactionRow
from app.application.parsers.service import ParsedDocument
from app.application.pdf_representation_classifier import PdfRepresentationClassification


def test_conversion_type_describes_processing_not_assumed_download_format() -> None:
    from app.application.conversion.document_conversion_pipeline import _resolve_conversion_type_from_filename

    assert _resolve_conversion_type_from_filename("extrato.pdf") == "pdf-conversion"
    assert _resolve_conversion_type_from_filename("extrato.xlsx") == "xlsx-conversion"


class FakeAccessControlService:
    def __init__(self) -> None:
        self.identity = SimpleNamespace(
            identity_type="user",
            identity_id="user_123",
            quota_limit=10,
            quota_mode="conversion",
            max_upload_size_bytes=1024 * 1024,
            max_pages_per_file=50,
            max_pages_per_file_ocr=10,
        )
        self.recorded_user_conversions: list[dict[str, object]] = []
        self.consumed_units: list[int] = []

    def resolve_identity(self, *, anonymous_fingerprint: str | None, user_token: str | None):
        _ = anonymous_fingerprint
        assert user_token == "user-token"
        return self.identity

    def assert_upload_size(self, data: bytes, *, max_upload_size_bytes: int) -> None:
        assert len(data) <= max_upload_size_bytes

    def ensure_quota_available(self, identity, *, required_units: int = 1) -> None:
        assert identity is self.identity
        assert required_units == 1

    def consume_quota(self, identity, *, consumed_units: int = 1, idempotency_key: str | None = None) -> int:
        assert identity is self.identity
        assert idempotency_key is not None
        self.consumed_units.append(consumed_units)
        return 9

    def record_user_conversion(self, **kwargs) -> None:
        self.recorded_user_conversions.append(kwargs)


class FakeAnonymousAccessControlService(FakeAccessControlService):
    def __init__(self) -> None:
        super().__init__()
        self.identity = SimpleNamespace(
            identity_type="anonymous",
            identity_id="anon_free_123",
            quota_limit=3,
            quota_mode="conversion",
            max_upload_size_bytes=1024 * 1024,
            max_pages_per_file=50,
            max_pages_per_file_ocr=10,
        )
        self.recorded_anonymous_conversions: list[dict[str, object]] = []

    def resolve_identity(self, *, anonymous_fingerprint: str | None, user_token: str | None):
        assert anonymous_fingerprint == "free-browser"
        assert not user_token
        return self.identity

    def record_anonymous_conversion_event(self, **kwargs) -> None:
        self.recorded_anonymous_conversions.append(kwargs)


class FakeReportService:
    def __init__(self) -> None:
        self.owners: list[tuple[str, str, str]] = []

    def set_convert_owner(self, analysis_id: str, identity_type: str, identity_id: str) -> None:
        self.owners.append((analysis_id, identity_type, identity_id))


class FakeAnalysisRepository:
    def __init__(self) -> None:
        self.saved_analysis: AnalysisData | None = None

    def save_analysis(self, data: AnalysisData) -> str:
        self.saved_analysis = data
        return "2026-06-19T12:00:00+00:00"


class FakeProcessingPipeline:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def run_parsed_document(
        self,
        *,
        document,
        parsed_document,
        analysis_id: str,
        parse_ms: float,
    ) -> ConversionPipelineResult:
        self.calls.append(
            {
                "document": document,
                "parsed_document": parsed_document,
                "analysis_id": analysis_id,
                "parse_ms": parse_ms,
            }
        )
        analysis_data = AnalysisData(
            analysis_id=analysis_id,
            file_type="pdf",
            upload_filename=document.filename,
            semantic_type="bank_statement",
            semantic_confidence=0.98,
            semantic_evidence=["csv"],
            document_type="bank_statement",
            document_type_confidence=0.96,
            document_type_evidence=["statement_title", "statement_balance"],
            document_classification_version="2026-10-10.1",
            transactions_total=1,
            total_inflows=150.0,
            total_outflows=0.0,
            net_total=150.0,
            preview_transactions=[
                TransactionRow(
                    date="2026-06-18",
                    description="PIX RECEBIDO",
                    amount=150.0,
                    category="Outros",
                    reconciliation_status="unmatched",
                )
            ],
            report_transactions=[
                TransactionRow(
                    date="2026-06-18",
                    description="PIX RECEBIDO",
                    amount=150.0,
                    category="Outros",
                    reconciliation_status="unmatched",
                )
            ],
            updated_at="2026-06-18T15:00:00+00:00",
            bank_name="Itau",
            bank_code="341",
            pdf_processing_metrics={
                "total_ms": 12.4,
                "parse_ms": 4.2,
                "classify_ms": 1.3,
                "normalize_ms": 0.8,
                "reconcile_ms": 0.9,
                "page_count": 1,
                "extracted_char_count": 220,
                "flattened_line_count": 10,
                "grouped_transactions_count": 1,
                "inline_candidates_count": 1,
                "inline_transactions_count": 1,
                "selected_parser": "grouped",
                "export_recommendation": "review_recommended",
                "export_recommendation_reason": "low_confidence_band",
            },
        )
        return ConversionPipelineResult(
            analysis_data=analysis_data,
            document=document,
            parsed_document=SimpleNamespace(),
            classification=SimpleNamespace(),
            operational_summary=OperationalPipelineSummary(
                total_volume=150.0,
                inflow_count=1,
                outflow_count=0,
                reconciled_entries=0,
                unmatched_entries=1,
            ),
            top_expenses_rows=[
                NormalizedTransaction(
                    date="2026-06-18",
                    description="PIX RECEBIDO",
                    amount=150.0,
                    type="credit",
                )
            ],
            parse_ms=4.2,
        )


class FailingClassifiedProcessingPipeline:
    def run_parsed_document(self, **_kwargs):
        exc = InvalidFileContentError("Unsupported fiscal document")
        exc._document_type_classification = SimpleNamespace(
            document_type="fiscal_invoice",
            confidence=0.93,
            evidence=["nfe_danfe", "nfe_access_key"],
            classifier_version="2026-10-10.1",
        )
        raise exc


class RejectingClassifiedProcessingPipeline:
    def run_parsed_document(self, **_kwargs):
        exc = UnsupportedDocumentContentError(
            document_type="fiscal_invoice",
            message="Documento fiscal não suportado para conversão em OFX.",
        )
        exc._document_type_classification = SimpleNamespace(
            document_type="fiscal_invoice",
            confidence=0.93,
            evidence=["nfe_danfe", "nfe_access_key"],
            classifier_version="2026-10-10.1",
        )
        raise exc


class FakeDocumentExtractor:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def extract(
        self,
        *,
        document,
        on_ocr_progress=None,
        max_ocr_pages: int | None = None,
        pdf_parser=None,
    ) -> ExtractedDocument:
        self.calls.append(
            {
                "document": document,
                "on_ocr_progress": on_ocr_progress,
                "max_ocr_pages": max_ocr_pages,
                "pdf_parser": pdf_parser,
            }
        )
        return ExtractedDocument(
            source_document=document,
            extracted_text="2026-06-18 PIX RECEBIDO 150,00",
            source_page_texts=("2026-06-18 PIX RECEBIDO 150,00",),
            metadata={
                "legacy_parsed_document": ParsedDocument(
                    file_type=document.file_type,
                    transactions=[
                        NormalizedTransaction(
                            date="2026-06-18",
                            description="PIX RECEBIDO",
                            amount=150.0,
                            type="credit",
                        )
                    ],
                    extracted_text="2026-06-18 PIX RECEBIDO 150,00",
                    source_page_texts=("2026-06-18 PIX RECEBIDO 150,00",),
                    source_layout_lines=((ExtractedLine(
                        id="line-1", page_number=1, line_index=1,
                        text="PIX RECEBIDO", bbox={"left": 0.12, "top": 0.2, "width": 0.3, "height": 0.03},
                    ),),),
                    parse_metrics={"page_count": 1, "selected_parser": "grouped"},
                )
            },
        )


class FakeOcrDocumentExtractor(FakeDocumentExtractor):
    def extract(self, **kwargs) -> ExtractedDocument:
        result = super().extract(**kwargs)
        on_ocr_progress = kwargs.get("on_ocr_progress")
        assert on_ocr_progress is not None
        on_ocr_progress(1, 1)
        return result


class FakeStatementParser:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def parse(self, *, extracted_document: ExtractedDocument) -> ParsedBankStatement:
        self.calls.append({"extracted_document": extracted_document})
        return ParsedBankStatement(
            file_type=extracted_document.source_document.file_type,
            transactions=[
                ParsedTransaction(
                    date="2026-06-18",
                    description="PIX RECEBIDO",
                    amount=150.0,
                    type="credit",
                )
            ],
            extracted_document=extracted_document,
            extracted_text=extracted_document.extracted_text,
            source_page_texts=extracted_document.source_page_texts,
            metadata=dict(extracted_document.metadata or {}),
        )


class RecordingDocumentPreflightService(DocumentPreflightService):
    def __init__(self) -> None:
        self.inspections: list[tuple[str, bytes]] = []

    def inspect_raw_bytes(self, *, filename: str, raw_bytes: bytes) -> DocumentPreflightResult:
        self.inspections.append((filename, raw_bytes))
        return DocumentPreflightResult(scanned_likely=True, estimated_pages_count=4)


class RecordingCanonicalLayoutCapture:
    def __init__(self, *, fail: bool = False, failure_capture_enabled: bool = False) -> None:
        self.fail = fail
        self.failure_capture_enabled = failure_capture_enabled
        self.calls: list[dict[str, object]] = []

    def capture(self, *, document, **quality_values):
        self.calls.append({"document": document, **quality_values})
        if self.fail:
            raise RuntimeError("capture must not fail conversion")
        return SimpleNamespace(status="stored", reason=None)


class RecordingAIRecoveryDispatcher:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[dict[str, object]] = []
        self.failure_calls: list[dict[str, object]] = []

    def dispatch(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("shadow dispatch must not fail conversion")
        return SimpleNamespace(status="queued", reason="eligible", idempotency_key="a" * 64)

    def dispatch_failure(self, **kwargs):
        self.failure_calls.append(kwargs)
        if self.fail:
            raise RuntimeError("shadow dispatch must not fail conversion")
        return SimpleNamespace(status="stored", reason="bedrock_disabled", idempotency_key="b" * 64)


class FailingDocumentExtractor:
    def extract(self, **_kwargs) -> ExtractedDocument:
        raise InvalidFileContentError(
            "No recognizable transaction row pattern. missing_signals=transaction_row_pattern"
        )


def test_conversion_job_captures_preflight_flags() -> None:
    staged_path = Path(__file__).parent / "fixtures" / "document_conversion_pipeline_statement.csv"
    document = UploadedDocument.from_staged_upload(
        filename="statement.pdf",
        staged_upload=UploadedDocumentStage(
            path=staged_path,
            size_bytes=staged_path.stat().st_size,
            sha256_hex="abc123",
        ),
    )
    request = ConversionJob.create(
        document=ConversionDocumentReference.from_document(
            document,
            storage_key="doc_1234567890abcdef12345678",
        ),
        identity=IdentityContext(identity_type="user", identity_id="usr_123", quota_limit=10),
        scanned_likely=True,
        estimated_pages_count=4,
    )

    assert request.document.filename == "statement.pdf"
    assert request.preflight_result == DocumentPreflightResult(
        scanned_likely=True,
        estimated_pages_count=4,
    )


def test_document_conversion_runtime_tracks_ocr_progress_and_forwards_callback() -> None:
    staged_path = Path(__file__).parent / "fixtures" / "document_conversion_pipeline_statement.csv"
    observed_progress: list[tuple[int, int]] = []
    document = UploadedDocument.from_staged_upload(
        filename="statement.pdf",
        staged_upload=UploadedDocumentStage(
            path=staged_path,
            size_bytes=staged_path.stat().st_size,
            sha256_hex="abc123",
        ),
    )
    request = ConversionJob.create(
        document=ConversionDocumentReference.from_document(
            document,
            storage_key="doc_1234567890abcdef12345678",
        ),
        identity=IdentityContext(identity_type="user", identity_id="usr_123", quota_limit=10),
        scanned_likely=True,
        estimated_pages_count=3,
    )

    runtime = DocumentConversionRuntime.from_job(request)
    callback = runtime.build_ocr_progress_callback(
        job=request,
        hooks=ConversionExecutionHooks(
            on_ocr_progress=lambda current_page, total_page_count: observed_progress.append(
                (current_page, total_page_count)
            )
        ),
    )
    callback(2, 3)
    callback(1, 3)

    assert runtime.ocr_pages_processed == 2
    assert observed_progress == [(2, 3), (1, 3)]


def test_document_conversion_pipeline_uses_processing_pipeline_when_available() -> None:
    staged_path = Path(__file__).parent / "fixtures" / "document_conversion_pipeline_statement.csv"
    access_control_service = FakeAccessControlService()
    report_service = FakeReportService()
    analysis_repository = FakeAnalysisRepository()
    processing_pipeline = FakeProcessingPipeline()
    document_extractor = FakeDocumentExtractor()
    statement_parser = FakeStatementParser()
    pipeline = DocumentConversionPipeline(
        report_service=report_service,
        access_control_service=access_control_service,
        processing_pipeline=processing_pipeline,
        analysis_repository=analysis_repository,
        document_extractor=document_extractor,
        statement_parser=statement_parser,
    )

    response = pipeline.run(
        document=UploadedDocument.from_staged_upload(
            filename="statement.csv",
            staged_upload=UploadedDocumentStage(
                path=staged_path,
                size_bytes=staged_path.stat().st_size,
                sha256_hex="abc123",
            ),
        ),
        anonymous_fingerprint=None,
        user_token="user-token",
        authorization=None,
        access_cookie_token=None,
        scanned_likely=False,
        estimated_pages_count=None,
    )

    assert len(document_extractor.calls) == 1
    assert document_extractor.calls[0]["document"].filename == "statement.csv"
    assert len(statement_parser.calls) == 1
    assert len(processing_pipeline.calls) == 1
    assert processing_pipeline.calls[0]["document"].filename == "statement.csv"
    assert processing_pipeline.calls[0]["parsed_document"].file_type == "csv"
    assert response.status == ConversionPipelineStatus.COMPLETED
    assert response.payload is not None
    assert analysis_repository.saved_analysis is not None
    assert analysis_repository.saved_analysis.analysis_id == response.payload["processing_id"]
    assert response.payload["analysis"]["analysis_id"] == response.payload["processing_id"]
    assert response.payload["identity_type"] == "user"
    assert response.payload["quota_remaining"] == 9
    assert response.metadata is not None
    assert response.metadata["remaining_quota"] == 9
    assert response.metadata["page_count"] == 1
    assert report_service.owners == [(response.payload["processing_id"], "user", "user_123")]
    assert access_control_service.consumed_units == [1]
    persisted = access_control_service.recorded_user_conversions[-1]
    assert persisted["document_type"] == "bank_statement"
    assert persisted["document_type_confidence"] == 0.96
    assert persisted["document_classification_version"] == "2026-10-10.1"
    assert persisted["document_processing_decision"] == "accepted"
    assert persisted["document_classification_evidence"] == ["statement_title", "statement_balance"]


def test_non_clean_pdf_is_forwarded_to_best_effort_canonical_capture(caplog) -> None:
    staged_path = Path(__file__).parent / "fixtures" / "document_conversion_pipeline_statement.csv"
    capture = RecordingCanonicalLayoutCapture()
    ai_dispatch = RecordingAIRecoveryDispatcher()
    caplog.set_level(logging.INFO, logger="app.application.conversion.document_conversion_pipeline")
    pdf_classification = PdfRepresentationClassification(
        representation="vector_outlines",
        creation_method="virtual_print",
        confidence=0.99,
        evidence=("native_text_absent", "dense_vector_paths"),
        requires_visual_extraction=True,
    )
    pipeline = DocumentConversionPipeline(
        report_service=FakeReportService(),
        access_control_service=FakeAccessControlService(),
        processing_pipeline=FakeProcessingPipeline(),
        analysis_repository=FakeAnalysisRepository(),
        document_extractor=FakeDocumentExtractor(),
        statement_parser=FakeStatementParser(),
        canonical_layout_capture_service=capture,
        ai_recovery_dispatcher=ai_dispatch,
        pdf_representation_classifier=lambda _raw_bytes: pdf_classification,
    )

    response = pipeline.run(
        document=UploadedDocument.from_staged_upload(
            filename="statement.pdf",
            staged_upload=UploadedDocumentStage(
                path=staged_path,
                size_bytes=staged_path.stat().st_size,
                sha256_hex="abc123",
            ),
        ),
        anonymous_fingerprint=None,
        user_token="user-token",
        authorization=None,
        access_cookie_token=None,
        scanned_likely=False,
        estimated_pages_count=1,
    )

    assert response.status == ConversionPipelineStatus.COMPLETED
    assert len(capture.calls) == 1
    assert capture.calls[0]["document"].filename == "statement.pdf"
    assert capture.calls[0]["status"] == "Sucesso"
    assert capture.calls[0]["layout_name"] is None
    assert capture.calls[0]["selected_parser"] == "grouped"
    assert capture.calls[0]["bank_name"] == "Itau"
    assert capture.calls[0]["bank_code"] == "341"
    assert capture.calls[0]["page_texts"] == ("2026-06-18 PIX RECEBIDO 150,00",)
    assert capture.calls[0]["page_text_source"] == "parser"
    assert capture.calls[0]["source_layout_lines"][0][0].bbox["left"] == 0.12
    assert "identity" not in capture.calls[0]
    assert pipeline.access_control_service.recorded_user_conversions[-1]["canonical_capture_status"] == "stored"
    assert pipeline.access_control_service.recorded_user_conversions[-1]["statement_period"] == {
        "start_date": "2026-06-18", "end_date": "2026-06-18", "basis": "movement_dates",
    }
    assert pipeline.access_control_service.recorded_user_conversions[-1]["canonical_capture_reason"] is None
    assert "canonical_layout_capture_result status=stored reason= storage=s3 sse=AES256" in caplog.text
    assert len(ai_dispatch.calls) == 1
    assert ai_dispatch.calls[0]["document"].raw_bytes == staged_path.read_bytes()
    assert ai_dispatch.calls[0]["page_texts"] == ("2026-06-18 PIX RECEBIDO 150,00",)
    assert ai_dispatch.calls[0]["pdf_representation_classification"] == pdf_classification
    processing, persisted = pipeline.access_control_service.recorded_user_conversions
    for event in (processing, persisted):
        assert event["pdf_representation"] == "vector_outlines"
        assert event["pdf_creation_method"] == "virtual_print"
        assert event["pdf_representation_confidence"] == 0.99
        assert event["pdf_classification_version"] == pdf_classification.classifier_version
        assert event["pdf_classification_evidence"] == ["native_text_absent", "dense_vector_paths"]
    assert "ai_recovery_dispatch_result status=queued reason=eligible" in caplog.text


def test_failed_conversion_persists_document_type_classification() -> None:
    staged_path = Path(__file__).parent / "fixtures" / "document_conversion_pipeline_statement.csv"
    access_control_service = FakeAccessControlService()
    pdf_classification = PdfRepresentationClassification(
        representation="raster_images",
        creation_method="scanner",
        confidence=0.97,
        evidence=("native_text_absent", "full_page_raster_present"),
        requires_visual_extraction=True,
    )
    pipeline = DocumentConversionPipeline(
        report_service=FakeReportService(),
        access_control_service=access_control_service,
        processing_pipeline=FailingClassifiedProcessingPipeline(),
        analysis_repository=FakeAnalysisRepository(),
        document_extractor=FakeDocumentExtractor(),
        statement_parser=FakeStatementParser(),
        pdf_representation_classifier=lambda _raw_bytes: pdf_classification,
    )

    with pytest.raises(InvalidFileContentError, match="Unsupported fiscal document"):
        pipeline.run(
            document=UploadedDocument.from_staged_upload(
                filename="invoice.pdf",
                staged_upload=UploadedDocumentStage(
                    path=staged_path,
                    size_bytes=staged_path.stat().st_size,
                    sha256_hex="abc123",
                ),
            ),
            anonymous_fingerprint=None,
            user_token="user-token",
            authorization=None,
            access_cookie_token=None,
            scanned_likely=False,
            estimated_pages_count=1,
        )

    recorded = access_control_service.recorded_user_conversions[-1]
    assert recorded["selected_parser"] == "grouped"
    assert recorded["failure_diagnostics"]["parser_completed"] is True
    assert recorded["status"] == "Falha"
    assert recorded["document_type"] == "fiscal_invoice"
    assert recorded["document_type_confidence"] == 0.93
    assert recorded["document_classification_version"] == "2026-10-10.1"
    assert recorded["document_processing_decision"] == "failed"
    assert recorded["document_classification_evidence"] == ["nfe_danfe", "nfe_access_key"]
    assert recorded["pdf_representation"] == "raster_images"
    assert recorded["pdf_creation_method"] == "scanner"
    assert recorded["pdf_representation_confidence"] == 0.97
    assert recorded["pdf_classification_version"] == pdf_classification.classifier_version


def test_rejected_document_is_forwarded_to_recovery_with_classification_metadata() -> None:
    staged_path = Path(__file__).parent / "fixtures" / "document_conversion_pipeline_statement.csv"
    access_control_service = FakeAccessControlService()
    ai_dispatch = RecordingAIRecoveryDispatcher()
    pipeline = DocumentConversionPipeline(
        report_service=FakeReportService(),
        access_control_service=access_control_service,
        processing_pipeline=RejectingClassifiedProcessingPipeline(),
        analysis_repository=FakeAnalysisRepository(),
        document_extractor=FakeDocumentExtractor(),
        statement_parser=FakeStatementParser(),
        ai_recovery_dispatcher=ai_dispatch,
    )

    with pytest.raises(UnsupportedDocumentContentError):
        pipeline.run(
            document=UploadedDocument.from_staged_upload(
                filename="invoice.pdf",
                staged_upload=UploadedDocumentStage(
                    path=staged_path,
                    size_bytes=staged_path.stat().st_size,
                    sha256_hex="abc123",
                ),
            ),
            anonymous_fingerprint=None,
            user_token="user-token",
            authorization=None,
            access_cookie_token=None,
            scanned_likely=False,
            estimated_pages_count=1,
        )

    call = ai_dispatch.failure_calls[0]
    classification = call["document_classification"]
    assert classification.document_type == "fiscal_invoice"
    assert classification.confidence == 0.93
    assert call["document_processing_decision"] == "rejected"
    assert call["error_subcode"] == "unsupported_document_type"


def test_high_confidence_nfe_is_rejected_before_document_extraction(monkeypatch) -> None:
    staged_path = Path(__file__).parent / "fixtures" / "document_conversion_pipeline_statement.csv"
    access_control_service = FakeAccessControlService()
    extractor = FakeDocumentExtractor()
    ai_dispatch = RecordingAIRecoveryDispatcher()
    classification = DocumentTypeClassification(
        document_type=FISCAL_INVOICE,
        confidence=0.93,
        evidence=["nfe_danfe", "nfe_access_key", "nfe_parties"],
    )
    monkeypatch.setattr(
        "app.application.conversion.document_conversion_pipeline.classify_document_type",
        lambda **_kwargs: classification,
    )
    pipeline = DocumentConversionPipeline(
        report_service=FakeReportService(),
        access_control_service=access_control_service,
        processing_pipeline=FakeProcessingPipeline(),
        analysis_repository=FakeAnalysisRepository(),
        document_extractor=extractor,
        statement_parser=FakeStatementParser(),
        ai_recovery_dispatcher=ai_dispatch,
    )

    with pytest.raises(UnsupportedDocumentContentError):
        pipeline.run(
            document=UploadedDocument.from_staged_upload(
                filename="nfe.pdf",
                staged_upload=UploadedDocumentStage(
                    path=staged_path,
                    size_bytes=staged_path.stat().st_size,
                    sha256_hex="abc123",
                ),
            ),
            anonymous_fingerprint=None,
            user_token="user-token",
            authorization=None,
            access_cookie_token=None,
            scanned_likely=False,
            estimated_pages_count=1,
        )

    assert extractor.calls == []
    assert access_control_service.consumed_units == []
    recorded = access_control_service.recorded_user_conversions[-1]
    assert recorded["document_type"] == FISCAL_INVOICE
    assert recorded["document_processing_decision"] == "rejected"
    assert ai_dispatch.failure_calls[0]["document_classification"] == classification


def test_ai_recovery_dispatch_failure_does_not_fail_conversion(caplog) -> None:
    staged_path = Path(__file__).parent / "fixtures" / "document_conversion_pipeline_statement.csv"
    caplog.set_level(logging.WARNING, logger="app.application.conversion.document_conversion_pipeline")
    pipeline = DocumentConversionPipeline(
        report_service=FakeReportService(),
        access_control_service=FakeAccessControlService(),
        processing_pipeline=FakeProcessingPipeline(),
        analysis_repository=FakeAnalysisRepository(),
        document_extractor=FakeDocumentExtractor(),
        statement_parser=FakeStatementParser(),
        ai_recovery_dispatcher=RecordingAIRecoveryDispatcher(fail=True),
    )

    response = pipeline.run(
        document=UploadedDocument.from_staged_upload(
            filename="statement.pdf",
            staged_upload=UploadedDocumentStage(
                path=staged_path,
                size_bytes=staged_path.stat().st_size,
                sha256_hex="abc123",
            ),
        ),
        anonymous_fingerprint=None,
        user_token="user-token",
        authorization=None,
        access_cookie_token=None,
        scanned_likely=False,
        estimated_pages_count=1,
    )

    assert response.status == ConversionPipelineStatus.COMPLETED
    assert "ai_recovery_dispatch_failed error_type=RuntimeError" in caplog.text


def test_ocr_page_texts_are_forwarded_to_canonical_capture_with_ocr_source() -> None:
    staged_path = Path(__file__).parent / "fixtures" / "document_conversion_pipeline_statement.csv"
    capture = RecordingCanonicalLayoutCapture()
    pipeline = DocumentConversionPipeline(
        report_service=FakeReportService(),
        access_control_service=FakeAccessControlService(),
        processing_pipeline=FakeProcessingPipeline(),
        analysis_repository=FakeAnalysisRepository(),
        document_extractor=FakeOcrDocumentExtractor(),
        statement_parser=FakeStatementParser(),
        canonical_layout_capture_service=capture,
    )

    response = pipeline.run(
        document=UploadedDocument.from_staged_upload(
            filename="scanned-statement.pdf",
            staged_upload=UploadedDocumentStage(
                path=staged_path,
                size_bytes=staged_path.stat().st_size,
                sha256_hex="abc123",
            ),
        ),
        anonymous_fingerprint=None,
        user_token="user-token",
        authorization=None,
        access_cookie_token=None,
        scanned_likely=True,
        estimated_pages_count=1,
    )

    assert response.status == ConversionPipelineStatus.COMPLETED
    assert capture.calls[0]["page_texts"] == ("2026-06-18 PIX RECEBIDO 150,00",)
    assert capture.calls[0]["page_text_source"] == "ocr"


def test_free_inline_conversion_persists_canonical_capture_result() -> None:
    staged_path = Path(__file__).parent / "fixtures" / "document_conversion_pipeline_statement.csv"
    capture = RecordingCanonicalLayoutCapture()
    access_control_service = FakeAnonymousAccessControlService()
    pipeline = DocumentConversionPipeline(
        report_service=FakeReportService(),
        access_control_service=access_control_service,
        processing_pipeline=FakeProcessingPipeline(),
        analysis_repository=FakeAnalysisRepository(),
        document_extractor=FakeDocumentExtractor(),
        statement_parser=FakeStatementParser(),
        canonical_layout_capture_service=capture,
    )

    response = pipeline.run(
        document=UploadedDocument.from_staged_upload(
            filename="free-statement.pdf",
            staged_upload=UploadedDocumentStage(
                path=staged_path,
                size_bytes=staged_path.stat().st_size,
                sha256_hex="abc123",
            ),
        ),
        anonymous_fingerprint="free-browser",
        user_token=None,
        authorization=None,
        access_cookie_token=None,
        scanned_likely=False,
        estimated_pages_count=1,
    )

    assert response.status == ConversionPipelineStatus.COMPLETED
    assert len(capture.calls) == 1
    assert len(access_control_service.recorded_anonymous_conversions) == 2
    recorded = access_control_service.recorded_anonymous_conversions[-1]
    assert recorded["canonical_capture_status"] == "stored"
    assert recorded["canonical_capture_reason"] is None


def test_canonical_capture_exception_does_not_fail_conversion() -> None:
    staged_path = Path(__file__).parent / "fixtures" / "document_conversion_pipeline_statement.csv"
    access_control_service = FakeAccessControlService()
    pipeline = DocumentConversionPipeline(
        report_service=FakeReportService(),
        access_control_service=access_control_service,
        processing_pipeline=FakeProcessingPipeline(),
        analysis_repository=FakeAnalysisRepository(),
        document_extractor=FakeDocumentExtractor(),
        statement_parser=FakeStatementParser(),
        canonical_layout_capture_service=RecordingCanonicalLayoutCapture(fail=True),
    )

    response = pipeline.run(
        document=UploadedDocument.from_staged_upload(
            filename="statement.pdf",
            staged_upload=UploadedDocumentStage(
                path=staged_path,
                size_bytes=staged_path.stat().st_size,
                sha256_hex="abc123",
            ),
        ),
        anonymous_fingerprint=None,
        user_token="user-token",
        authorization=None,
        access_cookie_token=None,
        scanned_likely=False,
        estimated_pages_count=1,
    )

    assert response.status == ConversionPipelineStatus.COMPLETED
    assert access_control_service.recorded_user_conversions[-1]["canonical_capture_status"] == "boundary_failed"
    assert access_control_service.recorded_user_conversions[-1]["canonical_capture_reason"] == "RuntimeError"


def test_parser_failure_without_observability_is_forwarded_to_canonical_capture() -> None:
    staged_path = Path(__file__).parent / "fixtures" / "document_conversion_pipeline_statement.csv"
    capture = RecordingCanonicalLayoutCapture(failure_capture_enabled=True)
    access_control_service = FakeAccessControlService()
    pipeline = DocumentConversionPipeline(
        report_service=FakeReportService(),
        access_control_service=access_control_service,
        processing_pipeline=FakeProcessingPipeline(),
        analysis_repository=FakeAnalysisRepository(),
        document_extractor=FailingDocumentExtractor(),
        statement_parser=FakeStatementParser(),
        canonical_layout_capture_service=capture,
    )

    with pytest.raises(InvalidFileContentError, match="No recognizable transaction row pattern"):
        pipeline.run(
            document=UploadedDocument.from_staged_upload(
                filename="statement.pdf",
                staged_upload=UploadedDocumentStage(
                    path=staged_path,
                    size_bytes=staged_path.stat().st_size,
                    sha256_hex="abc123",
                ),
            ),
            anonymous_fingerprint=None,
            user_token="user-token",
            authorization=None,
            access_cookie_token=None,
            scanned_likely=False,
            estimated_pages_count=1,
        )

    assert len(capture.calls) == 1
    assert capture.calls[0]["status"] == "Falha"
    assert capture.calls[0]["transactions_count"] == 0
    assert capture.calls[0]["layout_name"] is None
    assert capture.calls[0]["selected_parser"] is None
    recorded = access_control_service.recorded_user_conversions[-1]
    assert recorded["canonical_capture_status"] == "stored"
    assert recorded["canonical_capture_reason"] is None


def _record_failure(monkeypatch, metadata, *, product="free", anonymous=False, pages=1,
                    detail="Unsupported table layout", error=None):
    access = FakeAnonymousAccessControlService() if anonymous else FakeAccessControlService()
    access.identity.batch_conversion_enabled = product == "pro"
    document = UploadedDocument(filename="synthetic.pdf", raw_bytes=b"%PDF synthetic", file_type="pdf")
    job = ConversionJob.create(
        document=ConversionDocumentReference.from_document(document, storage_key="synthetic"),
        identity=access.identity, product=product, ocr_mode="pro" if product == "pro" else "standard",
        scanned_likely=False, estimated_pages_count=pages,
    )
    failure = error or InvalidFileContentError(detail)
    if metadata is not None:
        failure._parse_observability = metadata
    capture = RecordingCanonicalLayoutCapture()
    recovery = RecordingAIRecoveryDispatcher()
    attempts = []

    def extract(**kwargs):
        attempts.append(kwargs)
        raise failure

    monkeypatch.setattr("app.application.conversion.document_conversion_pipeline.classify_document_type",
                        lambda **kwargs: DocumentTypeClassification("bank_statement", .96))
    pipeline = DocumentConversionPipeline(
        report_service=FakeReportService(), access_control_service=access,
        processing_pipeline=FakeProcessingPipeline(), analysis_repository=FakeAnalysisRepository(),
        document_extractor=SimpleNamespace(extract=extract), canonical_layout_capture_service=capture,
        ai_recovery_dispatcher=recovery, pdf_representation_classifier=lambda _: SimpleNamespace(
            representation="raster_images", creation_method="scanner", confidence=.97, classifier_version="pdf_v1"),
    )
    with pytest.raises((InvalidFileContentError, MaxPagesPerFileExceededError)):
        pipeline.run_job(job=job, document=document, hooks=ConversionExecutionHooks())
    assert len(attempts) == 1 and len(recovery.failure_calls) == 1
    assert ("pdf_parser" in attempts[0]) == (product == "pro")
    records = access.recorded_anonymous_conversions if anonymous else access.recorded_user_conversions
    return records[-1], capture.calls, recovery.failure_calls[0]


@pytest.mark.parametrize("product, anonymous", [("free", True), ("free", False), ("pro", False)])
def test_failed_parser_history_keeps_selected_layout_and_ocr(monkeypatch, product, anonymous):
    layout = "bradesco_empresas_negocios_extrato_lancamentos_v1"
    metadata = dict(layout_inference_name=layout, layout_inference_confidence=.99, selected_parser="tabular",
                    parser_selection_reason="header_match", textract_attempted=1, textract_used=1,
                    extraction_provider="aws_textract", page_count=2, candidate_layout="weaker_guess",
                    account_number="private", raw_text="private")
    row, captures, recovery = _record_failure(monkeypatch, metadata, product=product, anonymous=anonymous)
    assert len(captures) == 1 and recovery["parse_observability"] == metadata
    assert row["layout_inference_name"] == layout and row["layout_inference_confidence"] == .99
    assert row["selected_parser"] == "tabular" and row["parser_selection_reason"] == "header_match"
    assert row["pdf_page_count"] == 2
    assert row["ocr_attempted"] and row["ocr_used"] and row["ocr_engine"] == "aws_textract"
    assert row["ocr_pages_processed"] == 0
    assert row["pdf_representation"] == "raster_images"
    assert (row["status"], row["error_stage"], row["error_subcode"]) == ("Falha", "parse", "unsupported_table_layout")
    assert row["document_processing_decision"] == "failed"
    diagnostics = sanitize_failure_diagnostics(row["failure_diagnostics"])
    assert "parser_completed" not in diagnostics
    assert diagnostics["layout_family"] == "bradesco_empresas_negocios_extrato_lancamentos"
    assert diagnostics["layout_bank_code"] == "237" and "bank_code" not in diagnostics
    assert "private" not in str(row)


def test_controlled_ocr_parser_ran_and_failed_before_returning(monkeypatch):
    from app.application.pdf_parser import _parse_textract_text_pages
    from tests.test_final_recovery_ocr import sicredi

    source = sicredi()
    lines = [replace(line, text="49.901,00") if line.text == "49.900,00" else line for line in source.pages[0].lines]
    with pytest.raises(PdfFinancialValidationError) as failed:
        _parse_textract_text_pages(replace(source, pages=[replace(source.pages[0], lines=lines)]))
    row, _, _ = _record_failure(monkeypatch, None, error=failed.value)
    assert row["layout_inference_name"] == "sicredi_signed_balance_columns_ocr_v1"
    assert row["layout_inference_confidence"] == .99
    assert row["selected_parser"] == "layout_specific_controlled_ocr"
    assert row["failure_diagnostics"]["parser_completed"] is False
    assert row["error_subcode"] == "financial_validation_failed"
    assert row["ocr_used"] and row["ocr_attempted"]


def test_post_parse_coverage_failure_does_not_change_capture_hints(monkeypatch):
    from app.application.errors import OcrFinancialAmbiguityError
    from app.application.pdf_parser import _original_visual_provenance
    from tests.test_mixed_batch_failure_feedback import uncovered_result

    parsed = uncovered_result()
    parsed = replace(parsed, parse_metrics={**parsed.parse_metrics, "selected_parser": "grouped"})
    with pytest.raises(OcrFinancialAmbiguityError) as failed:
        _original_visual_provenance(parsed, b"original", b"visual")
    row, captures, _ = _record_failure(monkeypatch, None, error=failed.value)
    assert captures[0]["layout_name"] is None
    assert row["layout_inference_name"] == parsed.layout.layout_name
    assert row["layout_inference_confidence"] == parsed.layout.confidence
    assert row["failure_diagnostics"]["parser_completed"] is True
    assert row["error_subcode"] == "ocr_financial_ambiguity"


def test_failure_before_classification_keeps_unknowns_and_original_error(monkeypatch):
    access = FakeAccessControlService()
    capture = RecordingCanonicalLayoutCapture()
    recovery = RecordingAIRecoveryDispatcher()

    def quota_failure(*args, **kwargs):
        raise QuotaExceededError()

    def unavailable(**kwargs):
        raise ValueError("classification unavailable")

    monkeypatch.setattr(access, "ensure_quota_available", quota_failure)
    monkeypatch.setattr("app.application.conversion.document_conversion_pipeline.classify_document_type", unavailable)
    pipeline = DocumentConversionPipeline(
        report_service=FakeReportService(), access_control_service=access,
        canonical_layout_capture_service=capture, ai_recovery_dispatcher=recovery,
    )
    with pytest.raises(QuotaExceededError):
        pipeline.run(document=UploadedDocument(filename="early.pdf", file_type="pdf", raw_bytes=b"synthetic"),
                     user_token="user-token", anonymous_fingerprint=None, authorization=None,
                     access_cookie_token=None, estimated_pages_count=1, scanned_likely=False)
    row = access.recorded_user_conversions[-1]
    assert row["error_code"] == "quota_exceeded"
    assert row["document_type"] is row["selected_parser"] is row["layout_inference_name"] is None
    assert not row["ocr_attempted"] and not row["ocr_used"] and row["ocr_engine"] is None
    assert not capture.calls and recovery.failure_calls[0]["document_classification"] is None


def test_layout_inference_alone_does_not_confirm_the_bank_or_parser(monkeypatch):
    row, _, _ = _record_failure(monkeypatch, dict(
        layout_inference_name="nubank_statement_ptbr", layout_inference_confidence=.7, candidate_parser="grouped",
    ))
    assert row["layout_inference_name"] == "nubank_statement_ptbr"
    assert row["failure_diagnostics"]["layout_family"] == "nubank_conta_digital"
    assert row["selected_parser"] is None and row["model"] == "Nao identificado"
    assert "bank_code" not in row["failure_diagnostics"]
    assert "parser_completed" not in row["failure_diagnostics"]


def test_explicit_bank_takes_precedence_over_profile_and_unknown_confidence_stays_null(monkeypatch):
    row, _, _ = _record_failure(monkeypatch, dict(
        layout_inference_name="nubank_statement_ptbr", bank_name="Bradesco", selected_parser="grouped",
    ))
    diagnostics = sanitize_failure_diagnostics(row["failure_diagnostics"])
    assert diagnostics["bank_code"] == "237" and "layout_bank_code" not in diagnostics
    assert row["layout_inference_confidence"] is None
    assert not sanitize_failure_diagnostics({
        "bank_code": "private", "layout_bank_code": "12345678900", "parser_completed": "private",
    })


def test_missing_layout_registry_does_not_mask_failure_or_discard_parser(monkeypatch):
    def unavailable(layout):
        raise OSError("registry unavailable")

    monkeypatch.setattr("app.application.conversion.document_conversion_pipeline.layout_family_and_statement_type",
                        unavailable)
    row, _, _ = _record_failure(monkeypatch, dict(
        layout_inference_name="nubank_statement_ptbr", layout_inference_confidence=float("nan"),
        selected_parser="grouped", extracted_char_count=0,
    ))
    assert row["error_subcode"] == "unsupported_table_layout"
    assert row["layout_inference_confidence"] is None and row["selected_parser"] == "grouped"
    assert row["extracted_char_count"] == 0 and "layout_family" not in row["failure_diagnostics"]


def test_pro_ocr_attempt_is_not_a_completed_read_or_parser_selection(monkeypatch):
    row, _, _ = _record_failure(monkeypatch, dict(
        error_subcode="pro_ocr_analysis", textract_attempted=1, textract_used=0, extraction_provider="aws_textract",
        candidate_layout="nubank_statement_ptbr", parser_candidates=["tabular"], parser_selection_reason="untrusted text",
    ), product="pro")
    assert row["ocr_attempted"] and not row["ocr_used"] and row["ocr_engine"] == "aws_textract"
    assert row["error_stage"] == "ocr" and row["error_subcode"] == "pro_ocr_analysis"
    assert row["layout_inference_name"] is row["layout_inference_confidence"] is None
    assert row["selected_parser"] is row["parser_selection_reason"] is None
    assert row["model"] == "Nao identificado"


def test_page_limit_translation_keeps_history_without_enabling_capture(monkeypatch):
    row, captures, recovery = _record_failure(monkeypatch, dict(
        layout_inference_name="generic_statement_ptbr", layout_inference_confidence=0.0,
        selected_parser="grouped", parser_selection_reason="private customer text",
    ), pages=11, detail="insufficient text")
    assert not captures and recovery["parse_observability"] == {}
    assert row["error_subcode"] == "ocr_pages_limit_exceeded"
    assert row["layout_inference_name"] == "generic_statement_ptbr"
    assert row["layout_inference_confidence"] == 0.0
    assert row["selected_parser"] == "grouped" and row["parser_selection_reason"] is None
    assert row["model"] == "Nao identificado"


def test_allowlisted_parser_failure_is_forwarded_to_ai_recovery(caplog) -> None:
    staged_path = Path(__file__).parent / "fixtures" / "document_conversion_pipeline_statement.csv"
    ai_dispatch = RecordingAIRecoveryDispatcher()
    caplog.set_level(logging.INFO, logger="app.application.conversion.document_conversion_pipeline")
    pipeline = DocumentConversionPipeline(
        report_service=FakeReportService(),
        access_control_service=FakeAccessControlService(),
        processing_pipeline=FakeProcessingPipeline(),
        analysis_repository=FakeAnalysisRepository(),
        document_extractor=FailingDocumentExtractor(),
        statement_parser=FakeStatementParser(),
        ai_recovery_dispatcher=ai_dispatch,
    )

    with pytest.raises(InvalidFileContentError, match="No recognizable transaction row pattern"):
        pipeline.run(
            document=UploadedDocument.from_staged_upload(
                filename="statement.pdf",
                staged_upload=UploadedDocumentStage(
                    path=staged_path,
                    size_bytes=staged_path.stat().st_size,
                    sha256_hex="abc123",
                ),
            ),
            anonymous_fingerprint=None,
            user_token="user-token",
            authorization=None,
            access_cookie_token=None,
            scanned_likely=False,
            estimated_pages_count=1,
        )

    assert len(ai_dispatch.failure_calls) == 1
    call = ai_dispatch.failure_calls[0]
    assert call["document"].filename == "statement.pdf"
    assert call["page_count"] == 1
    assert call["error_stage"] == "parse"
    assert call["error_subcode"] == "no_transaction_row_pattern"
    assert str(call["analysis_id"]).startswith("an_")
    assert "ai_recovery_failure_dispatch_result status=stored reason=bedrock_disabled" in caplog.text


def test_scanned_ocr_page_limit_still_triggers_canonical_preview_capture() -> None:
    class PageLimitedExtractor:
        def extract(self, **_kwargs):
            raise MaxPagesPerFileExceededError(pages_count=24, max_pages_per_file=10)

    staged_path = Path(__file__).parent / "fixtures" / "document_conversion_pipeline_statement.csv"
    capture = RecordingCanonicalLayoutCapture(failure_capture_enabled=True)
    pipeline = DocumentConversionPipeline(
        report_service=FakeReportService(),
        access_control_service=FakeAccessControlService(),
        processing_pipeline=FakeProcessingPipeline(),
        analysis_repository=FakeAnalysisRepository(),
        document_extractor=PageLimitedExtractor(),
        statement_parser=FakeStatementParser(),
        canonical_layout_capture_service=capture,
    )

    with pytest.raises(MaxPagesPerFileExceededError):
        pipeline.run(
            document=UploadedDocument.from_staged_upload(
                filename="large-scan.pdf",
                staged_upload=UploadedDocumentStage(
                    path=staged_path, size_bytes=staged_path.stat().st_size, sha256_hex="abc123",
                ),
            ),
            anonymous_fingerprint=None,
            user_token="user-token",
            authorization=None,
            access_cookie_token=None,
            scanned_likely=True,
            estimated_pages_count=24,
        )

    assert len(capture.calls) == 1
    assert capture.calls[0]["status"] == "Falha"
    assert capture.calls[0]["transactions_count"] == 0


def test_async_job_materializes_missing_preflight_before_recording_conversion() -> None:
    staged_path = Path(__file__).parent / "fixtures" / "document_conversion_pipeline_statement.csv"
    document = UploadedDocument.from_staged_upload(
        filename="scanned-statement.pdf",
        staged_upload=UploadedDocumentStage(
            path=staged_path,
            size_bytes=staged_path.stat().st_size,
            sha256_hex="abc123",
        ),
    )
    access_control_service = FakeAccessControlService()
    preflight_service = RecordingDocumentPreflightService()
    pipeline = DocumentConversionPipeline(
        report_service=FakeReportService(),
        access_control_service=access_control_service,
        document_preflight_service=preflight_service,
        processing_pipeline=FakeProcessingPipeline(),
        analysis_repository=FakeAnalysisRepository(),
        document_extractor=FakeDocumentExtractor(),
        statement_parser=FakeStatementParser(),
    )
    job = ConversionJob.create(
        batch_id="batch_async_preflight",
        document=ConversionDocumentReference.from_document(
            document,
            storage_key="doc_1234567890abcdef12345678",
        ),
        identity=access_control_service.identity,
    )

    response = pipeline.run_job(job=job, document=document, hooks=ConversionExecutionHooks())

    assert job.preflight_result == DocumentPreflightResult(scanned_likely=None, estimated_pages_count=None)
    assert preflight_service.inspections == [("scanned-statement.pdf", document.raw_bytes)]
    assert access_control_service.recorded_user_conversions[-1]["scanned_likely"] is True
    assert response.metadata is not None
    assert response.metadata["is_scanned"] is True
