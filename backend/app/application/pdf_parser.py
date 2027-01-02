import hashlib
import os
import re
from dataclasses import replace
from decimal import Decimal
from typing import Callable

from app.application.bank_identity import resolve_statement_issuer
from app.application.cross_page_transaction_detection import detect_cross_page_transaction_split
from app.application.document_routing_policy import enforce_document_routing
from app.application.document_type_classifier import classify_document_type
from app.application.errors import (
    CrossPageTransactionSplitError,
    InvalidFileContentError,
    MaxPagesPerFileExceededError,
    OcrFinancialAmbiguityError,
    PdfFinancialValidationError,
    UnsupportedDocumentContentError,
)
from app.application.financial_document_detection import detect_financial_report
from app.application.financial_event_projection import parse_financial_pdf_pages
from app.application.layout_profiles.registry import DeclarativeLayoutProfile, get_layout_profile
from app.application.models import CanonicalTransaction as CanonicalTransaction
from app.application.models import NormalizedTransaction
from app.application.monetary_trace import observe
from app.application.native_text_quality import assess_native_text_quality, prepare_visual_ocr_pdf
from app.application.normalization.balance import (
    annotate_balance_consistency,
    posting_bounds,
    resolve_ascending_running_balance_order,
    resolve_descending_running_balance,
    uses_descending_running_balance,
)
from app.application.normalization.canonical import build_canonical_transactions, from_normalized_transaction
from app.application.normalization.canonical_metrics import build_canonical_quality_metrics
from app.application.normalization.date import infer_default_statement_year
from app.application.normalization.pdf_amount_tokens import (
    has_amount_token_explicit_sign,
    has_explicit_amount_sign,
    parse_amount_token,
    parse_pdf_amount,
)
from app.application.normalization.pdf_columnar_block_rules import next_columnar_block_index
from app.application.normalization.pdf_columnar_row_rules import is_valid_columnar_transaction_row
from app.application.normalization.pdf_columnar_rules import apply_type_sign_hint
from app.application.normalization.pdf_grouped_amount_line_rules import parse_grouped_amount_line
from app.application.normalization.pdf_grouped_date_rules import parse_grouped_date_line
from app.application.normalization.pdf_grouped_line_rules import should_ignore_grouped_line
from app.application.normalization.pdf_grouped_section_rules import resolve_grouped_section_hint
from app.application.normalization.pdf_inline_amount_rules import extract_single_trailing_amount_match
from app.application.normalization.pdf_parse_metrics import build_pdf_parse_metrics
from app.application.normalization.pdf_parser_selection import select_parsed_rows
from app.application.normalization.pdf_row_date_rules import parse_row_date
from app.application.normalization.pdf_row_match_rules import (
    extract_leading_date_candidate,
    is_amount_only_row,
    is_date_only_row,
    match_inline_row,
    match_tabular_date_prefix,
)
from app.application.normalization.pdf_signed_amount_rules import compute_hint_signed_amount, compute_tabular_signed_amount
from app.application.normalization.pdf_tabular_profile_rules import (
    find_profile_tabular_amount_tokens,
    is_profile_opening_balance_description,
    profile_date_formats,
    resolve_tabular_profile,
    should_ignore_profile_transaction_description,
    should_import_profile_opening_balance,
)
from app.application.normalization.pdf_tabular_rules import (
    SelectedTabularAmount,
    extract_document_reference,
    select_tabular_amount_token,
    split_spaced_grouped_amount_prefix,
)
from app.application.normalization.pdf_text_rules import should_ignore_line, should_skip_transaction_description
from app.application.normalization.text import normalize_upper_text
from app.application.parsers.pdf import text_extraction
from app.application.parsers.pdf.caixa_invoice_ocr import is_caixa_invoice, parse_caixa_invoice
from app.application.parsers.pdf.caixa_manager_ocr import is_caixa_manager
from app.application.parsers.pdf.empty_statement import has_complete_santander_inactive_summary, has_explicit_no_activity
from app.application.parsers.pdf.generic_title_reports import MESSAGE as TITLE_REPORT_VALIDATION_MESSAGE
from app.application.parsers.pdf.generic_title_reports import parse_native_title_report, parse_ocr_title_report
from app.application.parsers.pdf.grid_controls import grid_control, table_controls, with_grid_controls
from app.application.parsers.pdf.grouped_controls import (
    detached_control,
    grouped_checkpoints,
    include_control_evidence,
    with_grouped_controls,
)
from app.application.parsers.pdf.grouped_description import (
    apply_positioned_descriptions,
    extend_grouped_description,
    repeated_column_indexes,
)
from app.application.parsers.pdf.grouped_pagination import DailyGroups, attach_detail, daily_groups
from app.application.parsers.pdf.history_grid import has_history_grid, parse_history_grid
from app.application.parsers.pdf.late_statement_variants import (
    UNICRED_CARD,
    identify_late_statement,
    parse_late_statement,
    read_unicred_invoice_pages,
)
from app.application.parsers.pdf.layout_specific.ailos_ocr import AILOS_LAYOUT, is_ailos_statement, parse_ailos_ocr
from app.application.parsers.pdf.layout_specific.bradesco_card_web import BRADESCO_CARD_WEB_LAYOUT, BRADESCO_CARD_WEB_PARSER
from app.application.parsers.pdf.layout_specific.bradesco_daily_order import resolve_bradesco_split_day_order
from app.application.parsers.pdf.layout_specific.btg_summary import BTG_SUMMARY_LAYOUT, BTG_SUMMARY_PARSER
from app.application.parsers.pdf.layout_specific.contract import (
    LayoutSpecificParseContext,
    LayoutSpecificParseResult,
)
from app.application.parsers.pdf.layout_specific.digital_credit_card import (
    DIGITAL_CREDIT_CARD_LAYOUT,
    DIGITAL_CREDIT_CARD_PARSER,
)
from app.application.parsers.pdf.layout_specific.itau_monthly_ocr import parse_itau_monthly_ocr
from app.application.parsers.pdf.layout_specific.modern_accounts import BRADESCO_EMPRESAS_LAYOUT
from app.application.parsers.pdf.layout_specific.registry import DEFAULT_PDF_LAYOUT_PARSER_REGISTRY
from app.application.parsers.pdf.layout_specific.santander_ocr import (
    SANTANDER_OCR_LAYOUT,
    is_santander_consolidated_scan,
    parse_santander_ocr,
)
from app.application.parsers.pdf.layout_specific.unicred import (
    UNICRED_MODERN_CURRENT_LAYOUT,
    parse_unicred_textract_rows,
)
from app.application.parsers.pdf.layout_specific.wise import WISE_CURRENCIES
from app.application.parsers.pdf.layout_specific.xp_empresas import XP_LAYOUT, XP_PARSER
from app.application.parsers.pdf.models import PdfParseResult, _ParsedTransaction, _PdfLine, _TabularColumnPositions
from app.application.parsers.pdf.multiline_transaction_assembler import parse_multiline_transaction_rows
from app.application.parsers.pdf.native_accounts_payable import PARSER as ACCOUNTS_PAYABLE_PARSER
from app.application.parsers.pdf.native_cash_columns import parse_native_cash_columns
from app.application.parsers.pdf.native_itau_monthly import PARSER as ITAU_NATIVE_MONTHLY_PARSER
from app.application.parsers.pdf.native_itau_monthly import parse_native_itau_monthly
from app.application.parsers.pdf.native_unicred_grid import UNICRED_NATIVE_COLUMNS_LAYOUT, parse_native_unicred_grid
from app.application.parsers.pdf.ocr_numeric_separator_recovery import parse_with_ocr_separator_recovery
from app.application.parsers.pdf.ocr_statement_controls import parse_controlled_ocr
from app.application.parsers.pdf.page_footers import page_footer_indexes
from app.application.parsers.pdf.period_signed_tables import is_two_date_statement, parse_two_date_statement
from app.application.parsers.pdf.sales_sections import SALES_MESSAGE, has_sales_columns, separate_sales, verify_cash_section
from app.application.parsers.pdf.statement_columns import (
    StatementColumns,
    ambiguous,
    bind_statement_columns,
    check_typed_totals,
    native_column_spacing,
)
from app.application.parsers.pdf.verified_statements import identify_verified_statement, parse_verified_statement
from app.application.parsers.posting_authority import unsettled_posting
from app.application.pdf_document_segmentation import segment_pdf_pages
from app.application.pdf_layout_inference import PdfLayoutInference, infer_pdf_layout
from app.application.pdf_ocr import PDF_OCR_DISABLED_MESSAGE, extract_pdf_page_texts_with_ocr, is_pdf_ocr_enabled
from app.application.textract_extraction_mapper import map_textract_blocks_to_extraction
from app.application.textract_gateway import TextractGateway
from app.application.textract_transaction_adapter import adapt_textract_extraction_to_transactions
from app.application.title_report_detection import identify_title_report
from app.application.unsupported_document_detection import (
    BILLING_REPORT_DOCUMENT_TYPE,
    BILLING_REPORT_USER_MESSAGE,
    INVESTMENT_SUMMARY_DOCUMENT_TYPE,
    INVESTMENT_SUMMARY_USER_MESSAGE,
    PAYMENT_REPORT_DOCUMENT_TYPE,
    PAYMENT_REPORT_USER_MESSAGE,
    detect_unsupported_document_type,
    has_accounts_payable_title,
)

_SANTANDER_IB_EMPRESARIAL_365_MOBILE_GROUPED_LAYOUT = "santander_empresarial_extrato_365_dias_mobile_grouped_v1"
_SANTANDER_CONSOLIDATED_BASIC_LAYOUT = "santander_extrato_consolidado_basico_conta_corrente_v1"
_SANTANDER_CONSOLIDATED_INTELLIGENT_LAYOUT = (
    "santander_negocios_empresas_extrato_consolidado_inteligente_conta_corrente_v1"
)
_SANTANDER_VANGOGH_LAYOUT = "santander_vangogh_resumo_consolidado_conta_corrente_v1"
_SANTANDER_EMPRESARIAL_ACCOUNT_LAYOUT = "santander_empresarial_conta_corrente"
_ASAAS_MOVEMENTS_LAYOUT = "asaas_extrato_conta_digital_movimentacoes_v1"
_BRADESCO_NET_EMPRESA_MONTHLY_LAYOUT = "bradesco_net_empresa_extrato_mensal_por_periodo_v1"
_CAIXA_WEB_PERIOD_LAYOUT = "caixa_extrato_por_periodo_web_v1"
_ITAU_MONTHLY_AUTOMATIC_INVESTMENTS_LAYOUT = (
    "itau_empresas_extrato_mensal_conta_corrente_aplicacoes_automaticas_v1"
)
_ITAU_LANCAMENTOS_LAYOUT = "itau_empresas_extrato_lancamentos_conta_corrente_v1"
_ITAU_COMPLETE_TABLE_LAYOUT = "itau_empresas_extrato_completo_tabela_v1"
_SICREDI_MATRIX_LANDSCAPE_LAYOUT = "sicredi_matricial_paisagem_conta_corrente_v1"
_CREDISIS_DESCENDING_ACCOUNT_LAYOUT = "credisis_extrato_conta_corrente_descendente_v1"
_STONE_CURRENT_ACCOUNT_A4_LAYOUT = "stone_extrato_conta_corrente_a4_v1"
_SICOOB_SISBR_MONOSPACE_DC_LAYOUT = "sicoob_sisbr_extrato_conta_corrente_monospace_valor_dc_v1"
_BRADESCO_SLASH_PAGE_COUNTER_PATTERN = re.compile(r"^\d{1,3}/\d{1,3}$")
_BANK_AGENCY_DEBIT_CREDIT_LAYOUT = "bank_agency_debit_credit_statement_v1"
_INHERITED_TABULAR_DATE_LAYOUTS = {
    _BRADESCO_NET_EMPRESA_MONTHLY_LAYOUT,
    _SANTANDER_CONSOLIDATED_BASIC_LAYOUT,
    _SANTANDER_CONSOLIDATED_INTELLIGENT_LAYOUT,
}


def _normalize_parse_observability_value(value: object) -> int | float | str:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float, str)):
        return value
    return str(value)


def _with_parse_observability(
    result: PdfParseResult,
    **values: object,
) -> PdfParseResult:
    parse_metrics = dict(result.parse_metrics)
    for key, value in values.items():
        if value is not None:
            parse_metrics[key] = _normalize_parse_observability_value(value)
    return replace(result, parse_metrics=parse_metrics)


def _attach_parse_observability(exc: Exception, **values: object) -> Exception:
    observability = dict(getattr(exc, "_parse_observability", {}) or {})
    for key, value in values.items():
        if value is not None:
            observability[key] = _normalize_parse_observability_value(value)
    setattr(exc, "_parse_observability", observability)
    return exc


def _original_visual_provenance(result, original, visual):
    from app.application.visual_page_coverage import possible_movement_dates

    source = result.source_extraction
    if source is not None:
        source = replace(source, document_hash=hashlib.sha256(original).hexdigest(),
                         metrics={**source.metrics, "visual_input_sha256": hashlib.sha256(visual).hexdigest()})
    # Generic OCR can parse the first page as rows and silently lose later
    # column-oriented pages. A review warning cannot make that extraction whole.
    if result.financial_document is None and result.canonical_transactions:
        covered = {row.source_page for row in result.canonical_transactions}
        covered.update(page for row in result.canonical_transactions for page, _ in row.source_line_refs or ())
        # Page-level annex labels do not prove exclusivity: a headerless bank
        # continuation can share a page with a DANFE. Inspect every unread page.
        missing = []
        source_pages = {page.page_number: page for page in source.pages} if source else {}
        for page, text in enumerate(result.source_page_texts or (), 1):
            if page in covered:
                continue
            dates = possible_movement_dates(text, source_pages.get(page))
            if (result.layout.layout_name == "sicoob_modern_printed_cash_columns_v1"
                    and page == len(result.source_page_texts) and page > 1):
                from collections import Counter

                from app.application.parsers.pdf.sicoob_sections import terminal_dates

                proof = terminal_dates(source_pages.get(page), future=bool(result.parse_metrics.get("scheduled_entries_excluded")))
                if proof and Counter(dates) == proof:
                    continue
                if len(dates) >= 2 and len(re.findall(r"\d[\d.]*,\d{2}(?:[CD*]|\b)", text)) >= 2:
                    missing.append(page)
                    continue
            amounts = re.findall(r"\d[\d.]*,\d{2}\b", text)
            if len(dates) >= 2 and len(amounts) >= 2:
                # An independently opened, balanced and closed table with
                # unresolved dates is explicitly excluded, never a covered row.
                if (page in result.excluded_grid_pages and result.parse_metrics.get("partial_statement")
                        and not result.parse_metrics.get("financial_controls_validated")
                        and any("undated_grid_excluded" in r.warnings for r in result.canonical_transactions)):
                    continue
                missing.append(page)
        if missing:
            error = OcrFinancialAmbiguityError(
                f"A leitura visual deixou possíveis movimentos sem extrair nas páginas {', '.join(map(str, missing))}. "
                "Confira essas páginas e envie o extrato original ou uma cópia mais legível.")
            if source is not None:
                setattr(error, "_ocr_source_extraction", source)
            # Preserve the returned layout separately from capture and routing hints.
            setattr(error, "_completed_layout", result.layout)
            raise _attach_parse_observability(error, **{**result.parse_metrics,
                "parser_completed": 1, "unextracted_pages": ",".join(map(str, missing)), "ocr_validation_failed": 1})
    metrics = {**result.parse_metrics, "native_text_layer_ignored":1}
    canonical = result.canonical_transactions
    if not metrics.get("financial_controls_validated"):
        canonical = canonical if canonical is not None else [from_normalized_transaction(row) for row in result.transactions]
        canonical = [replace(row,warnings=list(dict.fromkeys((*row.warnings,"manual_review_recommended")))) for row in canonical]
        metrics.update(build_canonical_quality_metrics(canonical))
        metrics.update(confidence_band="low",export_recommendation="review_recommended",
                       export_recommendation_reason="unverified_visual_recovery")
    return replace(result,parse_metrics=metrics,source_extraction=source,canonical_transactions=canonical)


def _should_skip_ocr_retry_for_native_parse_error(exc: InvalidFileContentError) -> bool:
    detail = str(exc)
    missing_signals_match = re.search(r"missing_signals=([a-z_,-]+)", detail)
    if missing_signals_match is None:
        return False
    missing_signals = {
        item.strip()
        for item in missing_signals_match.group(1).split(",")
        if item.strip()
    }
    if "date_pattern" not in missing_signals:
        return False
    if "amount_pattern" in missing_signals:
        return False
    if "transaction_row_pattern" not in missing_signals:
        return False
    has_amount_like_match = re.search(r"has_amount_like=(\d)", detail)
    return has_amount_like_match is not None and has_amount_like_match.group(1) == "1"


def parse_pdf_transactions(
    raw_bytes: bytes,
    on_ocr_progress: Callable[[int, int], None] | None = None,
    max_ocr_pages: int | None = None,
) -> PdfParseResult:
    try:
        result = _parse_pdf_transactions(raw_bytes, on_ocr_progress, max_ocr_pages)
    except InvalidFileContentError as exc:
        # Early structural readers can fail before the common parser attaches
        # observability. Preserve native evidence just as we preserve OCR.
        if getattr(exc, "_ocr_source_extraction", None) is None:
            from app.application.document_extraction_models import ExtractedLine, ExtractedPage, RawDocumentExtraction

            try:
                pages = _read_native_pdf_page_texts(raw_bytes)
            except InvalidFileContentError:
                pages = []
            if pages:
                text = "\n".join(pages)
                layout_name = identify_late_statement(text) or identify_verified_statement(text) or infer_pdf_layout(text).layout_name
                setattr(exc, "_ocr_source_extraction", RawDocumentExtraction(
                    provider="native_pdf_text", document_hash=hashlib.sha256(raw_bytes).hexdigest(),
                    pages=[ExtractedPage(page_number=p, lines=[
                        ExtractedLine(id=f"native_p{p}_l{n}", page_number=p, line_index=n, text=line)
                        for n, line in enumerate(content.splitlines(), 1)
                    ]) for p, content in enumerate(pages, 1)], metrics={"native_text_detected": 1}))
                existing = dict(getattr(exc, "_parse_observability", {}) or {})
                defaults = dict(native_text_detected=1, textract_attempted=0, extraction_provider="native_pdf_text",
                                page_count=len(pages), layout_inference_name=layout_name)
                setattr(exc, "_parse_observability", {**defaults, **existing})
        raise
    if result.parse_metrics.get("statement_no_activity"):
        page_texts = result.source_page_texts or ()
        if len(page_texts) != _read_pdf_page_count(raw_bytes) or not all(text.strip() for text in page_texts):
            raise InvalidFileContentError("Cannot confirm an empty statement: some PDF pages could not be read.")
    from app.application.transaction_source_regions import bind_transaction_source_regions

    scoped_accounts = any(row.statement_account for row in result.canonical_transactions or ())
    management_report = 'management_ledger_status_category_columns' in (result.financial_document or {}).get('evidence', [])
    issuer = None if scoped_accounts or management_report else resolve_statement_issuer(result.extracted_text)
    if issuer is not None:
        result = replace(result, parse_metrics={**result.parse_metrics, "statement_issuer_source": issuer.source})
    if issuer is not None and result.canonical_transactions is not None:
        # Scoped accounts already carry their own identity. Only unscoped rows
        # inherit the document issuer; the financial reader and values stay intact.
        result = replace(result, canonical_transactions=[
            replace(row, bank_name=issuer.bank_name) if row.statement_account is None else row
            for row in result.canonical_transactions
        ])
    return bind_transaction_source_regions(result, raw_bytes)


def _parse_pdf_transactions(
    raw_bytes: bytes,
    on_ocr_progress: Callable[[int, int], None] | None = None,
    max_ocr_pages: int | None = None,
) -> PdfParseResult:
    from app.application.parsers.pdf.statement_review import statement_review_scope

    with statement_review_scope():
        return _parse_pdf_transactions_with_review(raw_bytes, on_ocr_progress, max_ocr_pages)


def _parse_pdf_transactions_with_review(raw_bytes, on_ocr_progress, max_ocr_pages):
    from app.application.parsers.pdf.statement_review import apply_statement_review

    return apply_statement_review(_parse_pdf_transactions_strict(raw_bytes, on_ocr_progress, max_ocr_pages))


def _business_layout(text):
    return "bradesco" in text.lower() and infer_pdf_layout(text).layout_name == BRADESCO_EMPRESAS_LAYOUT


