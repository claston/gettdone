from __future__ import annotations

import re
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader

from app.application.financial_document_detection import detect_financial_report
from app.application.normalization.text import normalize_upper_text
from app.application.office_scope import pro_documents_enabled
from app.application.title_report_detection import has_payment_register, identify_title_report, title_report_confidence
from app.application.unsupported_document_detection import (
    ACCOUNTS_PAYABLE_REPORT_DOCUMENT_TYPE,
    BILLING_REPORT_DOCUMENT_TYPE,
    INVESTMENT_SUMMARY_DOCUMENT_TYPE,
    NOTARY_RECEIPT_DOCUMENT_TYPE,
    PAYMENT_REPORT_DOCUMENT_TYPE,
    detect_unsupported_document_type,
    has_accounts_payable_title,
)

BANK_STATEMENT = "bank_statement"
BANK_COLLECTION_RETURN = "bank_collection_return"
FISCAL_INVOICE = "fiscal_invoice"
BILLING_REPORT = "billing_report"
PAYMENT_REPORT = "payment_report"
INVESTMENT_SUMMARY = "investment_summary"
ACCOUNTS_PAYABLE_REPORT = "accounts_payable_report"
BANK_RECEIPT = "bank_receipt"
CREDIT_CARD_STATEMENT = "credit_card_statement"
PREPAID_CARD_STATEMENT = "prepaid_card_statement"
NOTARY_RECEIPT = "notary_receipt"
FINANCIAL_SPREADSHEET = "financial_spreadsheet"
OTHER_DOCUMENT = "other"
UNKNOWN_DOCUMENT = "unknown"

DOCUMENT_TYPE_CLASSIFIER_VERSION = "2026-10-27.1"

_PDF_PREVIEW_PAGE_LIMIT = 3
_PDF_PREVIEW_CHAR_LIMIT = 16_000
_NFE_ACCESS_KEY_PATTERN = re.compile(r"(?<!\d)(?:\d[ .-]*){44}(?!\d)")


@dataclass(frozen=True)
class DocumentTypeClassification:
    document_type: str
    confidence: float
    evidence: list[str] = field(default_factory=list)
    classifier_version: str = field(default_factory=lambda: '2026-11-22.1' if pro_documents_enabled() else DOCUMENT_TYPE_CLASSIFIER_VERSION)


