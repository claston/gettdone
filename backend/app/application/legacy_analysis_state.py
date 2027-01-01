"""Legacy analysis rules shared by review commands and artifact readers.

This module performs no I/O.
"""
from dataclasses import asdict

from app.application.balance_checks import parse_balance_check, statement_balance_check
from app.application.balance_publication import original_observed, rejected_control
from app.application.models import AnalysisData, BeforeAfterRow, TransactionRow
from app.application.movement_conservation import legacy_opening
from app.application.normalization.balance import calculate_running_balances, posting_bounds
from app.application.normalization.money import money_float
from app.application.review_balances import _REVIEW_METRICS, _restore_metrics, batch_balance_projection, movement_signature
from app.application.source_regions import parse_source_regions
from app.application.structured_conversion import build_structured_conversion_result_from_analysis_data


def _is_confirmed_empty_statement(content: dict[str, object]) -> bool:
    metrics = content.get("pdf_processing_metrics")

    def empty(key):
        rows = content.get(key)
        if rows == []:
            return True
        source = content.get("_legacy_balance_source") or {}
        return bool(source.get("inactive") and isinstance(rows, list)
                    and all(isinstance(row, dict) and row.get("is_deleted") for row in rows))

    return (
        content.get("transactions_total") == 0
        and isinstance(metrics, dict)
        and metrics.get("statement_no_activity") == 1
        and empty("preview_transactions") and empty("report_transactions")
    )


def legacy_closing(content):
    source = content.get("_legacy_balance_source") or {}
    # Old no-activity snapshots also saved both original bounds. Never use
    # their mutable compatibility fields as evidence on the next download.
    if rejected_control(content, ()):
        return None
    inactive = _is_confirmed_empty_statement(content)
    if source.get("closing_eligible") or (inactive and "inactive" not in source and not content.get("original_closing_calculated")):
        return source.get("closing")
    return None


def _require_review(content):
    metrics = content.get("pdf_processing_metrics")
    if not metrics:
        return
    if "ocr_balance_arithmetic_matches" in metrics:
        metrics["ocr_balance_arithmetic_matches"] = 0
    source = content.get("_legacy_balance_source") or {}
    if (metrics.get("financial_controls_validated") or metrics.get("export_recommendation") == "safe_to_export"
            or source.get("inactive") or source.get("closing_observed") or content.get("statement_balance_check")):
        metrics.update(financial_controls_validated=0, balance_validation_status="review_required",
                       export_recommendation="review_recommended")