def _parse_pdf_transactions_strict(
    raw_bytes: bytes,
    on_ocr_progress: Callable[[int, int], None] | None = None,
    max_ocr_pages: int | None = None,
) -> PdfParseResult:
    try:
        reference_month_year = text_extraction.read_pdf_creation_month_year(raw_bytes)
    except InvalidFileContentError as exc:
        if "password" in str(exc).lower():
            raise
        reference_month_year = None
    native_read_error: InvalidFileContentError | None = None
    try:
        native_pages = _read_native_pdf_page_texts(raw_bytes)
    except InvalidFileContentError as exc:
        native_pages = []
        native_read_error = exc
    native_text_detected = bool(native_pages)
    native_quality = assess_native_text_quality(raw_bytes, native_pages)
    quality_metrics = native_quality.metrics()
    textract_enabled = is_textract_enabled()
    textract_forced = is_textract_forced() if textract_enabled else False
    textract_attempted = textract_enabled and (not native_pages or textract_forced or native_quality.requires_visual_extraction)

    if native_quality.requires_visual_extraction:
        _enforce_ocr_page_limit(page_count=_read_pdf_page_count(raw_bytes), max_ocr_pages=max_ocr_pages)
        if not textract_forced and "dense_vector_paths" in native_quality.evidence:
            from app.application.parsers.pdf.outlined_cash_grid import read_outlined_cash_grid

            grid = read_outlined_cash_grid(raw_bytes)
            if grid is not None:
                statement, pages = grid
                result = _build_verified_statement_result(statement, pages)
                return _with_parse_observability(result, native_text_detected=0, textract_attempted=0,
                    extraction_provider="native_pdfium_paths", export_recommendation="review_recommended",
                    export_recommendation_reason="partial_statement", **quality_metrics)
        visual_bytes = prepare_visual_ocr_pdf(raw_bytes)
        if not textract_enabled:
            if not is_pdf_ocr_enabled():
                raise _attach_parse_observability(OcrFinancialAmbiguityError(
                    "Não foi possível validar a camada de texto deste PDF. Reenvie o extrato original baixado da instituição."),
                    native_text_detected=1, textract_attempted=0, **quality_metrics)
            visual_result = _parse_scanned_pdf_with_local_ocr_adapter(visual_bytes, on_ocr_progress=on_ocr_progress)
            visual_result = _original_visual_provenance(visual_result,raw_bytes,visual_bytes)
            return _with_parse_observability(visual_result, native_text_detected=1, textract_attempted=0, **quality_metrics)

    if (native_pages and not native_quality.requires_visual_extraction
            and _business_layout("\n".join(native_pages)) and b"%PDF-" in raw_bytes[:1024]):
        from app.application.parsers.pdf.native_table_source import read_native_table_source

        native = _parse_business_source(read_native_table_source(raw_bytes, preserve_text_objects=True),
                                        native_pages, native=True)
        if not textract_attempted:
            return _with_parse_observability(native, native_text_detected=1, textract_attempted=0,
                                             extraction_provider="native_pdfium_text")
    else:
        native = None
    if textract_attempted:
        _enforce_ocr_page_limit(page_count=len(native_pages), max_ocr_pages=max_ocr_pages)
        try:
            textract_result = _parse_scanned_pdf_with_textract_gateway(
                visual_bytes if native_quality.requires_visual_extraction else raw_bytes)
            if native is not None:
                from app.application.parsers.pdf.layout_specific.business_columns import corroborate

                corroborate(native, textract_result)
            if native_pages and is_two_date_statement("\n".join(native_pages)):
                from app.application.parsers.pdf.native_table_source import read_native_table_source
                from app.application.parsers.pdf.period_signed_tables import corroborate_layers

                corroborate_layers(read_native_table_source(raw_bytes), textract_result)
            if native_quality.requires_visual_extraction:
                textract_result = _original_visual_provenance(textract_result,raw_bytes,visual_bytes)
            return _with_parse_observability(
                textract_result,
                textract_attempted=textract_attempted,
                native_text_detected=native_text_detected,
                **quality_metrics,
            )
        except UnsupportedDocumentContentError as unsupported_error:
            raise _attach_parse_observability(
                unsupported_error,
                textract_attempted=textract_attempted,
                native_text_detected=native_text_detected,
                ocr_retry_skipped=1,
                ocr_retry_skip_reason="unsupported_document_type",
                **quality_metrics,
            )
        except InvalidFileContentError as textract_error:
            if isinstance(textract_error, (UnsupportedDocumentContentError, OcrFinancialAmbiguityError, PdfFinancialValidationError)):
                raise _attach_parse_observability(textract_error, textract_attempted=1,
                    native_text_detected=native_text_detected, **quality_metrics)
            if not is_pdf_ocr_enabled():
                raise _attach_parse_observability(
                    textract_error,
                    textract_attempted=textract_attempted,
                    textract_used=0,
                    textract_error_type=textract_error.__class__.__name__,
                    native_text_detected=native_text_detected,
                    **quality_metrics,
                )
            _enforce_ocr_page_limit(page_count=len(native_pages), max_ocr_pages=max_ocr_pages)
            try:
                fallback_result = _parse_scanned_pdf_with_local_ocr_adapter(
                    visual_bytes if native_quality.requires_visual_extraction else raw_bytes, on_ocr_progress=on_ocr_progress)
                if native is not None:
                    from app.application.parsers.pdf.layout_specific.business_columns import corroborate

                    corroborate(native, fallback_result)
                if native_quality.requires_visual_extraction:
                    fallback_result = _original_visual_provenance(fallback_result,raw_bytes,visual_bytes)
            except InvalidFileContentError as fallback_error:
                raise _attach_parse_observability(
                    fallback_error,
                    textract_attempted=textract_attempted,
                    textract_used=0,
                    textract_error_type=textract_error.__class__.__name__,
                    native_text_detected=native_text_detected,
                    **quality_metrics,
                ) from textract_error
            fallback_metrics = dict(fallback_result.parse_metrics)
            fallback_metrics["textract_used"] = 0
            fallback_metrics["textract_error_type"] = textract_error.__class__.__name__
            return _with_parse_observability(
                PdfParseResult(
                    transactions=fallback_result.transactions,
                    canonical_transactions=fallback_result.canonical_transactions,
                    layout=fallback_result.layout,
                    extracted_text=fallback_result.extracted_text,
                    parse_metrics=fallback_metrics,
                    source_page_texts=fallback_result.source_page_texts,
                    document_parts=fallback_result.document_parts,
                    financial_document=fallback_result.financial_document,
                ),
                textract_attempted=textract_attempted,
                native_text_detected=native_text_detected,
                **quality_metrics,
            )

    from app.application.parsers.pdf.period_report_source import EVIDENCES, parse_period_report_result

    report_identity = detect_financial_report("\n".join(native_pages)) if native_pages else None
    if report_identity == ('cash_flow_report', 'management_ledger_status_category_columns'):
        from app.application.parsers.pdf.management_ledger import parse_management_ledger_result
        from app.application.parsers.pdf.native_table_source import read_native_table_source

        return _with_parse_observability(parse_management_ledger_result(
            read_native_table_source(raw_bytes, preserve_text_objects=True), native=True),
            native_text_detected=1, extraction_provider='native_pdfium_text', textract_attempted=0)
    if report_identity and report_identity[1] in EVIDENCES:
        from app.application.parsers.pdf.native_table_source import read_native_table_source

        return _with_parse_observability(
            parse_period_report_result(read_native_table_source(raw_bytes), report_identity[1], native=True),
            native_text_detected=1, extraction_provider="native_pdf_text", textract_attempted=0)
    if native_pages and detect_financial_report("\n".join(native_pages)) == ("investment_statement", "btg_cdb_positions_and_details"):
        from app.application.parsers.pdf.cdb_position_report import parse_cdb_position_result
        from app.application.parsers.pdf.native_table_source import read_native_table_source

        return _with_parse_observability(parse_cdb_position_result(read_native_table_source(raw_bytes), native=True),
            extraction_provider="native_pdfium_text", native_text_detected=1, textract_attempted=0)
    if native_pages:
        from app.application.document_evidence import parse_evidence_result

        evidence_result = parse_evidence_result(native_pages, native=True)
        if evidence_result is not None:
            return _with_parse_observability(evidence_result, native_text_detected=1,
                                            textract_attempted=0, extraction_provider='native_pdf_text')
        report = detect_financial_report("\n".join(native_pages))
        if report and report[1] in {'portfolio_positions_and_performance','analytic_collection_postings'}:
            return _with_parse_observability(
                parse_financial_pdf_pages(_read_layout_native_pdf_page_texts(raw_bytes), native=True),
                native_text_detected=1, textract_attempted=0, extraction_provider='native_pdf_layout_text')
        if detect_financial_report("\n".join(native_pages)) == ("acquirer_sales_report", "sales_gross_installment_columns"):
            from app.application.parsers.pdf.installment_sales import parse_installment_sales
            from app.application.parsers.pdf.native_table_source import read_native_table_source

            return parse_installment_sales(read_native_table_source(raw_bytes), native_pages, native=True)
        from app.application.parsers.pdf.santander_account_blocks import parse_native_account_blocks
        from app.application.parsers.pdf.statement_blocks import parse_native_blocks
        from app.application.parsers.pdf.statement_components import check_component_accounts

        account_result = parse_native_account_blocks(raw_bytes, native_pages, _build_verified_statement_result)
        if account_result is not None:
            return account_result
        check_component_accounts(native_pages)
        combined = parse_native_blocks(raw_bytes, native_pages,
            lambda raw: _parse_pdf_transactions(raw, on_ocr_progress, max_ocr_pages))
        if combined is not None:
            return combined
        if detect_financial_report("\n".join(native_pages)) == ("investment_statement", "xp_account_web_ledger"):
            from app.application.financial_event_projection import project_financial_document
            from app.application.parsers.pdf.native_table_source import read_native_table_source
            from app.application.parsers.pdf.xp_account_web import parse_xp_account_web

            source = read_native_table_source(raw_bytes)
            document = parse_xp_account_web(source)
            result = project_financial_document(document, native_pages, native=True)
            return _with_parse_observability(replace(result, source_extraction=source),
                native_text_detected=1, textract_attempted=0, extraction_provider="native_pdfium_text", native_coordinates_used=1)
        if detect_financial_report("\n".join(native_pages)) == ("investment_statement", "xp_investment_account_ledger"):
            return _with_parse_observability(parse_financial_pdf_pages(native_pages, native=True),
                native_text_detected=1, textract_attempted=0, extraction_provider="native_pdf_text")
        from app.application.parsers.pdf.settled_payments_report import parse_native_payment_report

        title_result = parse_native_payment_report(raw_bytes, native_pages)
        if title_result is None:
            title_result = parse_native_title_report(raw_bytes, native_pages)
        if title_result is not None:
            return _with_parse_observability(title_result, native_text_detected=1, textract_attempted=0,
                                            extraction_provider="native_pdfium_text")
        from app.application.parsers.pdf.statement_completeness import validate_statement_completeness

        validate_statement_completeness(native_pages)
        from app.application.sweep_statement_detection import PAGBANK, identify_sweep_statement

        if identify_sweep_statement("\n".join(native_pages)) == PAGBANK:
            from app.application.financial_event_projection import project_financial_document
            from app.application.parsers.pdf.native_table_source import read_native_table_source
            from app.application.parsers.pdf.pagbank_financial_ocr import parse_pagbank_financial

            source = read_native_table_source(raw_bytes)
            result = project_financial_document(parse_pagbank_financial(source), native_pages, native=True)
            return _with_parse_observability(replace(result, source_extraction=source,
                source_layout_lines=tuple(tuple(p.lines) for p in source.pages)),
                native_text_detected=1, textract_attempted=0, extraction_provider="native_pdfium_text")
        from app.application.parsers.pdf.itau_complete_table import parse_itau_complete_table

        complete_table = parse_itau_complete_table(raw_bytes, native_pages)
        if complete_table is not None:
            statement, pages, parts, descending = complete_table
            result = replace(_build_verified_statement_result(statement, pages), document_parts=parts)
            if statement.opening_inferred_from:
                # The only printed ledger bound is the dated cash closing.
                result.parse_metrics.pop("verified_opening_balance", None)
                result = _with_parse_observability(result, printed_closing_balance=float(statement.closing))
            elif statement.balance_bounds_unavailable:
                result = _with_parse_observability(
                    result,
                    balance_validation_status="review_required",
                    export_recommendation_reason="combined_cash_investment_balance_not_comparable",
                )
            return _with_parse_observability(result,
                column_dates_descending=int(descending), native_text_detected=1, textract_attempted=0,
                extraction_provider="native_pdf_layout_text")
        from app.application.parsers.pdf.explicit_inactive import read_native_inactive

        inactive_source = read_native_inactive(raw_bytes, native_pages)
        inactive = _explicit_inactive_result(inactive_source[0]) if inactive_source is not None else None
        if inactive is not None:
            inactive = replace(inactive, source_extraction=inactive_source[1],
                               source_layout_lines=tuple(tuple(page.lines) for page in inactive_source[1].pages))
            return _with_parse_observability(inactive, native_text_detected=1, textract_attempted=0,
                                            extraction_provider="native_pdf_text")
        from app.application.parsers.pdf.followup_native_tables import parse_followup_native_tables

        native_table = parse_followup_native_tables(raw_bytes, native_pages)
        if native_table is not None:
            statement, source = native_table
            pages = tuple("\n".join(line.text for line in page.lines) for page in source.pages)
            result = _build_verified_statement_result(statement, pages)
            # BTG's original native text keeps header labels with their values.
            # Column fragments alone can make the print date hide the account.
            header_text = "\n".join(native_pages) if statement.layout == "btg_pactual_conta_corrente_pj_v1" else result.extracted_text
            result = replace(result, extracted_text=header_text, source_extraction=source,
                             source_layout_lines=tuple(tuple(page.lines) for page in source.pages))
            return _with_parse_observability(result, extraction_provider="native_pdfium_text",
                native_text_detected=1, textract_attempted=0, native_coordinates_used=1, extracted_char_count=len(header_text))
        from app.application.parsers.pdf.split_sheet_native import parse_split_sheet_native
        from app.application.structured_statement_detection import CONTA_AZUL, SUMUP_PERIOD, identify_structured_statement

        structured_kind = identify_structured_statement("\n".join(native_pages))
        if structured_kind:
            prepared = (_read_layout_native_pdf_page_texts(raw_bytes)
                        if structured_kind in {CONTA_AZUL, SUMUP_PERIOD} else native_pages)
            if len(prepared) != _read_pdf_page_count(raw_bytes) or not all(page.strip() for page in prepared):
                raise PdfFinancialValidationError("Há uma página sem texto legível. Envie o documento completo.")
            return _with_parse_observability(
                _parse_pdf_transactions_from_page_texts(prepared, preserve_layout_spacing=True,
                    context=LayoutSpecificParseContext(is_native_text=True)),
                extraction_provider="native_pdf_text", native_text_detected=1, textract_attempted=0,
            )

        late_kind = identify_late_statement("\n".join(native_pages))
        if late_kind:
            prepared = (read_unicred_invoice_pages(raw_bytes) if late_kind == UNICRED_CARD
                        else _read_layout_native_pdf_page_texts(raw_bytes))
            statement = parse_late_statement(prepared, late_kind)
            return _with_parse_observability(_build_verified_statement_result(statement, prepared),
                extraction_provider="native_pdfium_text" if late_kind == UNICRED_CARD else "native_pdf_text",
                native_text_detected=1, textract_attempted=0)
        try:
            split_sheet = parse_split_sheet_native(raw_bytes, native_pages)
            if split_sheet is not None:
                statement, source_pages = split_sheet
                return _with_parse_observability(
                    _build_verified_statement_result(statement, source_pages),
                    extraction_provider="native_pdf_text", native_text_detected=1, textract_attempted=0,
                )
            controlled_native = parse_native_cash_columns(raw_bytes, native_pages)
            sequential = controlled_native is None
            if sequential:
                from app.application.parsers.pdf.monthly_text_scope import scoped_text_ledger

                controlled_native = scoped_text_ledger(native_pages)
        except PdfFinancialValidationError as exc:
            raise _attach_parse_observability(exc, native_text_detected=1, textract_attempted=0,
                ocr_retry_skipped=1, ocr_retry_skip_reason="financial_validation_failed")
        if controlled_native is not None:
            statement, source_pages = controlled_native
            return _with_parse_observability(
                _build_verified_statement_result(statement, source_pages),
                selected_parser="layout_specific_native_cash_columns",
                parser_selection_reason=("partial_cash_sequence" if statement.layout == "monthly_cash_fragment_native_v1"
                                         else "sequential_cash_period_selection" if sequential
                                         else "native_cash_columns_period_selection" if statement.excluded_rows
                                         else "native_cash_columns_and_all_printed_totals_validated"),
                extraction_provider="native_pdf_text" if sequential else "native_pdfium_text",
                native_text_detected=1, textract_attempted=0,
            )
        from app.application.parsers.pdf.bb_positioned_cash import parse_bb_positioned_cash
        from app.application.parsers.pdf.native_posting_columns import parse_native_posting_columns
        from app.application.parsers.pdf.positioned_statement import parse_positioned_statement

        # A reader returns None only before claiming its grid. Once claimed,
        # a broken monetary cell must not be reinterpreted as a flat ledger.
        for reader, evidence in (
            (parse_native_posting_columns, "native_text_objects_preserved"),
            (parse_bb_positioned_cash, "printed_history_cells"),
        ):
            grid = reader(raw_bytes, native_pages)
            if grid is None:
                continue
            statement, source = grid
            lines = tuple(tuple(page.lines) for page in source.pages)
            pages = tuple("\n".join(cell.text for cell in page) for page in lines)
            result = _build_verified_statement_result(statement, pages)
            return _with_parse_observability(
                replace(result, source_layout_lines=lines, cash_page_texts=statement.visual_pages or result.cash_page_texts),
                extraction_provider="native_pdfium_text", native_text_detected=1, textract_attempted=0,
                native_coordinates_used=1, **{evidence: 1},
            )
        positioned_statement = parse_positioned_statement(raw_bytes, native_pages)
        if positioned_statement is not None:
            statement, pages = positioned_statement
            return _with_parse_observability(_build_verified_statement_result(statement, pages),
                extraction_provider="native_pdfium_text", native_text_detected=1, textract_attempted=0,
                native_coordinates_used=1, printed_history_cells=1)
        report_identity = detect_financial_report("\n".join(native_pages))
        if report_identity and report_identity[1] in {"pagbank_sales_gross_fee_net_status", "sicoob_sisbr_fixed_income_positions",
                                                      "agora_custody_monthly_positions", "brb_fcbr76_positions"}:
            return _with_parse_observability(
                parse_financial_pdf_pages(_read_layout_native_pdf_page_texts(raw_bytes), native=True),
                extraction_provider="native_pdf_text", native_text_detected=1, textract_attempted=0)
        if report_identity and report_identity[1] in {"btg_fund_positions_and_lots", "btg_investment_cash_ledger"}:
            from app.application.parsers.pdf.btg_fund_positions import read_btg_native_pages

            return _with_parse_observability(
                parse_financial_pdf_pages(read_btg_native_pages(raw_bytes), native=True),
                extraction_provider="native_pdfium_text", native_text_detected=1, textract_attempted=0)
        bb_layouts = {"banco_do_brasil_extrato_conta_corrente_lancamentos_v1",
                      "banco_do_brasil_extrato_conta_corrente_lancamentos_simplificado_v1"}
        if (b"%%EOF" in raw_bytes[-1024:] and (infer_pdf_layout("\n".join(native_pages)).layout_name in bb_layouts
                or identify_verified_statement("\n".join(native_pages)) in bb_layouts)):
            from app.application.parsers.pdf.native_horizontal_text import read_horizontal_native_pages

            prepared = read_horizontal_native_pages(raw_bytes, word_gap_ratio=.2)
            from app.application.parsers.pdf.bb_native_cells import parse_native_signed

            positioned = parse_native_signed(raw_bytes, prepared)
            if positioned is not None:
                statement, source, differences = positioned
                lines = tuple(tuple(page.lines) for page in source.pages)
                pages = tuple("\n".join(line.text for line in page) for page in lines)
                result = _build_verified_statement_result(statement, pages)
                return _with_parse_observability(replace(result, source_extraction=source, source_layout_lines=lines),
                    extraction_provider="native_pdfium_text", native_coordinates_used=1,
                    parser_selection_reason="signed_native_statement_cells", printed_interval_discrepancies=differences,
                    native_text_detected=1, textract_attempted=0)
            if identify_verified_statement("\n".join(prepared)) in bb_layouts:
                try:
                    parsed = _parse_pdf_transactions_from_page_texts(prepared, preserve_layout_spacing=True,
                        context=LayoutSpecificParseContext(is_native_text=True))
                except PdfFinancialValidationError as exc:
                    if not getattr(exc, "native_history_ambiguity", False):
                        raise
                    from app.application.parsers.pdf.native_statement_evidence import same_printed_financial_fields

                    alternative = _read_layout_native_pdf_page_texts(raw_bytes)
                    if len(alternative) != len(prepared) or not same_printed_financial_fields(prepared, alternative):
                        raise
                    parsed = _parse_pdf_transactions_from_page_texts(alternative, preserve_layout_spacing=True,
                        context=LayoutSpecificParseContext(is_native_text=True))
                    return _with_parse_observability(parsed, extraction_provider="native_pdf_layout_text",
                        parser_selection_reason="native_layout_history_association_with_identical_printed_financial_fields",
                        native_text_detected=1, textract_attempted=0)
                return _with_parse_observability(
                    parsed,
                    extraction_provider="native_pdfium_horizontal_text", native_text_detected=1, textract_attempted=0)
        if (identify_verified_statement("\n".join(native_pages))
                or report_identity and report_identity[1] == "sicoob_rem116_period_summary"):
            # These forms print field values out of content-stream order. Layout
            # extraction preserves their association without sending text PDFs to OCR.
            if identify_verified_statement("\n".join(native_pages)) == "recovery_cresol_colmeia_daily_v1":
                from app.application.parsers.pdf.native_horizontal_text import read_horizontal_native_pages

                prepared = read_horizontal_native_pages(raw_bytes)
            else:
                from app.application.parsers.pdf.final_native_statements import BB_ENGLISH, BRB, ITAU
                from app.application.sweep_statement_detection import CAIXA, TRIBANCO

                prepared = (native_pages if identify_verified_statement("\n".join(native_pages)) in {CAIXA, TRIBANCO, BB_ENGLISH, BRB, ITAU}
                            else _read_layout_native_pdf_page_texts(raw_bytes))
            return _with_parse_observability(
                _parse_pdf_transactions_from_page_texts(prepared, preserve_layout_spacing=True,
                    context=LayoutSpecificParseContext(is_native_text=True)),
                extraction_provider="native_pdf_text", native_text_detected=1, textract_attempted=0,
            )
        monthly = parse_native_itau_monthly(raw_bytes, native_pages)
        if monthly is not None:
            layout_name = _ITAU_MONTHLY_AUTOMATIC_INVESTMENTS_LAYOUT
            result = _build_pdf_parse_result(
                parsed_rows=monthly.rows, layout=PdfLayoutInference(layout_name, 0.99, False),
                layout_profile=get_layout_profile(layout_name), selected_parser=ITAU_NATIVE_MONTHLY_PARSER,
                parser_selection_reason=("native_columns_cash_and_investment_controls_require_review" if monthly.validation_failed
                                         else "native_columns_cash_and_investment_controls_validated"),
                inline_decision="not_applicable_layout_specific", tabular_decision="not_applicable_layout_specific",
                columnar_decision="not_applicable_layout_specific", joined_text="\n".join(monthly.source_pages),
                source_page_texts=monthly.source_pages, page_count=len(monthly.source_pages),
                flattened_line_count=sum(len(page.splitlines()) for page in monthly.source_pages),
                invalid_date_candidates_skipped=0, grouped_transactions_count=0,
                inline_candidates_count=0, inline_transactions_count=0,
                tabular_candidates_count=0, tabular_transactions_count=0,
                columnar_candidates_count=0, columnar_transactions_count=0,
                balance_checkpoints={} if monthly.inferred_opening else {0: float(monthly.opening)},
            )
            for posting in result.transactions:
                posting.confirmed_posting = True
            if monthly.aggregate_end:
                result = _with_parse_observability(result, printed_closing_balance=float(monthly.closing),
                    ledger_date=monthly.aggregate_end.isoformat(), ledger_amount=float(monthly.closing),
                    financial_controls_validated=int(not monthly.inferred_opening))
                if monthly.inferred_opening:
                    result = _with_parse_observability(result, derived_opening_balance=float(monthly.opening),
                        opening_inferred_from="closing", confidence_band="low", export_recommendation="review_recommended",
                        balance_validation_status="opening_inferred_from_closing",
                        export_recommendation_reason="opening_inferred_from_closing")
            return _with_parse_observability(
                result,
                native_cash_opening_balance=None if monthly.inferred_opening else float(monthly.opening),
                native_cash_closing_balance=float(monthly.closing),
                posting_currency=monthly.posting_currency,
                document_start=monthly.period[0] if monthly.period else None,
                document_end=monthly.period[1] if monthly.period else None,
                statement_validation_failed=int(monthly.validation_failed),
                extraction_provider="native_pdfium_text", native_text_detected=1, textract_attempted=0,
            )
        if has_complete_santander_inactive_summary(native_pages):
            return _with_parse_observability(
                _empty_statement_result(native_pages, structural=True),
                extraction_provider="native_pdf_text", native_text_detected=1, textract_attempted=0,
            )
        native_grid = parse_native_unicred_grid(raw_bytes, native_pages)
        if native_grid is not None:
            return _with_parse_observability(
                _build_pdf_parse_result(
                    parsed_rows=native_grid.rows,
                    layout=PdfLayoutInference(UNICRED_NATIVE_COLUMNS_LAYOUT, 0.98, False),
                    layout_profile=get_layout_profile(UNICRED_NATIVE_COLUMNS_LAYOUT),
                    selected_parser="layout_specific_unicred_native_columns",
                    parser_selection_reason="native_debit_credit_column_coordinates",
                    inline_decision="not_applicable_layout_specific", tabular_decision="not_applicable_layout_specific",
                    columnar_decision="not_applicable_layout_specific", joined_text="\n".join(native_grid.source_pages),
                    source_page_texts=native_grid.source_pages, page_count=len(native_grid.source_pages),
                    flattened_line_count=sum(len(page.splitlines()) for page in native_grid.source_pages),
                    invalid_date_candidates_skipped=0, grouped_transactions_count=0, inline_candidates_count=0,
                    inline_transactions_count=0, tabular_candidates_count=0, tabular_transactions_count=0,
                    columnar_candidates_count=0, columnar_transactions_count=0,
                    balance_checkpoints=native_grid.balance_checkpoints,
                ),
                extraction_provider="native_pdfium_text", nonfinancial_date_rows_skipped=native_grid.nonfinancial_rows,
                native_text_detected=1, textract_attempted=0,
                **({"printed_opening_balance": native_grid.balance_checkpoints[0]}
                   if 0 in native_grid.balance_checkpoints else {}),
            )
    if native_read_error is None and not native_pages:
        return _retry_insufficient_native_text_with_ocr(
            raw_bytes,
            on_ocr_progress=on_ocr_progress,
            max_ocr_pages=max_ocr_pages,
            textract_attempted=textract_attempted,
            native_text_detected=native_text_detected,
        )

    if native_read_error is not None and max_ocr_pages is not None:
        _enforce_ocr_page_limit(page_count=_read_pdf_page_count(raw_bytes), max_ocr_pages=max_ocr_pages)
    if on_ocr_progress is None:
        page_texts = _extract_pdf_page_texts(raw_bytes)
    else:
        page_texts = _extract_pdf_page_texts(raw_bytes, on_ocr_progress)
    using_native_text = bool(native_pages) and page_texts == native_pages
    try:
        context = LayoutSpecificParseContext(reference_month_year=reference_month_year, is_native_text=using_native_text)
        if using_native_text:
            from app.application.parsers.pdf.statement_components import native_component_pages

            page_texts = native_component_pages(raw_bytes, page_texts)
            from app.application.parsers.pdf.layout_specific.nubank_daily import NUBANK_LAYOUT, has_nubank_daily_controls
            joined = "\n".join(page_texts)
            if infer_pdf_layout(joined).layout_name == NUBANK_LAYOUT and has_nubank_daily_controls(joined):
                from app.application.parsers.pdf.native_table_source import read_native_table_source
                context = replace(context, source_extraction=read_native_table_source(raw_bytes))
        primary_result = _parse_pdf_transactions_from_page_texts(
            native_column_spacing(raw_bytes, page_texts) if using_native_text else page_texts, context=context,
        )
    except InvalidFileContentError as native_parse_error:
        if isinstance(
            native_parse_error,
            (CrossPageTransactionSplitError, UnsupportedDocumentContentError, PdfFinancialValidationError),
        ):
            skip_reason = (
                "cross_page_transaction_split"
                if isinstance(native_parse_error, CrossPageTransactionSplitError)
                else "unsupported_document_type"
            )
            if isinstance(native_parse_error, PdfFinancialValidationError):
                skip_reason = "financial_validation_failed"
            raise _attach_parse_observability(
                native_parse_error,
                textract_attempted=textract_attempted,
                native_text_detected=native_text_detected,
                ocr_retry_skipped=1,
                ocr_retry_skip_reason=skip_reason,
            )
        if not using_native_text:
            raise _attach_parse_observability(
                native_parse_error,
                textract_attempted=textract_attempted,
                native_text_detected=native_text_detected,
            )
        native_layout_result = _try_parse_native_layout_text(
            raw_bytes=raw_bytes,
            baseline_text="\n".join(page_texts),
            reference_month_year=reference_month_year,
        )
        if native_layout_result is not None:
            return _with_parse_observability(
                _complete_native_histories(raw_bytes, native_layout_result),
                native_layout_recovery=1,
                textract_attempted=textract_attempted,
                native_text_detected=native_text_detected,
            )
        return _retry_native_parse_failure_with_ocr(
            raw_bytes,
            native_pages=native_pages,
            native_parse_error=native_parse_error,
            on_ocr_progress=on_ocr_progress,
            max_ocr_pages=max_ocr_pages,
            textract_attempted=textract_attempted,
            native_text_detected=native_text_detected,
            reference_month_year=reference_month_year,
        )
    # A representation with extra scheduled rows must not win on row count.
    if primary_result.financial_document is not None or primary_result.parse_metrics.get("sales_rows_excluded_count") or (
            primary_result.layout.layout_name == "generic_statement_ptbr"
            and primary_result.parse_metrics.get("scheduled_entries_excluded")):
        return _with_parse_observability(primary_result, textract_attempted=textract_attempted,
                                         native_text_detected=native_text_detected)
    if using_native_text and (context.source_extraction is None or primary_result.parse_metrics.get("selected_parser") == "grouped"):
        primary_result = _maybe_upgrade_native_parse_with_layout_text(raw_bytes=raw_bytes, baseline_result=primary_result)
        primary_result = _complete_native_histories(raw_bytes, primary_result)
    if (using_native_text and primary_result.parse_metrics.get("selected_parser") == "layout_specific_bradesco_net_empresa"
            and b"%PDF-" in raw_bytes[:1024]):
        from app.application.parsers.pdf.layout_specific.bradesco_net_empresa import validate_cash_visibility
        from app.application.parsers.pdf.native_table_source import read_native_table_source

        validate_cash_visibility(read_native_table_source(raw_bytes, preserve_text_objects=True))
    primary_result = _with_parse_observability(
        primary_result,
        textract_attempted=textract_attempted,
        native_text_detected=native_text_detected,
        ocr_retry_reason="native_text_extraction_failed" if native_read_error is not None else None,
    )

    if not using_native_text or primary_result.parse_metrics.get("selected_parser") == "daily_components":
        return primary_result
    if not _should_try_ocr_reparse(primary_result, page_count=len(native_pages)):
        return primary_result
    if not is_pdf_ocr_enabled():
        return primary_result
    _enforce_ocr_page_limit(page_count=len(native_pages), max_ocr_pages=max_ocr_pages)

    ocr_pages = _extract_pdf_page_texts_with_ocr(raw_bytes, on_ocr_progress=on_ocr_progress)
    if not ocr_pages:
        return primary_result

    try:
        ocr_result = _parse_ocr_text_pages(
            ocr_pages, context=LayoutSpecificParseContext(reference_month_year=reference_month_year)
        )
    except InvalidFileContentError as ocr_error:
        raise _attach_parse_observability(
            ocr_error,
            textract_attempted=textract_attempted,
            native_text_detected=native_text_detected,
        )
    ocr_result = _with_parse_observability(
        ocr_result,
        textract_attempted=textract_attempted,
        native_text_detected=native_text_detected,
    )
    if _is_better_parse_result(candidate=ocr_result, baseline=primary_result):
        return ocr_result
    return primary_result


def _retry_insufficient_native_text_with_ocr(
    raw_bytes: bytes,
    *,
    on_ocr_progress: Callable[[int, int], None] | None,
    max_ocr_pages: int | None,
    textract_attempted: bool,
    native_text_detected: bool,
) -> PdfParseResult:
    if not is_pdf_ocr_enabled():
        raise _attach_parse_observability(
            InvalidFileContentError(PDF_OCR_DISABLED_MESSAGE),
            textract_attempted=textract_attempted,
            native_text_detected=native_text_detected,
        )
    if max_ocr_pages is not None:
        _enforce_ocr_page_limit(page_count=_read_pdf_page_count(raw_bytes), max_ocr_pages=max_ocr_pages)

    ocr_pages = _extract_pdf_page_texts_with_ocr(raw_bytes, on_ocr_progress=on_ocr_progress)
    if not ocr_pages:
        raise _attach_parse_observability(
            InvalidFileContentError(PDF_OCR_DISABLED_MESSAGE),
            textract_attempted=textract_attempted,
            native_text_detected=native_text_detected,
        )

    try:
        reference_month_year = text_extraction.read_pdf_creation_month_year(raw_bytes)
        ocr_result = _parse_ocr_text_pages(
            ocr_pages, context=LayoutSpecificParseContext(reference_month_year=reference_month_year)
        )
    except InvalidFileContentError as ocr_error:
        raise _attach_parse_observability(
            ocr_error,
            textract_attempted=textract_attempted,
            native_text_detected=native_text_detected,
        )
    parse_metrics = dict(ocr_result.parse_metrics)
    parse_metrics["ocr_retry_reason"] = "insufficient_native_text"
    if ocr_result.source_extraction is not None:
        return _with_parse_observability(
            replace(ocr_result, parse_metrics=parse_metrics), extraction_provider=ocr_result.source_extraction.provider,
            textract_attempted=textract_attempted, native_text_detected=native_text_detected,
        )
    return _with_parse_observability(
        PdfParseResult(
            transactions=ocr_result.transactions,
            canonical_transactions=ocr_result.canonical_transactions,
            layout=ocr_result.layout,
            extracted_text=ocr_result.extracted_text,
            parse_metrics=parse_metrics,
            source_page_texts=ocr_result.source_page_texts,
            financial_document=ocr_result.financial_document,
        ),
        textract_attempted=textract_attempted,
        native_text_detected=native_text_detected,
    )


def _retry_native_parse_failure_with_ocr(
    raw_bytes: bytes,
    *,
    native_pages: list[str],
    native_parse_error: InvalidFileContentError,
    on_ocr_progress: Callable[[int, int], None] | None,
    max_ocr_pages: int | None,
    textract_attempted: bool,
    native_text_detected: bool,
    reference_month_year: tuple[int, int] | None,
) -> PdfParseResult:
    if not is_pdf_ocr_enabled():
        raise _attach_parse_observability(
            native_parse_error,
            textract_attempted=textract_attempted,
            native_text_detected=native_text_detected,
        )
    if _should_skip_ocr_retry_for_native_parse_error(native_parse_error):
        raise _attach_parse_observability(
            native_parse_error,
            textract_attempted=textract_attempted,
            native_text_detected=native_text_detected,
            ocr_retry_skipped=1,
            ocr_retry_skip_reason="native_date_pattern_only",
        )
    _enforce_ocr_page_limit(page_count=len(native_pages), max_ocr_pages=max_ocr_pages)

    ocr_pages = _extract_pdf_page_texts_with_ocr(raw_bytes, on_ocr_progress=on_ocr_progress)
    if not ocr_pages:
        raise _attach_parse_observability(
            native_parse_error,
            textract_attempted=textract_attempted,
            native_text_detected=native_text_detected,
        )

    try:
        ocr_result = _parse_ocr_text_pages(
            ocr_pages, context=LayoutSpecificParseContext(reference_month_year=reference_month_year)
        )
    except InvalidFileContentError as ocr_error:
        raise _attach_parse_observability(
            ocr_error,
            textract_attempted=textract_attempted,
            native_text_detected=native_text_detected,
        ) from native_parse_error
    parse_metrics = dict(ocr_result.parse_metrics)
    parse_metrics["ocr_retry_reason"] = "native_parse_failed"
    return _with_parse_observability(
        PdfParseResult(
            transactions=ocr_result.transactions,
            canonical_transactions=ocr_result.canonical_transactions,
            layout=ocr_result.layout,
            extracted_text=ocr_result.extracted_text,
            parse_metrics=parse_metrics,
            source_page_texts=ocr_result.source_page_texts,
            financial_document=ocr_result.financial_document,
        ),
        textract_attempted=textract_attempted,
        native_text_detected=native_text_detected,
    )