def classify_document_type(
    filename: str,
    raw_bytes: bytes,
    *,
    extracted_text: str | None = None,
    layout_inference_name: str | None = None,
    layout_inference_confidence: float | None = None,
) -> DocumentTypeClassification:
    extension = Path(filename or "").suffix.lower().lstrip(".")
    text = str(extracted_text or "").strip() or _extract_text_preview(extension, raw_bytes)
    normalized_text = normalize_upper_text(text)

    if extension == "ofx" or "<OFX" in normalized_text:
        return _classification(BANK_STATEMENT, 1.0, "ofx_structure")

    # A printed CNAB 400 record may wrap across several PDF text objects.
    if (any(re.match(r"02RETORNO01COBRANCA(?:\s|\d|$)", normalize_upper_text(line)) for line in text.splitlines())
            and re.search(r"\d{40,}", text)):
        return _classification(BANK_COLLECTION_RETURN, .99, "cnab_400_collection_return_header")

    if ("COMPROVANTE DE PAGAMENTO DE TITULOS" in normalized_text
            and "VALOR" in normalized_text and "DATA DO PAGAMENTO" in normalized_text):
        return _classification(BANK_RECEIPT, 0.99, "receipt_payment_title")

    financial_report = detect_financial_report(text)
    if financial_report is not None:
        return _classification(financial_report[0], 0.99, financial_report[1])

    if extension == "pdf" and has_payment_register(text):
        return _classification(ACCOUNTS_PAYABLE_REPORT, 0.99, "payment_register_columns")

    title_report = identify_title_report(text)
    if title_report:
        confidence = title_report_confidence(text)
        return _classification(title_report, confidence,
            title_report + ("_structure" if confidence >= .9 else "_title"))

    unsupported_type = detect_unsupported_document_type(text)
    if unsupported_type == ACCOUNTS_PAYABLE_REPORT_DOCUMENT_TYPE:
        return _classification(ACCOUNTS_PAYABLE_REPORT, 0.99, "accounts_payable_report_structure")
    if has_accounts_payable_title(text):
        return _classification(ACCOUNTS_PAYABLE_REPORT, 0.8, "accounts_payable_report_title")
    if unsupported_type == BILLING_REPORT_DOCUMENT_TYPE:
        return _classification(BILLING_REPORT, 0.99, "billing_report_structure")
    if unsupported_type == PAYMENT_REPORT_DOCUMENT_TYPE:
        return _classification(PAYMENT_REPORT, 0.99, "payment_report_structure")
    if unsupported_type == INVESTMENT_SUMMARY_DOCUMENT_TYPE:
        return _classification(INVESTMENT_SUMMARY, 0.99, "investment_summary_structure")
    if unsupported_type == NOTARY_RECEIPT_DOCUMENT_TYPE:
        return _classification(NOTARY_RECEIPT, 0.99, "notary_protest_cancellation_receipt")

    from app.application.parsers.pdf.afternoon_statements import (
        ALELO,
        BTG_INVESTMENT,
        BTG_INVOICE,
        COLMEIA,
        CRESOL_DESCENDING,
        INTER,
        identify_afternoon_statement,
    )

    explicit = layout_inference_name or identify_afternoon_statement(text)
    if explicit in {INTER, CRESOL_DESCENDING, COLMEIA, BTG_INVESTMENT}:
        return _classification(BANK_STATEMENT, 0.99, "explicit_cash_ledger_structure")
    if explicit == BTG_INVOICE:
        return _classification(CREDIT_CARD_STATEMENT, 0.99, "btg_card_invoice_structure")
    if explicit == ALELO:
        return _classification(PREPAID_CARD_STATEMENT, 0.99, "alelo_prepaid_card_structure")

    invoice_evidence = _invoice_evidence(normalized_text, text)
    if _has_strong_invoice_identity(invoice_evidence):
        confidence = min(0.99, 0.72 + (0.07 * len(invoice_evidence)))
        return DocumentTypeClassification(
            document_type=FISCAL_INVOICE,
            confidence=round(confidence, 2),
            evidence=invoice_evidence,
        )

    if (
        layout_inference_name == "bradesco_extrato_cartao_web_usd_brl_v1"
        and "NUMERO DO CARTAO" in normalized_text
        and "DATA HISTORICO US$ R$" in normalized_text
    ):
        return _classification(CREDIT_CARD_STATEMENT, 0.99, "card_currency_statement_layout")

    card_evidence = _credit_card_evidence(normalized_text)
    if _has_strong_credit_card_identity(card_evidence) and _has_document_level_credit_card_identity(
        normalized_text,
        layout_inference_name=layout_inference_name,
    ):
        return DocumentTypeClassification(
            document_type=CREDIT_CARD_STATEMENT,
            confidence=min(0.98, round(0.62 + (0.1 * len(card_evidence)), 2)),
            evidence=card_evidence,
        )

    if layout_inference_confidence is not None and layout_inference_confidence >= .99:
        if layout_inference_name in {"bb_excel_horizontal_pages_v1", "banco_amazonia_native_icon_signs_v1"}:
            return _classification(BANK_STATEMENT, .99, "verified_native_ledger_layout")
        if layout_inference_name == "billing_excel_horizontal_pages_v1":
            return _classification(FINANCIAL_SPREADSHEET, .99, "verified_payment_ledger_spreadsheet")

    statement_evidence = _bank_statement_evidence(
        normalized_text,
        layout_inference_name=layout_inference_name,
        layout_inference_confidence=layout_inference_confidence,
    )
    if _has_strong_statement_identity(statement_evidence):
        confidence = min(0.99, 0.7 + (0.06 * len(statement_evidence)))
        return DocumentTypeClassification(
            document_type=BANK_STATEMENT,
            confidence=round(confidence, 2),
            evidence=statement_evidence,
        )

    if _has_strong_credit_card_identity(card_evidence):
        return DocumentTypeClassification(
            document_type=CREDIT_CARD_STATEMENT,
            confidence=min(0.98, round(0.62 + (0.1 * len(card_evidence)), 2)),
            evidence=card_evidence,
        )

    receipt_evidence = _bank_receipt_evidence(normalized_text)
    if _has_strong_bank_receipt_identity(receipt_evidence):
        return DocumentTypeClassification(
            document_type=BANK_RECEIPT,
            confidence=min(0.98, round(0.62 + (0.1 * len(receipt_evidence)), 2)),
            evidence=receipt_evidence,
        )

    if extension in {"csv", "xlsx"}:
        return _classification(FINANCIAL_SPREADSHEET, 0.85, f"{extension}_tabular_file")

    return DocumentTypeClassification(
        document_type=UNKNOWN_DOCUMENT,
        confidence=0.0,
        evidence=[],
    )


