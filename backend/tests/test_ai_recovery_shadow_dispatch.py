from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.application.ai_recovery.config import AIRecoveryConfig
from app.application.ai_recovery.request_publishing import validate_ai_recovery_request_artifacts
from app.application.ai_recovery.schemas import AIRecoveryRequestManifest
from app.application.ai_recovery.shadow_dispatch import AIRecoveryShadowDispatcher
from app.application.conversion.uploaded_document import UploadedDocument
from app.application.models import AnalysisData, TransactionRow
from app.application.pdf_representation_classifier import PdfRepresentationClassification


class _Publisher:
    def __init__(self, calls: list[str]) -> None:
        self.calls = calls
        self.artifacts = None

    def publish(self, artifacts):
        self.calls.append("s3")
        self.artifacts = artifacts
        return SimpleNamespace(ready_key=artifacts.manifest.document.key.replace("input.pdf", "ready.json"))


class _Queue:
    def __init__(self, calls: list[str]) -> None:
        self.calls = calls
        self.message = None

    def publish(self, message):
        self.calls.append("sqs")
        self.message = message
        return "message-1"


@pytest.mark.parametrize("warning", ["partial_statement", "financial_validation_failed"])
def test_recognized_statement_converted_for_review_is_still_captured_without_bedrock(warning):
    calls = []
    publisher = _Publisher(calls)
    dispatcher = AIRecoveryShadowDispatcher(config=_config("active"), bucket="test-bucket",
        request_publisher=publisher, queue_publisher=None, parser_release="test")
    analysis = _analysis()
    analysis.quality_issues = []
    analysis.pdf_processing_metrics = {"page_count": 1, "selected_parser": "layout_specific_verified_statement",
        "partial_statement": int(warning == "partial_statement"), "canonical_warning_types_list": [warning],
        "balance_consistency_failed": 0}
    result = dispatcher.dispatch(document=UploadedDocument(filename="partial.pdf", raw_bytes=b"pdf", file_type="pdf"),
        analysis=analysis, page_texts=("Extrato para revisão",), source_layout_lines=None)
    assert result.status == "stored" and result.reason == "bedrock_disabled"
    assert calls == ["s3"]
    assert warning in publisher.artifacts.manifest.deterministic_artifact.issue_codes


def _analysis() -> AnalysisData:
    row = TransactionRow(
        date="2026-09-01",
        description="PIX RECEBIDO FAR ENGENHARIA LTDA CPF 123.456.789-00",
        amount=125.50,
        category="Outros",
        reconciliation_status="unmatched",
        running_balance=1125.50,
        warning_types=["balance_consistency_failed"],
    )
    return AnalysisData(
        analysis_id="an_shadow123",
        file_type="pdf",
        upload_filename="statement.pdf",
        transactions_total=1,
        total_inflows=125.50,
        total_outflows=0.0,
        net_total=125.50,
        preview_transactions=[row],
        report_transactions=[row],
        layout_inference_name="nubank_statement_ptbr",
        layout_inference_confidence=0.98,
        bank_name="Nubank",
        bank_code="260",
        opening_balance=1000.0,
        closing_balance=1125.5,
        quality_issues=[
            {
                "scope": "transaction",
                "severity": "error",
                "issue_code": "balance_consistency_failed",
                "transaction_index": 0,
                "source_page": 1,
                "source_line": 8,
                "source_parser": "grouped",
            }
        ],
        pdf_processing_metrics={
            "page_count": 1,
            "selected_parser": "grouped",
            "canonical_warning_types_list": ["balance_consistency_failed"],
            "balance_consistency_failed": 1,
        },
    )