def _extract_pdf_page_texts_with_ocr(
    raw_bytes: bytes,
    *,
    on_ocr_progress: Callable[[int, int], None] | None,
) -> list[str]:
    if on_ocr_progress is None:
        return extract_pdf_page_texts_with_ocr(raw_bytes)
    return extract_pdf_page_texts_with_ocr(raw_bytes, on_ocr_progress)


def _enforce_ocr_page_limit(*, page_count: int, max_ocr_pages: int | None) -> None:
    if max_ocr_pages is None:
        return
    safe_limit = max(1, int(max_ocr_pages))
    safe_pages = max(0, int(page_count))
    if safe_pages > safe_limit:
        raise MaxPagesPerFileExceededError(pages_count=safe_pages, max_pages_per_file=safe_limit)


def is_textract_enabled() -> bool:
    raw = os.getenv("TEXTRACT_ENABLED", "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def is_textract_forced() -> bool:
    raw = os.getenv("TEXTRACT_FORCE", "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _parse_scanned_pdf_with_textract_gateway(raw_bytes: bytes) -> PdfParseResult:
    from app.application.parsers.pdf.bb_cash_ocr import is_bb_cash_ocr
    from app.application.parsers.pdf.daily_cd_fragment_ocr import is_daily_cd_fragment
    from app.application.parsers.pdf.final_ocr_statements import identify_final_ocr
    from app.application.parsers.pdf.sicredi_combined_ocr import is_sicredi_combined
    from app.application.parsers.pdf.uniprime_ocr import is_uniprime_statement
    from app.application.structured_statement_detection import is_bradesco_monthly_ocr
    from app.application.sweep_statement_detection import identify_sweep_statement

    gateway = TextractGateway()
    gateway_result = gateway.analyze_pdf(raw_bytes=raw_bytes)
    extraction = map_textract_blocks_to_extraction(
        document_hash=str(gateway_result.get("document_hash") or ""),
        blocks=list(gateway_result.get("blocks") or []),
        page_count=int(gateway_result.get("page_count") or 0),
        operation_id=str(gateway_result.get("job_id") or "") or None,
    )
    observe("source", source=extraction)
    gateway_metrics = dict(gateway_result.get("metrics") or {})
    textract_mode = str(gateway_metrics.get("textract_mode") or "").strip().lower()
    _validate_ocr_statement_source(extraction)
    source_pages = _textract_page_texts(extraction)
    if _business_layout("\n".join(source_pages)):
        try:
            result = _parse_business_source(extraction, source_pages)
        except InvalidFileContentError as exc:
            setattr(exc, "_ocr_source_extraction", extraction)
            raise
        return _with_parse_observability(result, extraction_provider="aws_textract", textract_used=1,
                                         textract_mode=textract_mode, page_count=len(source_pages))
    from app.application.parsers.pdf.santander_account_blocks import parse_ocr_account_blocks

    accounts = parse_ocr_account_blocks(extraction, _parse_textract_text_pages_impl, _build_verified_statement_result)
    if accounts is not None:
        from app.application.parsers.pdf.statement_review import apply_statement_review

        return _with_parse_observability(apply_statement_review(accounts), textract_mode=textract_mode,
                                         textract_used=1, extraction_provider="aws_textract")
    inactive = _explicit_inactive_result(source_pages, extraction=extraction)
    if inactive is not None:
        return replace(inactive, source_extraction=extraction,
                       source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages))
    segmentation = segment_pdf_pages(_textract_page_texts(extraction))
    daily_fragment = is_daily_cd_fragment(extraction)
    cash_report = detect_financial_report("\n".join(_textract_page_texts(extraction))) in {
        ("investment_statement", "btg_investment_cash_ledger"), ("investment_statement", "btg_cdb_positions_and_details"),
        ("cash_flow_report", "management_ledger_status_category_columns")}
    two_dates = is_two_date_statement("\n".join(_textract_page_texts(extraction)))
    history_grid = has_history_grid("\n".join(source_pages))
    if daily_fragment or cash_report or two_dates or history_grid:
        segmentation = replace(segmentation, page_texts=_textract_page_texts(extraction), parts=[])
    statement_extraction = extraction
    if segmentation.parts:
        from app.application.parsers.pdf.ocr_positioned_ledger import check_segmented_grid

        check_segmented_grid(extraction, segmentation)
        statement_extraction = replace(extraction, pages=[
            page for page in extraction.pages if segmentation.page_texts[page.page_number - 1]
        ])
    is_monthly = infer_pdf_layout("\n".join(segmentation.page_texts)).layout_name == _ITAU_MONTHLY_AUTOMATIC_INVESTMENTS_LAYOUT
    if (textract_mode == "text" or two_dates or daily_fragment or is_monthly or history_grid
            or is_bradesco_monthly_ocr("\n".join(_textract_page_texts(extraction)))
            or identify_final_ocr("\n".join(_textract_page_texts(extraction)))
            or is_sicredi_combined("\n".join(_textract_page_texts(extraction)))
            or identify_sweep_statement("\n".join(_textract_page_texts(extraction)))
            or "SICOOB SISBR" in normalize_upper_text("\n".join(_textract_page_texts(extraction)))
            or is_bb_cash_ocr("\n".join(_textract_page_texts(extraction)))
            or is_uniprime_statement("\n".join(_textract_page_texts(extraction)))
            or has_explicit_no_activity(segmentation.page_texts)
            or infer_pdf_layout("\n".join(segmentation.page_texts)).layout_name in {
                _STONE_CURRENT_ACCOUNT_A4_LAYOUT, "nubank_statement_ptbr", "banco_inter_extrato_conta_corrente_saldo_transacao_v1",
                "btg_pactual_conta_corrente_pj_v1",
            }
            or is_caixa_manager(statement_extraction)
            or is_ailos_statement(statement_extraction)
            or is_santander_consolidated_scan(statement_extraction)
            or detect_financial_report("\n".join(segmentation.page_texts))
            or has_sales_columns(segmentation.page_texts)):
        try:
            try:
                if history_grid:
                    text_mode_result = _parse_scanned_pdf_with_textract_text_pages(statement_extraction, history_pdf=raw_bytes)
                else:
                    text_mode_result = _parse_scanned_pdf_with_textract_text_pages(statement_extraction)
            except PdfFinancialValidationError as missing:
                if not getattr(missing, "bb_missing_printed_direction", False) or segmentation.parts:
                    raise
                from app.application.parsers.pdf.bb_printed_marks import recover_printed_marks

                verified = recover_printed_marks(raw_bytes, statement_extraction)
                if verified is None:
                    observe("original_error_propagated")
                    raise
                observe("printed_recovered", block=verified.rows)
                text_mode_result = _build_verified_statement_result(verified, _textract_page_texts(statement_extraction))
                text_mode_result = _with_parse_observability(
                    text_mode_result, export_recommendation="review_recommended",
                    export_recommendation_reason="printed_ocr_cells_recovered",
                    printed_ocr_cells_recovered=sum(
                        len({"ocr_direction_from_printed_shape", "ocr_position_from_printed_shape"}.intersection(row.warnings))
                        for row in verified.rows),
                )
        except InvalidFileContentError as exc:
            # Textract succeeded; a later financial validation is not a failure
            # to run OCR. Keep these facts in both failure logs and captures.
            setattr(exc, "_ocr_source_extraction", extraction)
            raise _attach_parse_observability(exc, textract_attempted=1, textract_used=1,
                extraction_provider="aws_textract", page_count=len(extraction.pages),
                ocr_result_received=1, ocr_validation_failed=1) from exc
        text_mode_metrics = dict(text_mode_result.parse_metrics)
        text_mode_metrics["extraction_provider"] = "aws_textract"
        text_mode_metrics["textract_enabled"] = 1
        text_mode_metrics["textract_used"] = 1
        text_mode_metrics["page_count"] = len(extraction.pages)
        for key, value in gateway_metrics.items():
            text_mode_metrics[str(key)] = value
        return replace(
            text_mode_result,
            parse_metrics=text_mode_metrics,
            source_page_texts=_textract_page_texts(extraction),
            source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages),
            source_extraction=extraction,
            document_parts=_ocr_parts(segmentation.parts, text_mode_result),
        )
    try:
        result = parse_with_ocr_separator_recovery(statement_extraction, lambda current: _parse_textract_tables(current, gateway_metrics))
    except InvalidFileContentError as exc:
        setattr(exc, "_ocr_source_extraction", extraction)
        layout = infer_pdf_layout("\n".join(_textract_page_texts(extraction)))
        raise _attach_parse_observability(exc, textract_attempted=1, textract_used=1,
            extraction_provider="aws_textract", page_count=len(extraction.pages), ocr_result_received=1,
            ocr_validation_failed=1, layout_inference_name=layout.layout_name,
            layout_inference_confidence=layout.confidence) from exc
    return replace(result, source_page_texts=_textract_page_texts(extraction), source_extraction=extraction,
                   source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages), document_parts=segmentation.parts or None)


def _parse_business_source(source, pages, *, native=False):
    from app.application.parsers.pdf.layout_specific.business_columns import visual_pages
    from app.application.parsers.pdf.statement_columns import ambiguous

    text, visual = visual_pages(source, pages)
    parsed = _parse_pdf_transactions_from_page_texts(
        text, preserve_layout_spacing=True,
        context=LayoutSpecificParseContext(is_native_text=native, source_extraction=visual))
    if parsed.layout.layout_name != BRADESCO_EMPRESAS_LAYOUT or not parsed.canonical_transactions:
        raise ambiguous(1)
    return replace(parsed, source_extraction=visual, source_layout_lines=tuple(tuple(p.lines) for p in visual.pages))


def _parse_textract_tables(extraction, gateway_metrics) -> PdfParseResult:
    from app.application.ocr_cash_statement import maybe_parse_shared_cash
    from app.application.parsers.pdf.fund_sections import cash_pages_outside_funds
    from app.application.parsers.pdf.statement_columns import has_statement_columns

    pages = _textract_page_texts(extraction)
    if _business_layout("\n".join(pages)):
        return _parse_business_source(extraction, pages)
    shared = maybe_parse_shared_cash(extraction)
    if shared is not None:
        return shared
    from app.application.parsers.pdf.reviewed_cash_columns import cash_block_periods
    from app.application.parsers.pdf.statement_blocks import (
        combine_statement_results,
        parse_cash_continuation,
        slice_extraction,
        statement_blocks,
    )

    periods = cash_block_periods(pages, source=extraction)
    blocks = statement_blocks(pages, cash_periods=periods)
    if blocks:
        results = []
        for block in blocks:
            local = slice_extraction(extraction, block)
            continued = parse_cash_continuation(pages, block, periods, source=local)
            results.append(continued or _parse_textract_tables(local, gateway_metrics))
        return combine_statement_results(results, blocks, pages, original_extraction=extraction)
    scoped = cash_pages_outside_funds(pages)
    if scoped is not pages or (not any(page.tables for page in extraction.pages)
                               and has_statement_columns(_flatten_statement_lines(list(pages)))):
        # The line window fallback has no column semantics. A recognized
        # ledger must keep its header, including after a table OCR request.
        parsed = _parse_pdf_transactions_from_page_texts(list(scoped), context=LayoutSpecificParseContext(source_extraction=extraction))
        if scoped is pages:
            return parsed
        return replace(parsed, source_page_texts=tuple(pages), cash_page_texts=tuple(scoped))
    adapted = adapt_textract_extraction_to_transactions(extraction)
    inferred_layout = infer_pdf_layout(adapted.extracted_text)
    canonical_transactions = adapted.canonical_transactions
    balance_checked_count, balance_failed_count = annotate_balance_consistency(canonical_transactions)
    canonical_quality_metrics = build_canonical_quality_metrics(canonical_transactions)
    flattened_line_count = sum(len(page.lines) for page in extraction.pages)
    parse_metrics = build_pdf_parse_metrics(
        page_count=len(extraction.pages),
        extracted_char_count=len(adapted.extracted_text),
        flattened_line_count=flattened_line_count,
        grouped_transactions_count=len(adapted.transactions),
        inline_candidates_count=0,
        inline_transactions_count=0,
        tabular_candidates_count=int(adapted.parse_metrics.get("transaction_count", len(adapted.transactions))),
        tabular_transactions_count=len(adapted.transactions),
        columnar_candidates_count=0,
        columnar_transactions_count=0,
        selected_parser=str(adapted.parse_metrics.get("selected_parser") or "textract_table"),
        parser_selection_reason="textract",
        inline_decision="",
        tabular_decision="",
        columnar_decision="",
        layout_used_fallback=inferred_layout.used_fallback,
        balance_consistency_checked=balance_checked_count,
        balance_consistency_failed=balance_failed_count,
        canonical_quality_metrics=canonical_quality_metrics,
    )
    parse_metrics["extraction_provider"] = "aws_textract"
    parse_metrics["textract_enabled"] = 1
    parse_metrics["textract_used"] = 1
    for key, value in gateway_metrics.items():
        parse_metrics[str(key)] = value
    return PdfParseResult(
        transactions=adapted.transactions,
        canonical_transactions=canonical_transactions,
        layout=inferred_layout,
        extracted_text=adapted.extracted_text,
        parse_metrics=parse_metrics,
        source_page_texts=_textract_page_texts(extraction),
        source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages),
        source_extraction=extraction,
    )


def _textract_page_texts(extraction) -> tuple[str, ...]:
    pages = {page.page_number: page for page in extraction.pages}
    return tuple(
        "\n".join(
            line.text
            for line in sorted(pages[page_number].lines, key=lambda value: value.line_index)
            if line.text
        ) if page_number in pages else ""
        for page_number in range(1, max(pages, default=0) + 1)
    )


def _validate_ocr_statement_source(extraction):
    """Validate before segmentation/table adapters and preserve successful OCR."""
    from app.application.parsers.pdf.statement_completeness import validate_statement_completeness
    from app.application.structured_statement_detection import BRADESCO_MONTHLY_OCR, is_bradesco_monthly_ocr

    pages = _textract_page_texts(extraction)
    try:
        validate_statement_completeness(pages)
        if "02RETORNO01COBRANCA" in normalize_upper_text("\n".join(pages)):
            classification = classify_document_type("extracted.pdf", b"", extracted_text="\n".join(pages))
            if classification.document_type == "bank_collection_return":
                enforce_document_routing(classification)
    except InvalidFileContentError as exc:
        setattr(exc, "_ocr_source_extraction", extraction)
        layout = infer_pdf_layout("\n".join(pages))
        if is_bradesco_monthly_ocr("\n".join(pages)):
            layout = PdfLayoutInference(BRADESCO_MONTHLY_OCR, .99, False)
        raise _attach_parse_observability(exc, textract_attempted=1, textract_used=1,
            extraction_provider="aws_textract", page_count=len(extraction.pages), ocr_result_received=1,
            ocr_validation_failed=1, layout_inference_name=layout.layout_name,
            layout_inference_confidence=layout.confidence) from exc


def _parse_scanned_pdf_with_textract_text_pages(extraction, *, history_pdf=None) -> PdfParseResult:
    from app.application.parsers.pdf.statement_review import statement_review_scope

    with statement_review_scope():
        if history_pdf is not None:
            from app.application.parsers.pdf.statement_review import apply_statement_review

            return apply_statement_review(_history_result(extraction, pdf_bytes=history_pdf))
        return _parse_scanned_pdf_with_textract_text_pages_review(extraction)


def _parse_scanned_pdf_with_textract_text_pages_review(extraction):
    from app.application.parsers.pdf.statement_review import apply_statement_review

    return apply_statement_review(_parse_scanned_pdf_with_textract_text_pages_strict(extraction))


def _parse_scanned_pdf_with_textract_text_pages_strict(extraction) -> PdfParseResult:
    from app.application.parsers.pdf.daily_cd_fragment_ocr import is_daily_cd_fragment
    from app.application.structured_statement_detection import is_bradesco_monthly_ocr

    _validate_ocr_statement_source(extraction)
    if has_history_grid("\n".join(_textract_page_texts(extraction))):
        return _history_result(extraction)
    if detect_financial_report('\n'.join(_textract_page_texts(extraction))) == (
            'cash_flow_report', 'management_ledger_status_category_columns'):
        from app.application.parsers.pdf.management_ledger import parse_management_ledger_result

        return parse_management_ledger_result(extraction)
    from app.application.parsers.pdf.santander_account_blocks import parse_ocr_account_blocks

    accounts = parse_ocr_account_blocks(extraction, _parse_textract_text_pages_impl, _build_verified_statement_result)
    if accounts is not None:
        return accounts
    inactive = _explicit_inactive_result(_textract_page_texts(extraction), extraction=extraction)
    if inactive is not None:
        return replace(inactive, source_extraction=extraction,
                       source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages))
    cash_report = detect_financial_report("\n".join(_textract_page_texts(extraction))) in {
        ("investment_statement", "btg_investment_cash_ledger"), ("investment_statement", "btg_cdb_positions_and_details")}
    if (is_two_date_statement("\n".join(_textract_page_texts(extraction)))
            or is_bradesco_monthly_ocr("\n".join(_textract_page_texts(extraction))) or is_daily_cd_fragment(extraction) or cash_report):
        # An unreadable continuation is evidence of an incomplete ledger. Keep
        # every physical page for the strict reader, before appendix filtering.
        result = _parse_textract_text_pages(extraction)
        return replace(result, source_extraction=extraction, source_page_texts=_textract_page_texts(extraction),
                       source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages))
    segmentation = segment_pdf_pages(_textract_page_texts(extraction))
    statement_extraction = extraction
    if segmentation.parts:
        from app.application.parsers.pdf.ocr_positioned_ledger import check_segmented_grid

        check_segmented_grid(extraction, segmentation)
        statement_extraction = replace(extraction, pages=[
            page for page in extraction.pages if segmentation.page_texts[page.page_number - 1]
        ])
    result = parse_with_ocr_separator_recovery(statement_extraction, _parse_textract_text_pages)
    return replace(result, source_page_texts=segmentation.source_page_texts,
                   source_extraction=extraction, source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages),
                   parse_metrics={**result.parse_metrics, "page_count": len(segmentation.source_page_texts)},
                   document_parts=_ocr_parts(segmentation.parts, result))


def _ocr_parts(parts, result):
    if result.parse_metrics.get("statement_blocks_count"):
        return (result.document_parts or []) + [part for part in parts or [] if not part.get("included_in_statement")]
    return include_control_evidence(parts, result)


def _parse_textract_text_pages(extraction) -> PdfParseResult:
    from app.application.parsers.pdf.statement_review import statement_review_attempt

    with statement_review_attempt():
        return _parse_textract_text_pages_attempt(extraction)


def _parse_textract_text_pages_attempt(extraction) -> PdfParseResult:
    from app.application.parsers.pdf.reviewed_cash_columns import cash_block_periods
    from app.application.parsers.pdf.statement_blocks import (
        combine_statement_results,
        parse_cash_continuation,
        slice_extraction,
        statement_blocks,
    )
    from app.application.parsers.pdf.statement_review import apply_statement_review

    pages = _textract_page_texts(extraction)
    periods = cash_block_periods(pages, source=extraction)
    blocks = statement_blocks(pages, cash_periods=periods)
    if blocks:
        results = []
        for block in blocks:
            local = slice_extraction(extraction, block)
            continued = parse_cash_continuation(pages, block, periods, source=local)
            results.append(continued or _parse_textract_text_pages(local))
        return apply_statement_review(combine_statement_results(results, blocks, pages, original_extraction=extraction))

    try:
        return apply_statement_review(_parse_textract_text_pages_impl(extraction))
    except InvalidFileContentError as exc:
        layout = infer_pdf_layout("\n".join(_textract_page_texts(extraction)))
        if is_santander_consolidated_scan(extraction):
            layout = PdfLayoutInference(SANTANDER_OCR_LAYOUT, .99, False)
        existing = dict(getattr(exc, "_parse_observability", {}) or {})
        defaults = dict(layout_inference_name=layout.layout_name, layout_inference_confidence=layout.confidence,
                        extraction_provider="aws_textract", textract_attempted=1, textract_used=1,
                        page_count=len(extraction.pages), ocr_result_received=1, ocr_validation_failed=1)
        setattr(exc, "_parse_observability", {**defaults, **existing})
        setattr(exc, "_ocr_source_extraction", extraction)
        raise


def _two_date_result(extraction, pages):
    from app.application.parsers.pdf.statement_review import apply_statement_review

    result = _build_verified_statement_result(parse_two_date_statement(pages, extraction), pages)
    return replace(_with_parse_observability(apply_statement_review(result), physical_row_order=1), source_extraction=extraction,
                   source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages))


def _parse_textract_text_pages_impl(extraction) -> PdfParseResult:
    from app.application.parsers.pdf.btg_pj_ocr import parse_btg_pj
    from app.application.sweep_statement_detection import PAGBANK, identify_sweep_statement

    page_texts = list(_textract_page_texts(extraction))
    _validate_ocr_statement_source(extraction)
    if not any(page_texts):
        raise InvalidFileContentError("Nao foi possivel extrair transacoes do OCR para revisao.")
    joined_text = "\n".join(page_texts)
    if _business_layout(joined_text):
        return _parse_business_source(extraction, page_texts)
    if is_two_date_statement(joined_text):
        return _two_date_result(extraction, page_texts)
    from app.application.parsers.pdf.period_report_source import EVIDENCES, parse_period_report_result

    report_identity = detect_financial_report(joined_text)
    if report_identity and report_identity[1] in EVIDENCES:
        return parse_period_report_result(extraction, report_identity[1])
    if detect_financial_report(joined_text) == ("investment_statement", "btg_cdb_positions_and_details"):
        from app.application.parsers.pdf.cdb_position_report import parse_cdb_position_result

        return parse_cdb_position_result(extraction)
    from app.application.parsers.pdf.daily_balance_groups import is_daily_balance_groups, parse_daily_balance_groups

    if is_daily_balance_groups(joined_text):
        result = _build_verified_statement_result(parse_daily_balance_groups(extraction), page_texts)
        return replace(result, source_extraction=extraction,
                       source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages))
    if detect_financial_report(joined_text) == ("acquirer_sales_report", "sales_gross_installment_columns"):
        from app.application.parsers.pdf.installment_sales import parse_installment_sales

        return parse_installment_sales(extraction, page_texts)
    title_result = parse_ocr_title_report(extraction)
    if title_result is not None:
        return replace(_with_parse_observability(title_result, extraction_provider="aws_textract", textract_used=1),
                       source_extraction=extraction, source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages))
    inferred_layout = infer_pdf_layout(joined_text)
    from app.application.parsers.pdf.grouped_daily_cash import is_grouped_daily_cash, parse_grouped_daily_cash

    if is_grouped_daily_cash(joined_text):
        statement = parse_grouped_daily_cash(extraction)
        result = _build_verified_statement_result(statement, page_texts)
        return replace(result, source_extraction=extraction,
                       source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages))
    from app.application.parsers.pdf.consolidated_cash_columns import consolidated_cash_kind, parse_consolidated_cash

    consolidated = consolidated_cash_kind(joined_text)
    if consolidated:
        statement = parse_consolidated_cash(extraction, consolidated)
        result = _build_verified_statement_result(statement, page_texts)
        return replace(result, source_extraction=extraction,
                       source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages))
    from app.application.ocr_cash_statement import maybe_parse_shared_cash

    shared = maybe_parse_shared_cash(extraction)
    if shared is not None:
        return shared
    from app.application.parsers.pdf.bradesco_unified_ocr import is_bradesco_unified, parse_bradesco_unified

    if is_bradesco_unified(extraction):
        from app.application.financial_event_projection import project_financial_document

        result = project_financial_document(parse_bradesco_unified(extraction), page_texts)
        return replace(result, source_extraction=extraction,
                       source_layout_lines=tuple(tuple(p.lines) for p in extraction.pages))
    if identify_sweep_statement(joined_text) == PAGBANK:
        from app.application.financial_event_projection import project_financial_document
        from app.application.parsers.pdf.pagbank_financial_ocr import parse_pagbank_financial

        result = project_financial_document(parse_pagbank_financial(extraction), page_texts)
        return replace(result, source_extraction=extraction, source_layout_lines=tuple(tuple(p.lines) for p in extraction.pages))
    from app.application.parsers.pdf.banpara_ocr import parse_banpara_ocr
    from app.application.parsers.pdf.bb_signed_ocr import parse_bb_signed_ocr

    for reader, parser in ((parse_bb_signed_ocr, "layout_specific_bb_signed_ocr"),
                           (parse_banpara_ocr, "layout_specific_banpara_ocr")):
        statement = reader(extraction)
        if statement is not None:
            result = _build_verified_statement_result(statement, page_texts)
            return replace(_with_parse_observability(result, selected_parser=parser,
                extraction_provider="aws_textract", textract_used=1), source_extraction=extraction,
                source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages))
    btg = parse_btg_pj(extraction)
    if btg is not None:
        result = _build_verified_statement_result(btg, page_texts)
        mismatch = bool(result.parse_metrics.get("balance_consistency_failed")) or (
            btg.opening + sum((Decimal(str(row.transaction.amount)) for row in btg.rows), Decimal(0)) != btg.closing)
        return _with_parse_observability(result,
            selected_parser="layout_specific_btg_pj_ocr",
            parser_selection_reason="geometry_signed_amounts_printed_totals_and_descending_order",
            printed_opening_balance=float(btg.opening), printed_closing_balance=float(btg.closing),
            financial_controls_validated=int(not mismatch),
            balance_validation_status="inconsistent_printed_balances" if mismatch else "validated",
            export_recommendation="review_recommended" if mismatch else "safe_to_export",
            export_recommendation_reason="inconsistent_printed_balances" if mismatch else "all_printed_controls_validated")
    if is_caixa_invoice(extraction):
        statement = parse_caixa_invoice(extraction)
        result = _build_verified_statement_result(statement, page_texts)
        result = _with_parse_observability(result, selected_parser="layout_specific_caixa_invoice_ocr",
            parser_selection_reason="invoice_financial_sections_card_subtotals_and_global_total_validated",
            export_recommendation="review_recommended" if any(row.warnings for row in statement.rows) else "safe_to_export",
            export_recommendation_reason=("invoice_fee_date_requires_review" if any(row.warnings for row in statement.rows)
                                          else "invoice_controls_validated"))
        return replace(result, source_extraction=extraction,
                       source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages))
    from app.application.parsers.pdf.descending_web_cards import is_period_web_cards, parse_descending_web_cards
    from app.application.parsers.pdf.reviewed_cash_columns import parse_reviewed_cash, reviewed_cash_kind, supports_reviewed_cash_columns

    cash_kind = reviewed_cash_kind(joined_text)
    cards = is_period_web_cards(joined_text)
    cash_columns = not cards and cash_kind and supports_reviewed_cash_columns(extraction, cash_kind)
    controlled = (parse_descending_web_cards(extraction) if cards
                  else parse_reviewed_cash(extraction, cash_kind) if cash_columns else parse_controlled_ocr(extraction))
    if controlled is not None:
        result = _build_verified_statement_result(controlled, page_texts)
        if cash_columns or controlled.visual_pages:
            result = _with_parse_observability(result, physical_row_order=1)
        if controlled.visual_pages:
            result = replace(result, cash_page_texts=controlled.visual_pages,
                             excluded_grid_pages=controlled.excluded_grid_pages)
        return replace(result, source_extraction=extraction,
                       source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages))
    if is_santander_consolidated_scan(extraction):
        rows, controls = parse_santander_ocr(extraction)
        result = _build_pdf_parse_result(
            parsed_rows=rows, layout=PdfLayoutInference(SANTANDER_OCR_LAYOUT, .99, False), layout_profile=None,
            selected_parser="layout_specific_santander_ocr_columns",
            parser_selection_reason="santander_cash_columns_daily_balances_and_monthly_totals_validated",
            inline_decision="not_applicable_layout_specific", tabular_decision="not_applicable_layout_specific",
            columnar_decision="not_applicable_layout_specific", joined_text=joined_text, source_page_texts=tuple(page_texts),
            page_count=len(page_texts), flattened_line_count=sum(len(page.lines) for page in extraction.pages),
            invalid_date_candidates_skipped=0, grouped_transactions_count=0, inline_candidates_count=0, inline_transactions_count=0,
            tabular_candidates_count=0, tabular_transactions_count=0, columnar_candidates_count=0, columnar_transactions_count=0,
        )
        return replace(result, source_extraction=extraction,
                       source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages),
                       parse_metrics={**result.parse_metrics, **controls})
    if is_ailos_statement(extraction):
        result = _build_pdf_parse_result(parsed_rows=parse_ailos_ocr(extraction),
            layout=PdfLayoutInference(AILOS_LAYOUT,.99,False),layout_profile=None,
            selected_parser="layout_specific_ailos_ocr",parser_selection_reason="ailos_visual_financial_columns_all_balances_and_totals_validated",
            inline_decision="not_applicable_layout_specific",tabular_decision="not_applicable_layout_specific",
            columnar_decision="not_applicable_layout_specific",joined_text=joined_text,source_page_texts=tuple(page_texts),
            page_count=len(page_texts),flattened_line_count=sum(len(page.lines) for page in extraction.pages),
            invalid_date_candidates_skipped=0,grouped_transactions_count=0,inline_candidates_count=0,inline_transactions_count=0,
            tabular_candidates_count=0,tabular_transactions_count=0,columnar_candidates_count=0,columnar_transactions_count=0)
        return replace(result,source_extraction=extraction,source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages),
                       parse_metrics={**result.parse_metrics,"financial_controls_validated":1})
    if inferred_layout.layout_name == _ITAU_MONTHLY_AUTOMATIC_INVESTMENTS_LAYOUT:
        monthly = parse_itau_monthly_ocr(extraction.pages)
        if monthly.rows:
            result = _build_pdf_parse_result(
                parsed_rows=monthly.rows, layout=inferred_layout, layout_profile=get_layout_profile(inferred_layout.layout_name),
                selected_parser="layout_specific_itau_monthly_ocr", parser_selection_reason="word_geometry_and_financial_columns",
                inline_decision="not_applicable_layout_specific", tabular_decision="not_applicable_layout_specific",
                columnar_decision="not_applicable_layout_specific", joined_text=joined_text,
                source_page_texts=tuple(page_texts), page_count=len(page_texts),
                flattened_line_count=sum(len(page.lines) for page in extraction.pages), invalid_date_candidates_skipped=0,
                grouped_transactions_count=0, inline_candidates_count=0, inline_transactions_count=0,
                tabular_candidates_count=0, tabular_transactions_count=0, columnar_candidates_count=0, columnar_transactions_count=0,
            )
            metrics = dict(result.parse_metrics)
            metrics.update(ocr_unresolved_rows=monthly.unresolved_rows, ocr_annotations_detected=monthly.annotations_detected,
                           opening_balance_ambiguous=int(monthly.opening_balance_ambiguous))
            if monthly.unresolved_rows or monthly.opening_balance_ambiguous:
                metrics.update(export_recommendation="review_recommended", export_recommendation_reason="ocr_financial_ambiguity")
            return replace(result, parse_metrics=metrics)
        if monthly.unresolved_rows:
            raise OcrFinancialAmbiguityError("Não foi possível associar os valores às linhas do extrato. Revise a qualidade do documento.")
    if inferred_layout.layout_name == UNICRED_MODERN_CURRENT_LAYOUT:
        geometry_rows = parse_unicred_textract_rows(
            extraction.pages,
            context=LayoutSpecificParseContext(),
        )
        if geometry_rows:
            return _build_pdf_parse_result(
                parsed_rows=geometry_rows,
                layout=inferred_layout,
                layout_profile=get_layout_profile(inferred_layout.layout_name),
                selected_parser="layout_specific_unicred_textract",
                parser_selection_reason="layout_specific_unicred_textract:geometry_rows",
                inline_decision="not_applicable_layout_specific",
                tabular_decision="not_applicable_layout_specific",
                columnar_decision="not_applicable_layout_specific",
                joined_text=joined_text,
                source_page_texts=tuple(page_texts),
                page_count=len(page_texts),
                flattened_line_count=sum(len(page.lines) for page in extraction.pages),
                invalid_date_candidates_skipped=0,
                grouped_transactions_count=0,
                inline_candidates_count=0,
                inline_transactions_count=0,
                tabular_candidates_count=0,
                tabular_transactions_count=0,
                columnar_candidates_count=0,
                columnar_transactions_count=0,
            )
    try:
        result = _parse_pdf_transactions_from_page_texts(page_texts, context=LayoutSpecificParseContext(source_extraction=extraction))
        return replace(result, source_extraction=extraction, source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages))
    except (CrossPageTransactionSplitError, UnsupportedDocumentContentError, PdfFinancialValidationError, OcrFinancialAmbiguityError):
        raise
    except InvalidFileContentError:
        adapted = adapt_textract_extraction_to_transactions(extraction)
        inferred_layout = infer_pdf_layout(adapted.extracted_text)
        return PdfParseResult(
            transactions=adapted.transactions,
            canonical_transactions=adapted.canonical_transactions,
            layout=inferred_layout,
            extracted_text=adapted.extracted_text,
            parse_metrics={
                **build_canonical_quality_metrics(adapted.canonical_transactions),
                "selected_parser": str(adapted.parse_metrics.get("selected_parser") or "textract_line_window"),
                "parser_selection_reason": "textract_text_fallback",
                "confidence_band": "low", "export_recommendation": "review_recommended",
                "export_recommendation_reason": "ocr_fallback_requires_review",
                "page_count": len(extraction.pages), "extracted_char_count": len(adapted.extracted_text),
                "extraction_provider": "aws_textract",
            },
            source_page_texts=tuple(page_texts),
            source_extraction=extraction,
            source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages),
        )