class LegacyAnalysisState:
    def _normalize_convert_overrides(
        self,
        *,
        opening_balance: float | None,
        closing_balance: float | None,
        bank_branch: str | None,
        account_number: str | None,
        bank_code: str | None,
    ) -> dict[str, float | str]:
        normalized: dict[str, float | str] = {}
        if opening_balance is not None:
            normalized["opening_balance"] = money_float(opening_balance)
        if closing_balance is not None:
            normalized["closing_balance"] = money_float(closing_balance)
        branch = str(bank_branch or "").strip()
        if branch:
            normalized["bank_branch"] = branch
        account = str(account_number or "").strip()
        if account:
            normalized["account_number"] = account
        code = str(bank_code or "").strip()
        if code:
            normalized["bank_code"] = code
        return normalized


    def _extract_convert_overrides(self, content: dict[str, object]) -> dict[str, float | str | None]:
        empty_statement = _is_confirmed_empty_statement(content)
        opening_raw = content.get("convert_opening_balance")
        opening_balance = money_float(opening_raw) if opening_raw is not None else None
        closing_raw = content.get("convert_closing_balance")
        closing_balance = money_float(closing_raw) if closing_raw is not None else None
        preserve_bank_metadata = (content.get("file_type") == "ofx"
                                  or content.get("file_type") == "pdf" and content.get("financial_document") is None)
        source = content if preserve_bank_metadata or empty_statement else {}
        branch = str(content.get("convert_bank_branch") or source.get("bank_branch") or "").strip() or None
        account = str(content.get("convert_account_number") or source.get("account_number") or "").strip() or None
        code = str(content.get("convert_bank_code") or source.get("bank_code") or "").strip() or None
        return {
            "opening_balance": opening_balance,
            "closing_balance": closing_balance,
            "bank_branch": branch,
            "account_number": account,
            "bank_code": code,
        }


    def _apply_convert_overrides_to_content(
        self,
        content: dict[str, object],
        overrides: dict[str, float | str],
    ) -> None:
        if "opening_balance" in overrides:
            content["convert_opening_balance"] = float(overrides["opening_balance"])
        if "closing_balance" in overrides:
            content["convert_closing_balance"] = float(overrides["closing_balance"])
        if "bank_branch" in overrides:
            content["convert_bank_branch"] = str(overrides["bank_branch"])
        if "account_number" in overrides:
            content["convert_account_number"] = str(overrides["account_number"])
        if "bank_code" in overrides:
            content["convert_bank_code"] = str(overrides["bank_code"])


    def _parse_transaction_rows(self, rows_raw: object) -> list[TransactionRow]:
        parsed: list[TransactionRow] = []
        if not isinstance(rows_raw, list):
            return parsed
        for item in rows_raw:
            if not isinstance(item, dict):
                continue
            parsed.append(
                TransactionRow(
                    statement_account=dict(item["statement_account"]) if isinstance(item.get("statement_account"), dict) else None,
                    balance_check=parse_balance_check(item.get("balance_check")),
                    date=str(item.get("date") or ""),
                    description=str(item.get("description") or ""),
                    document_number=item.get("document_number") if isinstance(item.get("document_number"), str) else None,
                    document_reference_type=item.get("document_reference_type"),
                    amount=money_float(item.get("amount") or 0.0),
                    category=str(item.get("category") or "Outros"),
                    reconciliation_status=str(item.get("reconciliation_status") or "unmatched"),
                    source_page=item.get("source_page") if isinstance(item.get("source_page"), int) else None,
                    source_regions=parse_source_regions(item.get("source_regions")),
                    review_regions=parse_source_regions(item.get("review_regions")),
                    source_line=item.get("source_line") if isinstance(item.get("source_line"), int) else None,
                    transaction_id=item.get("transaction_id") if isinstance(item.get("transaction_id"), str) else None,
                    source_sequence=item.get("source_sequence") if isinstance(item.get("source_sequence"), int) else None,
                    source_subsequence=int(item.get("source_subsequence") or 0),
                    running_balance=(
                        float(item.get("running_balance"))
                        if item.get("running_balance") is not None
                        else None
                    ),
                    is_deleted=bool(item.get("is_deleted") or False),
                    warning_types=[
                        str(entry).strip()
                        for entry in (item.get("warning_types") or [])
                        if str(entry).strip()
                    ]
                    if isinstance(item.get("warning_types"), list)
                    else [],
                )
            )
        return parsed


    def _parse_before_after_rows(self, rows_raw: object) -> list[BeforeAfterRow]:
        parsed: list[BeforeAfterRow] = []
        if not isinstance(rows_raw, list):
            return parsed
        for item in rows_raw:
            if not isinstance(item, dict):
                continue
            parsed.append(
                BeforeAfterRow(
                    date=str(item.get("date") or ""),
                    description_before=str(item.get("description_before") or ""),
                    description_after=str(item.get("description_after") or ""),
                    amount_before=float(item.get("amount_before") or 0.0),
                    amount_after=float(item.get("amount_after") or 0.0),
                )
            )
        return parsed


    def _active_rows(self, rows: list[TransactionRow]) -> list[TransactionRow]:
        return [item for item in rows if not item.is_deleted]


    def _build_analysis_snapshot_from_content(
        self,
        content: dict[str, object],
        *,
        preview_rows: list[TransactionRow],
        report_rows: list[TransactionRow],
    ) -> AnalysisData:
        return AnalysisData(
            analysis_id=str(content.get("analysis_id", "")),
            file_type=str(content.get("file_type", "")),
            upload_filename=content.get("upload_filename") if isinstance(content.get("upload_filename"), str) else None,
            transactions_total=int(content.get("transactions_total", len(self._active_rows(report_rows)))),
            total_inflows=float(content.get("total_inflows", 0.0)),
            total_outflows=float(content.get("total_outflows", 0.0)),
            net_total=float(content.get("net_total", 0.0)),
            preview_transactions=preview_rows,
            report_transactions=report_rows,
            semantic_type=str(content.get("semantic_type") or "").strip() or None,
            semantic_confidence=(
                float(content["semantic_confidence"]) if content.get("semantic_confidence") is not None else None
            ),
            semantic_evidence=[
                str(item).strip()
                for item in (content.get("semantic_evidence") or [])
                if str(item).strip()
            ]
            if isinstance(content.get("semantic_evidence"), list)
            else None,
            document_type=str(content.get("document_type") or "").strip() or None,
            financial_document=content.get("financial_document"),
            document_type_confidence=(
                float(content["document_type_confidence"])
                if content.get("document_type_confidence") is not None
                else None
            ),
            document_type_evidence=[
                str(item).strip()
                for item in (content.get("document_type_evidence") or [])
                if str(item).strip()
            ]
            if isinstance(content.get("document_type_evidence"), list)
            else None,
            document_classification_version=(
                str(content.get("document_classification_version") or "").strip() or None
            ),
            document_parts=[dict(part) for part in content.get("document_parts", []) if isinstance(part, dict)]
            if isinstance(content.get("document_parts"), list) else [],
            preview_before_after=self._parse_before_after_rows(content.get("preview_before_after", [])),
            matched_groups=int(content.get("matched_groups", 0)),
            reversed_entries=int(content.get("reversed_entries", 0)),
            potential_duplicates=int(content.get("potential_duplicates", 0)),
            updated_at=str(content.get("updated_at") or "").strip() or None,
            layout_inference_name=str(content.get("layout_inference_name") or "").strip() or None,
            layout_inference_confidence=(
                float(content["layout_inference_confidence"])
                if content.get("layout_inference_confidence") is not None
                else None
            ),
            pdf_processing_metrics=(
                dict(content["pdf_processing_metrics"])
                if isinstance(content.get("pdf_processing_metrics"), dict)
                else None
            ),
            quality_issues=[dict(item) for item in content.get("quality_issues", []) if isinstance(item, dict)]
            if isinstance(content.get("quality_issues"), list)
            else [],
            ofx_account_type=str(content.get("ofx_account_type") or "").strip() or None,
            opening_balance=float(content["opening_balance"]) if content.get("opening_balance") is not None else None,
            closing_balance=float(content["closing_balance"]) if content.get("closing_balance") is not None else None,
            statement_balance_check=parse_balance_check(content.get("statement_balance_check")),
            original_opening_inferred_from=content.get("original_opening_inferred_from"),
            original_closing_reference=content.get("original_closing_reference"),
            original_closing_calculated=content.get("original_closing_calculated", False),
            unposted_count=content.get("unposted_count", 0),
            bank_name=str(content.get("bank_name") or "").strip() or None,
            bank_branch=str(content.get("bank_branch") or "").strip() or None,
            account_number=str(content.get("account_number") or "").strip() or None,
            bank_code=str(content.get("bank_code") or "").strip() or None,
        )


    def _refresh_structured_result_content(
        self,
        content: dict[str, object],
        *,
        preview_rows: list[TransactionRow],
        report_rows: list[TransactionRow],
    ) -> None:
        snapshot = self._build_analysis_snapshot_from_content(
            content,
            preview_rows=preview_rows,
            report_rows=report_rows,
        )
        content["structured_result"] = asdict(
            build_structured_conversion_result_from_analysis_data(
                snapshot,
                expires_at=str(content.get("expires_at") or "").strip() or None,
            )
        )


    def _resolve_row_index(self, row_id_raw: object, max_index: int) -> int:
        row_id = str(row_id_raw or "").strip()
        if not row_id.startswith("row_"):
            raise ValueError("Invalid row_id.")
        suffix = row_id.split("_", 1)[1]
        if not suffix.isdigit():
            raise ValueError("Invalid row_id.")
        idx = int(suffix) - 1
        if idx < 0 or idx >= max_index:
            raise ValueError("row_id out of bounds.")
        return idx


    def _resolve_insert_position(self, position_raw: object, max_index: int) -> int:
        if position_raw is None:
            return max_index
        position = int(position_raw)
        if position < 0 or position > max_index:
            raise ValueError("insert_position out of bounds.")
        return position


    def _build_amount_from_credit_debit(self, credit_raw: object, debit_raw: object) -> float:
        credit = None if credit_raw is None else money_float(credit_raw)
        debit = None if debit_raw is None else money_float(debit_raw)
        has_credit = credit is not None and credit > 0
        has_debit = debit is not None and debit > 0
        if has_credit == has_debit:
            raise ValueError("Provide only one of credit or debit.")
        return credit if has_credit else -debit


    def _legacy_source(self, content, original_rows):
        metrics = content.get("pdf_processing_metrics") or {}
        source = content.get("_legacy_balance_source")
        if source is None:
            original = [r for r in self._parse_transaction_rows(original_rows) if not r.is_deleted]
            controls = [r for r in original if legacy_opening(r)]
            chain = posting_bounds(original) if not controls else None
            seed = content.get("opening_balance")
            inferred = False
            if seed is None and not metrics.get("opening_balance_ambiguous") and not metrics.get("partial_statement"):
                if len(controls) == 1:
                    seed = controls[0].amount
                elif (chain and not metrics.get("selected_parser") and not content.get("financial_document")
                      and content.get("ofx_account_type") != "credit_card" and len(original) > 1
                      and all(not r.transaction_id and r.running_balance is not None for r in original)
                      and (content.get("closing_balance") is None or chain.closing == content["closing_balance"])):
                    seed, inferred = chain.opening, True
            source = content["_legacy_balance_source"] = {
                "signature": movement_signature(original), "seed": seed, "inferred": inferred,
                "opening": content.get("opening_balance"),
                "closing": content.get("closing_balance") if content.get("convert_closing_balance") is None else None,
                "positions": [r.running_balance for r in original],
                "descending": chain.descending if chain else bool(original and original[0].date > original[-1].date),
            }
            if content.get("statement_balance_check"):
                source["check"] = content["statement_balance_check"]
            # Keep eligibility from before the first edit, even if all rows
            # are subsequently deleted. An old projection is not a control.
            if not original_rows and metrics.get("statement_no_activity"):
                source["inactive"] = True
            if (source["closing"] is not None and not content.get("original_closing_calculated")
                    and not metrics.get("balance_bounds_unavailable") and not metrics.get("statement_blocks_count")):
                if original_observed(content, "closing", source["closing"]):
                    source["closing_observed"] = True
                if (metrics.get("financial_controls_validated") or source.get("inactive")) and not rejected_control(content, original):
                    source["closing_eligible"] = True
        # Older versions saved positions without the original review flags.
        # Capture available evidence before a manual change marks it for review.
        if metrics and "metrics" not in source:
            source["metrics"] = {k: metrics[k] for k in _REVIEW_METRICS if k in metrics}
        return source

    def _set_legacy_closing(self, content, original_rows, closing):
        self._legacy_source(content, original_rows)
        content["closing_balance"] = closing
        _require_review(content)

    def _recalculate_running_balances(self, *, content, original_rows, preview_rows, report_rows, overrides):
        """A legacy edit can use the original ledger, never the edited prefix."""
        metrics = content.get("pdf_processing_metrics") or {}
        opening, closing = overrides.get("opening_balance"), overrides.get("closing_balance")
        if metrics.get("balance_bounds_unavailable") or metrics.get("statement_blocks_count"):
            _require_review(content)
            return opening, closing
        source = self._legacy_source(content, original_rows)
        if source.get("inactive"):
            metrics["statement_no_activity"] = int(not any(not r.is_deleted for r in report_rows))
        if opening is None and movement_signature(report_rows) == source["signature"]:
            saved = iter(source["positions"])
            for left, right in zip(preview_rows, report_rows, strict=True):
                left.running_balance = right.running_balance = None if right.is_deleted else next(saved)
            source.pop("calculated_closing", None)
            content["statement_balance_check"] = source.get("check")
            if closing is not None:
                _require_review(content)
                return source["opening"], closing
            if "metrics" in source:
                _restore_metrics(metrics, source)
            if not source.get("inactive"):
                content.pop("_legacy_balance_source")
            return source["opening"], source["closing"]
        if opening is None:
            opening = source["seed"]
        if source["descending"]:
            preview_rows, report_rows = preview_rows[::-1], report_rows[::-1]
        calculated = calculate_running_balances(preview_rows, report_rows, opening, is_opening=legacy_opening)
        source.pop("calculated_closing", None)
        if calculated is not None:
            source["calculated_closing"] = calculated
        _require_review(content)
        original = source["closing"] if source.get("closing_observed") else legacy_closing(content)
        if original is not None and calculated is not None and not metrics.get("partial_statement"):
            movements = [r.amount for r in report_rows if not r.is_deleted and not legacy_opening(r)]
            check = statement_balance_check(opening, sum(v for v in movements if v > 0),
                                            sum(v for v in movements if v < 0), original, len(movements),
                                            net_yield=metrics.get("printed_net_yield"))
            content["statement_balance_check"] = asdict(check) if check else None
        return opening, closing if closing is not None else original if original is not None else calculated


    @staticmethod
    def _edit_result(analysis_id: str, content: dict, operation_id: str | None = None) -> dict[str, object]:
        return {
            "processing_id": analysis_id,
            "operation_id": operation_id,
            **batch_balance_projection(content),
            **{key: content.get(key) for key in (
                "transactions_total", "total_inflows", "total_outflows", "net_total",
                "preview_transactions", "updated_at", "opening_balance", "closing_balance",
                "statement_balance_check",
            )},
            **({key: content.get(key) for key in (
                "document_type", "financial_document", "document_type_history", "document_type_automatic",
            )} if content.get('document_type_history') else {}),
        }
