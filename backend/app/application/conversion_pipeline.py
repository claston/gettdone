from __future__ import annotations

import hashlib
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal
from time import perf_counter
from typing import Callable, Protocol

from app.application.balance_checks import BalanceCheck, statement_balance_check
from app.application.conversion.uploaded_document import UploadedDocument, ingest_uploaded_document
from app.application.conversion_quality import build_line_quality_issues
from app.application.document_classifier import DocumentClassification, classify_document
from app.application.document_routing_policy import enforce_document_routing, enforce_initial_document_routing
from app.application.document_type_classifier import (
    ACCOUNTS_PAYABLE_REPORT,
    DocumentTypeClassification,
    classify_document_type,
)
from app.application.errors import InvalidFileContentError
from app.application.financial_event_projection import event_amount, event_date
from app.application.models import AnalysisData, BeforeAfterRow, ClosingResolution, NormalizedTransaction, TransactionRow
from app.application.monetary_trace import observe
from app.application.movement_conservation import (
    Publication,
    authorize_selection,
    capture,
    delivery_metadata,
    violation,
)
from app.application.normalization.money import monetary_totals, money_float
from app.application.normalization.transaction_normalizer import normalize_transactions as default_normalize_transactions
from app.application.ofx_text import requires_original_history
from app.application.parsers.ofx_corrections import CORRECTION_ERROR
from app.application.parsers.pdf.grid_controls import project_grid_controls
from app.application.parsers.pdf.grouped_controls import project_grouped_balances
from app.application.parsers.service import ParsedDocument, ParsingService
from app.application.pdf_parser import parse_pdf_transactions
from app.application.pdf_representation_classifier import classify_pdf_representation
from app.application.reconciliation import ReconciliationResult
from app.application.reconciliation import reconcile_transactions as default_reconcile_transactions
from app.application.source_regions import SourceRegion

OcrProgressCallback = Callable[[int, int], None]
PdfParser = Callable[..., object]


class ReconciliationFunction(Protocol):
    def __call__(self, transactions: list[NormalizedTransaction]) -> ReconciliationResult: ...


@dataclass(frozen=True)
class OperationalPipelineSummary:
    total_volume: float
    inflow_count: int
    outflow_count: int
    reconciled_entries: int
    unmatched_entries: int


@dataclass(frozen=True)
class ProcessingResult:
    analysis_data: AnalysisData
    document: UploadedDocument
    parsed_document: ParsedDocument
    classification: DocumentClassification
    operational_summary: OperationalPipelineSummary
    top_expenses_rows: list[NormalizedTransaction]
    parse_ms: float
    document_type_classification: DocumentTypeClassification | None = None
    publication: Publication | None = None


def _metadata_document(parsed: ParsedDocument) -> ParsedDocument:
    from app.application.structured_statement_detection import SANTANDER_GROUPED

    if parsed.layout_inference_name != SANTANDER_GROUPED or not parsed.source_page_texts:
        return parsed
    from app.application.parsers.pdf.structured_statement_variants import grouped_header_pages

    # Keep source lines intact for S2. Posted and scheduled amounts belong
    # exclusively to their rows, even when their memos quote a balance.
    pages = grouped_header_pages(parsed.cash_page_texts or parsed.source_page_texts)
    return replace(parsed, source_page_texts=pages, cash_page_texts=None, extracted_text="\n".join(pages))