@pytest.mark.parametrize("unregistered", [False, True])
def test_review_recommendation_alone_is_captured_for_a_recognized_layout(unregistered):
    calls = []
    publisher = _Publisher(calls)
    dispatcher = AIRecoveryShadowDispatcher(config=_config("active"), bucket="test-bucket",
        request_publisher=publisher, queue_publisher=None, parser_release="test")
    analysis = _analysis()
    analysis.quality_issues = []
    if unregistered:
        analysis.layout_inference_name = "recovery_cresol_descending_daily_v1"
        analysis.document_type = "bank_statement"
    analysis.pdf_processing_metrics = {"page_count": 95, "selected_parser": "layout_specific_sicoob",
        "export_recommendation": "review_recommended", "export_recommendation_reason": "medium_confidence_band",
        "canonical_warning_types_list": [], "balance_consistency_failed": 0}
    result = dispatcher.dispatch(document=UploadedDocument(filename="review.pdf", raw_bytes=b"pdf", file_type="pdf"),
        analysis=analysis, page_texts=("Extrato para revisão",), source_layout_lines=None)
    assert result.status == "stored" and calls == ["s3"]
    assert "manual_review_recommended" in publisher.artifacts.manifest.deterministic_artifact.issue_codes


def test_confirmed_no_activity_is_not_sent_for_ai_transaction_recovery():
    calls: list[str] = []
    dispatcher = AIRecoveryShadowDispatcher(config=_config("shadow"), bucket="test-bucket",
        request_publisher=_Publisher(calls), queue_publisher=_Queue(calls), parser_release="test")
    analysis = replace(_analysis(), transactions_total=0, preview_transactions=[], report_transactions=[],
        pdf_processing_metrics={"statement_no_activity": 1, "selected_parser": "explicit_no_activity", "page_count": 1})
    result = dispatcher.dispatch(document=UploadedDocument(filename="empty.pdf", raw_bytes=b"pdf", file_type="pdf"),
        analysis=analysis, page_texts=("Sem movimentação",), source_layout_lines=None)
    assert result.status == "skipped"
    assert result.reason == "statement_no_activity"
    assert calls == []


def test_capture_preserves_ledger_and_row_coverage_status_without_extra_metadata():
    calls = []
    publisher = _Publisher(calls)
    dispatcher = AIRecoveryShadowDispatcher(config=_config("active"), bucket="test-bucket",
        request_publisher=publisher, queue_publisher=None, parser_release="test")
    metrics = {**_analysis().pdf_processing_metrics, "balance_validation_status":"not_available",
        "printed_balance_checks":0, "statement_rows_expected":12, "statement_rows_parsed":12,
        "statement_row_coverage_rate":1.0, "private_note":"excluded"}
    dispatcher.dispatch(document=UploadedDocument(filename="input.pdf",raw_bytes=b"pdf",file_type="pdf"),
        analysis=replace(_analysis(),pdf_processing_metrics=metrics), page_texts=("synthetic",), source_layout_lines=None)
    captured = json.loads(publisher.artifacts.deterministic_artifact)["parser_metrics"]
    assert captured["balance_validation_status"] == "not_available"
    assert captured["printed_balance_checks"] == 0
    assert captured["statement_rows_expected"] == captured["statement_rows_parsed"] == 12
    assert captured["statement_row_coverage_rate"] == 1
    assert "private_note" not in captured


def _config(mode: str, *, bedrock_enabled: bool = False) -> AIRecoveryConfig:
    return AIRecoveryConfig.from_mapping(
        {
            "AI_RECOVERY_MODE": mode,
            "AI_RECOVERY_BEDROCK_ENABLED": str(bedrock_enabled).lower(),
        }
    )


@pytest.mark.parametrize("page_count", [17, 22])
@pytest.mark.parametrize("failed", [False, True])
def test_large_pdf_capture_preserves_all_pages_without_queueing(page_count: int, failed: bool) -> None:
    calls: list[str] = []
    publisher = _Publisher(calls)
    dispatcher = AIRecoveryShadowDispatcher(
        config=_config("shadow"), bucket="private-ai-recovery", request_publisher=publisher,
        queue_publisher=_Queue(calls), parser_release="release-123",
    )
    original = b"%PDF original-private-document"
    document = UploadedDocument(filename="large.pdf", file_type="pdf", raw_bytes=original)
    if failed:
        result = dispatcher.dispatch_failure(
            document=document, analysis_id="an_large123", page_count=page_count,
            error_stage="parse", error_subcode="financial_validation_failed", exception_class="PdfFinancialValidationError",
        )
    else:
        analysis = replace(_analysis(), pdf_processing_metrics={**_analysis().pdf_processing_metrics, "page_count": page_count})
        result = dispatcher.dispatch(
            document=document, analysis=analysis, page_texts=tuple(f"Page {i + 1}" for i in range(page_count)),
            source_layout_lines=None,
        )
        evidence = json.loads(publisher.artifacts.source_evidence)
        assert len(evidence["pages"]) == page_count
        assert evidence["pages"][-1]["page"] == page_count

    assert result.status == "stored"
    assert result.reason == "bedrock_disabled"
    assert calls == ["s3"]
    assert publisher.artifacts.manifest.document.page_count == page_count
    assert publisher.artifacts.pdf_bytes == original


