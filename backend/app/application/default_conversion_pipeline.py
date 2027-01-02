import logging
import re
import unicodedata
from decimal import Decimal

from app.application.bank_catalog import resolve_bank_code_from_name
from app.application.bank_identity import resolve_bank_name
from app.application.bank_resolver import DEFAULT_BANK_CODE
from app.application.conversion_pipeline import ConversionPipeline
from app.application.models import ClosingResolution, TransactionRow
from app.application.normalization.balance import opening_from_posting, posting_bounds, resolve_descending_running_balance
from app.application.normalization.statement_balance_columns import cites_opening, opening_balance_from_columns
from app.application.parsers.pdf.layout_specific.bradesco_card_web import BRADESCO_CARD_WEB_LAYOUT
from app.application.parsers.pdf.layout_specific.bradesco_daily_order import (
    resolve_bradesco_period_closing,
    resolve_bradesco_period_opening,
)
from app.application.parsers.pdf.layout_specific.digital_credit_card import (
    DIGITAL_CREDIT_CARD_LAYOUT,
    extract_invoice_financials,
)
from app.application.parsers.pdf.layout_specific.modern_accounts import BRADESCO_EMPRESAS_LAYOUT
from app.application.parsers.pdf.layout_specific.santander_ocr import SANTANDER_OCR_LAYOUT, extract_santander_summary_opening
from app.application.parsers.pdf.layout_specific.wise import WISE_CURRENCIES, extract_wise_metadata
from app.application.parsers.pdf.layout_specific.xp_empresas import extract_xp_account_metadata
from app.application.parsers.service import ParsingService
from app.application.pdf_parser import parse_pdf_transactions

logger = logging.getLogger(__name__)

__all__ = [
    "build_default_conversion_pipeline",
    "parse_pdf_transactions",
]


def build_default_conversion_pipeline(
    *,
    parser: ParsingService | None = None,
) -> ConversionPipeline:
    return ConversionPipeline(
        parser=parser or ParsingService(),
        resolve_opening_balance=_opening_with_origin,
        is_balance_metadata_row=_is_balance_metadata_row,
        resolve_closing_balance=lambda rows, opening_balance, layout_inference_name: _closing_with_origin(
            rows,
            opening_balance=opening_balance,
            layout_name=layout_inference_name,
        ),
        build_pdf_processing_metrics=_build_pdf_processing_metrics,
        resolve_bank_name=lambda extension, layout_inference_name, extracted_text: _resolve_bank_name(
            extension=extension,
            layout_inference_name=layout_inference_name,
            extracted_text=extracted_text,
        ),
        extract_bank_account_metadata=_extract_bank_account_metadata,
        resolve_inferred_bank_code=lambda extension, layout_inference_name, bank_name: _resolve_inferred_bank_code(
            extension=extension,
            layout_inference_name=layout_inference_name,
            bank_name=bank_name,
        ),
        resolve_ofx_account_type=lambda extension, filename, raw_bytes, extracted_text, layout_inference_name: (
            _resolve_ofx_account_type(
                extension=extension,
                filename=filename,
                raw_bytes=raw_bytes,
                extracted_text=extracted_text,
                layout_inference_name=layout_inference_name,
            )
        ),
    )


def _resolve_opening_balance(
    rows: list[TransactionRow],
    *,
    extracted_text: str | None = None,
    layout_name: str | None = None,
) -> float | None:
    return _opening_with_origin(rows, extracted_text, layout_name)[0]


def _opening_with_origin(rows, extracted_text, layout_name) -> tuple[float | None, bool]:
    observed = _read_opening_balance(rows, extracted_text, layout_name)
    if observed is not None or layout_name == BRADESCO_CARD_WEB_LAYOUT:
        return observed, False
    if layout_name == BRADESCO_EMPRESAS_LAYOUT:
        opening = resolve_bradesco_period_opening(rows)
    elif resolve_descending_running_balance(rows, layout_name=layout_name):
        return None, False
    else:
        opening = opening_from_posting(rows)
    return opening, opening is not None