class ConversionPipeline:
    def __init__(
        self,
        *,
        parser: ParsingService | None = None,
        normalize_transactions: Callable[[list[NormalizedTransaction]], list[NormalizedTransaction]]
        = default_normalize_transactions,
        reconcile_transactions: ReconciliationFunction = default_reconcile_transactions,
        classifier: Callable[..., DocumentClassification] = classify_document,
        document_type_classifier: Callable[..., DocumentTypeClassification] = classify_document_type,
        resolve_opening_balance: Callable[[list[TransactionRow], str | None, str | None],
                                          float | None | tuple[float | None, bool]] | None = None,
        is_balance_metadata_row: Callable[[list[TransactionRow], int], bool] | None = None,
        resolve_closing_balance: Callable[[list[TransactionRow], float | None, str | None],
                                          float | None | tuple[float | None, str | None] | ClosingResolution] | None = None,
        build_pdf_processing_metrics: Callable[..., dict[str, int | float | str] | None] | None = None,
        resolve_bank_name: Callable[[str, str | None, str | None], str | None] | None = None,
        extract_bank_account_metadata: Callable[[str | None], tuple[str | None, str | None]] | None = None,
        resolve_inferred_bank_code: Callable[[str, str | None, str | None], str | None] | None = None,
        resolve_ofx_account_type: Callable[[str, str, bytes, str | None, str | None], str | None] | None = None,
    ) -> None:
        self.parser = parser or ParsingService()
        self.normalize_transactions = normalize_transactions
        self.reconcile_transactions = reconcile_transactions
        self.classifier = classifier
        self.document_type_classifier = document_type_classifier
        self.resolve_opening_balance = resolve_opening_balance or _default_resolve_opening_balance
        self.is_balance_metadata_row = is_balance_metadata_row or _default_is_balance_metadata_row
        self.resolve_closing_balance = resolve_closing_balance or _default_resolve_closing_balance
        self.build_pdf_processing_metrics = build_pdf_processing_metrics or _default_build_pdf_processing_metrics
        self.resolve_bank_name = resolve_bank_name or _default_resolve_bank_name
        self.extract_bank_account_metadata = extract_bank_account_metadata or _default_extract_bank_account_metadata
        self.resolve_inferred_bank_code = resolve_inferred_bank_code or _default_resolve_inferred_bank_code
        self.resolve_ofx_account_type = resolve_ofx_account_type or _default_resolve_ofx_account_type

    def run(
        self,
        *,
        filename: str,
        raw_bytes: bytes,
        analysis_id: str,
        on_ocr_progress: OcrProgressCallback | None = None,
        max_ocr_pages: int | None = None,
        pdf_parser: PdfParser = parse_pdf_transactions,
    ) -> ProcessingResult:
        document = ingest_uploaded_document(filename=filename, raw_bytes=raw_bytes)
        return self.run_document(
            document=document,
            analysis_id=analysis_id,
            on_ocr_progress=on_ocr_progress,
            max_ocr_pages=max_ocr_pages,
            pdf_parser=pdf_parser,
        )

    def run_document(
        self,
        *,
        document: UploadedDocument,
        analysis_id: str,
        on_ocr_progress: OcrProgressCallback | None = None,
        max_ocr_pages: int | None = None,
        pdf_parser: PdfParser = parse_pdf_transactions,
    ) -> ProcessingResult:
        initial_document_type = self.document_type_classifier(
            filename=document.filename,
            raw_bytes=document.raw_bytes,
        )
        enforce_initial_document_routing(initial_document_type, filename=document.filename, raw_bytes=document.raw_bytes)
        parse_start = perf_counter()
        try:
            parsed_document = self.parser.parse(
                document,
                on_ocr_progress=on_ocr_progress,
                max_ocr_pages=max_ocr_pages,
                pdf_parser=pdf_parser,
            )
        except Exception as exc:
            setattr(exc, "_document_type_classification", initial_document_type)
            raise
        parse_ms = round((perf_counter() - parse_start) * 1000, 3)
        return self.run_parsed_document(
            document=document,
            parsed_document=parsed_document,
            analysis_id=analysis_id,
            parse_ms=parse_ms,
            initial_document_type_classification=initial_document_type,
        )

    def run_parsed_document(
        self,
        *,
        document: UploadedDocument,
        parsed_document: ParsedDocument,
        analysis_id: str,
        parse_ms: float,
        initial_document_type_classification: DocumentTypeClassification | None = None,
    ) -> ProcessingResult:
        total_start = perf_counter()
        filename = document.filename
        raw_bytes = document.raw_bytes
        extension = document.file_type

        if parsed_document.financial_document is not None:
            return self._run_financial_document(document, parsed_document, analysis_id, parse_ms)

        parsed_transactions = parsed_document.transactions
        layout_inference_name = parsed_document.layout_inference_name
        layout_inference_confidence = parsed_document.layout_inference_confidence
        extracted_text = parsed_document.extracted_text
        parse_metrics = parsed_document.parse_metrics
        transaction_warning_types = parsed_document.warning_types or [[] for _ in parsed_transactions]
        transaction_running_balances = parsed_document.running_balances or [None for _ in parsed_transactions]
        canonical_transactions = list(parsed_document.canonical_transactions or [])
        # Physical provenance survives parser-specific accounting reordering.
        # Never sort the accounting rows themselves to serve the reviewer.
        def source_key(index: int) -> tuple[int, float, int]:
            row = canonical_transactions[index] if index < len(canonical_transactions) else None
            sequence = row.source_sequence if row and row.source_sequence is not None else index + 1
            if row and (row.layout_name or "").endswith("_printed_cash_columns_v1") and row.source_regions:
                # The date cell is the first witness of each posted row. Its
                # position survives both OCR shuffling and a ledger reversal.
                anchor = row.source_regions[0]
                return (anchor.page, anchor.top, sequence)
            if row and (layout_inference_name == "ocr_positioned_credit_debit_v1"
                        or (parse_metrics or {}).get("physical_row_order")):
                # OCR indices locate evidence but do not define physical order.
                return (row.source_page or 1, sequence, sequence)
            return (row.source_page or 1, row.source_line or sequence, sequence) if row else (1, sequence, sequence)

        source_sequences = {
            index: sequence for sequence, index in enumerate(sorted(range(len(parsed_transactions)), key=source_key), start=1)
        }

        document_type_classification = self.document_type_classifier(
            filename=filename,
            raw_bytes=raw_bytes,
            extracted_text=extracted_text,
            layout_inference_name=layout_inference_name,
            layout_inference_confidence=layout_inference_confidence,
        )
        if (
            document_type_classification.document_type == "unknown"
            and initial_document_type_classification is not None
            and initial_document_type_classification.document_type != "unknown"
        ):
            document_type_classification = initial_document_type_classification
        enforce_document_routing(document_type_classification)
        from app.application.office_scope import pro_documents_enabled

        if pro_documents_enabled() and document_type_classification.document_type in {'bank_receipt', 'fiscal_invoice'} and not any(
            part.get('included_in_statement') for part in parsed_document.document_parts or []
        ):
            from app.application.document_evidence import parse_evidence_pages

            financial = parse_evidence_pages(list(parsed_document.source_page_texts or [extracted_text or '']),
                                             document_type=document_type_classification.document_type)
            return self._run_financial_document(document, replace(parsed_document, financial_document=financial,
                transactions=[], canonical_transactions=[]), analysis_id, parse_ms, classification=document_type_classification)
        is_payables_report = document_type_classification.document_type == ACCOUNTS_PAYABLE_REPORT

        classify_start = perf_counter()
        classification_result = self.classifier(
            filename=filename,
            raw_bytes=raw_bytes,
            extracted_text=extracted_text,
            layout_inference_name=layout_inference_name,
            layout_inference_confidence=layout_inference_confidence,
        )
        classify_ms = round((perf_counter() - classify_start) * 1000, 3)

        candidates = capture(parsed_document, source_sequences, analysis_id)
        observe("captured", rows=candidates)
        normalize_start = perf_counter()
        normalized_transactions = self.normalize_transactions(parsed_transactions)
        if len(normalized_transactions) != len(candidates) or len(parsed_transactions) != len(candidates):
            violation("normalization", len(candidates), len(normalized_transactions))
        if (is_payables_report or layout_inference_name == "bradesco_extrato_cartao_web_usd_brl_v1"
                or (parse_metrics or {}).get("verbatim_history")):
            normalized_transactions = [replace(normalized, description=original.description)
                                       for normalized, original in zip(normalized_transactions, parsed_transactions, strict=True)]
        normalize_ms = round((perf_counter() - normalize_start) * 1000, 3)

        metadata_candidate_rows = _build_transaction_rows(
            transactions=normalized_transactions,
            statuses=["unmatched" for _ in normalized_transactions],
            warning_types=transaction_warning_types,
            running_balances=transaction_running_balances,
        )
        # Keep the legacy selector for mixed inputs. A verified reader has
        # already separated the controls and may still recommend review.
        for row, candidate in zip(metadata_candidate_rows, candidates, strict=True):
            if candidate.confirmed:
                row.transaction_id = candidate.transaction_id
        # A located table can differ from the profile's default chronology.
        # Only the balance projection uses accounting order. Physical IDs and
        # the output sequence remain unchanged.
        column_order = (parse_metrics or {}).get("column_dates_descending")
        balance_layout = layout_inference_name if column_order is None else None
        typed_grid = (parse_metrics or {}).get("parser_selection_reason") == "printed_statement_columns"
        metadata = _metadata_document(parsed_document) if extension == "pdf" else parsed_document
        resolved = self.resolve_opening_balance(
            metadata_candidate_rows[::-1] if column_order else metadata_candidate_rows,
            None if typed_grid and all(c.confirmed for c in candidates) else metadata.extracted_text,
            balance_layout,
        )
        opening_balance, from_posting = resolved if isinstance(resolved, tuple) else (resolved, False)
        # A coherent prefix in a fragment is not evidence for the whole statement.
        incomplete = any((parse_metrics or {}).get(key) for key in (
            "partial_statement", "ocr_unresolved_rows", "invalid_date_candidates_skipped", "statement_blocks_count"))
        if incomplete and from_posting:
            opening_balance = None
        if (parse_metrics and parse_metrics.get("selected_parser") == "layout_specific_itau_monthly_native"
                and "derived_opening_balance" not in parse_metrics):
            # Its cover balance includes automatic investments; the native parser
            # independently validates and exposes the current-account balances.
            opening_balance = float(parse_metrics["native_cash_opening_balance"])
        if parse_metrics and parse_metrics.get("financial_controls_validated") and "verified_opening_balance" in parse_metrics:
            opening_balance = float(parse_metrics["verified_opening_balance"])
        if parse_metrics and "derived_opening_balance" in parse_metrics:
            # A daily control may follow several movements. Use the reader's
            # complete group calculation while retaining its inferred status.
            opening_balance = float(parse_metrics["derived_opening_balance"])
        if parse_metrics and "printed_opening_balance" in parse_metrics:
            opening_balance = float(parse_metrics["printed_opening_balance"])
        if is_payables_report or (parse_metrics and parse_metrics.get("opening_balance_ambiguous")):
            opening_balance = None
        controls = frozenset(
            idx for idx, candidate in enumerate(candidates)
            if not is_payables_report and not candidate.confirmed and self.is_balance_metadata_row(metadata_candidate_rows, idx)
        )
        # A verified history cell can contain dates or punctuation which are
        # significant to the customer even when matching normalizes them.
        native_memo = extension == "ofx" or bool((parse_metrics or {}).get("printed_history_cells"))
        expected = authorize_selection(candidates, normalized_transactions, controls, native_memo=native_memo)
        observe("selected", rows=expected)
        kept_indices = [idx for idx in range(len(candidates)) if idx not in controls]
        transaction_ids = [candidates[i].transaction_id for i in kept_indices]
        if extension == "ofx" and canonical_transactions:
            # A balance-like memo must never silently consume a replacement.
            excluded = set(range(len(canonical_transactions))).difference(kept_indices)
            if any(canonical_transactions[i].source_parser == "ofx_replace" for i in excluded):
                raise InvalidFileContentError(CORRECTION_ERROR)
            if any(canonical_transactions[i].statement_account for i in excluded):
                raise InvalidFileContentError(
                    "Um lançamento do OFX tem histórico de saldo. Confira com o banco se ele representa uma movimentação."
                )

        parsed_transactions = [parsed_transactions[idx] for idx in kept_indices]
        transactions = [normalized_transactions[idx] for idx in kept_indices]
        transaction_warning_types = [
            transaction_warning_types[idx] if idx < len(transaction_warning_types) else []
            for idx in kept_indices
        ]
        transaction_running_balances = [
            transaction_running_balances[idx] if idx < len(transaction_running_balances) else None
            for idx in kept_indices
        ]
        selected_canonical_transactions = [
            canonical_transactions[idx]
            for idx in kept_indices
            if idx < len(canonical_transactions)
        ]

        headers = None
        if extension == "pdf" and not is_payables_report:
            from app.application.parsers.pdf.ofx_evidence import statement_headers

            headers = statement_headers(metadata)

        reconcile_start = perf_counter()
        account_scopes = [row.statement_account for row in selected_canonical_transactions]
        if any(account_scopes):
            from app.application.statement_account_export import reconcile_account_rows

            reconciliation_result = reconcile_account_rows(transactions, account_scopes, self.reconcile_transactions)
        else:
            reconciliation_result = self.reconcile_transactions(transactions)
        reconcile_ms = round((perf_counter() - reconcile_start) * 1000, 3)

        preview_before_after = [
            BeforeAfterRow(
                date=after_item.date,
                description_before=before_item.description,
                description_after=after_item.description,
                amount_before=before_item.amount,
                amount_after=after_item.amount,
            )
            for before_item, after_item in zip(parsed_transactions[:20], transactions[:20], strict=False)
        ]
        # Keep matching and classification on the normalized history. A native
        # MEMO is editable text, including punctuation, accents and symbols.
        transactions = [
            replace(row, description=source.description)
            if native_memo or (source.description != row.description and requires_original_history(source.description))
            else row
            for row, source in zip(transactions, parsed_transactions, strict=True)
        ]
        preview_rows = _build_transaction_rows(
            transactions=transactions,
            statuses=reconciliation_result.statuses,
            warning_types=transaction_warning_types,
            running_balances=transaction_running_balances,
            source_pages=[canonical_transactions[idx].source_page if idx < len(canonical_transactions) else None
                          for idx in kept_indices],
            source_lines=[canonical_transactions[idx].source_line if idx < len(canonical_transactions) else None
                          for idx in kept_indices],
            source_sequences=[source_sequences[idx] for idx in kept_indices],
            source_regions=[canonical_transactions[idx].source_regions if idx < len(canonical_transactions) else []
                            for idx in kept_indices],
            balance_checks=[canonical_transactions[idx].balance_check if idx < len(canonical_transactions) else None
                            for idx in kept_indices],
            transaction_ids=transaction_ids,
        )
        report_rows = _build_transaction_rows(
            transactions=transactions,
            statuses=reconciliation_result.statuses,
            warning_types=transaction_warning_types,
            running_balances=transaction_running_balances,
            source_pages=[canonical_transactions[idx].source_page if idx < len(canonical_transactions) else None
                          for idx in kept_indices],
            source_lines=[canonical_transactions[idx].source_line if idx < len(canonical_transactions) else None
                          for idx in kept_indices],
            source_sequences=[source_sequences[idx] for idx in kept_indices],
            source_regions=[canonical_transactions[idx].source_regions if idx < len(canonical_transactions) else []
                            for idx in kept_indices],
            balance_checks=[canonical_transactions[idx].balance_check if idx < len(canonical_transactions) else None
                            for idx in kept_indices],
            transaction_ids=transaction_ids,
        )

        for index, canonical in enumerate(selected_canonical_transactions):
            if canonical.external_reference_id is not None:
                preview_rows[index].document_number = canonical.external_reference_id
                report_rows[index].document_number = canonical.external_reference_id

        if any(account_scopes):
            for index, scope in enumerate(account_scopes):
                preview_rows[index].statement_account = deepcopy(scope)
                report_rows[index].statement_account = deepcopy(scope)

        total_inflows, total_outflows, net_total = monetary_totals(transactions)
        resolved_closing = self.resolve_closing_balance(
            preview_rows[::-1] if column_order else preview_rows,
            opening_balance,
            balance_layout,
        )
        if not isinstance(resolved_closing, ClosingResolution):
            resolved_closing = (ClosingResolution(*resolved_closing) if isinstance(resolved_closing, tuple)
                                else ClosingResolution(resolved_closing))
        closing_balance, posting_day = resolved_closing.amount, resolved_closing.posting_day
        calculated_closing = resolved_closing.calculated
        if incomplete or (parse_metrics or {}).get("closing_balance_unavailable"):
            closing_balance = posting_day = None
        if parse_metrics and "terminal_posting_balance" in parse_metrics:
            closing_balance = None if incomplete else float(parse_metrics["terminal_posting_balance"])
            posting_day = None
            calculated_closing = False
        elif parse_metrics and parse_metrics.get("financial_controls_validated") and "verified_closing_balance" in parse_metrics:
            closing_balance = float(parse_metrics["verified_closing_balance"])
            posting_day = None
            calculated_closing = False
        if parse_metrics and "printed_closing_balance" in parse_metrics:
            closing_balance = float(parse_metrics["printed_closing_balance"])
            posting_day = None
            calculated_closing = False
        if parse_metrics and parse_metrics.get("balance_bounds_unavailable"):
            # Daily checkpoints inside a fragment are not statement boundaries.
            opening_balance = closing_balance = None
        # A dated ledger supplied by the reader is a separate observation.
        # A terminal posting is also subordinate to a separate reader control.
        # Preserve vetoes and the reader's own choice among declared controls.
        dated_reader = bool(not any(account_scopes) and not incomplete and parse_metrics
                            and parse_metrics.get("ledger_date") and parse_metrics.get("ledger_amount") is not None
                            and not parse_metrics.get("closing_balance_unavailable")
                            and not parse_metrics.get("statement_validation_failed"))
        dated_override = bool(dated_reader and (calculated_closing or posting_day) and closing_balance is not None)
        if dated_override:
            closing_balance = money_float(parse_metrics["ledger_amount"])
            calculated_closing = False
        # In a mixed statement the remaining layout can look like another
        # institution. Keep issuer evidence, not a guess from the cash headings.
        issuer_layout = None if parsed_document.cash_page_texts else layout_inference_name
        bank_name = parsed_document.bank_name or self.resolve_bank_name(extension, issuer_layout, extracted_text)
        bank_branch, account_number = self.extract_bank_account_metadata(metadata.extracted_text)
        bank_branch = parsed_document.bank_branch or bank_branch
        account_number = parsed_document.account_number or account_number
        if (any(account_scopes) and extension != "ofx") or (parse_metrics or {}).get("statement_accounts_count", 0) > 1:
            bank_branch = account_number = None
        inferred_bank_code = parsed_document.bank_code or self.resolve_inferred_bank_code(
            extension, layout_inference_name, bank_name
        )
        if is_payables_report:
            opening_balance = closing_balance = None
            bank_name = bank_branch = account_number = inferred_bank_code = None
        document_parts = deepcopy(parsed_document.document_parts or [])
        statement_check = None
        grids = [p for p in document_parts if p.get("included_in_statement") and p.get("grid_controls")]
        if (len(grids) == 1 and parse_metrics and report_rows and not is_payables_report and not any(account_scopes)
                and not parse_metrics.get("statement_blocks_count") and not parse_metrics.get("balance_bounds_unavailable")):
            parse_metrics = dict(parse_metrics)
            # A positions-only grid does not own the reader's separate
            # dated observation. Preserve its authority across review even
            # if the original comparison happened to balance.
            if (dated_reader and "closing_origin" not in grids[0] and (dated_override or closing_balance is None)
                    and not parse_metrics.get("balance_period_mismatch")):
                grid = grids[0]
                grid["dated_reader_control"] = True
                day = parse_metrics["ledger_date"]
                try:
                    valid_day = datetime.strptime(day, "%Y-%m-%d").date().isoformat() == day
                except (TypeError, ValueError):
                    valid_day = False
                if (not valid_day or day < max(row.date for row in report_rows)
                        or grid.get("period") and day > grid["period"]["end_date"]):
                    dated_override = False
                    closing_balance = posting_day = None
                    parse_metrics.update(closing_balance_unavailable=1, balance_period_mismatch=1)
                else:
                    # An inconsistent position chain cannot revoke an
                    # independent declaration or supply its date.
                    closing_balance = money_float(parse_metrics["ledger_amount"])
                    dated_override, calculated_closing = True, False
            statement_check = project_grid_controls(grids[0], parse_metrics, preview_rows, report_rows,
                                                    selected_canonical_transactions, total_inflows, total_outflows)
        if (parse_metrics and parse_metrics.get("selected_parser") == "grouped" and preview_rows
                and not is_payables_report and not any(account_scopes) and not parse_metrics.get("statement_blocks_count")
                and not parse_metrics.get("balance_bounds_unavailable")):
            parts = [p for p in document_parts if p.get("included_in_statement")]
            if len(parts) == 1 and any(c.get("nature") == "ledger" for c in parts[0].get("balance_controls", [])):
                parse_metrics = dict(parse_metrics)
                posting_day = None
                calculated_closing = dated_override = False
                opening_balance, closing_balance, statement_check = project_grouped_balances(
                    parts[0], parse_metrics, preview_rows, report_rows, total_inflows, total_outflows,
                    canonical=selected_canonical_transactions)
                if "calculated_closing_balance" in parts[0] and opening_balance is not None:
                    # Only grouped statements may fill absent positions, in accounting order.
                    projected = list(expected)
                    cursor = opening_balance
                    order = kept_indices if transactions[0].date <= transactions[-1].date else reversed(kept_indices)
                    for index in order:
                        seq = source_sequences[index]
                        source = expected[seq]
                        if source is None:
                            violation("grouped_selection", len(candidates) - len(controls), len(kept_indices))
                        cursor = round(cursor + source.amount, 2)
                        if source.position is None:
                            projected[seq] = source._replace(position=cursor)
                    expected = tuple(projected)
        if dated_override or "printed_net_yield" in (parse_metrics or {}) or any(
                "printed_summary_balance_mismatch" in row.warnings for row in selected_canonical_transactions):
            statement_check = statement_balance_check(opening_balance, total_inflows, total_outflows,
                closing_balance, len(transactions), net_yield=(parse_metrics or {}).get("printed_net_yield"))
        if statement_check and dated_override:
            parse_metrics = dict(parse_metrics, financial_controls_validated=0, balance_validation_status="review_required",
                                 export_recommendation="review_recommended",
                                 export_recommendation_reason="printed_summary_balance_mismatch")
            if "ocr_balance_arithmetic_matches" in parse_metrics:
                parse_metrics["ocr_balance_arithmetic_matches"] = 0
        # Provenance survives a later manual edit independently of the outcome
        # of the available comparisons, including a mismatch or partial coverage.
        opening_source = "posting" if opening_balance is not None and from_posting else None
        if opening_balance is not None and extension == "pdf" and parse_metrics:
            opening_source = parse_metrics.get("opening_inferred_from")
            if (not opening_source and from_posting and "printed_opening_balance" not in parse_metrics
                    and "native_cash_opening_balance" not in parse_metrics
                    and "verified_opening_balance" not in parse_metrics):
                opening_source = "posting"
            if opening_source and (parse_metrics.get("export_recommendation") == "safe_to_export"
                                   or parse_metrics.get("financial_controls_validated")):
                parse_metrics = dict(parse_metrics, financial_controls_validated=0, export_recommendation="review_recommended",
                                     balance_validation_status=f"opening_inferred_from_{opening_source}",
                                     export_recommendation_reason=f"opening_inferred_from_{opening_source}")
        total_volume = round(sum(abs(item.amount) for item in transactions), 2)
        inflow_count = sum(1 for item in transactions if item.amount > 0)
        outflow_count = sum(1 for item in transactions if item.amount < 0)
        reconciled_entries = sum(1 for status in reconciliation_result.statuses if status != "unmatched")
        unmatched_entries = len(transactions) - reconciled_entries
        top_expenses_rows = sorted((item for item in transactions if item.amount < 0), key=lambda x: x.amount)[:10]
        pdf_processing_metrics = self.build_pdf_processing_metrics(
            extension=extension,
            parse_metrics=parse_metrics,
            parse_ms=parse_ms,
            classify_ms=classify_ms,
            normalize_ms=normalize_ms,
            reconcile_ms=reconcile_ms,
            total_ms=round(parse_ms + ((perf_counter() - total_start) * 1000), 3),
        )
        ofx_account_type = self.resolve_ofx_account_type(
            extension,
            filename,
            raw_bytes,
            extracted_text,
            layout_inference_name,
        )
        if is_payables_report or (extension == "ofx" and len({
            part["statement_account"]["ofx_kind"] for part in document_parts if part.get("statement_account")
        }) > 1):
            ofx_account_type = None

        originals = tuple((row.transaction_id, row.description) for row in candidates
                          if (target := expected[row.sequence]) is not None and row.description != target.description)
        analysis_data = AnalysisData(
            analysis_id=analysis_id,
            file_type=extension,
            upload_filename=filename or None,
            semantic_type=classification_result.semantic_type,
            semantic_confidence=classification_result.confidence,
            semantic_evidence=list(classification_result.evidence or []),
            document_type=document_type_classification.document_type,
            document_type_confidence=document_type_classification.confidence,
            document_type_evidence=list(document_type_classification.evidence or []),
            document_classification_version=document_type_classification.classifier_version,
            transactions_total=len(transactions),
            total_inflows=total_inflows,
            total_outflows=total_outflows,
            net_total=net_total,
            preview_transactions=preview_rows,
            report_transactions=report_rows,
            preview_before_after=preview_before_after,
            source_descriptions=(dict(originals) or None) if extension in {"pdf", "csv", "xlsx"} else None,
            matched_groups=reconciliation_result.matched_groups,
            reversed_entries=reconciliation_result.reversed_entries,
            potential_duplicates=reconciliation_result.potential_duplicates,
            updated_at=datetime.now(timezone.utc).isoformat(),
            layout_inference_name=layout_inference_name,
            layout_inference_confidence=layout_inference_confidence,
            pdf_processing_metrics=pdf_processing_metrics,
            unposted_count=int((parse_metrics or {}).get("unposted_count", 0)),
            quality_issues=build_line_quality_issues(selected_canonical_transactions),
            ofx_account_type=ofx_account_type,
            opening_balance=opening_balance,
            closing_balance=closing_balance,
            statement_balance_check=statement_check,
            original_opening_inferred_from=opening_source,
            original_closing_calculated=calculated_closing and closing_balance is not None,
            original_closing_reference=(
                {"date": parse_metrics["ledger_date"], "amount": parse_metrics["ledger_amount"]}
                if not calculated_closing and closing_balance is not None and parse_metrics and parse_metrics.get("ledger_date")
                and "ledger_amount" in parse_metrics
                and Decimal(str(parse_metrics["ledger_amount"])) == Decimal(str(closing_balance))
                else {"date": posting_day, "amount": str(closing_balance)}
                if posting_day and closing_balance is not None and not any(account_scopes)
                and not (parse_metrics or {}).get("ledger_date") else None
            ),
            bank_name=bank_name,
            bank_branch=bank_branch,
            account_number=account_number,
            bank_code=inferred_bank_code,
            document_parts=document_parts,
        )

        if headers is not None:
            from app.application.bank_association import bind_pdf_identity
            from app.application.parsers.pdf.ofx_evidence import capture_pdf_evidence

            # The reader's blocks refer to input offsets, independent of report ordering.
            selected_ids = {i: candidates[i].transaction_id for i in kept_indices}
            analysis_data.ofx_evidence = capture_pdf_evidence(analysis_data, parsed_document, selected_ids, headers)
            bind_pdf_identity(analysis_data)

        # PDF identity is authoritative only after binding the per-block headers.
        publication = Publication(expected, len(candidates) - len(controls),
                                  (total_inflows, total_outflows, net_total), (opening_balance, closing_balance),
                                  originals, delivery_metadata(analysis_data))
        publication.check(analysis_data)
        observe("publication_checked", rows=publication.by_sequence)
        return ProcessingResult(
            publication=publication,
            analysis_data=analysis_data,
            document=document,
            parsed_document=parsed_document,
            classification=classification_result,
            document_type_classification=document_type_classification,
            operational_summary=OperationalPipelineSummary(
                total_volume=total_volume,
                inflow_count=inflow_count,
                outflow_count=outflow_count,
                reconciled_entries=reconciled_entries,
                unmatched_entries=unmatched_entries,
            ),
            top_expenses_rows=top_expenses_rows,
            parse_ms=parse_ms,
        )


    def _run_financial_document(self, document, parsed, analysis_id, parse_ms, classification=None) -> ProcessingResult:
        financial = deepcopy(parsed.financial_document)
        digest = hashlib.sha256(document.raw_bytes).hexdigest()
        financial["source_document_sha256"] = digest
        classification = classification or self.document_type_classifier(
            document.filename, document.raw_bytes, extracted_text=parsed.extracted_text)
        financial["classification"] = {"document_type": classification.document_type, "confidence": classification.confidence,
                                       "evidence": classification.evidence, "version": classification.classifier_version}
        financial["representation"] = classify_pdf_representation(document.raw_bytes).representation
        semantic = DocumentClassification(semantic_type=financial["document_type"], confidence=classification.confidence,
                                          evidence=list(classification.evidence))
        rows = []
        for index, event in enumerate(financial["events"]):
            event["event_id"] = f"{digest[:16]}_{event['event_id']}"
            canonical = (parsed.canonical_transactions or [])[index]
            rows.append(TransactionRow(
                date=event_date(event), description=event["description"], amount=event_amount(event),
                category=event["event_type"], reconciliation_status="not_applicable" if event["cash_effect"] is None else "unmatched",
                source_page=canonical.source_page, source_line=canonical.source_line, source_regions=canonical.source_regions,
                source_sequence=index + 1, transaction_id=event["event_id"],
            ))
        cash = [Decimal(e["cash_effect"]) for e in financial["events"] if e["cash_effect"] is not None]
        inflows = sum((value for value in cash if value > 0), Decimal("0"))
        outflows = sum((value for value in cash if value < 0), Decimal("0"))
        metrics = self.build_pdf_processing_metrics(extension="pdf", parse_metrics=parsed.parse_metrics,
            parse_ms=parse_ms, classify_ms=0, normalize_ms=0, reconcile_ms=0, total_ms=parse_ms)
        data = AnalysisData(
            analysis_id=analysis_id, file_type=document.file_type, upload_filename=document.filename,
            transactions_total=len(rows), total_inflows=float(inflows), total_outflows=float(outflows), net_total=float(inflows + outflows),
            preview_transactions=rows, report_transactions=rows, semantic_type=semantic.semantic_type,
            semantic_confidence=semantic.confidence, semantic_evidence=semantic.evidence,
            document_type=classification.document_type, document_type_confidence=classification.confidence,
            document_type_evidence=classification.evidence, document_classification_version=classification.classifier_version,
            layout_inference_name=parsed.layout_inference_name, layout_inference_confidence=parsed.layout_inference_confidence,
            pdf_processing_metrics=metrics, financial_document=financial, document_parts=list(parsed.document_parts or []),
            updated_at=datetime.now(timezone.utc).isoformat(),
        )
        return ProcessingResult(analysis_data=data, document=document, parsed_document=parsed, classification=semantic,
            document_type_classification=classification, parse_ms=parse_ms, top_expenses_rows=[],
            operational_summary=OperationalPipelineSummary(total_volume=float(sum(map(abs, cash), Decimal("0"))),
                inflow_count=sum(value > 0 for value in cash), outflow_count=sum(value < 0 for value in cash),
                reconciled_entries=0, unmatched_entries=len(cash)))