def _parse_scanned_pdf_with_local_ocr_adapter(
    raw_bytes: bytes,
    *,
    on_ocr_progress: Callable[[int, int], None] | None,
) -> PdfParseResult:
    ocr_pages = _extract_pdf_page_texts_with_ocr(raw_bytes, on_ocr_progress=on_ocr_progress)
    if not ocr_pages:
        raise InvalidFileContentError(PDF_OCR_DISABLED_MESSAGE)

    return _parse_ocr_text_pages(ocr_pages)


def _history_result(extraction, *, pdf_bytes=None):
    from app.application.parsers.pdf.history_positions import position_metrics

    statement = parse_history_grid(extraction, pdf_bytes=pdf_bytes)
    result = _build_verified_statement_result(statement, _textract_page_texts(extraction))
    metrics = {**result.parse_metrics, **position_metrics(statement), "physical_row_order": 1, "verbatim_history": 1}
    if statement.validation_failed:
        # Preserve printed observations for review without certifying a conflicting pair.
        metrics.pop("verified_opening_balance", None)
        metrics.pop("verified_closing_balance", None)
    return replace(result, source_extraction=extraction, cash_page_texts=statement.visual_pages,
                   parse_metrics=metrics,
                   source_layout_lines=tuple(tuple(page.lines) for page in extraction.pages))


def _parse_ocr_text_pages(page_texts, *, context=None):
    if getattr(page_texts, "source_extraction", None) is not None:
        from app.application.parsers.pdf.history_grid import corroborate_local

        corroborate_local(page_texts, page_texts.source_extraction)
        return _history_result(page_texts.source_extraction)
    return parse_with_ocr_separator_recovery(page_texts, lambda pages: _parse_pdf_transactions_from_page_texts(pages, context=context))


def _parse_pdf_transactions_from_page_texts(
    page_texts: list[str],
    *,
    preserve_layout_spacing: bool = False,
    context: LayoutSpecificParseContext | None = None,
) -> PdfParseResult:
    from app.application.parsers.pdf.statement_review import apply_statement_review, statement_review_attempt

    with statement_review_attempt():
        return apply_statement_review(_parse_pdf_transactions_from_page_texts_strict(
            page_texts, preserve_layout_spacing=preserve_layout_spacing, context=context))


def _parse_pdf_transactions_from_page_texts_strict(
    page_texts: list[str],
    *,
    preserve_layout_spacing: bool = False,
    context: LayoutSpecificParseContext | None = None,
) -> PdfParseResult:
    from app.application.document_evidence import parse_evidence_result
    from app.application.parsers.pdf.statement_blocks import combine_statement_results, slice_extraction, statement_blocks
    from app.application.parsers.pdf.statement_completeness import validate_statement_completeness
    from app.application.unsupported_document_detection import NOTARY_RECEIPT_DOCUMENT_TYPE, NOTARY_RECEIPT_USER_MESSAGE

    evidence_result = parse_evidence_result(page_texts, native=bool(context and context.is_native_text))
    if evidence_result is not None:
        return evidence_result

    report = detect_financial_report("\n".join(page_texts))
    if report and report[1] in {'portfolio_positions_and_performance','analytic_collection_postings'}:
        validate_statement_completeness(page_texts)
        return parse_financial_pdf_pages(page_texts, native=bool(context and context.is_native_text))
    blocks = statement_blocks(page_texts)
    if blocks:
        results = []
        for block in blocks:
            local_context = replace(context, source_extraction=slice_extraction(context.source_extraction, block)) \
                if context and context.source_extraction else context
            results.append(_parse_pdf_transactions_from_page_texts(page_texts[block.start:block.stop],
                preserve_layout_spacing=preserve_layout_spacing, context=local_context))
        return combine_statement_results(results, blocks, page_texts,
            original_extraction=context.source_extraction if context else None)
    validate_statement_completeness(page_texts)
    classification = classify_document_type("statement.pdf", b"", extracted_text="\n".join(page_texts))
    if classification.document_type == "bank_collection_return":
        enforce_document_routing(classification)

    if detect_unsupported_document_type("\n".join(page_texts)) == NOTARY_RECEIPT_DOCUMENT_TYPE:
        raise UnsupportedDocumentContentError(document_type=NOTARY_RECEIPT_DOCUMENT_TYPE, message=NOTARY_RECEIPT_USER_MESSAGE)
    if identify_verified_statement("\n".join(page_texts)) or identify_late_statement("\n".join(page_texts)):
        # Statement continuations may have no date/header on the next page.
        # The strict reader validates every physical page before generic segmentation.
        return _parse_statement_page_texts(page_texts, preserve_layout_spacing=preserve_layout_spacing, context=context)
    report = detect_financial_report("\n".join(page_texts))
    if report is not None and report[1] in {"nubank_rdb_caixinhas_columns", "sicoob_rem116_period_summary",
                                           "btg_investment_cash_ledger",
                                           "btg_fund_positions_and_lots", "sicoob_sisbr_fixed_income_positions"}:
        # An income-only final RDB page may resemble a bank statement. Preserve
        # the complete typed report before the bank/appendix page segmentation.
        return parse_financial_pdf_pages(page_texts, native=bool(context and context.is_native_text))
    segmentation = segment_pdf_pages(page_texts)
    selected_pages = list(segmentation.page_texts)
    enforce_document_routing(classify_document_type("extracted.pdf", b"", extracted_text="\n".join(selected_pages)))
    result = _parse_statement_page_texts(selected_pages, preserve_layout_spacing=preserve_layout_spacing, context=context)
    return replace(result, source_page_texts=segmentation.source_page_texts,
                   document_parts=include_control_evidence(segmentation.parts, result))


def _build_verified_statement_result(statement, pages):
    from app.application.parsers.pdf.statement_review import review_balance_dependencies

    if statement.blocks:
        from app.application.parsers.pdf.statement_blocks import combine_verified_blocks

        return combine_verified_blocks(statement, pages, _build_verified_statement_result)
    ledger = ({"ledger_date": statement.closing_date, "ledger_amount": str(statement.closing)}
              if statement.closing_date and statement.closing is not None else {})
    if statement.posting_currency:
        ledger["posting_currency"] = statement.posting_currency
    if statement.printed_interval_discrepancies:
        ledger["printed_interval_discrepancies"] = statement.printed_interval_discrepancies
    if statement.balance_period_mismatch:
        ledger["balance_period_mismatch"] = 1
    if statement.document_period:
        start, end = statement.document_period
        ledger.update(document_start=start, document_end=end)
    if not statement.rows:
        if statement.opening is None or statement.opening != statement.closing:
            raise PdfFinancialValidationError("Não foi possível confirmar os saldos do extrato sem movimentação.")
        result = _empty_statement_result(pages)
        return replace(result, layout=PdfLayoutInference(statement.layout, .99, False), parse_metrics={
            **result.parse_metrics, **ledger, "selected_parser": "layout_confirmed_no_activity",
            "financial_controls_validated": 1, "balance_validation_status": "validated",
            "verified_opening_balance": float(statement.opening), "verified_closing_balance": float(statement.closing),
            "printed_balance_checks": statement.printed_balance_checks,
        })
    if statement.partial:
        statement.rows[0] = replace(statement.rows[0], warnings=[*statement.rows[0].warnings, "partial_statement"])
    if statement.non_cash_entries:
        statement.rows[0] = replace(statement.rows[0], warnings=[*statement.rows[0].warnings, "pending_deposits_excluded"])
    if statement.scheduled_entries_excluded:
        statement.rows[0] = replace(statement.rows[0], warnings=[*statement.rows[0].warnings, "scheduled_transactions_excluded"])
    if statement.opening_ambiguity_reason:
        statement.rows[0] = replace(statement.rows[0], warnings=[*statement.rows[0].warnings, "opening_balance_ambiguous"])
    if statement.validation_failed:
        statement.rows[0] = replace(statement.rows[0], warnings=list(dict.fromkeys([
            *statement.rows[0].warnings, "manual_review_recommended", "financial_validation_failed",
        ])))
    inferred = f"opening_inferred_from_{statement.opening_inferred_from}" if statement.opening_inferred_from else None
    result = _build_pdf_parse_result(
        parsed_rows=statement.rows, layout=PdfLayoutInference(statement.layout, .99, False),
        layout_profile=None, selected_parser=("layout_specific_modern_accounts"
                                             if statement.layout == "sicredi_extrato_conta_corrente_moderno_movimentacoes_v1"
                                             else "layout_specific_verified_statement" if statement.opening is not None
                                             else "layout_specific_signed_report"),
        parser_selection_reason=("explicit_signs_printed_closing_and_derived_opening" if statement.opening_inferred_from == "closing"
                                 else "printed_position_and_derived_opening" if inferred
                                 else "explicit_amount_roles_and_all_printed_ledger_controls_validated"
                                 if statement.opening is not None else "explicit_signs_and_complete_dated_row_coverage"),
        inline_decision="not_applicable_layout_specific", tabular_decision="not_applicable_layout_specific",
        columnar_decision="not_applicable_layout_specific", joined_text="\n".join(pages),
        source_page_texts=tuple(pages), page_count=len(pages),
        flattened_line_count=sum(len(p.splitlines()) for p in pages), invalid_date_candidates_skipped=0,
        grouped_transactions_count=0, inline_candidates_count=0, inline_transactions_count=0,
        tabular_candidates_count=0, tabular_transactions_count=0, columnar_candidates_count=0,
        columnar_transactions_count=0,
        reverse_position_checks=statement.reverse_position_checks,
        balance_checkpoints=(statement.balance_checkpoints if statement.balance_checkpoints is not None
                             else {0: float(statement.opening)} if statement.opening is not None and not inferred else {}),
    )
    if statement.visual_text is not None:
        # Preserve native line numbers for provenance. Downstream account
        # binding must see the printed order and only the selected ledger.
        result = replace(result, extracted_text=statement.visual_text, document_parts=statement.document_parts,
                         cash_page_texts=statement.visual_pages or result.cash_page_texts)
    # VerifiedStatement.rows contains postings only. The independent ledger
    # check can still require review without changing any of their roles.
    if statement.statement_owner is not None:
        result = replace(result, statement_owner=statement.statement_owner)
    for posting in result.transactions:
        posting.confirmed_posting = True
    controls = (dict(verified_opening_balance=float(statement.opening), verified_closing_balance=float(statement.closing))
                if statement.opening is not None and statement.closing is not None else {})
    # A dated closing can stand on its own, but only a pair can validate a ledger.
    observed = {}
    if statement.balances_are_printed and not inferred:
        if statement.opening is not None and not statement.opening_ambiguity_reason:
            observed["printed_opening_balance"] = float(statement.opening)
        if statement.closing is None:
            observed["closing_balance_unavailable"] = 1
        else:
            key = "terminal_posting_balance" if statement.closing_from_posting else "printed_closing_balance"
            observed[key] = float(statement.closing)
    if statement.layout in {"bb_cash_rende_facil_combined_v1", "itau_empresas_cash_combined_positions_v1"}:
        return _with_parse_observability(result, financial_controls_validated=0, balance_bounds_unavailable=1,
            balance_validation_status="combined_cash_investment_not_comparable",
            export_recommendation="review_recommended", export_recommendation_reason="combined_cash_investment_balance_not_comparable")
    result = _with_parse_observability(result, **controls, **observed, **ledger,
        **(dict(confidence_band="high", export_recommendation="safe_to_export",
                export_recommendation_reason="complete_movement_section_and_printed_controls_validated")
           if controls and statement.layout == "sicredi_extrato_conta_corrente_moderno_movimentacoes_v1"
           and not statement.partial and not inferred else {}),
        **({"derived_opening_balance": float(statement.opening), "opening_inferred_from": statement.opening_inferred_from,
            "confidence_band": "low"}
           if inferred and statement.opening is not None else {}),
        **({"balance_bounds_unavailable": 1} if statement.balance_bounds_unavailable else {}),
        **({"statement_validation_failed": 1} if statement.validation_failed else {}),
        financial_controls_validated=int(bool(controls) and not inferred and not statement.opening_ambiguity_reason
                                         and not statement.validation_failed),
        opening_balance_ambiguous=int(bool(statement.opening_ambiguity_reason)),
        opening_balance_ambiguity_reason=statement.opening_ambiguity_reason,
        balance_validation_status=(inferred if inferred
                                   else statement.opening_ambiguity_reason if statement.opening_ambiguity_reason
                                   else "validated" if controls else "not_available"),
        **(dict(export_recommendation="review_recommended", export_recommendation_reason=(
                inferred if inferred else "partial_statement" if statement.partial
                else "no_printed_balance_controls" if not controls else "pending_deposits_excluded"))
           if inferred or statement.partial or not controls or statement.non_cash_entries else {}),
        printed_balance_checks=statement.printed_balance_checks,
        non_cash_entries_excluded=statement.non_cash_entries,
        scheduled_entries_excluded=statement.scheduled_entries_excluded,
        **({"unposted_count": statement.unposted_count} if statement.unposted_count else {}),
        statement_rows_expected=statement.candidate_rows or len(statement.rows), statement_rows_parsed=len(statement.rows),
        statement_row_coverage_rate=len(statement.rows) / (statement.candidate_rows or len(statement.rows)),
        partial_statement=int(statement.partial))
    text_fields = {"ocr_description_confidence_unconfirmed", "ocr_reference_confidence_unconfirmed"}
    fields = [text_fields.intersection(row.warnings) for row in statement.rows]
    if statement.layout == "banco_do_brasil_autoatendimento_cd_ocr_v1":
        for tags, row in zip(fields, statement.rows, strict=True):
            if {"ocr_amount_confidence_unconfirmed", "ocr_decimal_separator_recovered"}.intersection(row.warnings):
                tags.add("amount")
            if "ocr_control_confidence_unconfirmed" in row.warnings:
                tags.add("position")
    if any(fields):
        numeric = any("amount" in tags or "position" in tags for tags in fields)
        result = _with_parse_observability(result, ocr_review_fields_count=sum(map(len, fields)),
            ocr_review_rows_count=sum(map(bool, fields)), export_recommendation="review_recommended",
            export_recommendation_reason="ocr_field_review" if numeric else "ocr_text_review")
    # Apply before combining blocks, where validation gates continuity.
    return review_balance_dependencies(result)


def _explicit_inactive_result(page_texts, *, extraction=None):
    from app.application.parsers.pdf.explicit_inactive import (
        has_c6_monthly_declaration,
        inactive_text_pages,
        recognize_explicit_inactive,
    )

    if extraction is not None:
        page_texts = inactive_text_pages(extraction, page_texts)
    recognized = recognize_explicit_inactive(page_texts)
    if recognized is None:
        # A query snapshot and summary totals are never posting rows. A
        # contradictory declaration cannot be retried in raw LINE order.
        if extraction is not None and has_c6_monthly_declaration(page_texts):
            raise PdfFinancialValidationError(
                "Não foi possível confirmar a declaração de mês sem movimentação. "
                "Confira o período, os totais e os lançamentos no extrato."
            )
        return None
    layout, controls = recognized
    result = _empty_statement_result(page_texts, structural=True)
    if controls.get('statement_period_start') and controls.get('statement_period_end'):
        result = replace(result, document_parts=[{'id': 'statement-1', 'document_type': 'bank_statement', 'pages': [1],
            'included_in_statement': True, 'requires_review': False,
            'period': {'start_date': controls['statement_period_start'], 'end_date': controls['statement_period_end'],
                       'basis': 'document_metadata'}}])
    return replace(result, layout=PdfLayoutInference(layout, .99, False),
                   parse_metrics={**result.parse_metrics, **controls})


def _empty_statement_result(page_texts: list[str], *, structural: bool = False) -> PdfParseResult:
    joined_text = "\n".join(page_texts)
    return PdfParseResult(
        transactions=[], canonical_transactions=[], layout=infer_pdf_layout(joined_text),
        extracted_text=joined_text, source_page_texts=tuple(page_texts),
        parse_metrics={
            "statement_no_activity": 1,
            "selected_parser": "layout_confirmed_no_activity" if structural else "explicit_no_activity",
            "parser_selection_reason": "complete_inactive_account_summary" if structural else "statement_declares_no_activity",
            "page_count": len(page_texts), "extracted_char_count": len(joined_text),
            "flattened_line_count": len(joined_text.splitlines()),
        },
    )


def _parse_statement_page_texts(
    page_texts: list[str],
    *,
    preserve_layout_spacing: bool = False,
    context: LayoutSpecificParseContext | None = None,
) -> PdfParseResult:
    financial_result = parse_financial_pdf_pages(page_texts, native=bool(context and context.is_native_text))
    if financial_result is not None:
        return financial_result
    section = separate_sales(page_texts)
    if section:
        try:
            result = _parse_bank_page_texts(section.pages, preserve_layout_spacing=preserve_layout_spacing, context=context)
        except (CrossPageTransactionSplitError, UnsupportedDocumentContentError, PdfFinancialValidationError):
            raise
        except InvalidFileContentError as exc:
            # A generic failure permits layout/OCR retries without the original header.
            raise PdfFinancialValidationError(SALES_MESSAGE) from exc
        return verify_cash_section(section, result)
    return _parse_bank_page_texts(page_texts, preserve_layout_spacing=preserve_layout_spacing, context=context)