def _read_opening_balance(rows, extracted_text, layout_name) -> float | None:
    if layout_name in WISE_CURRENCIES and not rows:
        return float(extract_wise_metadata(extracted_text or "").closing_balance)
    if layout_name == BRADESCO_CARD_WEB_LAYOUT:
        return None
    if layout_name == DIGITAL_CREDIT_CARD_LAYOUT:
        return float(extract_invoice_financials(extracted_text or "").opening_balance)
    if layout_name == SANTANDER_OCR_LAYOUT:
        printed = extract_santander_summary_opening(extracted_text or "")
        if printed is not None:
            return printed
    if layout_name == "nubank_statement_ptbr":
        printed = _nubank_summary_balance(extracted_text, "SALDO INICIAL")
        if printed is not None:
            return printed
    column_opening = opening_balance_from_columns(extracted_text)
    if column_opening is not None:
        return column_opening
    labeled_balance = _extract_labeled_balance(
        extracted_text,
        labels=_opening_balance_labels(layout_name),
    )
    if labeled_balance is not None:
        return labeled_balance

    for row in rows:
        normalized_description = _normalize_text_for_profile(row.description)
        if row.transaction_id is None and _is_opening_balance_description(normalized_description):
            return round(float(row.amount), 2)

    amount_pattern = r"([\-+]?(?:\.?\d{1,3}(?:[.\s]\d{3})*|\d+),\d{2})"
    opening_label_pattern = re.compile(
        r"S\s*A\s*L\s*D\s*O\s+(?:A\s*N\s*T\s*E\s*R\s*I\s*O\s*R|I\s*N\s*I\s*C\s*I\s*A\s*L)",
        flags=re.IGNORECASE,
    )
    extracted_lines = (extracted_text or "").splitlines()
    for line_index, raw_line in enumerate(extracted_lines):
        normalized_line = _normalize_text_for_profile(raw_line)
        if (
            "SALDO ANTERIOR" not in normalized_line
            and "SALDO INICIAL" not in normalized_line
            and re.search(r"\bSALDO ANT\b", normalized_line) is None
            and not opening_label_pattern.search(raw_line)
        ):
            continue
        if cites_opening(normalized_line):
            continue
        candidate_lines = [raw_line]
        if (
            layout_name in {
                "banrisul_extrato_texto_movimentos_conta_corrente_v1",
                "itau_empresas_extrato_completo_tabela_v1",
            }
            and line_index + 1 < len(extracted_lines)
        ):
            candidate_lines.append(extracted_lines[line_index + 1])
        for candidate_line in candidate_lines:
            match = re.search(amount_pattern, candidate_line)
            if not match:
                continue
            try:
                raw_amount = match.group(1).replace(" ", "").replace(".", "").replace(",", ".")
                return round(float(raw_amount), 2)
            except ValueError:
                continue
    return None


def _resolve_closing_balance(
    rows: list[TransactionRow],
    *,
    opening_balance: float | None = None,
    layout_name: str | None = None,
    extracted_text: str | None = None,
) -> float | None:
    return _closing_with_origin(rows, opening_balance=opening_balance, layout_name=layout_name,
                                extracted_text=extracted_text).amount


def _closing_with_origin(rows, *, opening_balance, layout_name, extracted_text=None) -> ClosingResolution:
    """Only a terminal observation carries the posting date through review."""
    if layout_name == BRADESCO_CARD_WEB_LAYOUT:
        return ClosingResolution(None)
    if layout_name == BRADESCO_EMPRESAS_LAYOUT:
        closing = resolve_bradesco_period_closing(rows)
        if closing is None:
            return ClosingResolution(None)
        last_day = max(row.date for row in rows)
        terminal = next(row for row in reversed(rows) if row.date == last_day)
        if terminal.running_balance is None:
            return ClosingResolution(closing, calculated=True)
        return ClosingResolution(closing, last_day)
    if layout_name == "nubank_statement_ptbr":
        printed = _nubank_summary_balance(extracted_text, "SALDO FINAL DO PERIODO")
        if printed is not None:
            return ClosingResolution(printed)
    labeled_balance = _extract_labeled_balance(
        extracted_text,
        labels=_closing_balance_labels(layout_name),
    )
    if labeled_balance is not None:
        return ClosingResolution(labeled_balance)

    if resolve_descending_running_balance(rows, layout_name=layout_name):
        # The profile can identify the terminal position even for a shared
        # credit/fee balance. A later physical row is only an intermediate one.
        return (ClosingResolution(rows[0].running_balance, rows[0].date)
                if rows and rows[0].running_balance is not None else ClosingResolution(None))

    if any(row.running_balance is not None for row in rows):
        bounds = posting_bounds(rows)
        if not bounds:
            # A separate opening can disambiguate a sparse intraday group.
            # Every compatible direction then implies the same closing.
            if opening_balance is not None:
                for descending in (False, True):
                    candidate = posting_bounds(rows, descending=descending)
                    if candidate and candidate.opening == opening_balance:
                        bounds = candidate
                        break
            if not bounds:
                return ClosingResolution(None)
        terminal = rows[0] if bounds.descending else rows[-1]
        if terminal.running_balance is None and opening_balance is not None and bounds.opening != opening_balance:
            return ClosingResolution(None)
        if terminal.running_balance is None:
            return ClosingResolution(bounds.closing, calculated=True)
        return ClosingResolution(bounds.closing, terminal.date)
    if opening_balance is not None:
        total = sum((Decimal(str(row.amount)) for row in rows), Decimal(str(opening_balance)))
        return ClosingResolution(float(total), calculated=True)
    return ClosingResolution(None)