def test_large_pdf_is_not_published_or_queued_when_bedrock_is_enabled() -> None:
    calls: list[str] = []
    dispatcher = AIRecoveryShadowDispatcher(
        config=_config("shadow", bedrock_enabled=True), bucket="private-ai-recovery",
        request_publisher=_Publisher(calls), queue_publisher=_Queue(calls), parser_release="release-123",
    )

    result = dispatcher.dispatch_failure(
        document=UploadedDocument(filename="large.pdf", file_type="pdf", raw_bytes=b"%PDF large"),
        analysis_id="an_large123", page_count=22, error_stage="parse", error_subcode="financial_validation_failed",
        exception_class="PdfFinancialValidationError",
    )

    assert result.status == "skipped"
    assert result.reason == "page_limit_exceeded"
    assert calls == []


def test_shadow_dispatch_publishes_original_pdf_before_queue_message() -> None:
    calls: list[str] = []
    publisher = _Publisher(calls)
    queue = _Queue(calls)
    dispatcher = AIRecoveryShadowDispatcher(
        config=_config("shadow", bedrock_enabled=True),
        bucket="private-ai-recovery",
        request_publisher=publisher,
        queue_publisher=queue,
        parser_release="release-123",
        clock=lambda: datetime(2026, 9, 28, 12, 0, tzinfo=UTC),
    )
    original = b"%PDF-1.7 original-private-document"

    result = dispatcher.dispatch(
        document=UploadedDocument(
            filename="statement.pdf",
            raw_bytes=original,
            file_type="pdf",
        ),
        analysis=_analysis(),
        page_texts=(
            "NUBANK\nFAR ENGENHARIA LTDA\n01/09/2026 PIX RECEBIDO FAR ENGENHARIA LTDA 125,50 1.125,50",
        ),
        source_layout_lines=None,
        pdf_representation_classification=PdfRepresentationClassification(
            representation="vector_outlines",
            creation_method="virtual_print",
            confidence=0.99,
            classifier_version="pdf_representation_v1",
            evidence=("native_text_absent", "dense_vector_paths"),
            requires_visual_extraction=True,
        ),
    )

    assert result.status == "queued"
    assert calls == ["s3", "sqs"]
    assert publisher.artifacts.pdf_bytes == original
    assert publisher.artifacts.manifest.deterministic_artifact.layout_profile == "nubank_statement_ptbr"
    assert publisher.artifacts.manifest.deterministic_artifact.statement_type == "conta_digital_extrato"
    assert queue.message.ready_key.endswith("/ready.json")
    assert queue.message.idempotency_key == publisher.artifacts.manifest.idempotency_key
    deterministic = json.loads(publisher.artifacts.deterministic_artifact)
    assert deterministic["pdf_representation_classification"] == {
        "representation": "vector_outlines",
        "creation_method": "virtual_print",
        "confidence": 0.99,
        "evidence": ["native_text_absent", "dense_vector_paths"],
        "classifier_version": "pdf_representation_v1",
        "requires_visual_extraction": True,
    }