def _classification(document_type: str, confidence: float, evidence: str) -> DocumentTypeClassification:
    return DocumentTypeClassification(
        document_type=document_type,
        confidence=confidence,
        evidence=[evidence],
    )


def _invoice_evidence(normalized_text: str, raw_text: str) -> list[str]:
    evidence: list[str] = []
    if re.search(r"\bNFS[ -]?E\b|NOTA FISCAL (?:ELETRONICA )?DE SERVICOS|NOTA FISCAL DE SERVICOS ELETRONICA", normalized_text):
        evidence.append("nfse_title")
    if "PRESTADOR" in normalized_text and "TOMADOR" in normalized_text:
        evidence.append("nfse_parties")
    if "PREFEITURA" in normalized_text or "SECRETARIA MUNICIPAL" in normalized_text:
        evidence.append("nfse_municipality")
    if "VALOR DOS SERVICOS" in normalized_text or "ISSQN" in normalized_text:
        evidence.append("nfse_tax_or_services")
    if _contains_token(normalized_text, "DANFE"):
        evidence.append("nfe_danfe")
    if "DOCUMENTO AUXILIAR DA NOTA FISCAL ELETRONICA" in normalized_text:
        evidence.append("nfe_auxiliary_document_title")
    if "CHAVE DE ACESSO" in normalized_text and _NFE_ACCESS_KEY_PATTERN.search(raw_text):
        evidence.append("nfe_access_key")
    if "PROTOCOLO DE AUTORIZACAO DE USO" in normalized_text:
        evidence.append("nfe_authorization_protocol")
    if "EMITENTE" in normalized_text and "DESTINATARIO" in normalized_text:
        evidence.append("nfe_parties")
    if "DADOS DOS PRODUTOS" in normalized_text and "SERVICOS" in normalized_text:
        evidence.append("nfe_products_services_table")
    return evidence


def _has_strong_invoice_identity(evidence: list[str]) -> bool:
    evidence_set = set(evidence)
    if {"nfse_title", "nfse_parties"}.issubset(evidence_set) and bool(
        {"nfse_municipality", "nfse_tax_or_services"} & evidence_set
    ):
        return True
    has_title = bool({"nfe_danfe", "nfe_auxiliary_document_title"} & evidence_set)
    has_fiscal_identity = bool({"nfe_access_key", "nfe_authorization_protocol"} & evidence_set)
    return len(evidence_set) >= 3 and (has_title or has_fiscal_identity)


def _credit_card_evidence(normalized_text: str) -> list[str]:
    evidence: list[str] = []
    if "FATURA" in normalized_text:
        evidence.append("card_invoice_title")
    if "CARTAO" in normalized_text:
        evidence.append("card_product")
    if "VENCIMENTO" in normalized_text:
        evidence.append("card_due_date")
    if "PAGAMENTO MINIMO" in normalized_text:
        evidence.append("card_minimum_payment")
    if "LIMITE DISPONIVEL" in normalized_text or "LIMITE DE CREDITO" in normalized_text:
        evidence.append("card_credit_limit")
    return evidence


def _has_strong_credit_card_identity(evidence: list[str]) -> bool:
    evidence_set = set(evidence)
    return {
        "card_invoice_title",
        "card_product",
    }.issubset(evidence_set) and len(evidence_set) >= 3


def _has_document_level_credit_card_identity(
    normalized_text: str,
    *,
    layout_inference_name: str | None,
) -> bool:
    normalized_layout = str(layout_inference_name or "").strip().lower()
    return (
        "fatura_cartao" in normalized_layout
        or "cartao_credito" in normalized_layout
        or "RESUMO DA FATURA" in normalized_text
        or "PAGAMENTO MINIMO" in normalized_text
    )