def _nubank_summary_balance(extracted_text: str | None, label: str) -> float | None:
    lines = (extracted_text or "").splitlines()
    found = set()
    for index, line in enumerate(lines):
        normalized = _normalize_text_for_profile(line)
        if normalized == "MOVIMENTACOES":
            break
        if normalized != label or index + 1 >= len(lines):
            continue
        value = lines[index + 1].strip()
        if re.fullmatch(r"(?:R\$\s*)?[+-]?(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}", value):
            found.add(float(value.replace("R$", "").replace(" ", "").replace(".", "").replace(",", ".")))
    return next(iter(found)) if len(found) == 1 else None


def _opening_balance_labels(layout_name: str | None) -> tuple[str, ...]:
    if layout_name == "asaas_extrato_conta_digital_movimentacoes_v1":
        return ("SALDO INICIAL DO PERIODO",)
    if layout_name == "bling_relatorio_caixa_bancos_v1":
        return ("SALDO ANTERIOR",)
    return ()


def _closing_balance_labels(layout_name: str | None) -> tuple[str, ...]:
    if layout_name == "asaas_extrato_conta_digital_movimentacoes_v1":
        return ("SALDO FINAL DO PERIODO",)
    if layout_name == "bling_relatorio_caixa_bancos_v1":
        return ("SALDO FINAL",)
    return ()


def _extract_labeled_balance(
    extracted_text: str | None,
    *,
    labels: tuple[str, ...],
) -> float | None:
    if not extracted_text or not labels:
        return None

    amount_pattern = re.compile(r"^[R$\s]*([\-+]?(?:\d{1,3}(?:[.\s]\d{3})*|\d+),\d{2})\s*$")
    lines = extracted_text.splitlines()
    for index, raw_line in enumerate(lines):
        normalized_line = _normalize_text_for_profile(raw_line)
        if not any(label in normalized_line for label in labels):
            continue
        for candidate in lines[index + 1 : index + 4]:
            match = amount_pattern.match(candidate.strip())
            if match is None:
                continue
            raw_amount = match.group(1).replace(" ", "").replace(".", "").replace(",", ".")
            try:
                return round(float(raw_amount), 2)
            except ValueError:
                continue
    return None


def _is_opening_balance_description(description: str) -> bool:
    normalized = _normalize_text_for_profile(description)
    return ("SALDO ANTERIOR" in normalized or "SALDO INICIAL" in normalized) and not cites_opening(normalized)


def _is_balance_metadata_row(rows: list[TransactionRow], index: int) -> bool:
    row = rows[index]
    if _is_opening_balance_description(row.description):
        return True

    normalized = _normalize_text_for_profile(row.description)
    if "SALDO" not in normalized or cites_opening(normalized):
        return False
    if row.running_balance is not None:
        return False
    if index == 0:
        return False

    previous_balance = rows[index - 1].running_balance
    if previous_balance is None:
        return False
    if abs(float(row.amount) - float(previous_balance)) > 0.05:
        return False

    return True