def _build_transaction_rows(
    *,
    transactions: list[NormalizedTransaction],
    statuses: list[str],
    warning_types: list[list[str]],
    running_balances: list[float | None],
    source_pages: list[int | None] | None = None,
    source_lines: list[int | None] | None = None,
    source_sequences: list[int] | None = None,
    source_regions: list[list[SourceRegion]] | None = None,
    balance_checks: list[BalanceCheck | None] | None = None,
    transaction_ids: list[str] | None = None,
) -> list[TransactionRow]:
    return [
        TransactionRow(
            date=item.date,
            description=item.description,
            document_number=item.document_number,
            document_reference_type=item.document_reference_type,
            amount=item.amount,
            category="Outros",
            reconciliation_status=statuses[idx],
            running_balance=running_balances[idx] if idx < len(running_balances) else None,
            warning_types=warning_types[idx] if idx < len(warning_types) else [],
            source_page=source_pages[idx] if source_pages and idx < len(source_pages) else None,
            source_line=source_lines[idx] if source_lines else None,
            source_sequence=source_sequences[idx] if source_sequences else None,
            source_regions=list(source_regions[idx]) if source_regions else [],
            balance_check=balance_checks[idx] if balance_checks else None,
            transaction_id=transaction_ids[idx] if transaction_ids else None,
        )
        for idx, item in enumerate(transactions)
    ]


