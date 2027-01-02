from dataclasses import dataclass, replace
from typing import Callable

from app.application.canonization import build_transaction_metadata
from app.application.conversion.uploaded_document import UploadedDocument
from app.application.document_extraction_models import ExtractedLine, RawDocumentExtraction
from app.application.models import CanonicalTransaction, NormalizedTransaction
from app.application.parsers.csv import parse_csv_transactions
from app.application.parsers.ofx import parse_ofx_document, statement_metadata
from app.application.parsers.ofx_statements import require_single_currency
from app.application.parsers.pdf.statement_coverage import require_generic_statement_coverage
from app.application.parsers.xlsx import parse_xlsx_transactions
from app.application.pdf_parser import parse_pdf_transactions

OcrProgressCallback = Callable[[int, int], None]
PdfParser = Callable[..., object]


@dataclass(frozen=True)
class ParsedDocument:
    file_type: str
    transactions: list[NormalizedTransaction]
    layout_inference_name: str | None = None
    layout_inference_confidence: float | None = None
    extracted_text: str | None = None
    source_page_texts: tuple[str, ...] | None = None
    source_layout_lines: tuple[tuple[ExtractedLine, ...], ...] | None = None
    parse_metrics: dict[str, int | float | str] | None = None
    canonical_transactions: list[CanonicalTransaction] | None = None
    warning_types: list[list[str]] | None = None
    running_balances: list[float | None] | None = None
    bank_name: str | None = None
    bank_code: str | None = None
    bank_branch: str | None = None
    account_number: str | None = None
    source_extraction: RawDocumentExtraction | None = None
    document_parts: list[dict[str, object]] | None = None
    financial_document: dict | None = None
    block_evidence: tuple[dict, ...] = ()
    cash_page_texts: tuple[str, ...] | None = None


class ParsingService:
    def parse(
        self,
        document: UploadedDocument,
        *,
        on_ocr_progress: OcrProgressCallback | None = None,
        max_ocr_pages: int | None = None,
        pdf_parser: PdfParser | None = None,
    ) -> ParsedDocument:
        if document.file_type in {"csv", "xlsx"}:
            read = parse_csv_transactions if document.file_type == "csv" else parse_xlsx_transactions
            metrics = {}
            transactions = read(document.raw_bytes, metrics=metrics)
            return self._with_transaction_metadata(
                ParsedDocument(
                    file_type=document.file_type,
                    transactions=transactions,
                    canonical_transactions=[
                        CanonicalTransaction(
                            date=row.date, description=row.description, amount=row.amount, type=row.type,
                            source_line=row.source_line, source_parser=document.file_type,
                        )
                        for row in transactions
                    ] if transactions and transactions[0].source_line is not None else None,
                    parse_metrics=metrics or None,
                )
            )
        if document.file_type == "ofx":
            transactions, sources, parts = parse_ofx_document(document.raw_bytes)
            require_single_currency(sources, parts)
            account = statement_metadata(parts)
            return self._with_transaction_metadata(
                ParsedDocument(
                    file_type=document.file_type,
                    transactions=transactions,
                    canonical_transactions=sources,
                    document_parts=parts,
                    parse_metrics={"balance_bounds_unavailable": 1},
                    bank_name=account.bank_name,
                    bank_code=account.bank_code,
                    bank_branch=account.bank_branch,
                    account_number=account.account_number,
                )
            )
        return self._parse_pdf(
            document,
            on_ocr_progress=on_ocr_progress,
            max_ocr_pages=max_ocr_pages,
            pdf_parser=pdf_parser or parse_pdf_transactions,
        )

    def _parse_pdf(
        self,
        document: UploadedDocument,
        *,
        on_ocr_progress: OcrProgressCallback | None,
        max_ocr_pages: int | None,
        pdf_parser: PdfParser,
    ) -> ParsedDocument:
        if on_ocr_progress is None:
            try:
                result = pdf_parser(document.raw_bytes, max_ocr_pages=max_ocr_pages)
            except TypeError as exc:
                if "max_ocr_pages" not in str(exc):
                    raise
                result = pdf_parser(document.raw_bytes)
        else:
            try:
                result = pdf_parser(
                    document.raw_bytes,
                    on_ocr_progress=on_ocr_progress,
                    max_ocr_pages=max_ocr_pages,
                )
            except TypeError as exc:
                if "max_ocr_pages" not in str(exc):
                    raise
                result = pdf_parser(document.raw_bytes, on_ocr_progress=on_ocr_progress)

        require_generic_statement_coverage(result)
        owner = getattr(result, "statement_owner", None)
        return self._with_transaction_metadata(
            ParsedDocument(
                file_type=document.file_type,
                transactions=result.transactions,
                layout_inference_name=result.layout.layout_name,
                layout_inference_confidence=result.layout.confidence,
                extracted_text=result.extracted_text,
                bank_branch=owner.number("bank_branch") if owner else None,
                account_number=owner.number("account_number") if owner else None,
                source_page_texts=getattr(result, "source_page_texts", None),
                cash_page_texts=getattr(result, "cash_page_texts", None),
                source_layout_lines=getattr(result, "source_layout_lines", None),
                source_extraction=getattr(result, "source_extraction", None),
                document_parts=getattr(result, "document_parts", None),
                financial_document=getattr(result, "financial_document", None),
                block_evidence=getattr(result, "block_evidence", ()),
                parse_metrics=result.parse_metrics,
                canonical_transactions=result.canonical_transactions,
            )
        )

    def _with_transaction_metadata(self, parsed_document: ParsedDocument) -> ParsedDocument:
        metadata = build_transaction_metadata(parsed_document)
        return replace(
            parsed_document,
            warning_types=metadata.warning_types,
            running_balances=metadata.running_balances,
        )