def test_shadow_dispatch_stores_request_without_queueing_when_bedrock_is_disabled() -> None:
    calls: list[str] = []
    publisher = _Publisher(calls)
    queue = _Queue(calls)
    dispatcher = AIRecoveryShadowDispatcher(
        config=_config("shadow"),
        bucket="private-ai-recovery",
        request_publisher=publisher,
        queue_publisher=queue,
        parser_release="release-123",
        request_ttl_seconds=7 * 86_400,
        clock=lambda: datetime(2026, 9, 28, 12, 0, tzinfo=UTC),
    )

    result = dispatcher.dispatch(
        document=UploadedDocument(
            filename="statement.pdf",
            raw_bytes=b"%PDF-1.7 original-private-document",
            file_type="pdf",
        ),
        analysis=_analysis(),
        page_texts=("NUBANK\n01/09/2026 PIX RECEBIDO 125,50",),
        source_layout_lines=None,
    )

    assert result.status == "stored"
    assert result.reason == "bedrock_disabled"
    assert calls == ["s3"]
    assert result.ready_key == publisher.artifacts.manifest.document.key.replace("input.pdf", "ready.json")
    assert result.message_id is None
    assert publisher.artifacts.manifest.expires_at == datetime(2026, 9, 29, 12, 0, tzinfo=UTC)


def test_shadow_dispatch_stores_successful_generic_conversion() -> None:
    calls: list[str] = []
    publisher = _Publisher(calls)
    dispatcher = AIRecoveryShadowDispatcher(
        config=_config("active"),
        bucket="private-ai-recovery",
        request_publisher=publisher,
        queue_publisher=None,
        parser_release="release-123",
    )
    analysis = replace(
        _analysis(),
        layout_inference_name="generic_statement_ptbr",
        layout_inference_confidence=0.25,
        quality_issues=[],
        pdf_processing_metrics={
            "page_count": 1,
            "selected_parser": "generic_pdf",
            "canonical_warning_types_list": [],
            "balance_consistency_failed": 0,
        },
    )

    result = dispatcher.dispatch(
        document=UploadedDocument(
            filename="generic.pdf",
            raw_bytes=b"%PDF generic statement",
            file_type="pdf",
        ),
        analysis=analysis,
        page_texts=("01/09/2026 PIX RECEBIDO 125,50",),
        source_layout_lines=None,
    )

    assert result.status == "stored"
    assert calls == ["s3"]
    reference = publisher.artifacts.manifest.deterministic_artifact
    assert reference.layout_profile == "generic_statement_ptbr"
    assert reference.issue_codes == ["generic_layout"]


@pytest.mark.parametrize("case", ["generic_layout", "manual_review_recommended", "balance_consistency_failed",
                                  "no_transaction_row_pattern", "ocr_no_usable_transactions"])
def test_classification_survives_eligible_dispatch_without_extra_evidence(case):
    calls = []
    publisher = _Publisher(calls)
    dispatcher = AIRecoveryShadowDispatcher(config=_config("active"), bucket="test-bucket",
        request_publisher=publisher, queue_publisher=None, parser_release="test")
    document = UploadedDocument(filename="synthetic.pdf", raw_bytes=b"pdf", file_type="pdf")
    evidence = ["private_identifier", "Texto privado"]
    if case in {"no_transaction_row_pattern", "ocr_no_usable_transactions"}:
        decision = "failed"
        dispatcher.dispatch_failure(
            document=document, analysis_id="an_failure", page_count=1,
            error_stage="ocr" if case.startswith("ocr") else "parse", error_subcode=case,
            exception_class="InvalidFileContentError", document_processing_decision=decision,
            document_classification=SimpleNamespace(document_type="bank_statement", confidence=.96,
                classifier_version="2026-10-27.1", evidence=evidence),
        )
    else:
        decision = "accepted"
        analysis = replace(_analysis(), document_type="bank_statement", document_type_confidence=.96,
                           document_classification_version="2026-10-27.1", document_type_evidence=evidence)
        if case != "balance_consistency_failed":
            analysis.quality_issues = []
            analysis.pdf_processing_metrics = {"page_count": 1, "selected_parser": "grouped",
                "canonical_warning_types_list": [] if case == "generic_layout" else [case]}
        if case == "generic_layout":
            analysis.layout_inference_name = "generic_statement_ptbr"
            analysis.layout_inference_confidence = .25
        dispatcher.dispatch(document=document, analysis=analysis, page_texts=("synthetic",), source_layout_lines=None)
    assert calls == ["s3"]
    artifacts = publisher.artifacts
    validate_ai_recovery_request_artifacts(artifacts, bucket="test-bucket", prefix="ai-recovery/requests/v1")
    manifest = AIRecoveryRequestManifest.model_validate_json(artifacts.manifest.model_dump_json())
    ref = manifest.deterministic_artifact
    assert ref.issue_codes == [case]
    assert (ref.document_type, ref.document_type_confidence, ref.document_classification_version,
            ref.document_processing_decision) == ("bank_statement", .96, "2026-10-27.1", decision)
    assert ref.document_classification_evidence is None
    payload = json.loads(artifacts.deterministic_artifact)
    assert payload["document_classification"] == {
        "document_type": "bank_statement", "confidence": .96, "classifier_version": "2026-10-27.1",
        "processing_decision": decision,
    }
    if decision == "accepted":
        assert (payload["opening_balance"], payload["closing_balance"]) == ("1000.00", "1125.50")
        assert [(row["date"], row["amount"], row["running_balance"]) for row in payload["transactions"]] == [
            ("2026-09-01", "125.50", "1125.50")]