def _default_resolve_opening_balance(
    _rows: list[TransactionRow],
    _extracted_text: str | None,
    _layout_inference_name: str | None,
) -> float | None:
    return None


def _default_is_balance_metadata_row(_rows: list[TransactionRow], _index: int) -> bool:
    return False


def _default_resolve_closing_balance(
    _rows: list[TransactionRow],
    _opening_balance: float | None,
    _layout_inference_name: str | None,
) -> float | None:
    return None


def _default_build_pdf_processing_metrics(**_kwargs) -> dict[str, int | float | str] | None:
    return None


def _default_resolve_bank_name(
    _extension: str,
    _layout_inference_name: str | None,
    _extracted_text: str | None,
) -> str | None:
    return None


def _default_extract_bank_account_metadata(_extracted_text: str | None) -> tuple[str | None, str | None]:
    return None, None


def _default_resolve_inferred_bank_code(
    _extension: str,
    _layout_inference_name: str | None,
    _bank_name: str | None,
) -> str | None:
    return None


def _default_resolve_ofx_account_type(
    _extension: str,
    _filename: str,
    _raw_bytes: bytes,
    _extracted_text: str | None,
    _layout_inference_name: str | None,
) -> str | None:
    return None


# Compatibility name for existing callers; wire payloads are unchanged.
ConversionPipelineResult = ProcessingResult