def _parse_bank_page_texts(page_texts, *, preserve_layout_spacing, context):
    joined_text = "\n".join(page_texts)
    late_kind = identify_late_statement(joined_text)
    verified = parse_late_statement(page_texts, late_kind) if late_kind else parse_verified_statement(page_texts)
    if verified is not None:
        return _build_verified_statement_result(verified, page_texts)
    unsupported_document_type = detect_unsupported_document_type(joined_text)
    if identify_title_report(joined_text) or has_accounts_payable_title(joined_text):
        raise PdfFinancialValidationError(TITLE_REPORT_VALIDATION_MESSAGE)
    if unsupported_document_type == BILLING_REPORT_DOCUMENT_TYPE:
        raise UnsupportedDocumentContentError(
            document_type=unsupported_document_type,
            message=BILLING_REPORT_USER_MESSAGE,
        )
    if unsupported_document_type == PAYMENT_REPORT_DOCUMENT_TYPE:
        raise UnsupportedDocumentContentError(
            document_type=unsupported_document_type,
            message=PAYMENT_REPORT_USER_MESSAGE,
        )
    if unsupported_document_type == INVESTMENT_SUMMARY_DOCUMENT_TYPE:
        raise UnsupportedDocumentContentError(
            document_type=unsupported_document_type,
            message=INVESTMENT_SUMMARY_USER_MESSAGE,
        )
    layout = infer_pdf_layout(joined_text)
    layout_profile = get_layout_profile(layout.layout_name)
    from app.application.parsers.pdf.empty_statement import CAIXA_PERSONAL_INACTIVE_LAYOUT, caixa_personal_inactive_balance

    inactive_balance = caixa_personal_inactive_balance(page_texts)
    if inactive_balance is not None:
        result = _empty_statement_result(page_texts)
        return replace(result, layout=PdfLayoutInference(CAIXA_PERSONAL_INACTIVE_LAYOUT, .99, False),
                       parse_metrics={**result.parse_metrics, "financial_controls_validated": 1,
                                      "verified_opening_balance": inactive_balance, "verified_closing_balance": inactive_balance,
                                      "balance_validation_status": "explicit_no_activity_period_balance"})
    from app.application.parsers.pdf.empty_statement import has_stone_no_activity

    if has_explicit_no_activity(page_texts) or has_stone_no_activity(page_texts):
        return _empty_statement_result(page_texts)
    from app.application.parsers.pdf.fund_sections import cash_pages_outside_funds

    scoped = cash_pages_outside_funds(page_texts)
    if scoped is not page_texts:
        cash = _parse_statement_page_texts(scoped, preserve_layout_spacing=preserve_layout_spacing, context=context)
        return replace(cash, source_page_texts=tuple(page_texts), cash_page_texts=tuple(scoped))
    cross_page_split = detect_cross_page_transaction_split(page_texts, layout_profile=layout_profile)
    if cross_page_split is not None:
        raise CrossPageTransactionSplitError(
            split_kind=cross_page_split.split_kind,
            description_page=cross_page_split.description_page,
            amount_page=cross_page_split.amount_page,
        )
    preserve_layout_spacing = preserve_layout_spacing or layout.layout_name == BRADESCO_EMPRESAS_LAYOUT or (
        layout.layout_name == _SICREDI_MATRIX_LANDSCAPE_LAYOUT and context is not None and context.is_native_text
    )
    from app.application.parsers.pdf.statement_year import bind_statement_years, check_savings_coverage, mark_unscoped_dates

    lines = _flatten_statement_lines(page_texts, preserve_layout_spacing=preserve_layout_spacing)
    from app.application.parsers.pdf.layout_specific.pagbank import PAGBANK_SIMPLE_LAYOUT

    # A three-column heading and a summary can nominate a simple account
    # profile even without an issuer. Check both explicit sections first.
    simple_profile = layout.layout_name == PAGBANK_SIMPLE_LAYOUT or (
        layout_profile is not None and layout_profile.expected_column_order == ("date", "description", "amount")
        and layout.layout_name not in DEFAULT_PDF_LAYOUT_PARSER_REGISTRY.registered_layout_names)
    if layout.layout_name == "generic_statement_ptbr" or simple_profile:
        from app.application.parsers.pdf.scheduled_cash_statement import scheduled_cash_statement

        if scheduled := scheduled_cash_statement(lines, inferred_profile=simple_profile):
            return _build_verified_statement_result(scheduled, page_texts)
    lines = _normalize_caixa_web_ocr_lines(lines, layout_name=layout.layout_name)
    scoped = _scope_profile_transaction_lines(lines, layout_profile=layout_profile)
    selected = {(row.page_number, row.line_number) for row in scoped} if scoped is not lines else None
    lines = dated_lines = bind_statement_years(lines, layout.layout_name, selected=selected)
    # An unreadable day must still close the previous daily group.
    daily_lines = lines if layout.layout_name == "nubank_statement_ptbr" and context and context.is_native_text else None
    if layout.layout_name in {BRADESCO_EMPRESAS_LAYOUT, DIGITAL_CREDIT_CARD_LAYOUT, BRADESCO_CARD_WEB_LAYOUT, BTG_SUMMARY_LAYOUT, XP_LAYOUT,
                             _SICREDI_MATRIX_LANDSCAPE_LAYOUT, "sicredi_extrato_html_totais_diarios_v1"}:
        # Keep invalid source dates visible to the layout's financial validation.
        invalid_date_candidates_skipped = 0
    else:
        lines, invalid_date_candidates_skipped = _filter_invalid_leading_date_candidate_lines(lines)
    flattened_line_count = len(lines)
    lines = _scope_profile_transaction_lines(lines, layout_profile=layout_profile)
    specialized_selection = _parse_layout_specific_statement_rows(
        lines=daily_lines or lines, layout=layout, context=context or LayoutSpecificParseContext())
    if specialized_selection is None and layout.layout_name.endswith("_statement_ptbr"):
        from app.application.parsers.pdf.statement_components import component_ledger

        specialized_selection = component_ledger(dated_lines, native=bool(context and context.is_native_text))
    if specialized_selection is None and (
            layout_profile is None or layout_profile.expected_column_order == ("date", "description", "amount")):
        specialized_selection = _bound_table_selection(page_texts, layout_profile, lines)
    if specialized_selection is not None:
        if layout.layout_name in WISE_CURRENCIES and not specialized_selection.rows:
            if context is None or not context.is_native_text:
                raise PdfFinancialValidationError(
                    "Não foi possível confirmar a ausência de movimentações pelo OCR. Envie o PDF original baixado da Wise."
                )
            empty = _empty_statement_result(page_texts, structural=True)
            return replace(empty, parse_metrics={**empty.parse_metrics, **specialized_selection.metrics})
        specialized_rows = specialized_selection.rows
        check_savings_coverage(dated_lines, specialized_rows, checked_nonpostings=specialized_selection.checked_nonpostings)
        specialized_balance_checkpoints = _resolve_tabular_balance_checkpoints(
            lines=lines,
            parsed_rows=specialized_rows,
            tabular_profile=layout_profile,
        )
        result = _build_pdf_parse_result(
            parsed_rows=specialized_rows,
            layout=layout,
            layout_profile=layout_profile,
            selected_parser=specialized_selection.selected_parser,
            parser_selection_reason=specialized_selection.selection_reason,
            inline_decision="not_applicable_layout_specific",
            tabular_decision="not_applicable_layout_specific",
            columnar_decision="not_applicable_layout_specific",
            joined_text=joined_text,
            source_page_texts=tuple(page_texts),
            page_count=len(page_texts),
            flattened_line_count=flattened_line_count,
            invalid_date_candidates_skipped=invalid_date_candidates_skipped,
            grouped_transactions_count=0,
            inline_candidates_count=0,
            inline_transactions_count=0,
            tabular_candidates_count=len(specialized_rows) if specialized_selection.selected_parser == "tabular" else 0,
            tabular_transactions_count=len(specialized_rows) if specialized_selection.selected_parser == "tabular" else 0,
            columnar_candidates_count=0,
            columnar_transactions_count=0,
            balance_checkpoints=specialized_balance_checkpoints,
            validate_running_balances=not specialized_selection.metrics.get("printed_net_yield"),
        )
        result = replace(result, parse_metrics={**result.parse_metrics, **specialized_selection.metrics})
        result = with_grid_controls(result, specialized_selection.ledger_controls)
        return mark_unscoped_dates(result, dated_lines)
    from app.application.parsers.pdf.statement_control_rows import movement_candidates

    grouped_controls = []
    daily = daily_groups(lines, page_footer_indexes(lines) | repeated_column_indexes(lines)) if layout_profile is None else None
    grouped_rows = movement_candidates((_parse_grouped_statement_lines(
        lines, layout_profile=layout_profile, controls=grouped_controls, daily=daily), 0))[0]
    selection = select_parsed_rows(
        lines=lines,
        grouped_rows=grouped_rows,
        layout_profile=layout_profile,
        parse_inline_rows=lambda all_lines: movement_candidates(_parse_inline_statement_rows(all_lines)),
        parse_tabular_rows=lambda all_lines, profile: movement_candidates(_parse_tabular_statement_rows(all_lines, layout_profile=profile)),
        parse_columnar_rows=lambda all_lines: movement_candidates(_parse_columnar_statement_blocks(all_lines)),
        parse_multiline_rows=lambda all_lines, profile: movement_candidates(parse_multiline_transaction_rows(
            all_lines,
            layout_profile=profile,
        )),
    )
    parsed_rows = selection.rows
    if selection.selected_parser == "grouped" and preserve_layout_spacing and context and context.is_native_text:
        positioned_rows = _parse_grouped_statement_lines(
            lines, layout_profile=layout_profile, has_native_layout_spacing=True, daily=daily,
        )
        positioned_rows = movement_candidates((positioned_rows, 0))[0]
        parsed_rows = apply_positioned_descriptions(parsed_rows, positioned_rows)
    parsed_rows = _normalize_asaas_parsed_rows(parsed_rows, layout_name=layout.layout_name)
    check_savings_coverage(dated_lines, parsed_rows)
    selected_parser = selection.selected_parser
    balance_checkpoints = (
        _resolve_tabular_balance_checkpoints(
            lines=lines,
            parsed_rows=parsed_rows,
            tabular_profile=layout_profile,
        )
        if selected_parser == "tabular"
        else {}
    )
    if selected_parser == "grouped" and grouped_controls:
        balance_checkpoints = grouped_checkpoints(grouped_controls, joined_text, parsed_rows)
    inline_candidates = selection.inline_candidates
    inline_transactions_count = selection.inline_transactions_count
    tabular_candidates_count = selection.tabular_candidates
    tabular_transactions_count = selection.tabular_transactions_count
    columnar_candidates_count = selection.columnar_candidates
    columnar_transactions_count = selection.columnar_transactions_count
    multiline_candidates_count = selection.multiline_candidates
    multiline_transactions_count = selection.multiline_transactions_count
    multiline_overlap_count = selection.multiline_overlap_count
    multiline_coverage_gain = selection.multiline_coverage_gain
    multiline_conflict_count = selection.multiline_conflict_count
    parser_selection_reason = selection.selection_reason
    inline_decision = selection.inline_decision
    tabular_decision = selection.tabular_decision
    columnar_decision = selection.columnar_decision
    multiline_decision = selection.multiline_decision
    result = _build_pdf_parse_result(
        parsed_rows=parsed_rows,
        layout=layout,
        layout_profile=layout_profile,
        selected_parser=selected_parser,
        parser_selection_reason=parser_selection_reason,
        inline_decision=inline_decision,
        tabular_decision=tabular_decision,
        columnar_decision=columnar_decision,
        joined_text=joined_text,
        source_page_texts=tuple(page_texts),
        page_count=len(page_texts),
        flattened_line_count=flattened_line_count,
        invalid_date_candidates_skipped=invalid_date_candidates_skipped,
        grouped_transactions_count=len(grouped_rows),
        inline_candidates_count=inline_candidates,
        inline_transactions_count=inline_transactions_count,
        tabular_candidates_count=tabular_candidates_count,
        tabular_transactions_count=tabular_transactions_count,
        columnar_candidates_count=columnar_candidates_count,
        columnar_transactions_count=columnar_transactions_count,
        multiline_candidates_count=multiline_candidates_count,
        multiline_transactions_count=multiline_transactions_count,
        multiline_decision=multiline_decision,
        multiline_overlap_count=multiline_overlap_count,
        multiline_coverage_gain=multiline_coverage_gain,
        multiline_conflict_count=multiline_conflict_count,
        balance_checkpoints=balance_checkpoints,
    )
    if selected_parser == "grouped" and daily and daily.inconsistent(result.transactions):
        result = _with_parse_observability(result, statement_validation_failed=1, balance_bounds_unavailable=1,
                                           financial_controls_validated=0)
    if selected_parser in {"inline", "tabular", "columnar", "multiline"}:
        result = with_grid_controls(result, table_controls(lines))
    return mark_unscoped_dates(with_grouped_controls(result, grouped_controls), dated_lines)


_CAIXA_REPEATED_DOT_MONEY_PATTERN = re.compile(
    r"(?<![\d.])(?P<integer>\d{1,3}(?:\.\d{3})+)\.(?P<cents>\d{2})(?!\d)"
)
_CAIXA_TRUNCATED_YEAR_PATTERN = re.compile(
    r"^(?P<prefix>\s*\d{1,2}/\d{1,2}/)(?P<year>\d{2})(?=(?:\s|-))"
)


def _normalize_caixa_web_ocr_lines(lines: list[_PdfLine], *, layout_name: str) -> list[_PdfLine]:
    if layout_name != _CAIXA_WEB_PERIOD_LAYOUT:
        return lines

    # Native exports can wrap the signed value or the end of its description.
    # Join only a dated Caixa row and its own continuation on the same page;
    # never borrow cells from a following dated row or a different page.
    joined_lines: list[_PdfLine] = []
    index = 0
    dated_row = re.compile(r"^\d{2}/\d{2}/\d{4}\s+\d{2}/\d{2}/\d{4}\s+\d+\s+")
    financial_tail = re.compile(r"[\d.,]+\s+R\$\s*[\d.,]+(?:\s*[CD])?\s*$")
    while index < len(lines):
        line = lines[index]
        text = line.text
        consumed = 0
        if dated_row.match(text) and not financial_tail.search(text):
            candidate = text
            for offset, following in enumerate(lines[index + 1:index + 4], 1):
                if following.page_number != line.page_number or re.match(r"^\d{2}/\d{2}/\d{4}\b", following.text):
                    break
                candidate += " " + following.text.strip()
                if financial_tail.search(candidate):
                    text, consumed = candidate, offset
                    break
        joined_lines.append(replace(line, text=text))
        index += 1 + consumed
    statement_year = infer_default_statement_year(_extract_line_texts(joined_lines))
    normalized_lines: list[_PdfLine] = []
    for line in joined_lines:
        text = _CAIXA_REPEATED_DOT_MONEY_PATTERN.sub(
            lambda match: f"{match.group('integer')},{match.group('cents')}",
            line.text,
        )
        truncated_year_match = _CAIXA_TRUNCATED_YEAR_PATTERN.match(text)
        if statement_year is not None and truncated_year_match is not None:
            parsed_short_year = int(truncated_year_match.group("year"))
            if parsed_short_year == statement_year // 100:
                text = _CAIXA_TRUNCATED_YEAR_PATTERN.sub(
                    lambda match: f"{match.group('prefix')}{statement_year}",
                    text,
                    count=1,
                )
        normalized_lines.append(
            _PdfLine(
                text=text,
                page_number=line.page_number,
                line_number=line.line_number,
            )
        )
    return normalized_lines


_ASAAS_FOOTER_SUFFIX_PATTERN = re.compile(
    r"\s+(?:VALOR\s+)?ASAAS\s+GEST\S*\s+FINANCEIRA\s+INSTITUI\S*\s+DE\s+PAGAMENTO\s+S\.A\..*$",
    flags=re.IGNORECASE,
)


def _normalize_asaas_parsed_rows(
    parsed_rows: list[_ParsedTransaction],
    *,
    layout_name: str,
) -> list[_ParsedTransaction]:
    if layout_name != _ASAAS_MOVEMENTS_LAYOUT:
        return parsed_rows

    normalized_rows: list[_ParsedTransaction] = []
    for row in parsed_rows:
        description = row.transaction.description.strip()
        if _normalize_text(description).startswith("SALDO INICIAL"):
            continue
        cleaned_description = _ASAAS_FOOTER_SUFFIX_PATTERN.sub("", description).strip()
        normalized_rows.append(
            replace(
                row,
                transaction=replace(row.transaction, description=cleaned_description),
            )
        )
    return normalized_rows


def _parse_layout_specific_statement_rows(
    *,
    lines: list[_PdfLine],
    layout: PdfLayoutInference,
    context: LayoutSpecificParseContext,
) -> LayoutSpecificParseResult | None:
    return DEFAULT_PDF_LAYOUT_PARSER_REGISTRY.parse(
        layout_name=layout.layout_name,
        lines=lines,
        context=context,
    )


def _scope_profile_transaction_lines(
    lines: list[_PdfLine], *, layout_profile: DeclarativeLayoutProfile | None
) -> list[_PdfLine]:
    if layout_profile is None:
        return lines

    if layout_profile.profile_name == _SANTANDER_CONSOLIDATED_INTELLIGENT_LAYOUT:
        return _scope_santander_intelligent_transaction_lines(lines)
    if layout_profile.profile_name == _SANTANDER_VANGOGH_LAYOUT:
        return _scope_santander_vangogh_transaction_lines(lines)
    if layout_profile.profile_name != _SANTANDER_CONSOLIDATED_BASIC_LAYOUT:
        return lines

    start_index = next(
        (
            index
            for index, line in enumerate(lines)
            if _normalize_text(line.text).startswith("RESUMO -")
        ),
        None,
    )
    if start_index is None:
        return lines

    end_index = next(
        (
            index
            for index in range(start_index + 1, len(lines))
            if _is_saldos_por_periodo_heading(lines[index].text)
        ),
        len(lines),
    )
    classifier_markers = [
        line
        for line in lines[:start_index]
        if "EXTRATO_PJ_A4_BASICO" in _normalize_text(line.text)
    ]
    return [*classifier_markers[-1:], *lines[start_index:end_index]]


def _scope_santander_intelligent_transaction_lines(lines: list[_PdfLine]) -> list[_PdfLine]:
    start_index = next(
        (
            index
            for index, line in enumerate(lines)
            if _normalize_text(line.text) == "CONTA CORRENTE"
        ),
        None,
    )
    if start_index is None:
        start_index = next(
            (
                index
                for index, line in enumerate(lines)
                if _normalize_text(line.text) == "MOVIMENTACAO"
            ),
            None,
        )
    if start_index is None:
        return lines

    end_index = next(
        (
            index
            for index in range(start_index + 1, len(lines))
            if _is_saldos_por_periodo_heading(lines[index].text)
        ),
        len(lines),
    )
    reference_markers = [
        line
        for line in lines[:start_index]
        if _normalize_text(line.text).startswith("RESUMO -")
    ]
    return [*reference_markers[-1:], *lines[start_index:end_index]]


def _scope_santander_vangogh_transaction_lines(lines: list[_PdfLine]) -> list[_PdfLine]:
    start_index = next(
        (
            index
            for index, line in enumerate(lines)
            if _normalize_text(line.text).startswith("MOVIMENTA")
        ),
        None,
    )
    if start_index is None:
        return lines

    balances_index = next(
        (
            index
            for index in range(start_index + 1, len(lines))
            if _is_saldos_por_periodo_heading(lines[index].text)
        ),
        len(lines),
    )
    closing_balance_indexes = [
        index
        for index in range(start_index + 1, balances_index)
        if _normalize_text(lines[index].text).startswith("SALDO EM")
    ]
    end_index = balances_index
    if len(closing_balance_indexes) >= 2:
        end_index = min(balances_index, closing_balance_indexes[-1] + 2)

    reference_markers = [
        line
        for line in lines[:start_index]
        if _normalize_text(line.text).startswith("RESUMO")
    ]
    return [*reference_markers[-1:], *lines[start_index:end_index]]


def _is_saldos_por_periodo_heading(value: str) -> bool:
    return _normalize_text(value).startswith("SALDOS POR PER")


def _should_treat_grouped_date_line_as_description_continuation(
    *,
    lines: list[_PdfLine],
    index: int,
    grouped_date_match: object,
    current_date: str | None,
    description_parts: list[str],
    layout_profile: DeclarativeLayoutProfile | None,
) -> bool:
    if current_date is None or not description_parts or layout_profile is None:
        return False
    if layout_profile.profile_name != _SANTANDER_IB_EMPRESARIAL_365_MOBILE_GROUPED_LAYOUT:
        return False
    if getattr(grouped_date_match, "rest", "").strip():
        return False
    if not is_date_only_row(lines[index].text):
        return False
    if index + 1 >= len(lines):
        return False
    next_line = lines[index + 1]
    if next_line.page_number != lines[index].page_number:
        return False
    return is_amount_only_row(next_line.text)


def _should_try_ocr_reparse(result: PdfParseResult, *, page_count: int) -> bool:
    if result.parse_metrics.get("statement_no_activity"):
        return False
    if page_count < 2:
        return False
    if result.layout.layout_name != "generic_statement_ptbr":
        return False
    tx_count = len(result.transactions)
    if tx_count > max(3, page_count):
        return False
    confidence_band = str(result.parse_metrics.get("confidence_band", "")).strip().lower()
    if tx_count <= 2:
        return True
    return confidence_band == "low"


def _is_better_parse_result(*, candidate: PdfParseResult, baseline: PdfParseResult) -> bool:
    candidate_tx = len(candidate.transactions)
    baseline_tx = len(baseline.transactions)
    if candidate_tx >= baseline_tx + 2:
        return True
    if candidate_tx < baseline_tx:
        return False

    candidate_generic = candidate.layout.layout_name == "generic_statement_ptbr"
    baseline_generic = baseline.layout.layout_name == "generic_statement_ptbr"
    candidate_failed = int(candidate.parse_metrics.get("balance_consistency_failed", 0))
    baseline_failed = int(baseline.parse_metrics.get("balance_consistency_failed", 0))

    if candidate_tx > baseline_tx and (not candidate_generic or baseline_generic):
        return candidate_failed <= baseline_failed + 2
    if candidate_tx == baseline_tx and baseline_generic and not candidate_generic:
        return candidate_failed <= baseline_failed
    if candidate_tx == baseline_tx and candidate_failed + 2 < baseline_failed:
        return True
    return False


def _build_pdf_parse_result(
    *,
    parsed_rows: list[_ParsedTransaction],
    layout: PdfLayoutInference,
    layout_profile: DeclarativeLayoutProfile | None,
    selected_parser: str,
    parser_selection_reason: str,
    inline_decision: str,
    tabular_decision: str,
    columnar_decision: str,
    joined_text: str,
    source_page_texts: tuple[str, ...],
    page_count: int,
    flattened_line_count: int,
    invalid_date_candidates_skipped: int,
    grouped_transactions_count: int,
    inline_candidates_count: int,
    inline_transactions_count: int,
    tabular_candidates_count: int,
    tabular_transactions_count: int,
    columnar_candidates_count: int,
    columnar_transactions_count: int,
    multiline_candidates_count: int = 0,
    multiline_transactions_count: int = 0,
    multiline_decision: str = "not_evaluated",
    multiline_overlap_count: int = 0,
    multiline_coverage_gain: int = 0,
    multiline_conflict_count: int = 0,
    balance_checkpoints: dict[int, float] | None = None,
    validate_running_balances: bool = True,
    reverse_position_checks: bool = False,
) -> PdfParseResult:
    from app.application.parsers.pdf.statement_control_rows import is_opening_control

    # Specialized and generic readers share the same public movement contract.
    # Preserve existing checkpoints while removing any legacy imported control.
    excluded = [] if selected_parser == ITAU_NATIVE_MONTHLY_PARSER else [
        index for index, row in enumerate(parsed_rows) if is_opening_control(row)
    ]
    opening_controls = [parsed_rows[index] for index in excluded]
    if excluded:
        if balance_checkpoints:
            balance_checkpoints = {index-sum(position < index for position in excluded): value
                                   for index, value in balance_checkpoints.items()}
        # An opening imported by a legacy reader can cover cash plus investments.
        # Only independently established checkpoints may validate the cash ledger.
        parsed_rows = [row for index, row in enumerate(parsed_rows) if index not in excluded]
    if parser_selection_reason != "printed_statement_columns":
        parsed_rows = _reconcile_descending_implicit_signs_from_running_balance(
            parsed_rows,
            layout_name=layout.layout_name,
        )
    canonical_transactions = build_canonical_transactions(
        parsed_rows,
        bank_name=layout_profile.bank if layout_profile is not None else None,
        layout_name=layout.layout_name,
        layout_used_fallback=layout.used_fallback,
        layout_confidence=layout.confidence,
        source_parser=selected_parser,
    )
    running_balance_order = list(range(len(parsed_rows)))
    if (
        layout.layout_name == _STONE_CURRENT_ACCOUNT_A4_LAYOUT
        and not resolve_descending_running_balance(canonical_transactions)
    ):
        running_balance_order = resolve_ascending_running_balance_order(canonical_transactions)
    elif layout.layout_name == BRADESCO_EMPRESAS_LAYOUT:
        running_balance_order = resolve_bradesco_split_day_order(canonical_transactions, source_page_texts)
    if running_balance_order != list(range(len(parsed_rows))):
        parsed_rows = [parsed_rows[index] for index in running_balance_order]
        canonical_transactions = [canonical_transactions[index] for index in running_balance_order]
    transactions = [item.transaction for item in parsed_rows]
    column_order = comparison_order = None
    if parser_selection_reason == "printed_statement_columns" and transactions:
        dates = [row.date for row in transactions]
        if dates[0] != dates[-1] and dates == sorted(dates, reverse=dates[0] > dates[-1]):
            column_order = comparison_order = dates[0] > dates[-1]
        elif len(dates) > 1 and not balance_checkpoints and dates[0] == dates[-1]:
            # Reuse the exact, unique intraday chain for the comparison only.
            # A checkpoint or an ambiguous chain retains the reader's rules.
            chain = posting_bounds(canonical_transactions)
            if chain is not None:
                comparison_order = chain.descending
    # A reader may prove a reverse physical sequence by its printed opening
    # and internal controls. Compare in ledger order without sorting dates or
    # changing the publication order, even across a nonmonotone date boundary.
    balance_checked_count, balance_failed_count = annotate_balance_consistency(
        canonical_transactions[::-1] if reverse_position_checks else canonical_transactions,
        balance_checkpoints=balance_checkpoints,
        descending=False if reverse_position_checks else comparison_order,
        exact_cents=parser_selection_reason == "printed_statement_columns",
    ) if validate_running_balances else (0, 0)
    canonical_quality_metrics = build_canonical_quality_metrics(canonical_transactions)
    parse_metrics = build_pdf_parse_metrics(
        page_count=page_count,
        extracted_char_count=len(joined_text),
        flattened_line_count=flattened_line_count,
        invalid_date_candidates_skipped=invalid_date_candidates_skipped,
        grouped_transactions_count=grouped_transactions_count,
        inline_candidates_count=inline_candidates_count,
        inline_transactions_count=inline_transactions_count,
        tabular_candidates_count=tabular_candidates_count,
        tabular_transactions_count=tabular_transactions_count,
        columnar_candidates_count=columnar_candidates_count,
        columnar_transactions_count=columnar_transactions_count,
        selected_parser=selected_parser,
        parser_selection_reason=parser_selection_reason,
        inline_decision=inline_decision,
        tabular_decision=tabular_decision,
        columnar_decision=columnar_decision,
        layout_used_fallback=layout.used_fallback,
        balance_consistency_checked=balance_checked_count,
        balance_consistency_failed=balance_failed_count,
        canonical_quality_metrics=canonical_quality_metrics,
    )
    if column_order is not None:
        parse_metrics["column_dates_descending"] = int(column_order)
    parse_metrics["multiline_candidates_count"] = multiline_candidates_count
    parse_metrics["multiline_transactions_count"] = multiline_transactions_count
    parse_metrics["multiline_decision"] = multiline_decision
    parse_metrics["multiline_overlap_count"] = multiline_overlap_count
    parse_metrics["multiline_coverage_gain"] = multiline_coverage_gain
    parse_metrics["multiline_conflict_count"] = multiline_conflict_count
    parse_metrics["partial_statement"] = int(any("partial_statement" in row.warnings for row in canonical_transactions))
    if opening_controls:
        parse_metrics["opening_controls_excluded"] = len(opening_controls)
        if len(opening_controls) == 1:
            control = opening_controls[0]
            if "opening_inferred_from_posting" in control.warnings:
                parse_metrics.update(derived_opening_balance=control.transaction.amount, opening_inferred_from="posting",
                                     financial_controls_validated=0, confidence_band="low",
                                     balance_validation_status="opening_inferred_from_posting",
                                     export_recommendation="review_recommended",
                                     export_recommendation_reason="opening_inferred_from_posting")
            else:
                parse_metrics["printed_opening_balance"] = (control.running_balance if control.running_balance is not None
                                                            else control.transaction.amount)
    return PdfParseResult(
        transactions=transactions,
        canonical_transactions=canonical_transactions,
        layout=layout,
        extracted_text=joined_text,
        parse_metrics=parse_metrics,
        source_page_texts=source_page_texts,
    )


def _reconcile_descending_implicit_signs_from_running_balance(
    parsed_rows: list[_ParsedTransaction],
    *,
    layout_name: str,
) -> list[_ParsedTransaction]:
    if not uses_descending_running_balance(layout_name) or len(parsed_rows) < 2:
        return parsed_rows

    reconciled_rows = list(parsed_rows)
    tolerance = 0.02
    for index, (current, following) in enumerate(zip(parsed_rows, parsed_rows[1:])):
        if current.has_explicit_amount_sign or current.raw_amount_token is None:
            continue
        if current.running_balance is None or following.running_balance is None:
            continue
        if following.transaction.date > current.transaction.date:
            continue

        balance_delta = round(current.running_balance - following.running_balance, 2)
        amount_abs = abs(current.transaction.amount)
        positive_error = abs(balance_delta - amount_abs)
        negative_error = abs(balance_delta + amount_abs)
        if positive_error <= tolerance and positive_error + 0.005 < negative_error:
            signed_amount = amount_abs
        elif negative_error <= tolerance and negative_error + 0.005 < positive_error:
            signed_amount = -amount_abs
        else:
            continue

        if abs(current.transaction.amount - signed_amount) <= 0.005:
            continue
        reconciled_rows[index] = _replace_parsed_transaction_amount(
            parsed_row=current,
            amount=signed_amount,
            warning="amount_sign_from_printed_balances",
        )

    return reconciled_rows


def _extract_pdf_page_texts(
    raw_bytes: bytes,
    on_ocr_progress: Callable[[int, int], None] | None = None,
) -> list[str]:
    native_read_error: InvalidFileContentError | None = None
    try:
        pages = _read_native_pdf_page_texts(raw_bytes)
    except InvalidFileContentError as exc:
        if getattr(exc, "_pdf_structure_read_ok", None) is not True:
            raise
        pages = []
        native_read_error = exc
    if pages:
        return pages
    if is_pdf_ocr_enabled():
        if on_ocr_progress is None:
            ocr_pages = extract_pdf_page_texts_with_ocr(raw_bytes)
        else:
            ocr_pages = extract_pdf_page_texts_with_ocr(raw_bytes, on_ocr_progress)
        if ocr_pages:
            return ocr_pages

    if native_read_error is not None:
        raise native_read_error
    raise InvalidFileContentError(PDF_OCR_DISABLED_MESSAGE)


def _read_native_pdf_page_texts(raw_bytes: bytes) -> list[str]:
    return text_extraction.read_native_pdf_page_texts(raw_bytes)


def _read_layout_native_pdf_page_texts(raw_bytes: bytes) -> list[str]:
    return text_extraction.read_layout_native_pdf_page_texts(raw_bytes)


def _read_pdf_page_count(raw_bytes: bytes) -> int:
    return text_extraction.read_pdf_page_count(raw_bytes)


def _flatten_statement_lines(page_texts: list[str], *, preserve_layout_spacing: bool = False) -> list[_PdfLine]:
    lines: list[_PdfLine] = []
    for page_index, page_text in enumerate(page_texts):
        for line_index, line in enumerate(page_text.splitlines()):
            cleaned = line.rstrip() if preserve_layout_spacing else " ".join(line.split())
            if cleaned.strip():
                lines.append(_PdfLine(text=cleaned, page_number=page_index + 1, line_number=line_index + 1))
    return lines


def _filter_invalid_leading_date_candidate_lines(lines: list[_PdfLine]) -> tuple[list[_PdfLine], int]:
    filtered_lines: list[_PdfLine] = []
    skipped = 0
    inferred_year = _infer_default_statement_year_from_lines(lines)

    for index, line in enumerate(lines):
        raw_date = _extract_leading_date_candidate(line.text)
        if raw_date is None:
            filtered_lines.append(line)
            continue
        try:
            parse_row_date(raw_date, fallback_year=line.statement_year or inferred_year)
        except PdfFinancialValidationError:
            # This can be a counter or a field owned by a specialist. Never
            # drop a potentially financial row just because its year is missing.
            filtered_lines.append(line)
            continue
        except InvalidFileContentError:
            skipped += 1
            continue
        filtered_lines.append(line)

    return filtered_lines, skipped


def _extract_leading_date_candidate(raw_line: str) -> str | None:
    stripped_line = raw_line.strip()
    numeric_candidate = extract_leading_date_candidate(stripped_line)
    if numeric_candidate is not None:
        return numeric_candidate
    if is_date_only_row(stripped_line):
        return stripped_line
    match = match_tabular_date_prefix(stripped_line)
    if match is not None:
        return match.group("date")
    return None