def _build_pdf_processing_metrics(
    *,
    extension: str,
    parse_metrics: dict[str, int | float | str] | None,
    parse_ms: float,
    classify_ms: float,
    normalize_ms: float,
    reconcile_ms: float,
    total_ms: float,
) -> dict[str, int | float | str] | None:
    if extension != "pdf" or parse_metrics is None:
        return None

    return {
        **({"statement_issuer_source": str(parse_metrics["statement_issuer_source"])}
           if "statement_issuer_source" in parse_metrics else {}),
        "total_ms": total_ms,
        "parse_ms": parse_ms,
        "classify_ms": classify_ms,
        "normalize_ms": normalize_ms,
        "reconcile_ms": reconcile_ms,
        "page_count": int(parse_metrics.get("page_count", 0)),
        "extracted_char_count": int(parse_metrics.get("extracted_char_count", 0)),
        "flattened_line_count": int(parse_metrics.get("flattened_line_count", 0)),
        "grouped_transactions_count": int(parse_metrics.get("grouped_transactions_count", 0)),
        "inline_candidates_count": int(parse_metrics.get("inline_candidates_count", 0)),
        "inline_transactions_count": int(parse_metrics.get("inline_transactions_count", 0)),
        "tabular_candidates_count": int(parse_metrics.get("tabular_candidates_count", 0)),
        "tabular_transactions_count": int(parse_metrics.get("tabular_transactions_count", 0)),
        "columnar_candidates_count": int(parse_metrics.get("columnar_candidates_count", 0)),
        "columnar_transactions_count": int(parse_metrics.get("columnar_transactions_count", 0)),
        "multiline_candidates_count": int(parse_metrics.get("multiline_candidates_count", 0)),
        "multiline_transactions_count": int(parse_metrics.get("multiline_transactions_count", 0)),
        "multiline_overlap_count": int(parse_metrics.get("multiline_overlap_count", 0)),
        "multiline_coverage_gain": int(parse_metrics.get("multiline_coverage_gain", 0)),
        "multiline_conflict_count": int(parse_metrics.get("multiline_conflict_count", 0)),
        "selected_parser": str(parse_metrics.get("selected_parser", "unknown")),
        "parser_selection_reason": str(parse_metrics.get("parser_selection_reason", "")),
        **({"column_dates_descending": parse_metrics["column_dates_descending"]} if "column_dates_descending" in parse_metrics else {}),
        "extraction_provider": str(parse_metrics.get("extraction_provider", "")),
        "textract_used": int(parse_metrics.get("textract_used", 0)),
        "textract_enabled": int(parse_metrics.get("textract_enabled", 0)),
        "textract_attempted": int(parse_metrics.get("textract_attempted", 0)),
        "textract_error_type": str(parse_metrics.get("textract_error_type", "")),
        "native_text_detected": int(parse_metrics.get("native_text_detected", 0)),
        "ocr_unresolved_rows": int(parse_metrics.get("ocr_unresolved_rows", 0)),
        "ocr_balance_arithmetic_matches": int(parse_metrics.get("ocr_balance_arithmetic_matches", 0)),
        "ocr_review_fields_count": int(parse_metrics.get("ocr_review_fields_count", 0)),
        "ocr_review_rows_count": int(parse_metrics.get("ocr_review_rows_count", 0)),
        "ocr_annotations_detected": int(parse_metrics.get("ocr_annotations_detected", 0)),
        "opening_balance_ambiguous": int(parse_metrics.get("opening_balance_ambiguous", 0)),
        "balance_bounds_unavailable": int(parse_metrics.get("balance_bounds_unavailable", 0)),
        "opening_balance_ambiguity_reason": str(parse_metrics.get("opening_balance_ambiguity_reason", "")),
        "scheduled_entries_excluded": int(parse_metrics.get("scheduled_entries_excluded", 0)),
        "statement_no_activity": int(parse_metrics.get("statement_no_activity", 0)),
        "partial_statement": int(parse_metrics.get("partial_statement", 0)),
        "document_period_unavailable": int(parse_metrics.get("document_period_unavailable", 0)),
        "non_cash_entries_excluded": int(parse_metrics.get("non_cash_entries_excluded", 0)),
        "financial_controls_validated": int(parse_metrics.get("financial_controls_validated", 0)),
        "printed_balance_checks": int(parse_metrics.get("printed_balance_checks", 0)),
        **{key: parse_metrics[key] for key in (
            "printed_opening_balance", "printed_closing_balance", "printed_net_yield",
            "statement_period_start", "statement_period_end", "balance_period_mismatch",
            "printed_terminal_debits", "informational_positions",
            "automatic_investment_positions", "investment_transitions_matched",
            "investment_transitions_unchanged", "investment_transitions_unexplained",
            "first_failed_control_date", "first_failed_control_page", "printed_interval_discrepancies",
        ) if key in parse_metrics},
        "balance_validation_status": str(parse_metrics.get("balance_validation_status", "not_evaluated")),
        "statement_rows_expected": int(parse_metrics.get("statement_rows_expected", 0)),
        "statement_rows_parsed": int(parse_metrics.get("statement_rows_parsed", 0)),
        "statement_row_coverage_rate": float(parse_metrics.get("statement_row_coverage_rate", 0)),
        "inline_decision": str(parse_metrics.get("inline_decision", "")),
        "tabular_decision": str(parse_metrics.get("tabular_decision", "")),
        "columnar_decision": str(parse_metrics.get("columnar_decision", "")),
        "multiline_decision": str(parse_metrics.get("multiline_decision", "")),
        "confidence_band": str(parse_metrics.get("confidence_band", "")),
        "export_recommendation": str(parse_metrics.get("export_recommendation", "")),
        "export_recommendation_reason": str(parse_metrics.get("export_recommendation_reason", "")),
        "balance_consistency_checked": int(parse_metrics.get("balance_consistency_checked", 0)),
        "balance_consistency_failed": int(parse_metrics.get("balance_consistency_failed", 0)),
        "canonical_transactions_count": int(parse_metrics.get("canonical_transactions_count", 0)),
        "canonical_with_running_balance_count": int(parse_metrics.get("canonical_with_running_balance_count", 0)),
        "canonical_with_external_reference_count": int(
            parse_metrics.get("canonical_with_external_reference_count", 0)
        ),
        "canonical_warning_count": int(parse_metrics.get("canonical_warning_count", 0)),
        "canonical_balance_warning_count": int(parse_metrics.get("canonical_balance_warning_count", 0)),
        "canonical_warning_transactions_count": int(parse_metrics.get("canonical_warning_transactions_count", 0)),
        "canonical_warning_types_count": int(parse_metrics.get("canonical_warning_types_count", 0)),
        "canonical_warning_types": str(parse_metrics.get("canonical_warning_types", "")),
        "canonical_warning_types_list": [
            item
            for item in str(parse_metrics.get("canonical_warning_types_list", "")).split("|")
            if item.strip()
        ],
        "canonical_running_balance_coverage_rate": float(
            parse_metrics.get("canonical_running_balance_coverage_rate", 0.0)
        ),
        "canonical_external_reference_coverage_rate": float(
            parse_metrics.get("canonical_external_reference_coverage_rate", 0.0)
        ),
        "canonical_warning_transaction_rate": float(parse_metrics.get("canonical_warning_transaction_rate", 0.0)),
        "canonical_source_parser_grouped_count": int(parse_metrics.get("canonical_source_parser_grouped_count", 0)),
        "canonical_source_parser_inline_count": int(parse_metrics.get("canonical_source_parser_inline_count", 0)),
        "canonical_source_parser_tabular_count": int(parse_metrics.get("canonical_source_parser_tabular_count", 0)),
        "canonical_source_parser_columnar_count": int(
            parse_metrics.get("canonical_source_parser_columnar_count", 0)
        ),
        "canonical_source_parser_multiline_count": int(
            parse_metrics.get("canonical_source_parser_multiline_count", 0)
        ),
        "canonical_source_parser_types_count": int(parse_metrics.get("canonical_source_parser_types_count", 0)),
        "canonical_source_parser_types": str(parse_metrics.get("canonical_source_parser_types", "")),
        "canonical_source_parser_types_list": [
            item
            for item in str(parse_metrics.get("canonical_source_parser_types_list", "")).split("|")
            if item.strip()
        ],
    }


