from typing import Any

from app.application.conversion.contracts.payloads import (
    AnalyzeResponse,
    BeforeAfterPreview,
    CategorySummary,
    ConvertResponse,
    Insight,
    OperationalSummary,
    ReconciliationSummary,
    TopExpense,
    TransactionPreview,
)
from app.application.conversion.persisted_conversion_result import PersistedConversionResult
from app.application.conversion.result_persistence import persist_conversion_result
from app.application.conversion_pipeline import ConversionPipelineResult
from app.application.pdf_review_guidance import build_pdf_review_guidance
from app.application.repositories import AnalysisRepository


def build_analyze_response(
    *,
    persisted_result: PersistedConversionResult,
) -> AnalyzeResponse:
    analysis_data = persisted_result.analysis_data

    extension = analysis_data.file_type
    insights = [
        Insight(
            type=f"{extension}_real_parser",
            title=f"{extension.upper()} processado",
            description=f"Extrato {extension.upper()} processado com parser real e normalizacao inicial.",
        )
    ]
    if analysis_data.financial_document is not None:
        insights = [Insight(type="financial_document_extracted", title="Relatório identificado e extraído",
                            description=analysis_data.financial_document["notice"])]
    if _metrics_get(analysis_data.pdf_processing_metrics, "statement_no_activity", 0) == 1:
        insights.append(Insight(
            type="statement_no_activity",
            title="Extrato sem movimentação no período",
            description="A conversão foi concluída. Você pode baixar o OFX sem lançamentos.",
        ))
    guidance = build_pdf_review_guidance(analysis_data)
    review_insight = _build_export_review_insight(
        extension=extension,
        pdf_processing_metrics=analysis_data.pdf_processing_metrics,
        guidance=guidance,
    )
    if review_insight is not None:
        insights.append(review_insight)

    return AnalyzeResponse(
        review_guidance=guidance,
        original_opening_inferred_from=analysis_data.original_opening_inferred_from,
        statement_balance_check=analysis_data.statement_balance_check,
        analysis_id=analysis_data.analysis_id,
        file_type=extension,
        semantic_type=analysis_data.semantic_type,
        semantic_confidence=analysis_data.semantic_confidence,
        semantic_evidence=analysis_data.semantic_evidence or [],
        document_type=analysis_data.document_type,
        document_type_confidence=analysis_data.document_type_confidence,
        document_type_evidence=analysis_data.document_type_evidence or [],
        document_classification_version=analysis_data.document_classification_version,
        transactions_total=analysis_data.transactions_total,
        total_inflows=analysis_data.total_inflows,
        total_outflows=analysis_data.total_outflows,
        net_total=analysis_data.net_total,
        operational_summary=OperationalSummary(
            total_volume=persisted_result.operational_summary.total_volume,
            inflow_count=persisted_result.operational_summary.inflow_count,
            outflow_count=persisted_result.operational_summary.outflow_count,
            reconciled_entries=persisted_result.operational_summary.reconciled_entries,
            unmatched_entries=persisted_result.operational_summary.unmatched_entries,
        ),
        reconciliation=ReconciliationSummary(
            matched_groups=analysis_data.matched_groups,
            reversed_entries=analysis_data.reversed_entries,
            potential_duplicates=analysis_data.potential_duplicates,
        ),
        categories=[
            CategorySummary(
                category="Outros",
                total=analysis_data.net_total,
                count=analysis_data.transactions_total,
            )
        ],
        top_expenses=[
            TopExpense(
                description=row.description,
                amount=row.amount,
                date=row.date,
                category="Outros",
            )
            for row in persisted_result.top_expenses_rows
        ],
        insights=insights,
        preview_transactions=[
            TransactionPreview(
                document_number=row.document_number,
                document_reference_type=row.document_reference_type,
                statement_account=row.statement_account,
                transaction_id=row.transaction_id,
                source_sequence=row.source_sequence,
                source_subsequence=row.source_subsequence,
                source_line=row.source_line,
                source_page=row.source_page,
                source_regions=row.source_regions,
                review_regions=row.review_regions,
                date=row.date,
                description=row.description,
                amount=row.amount,
                running_balance=row.running_balance,
                category=row.category,
                reconciliation_status=row.reconciliation_status,
                warning_types=list(row.warning_types or []),
                balance_check=row.balance_check,
            )
            for row in analysis_data.preview_transactions
        ],
        preview_before_after=[
            BeforeAfterPreview(
                date=row.date,
                description_before=row.description_before,
                description_after=row.description_after,
                amount_before=row.amount_before,
                amount_after=row.amount_after,
            )
            for row in analysis_data.preview_before_after
        ],
        expires_at=persisted_result.expires_at,
        updated_at=analysis_data.updated_at,
        layout_inference_name=analysis_data.layout_inference_name,
        layout_inference_confidence=analysis_data.layout_inference_confidence,
        pdf_processing_metrics=analysis_data.pdf_processing_metrics,
        ofx_account_type=analysis_data.ofx_account_type,
        opening_balance=analysis_data.opening_balance,
        closing_balance=analysis_data.closing_balance,
        bank_name=analysis_data.bank_name,
        bank_branch=analysis_data.bank_branch,
        account_number=analysis_data.account_number,
        bank_code=analysis_data.bank_code,
        document_parts=analysis_data.document_parts,
        financial_document=analysis_data.financial_document,
    )


def build_convert_response_payload(
    *,
    persisted_result: PersistedConversionResult,
    quota_remaining: int,
    quota_limit: int,
    quota_mode: str,
    identity_type: str,
) -> dict[str, Any]:
    analyze_response = build_analyze_response(persisted_result=persisted_result)
    response = ConvertResponse(
        processing_id=analyze_response.analysis_id,
        quota_remaining=quota_remaining,
        quota_limit=quota_limit,
        quota_mode=quota_mode,
        identity_type=identity_type,
        analysis=analyze_response,
    )
    return response.model_dump()


def persist_and_build_analyze_response(
    *,
    storage: AnalysisRepository,
    pipeline_result: ConversionPipelineResult,
) -> AnalyzeResponse:
    persisted_result = persist_conversion_result(
        storage=storage,
        pipeline_result=pipeline_result,
    )
    return build_analyze_response(persisted_result=persisted_result)


def _build_export_review_insight(
    *,
    extension: str,
    pdf_processing_metrics,
    guidance=None,
) -> Insight | None:
    if extension != "pdf" or pdf_processing_metrics is None:
        return None
    recommendation = str(_metrics_get(pdf_processing_metrics, "export_recommendation", "")).strip().lower()
    if recommendation != "review_recommended":
        return None
    if guidance:
        kind = 'pdf_extraction_information' if guidance['category'] == 'information' else 'pdf_export_review_recommended'
        return Insight(type=kind, title=guidance["title"], description=guidance["message"])
    reason = str(_metrics_get(pdf_processing_metrics, "export_recommendation_reason", "")).strip()
    reason_suffix = f" ({reason})" if reason else ""
    return Insight(
        type="pdf_export_review_recommended",
        title="Revisao manual recomendada",
        description=(
            "A exportacao permanece disponivel, mas recomendamos revisar as transacoes antes de concluir"
            f"{reason_suffix}."
        ),
    )


def _metrics_get(metrics, key: str, default):
    if metrics is None:
        return default
    if isinstance(metrics, dict):
        return metrics.get(key, default)
    return getattr(metrics, key, default)