def _parse_grouped_statement_lines(
    lines: list[_PdfLine],
    *,
    layout_profile: DeclarativeLayoutProfile | None = None,
    has_native_layout_spacing: bool = False,
    controls: list[dict] | None = None,
    daily: DailyGroups | None = None,
) -> list[_ParsedTransaction]:
    transactions: list[_ParsedTransaction] = []
    current_date: str | None = None
    current_section_hint: str | None = None
    description_parts: list[str] = []
    inferred_year = _infer_default_statement_year_from_lines(lines)
    last_transaction_index: int | None = None
    last_known_running_balance: float | None = None
    pending_opening_balance_label: str | None = None
    pending_opening_balance_line: _PdfLine | None = None
    opening_balance_amount: float | None = None
    opening_balance_amount_line: _PdfLine | None = None
    opening_balance_inserted = False
    current_page_number: int | None = None
    skipping_repeated_page_header = False
    last_attached_running_balance_line: tuple[int, int, int] | None = None
    contact_footer_page: int | None = None
    description_end_index = -1
    footers = page_footer_indexes(lines)
    headers = repeated_column_indexes(lines)
    footer_pages = {lines[i].page_number for i in footers}
    header_pages = {lines[i].page_number for i in headers}
    structural = footers | headers

    for index, line in enumerate(lines):
        if index <= description_end_index:
            continue
        if current_page_number is None:
            current_page_number = line.page_number
        elif line.page_number != current_page_number:
            # A known table boundary closes the preceding page's own details.
            # Never carry the buffered text into a new transaction.
            if (current_page_number in footer_pages or line.page_number in header_pages) and (
                transactions and transactions[-1].source_page == current_page_number
            ):
                _flush_grouped_description_continuation(
                    transactions=transactions,
                    last_transaction_index=last_transaction_index,
                    description_parts=description_parts,
                    current_date=current_date,
                )
            # Do not carry grouped parsing context across pages; page headers can contain
            # amount-like tokens such as "Total Disponível" that must not attach to prior rows.
            preserve_current_date = _should_preserve_grouped_date_across_page(
                layout_profile=layout_profile,
                current_date=current_date,
                has_transactions=bool(transactions),
            )
            current_page_number = line.page_number
            if (
                preserve_current_date
                and layout_profile is not None
                and layout_profile.profile_name == _BRADESCO_NET_EMPRESA_MONTHLY_LAYOUT
                and last_transaction_index is not None
            ):
                current_date = transactions[last_transaction_index].transaction.date
            else:
                current_date = current_date if preserve_current_date else None
            current_section_hint = None
            description_parts = []
            pending_opening_balance_label = None
            pending_opening_balance_line = None
            skipping_repeated_page_header = bool(
                preserve_current_date
                and layout_profile is not None
                and (
                    layout_profile.profile_name == _ITAU_MONTHLY_AUTOMATIC_INVESTMENTS_LAYOUT
                    or _starts_bradesco_grouped_repeated_page_header(
                        lines=lines,
                        start_index=index,
                        page_number=line.page_number,
                        layout_profile=layout_profile,
                    )
                )
            )

        if daily:
            if index in daily.closed:
                current_date = current_section_hint = None
                description_parts = []
                continue
            if index in daily.details and attach_detail(transactions, lines[daily.details[index]], line):
                continue
            if index in daily.skip:
                continue
        if index in structural:
            continue
        normalized_line = _normalize_text(line.text)
        if line.page_number == contact_footer_page:
            continue
        if (
            transactions
            and normalized_line.startswith("CENTRAL DE ATENDIMENTO SANTANDER")
            and not find_profile_tabular_amount_tokens(line.text, None)
        ):
            description_parts = _flush_grouped_description_continuation(
                transactions=transactions,
                last_transaction_index=last_transaction_index,
                description_parts=description_parts,
                current_date=current_date,
            )
            contact_footer_page = line.page_number
            continue
        if _is_sicoob_report_timestamp(
            line_text=line.text,
            layout_profile=layout_profile,
        ):
            continue
        if _is_sicoob_page_counter(
            line_text=line.text,
            layout_profile=layout_profile,
        ):
            continue
        if _is_bradesco_grouped_page_counter(
            normalized_line=normalized_line,
            layout_profile=layout_profile,
        ):
            continue
        if (
            layout_profile is not None
            and layout_profile.profile_name == _ITAU_MONTHLY_AUTOMATIC_INVESTMENTS_LAYOUT
            and normalized_line == "-"
            and last_attached_running_balance_line
            == (line.page_number, line.line_number - 1, last_transaction_index)
            and last_transaction_index is not None
        ):
            transaction = transactions[last_transaction_index]
            if transaction.running_balance is not None:
                transactions[last_transaction_index] = _attach_running_balance_and_reconcile_sign(
                    transaction=transaction,
                    running_balance=-abs(transaction.running_balance),
                    previous_running_balance=None,
                )
                last_known_running_balance = transactions[last_transaction_index].running_balance
                last_attached_running_balance_line = None
                continue
        if skipping_repeated_page_header:
            if (
                layout_profile is not None
                and layout_profile.profile_name == _BRADESCO_NET_EMPRESA_MONTHLY_LAYOUT
            ):
                if _is_bradesco_grouped_repeated_page_header_end(normalized_line):
                    skipping_repeated_page_header = False
                continue
            if _is_grouped_repeated_page_header_line(normalized_line):
                continue
            skipping_repeated_page_header = False
        if (
            current_date is not None
            and layout_profile is not None
            and layout_profile.profile_name == _ITAU_MONTHLY_AUTOMATIC_INVESTMENTS_LAYOUT
            and _is_itau_monthly_sidebar_or_note_line(normalized_line)
        ):
            continue
        if _is_terminal_grouped_statement_section_boundary(
            line.text,
            layout_profile=layout_profile,
            has_transactions=bool(transactions),
        ):
            break
        if _is_bradesco_grouped_section_boundary(
            line_text=line.text,
            layout_profile=layout_profile,
        ):
            _flush_grouped_description_continuation(
                transactions=transactions,
                last_transaction_index=last_transaction_index,
                description_parts=description_parts,
                current_date=current_date,
            )
            current_date = None
            current_section_hint = None
            description_parts = []
            continue
        control = detached_control(lines, index, normalized_line, current_date)
        if control and controls is not None:
            controls.append(control)
        # Preserve legacy opening candidates for parser selection and adjacent
        # sign resolution. The public movement filter removes them afterwards.
        # A terminal or non-ledger position must never attach to a posting.
        if control and (control["kind"] == "closing" or control["nature"] != "ledger"):
            description_end_index = index + 1
            current_date = current_section_hint = None
            description_parts = []
            continue
        if normalized_line.startswith("SALDO ANTERIOR") or normalized_line.startswith("SALDO INICIAL"):
            pending_opening_balance_label = "SALDO ANTERIOR" if "ANTERIOR" in normalized_line else "SALDO INICIAL"
            pending_opening_balance_line = line
            current_date = None
            description_parts = []
            continue
        if (
            pending_opening_balance_label is not None
            and opening_balance_amount is None
            and current_date is None
            and is_amount_only_row(line.text)
        ):
            opening_balance_amount = parse_pdf_amount(line.text)
            opening_balance_amount_line = line
            continue

        grouped_date_match = parse_grouped_date_line(
            normalized_line,
            inferred_year=line.statement_year or inferred_year,
            allow_slash_date_rest=bool(
                layout_profile is not None
                and layout_profile.profile_name == _SICOOB_SISBR_MONOSPACE_DC_LAYOUT
            ),
        )
        if grouped_date_match is not None:
            if _should_treat_grouped_date_line_as_description_continuation(
                lines=lines,
                index=index,
                grouped_date_match=grouped_date_match,
                current_date=current_date,
                description_parts=description_parts,
                layout_profile=layout_profile,
            ):
                description_parts = _append_grouped_description_part(
                    description_parts=description_parts,
                    raw_text=line.text,
                )
                continue
            description_parts = _flush_grouped_description_continuation(
                transactions=transactions,
                last_transaction_index=last_transaction_index,
                description_parts=description_parts,
                current_date=current_date,
            )
            current_date, current_section_hint, description_parts, inline_transaction = _parse_grouped_date_line_state(
                line=line,
                grouped_date=grouped_date_match.date,
                grouped_rest=grouped_date_match.rest,
            )
            if (
                inline_transaction is None
                and layout_profile is not None
                and layout_profile.profile_name == _SICOOB_SISBR_MONOSPACE_DC_LAYOUT
            ):
                inline_description = _extract_sicoob_split_row_description(grouped_date_match.rest)
                if inline_description:
                    description_parts = [inline_description]
            if inline_transaction is not None:
                if (
                    not opening_balance_inserted
                    and opening_balance_amount is not None
                    and pending_opening_balance_label is not None
                ):
                    if _should_import_grouped_opening_balance(layout_profile):
                        opening_row = _build_parsed_transaction(
                            date=grouped_date_match.date,
                            description=pending_opening_balance_label,
                            amount=opening_balance_amount,
                            source_page=(opening_balance_amount_line or pending_opening_balance_line or line).page_number,
                            source_line=(opening_balance_amount_line or pending_opening_balance_line or line).line_number,
                            has_explicit_amount_sign=has_explicit_amount_sign(
                                (opening_balance_amount_line or line).text
                            ),
                        )
                        transactions.append(opening_row)
                        last_transaction_index = len(transactions) - 1
                    last_known_running_balance = opening_balance_amount
                    opening_balance_inserted = True
                transactions.append(inline_transaction)
                last_transaction_index = len(transactions) - 1
                description_parts = []
            continue

        # A recovered day belongs to this signed row alone. Do not reopen
        # the page cursor for a later section, balance or untyped amount.
        row_date = current_date or (daily.inherited.get(index) if daily else None)
        if row_date is None:
            continue
        prefix = daily.prefixes.get(index) if daily else None
        if prefix is not None:
            description_parts = [lines[prefix].text.strip()]

        current_section_hint, description_parts, should_continue = _update_grouped_section_state(
            normalized_line=normalized_line,
            current_section_hint=current_section_hint,
            description_parts=description_parts,
        )
        if should_continue:
            continue

        description_parts, should_continue = _handle_grouped_ignored_line(
            normalized_line=normalized_line,
            description_parts=description_parts,
        )
        if should_continue:
            continue

        grouped_value_line = _normalize_sicoob_ocr_credit_line(
            line=line,
            layout_profile=layout_profile,
        )
        if layout_profile is None and description_parts and index > 0:
            grouped_value_line = _with_adjacent_grouped_amount_sign(grouped_value_line, previous=lines[index - 1])
        inherited_date_transaction = _parse_grouped_inherited_date_line(
            current_date=row_date,
            line=grouped_value_line,
            section_hint=current_section_hint,
            layout_profile=layout_profile,
            description_parts=description_parts,
        )
        if inherited_date_transaction is not None:
            if prefix is not None:
                party = lines[prefix]
                inherited_date_transaction = replace(inherited_date_transaction, source_line_refs=(
                    (party.page_number, party.line_number), (line.page_number, line.line_number),
                ))
            previous_running_balance = _resolve_adjacent_grouped_running_balance(
                transactions=transactions,
                last_transaction_index=last_transaction_index,
            )
            if inherited_date_transaction.running_balance is not None and previous_running_balance is not None:
                inherited_date_transaction = _attach_running_balance_and_reconcile_sign(
                    transaction=inherited_date_transaction,
                    running_balance=inherited_date_transaction.running_balance,
                    previous_running_balance=previous_running_balance,
                )
            if has_native_layout_spacing:
                inherited_date_transaction, description_end_index = extend_grouped_description(
                    inherited_date_transaction, lines, index, structural,
                )
            transactions.append(inherited_date_transaction)
            last_transaction_index = len(transactions) - 1
            description_parts = []
            if inherited_date_transaction.running_balance is not None:
                last_known_running_balance = inherited_date_transaction.running_balance
            continue

        if current_date is None:
            continue

        if (
            layout_profile is not None
            and layout_profile.profile_name == _ITAU_MONTHLY_AUTOMATIC_INVESTMENTS_LAYOUT
            and any(_normalize_text(part).startswith("SALDO APLIC") for part in description_parts)
        ):
            description_parts = ["SALDO APLIC"]
        pre_amount_description_parts = description_parts
        description_parts = _prepare_grouped_amount_only_description_parts(
            transactions=transactions,
            last_transaction_index=last_transaction_index,
            description_parts=description_parts,
            current_date=current_date,
            layout_profile=layout_profile,
        )
        parsed_row, description_parts, should_continue = _handle_grouped_amount_only_line(
            current_date=current_date,
            description_parts=description_parts,
            line=grouped_value_line,
            section_hint=current_section_hint,
        )
        if should_continue:
            if parsed_row is not None:
                if (
                    not opening_balance_inserted
                    and opening_balance_amount is not None
                    and pending_opening_balance_label is not None
                ):
                    if _should_import_grouped_opening_balance(layout_profile):
                        opening_row = _build_parsed_transaction(
                            date=parsed_row.transaction.date,
                            description=pending_opening_balance_label,
                            amount=opening_balance_amount,
                            source_page=(opening_balance_amount_line or pending_opening_balance_line or line).page_number,
                            source_line=(opening_balance_amount_line or pending_opening_balance_line or line).line_number,
                            has_explicit_amount_sign=has_explicit_amount_sign(
                                (opening_balance_amount_line or line).text
                            ),
                        )
                        transactions.append(opening_row)
                        last_transaction_index = len(transactions) - 1
                    last_known_running_balance = opening_balance_amount
                    opening_balance_inserted = True
                transactions.append(parsed_row)
                last_transaction_index = len(transactions) - 1
                if parsed_row.running_balance is not None:
                    last_known_running_balance = parsed_row.running_balance
            elif _is_balance_snapshot_description(pre_amount_description_parts):
                parsed_balance_snapshot = _build_grouped_opening_balance_transaction(
                    current_date=current_date,
                    description_parts=pre_amount_description_parts,
                    line=grouped_value_line,
                    transactions=transactions,
                    opening_balance_inserted=opening_balance_inserted,
                )
                if parsed_balance_snapshot is not None:
                    transactions.append(parsed_balance_snapshot)
                    last_transaction_index = len(transactions) - 1
                    last_known_running_balance = parsed_balance_snapshot.transaction.amount
                    opening_balance_inserted = True
                else:
                    last_known_running_balance = parse_pdf_amount(grouped_value_line.text)
            elif _can_attach_grouped_running_balance(description_parts=description_parts, last_transaction_index=last_transaction_index):
                previous_balance = None
                if _has_adjacent_previous_running_balance_context(transactions, last_transaction_index):
                    previous_balance = _resolve_previous_running_balance(transactions, last_transaction_index)
                    if previous_balance is None:
                        previous_balance = last_known_running_balance
                transactions[last_transaction_index] = _attach_running_balance_and_reconcile_sign(
                    transaction=transactions[last_transaction_index],
                    running_balance=parse_pdf_amount(grouped_value_line.text),
                    previous_running_balance=previous_balance,
                )
                last_known_running_balance = transactions[last_transaction_index].running_balance
                last_attached_running_balance_line = (
                    line.page_number,
                    line.line_number,
                    last_transaction_index,
                )
            continue

        description_parts = _append_grouped_description_part(
            description_parts=description_parts,
            raw_text=line.text,
        )

    _flush_grouped_description_continuation(
        transactions=transactions,
        last_transaction_index=last_transaction_index,
        description_parts=description_parts,
        current_date=current_date,
    )
    return transactions


def _is_bradesco_grouped_section_boundary(
    *,
    line_text: str,
    layout_profile: DeclarativeLayoutProfile | None,
) -> bool:
    if layout_profile is None or layout_profile.profile_name != _BRADESCO_NET_EMPRESA_MONTHLY_LAYOUT:
        return False
    normalized_line = _normalize_text(line_text)
    return normalized_line == "TOTAL" or normalized_line.startswith("ULTIMOS LANCAMENTOS")


def _is_bradesco_grouped_page_counter(
    *,
    normalized_line: str,
    layout_profile: DeclarativeLayoutProfile | None,
) -> bool:
    return bool(
        layout_profile is not None
        and layout_profile.profile_name == _BRADESCO_NET_EMPRESA_MONTHLY_LAYOUT
        and _BRADESCO_SLASH_PAGE_COUNTER_PATTERN.fullmatch(normalized_line)
    )


def _starts_bradesco_grouped_repeated_page_header(
    *,
    lines: list[_PdfLine],
    start_index: int,
    page_number: int,
    layout_profile: DeclarativeLayoutProfile | None,
) -> bool:
    if layout_profile is None or layout_profile.profile_name != _BRADESCO_NET_EMPRESA_MONTHLY_LAYOUT:
        return False
    page_prefix = [
        _normalize_text(candidate.text)
        for candidate in lines[start_index : start_index + 20]
        if candidate.page_number == page_number
    ]
    return any("EXTRATO MENSAL / POR PERIODO" in text for text in page_prefix) and any(
        _is_bradesco_grouped_repeated_page_header_end(text) for text in page_prefix
    )


def _is_bradesco_grouped_repeated_page_header_end(normalized_line: str) -> bool:
    return normalized_line == "SALDO (R$)" or normalized_line.endswith(" SALDO (R$)")


def _should_import_grouped_opening_balance(
    layout_profile: DeclarativeLayoutProfile | None,
) -> bool:
    if layout_profile is not None and layout_profile.profile_name == _SICOOB_SISBR_MONOSPACE_DC_LAYOUT:
        return False
    if layout_profile is None or layout_profile.profile_name != _BANK_AGENCY_DEBIT_CREDIT_LAYOUT:
        return True
    return should_import_profile_opening_balance(layout_profile)


def _is_terminal_grouped_statement_section_boundary(
    line_text: str,
    *,
    layout_profile: DeclarativeLayoutProfile | None,
    has_transactions: bool,
) -> bool:
    if _is_terminal_statement_section_boundary(line_text, layout_profile=layout_profile):
        return True
    if not has_transactions or layout_profile is None:
        return False
    if layout_profile.profile_name == _BANK_AGENCY_DEBIT_CREDIT_LAYOUT:
        return _normalize_text(line_text) == "TOTAL"
    return (
        layout_profile.profile_name == _SANTANDER_CONSOLIDATED_INTELLIGENT_LAYOUT
        and _normalize_text(line_text).startswith("PERIODO:")
    )


def _should_preserve_grouped_date_across_page(
    *,
    layout_profile: DeclarativeLayoutProfile | None,
    current_date: str | None,
    has_transactions: bool,
) -> bool:
    return bool(
        current_date
        and has_transactions
        and layout_profile is not None
        and layout_profile.profile_name
        in {
            _BRADESCO_NET_EMPRESA_MONTHLY_LAYOUT,
            _ITAU_MONTHLY_AUTOMATIC_INVESTMENTS_LAYOUT,
            _BANK_AGENCY_DEBIT_CREDIT_LAYOUT,
            _SICOOB_SISBR_MONOSPACE_DC_LAYOUT,
        }
    )


def _is_sicoob_report_timestamp(
    *,
    line_text: str,
    layout_profile: DeclarativeLayoutProfile | None,
) -> bool:
    return bool(
        layout_profile is not None
        and layout_profile.profile_name == _SICOOB_SISBR_MONOSPACE_DC_LAYOUT
        and re.fullmatch(
            r"\s*\d{1,2}/\d{1,2}/\d{4}\s*,\s*\d{1,2}:\d{2}\s*",
            line_text,
        )
    )


def _is_sicoob_page_counter(
    *,
    line_text: str,
    layout_profile: DeclarativeLayoutProfile | None,
) -> bool:
    return bool(
        layout_profile is not None
        and layout_profile.profile_name == _SICOOB_SISBR_MONOSPACE_DC_LAYOUT
        and re.fullmatch(r"\s*\d{1,3}/\d{1,3}\s*", line_text)
    )


def _extract_sicoob_split_row_description(grouped_rest: str) -> str:
    match = re.match(r"^\s*\d[\d.]*\s+(?P<description>.+?)\s*$", grouped_rest)
    if match is None:
        return ""
    return match.group("description")


def _normalize_sicoob_ocr_credit_line(
    *,
    line: _PdfLine,
    layout_profile: DeclarativeLayoutProfile | None,
) -> _PdfLine:
    if layout_profile is None or layout_profile.profile_name != _SICOOB_SISBR_MONOSPACE_DC_LAYOUT:
        return line
    match = re.fullmatch(r"\s*(?P<amount>\d[\d.]*,\d{2})0\s*", line.text)
    if match is None:
        return line
    return _PdfLine(
        text=f"{match.group('amount')}C",
        page_number=line.page_number,
        line_number=line.line_number,
    )


def _is_grouped_repeated_page_header_line(normalized_line: str) -> bool:
    if normalized_line in {
        "EXTRATO",
        "MENSAL",
        "EXTRATO MENSAL",
        "DATA",
        "DESCRICAO",
        "DOCUMENTO",
        "CREDITO (R$)",
        "DEBITO (R$)",
        "SALDO (R$)",
        "ENTRADAS R$",
        "SAIDAS R$",
        "SALDO R$",
        "(CREDITOS)",
        "(DEBITOS)",
    }:
        return True
    if normalized_line.startswith("ITAU") or normalized_line.startswith("AG "):
        return True
    if re.fullmatch(r"\d{3}\|\d{3}", normalized_line):
        return True
    return re.fullmatch(
        r"(?:JAN|FEV|MAR|ABR|MAI|JUN|JUL|AGO|SET|OUT|NOV|DEZ)\s+20\d{2}",
        normalized_line,
    ) is not None


def _is_itau_monthly_sidebar_or_note_line(normalized_line: str) -> bool:
    if normalized_line in {"FINAL DO", "EXTRATO"}:
        return True
    if normalized_line.startswith("G =") and normalized_line.endswith("PROGRAMADA"):
        return True
    if normalized_line.startswith("P =") and "AUTOM" in normalized_line:
        return True
    return normalized_line.startswith(
        ("PARA DEMAIS SIGLAS, CONSULTE AS NOTAS", "EXPLICATIVAS NO")
    )


def _parse_inline_statement_rows(lines: list[_PdfLine]) -> tuple[list[_ParsedTransaction], int]:
    transactions: list[_ParsedTransaction] = []
    candidates = 0
    default_year = _infer_default_statement_year_from_lines(lines)
    pending_inline: tuple[str, str, int, int, int | None] | None = None
    pending_columnar_inline: list[tuple[str, str, int, int, int | None]] = []
    columnar_amount_mode = False
    columnar_balance_mode = False
    saw_opening_balance_label = False
    opening_balance_label = "SALDO ANTERIOR"
    columnar_running_balances: list[float] = []

    for line in lines:
        if pending_inline is not None:
            _, _, source_page, _, _ = pending_inline
            if line.page_number != source_page:
                pending_inline = None

        normalized_line = _normalize_text(line.text)
        if normalized_line.startswith("SALDO ANTERIOR"):
            saw_opening_balance_label = True
            opening_balance_label = "SALDO ANTERIOR"
        elif normalized_line.startswith("SALDO INICIAL"):
            saw_opening_balance_label = True
            opening_balance_label = "SALDO INICIAL"
        if pending_columnar_inline and _is_inline_columnar_amount_header(normalized_line):
            columnar_amount_mode = True
        if _is_inline_columnar_balance_header(normalized_line) and (transactions or pending_columnar_inline):
            columnar_balance_mode = True

        stripped_line = line.text.strip()
        if columnar_balance_mode and is_amount_only_row(stripped_line):
            columnar_running_balances.append(parse_pdf_amount(stripped_line))
            continue
        if columnar_balance_mode and stripped_line and not _is_inline_columnar_balance_header(normalized_line):
            columnar_balance_mode = False

        if columnar_amount_mode and pending_columnar_inline and is_amount_only_row(stripped_line):
            pending_date, pending_description, source_page, source_line, year = pending_columnar_inline.pop(0)
            amount = parse_pdf_amount(stripped_line)
            signed_amount = compute_hint_signed_amount(raw_amount=amount, description=pending_description)
            transactions.append(
                _build_parsed_transaction(
                    date=parse_row_date(pending_date, fallback_year=year),
                    description=pending_description,
                    amount=signed_amount,
                    source_page=source_page,
                    source_line=source_line,
                )
            )
            candidates += 1
            pending_inline = None
            if not pending_columnar_inline:
                columnar_amount_mode = False
            continue

        if pending_inline is not None and is_amount_only_row(line.text.strip()):
            pending_date, pending_description, source_page, source_line, year = pending_inline
            amount = parse_pdf_amount(line.text.strip())
            signed_amount = compute_hint_signed_amount(raw_amount=amount, description=pending_description)
            transactions.append(
                _build_parsed_transaction(
                    date=parse_row_date(pending_date, fallback_year=year),
                    description=pending_description,
                    amount=signed_amount,
                    source_page=source_page,
                    source_line=source_line,
                )
            )
            candidates += 1
            pending_inline = None
            continue
        if pending_inline is not None:
            pending_date, pending_description, source_page, source_line, year = pending_inline
            continuation = line.text.strip()
            if _is_inline_pending_continuation_blocker(continuation):
                pending_inline = None
                pending_columnar_inline = []
                columnar_amount_mode = False
                continue
            if _is_inline_pending_noise_line(continuation):
                continue
            if continuation and not match_inline_row(continuation) and not should_skip_transaction_description(continuation):
                pending_inline = (
                    pending_date,
                    f"{pending_description} {continuation}".strip(),
                    source_page,
                    source_line,
                    year,
                )
                continue
            pending_inline = None

        inferred_year = line.statement_year or default_year
        parsed_row = _parse_inline_statement_line(line=line, inferred_year=inferred_year)
        if parsed_row is None:
            match = match_inline_row(line.text)
            if match:
                rest = match.group("rest").strip()
                if rest and extract_single_trailing_amount_match(rest) is None and not should_skip_transaction_description(rest):
                    # Resolve only when an amount is actually assigned. A
                    # heading or timestamp can also look like a partial row.
                    pending_inline = (match.group("date"), rest, line.page_number, line.line_number, inferred_year)
                    pending_columnar_inline.append(pending_inline)
                    continue
            pending_inline = None
            pending_columnar_inline = []
            columnar_amount_mode = False
            continue
        pending_inline = None
        pending_columnar_inline = []
        columnar_amount_mode = False
        candidates += 1
        transactions.append(parsed_row)

    if saw_opening_balance_label and columnar_running_balances and transactions:
        first_transaction = transactions[0]
        inferred = True
        inferred_opening_balance = round(columnar_running_balances[0] - first_transaction.transaction.amount, 2)
        if len(columnar_running_balances) >= 2:
            first_balance = columnar_running_balances[0]
            second_balance = columnar_running_balances[1]
            delta = round(second_balance - first_balance, 2)
            first_amount = round(first_transaction.transaction.amount, 2)
            if abs(delta - first_amount) <= 0.02:
                inferred_opening_balance = round(first_balance, 2)
                inferred = False
        opening_transaction = _build_parsed_transaction(
            date=first_transaction.transaction.date,
            description=opening_balance_label,
            amount=inferred_opening_balance,
            source_page=first_transaction.source_page,
            source_line=first_transaction.source_line,
        )
        if inferred:
            opening_transaction = replace(opening_transaction, warnings=["opening_inferred_from_posting"])
        transactions = [opening_transaction, *transactions]

    return transactions, candidates

    return transactions, candidates


def _bound_table_selection(page_texts, profile, scoped_lines):
    lines = _flatten_statement_lines(page_texts, preserve_layout_spacing=True)
    bound = bind_statement_columns(lines, single_value_profile=profile is not None)
    if not bound:
        return None
    year = _infer_default_statement_year_from_lines(lines)
    years = {(line.page_number, line.line_number): line.statement_year for line in scoped_lines if line.statement_year}
    rows = []
    for line, columns, refs in bound:
        row, _ = _classify_tabular_statement_line(
            line=line, inferred_year=years.get((line.page_number, line.line_number), year),
            tabular_profile=profile, columns=columns)
        if row is None:
            raise ambiguous(line.page_number)
        if (columns.typed and not columns.opening) or "credit" in columns.roles:
            if unsettled_posting(row.transaction.description):
                raise PdfFinancialValidationError(
                    f"Confira se a operação da página {line.page_number} foi efetivada antes de importar o extrato."
                )
            # The grid has separated summary controls and checked the
            # direction field. S2 must not classify its memo a second time.
            row.transaction.confirmed_posting = True
        rows.append(replace(row, source_line_refs=refs) if refs else row)
    if all(columns.typed for _, columns, _ in bound):
        check_typed_totals(lines, [row for row in rows if row.transaction.confirmed_posting])
    # Do not let a guessed delta, or a competing reader with more rows,
    # replace amounts bound to printed columns.
    return LayoutSpecificParseResult(rows, "tabular", "printed_statement_columns",
                                     ledger_controls=tuple(table_controls(lines)))