def _resolve_bank_name(*, extension: str, layout_inference_name: str | None, extracted_text: str | None) -> str | None:
    if extension != "pdf":
        return None
    return resolve_bank_name(
        layout_inference_name=layout_inference_name,
        extracted_text=extracted_text,
    )


def _resolve_inferred_bank_code(
    *,
    extension: str,
    layout_inference_name: str | None,
    bank_name: str | None,
) -> str | None:
    if extension != "pdf":
        return None
    # The name already resolved issuer evidence before layout hints. Reconsulting
    # the layout here could give one institution the clearing code of another.
    code = resolve_bank_code_from_name(bank_name) or DEFAULT_BANK_CODE
    return None if code == DEFAULT_BANK_CODE else code


def _extract_bank_account_metadata(extracted_text: str | None) -> tuple[str | None, str | None]:
    from app.application.parsers.pdf.empty_statement import caixa_personal_inactive_balance

    text = str(extracted_text or "")
    if caixa_personal_inactive_balance([text]) is not None:
        account = re.search(r"\bCONTA:\s*(\d{4})/\d{4}/(\d{8,20}-\d)\b", text, re.I)
        if account:
            return account[1], account[2]
    xp_account = extract_xp_account_metadata(extracted_text or "")
    if xp_account is not None:
        return xp_account
    if re.search(r"\bAg:\s*\|\s*CC:", text, re.I):
        from app.application.pdf_document_segmentation import _statement_identity

        identity = _statement_identity(text)
        if not identity:
            return None, None
        branch, account, _ = identity.split("|")
        return branch or None, account
    raw_lines = [line.strip() for line in str(extracted_text or "").splitlines() if line.strip()]
    if not raw_lines:
        return None, None
    return _extract_bank_account_metadata_from_header(raw_lines)