@pytest.mark.parametrize("doc_type, expected", [
    ("unknown", {"document_type": "unknown", "processing_decision": "failed"}),
    ("private_identifier", None),
])
def test_partial_classification_never_invents_confidence_version_or_evidence(doc_type, expected):
    publisher = _Publisher([])
    dispatcher = AIRecoveryShadowDispatcher(config=_config("active"), bucket="test-bucket",
        request_publisher=publisher, queue_publisher=None, parser_release="test")
    dispatcher.dispatch_failure(
        document=UploadedDocument(filename="synthetic.pdf", raw_bytes=b"pdf", file_type="pdf"),
        analysis_id="an_partial", page_count=1, error_stage="parse", error_subcode="insufficient_text",
        exception_class="InvalidFileContentError", document_processing_decision="failed",
        document_classification=SimpleNamespace(document_type=doc_type, confidence=None,
            classifier_version="texto privado", evidence=["private_identifier"]),
    )
    ref = publisher.artifacts.manifest.deterministic_artifact
    assert ref.document_type_confidence is ref.document_classification_version is ref.document_classification_evidence is None
    assert ref.document_type == (expected or {}).get("document_type")
    assert json.loads(publisher.artifacts.deterministic_artifact).get("document_classification") == expected


def test_shadow_dispatch_stores_allowlisted_conversion_failure() -> None:
    from app.application.document_extraction_models import ExtractedLine, ExtractedPage, RawDocumentExtraction
    calls: list[str] = []
    publisher = _Publisher(calls)
    dispatcher = AIRecoveryShadowDispatcher(
        config=_config("active"),
        bucket="private-ai-recovery",
        request_publisher=publisher,
        queue_publisher=None,
        parser_release="release-123",
    )

    result = dispatcher.dispatch_failure(
        document=UploadedDocument(
            filename="unsupported.pdf",
            raw_bytes=b"%PDF unsupported statement",
            file_type="pdf",
        ),
        analysis_id="an_failure123",
        page_count=1,
        error_stage="parse",
        error_subcode="no_transaction_row_pattern",
        exception_class="InvalidFileContentError",
        parse_observability={"textract_attempted": 1, "textract_used": 1, "ocr_validation_failed": 1,
                             "sensitive_unlisted_field": "must not be captured"},
        source_extraction=RawDocumentExtraction("aws_textract", "synthetic", [ExtractedPage(1, lines=[
            ExtractedLine("line1", 1, 1, "OCR evidence for manual review")])], {}),
    )

    assert result.status == "stored"
    assert calls == ["s3"]
    assert publisher.artifacts.manifest.analysis_id == "an_failure123"
    reference = publisher.artifacts.manifest.deterministic_artifact
    assert reference.layout_profile == "unknown"
    assert reference.issue_codes == ["no_transaction_row_pattern"]
    deterministic = json.loads(publisher.artifacts.deterministic_artifact)
    assert "document_classification" not in deterministic
    assert reference.document_type is None and reference.document_processing_decision is None
    legacy = publisher.artifacts.manifest.model_dump(mode="json", exclude_none=True)
    assert AIRecoveryRequestManifest.model_validate_json(json.dumps(legacy)).deterministic_artifact == reference
    assert deterministic["transactions"] == []
    assert deterministic["parser_metrics"] == {"textract_attempted": 1, "textract_used": 1, "ocr_validation_failed": 1}
    evidence = json.loads(publisher.artifacts.source_evidence)
    assert evidence["pages"][0]["text"] == "OCR evidence for manual review"
    assert evidence["pages"][0]["lines"][0]["id"] == "line1"
    assert deterministic["failure"] == {
        "error_stage": "parse",
        "error_subcode": "no_transaction_row_pattern",
        "exception_class": "InvalidFileContentError",
    }