def _parse_tabular_statement_rows(
    lines: list[_PdfLine], *, layout_profile: DeclarativeLayoutProfile | None = None
) -> tuple[list[_ParsedTransaction], int]:
    transactions: list[_ParsedTransaction] = []
    candidates = 0
    default_year = _infer_default_statement_year_from_lines(lines)
    line_texts = _extract_line_texts(lines)
    tabular_profile = resolve_tabular_profile(line_texts, layout_profile=layout_profile)
    if (
        tabular_profile is None
        and layout_profile is not None
        and layout_profile.profile_name
        in {
            _SANTANDER_CONSOLIDATED_BASIC_LAYOUT,
            _SANTANDER_CONSOLIDATED_INTELLIGENT_LAYOUT,
            _ITAU_LANCAMENTOS_LAYOUT,
        }
    ):
        tabular_profile = layout_profile
    column_positions = _resolve_tabular_column_positions(line_texts) if tabular_profile is not None else None
    opening_balance_anchor_index = _resolve_opening_balance_anchor_index(lines)
    opening_running_balance = _resolve_tabular_opening_running_balance(
        lines=lines,
        anchor_index=opening_balance_anchor_index,
        tabular_profile=tabular_profile,
    )
    current_date: str | None = None
    date_formats = profile_date_formats(tabular_profile)
    index = 0
    while index < len(lines):
        line = lines[index]
        inferred_year = line.statement_year or default_year
        if opening_balance_anchor_index is not None and index < opening_balance_anchor_index:
            index += 1
            continue
        if _is_terminal_statement_section_boundary(line.text, layout_profile=tabular_profile):
            break
        if _is_tabular_date_group_boundary(line.text):
            current_date = None
        date_match = match_tabular_date_prefix(line.text, date_formats=date_formats)
        if date_match is not None:
            current_date = parse_row_date(
                date_match.group("date"),
                fallback_year=inferred_year,
                date_formats=date_formats,
            )
        dated_balance_consumed = _maybe_attach_tabular_dated_balance_block(
            transactions=transactions,
            lines=lines,
            start_index=index,
            inferred_year=inferred_year,
            layout_profile=layout_profile,
        )
        if dated_balance_consumed:
            index += dated_balance_consumed
            continue
        if _maybe_attach_tabular_running_balance_line(
            transactions=transactions,
            lines=lines,
            index=index,
            layout_profile=tabular_profile,
        ):
            index += 1
            continue
        parsed_row, is_candidate = _classify_tabular_statement_line(
            line=line,
            inferred_year=inferred_year,
            tabular_profile=tabular_profile,
            column_positions=column_positions,
        )
        if (parsed_row is None and layout_profile is not None
                and layout_profile.profile_name == _CAIXA_WEB_PERIOD_LAYOUT
                and re.search(r"\bSALDO (?:DO )?DIA\b", _normalize_text(line.text))):
            is_candidate = False
        consumed = 1
        if parsed_row is None:
            recovered_row, recovered_candidate, recovered_consumed = _recover_tabular_multiline_row(
                lines=lines,
                start_index=index,
                inferred_year=inferred_year,
                tabular_profile=tabular_profile,
            )
            if recovered_row is not None:
                parsed_row = recovered_row
                is_candidate = recovered_candidate
                consumed = recovered_consumed
        if (
            parsed_row is None
            and date_match is None
            and current_date is not None
            and _supports_inherited_tabular_dates(tabular_profile)
        ):
            parsed_row, is_candidate = _classify_inherited_tabular_statement_line(
                line=line,
                inherited_date=current_date,
                tabular_profile=tabular_profile,
                column_positions=column_positions,
            )
        candidates = _accumulate_tabular_row(
            transactions=transactions,
            parsed_row=parsed_row,
            is_candidate=is_candidate,
            candidates=candidates,
            initial_running_balance=opening_running_balance,
            layout_profile=tabular_profile,
        )
        index += max(1, consumed)

    if (opening_balance_anchor_index is not None and opening_running_balance is not None
            and not (tabular_profile and uses_descending_running_balance(tabular_profile.profile_name))):
        transactions = _resolve_adjacent_directions(
            transactions, lines[opening_balance_anchor_index], opening_running_balance)
    return transactions, candidates


def _resolve_adjacent_directions(rows, opening, initial_balance):
    """An exact difference can distinguish signs even inside the comparison tolerance."""
    if (not re.fullmatch(r"SALDO (?:ANTERIOR|INICIAL)\s+(?:R\$\s*)?[+-]?\s*[\d.]+,\d{2}\s*[CD]?",
                         _normalize_text(opening.text))
            or any(a.transaction.date > b.transaction.date for a, b in zip(rows, rows[1:]))):
        return rows
    result = list(rows)
    previous, page, line = initial_balance, opening.page_number, opening.line_number
    for i, row in enumerate(rows):
        if (previous is None or row.running_balance is None or page != row.source_page
                or line is None or row.source_line != line + 1):
            break
        delta = Decimal(str(row.running_balance)) - Decimal(str(previous))
        amount = Decimal(str(row.transaction.amount))
        if not row.has_explicit_amount_sign and amount and delta == -amount:
            result[i] = _replace_parsed_transaction_amount(
                parsed_row=row, amount=-row.transaction.amount, warning="amount_sign_from_printed_balances")
        elif delta != amount:
            break
        previous, line = row.running_balance, row.source_line
    return result


def _supports_inherited_tabular_dates(tabular_profile: DeclarativeLayoutProfile | None) -> bool:
    return tabular_profile is not None and tabular_profile.profile_name in _INHERITED_TABULAR_DATE_LAYOUTS


def _is_tabular_date_group_boundary(line_text: str) -> bool:
    normalized_line = _normalize_text(line_text)
    return normalized_line == "TOTAL" or normalized_line.startswith("ULTIMOS LANCAMENTOS")


def _is_terminal_statement_section_boundary(
    line_text: str, *, layout_profile: DeclarativeLayoutProfile | None
) -> bool:
    if layout_profile is None:
        return False
    normalized_line = _normalize_text(line_text)
    if layout_profile.profile_name == "bradesco_net_empresa_extrato_mensal_por_periodo_v1":
        return normalized_line.startswith("SALDOS INVEST")
    if layout_profile.profile_name == _SANTANDER_CONSOLIDATED_INTELLIGENT_LAYOUT:
        return normalized_line.startswith("SALDOS POR PERIODO")
    if layout_profile.profile_name == _ITAU_MONTHLY_AUTOMATIC_INVESTMENTS_LAYOUT:
        return normalized_line.startswith(("SALDO FINAL", "TOTALIZADOR DE APLICACOES AUTOMATICAS"))
    if layout_profile.profile_name == _ITAU_LANCAMENTOS_LAYOUT:
        return normalized_line.startswith("SALDO DA CONTA CORRENTE")
    if layout_profile.profile_name == _SICOOB_SISBR_MONOSPACE_DC_LAYOUT:
        return normalized_line.startswith(("(+) SALDO EM CONTA", "(=) SALDO DISPONIVEL"))
    return False


def _classify_inherited_tabular_statement_line(
    *,
    line: _PdfLine,
    inherited_date: str,
    tabular_profile: DeclarativeLayoutProfile,
    column_positions: _TabularColumnPositions | None,
) -> tuple[_ParsedTransaction | None, bool]:
    if is_amount_only_row(line.text):
        return None, False

    amount_tokens = find_profile_tabular_amount_tokens(line.text, tabular_profile)
    if not amount_tokens:
        return None, False
    selected_amount = select_tabular_amount_token(amount_tokens, layout_profile=tabular_profile)
    if selected_amount is None:
        return None, True

    raw_description = " ".join(line.text[: selected_amount.description_end].split())
    normalized_description = _normalize_text(raw_description)
    if (
        not raw_description
        or _is_bradesco_account_summary_value_row(
            raw_description=raw_description,
            selected_amount=selected_amount,
            tabular_profile=tabular_profile,
        )
        or is_profile_opening_balance_description(raw_description, tabular_profile)
        or should_ignore_profile_transaction_description(raw_description, tabular_profile)
        or should_skip_transaction_description(raw_description)
        or normalized_description.endswith(" SALDO")
    ):
        return None, True

    selected_role = _resolve_tabular_column_role(
        line_text=line.text,
        rest_start=0,
        amount_start=selected_amount.token.start,
        amount_token_value=selected_amount.token.value,
        fallback_role=selected_amount.token.role_hint or selected_amount.role,
        column_positions=column_positions,
        has_balance_token=selected_amount.balance_token is not None,
    )
    selected_role = _resolve_layout_tabular_role_override(
        raw_description=raw_description,
        tabular_profile=tabular_profile,
        default_role=selected_role,
        amount_token_value=selected_amount.token.value,
    )
    amount_details = _build_tabular_amount_details(
        amount_token_value=selected_amount.token.value,
        selected_role=selected_role,
        amount_role_hint=selected_amount.token.role_hint,
        raw_description=raw_description,
        balance_token_value=selected_amount.balance_token.value if selected_amount.balance_token else None,
        balance_role_hint=selected_amount.balance_token.role_hint if selected_amount.balance_token else None,
    )
    return (
        _build_parsed_transaction(
            date=inherited_date,
            description=raw_description,
            amount=amount_details["signed_amount"],
            source_page=line.page_number,
            source_line=line.line_number,
            running_balance=amount_details["running_balance"],
            external_reference_id=extract_document_reference(raw_description, layout_profile=tabular_profile),
            has_explicit_amount_sign=has_amount_token_explicit_sign(selected_amount.token),
            raw_amount_token=selected_amount.token.value,
        ),
        True,
    )


def _is_bradesco_account_summary_value_row(
    *,
    raw_description: str,
    selected_amount: SelectedTabularAmount,
    tabular_profile: DeclarativeLayoutProfile,
) -> bool:
    if tabular_profile.profile_name != _BRADESCO_NET_EMPRESA_MONTHLY_LAYOUT:
        return False
    if selected_amount.balance_token is None:
        return False
    if re.fullmatch(
        r"\d{1,6}(?:-[0-9X])?\s*\|\s*[0-9.]{1,16}(?:-[0-9X])?",
        raw_description,
        flags=re.IGNORECASE,
    ) is None:
        return False
    summary_total = parse_pdf_amount(selected_amount.token.value)
    balance_total = parse_pdf_amount(selected_amount.balance_token.value)
    return abs(summary_total - balance_total) <= 0.01


def _resolve_opening_balance_anchor_index(lines: list[_PdfLine]) -> int | None:
    for index, line in enumerate(lines):
        normalized = _normalize_text(line.text)
        if (
            normalized.startswith("SALDO ANTERIOR")
            or normalized.startswith("SALDO INICIAL")
            or " SALDO ANTERIOR" in normalized
            or " SALDO INICIAL" in normalized
        ):
            return index
    return None


def _resolve_tabular_opening_running_balance(
    *,
    lines: list[_PdfLine],
    anchor_index: int | None,
    tabular_profile: DeclarativeLayoutProfile | None,
) -> float | None:
    if anchor_index is None:
        return None

    anchor = lines[anchor_index]
    amount_tokens = find_profile_tabular_amount_tokens(anchor.text, tabular_profile)
    if amount_tokens:
        return parse_amount_token(amount_tokens[-1])

    following_index = anchor_index + 1
    if following_index >= len(lines):
        return None
    following = lines[following_index]
    if following.page_number != anchor.page_number or not is_amount_only_row(following.text):
        return None
    return parse_pdf_amount(following.text)


def _resolve_tabular_balance_checkpoints(
    *,
    lines: list[_PdfLine],
    parsed_rows: list[_ParsedTransaction],
    tabular_profile: DeclarativeLayoutProfile | None,
) -> dict[int, float]:
    from app.application.normalization.statement_balance_columns import opening_balance_from_columns

    dates = [row.transaction.date for row in parsed_rows]
    if len(set(dates)) > 1 and dates == sorted(dates):
        opening = opening_balance_from_columns("\n".join(line.text for line in lines))
        if opening is not None:
            return {0: opening}
    if (
        tabular_profile is None
        or tabular_profile.profile_name != _BRADESCO_NET_EMPRESA_MONTHLY_LAYOUT
        or should_import_profile_opening_balance(tabular_profile)
    ):
        return {}

    positioned_rows = [
        (index, (row.source_page, row.source_line))
        for index, row in enumerate(parsed_rows)
        if row.source_page is not None and row.source_line is not None
    ]
    checkpoints: dict[int, float] = {}
    for anchor_index, line in enumerate(lines):
        normalized = _normalize_text(line.text)
        if not (
            normalized.startswith("SALDO ANTERIOR")
            or normalized.startswith("SALDO INICIAL")
            or " SALDO ANTERIOR" in normalized
            or " SALDO INICIAL" in normalized
        ):
            continue

        anchor_position = (line.page_number, line.line_number)
        if not any(position < anchor_position for _, position in positioned_rows):
            continue
        next_row_index = next(
            (row_index for row_index, position in positioned_rows if position > anchor_position),
            None,
        )
        if next_row_index is None:
            continue
        opening_balance = _resolve_tabular_opening_running_balance(
            lines=lines,
            anchor_index=anchor_index,
            tabular_profile=tabular_profile,
        )
        if opening_balance is not None:
            checkpoints[next_row_index] = opening_balance

    return checkpoints


def _resolve_tabular_column_role(
    *,
    line_text: str,
    rest_start: int,
    amount_start: int,
    amount_token_value: str,
    fallback_role: str | None,
    column_positions: _TabularColumnPositions | None,
    has_balance_token: bool = False,
) -> str | None:
    if column_positions is None or has_explicit_amount_sign(amount_token_value) or fallback_role in {"credit", "debit"}:
        return fallback_role

    absolute_amount_start = rest_start + amount_start
    first_role, first_start, first_end, second_role, second_start, second_end = (
        (
            "credit",
            column_positions.credit_start,
            column_positions.credit_end,
            "debit",
            column_positions.debit_start,
            column_positions.debit_end,
        )
        if column_positions.credit_start <= column_positions.debit_start
        else (
            "debit",
            column_positions.debit_start,
            column_positions.debit_end,
            "credit",
            column_positions.credit_start,
            column_positions.credit_end,
        )
    )
    first_center = (first_start + first_end) / 2
    second_center = (second_start + second_end) / 2
    first_second_boundary = (first_center + second_center) / 2
    second_balance_boundary = (second_end + column_positions.balance_start) / 2
    if absolute_amount_start < first_start:
        return fallback_role
    if not has_balance_token and "  " not in line_text:
        return first_role
    if absolute_amount_start < first_second_boundary:
        return first_role
    if not has_balance_token:
        return second_role
    if absolute_amount_start < second_balance_boundary:
        return second_role
    return fallback_role


def _resolve_layout_tabular_role_override(
    *,
    raw_description: str,
    tabular_profile: DeclarativeLayoutProfile | None,
    default_role: str | None,
    amount_token_value: str,
) -> str | None:
    if tabular_profile is None:
        return default_role
    normalized_description = _normalize_text(raw_description)
    if tabular_profile.profile_name == _SANTANDER_CONSOLIDATED_INTELLIGENT_LAYOUT:
        if normalized_description.startswith("RESGATE CONTAMAX"):
            return "credit"
        if normalized_description.startswith("APLICACAO CONTAMAX"):
            return "debit"
    if tabular_profile.profile_name == _SICREDI_MATRIX_LANDSCAPE_LAYOUT:
        if normalized_description.startswith("PIX_CRED "):
            return "credit"
        if normalized_description.startswith(("PIX_DEB ", "DEB_FCO ", "CAPTACAO APLIC.")):
            return "debit"
    if (
        tabular_profile.profile_name == _CREDISIS_DESCENDING_ACCOUNT_LAYOUT
        and default_role not in {"credit", "debit"}
        and not has_explicit_amount_sign(amount_token_value)
    ):
        if "PIX RECEBIDO" in normalized_description:
            return "credit"
        if "PIX ENVIADO" in normalized_description:
            return "debit"
    if (
        tabular_profile.profile_name == _SANTANDER_EMPRESARIAL_ACCOUNT_LAYOUT
        and default_role not in {"credit", "debit"}
        and not has_explicit_amount_sign(amount_token_value)
        and normalized_description.startswith("PAGAMENTO CARTAO DE DEBITO")
    ):
        return "credit"
    return default_role


def _maybe_attach_tabular_running_balance_line(
    *,
    transactions: list[_ParsedTransaction],
    lines: list[_PdfLine],
    index: int,
    layout_profile: DeclarativeLayoutProfile | None,
) -> bool:
    line = lines[index]
    if not transactions:
        return False
    if not is_amount_only_row(line.text):
        return False
    # A detached control owns its value cell even if the previous movement
    # has an empty balance column. It cannot corroborate that movement's sign.
    if index and (owner := grid_control(lines, index - 1)) and owner.line == line.line_number:
        return True
    if _is_itau_available_balance_amount(lines=lines, index=index, layout_profile=layout_profile):
        return True

    last_transaction = transactions[-1]
    if last_transaction.running_balance is not None:
        return False
    if last_transaction.source_page != line.page_number:
        return False
    if last_transaction.source_line is not None and line.line_number <= last_transaction.source_line:
        return False
    if last_transaction.source_line is not None and (line.line_number - last_transaction.source_line) > 12:
        return False

    previous_running_balance = _resolve_latest_running_balance(transactions[:-1])
    transactions[-1] = _attach_running_balance_and_reconcile_sign(
        transaction=last_transaction,
        running_balance=parse_pdf_amount(line.text),
        previous_running_balance=previous_running_balance,
    )
    return True


def _is_itau_available_balance_amount(
    *,
    lines: list[_PdfLine],
    index: int,
    layout_profile: DeclarativeLayoutProfile | None,
) -> bool:
    if layout_profile is None or layout_profile.profile_name != _ITAU_LANCAMENTOS_LAYOUT:
        return False
    current_page = lines[index].page_number
    for previous in lines[max(0, index - 2) : index]:
        if previous.page_number != current_page:
            continue
        if re.fullmatch(r"SALDO TOTAL DISPON.VEL DIA", _normalize_text(previous.text)) is not None:
            return True
    return False


def _maybe_attach_tabular_dated_balance_block(
    *,
    transactions: list[_ParsedTransaction],
    lines: list[_PdfLine],
    start_index: int,
    inferred_year: int | None,
    layout_profile: DeclarativeLayoutProfile | None,
) -> int:
    if (
        layout_profile is None
        or layout_profile.profile_name != _ITAU_COMPLETE_TABLE_LAYOUT
        or start_index + 2 >= len(lines)
    ):
        return 0

    date_line, description_line, balance_line = lines[start_index : start_index + 3]
    date_formats = profile_date_formats(layout_profile)
    if not is_date_only_row(date_line.text, date_formats=date_formats):
        return 0
    if _normalize_text(description_line.text) != "SALDO TOTAL DISPONIVEL DIA":
        return 0
    if not is_amount_only_row(balance_line.text):
        return 0
    if len({date_line.page_number, description_line.page_number, balance_line.page_number}) != 1:
        return 0

    balance_date = parse_row_date(
        date_line.text,
        fallback_year=inferred_year,
        date_formats=date_formats,
    )
    # A daily balance may start the next page. Consume unmatched checkpoints too,
    # so their amount cannot become a transaction with the following description.
    if not transactions or transactions[-1].transaction.date != balance_date:
        return 3
    last_transaction = transactions[-1]

    previous_running_balance = _resolve_latest_running_balance(transactions[:-1])
    transactions[-1] = _attach_running_balance_and_reconcile_sign(
        transaction=last_transaction,
        running_balance=parse_pdf_amount(balance_line.text),
        previous_running_balance=previous_running_balance,
    )
    return 3


def _recover_tabular_multiline_row(
    *,
    lines: list[_PdfLine],
    start_index: int,
    inferred_year: int | None,
    tabular_profile: DeclarativeLayoutProfile | None = None,
) -> tuple[_ParsedTransaction | None, bool, int]:
    date_line = lines[start_index]
    date_formats = profile_date_formats(tabular_profile)
    if not is_date_only_row(date_line.text, date_formats=date_formats):
        return None, False, 1

    description_parts: list[str] = []
    amount_line: _PdfLine | None = None
    running_balance: float | None = None
    last_index = start_index

    for index in range(start_index + 1, min(len(lines), start_index + 6)):
        current = lines[index]
        if current.page_number != date_line.page_number:
            break
        if _is_terminal_statement_section_boundary(current.text, layout_profile=tabular_profile):
            break
        normalized_line = _normalize_text(current.text)
        if is_date_only_row(current.text, date_formats=date_formats):
            break

        if is_amount_only_row(current.text):
            if amount_line is None:
                amount_line = current
                last_index = index
                continue
            # Some OCR outputs split amount and running balance into separate lines.
            running_balance = parse_pdf_amount(current.text)
            last_index = index
            break

        if should_ignore_line(normalized_line) or should_skip_transaction_description(current.text):
            # OCR can interleave repeated page header/footer fragments between date/description/amount tokens.
            last_index = index
            continue

        description_parts.append(current.text.strip())
        last_index = index

    if amount_line is None:
        return None, False, 1
    raw_description = " ".join(part for part in description_parts if part).strip()
    if not raw_description or should_skip_transaction_description(raw_description):
        return None, True, max(1, last_index - start_index + 1)

    signed_amount = compute_hint_signed_amount(
        raw_amount=parse_pdf_amount(amount_line.text),
        description=raw_description,
        has_explicit_sign=has_explicit_amount_sign(amount_line.text),
    )
    parsed_row = _build_parsed_transaction(
        date=parse_row_date(date_line.text, fallback_year=inferred_year, date_formats=date_formats),
        description=raw_description,
        amount=signed_amount,
        source_page=date_line.page_number,
        source_line=date_line.line_number,
        running_balance=running_balance,
        has_explicit_amount_sign=has_explicit_amount_sign(amount_line.text),
    )
    return parsed_row, True, max(1, last_index - start_index + 1)

def _parse_columnar_statement_blocks(lines: list[_PdfLine]) -> tuple[list[_ParsedTransaction], int]:
    transactions: list[_ParsedTransaction] = []
    candidates = 0
    default_year = _infer_default_statement_year_from_lines(lines)
    line_texts = _extract_line_texts(lines)
    index = 0

    while index < len(lines):
        parsed_row = _parse_columnar_block_at_index(
            lines=lines, index=index, inferred_year=lines[index].statement_year or default_year
        )
        if parsed_row is not None:
            candidates += 1
            transactions.append(parsed_row)
        index = _resolve_next_columnar_index(line_texts=line_texts, current_index=index, parsed_row=parsed_row)

    return transactions, candidates


def _parse_columnar_block_at_index(
    *, lines: list[_PdfLine], index: int, inferred_year: int | None
) -> _ParsedTransaction | None:
    raw_date = lines[index].text.strip()
    if not is_date_only_row(raw_date):
        return None

    if index + 3 >= len(lines):
        return None

    description = lines[index + 1].text.strip()
    type_raw = lines[index + 2].text.strip()
    amount_raw = lines[index + 3].text.strip()
    if not is_valid_columnar_transaction_row(description=description, type_raw=type_raw, amount_raw=amount_raw):
        return None

    amount = apply_type_sign_hint(parse_pdf_amount(amount_raw), type_raw)
    signed_amount = compute_hint_signed_amount(raw_amount=amount, description=description, has_explicit_sign=True)
    return _build_parsed_transaction(
        date=parse_row_date(raw_date, fallback_year=inferred_year),
        description=description,
        amount=signed_amount,
        source_page=lines[index].page_number,
        source_line=lines[index].line_number,
    )


def _parse_grouped_date_line_state(
    *,
    line: _PdfLine,
    grouped_date: str,
    grouped_rest: str,
) -> tuple[str, str | None, list[str], _ParsedTransaction | None]:
    next_date = grouped_date
    next_description_parts: list[str] = []
    next_section_hint = resolve_grouped_section_hint(grouped_rest, current_hint=None)
    inline_transaction = _build_inline_transaction_from_date_rest(
        date=next_date,
        rest=grouped_rest,
        section_hint=next_section_hint,
        source_page=line.page_number,
        source_line=line.line_number,
    )
    return next_date, next_section_hint, next_description_parts, inline_transaction


def _resolve_next_columnar_index(
    *, line_texts: list[str], current_index: int, parsed_row: _ParsedTransaction | None
) -> int:
    if parsed_row is None:
        return current_index + 1
    return next_columnar_block_index(line_texts, current_index=current_index)


def _parse_inline_statement_line(*, line: _PdfLine, inferred_year: int | None) -> _ParsedTransaction | None:
    match = match_inline_row(line.text)
    if not match and line.statement_year and re.search(r",\s*\d{1,2}:\d{2}", line.text):
        match = match_tabular_date_prefix(line.text)
    if not match:
        return None

    rest = match.group("rest").strip()
    amount_match = extract_single_trailing_amount_match(rest)
    if amount_match is None:
        return None

    raw_description = amount_match.description
    if not raw_description or should_skip_transaction_description(raw_description):
        return None

    amount = parse_pdf_amount(amount_match.amount_token.value)
    signed_amount = compute_hint_signed_amount(raw_amount=amount, description=raw_description,
                                               has_explicit_sign=has_explicit_amount_sign(amount_match.amount_token.value))
    return _build_parsed_transaction(
        date=parse_row_date(match.group("date"), fallback_year=inferred_year),
        description=raw_description,
        amount=signed_amount,
        source_page=line.page_number,
        source_line=line.line_number,
    )


def _parse_tabular_statement_line(
    *,
    line: _PdfLine,
    inferred_year: int | None,
    tabular_profile: DeclarativeLayoutProfile | None,
) -> _ParsedTransaction | None:
    parsed_row, _ = _classify_tabular_statement_line(
        line=line,
        inferred_year=inferred_year,
        tabular_profile=tabular_profile,
    )
    return parsed_row


def _classify_tabular_statement_line(
    *,
    line: _PdfLine,
    inferred_year: int | None,
    tabular_profile: DeclarativeLayoutProfile | None,
    column_positions: _TabularColumnPositions | None = None,
    columns: StatementColumns | None = None,
) -> tuple[_ParsedTransaction | None, bool]:
    date_formats = profile_date_formats(tabular_profile)
    match = match_tabular_date_prefix(line.text, date_formats=date_formats)
    if not match:
        return None, False

    rest = match.group("rest").strip()
    if not rest:
        return None, False

    amount_tokens = columns.monetary_tokens(line, rest) if columns else find_profile_tabular_amount_tokens(rest, tabular_profile)
    if not amount_tokens:
        return None, False

    selected_amount = (columns.select(line, rest, amount_tokens) if columns
                       else select_tabular_amount_token(amount_tokens, layout_profile=tabular_profile))
    if selected_amount is None:
        return None, True

    raw_description = " ".join(rest[: selected_amount.description_end].split())
    if columns and columns.opening:
        value = abs(parse_pdf_amount(selected_amount.token.value))
        if selected_amount.role == "debit":
            value = -value
        return _build_parsed_transaction(
            date=parse_row_date(match["date"], fallback_year=inferred_year, date_formats=date_formats),
            description=columns.opening, amount=value, running_balance=value,
            source_page=line.page_number, source_line=line.line_number,
            has_explicit_amount_sign=has_explicit_amount_sign(selected_amount.token.value),
        ), True
    normalized_description = _normalize_text(raw_description)
    is_legacy_opening_balance = normalized_description.startswith("SALDO ANTERIOR") or normalized_description.startswith(
        "SALDO INICIAL"
    )
    if columns and (columns.typed or "credit" in columns.roles):
        is_legacy_opening_balance = False
    if columns and is_legacy_opening_balance:
        return _build_tabular_opening_balance_row(
            raw_date=match.group("date"), inferred_year=inferred_year, date_formats=date_formats,
            raw_description=raw_description, selected_amount=selected_amount,
            source_page=line.page_number, source_line=line.line_number), True
    if tabular_profile is not None and not (columns and columns.typed) and (
        is_legacy_opening_balance
        or is_profile_opening_balance_description(raw_description, tabular_profile)
    ):
        if _should_skip_tabular_opening_balance_import(tabular_profile=tabular_profile):
            return None, True
        opening_balance_row = _build_tabular_opening_balance_row(
            raw_date=match.group("date"),
            inferred_year=inferred_year,
            date_formats=date_formats,
            raw_description=raw_description,
            selected_amount=selected_amount,
            source_page=line.page_number,
            source_line=line.line_number,
        )
        if opening_balance_row is not None:
            return opening_balance_row, True
    directional = columns and selected_amount.role in {"credit", "debit"}
    if not raw_description or (not directional and (
        should_ignore_profile_transaction_description(raw_description, tabular_profile)
        or should_skip_transaction_description(raw_description)
    )):
        return None, True
    if not directional and normalized_description.endswith(" SALDO"):
        return None, True

    external_reference_id = extract_document_reference(raw_description, layout_profile=tabular_profile)
    if columns and columns.document:
        external_reference_id = columns.reference(line, rest[:selected_amount.description_end])
    selected_role = _resolve_tabular_column_role(
        line_text=line.text,
        rest_start=match.start("rest"),
        amount_start=selected_amount.token.start,
        amount_token_value=selected_amount.token.value,
        fallback_role=selected_amount.token.role_hint or selected_amount.role,
        column_positions=column_positions,
        has_balance_token=selected_amount.balance_token is not None,
    )
    selected_role = _resolve_layout_tabular_role_override(
        raw_description=raw_description,
        tabular_profile=tabular_profile,
        default_role=selected_role,
        amount_token_value=selected_amount.token.value,
    )
    amount_details = _build_tabular_amount_details(
        amount_token_value=selected_amount.token.value,
        selected_role=selected_role,
        amount_role_hint=selected_amount.token.role_hint,
        raw_description=raw_description,
        balance_token_value=selected_amount.balance_token.value if selected_amount.balance_token else None,
        balance_role_hint=selected_amount.balance_token.role_hint if selected_amount.balance_token else None,
    )
    compact_amount = _extract_compact_cd_amount(raw_description)
    if (
        columns is None and compact_amount is not None
        and amount_details["running_balance"] is None
        and abs(amount_details["signed_amount"]) > 100
        and abs(compact_amount) <= 50
    ):
        amount_details["signed_amount"] = compact_amount
    return (
        _build_parsed_transaction(
            date=parse_row_date(match.group("date"), fallback_year=inferred_year, date_formats=date_formats),
            description=raw_description,
            amount=amount_details["signed_amount"],
            source_page=line.page_number,
            source_line=line.line_number,
            running_balance=amount_details["running_balance"],
            external_reference_id=external_reference_id,
            has_explicit_amount_sign=bool(directional) or has_amount_token_explicit_sign(selected_amount.token),
            raw_amount_token=selected_amount.token.value,
        ),
        True,
    )


