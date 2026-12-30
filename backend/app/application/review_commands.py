"""Single boundary for legacy transaction edits, export settings and review.

The service changes an in-memory legacy document. Storage adapters retain their
existing lock/load/publish order, TTL and authority; no canonical store is added.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Callable
from uuid import uuid4

from app.application.balance_publication import original_observed, rejected_control
from app.application.bank_association import DESTINATION_FIELDS, check_destination, identifier
from app.application.errors import AnalysisEditConflictError, AnalysisNotFoundError, InvalidFileContentError
from app.application.legacy_analysis_state import LegacyAnalysisState, _is_confirmed_empty_statement, legacy_closing
from app.application.models import TransactionRow
from app.application.normalization.money import monetary_totals
from app.application.reconciliation import reconcile_transactions
from app.application.review_balances import (
    account_source,
    movement_signature,
    project_account_balances,
    review_account_block,
    review_account_metrics,
    review_statement_balances,
    supports_statement_review,
)
from app.application.source_regions import validate_review_regions
from app.application.statement_account_export import (
    account_groups,
    account_ledger_balance,
    assert_account_overrides,
    block_scope,
    reconcile_account_rows,
    refresh_edited_account_rows,
    statement_scopes,
)

if TYPE_CHECKING:
    from app.application.conversion.contracts.batches import ConversionBatchRepository


def _reported_closing_for_version(content, rows, requested, previous=None):
    """A new financial version can rebuild the default artifact for the source account.

    Repeating a destination request revokes that choice. A memo edit or a
    cache miss must reproduce the last choice, including a withheld balance.
    """
    marker = "_reported_closing_signature"
    if any(key in requested for key in DESTINATION_FIELDS) or "closing_balance" in requested:
        content.pop(marker, None)
        return False
    if (not supports_statement_review(content) or content.get("original_closing_calculated")
            or content.get("convert_closing_balance") is not None
            or not original_observed(content, "closing", content.get("closing_balance"))):
        return False
    saved = {key: content["convert_" + key] for key in DESTINATION_FIELDS if content.get("convert_" + key)}
    if not saved:
        return True
    if (not identifier(content.get("account_number"))
            or any(identifier(content.get(key)) != identifier(value) for key, value in saved.items())):
        return False
    signature = movement_signature(rows)
    if previous is not None and movement_signature(previous) != signature:
        content[marker] = signature
    return content.get(marker) == signature


def _occurrence(row: TransactionRow) -> tuple:
    # Compare the pre-edit evidence, excluding derived balances and review status.
    return (row.transaction_id, row.source_sequence, row.source_subsequence,
            row.source_page, row.source_line, tuple(row.source_regions), row.statement_account,
            row.document_number, row.document_reference_type, row.date, row.amount, row.description, row.is_deleted)


def _identity_error() -> InvalidFileContentError:
    return InvalidFileContentError(
        "Não foi possível identificar o lançamento com segurança. "
        "Nenhuma alteração foi salva. Entre em contato com o suporte."
    )


def _review_index(content: dict, preview: list[TransactionRow], report: list[TransactionRow]) -> dict[str, int]:
    """Both editing and balance projection reuse preview positions in the report."""
    original = content.get("preview_transactions", [])
    stored = content.get("report_transactions")
    # A missing legacy report uses the preview itself. An explicit partial
    # report or a skipped malformed row cannot establish positional identity.
    if (not isinstance(original, list) or len(preview) != len(original) or len(preview) != len(report)
            or (stored is not None and (not isinstance(stored, list) or len(stored) != len(report)))):
        raise _identity_error()
    indices: dict[str, int] = {}
    legacy: set[str] = set()
    for index, (left, right) in enumerate(zip(preview, report, strict=True)):
        evidence = _occurrence(left)
        if evidence != _occurrence(right):
            raise _identity_error()
        key = left.transaction_id
        if key is not None:
            if not key.strip() or key in indices:
                raise _identity_error()
            indices[key] = index
        elif stored is not None:
            # Old positional rows have no ID. Never pair indistinguishable
            # copies across two independently stored projections.
            signature = json.dumps(evidence, sort_keys=True, default=asdict)
            if signature in legacy:
                raise _identity_error()
            legacy.add(signature)
    return indices


@dataclass
class ReviewCommandResult:
    publish_artifacts: bool = False
    replayed: bool = False
    unchanged: bool = False
    metadata_changed: bool = False
    preview_rows: list[TransactionRow] = field(default_factory=list)
    report_rows: list[TransactionRow] = field(default_factory=list)
    effective_overrides: dict[str, float | str | None] = field(default_factory=dict)


class ReviewCommandService(LegacyAnalysisState):
    """Mutate detached legacy state; callers discard it on error and own I/O.

    HTTP authorization remains at the existing routes. Adapters must hold their
    analysis lock across load, command and publication, including remote upload.
    This is deliberately not a distributed CAS or a new persistence authority.
    """

    def __init__(self, now_provider: Callable[[], datetime] | None = None) -> None:
        self.now_provider = now_provider or (lambda: datetime.now(timezone.utc))

    def confirm(self, content: dict, operation_id: str, *, analysis_id: str | None = None) -> dict[str, object] | None:
        receipt = (content.get("edit_operations") or {}).get(operation_id)
        if receipt is None:
            return None
        if receipt["updated_at"] != content.get("updated_at"):
            raise AnalysisEditConflictError
        return self._edit_result(analysis_id if analysis_id is not None else str(content.get("analysis_id") or ""), content, operation_id)

    def mark_reviewed(self, repository: ConversionBatchRepository, job_id: str) -> str:
        reviewed_at = self.now_provider().isoformat()
        repository.mark_reviewed(job_id, reviewed_at=reviewed_at)
        return reviewed_at

    def apply(
        self,
        content: dict[str, object],
        edits: list[dict[str, object]],
        expected_updated_at: str | None = None,
        opening_balance: float | None = None,
        closing_balance: float | None = None,
        bank_branch: str | None = None,
        account_number: str | None = None,
        bank_code: str | None = None,
        operation_id: str | None = None,
        document_type: str | None = None,
        actor_id: str | None = None,
    ) -> ReviewCommandResult:
        if document_type is not None:
            from app.application.document_type_correction import correct_document_type

            if edits or any(value is not None for value in (opening_balance, closing_balance, bank_branch, account_number, bank_code)):
                raise ValueError('Salve as edições antes de alterar o tipo do documento.')
            return correct_document_type(self, content, document_type=document_type, actor_id=actor_id,
                operation_id=operation_id, expected_updated_at=expected_updated_at)
        if content.get("financial_document") is not None:
            raise InvalidFileContentError(
                "A edição de relatórios especializados ainda não está disponível. "
                "Os campos extraídos estão preservados no CSV e no Excel."
            )

        operation_hash = hashlib.sha256(json.dumps({
            "edits": edits, "expected_updated_at": expected_updated_at,
            "opening_balance": opening_balance, "closing_balance": closing_balance,
            "bank_branch": bank_branch, "account_number": account_number, "bank_code": bank_code,
        }, sort_keys=True).encode()).hexdigest()
        receipts = content.get("edit_operations") or {}
        if operation_id and operation_id in receipts:
            if receipts[operation_id]["hash"] != operation_hash:
                raise AnalysisEditConflictError
            self.confirm(content, operation_id)
            return ReviewCommandResult(replayed=True)

        def record_receipt():
            if operation_id:
                receipts[operation_id] = {"hash": operation_hash, "updated_at": content.get("updated_at")}
                content["edit_operations"] = dict(list(receipts.items())[-64:])

        preview_rows = self._parse_transaction_rows(content.get("preview_transactions", []))
        report_rows_raw = content.get("report_transactions") or content.get("preview_transactions", [])
        report_rows = self._parse_transaction_rows(report_rows_raw)
        scopes = statement_scopes(content.get("document_parts"))
        native = content.get("file_type") == "ofx" and scopes
        current_updated_at = str(content.get("updated_at") or "").strip()
        assert_account_overrides(report_rows, opening_balance=opening_balance, closing_balance=closing_balance,
                                 bank_branch=bank_branch, account_number=account_number, bank_code=bank_code,
                                 statement_accounts=scopes)

        if expected_updated_at and current_updated_at and expected_updated_at != current_updated_at:
            raise AnalysisEditConflictError
        indices = _review_index(content, preview_rows, report_rows) if edits else {}
        if (len(preview_rows) == 0 or len(report_rows) == 0) and not _is_confirmed_empty_statement(content):
            raise AnalysisNotFoundError

        edited_account_blocks = set()
        recalculate = opening_balance is not None
        rows_changed = False
        for edit in edits:
            action = str(edit.get("action") or "update").strip().lower()
            if action not in {"update", "delete", "restore", "insert", "annotate"}:
                raise ValueError("Invalid edit action.")
            review_regions = None
            if "review_regions" in edit:
                if content.get("file_type") != "pdf":
                    raise ValueError("Marcações estão disponíveis apenas para PDFs.")
                review_regions = validate_review_regions(edit["review_regions"],
                    (content.get("pdf_processing_metrics") or {}).get("page_count"))

            if action == "insert":
                rows_changed = recalculate = True
                if statement_scopes(content.get("document_parts")) and not preview_rows:
                    raise InvalidFileContentError("A inserção exige um lançamento de referência que identifique a conta de origem.")
                amount = self._build_amount_from_credit_debit(edit.get("credit"), edit.get("debit"))
                description = str(edit.get("description") or "").strip()
                date = str(edit.get("date") or "").strip()
                if not description or not date:
                    raise ValueError("Date and description are required.")
                insert_position = self._resolve_insert_position(edit.get("insert_position"), max_index=len(preview_rows))
                new_row = TransactionRow(
                    date=date,
                    description=description,
                    document_number=(edit.get("document_number") or "").strip() or None,
                    amount=amount,
                    category="Outros",
                    reconciliation_status="unmatched",
                    is_deleted=False,
                    review_regions=review_regions or [],
                )
                anchor_id = edit.get("anchor_transaction_id")
                anchor = preview_rows[indices[anchor_id]] if anchor_id in indices else None
                identified_rows = any(row.transaction_id or row.statement_account for row in preview_rows)
                if identified_rows and anchor_id and (anchor is None or anchor.is_deleted):
                    raise ValueError("Escolha um lançamento ativo como referência para a inclusão.")
                if any(row.statement_account for row in preview_rows):
                    if not anchor_id and native and len(native) == 1:
                        anchor = preview_rows[0]
                    if anchor is None or not anchor.statement_account:
                        raise InvalidFileContentError("Escolha um lançamento da conta de origem para inserir a nova linha.")
                    new_row.statement_account = block_scope(anchor.statement_account)
                    edited_account_blocks.add(anchor.statement_account.get("block_id"))
                # Historical positional documents keep their existing identity
                # contract. Account-aware documents retain the strict anchor
                # validation even when source ordering is unavailable.
                if identified_rows or all(row.source_sequence is not None for row in preview_rows):
                    new_row.transaction_id = str(edit.get("transaction_id") or f"txn_{uuid4().hex}")
                    if new_row.transaction_id in indices:
                        raise ValueError("Transaction ID already exists.")
                if all(row.source_sequence is not None for row in preview_rows):
                    new_row.source_sequence = anchor.source_sequence if anchor else 0
                    new_row.source_subsequence = 1 + max(
                        (row.source_subsequence for row in preview_rows if row.source_sequence == new_row.source_sequence), default=0,
                    )
                preview_rows.insert(insert_position, new_row)
                report_rows.insert(insert_position, TransactionRow(**asdict(new_row)))
                for index in range(insert_position, len(preview_rows)):
                    key = preview_rows[index].transaction_id
                    if key is not None:
                        indices[key] = index
                continue

            row_id_raw = edit.get("row_id")
            row_index = indices.get(row_id_raw)
            if row_index is None:
                row_index = self._resolve_row_index(row_id_raw, max_index=len(preview_rows))
            elif row_id_raw.startswith("row_") and row_id_raw[4:].isdigit() and row_id_raw != f"row_{row_index + 1}":
                raise _identity_error()

            if review_regions is not None:
                rows_changed |= preview_rows[row_index].review_regions != list(review_regions)
                preview_rows[row_index].review_regions = list(review_regions)
                report_rows[row_index].review_regions = list(review_regions)
            if action == "annotate":
                if review_regions is None:
                    raise ValueError("Informe as marcações do lançamento.")
                if preview_rows[row_index].is_deleted:
                    raise ValueError("Restaure o lançamento antes de marcar.")
                continue

            if action == "delete":
                rows_changed |= not preview_rows[row_index].is_deleted
                recalculate |= not preview_rows[row_index].is_deleted
                if preview_rows[row_index].statement_account:
                    edited_account_blocks.add(preview_rows[row_index].statement_account.get("block_id"))
                preview_rows[row_index].is_deleted = True
                report_rows[row_index].is_deleted = True
                continue

            # Zero-valued entries can be present in imported statements. Editing
            # their text/date must preserve the amount when both cells are empty.
            preserve_zero = (
                preview_rows[row_index].amount == 0
                and edit.get("credit") is None
                and edit.get("debit") is None
            )
            amount = 0.0 if preserve_zero else self._build_amount_from_credit_debit(edit.get("credit"), edit.get("debit"))
            description = str(edit.get("description") or "").strip()
            date = str(edit.get("date") or "").strip()
            if not description or not date:
                raise ValueError("Date and description are required.")

            report_target = report_rows[row_index]
            movement_changed = report_target.is_deleted or (date, amount) != (report_target.date, report_target.amount)
            recalculate |= movement_changed
            rows_changed |= movement_changed or description != report_target.description
            if movement_changed and report_target.statement_account:
                edited_account_blocks.add(report_target.statement_account.get("block_id"))
            report_target.date = date
            report_target.description = description
            report_target.amount = amount
            report_target.is_deleted = False

            preview_target = preview_rows[row_index]
            preview_target.date = date
            preview_target.description = description
            preview_target.amount = amount
            preview_target.is_deleted = False
            if "document_number" in edit:
                document_number = (edit["document_number"] or "").strip() or None
                rows_changed |= document_number != report_target.document_number
                preview_target.document_number = report_target.document_number = document_number

        # An explicit clear also initializes review_regions on legacy rows.
        annotations_only = bool(edits) and all(str(edit.get("action") or "").strip().lower() == "annotate" for edit in edits)
        if annotations_only and all(value is None for value in (opening_balance, closing_balance, bank_branch, account_number, bank_code)):
            # Reviewer geometry must never recalculate balances or regenerate
            # financial artifacts. Versioning/receipts still protect concurrent edits.
            content["preview_transactions"] = [asdict(item) for item in preview_rows]
            content["report_transactions"] = [asdict(item) for item in report_rows]
            content["updated_at"] = self.now_provider().isoformat()
            record_receipt()
            return ReviewCommandResult()

        requested_overrides = self._normalize_convert_overrides(
            opening_balance=opening_balance,
            closing_balance=closing_balance,
            bank_branch=bank_branch,
            account_number=account_number,
            bank_code=bank_code,
        )
        if not rows_changed and not requested_overrides:
            # A read through the legacy edit endpoint still observes CAS and
            # idempotency, but must not advance the version or rebuild files.
            record_receipt()
            return ReviewCommandResult(unchanged=True)

        check_destination(content, requested_overrides)
        effective_overrides = {**self._extract_convert_overrides(content), **requested_overrides}
        active_rows = self._active_rows(report_rows)
        if recalculate:
            content["transactions_total"] = len(active_rows)
            content["total_inflows"], content["total_outflows"], content["net_total"] = monetary_totals(active_rows)

        previous = self._parse_transaction_rows(report_rows_raw) if recalculate or closing_balance is not None else None
        projected = previous is not None and review_statement_balances(
            content, previous, preview_rows, report_rows, effective_overrides)
        if rows_changed and (native or (scopes and edited_account_blocks)):
            _review_account_blocks(content, scopes, self._parse_transaction_rows(report_rows_raw), preview_rows, report_rows)
        elif recalculate and not projected:
            if any(row.statement_account for row in report_rows):
                if edited_account_blocks:
                    refresh_edited_account_rows(preview_rows, report_rows, edited_account_blocks)
                    content.setdefault("pdf_processing_metrics", {}).update(
                        financial_controls_validated=0, export_recommendation="review_recommended",
                        export_recommendation_reason="statement_account_edited", balance_validation_status="review_required")
            else:
                content["opening_balance"], content["closing_balance"] = self._recalculate_running_balances(
                    content=content, original_rows=report_rows_raw, preview_rows=preview_rows,
                    report_rows=report_rows, overrides=effective_overrides)
        elif not projected and closing_balance is not None:
            self._set_legacy_closing(content, report_rows_raw, effective_overrides["closing_balance"])

        configured = any(key in requested_overrides or content.get("convert_" + key) for key in DESTINATION_FIELDS)
        withheld = configured and rejected_control(content, report_rows) and not _reported_closing_for_version(
            content, report_rows, requested_overrides, previous if projected else None)
        if effective_overrides["closing_balance"] is None and not withheld:
            if content.get("_legacy_balance_source"):
                effective_overrides["closing_balance"] = legacy_closing(content)
            elif projected or not (content.get("pdf_processing_metrics") or {}).get("balance_bounds_unavailable"):
                effective_overrides["closing_balance"] = content.get("closing_balance")
        self._apply_convert_overrides_to_content(content, requested_overrides)
        if recalculate or rows_changed:
            content["preview_transactions"] = [asdict(item) for item in preview_rows]
            content["report_transactions"] = [asdict(item) for item in report_rows]
        content["updated_at"] = self.now_provider().isoformat()
        self._refresh_structured_result_content(content, preview_rows=preview_rows, report_rows=report_rows)

        record_receipt()
        return ReviewCommandResult(publish_artifacts=True, preview_rows=preview_rows, report_rows=report_rows,
                                   effective_overrides=effective_overrides)

    def prepare_export(
        self,
        content: dict[str, object],
        *,
        closing_balance: float | None = None,
        bank_branch: str | None = None,
        account_number: str | None = None,
        bank_code: str | None = None,
    ) -> ReviewCommandResult:
        report_rows_raw = content.get("report_transactions") or content.get("preview_transactions", [])
        report_rows = self._parse_transaction_rows(report_rows_raw)
        if not report_rows and not _is_confirmed_empty_statement(content):
            raise AnalysisNotFoundError

        assert_account_overrides(report_rows, closing_balance=closing_balance, bank_branch=bank_branch,
                                 account_number=account_number, bank_code=bank_code,
                                 statement_accounts=statement_scopes(content.get("document_parts")))

        persisted_overrides = self._extract_convert_overrides(content)
        requested_overrides = self._normalize_convert_overrides(
            opening_balance=None,
            closing_balance=closing_balance,
            bank_branch=bank_branch,
            account_number=account_number,
            bank_code=bank_code,
        )
        check_destination(content, requested_overrides)
        effective_overrides = {**persisted_overrides, **requested_overrides}
        metrics = content.get("pdf_processing_metrics") or {}
        supported = supports_statement_review(content)
        # Only explicit inputs are edits. Export fallbacks below are evidence
        # from the statement and must not trigger an opening-balance override.
        if closing_balance is not None:
            if supported:
                review_statement_balances(content, report_rows, report_rows, report_rows, effective_overrides)
            else:
                self._set_legacy_closing(content, report_rows_raw, effective_overrides["closing_balance"])
        # A reader's failed financial validation still forbids promoting its
        # unconfirmed bounds when regenerating OFX with destination settings.
        eligible = supported or metrics.get("financial_controls_validated") or _is_confirmed_empty_statement(content)
        if legacy := content.get("_legacy_balance_source"):
            original_metrics = legacy.get("metrics", metrics)
            opening = content.get("opening_balance")
            reuse_opening = ((legacy.get("inactive") or original_metrics.get("financial_controls_validated"))
                             and legacy.get("opening") == opening
                             or (legacy.get("inferred") or legacy.get("calculated_closing") is not None)
                             and legacy.get("seed") == opening)
            if effective_overrides["opening_balance"] is None and reuse_opening and not rejected_control(content, report_rows):
                effective_overrides["opening_balance"] = content.get("opening_balance")
            if effective_overrides["closing_balance"] is None:
                effective_overrides["closing_balance"] = legacy_closing(content)
        elif eligible and not rejected_control(content, report_rows):
            for key in ("opening_balance", "closing_balance"):
                if effective_overrides.get(key) is None:
                    effective_overrides[key] = content.get(key)
        elif eligible and _reported_closing_for_version(content, report_rows, requested_overrides):
            effective_overrides["closing_balance"] = content.get("closing_balance")
        if requested_overrides:
            self._apply_convert_overrides_to_content(content, requested_overrides)
            self._refresh_structured_result_content(content, preview_rows=report_rows, report_rows=report_rows)

        return ReviewCommandResult(publish_artifacts=True, report_rows=report_rows,
                                   effective_overrides=effective_overrides, metadata_changed=bool(requested_overrides))


def _reconcile_ofx_rows(content, preview, report):
    active = [row for row in report if not row.is_deleted]
    result = reconcile_account_rows(active, [row.statement_account for row in active], reconcile_transactions)
    content.update(matched_groups=result.matched_groups, reversed_entries=result.reversed_entries,
                   potential_duplicates=result.potential_duplicates)
    statuses = iter(result.statuses)
    for left, right in zip(preview, report, strict=True):
        left.reconciliation_status = right.reconciliation_status = "unmatched" if right.is_deleted else next(statuses)


def _review_account_blocks(content, scopes, original, preview, report):
    native = content.get("file_type") == "ofx"
    if native:
        _reconcile_ofx_rows(content, preview, report)
    else:
        evidence = account_source(content)
    review_key = "ofx_review" if native else "account_review"
    before = account_groups(original, scopes)
    after = account_groups(report, scopes)
    previews = account_groups(preview, scopes)
    for part in content["document_parts"]:
        scope = part.get("statement_account")
        if not scope:
            continue
        key = scope["block_id"]
        original_scope, prior_rows = before[key]
        review = review_account_block(part, prior_rows, after[key][1])
        if not native:
            if not review and not scope.get(review_key):
                continue
            # Old reviews invalidated the rows but left the part unchanged.
            # Without saved evidence, never upgrade those rows on a subsequent edit.
            if not original_scope.get("controls_validated"):
                scope["controls_validated"] = False
            project_account_balances(evidence, part, prior_rows, previews[key][1], after[key][1], review,
                                     account_ledger_balance(original_scope, prior_rows) is not None)
        scope.pop("edited", None)
        scope.pop(review_key, None)
        if review:
            scope["edited"] = True
            scope[review_key] = review
        for row in after[key][1] + previews[key][1]:
            source = row.statement_account.get("ofx_source")
            row.statement_account = dict(scope)
            if source is not None:
                row.statement_account["ofx_source"] = source
            row.warning_types = [w for w in row.warning_types if w != "statement_account_edited"]
            if review:
                row.warning_types.append("statement_account_edited")
    if not native:
        review_account_metrics(content)