def _bank_receipt_evidence(normalized_text: str) -> list[str]:
    evidence: list[str] = []
    if "COMPROVANTE" in normalized_text:
        evidence.append("receipt_title")
    if any(token in normalized_text for token in ("TRANSFERENCIA", "PIX", "PAGAMENTO")):
        evidence.append("receipt_operation")
    if "VALOR" in normalized_text:
        evidence.append("receipt_amount")
    if "DATA DA TRANSACAO" in normalized_text or "DATA DO PAGAMENTO" in normalized_text:
        evidence.append("receipt_date")
    if "ID DA TRANSACAO" in normalized_text or "AUTENTICACAO" in normalized_text:
        evidence.append("receipt_authentication")
    return evidence


def _has_strong_bank_receipt_identity(evidence: list[str]) -> bool:
    evidence_set = set(evidence)
    return "receipt_title" in evidence_set and len(evidence_set) >= 3


def _bank_statement_evidence(
    normalized_text: str,
    *,
    layout_inference_name: str | None,
    layout_inference_confidence: float | None,
) -> list[str]:
    evidence: list[str] = []
    layout = layout_inference_name or ""
    normalized_layout = normalize_upper_text(layout.replace("_", " ") if pro_documents_enabled() else layout)
    if normalized_layout and normalized_layout != "GENERIC STATEMENT PTBR" and (
        "STATEMENT" in normalized_layout or "EXTRATO" in normalized_layout
    ):
        evidence.append("statement_layout")
        if layout_inference_confidence is not None and layout_inference_confidence >= 0.85:
            evidence.append("statement_layout_high_confidence")
    if "EXTRATO" in normalized_text:
        evidence.append("statement_title")
    if ("CONTA CORRENTE" in normalized_text or "CONTA DIGITAL" in normalized_text
            or (pro_documents_enabled() and re.search(r"\bAGENCIA\s*:?\s*\d+", normalized_text)
                and re.search(r"\bCONTA\s*:?\s*\d+", normalized_text))):
        evidence.append("statement_account")
    if pro_documents_enabled() and re.search(r"\bPERIODO\s*:?\s*\d{2}/\d{2}/\d{4}\s+(?:A|ATE)\s+\d{2}/\d{2}/\d{4}\b", normalized_text):
        evidence.append("statement_period")
    if "SALDO" in normalized_text:
        evidence.append("statement_balance")
    if "DATA" in normalized_text and "VALOR" in normalized_text and any(
        token in normalized_text for token in ("HISTORICO", "DESCRICAO", "LANCAMENTOS", "MOVIMENTACOES")
    ):
        evidence.append("statement_transaction_header")
    if any(token in normalized_text for token in ("PIX", "TED", "TARIFA", "DEBITO AUTOMATICO")):
        evidence.append("statement_transaction_signals")
    return evidence


def _has_strong_statement_identity(evidence: list[str]) -> bool:
    evidence_set = set(evidence)
    if "statement_layout" in evidence_set:
        return True
    return "statement_title" in evidence_set and len(evidence_set) >= 3


def _contains_token(text: str, token: str) -> bool:
    return re.search(rf"(?<![A-Z0-9]){re.escape(token)}(?![A-Z0-9])", text) is not None


def _extract_text_preview(extension: str, raw_bytes: bytes) -> str:
    if extension == "pdf":
        return _extract_pdf_text_preview(raw_bytes)
    if extension in {"csv", "ofx", "txt"}:
        return _decode_text_preview(raw_bytes)
    return ""


def _extract_pdf_text_preview(raw_bytes: bytes) -> str:
    try:
        reader = PdfReader(BytesIO(raw_bytes))
        chunks: list[str] = []
        for page in reader.pages[:_PDF_PREVIEW_PAGE_LIMIT]:
            text = page.extract_text() or ""
            if text.strip():
                chunks.append(text)
            if sum(len(item) for item in chunks) >= _PDF_PREVIEW_CHAR_LIMIT:
                break
        return "\n".join(chunks)[:_PDF_PREVIEW_CHAR_LIMIT]
    except Exception:
        return ""


def _decode_text_preview(raw_bytes: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return raw_bytes.decode(encoding, errors="strict")[:_PDF_PREVIEW_CHAR_LIMIT]
        except UnicodeDecodeError:
            continue
    return ""