def _extract_bank_account_metadata_from_header(raw_lines: list[str]) -> tuple[str | None, str | None]:
    header_lines: list[str] = []
    for line in raw_lines[:80]:
        normalized_line = _normalize_text_for_profile(line)
        if (
            "LANCAMENTOS" in normalized_line
            or "MOVIMENTACOES" in normalized_line
            or ("DATA" in normalized_line and "VALOR" in normalized_line)
        ):
            break
        if re.match(r"^\d{1,2}[/-]\d{1,2}\b", line):
            break
        header_lines.append(line)
    if not header_lines:
        return None, None

    normalized_lines = [_normalize_text_for_profile(line) for line in header_lines]
    branch: str | None = None
    account: str | None = None

    def _extract_value_from_line(
        line: str,
        *,
        min_len: int,
        max_len: int,
        label_pattern: str | None = None,
    ) -> str | None:
        if label_pattern:
            match = re.search(
                rf"{label_pattern}\s*[:\-]?\s*(\d{{{min_len},{max_len}}}(?:[-.]\d)?)(?=\s|[|,;]|$)",
                line,
            )
        else:
            match = re.search(rf"\b(\d{{{min_len},{max_len}}}(?:[-.]\d)?)\b", line)
        if not match:
            return None
        return _normalize_account_identifier(match.group(1))

    for idx, line in enumerate(normalized_lines):
        paired = re.fullmatch(r"AGENCIA\s*:\s*(\d{2}-\d)\s+CONTA\s*:\s*(\d{4,20}-\d)", line)
        if paired and branch is None and account is None:
            branch, account = paired.groups()
        if branch is None and re.search(r"\bAGENCIA\b", line):
            candidate = _extract_value_from_line(
                line,
                min_len=3,
                max_len=8,
                label_pattern=r"\bAGENCIA\b",
            )
            if candidate is None and idx + 1 < len(normalized_lines):
                candidate = _extract_header_identifier_from_next_line(
                    normalized_lines[idx + 1],
                    min_len=3,
                    max_len=8,
                )
            if candidate:
                branch = candidate

        if account is None and re.search(r"\b(CONTA(?:\s+CORRENTE)?|C/C|CC)\b", line):
            candidate = _extract_value_from_line(
                line,
                min_len=4,
                max_len=20,
                label_pattern=r"\b(?:CONTA(?:\s+CORRENTE)?|C/C|CC)\b",
            )
            allow_next_line = bool(
                re.search(r"^\s*(?:CONTA(?:\s+CORRENTE)?|C/C|CC)\s*:?\s*$", line)
            )
            if candidate is None and allow_next_line and idx + 1 < len(normalized_lines):
                candidate = _extract_header_identifier_from_next_line(
                    normalized_lines[idx + 1],
                    min_len=4,
                    max_len=20,
                )
            if candidate:
                account = candidate

        if branch and account:
            break

    return branch, account


def _extract_header_identifier_from_next_line(line: str, *, min_len: int, max_len: int) -> str | None:
    if not _looks_like_standalone_account_identifier(line, min_len=min_len, max_len=max_len):
        return None
    return _normalize_account_identifier(line)