def test_shadow_dispatch_stores_rejected_document_for_manual_review_without_queueing() -> None:
    calls: list[str] = []
    publisher = _Publisher(calls)
    queue = _Queue(calls)
    dispatcher = AIRecoveryShadowDispatcher(
        config=_config("active", bedrock_enabled=True),
        bucket="private-ai-recovery",
        request_publisher=publisher,
        queue_publisher=queue,
        parser_release="release-123",
        clock=lambda: datetime(2026, 10, 10, 12, 0, tzinfo=UTC),
    )

    result = dispatcher.dispatch_failure(
        document=UploadedDocument(
            filename="invoice.pdf",
            raw_bytes=b"%PDF fiscal invoice for private manual review",
            file_type="pdf",
        ),
        analysis_id="an_rejected123",
        page_count=1,
        error_stage="parse",
        error_subcode="unsupported_document_type",
        exception_class="UnsupportedDocumentContentError",
        parse_observability={},
        document_classification=SimpleNamespace(
            document_type="fiscal_invoice",
            confidence=0.93,
            evidence=["nfe_danfe", "raw customer text must not persist", "nfe_access_key"],
            classifier_version="2026-10-10.1",
        ),
        document_processing_decision="rejected",
        pdf_representation_classification=PdfRepresentationClassification(
            representation="raster_images",
            creation_method="scanner",
            confidence=0.97,
            evidence=("native_text_absent", "full_page_raster_present"),
            requires_visual_extraction=True,
        ),
    )

    assert result.status == "stored"
    assert result.reason == "manual_classification_review"
    assert calls == ["s3"]
    assert queue.message is None
    reference = publisher.artifacts.manifest.deterministic_artifact
    assert reference.document_type == "fiscal_invoice"
    assert reference.document_type_confidence == 0.93
    assert reference.document_classification_version == "2026-10-10.1"
    assert reference.document_processing_decision == "rejected"
    assert reference.document_classification_evidence == ["nfe_danfe", "nfe_access_key"]
    deterministic = json.loads(publisher.artifacts.deterministic_artifact)
    assert deterministic["document_classification"] == {
        "document_type": "fiscal_invoice",
        "confidence": 0.93,
        "evidence": ["nfe_danfe", "nfe_access_key"],
        "classifier_version": "2026-10-10.1",
        "processing_decision": "rejected",
    }
    assert deterministic["failure"]["error_subcode"] == "unsupported_document_type"
    assert deterministic["pdf_representation_classification"]["representation"] == "raster_images"
    assert deterministic["pdf_representation_classification"]["creation_method"] == "scanner"


def test_shadow_dispatch_is_disabled_by_default() -> None:
    calls: list[str] = []
    dispatcher = AIRecoveryShadowDispatcher(
        config=_config("off"),
        bucket="private-ai-recovery",
        request_publisher=_Publisher(calls),
        queue_publisher=_Queue(calls),
        parser_release="release-123",
    )

    result = dispatcher.dispatch(
        document=UploadedDocument(
            filename="statement.pdf",
            raw_bytes=b"%PDF original",
            file_type="pdf",
        ),
        analysis=_analysis(),
        page_texts=("text",),
        source_layout_lines=None,
    )

    assert result.status == "skipped"
    assert result.reason == "disabled"
    assert calls == []