def _should_skip_tabular_opening_balance_import(*, tabular_profile: DeclarativeLayoutProfile) -> bool:
    if tabular_profile.schema_version >= 2:
        return not should_import_profile_opening_balance(tabular_profile)
    return tabular_profile.profile_name in {
        "sicoob_extrato_apropriacao_diaria_v1",
        "sicoob_extrato_poupanca_cooperada_v1",
    }


def _accumulate_tabular_row(
    *,
    transactions: list[_ParsedTransaction],
    parsed_row: _ParsedTransaction | None,
    is_candidate: bool,
    candidates: int,
    initial_running_balance: float | None = None,
    layout_profile: DeclarativeLayoutProfile | None = None,
) -> int:
    next_candidates = candidates + 1 if is_candidate else candidates
    if parsed_row is not None:
        transactions.append(
            _reconcile_tabular_amount_from_running_balance(
                parsed_row=parsed_row,
                transactions=transactions,
                initial_running_balance=initial_running_balance if not transactions else None,
                layout_profile=layout_profile,
            )
        )
    return next_candidates


def _reconcile_tabular_amount_from_running_balance(
    *,
    parsed_row: _ParsedTransaction,
    transactions: list[_ParsedTransaction],
    initial_running_balance: float | None = None,
    layout_profile: DeclarativeLayoutProfile | None = None,
) -> _ParsedTransaction:
    if layout_profile is not None and uses_descending_running_balance(layout_profile.profile_name):
        # An ascending delta points to the preceding row's amount in descending statements
        # and can therefore invert unsigned credits when consecutive values are equal.
        return parsed_row

    previous_running_balance = _resolve_latest_running_balance(transactions)
    if previous_running_balance is None:
        previous_running_balance = initial_running_balance
    if previous_running_balance is None:
        return parsed_row

    if parsed_row.running_balance is None:
        return _maybe_reconcile_single_token_balance_noise(
            parsed_row=parsed_row,
            previous_running_balance=previous_running_balance,
        )

    delta = round(parsed_row.running_balance - previous_running_balance, 2)
    if abs(delta) < 0.005:
        return parsed_row

    current_amount = parsed_row.transaction.amount
    projected_balance = previous_running_balance + current_amount
    current_error = abs(projected_balance - parsed_row.running_balance)
    if current_error <= 0.02:
        return parsed_row

    split_amount = (
        split_spaced_grouped_amount_prefix(parsed_row.raw_amount_token, expected_amount=delta)
        if parsed_row.raw_amount_token is not None
        else None
    )
    if split_amount is not None:
        prefix, printed_amount = split_amount
        return _replace_parsed_transaction_amount(
            parsed_row=parsed_row,
            amount=printed_amount,
            warning="amount_inferred_from_balances",
            description=f"{parsed_row.transaction.description} {prefix}",
        )

    if parsed_row.has_explicit_amount_sign:
        return parsed_row
    amount_matches_balance_delta = abs(abs(current_amount) - abs(delta)) <= 0.02
    if amount_matches_balance_delta:
        # Only the sign is missing. A tolerance must never supply printed cents.
        return _replace_parsed_transaction_amount(
            parsed_row=parsed_row, amount=abs(current_amount) if delta > 0 else -abs(current_amount),
            warning="amount_sign_from_printed_balances")

    amount_looks_like_balance = abs(abs(current_amount) - abs(parsed_row.running_balance)) <= 0.05
    if not amount_looks_like_balance:
        return parsed_row

    return _replace_parsed_transaction_amount(parsed_row=parsed_row, amount=delta, warning="amount_inferred_from_balances")


def _replace_parsed_transaction_amount(
    *,
    parsed_row: _ParsedTransaction,
    amount: float,
    warning: str,
    description: str | None = None,
) -> _ParsedTransaction:
    normalized_transaction = replace(
        parsed_row.transaction,
        description=description or parsed_row.transaction.description,
        amount=amount,
        type="inflow" if amount >= 0 else "outflow",
    )
    return replace(parsed_row, transaction=normalized_transaction,
                   warnings=list(dict.fromkeys([*parsed_row.warnings, warning])))


def _maybe_reconcile_single_token_balance_noise(
    *,
    parsed_row: _ParsedTransaction,
    previous_running_balance: float,
) -> _ParsedTransaction:
    if parsed_row.has_explicit_amount_sign:
        return parsed_row
    current_amount = parsed_row.transaction.amount
    # Heuristic for OCR lines where debit disappeared and only running balance token survived.
    if abs(current_amount) < 1000:
        return parsed_row
    inferred_running_balance = abs(current_amount)
    delta = round(inferred_running_balance - previous_running_balance, 2)
    if abs(delta) < 0.01 or abs(delta) > 200:
        return parsed_row
    if abs(inferred_running_balance - previous_running_balance) > 200:
        return parsed_row

    return _replace_parsed_transaction_amount(
        parsed_row=replace(parsed_row, running_balance=inferred_running_balance),
        amount=delta, warning="amount_inferred_from_balances",
    )


def _resolve_latest_running_balance(transactions: list[_ParsedTransaction]) -> float | None:
    for item in reversed(transactions):
        if item.running_balance is not None:
            return item.running_balance
    return None


def _build_tabular_amount_details(
    *,
    amount_token_value: str,
    selected_role: str,
    amount_role_hint: str | None = None,
    raw_description: str,
    balance_token_value: str | None,
    balance_role_hint: str | None = None,
) -> dict[str, float | None]:
    raw_amount = parse_pdf_amount(amount_token_value)
    if amount_role_hint == "credit":
        raw_amount = abs(raw_amount)
    elif amount_role_hint == "debit":
        raw_amount = -abs(raw_amount)
    signed_amount = compute_tabular_signed_amount(
        raw_amount=raw_amount,
        role=amount_role_hint or selected_role,
        description=raw_description,
        has_explicit_sign=has_explicit_amount_sign(amount_token_value),
    )
    running_balance = parse_pdf_amount(balance_token_value) if balance_token_value is not None else None
    if running_balance is not None and balance_role_hint == "credit":
        running_balance = abs(running_balance)
    elif running_balance is not None and balance_role_hint == "debit":
        running_balance = -abs(running_balance)
    return {"signed_amount": signed_amount, "running_balance": running_balance}


def _build_tabular_opening_balance_row(
    *,
    raw_date: str,
    inferred_year: int | None,
    date_formats: tuple[str, ...] = (),
    raw_description: str,
    selected_amount: SelectedTabularAmount,
    source_page: int,
    source_line: int,
) -> _ParsedTransaction | None:
    opening_balance = (
        parse_pdf_amount(selected_amount.balance_token.value)
        if selected_amount.balance_token is not None
        else parse_pdf_amount(selected_amount.token.value)
    )
    amount_value = parse_pdf_amount(selected_amount.token.value)
    if (
        selected_amount.balance_token is not None
        and abs(amount_value) > 0.000001
        and abs(abs(amount_value) - abs(opening_balance)) > 0.01
    ):
        return None

    return _build_parsed_transaction(
        date=parse_row_date(raw_date, fallback_year=inferred_year, date_formats=date_formats),
        description="SALDO ANTERIOR" if "ANTERIOR" in _normalize_text(raw_description) else "SALDO INICIAL",
        amount=opening_balance,
        source_page=source_page,
        source_line=source_line,
        running_balance=opening_balance,
        has_explicit_amount_sign=has_explicit_amount_sign(selected_amount.token.value),
    )


def _extract_compact_cd_amount(description: str) -> float | None:
    match = re.search(r"([+\-\u2212]?)\s*(\d{3,5})\s*([CD])\b", description.upper())
    if not match:
        return None
    sign_prefix = match.group(1)
    digits = int(match.group(2))
    suffix = match.group(3)
    value = digits / 100.0
    if sign_prefix in {"-", "\u2212"} or suffix == "D":
        return -abs(value)
    if sign_prefix == "+" or suffix == "C":
        return abs(value)
    return None


def _update_grouped_section_state(
    *,
    normalized_line: str,
    current_section_hint: str | None,
    description_parts: list[str],
) -> tuple[str | None, list[str], bool]:
    next_hint = resolve_grouped_section_hint(normalized_line, current_hint=current_section_hint)
    if next_hint != current_section_hint:
        return next_hint, [], True
    return next_hint, description_parts, False


def _handle_grouped_ignored_line(*, normalized_line: str, description_parts: list[str]) -> tuple[list[str], bool]:
    if normalized_line in {"+", "-", "−", "--"}:
        return description_parts, True
    if should_ignore_grouped_line(normalized_line):
        return [], True
    return description_parts, False


def _with_adjacent_grouped_amount_sign(line: _PdfLine, *, previous: _PdfLine) -> _PdfLine:
    """Recover a split sign before a currency value, avoiding bare document placeholders."""
    sign = previous.text.strip()
    if (
        sign not in {"+", "-", "−"}
        or previous.page_number != line.page_number
        or previous.line_number + 1 != line.line_number
        or not is_amount_only_row(line.text)
        or not re.match(r"^(?:R|US)\$\s*", line.text.strip())
        or has_explicit_amount_sign(line.text)
        or re.search(r"[+\-\u2212]", line.text)
    ):
        return line
    return replace(line, text=f"{sign} {line.text}")


def _handle_grouped_amount_only_line(
    *,
    current_date: str,
    description_parts: list[str],
    line: _PdfLine,
    section_hint: str | None,
) -> tuple[_ParsedTransaction | None, list[str], bool]:
    if not is_amount_only_row(line.text):
        return None, description_parts, False

    parsed_row = _build_grouped_amount_only_transaction(
        date=current_date,
        description_parts=description_parts,
        line=line,
        section_hint=section_hint,
    )
    if parsed_row is None:
        return None, [], True
    return parsed_row, [], True


def _append_grouped_description_part(*, description_parts: list[str], raw_text: str) -> list[str]:
    cleaned_text = raw_text.strip()
    if not cleaned_text:
        return description_parts
    return [*description_parts, cleaned_text]


def _build_grouped_opening_balance_transaction(
    *,
    current_date: str,
    description_parts: list[str],
    line: _PdfLine,
    transactions: list[_ParsedTransaction],
    opening_balance_inserted: bool,
) -> _ParsedTransaction | None:
    if opening_balance_inserted or transactions:
        return None
    if not _is_balance_snapshot_description(description_parts):
        return None

    return _build_parsed_transaction(
        date=current_date,
        description="SALDO ANTERIOR",
        amount=parse_pdf_amount(line.text),
        source_page=line.page_number,
        source_line=line.line_number,
        has_explicit_amount_sign=has_explicit_amount_sign(line.text),
    )


def _prepare_grouped_amount_only_description_parts(
    *,
    transactions: list[_ParsedTransaction],
    last_transaction_index: int | None,
    description_parts: list[str],
    current_date: str,
    layout_profile: DeclarativeLayoutProfile | None,
) -> list[str]:
    if not _should_split_vangogh_grouped_amount_only_description_parts(
        transactions=transactions,
        last_transaction_index=last_transaction_index,
        description_parts=description_parts,
        current_date=current_date,
        layout_profile=layout_profile,
    ):
        return description_parts

    _flush_grouped_description_continuation(
        transactions=transactions,
        last_transaction_index=last_transaction_index,
        description_parts=description_parts[:-1],
        current_date=current_date,
    )
    return [description_parts[-1]]


def _parse_grouped_inherited_date_line(
    *,
    current_date: str,
    line: _PdfLine,
    section_hint: str | None,
    layout_profile: DeclarativeLayoutProfile | None,
    description_parts: list[str],
) -> _ParsedTransaction | None:
    if is_amount_only_row(line.text):
        return None

    raw_text = line.text.strip()
    amount_tokens = find_profile_tabular_amount_tokens(raw_text, layout_profile)
    if not amount_tokens:
        return None

    selected_amount = select_tabular_amount_token(amount_tokens, layout_profile=layout_profile)
    if selected_amount is None:
        return None

    inline_description = " ".join(raw_text[: selected_amount.description_end].split())
    raw_description = " ".join(
        part for part in [*description_parts, inline_description] if part
    ).strip()
    if not raw_description or should_skip_transaction_description(raw_description):
        return None

    normalized_description = _normalize_text(raw_description)
    if normalized_description.startswith("SALDO ANTERIOR") or normalized_description.startswith("SALDO INICIAL"):
        return None
    if normalized_description == "SALDO" or normalized_description.startswith("SALDO "):
        return None

    amount_details = _build_tabular_amount_details(
        amount_token_value=selected_amount.token.value,
        selected_role=selected_amount.token.role_hint or selected_amount.role or "amount",
        amount_role_hint=selected_amount.token.role_hint,
        raw_description=raw_description,
        balance_token_value=selected_amount.balance_token.value if selected_amount.balance_token else None,
        balance_role_hint=selected_amount.balance_token.role_hint if selected_amount.balance_token else None,
    )
    return _build_parsed_transaction(
        date=current_date,
        description=raw_description,
        amount=amount_details["signed_amount"],
        source_page=line.page_number,
        source_line=line.line_number,
        running_balance=amount_details["running_balance"],
        has_explicit_amount_sign=has_amount_token_explicit_sign(selected_amount.token),
    )


def _should_split_vangogh_grouped_amount_only_description_parts(
    *,
    transactions: list[_ParsedTransaction],
    last_transaction_index: int | None,
    description_parts: list[str],
    current_date: str,
    layout_profile: DeclarativeLayoutProfile | None,
) -> bool:
    if layout_profile is None or layout_profile.profile_name != "santander_vangogh_resumo_consolidado_conta_corrente_v1":
        return False
    if len(description_parts) < 2 or last_transaction_index is None:
        return False
    if last_transaction_index < 0 or last_transaction_index >= len(transactions):
        return False

    last_transaction = transactions[last_transaction_index]
    return last_transaction.transaction.date == current_date


def _flush_grouped_description_continuation(
    *,
    transactions: list[_ParsedTransaction],
    last_transaction_index: int | None,
    description_parts: list[str],
    current_date: str | None,
) -> list[str]:
    if not description_parts or last_transaction_index is None or current_date is None:
        return description_parts
    if last_transaction_index < 0 or last_transaction_index >= len(transactions):
        return description_parts
    if _is_balance_snapshot_description(description_parts):
        return []

    continuation = " ".join(part for part in description_parts if part).strip()
    if not continuation or should_skip_transaction_description(continuation):
        return []

    last_transaction = transactions[last_transaction_index]
    if last_transaction.transaction.date != current_date:
        return description_parts

    updated_transaction = NormalizedTransaction(
        date=last_transaction.transaction.date,
        description=f"{last_transaction.transaction.description} {continuation}".strip(),
        amount=last_transaction.transaction.amount,
        type=last_transaction.transaction.type,
    )
    transactions[last_transaction_index] = replace(last_transaction, transaction=updated_transaction)
    return []


def _build_grouped_amount_only_transaction(
    *,
    date: str,
    description_parts: list[str],
    line: _PdfLine,
    section_hint: str | None,
) -> _ParsedTransaction | None:
    if not description_parts:
        return None

    description, resolved_section_hint = _resolve_grouped_description_and_hint(
        description_parts=description_parts,
        section_hint=section_hint,
    )
    if should_skip_transaction_description(description):
        return None
    signed_amount = parse_grouped_amount_line(
        raw_amount_text=line.text,
        description=description,
        section_hint=resolved_section_hint,
    )
    return _build_parsed_transaction(
        date=date,
        description=description,
        amount=signed_amount,
        source_page=line.page_number,
        source_line=line.line_number,
        has_explicit_amount_sign=has_explicit_amount_sign(line.text),
    )


def _resolve_grouped_description_and_hint(
    *, description_parts: list[str], section_hint: str | None
) -> tuple[str, str | None]:
    description = " ".join(description_parts).strip()
    if not description_parts:
        return description, section_hint

    last_part_normalized = _normalize_text(description_parts[-1].strip())
    if last_part_normalized in {"DEBITO", "DÉBITO", "CREDITO", "CRÉDITO"} and len(description_parts) >= 2:
        resolved_hint = "outflow" if "DEBIT" in last_part_normalized else "inflow"
        return " ".join(description_parts[:-1]).strip(), resolved_hint
    return description, section_hint


def _build_inline_transaction_from_date_rest(
    *,
    date: str,
    rest: str,
    section_hint: str | None,
    source_page: int | None = None,
    source_line: int | None = None,
) -> _ParsedTransaction | None:
    amount_match = extract_single_trailing_amount_match(rest)
    if amount_match is None:
        return None

    raw_description = amount_match.description
    if not raw_description or should_skip_transaction_description(raw_description):
        return None
    amount = parse_pdf_amount(amount_match.amount_token.value)
    signed_amount = compute_hint_signed_amount(raw_amount=amount, description=raw_description, section_hint=section_hint,
                                               has_explicit_sign=has_explicit_amount_sign(amount_match.amount_token.value))
    return _build_parsed_transaction(
        date=date,
        description=raw_description,
        amount=signed_amount,
        source_page=source_page,
        source_line=source_line,
        has_explicit_amount_sign=has_explicit_amount_sign(amount_match.amount_token.value),
    )


def _build_parsed_transaction(
    *,
    date: str,
    description: str,
    amount: float,
    source_page: int | None = None,
    source_line: int | None = None,
    running_balance: float | None = None,
    external_reference_id: str | None = None,
    has_explicit_amount_sign: bool = False,
    raw_amount_token: str | None = None,
) -> _ParsedTransaction:
    return _ParsedTransaction(
        transaction=NormalizedTransaction(
            date=date,
            description=description,
            amount=amount,
            type="inflow" if amount >= 0 else "outflow",
        ),
        source_page=source_page,
        source_line=source_line,
        running_balance=running_balance,
        external_reference_id=external_reference_id,
        has_explicit_amount_sign=has_explicit_amount_sign,
        raw_amount_token=raw_amount_token,
    )


def _can_attach_grouped_running_balance(*, description_parts: list[str], last_transaction_index: int | None) -> bool:
    return bool(not description_parts and last_transaction_index is not None)


def _is_balance_snapshot_description(description_parts: list[str]) -> bool:
    description = " ".join(description_parts).strip()
    if not description:
        return False
    normalized = _normalize_text(description)
    return normalized == "SALDO" or normalized.startswith("SALDO ")


def _resolve_previous_running_balance(transactions: list[_ParsedTransaction], current_index: int) -> float | None:
    for index in range(current_index - 1, -1, -1):
        balance = transactions[index].running_balance
        if balance is not None:
            return balance

    current = transactions[current_index]
    normalized_description = _normalize_text(current.transaction.description)
    if normalized_description.startswith("SALDO ANTERIOR") or normalized_description.startswith("SALDO INICIAL"):
        return current.transaction.amount
    if current_index > 0:
        previous_description = _normalize_text(transactions[current_index - 1].transaction.description)
        if previous_description.startswith("SALDO ANTERIOR") or previous_description.startswith("SALDO INICIAL"):
            return transactions[current_index - 1].transaction.amount
    return None


def _has_adjacent_previous_running_balance_context(
    transactions: list[_ParsedTransaction], current_index: int
) -> bool:
    if current_index <= 0:
        return False
    previous_item = transactions[current_index - 1]
    if previous_item.running_balance is not None:
        return True
    previous_description = _normalize_text(previous_item.transaction.description)
    return previous_description.startswith("SALDO ANTERIOR") or previous_description.startswith("SALDO INICIAL")


def _resolve_adjacent_grouped_running_balance(
    *,
    transactions: list[_ParsedTransaction],
    last_transaction_index: int | None,
) -> float | None:
    if last_transaction_index is None or last_transaction_index < 0 or last_transaction_index >= len(transactions):
        return None
    previous_item = transactions[last_transaction_index]
    if previous_item.running_balance is not None:
        return previous_item.running_balance
    previous_description = _normalize_text(previous_item.transaction.description)
    if previous_description.startswith("SALDO ANTERIOR") or previous_description.startswith("SALDO INICIAL"):
        return previous_item.transaction.amount
    return None


def _attach_running_balance_and_reconcile_sign(
    *,
    transaction: _ParsedTransaction,
    running_balance: float,
    previous_running_balance: float | None,
) -> _ParsedTransaction:
    signed_amount = transaction.transaction.amount
    if (not transaction.has_explicit_amount_sign) and previous_running_balance is not None:
        delta = running_balance - previous_running_balance
        amount_abs = abs(signed_amount)
        positive_error = abs(delta - amount_abs)
        negative_error = abs(delta + amount_abs)
        if positive_error <= 0.05 and positive_error + 0.005 < negative_error:
            signed_amount = amount_abs
        elif negative_error <= 0.05 and negative_error + 0.005 < positive_error:
            signed_amount = -amount_abs

    positioned = replace(transaction, running_balance=running_balance)
    if signed_amount == transaction.transaction.amount:
        return positioned
    return _replace_parsed_transaction_amount(
        parsed_row=positioned, amount=signed_amount, warning="amount_sign_from_printed_balances")


def _normalize_text(value: str) -> str:
    return normalize_upper_text(value)


def _ascii_fold_upper(value: str) -> str:
    return value.upper().translate(
        str.maketrans(
            {
                "Á": "A",
                "À": "A",
                "Ã": "A",
                "Â": "A",
                "Ä": "A",
                "É": "E",
                "È": "E",
                "Ê": "E",
                "Ë": "E",
                "Í": "I",
                "Ì": "I",
                "Î": "I",
                "Ï": "I",
                "Ó": "O",
                "Ò": "O",
                "Ô": "O",
                "Õ": "O",
                "Ö": "O",
                "Ú": "U",
                "Ù": "U",
                "Û": "U",
                "Ü": "U",
                "Ç": "C",
            }
        )
    ).replace("?", "E")


def _find_first_column_alias(line: str, aliases: tuple[str, ...]) -> int | None:
    span = _find_first_column_alias_span(line, aliases)
    if span is None:
        return None
    return span[0]


def _find_first_column_alias_span(line: str, aliases: tuple[str, ...]) -> tuple[int, int] | None:
    folded_line = _ascii_fold_upper(line)
    spans = [(folded_line.find(alias), folded_line.find(alias) + len(alias)) for alias in aliases]
    valid_spans = [span for span in spans if span[0] >= 0]
    if not valid_spans:
        return None
    return min(valid_spans, key=lambda span: span[0])


def _resolve_tabular_column_positions(line_texts: list[str]) -> _TabularColumnPositions | None:
    for line in line_texts:
        credit_span = _find_first_column_alias_span(line, ("CREDITO", "CREDITOS"))
        debit_span = _find_first_column_alias_span(line, ("DEBITO", "DEBITOS"))
        balance_start = _find_first_column_alias(line, ("SALDO (R$)", "SALDO"))
        if credit_span is None or debit_span is None or balance_start is None:
            continue
        credit_start, credit_end = credit_span
        debit_start, debit_end = debit_span
        if credit_start < balance_start and debit_start < balance_start:
            return _TabularColumnPositions(
                credit_start=credit_start,
                credit_end=credit_end,
                debit_start=debit_start,
                debit_end=debit_end,
                balance_start=balance_start,
            )
    return None


def _complete_native_histories(raw_bytes, result):
    if (raw_bytes.lstrip().startswith(b"%PDF-") and result.layout.layout_name == _ITAU_COMPLETE_TABLE_LAYOUT
            and result.parse_metrics.get("selected_parser") == "layout_specific_itau"):
        from app.application.parsers.pdf.itau_complete_rows import complete_posting_histories

        return complete_posting_histories(raw_bytes, result)
    return result


def _try_parse_native_layout_text(
    *,
    raw_bytes: bytes,
    baseline_text: str,
    reference_month_year: tuple[int, int] | None,
) -> PdfParseResult | None:
    try:
        layout_pages = _read_layout_native_pdf_page_texts(raw_bytes)
    except InvalidFileContentError:
        return None

    if not layout_pages:
        return None
    if "\n".join(layout_pages).strip() == baseline_text.strip():
        return None

    try:
        return _parse_pdf_transactions_from_page_texts(
            layout_pages,
            preserve_layout_spacing=True,
            context=LayoutSpecificParseContext(reference_month_year=reference_month_year, is_native_text=True),
        )
    except InvalidFileContentError:
        return None


def _maybe_upgrade_native_parse_with_layout_text(*, raw_bytes: bytes, baseline_result: PdfParseResult) -> PdfParseResult:
    if baseline_result.parse_metrics.get("parser_selection_reason") == "printed_statement_columns":
        return baseline_result
    if baseline_result.parse_metrics.get("selected_parser") in {
        DIGITAL_CREDIT_CARD_PARSER, ACCOUNTS_PAYABLE_PARSER, BRADESCO_CARD_WEB_PARSER, BTG_SUMMARY_PARSER,
        XP_PARSER, "daily_components",
        "layout_specific_sicredi_matrix", "layout_specific_sicredi_html",
    }:
        # All movements already reconcile with printed document totals. A generic
        # layout candidate must not replace that result based only on row count.
        return baseline_result
    reference_month_year = text_extraction.read_pdf_creation_month_year(raw_bytes)
    candidate_result = _try_parse_native_layout_text(
        raw_bytes=raw_bytes,
        baseline_text=baseline_result.extracted_text,
        reference_month_year=reference_month_year,
    )
    if candidate_result is None:
        return baseline_result

    if _is_better_parse_result(candidate=candidate_result, baseline=baseline_result):
        return candidate_result
    if _should_prefer_layout_text_result(candidate=candidate_result, baseline=baseline_result):
        return candidate_result
    return baseline_result


def _should_prefer_layout_text_result(*, candidate: PdfParseResult, baseline: PdfParseResult) -> bool:
    if len(candidate.transactions) != len(baseline.transactions):
        return False
    if candidate.parse_metrics.get("selected_parser") == "grouped":
        candidate_rows = candidate.canonical_transactions or []
        baseline_rows = baseline.canonical_transactions or []
        return (
            any(row.source_line_refs for row in candidate_rows)
            and [(row.date, row.amount, row.source_page) for row in candidate_rows]
            == [(row.date, row.amount, row.source_page) for row in baseline_rows]
        )
    if str(candidate.parse_metrics.get("selected_parser")) != "tabular":
        return False
    if str(baseline.parse_metrics.get("selected_parser")) == "tabular":
        return False

    candidate_profile = get_layout_profile(candidate.layout.layout_name)
    if candidate_profile is None:
        return False
    expected_column_order = set(candidate_profile.expected_column_order)
    has_credit_debit_columns = "credit" in expected_column_order or "debit" in expected_column_order
    if not has_credit_debit_columns and candidate.layout.layout_name != baseline.layout.layout_name:
        return False

    candidate_outflows = sum(1 for transaction in candidate.transactions if transaction.amount < 0)
    baseline_outflows = sum(1 for transaction in baseline.transactions if transaction.amount < 0)
    if candidate_outflows <= baseline_outflows:
        return False

    candidate_balances = int(candidate.parse_metrics.get("canonical_with_running_balance_count", 0))
    baseline_balances = int(baseline.parse_metrics.get("canonical_with_running_balance_count", 0))
    return candidate_balances >= baseline_balances


def _infer_default_statement_year_from_lines(lines: list[_PdfLine]) -> int | None:
    return infer_default_statement_year(_extract_line_texts(lines))


def _extract_line_texts(lines: list[_PdfLine]) -> list[str]:
    return [line.text for line in lines]


def _is_inline_pending_continuation_blocker(raw_text: str) -> bool:
    normalized = _normalize_text(raw_text)
    if should_ignore_line(normalized):
        return True
    if "DATA" in normalized and "CREDITO" in normalized and "DEBITO" in normalized and "SALDO" in normalized:
        return True
    return "EXTRATO" in normalized and "CONTA" in normalized


def _is_inline_pending_noise_line(raw_text: str) -> bool:
    value = raw_text.strip()
    if not value:
        return True
    return bool(re.fullmatch(r"[|:;,\.\-_/\\Il!]+", value))


def _is_inline_columnar_amount_header(normalized_line: str) -> bool:
    if normalized_line in {"DOC", "VALOR", "SALDO"}:
        return True
    return normalized_line.startswith("DATA:") or normalized_line.startswith("HORA:")


def _is_inline_columnar_balance_header(normalized_line: str) -> bool:
    return normalized_line == "SALDO"