def _looks_like_standalone_account_identifier(line: str, *, min_len: int, max_len: int) -> bool:
    normalized_line = str(line or "").strip()
    if not normalized_line:
        return False
    if ":" in normalized_line:
        return False
    if re.search(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b", normalized_line):
        return False
    if re.search(r"\b(?:DATA|CLIENTE|CONTA|AGENCIA|OPERACAO|DOCUMENTO|PRODUTO|CPF|CNPJ)\b", normalized_line):
        return False
    return bool(re.fullmatch(rf"\d{{{min_len},{max_len}}}(?:[-.]\d)?", normalized_line))


def _normalize_account_identifier(value: str | None) -> str | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    digits = re.sub(r"\D", "", raw)
    if len(digits) < 3:
        return None
    if "-" in raw or "." in raw:
        cleaned = raw.replace(".", "-")
        cleaned = re.sub(r"[^0-9-]", "", cleaned)
        cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-")
        return cleaned or digits
    return digits


def _resolve_ofx_account_type(
    *,
    extension: str,
    filename: str,
    raw_bytes: bytes,
    extracted_text: str | None,
    layout_inference_name: str | None,
) -> str | None:
    if extension == "ofx":
        decoded = _decode_optional_text(raw_bytes)
        normalized = decoded.upper()
        if "CREDITCARDMSGSRSV1" in normalized or "<CCSTMTRS>" in normalized:
            return "credit_card"
        if "BANKMSGSRSV1" in normalized or "<STMTRS>" in normalized:
            return "bank"
        return None

    if extension == "pdf":
        normalized = _normalize_text_for_profile((extracted_text or "") + " " + filename)
        layout_name = str(layout_inference_name or "").strip().lower()

        if layout_name in {
            "nubank_fatura_cartao_credito_v1",
            "recovery_btg_card_invoice_v1",
            DIGITAL_CREDIT_CARD_LAYOUT,
            BRADESCO_CARD_WEB_LAYOUT,
            "caixa_fatura_cartao_visa_ocr_v1",
            "banco_inter_fatura_cartao_despesas_v1",
            "sicoob_fatura_cartao_credito_movimentos_v1",
            "sicoob_cartao_lancamentos_futuros_v1",
            "banrisul_fatura_cartao_historico_transacoes_v1",
            "banrisul_extrato_cartao_credito_simples_v1",
            "itau_empresas_fatura_cartao_mastercard_v1",
            "unicred_fatura_cartao_tracked_native_v1",
        }:
            return "credit_card"

        bank_indicators = (
            "TRANSFERENCIA RECEBIDA",
            "TRANSFERENCIA ENVIADA",
            "TOTAL DE ENTRADAS",
            "TOTAL DE SAIDAS",
            "SALDO DO DIA",
            "EXTRATO CONTA",
        )
        has_bank_indicators = any(token in normalized for token in bank_indicators)
        if layout_name == "nubank_statement_ptbr" and has_bank_indicators:
            return "bank"

        card_indicators = (
            "FATURA",
            "TOTAL A PAGAR",
            "TOTAL DE COMPRAS DE TODOS OS CARTOES",
            "PAGAMENTOS E FINANCIAMENTOS",
            "CARTAO DE CREDITO",
            "DATA DE VENCIMENTO",
            "DETALHAMENTO DA FATURA",
            "PAGAMENTO E DEMAIS CREDITOS",
            "PARCELAMENTOS",
        )
        card_matches = sum(1 for token in card_indicators if token in normalized)
        has_card_window = "TRANSACOES DE" in normalized and " A " in normalized
        has_invoice_sections = (
            "DETALHAMENTO DA FATURA" in normalized
            and "PAGAMENTO E DEMAIS CREDITOS" in normalized
            and "DESPESAS" in normalized
        )

        if (
            card_matches >= 2
            and (has_card_window or "TOTAL A PAGAR" in normalized or has_invoice_sections)
            and not has_bank_indicators
        ):
            return "credit_card"
        return None

    return None


def _decode_optional_text(raw_bytes: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    return ""


def _normalize_text_for_profile(value: str) -> str:
    upper = unicodedata.normalize("NFKD", value.upper())
    without_accents = "".join(ch for ch in upper if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", without_accents).strip()
