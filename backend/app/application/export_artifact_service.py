import csv
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import StringIO
from pathlib import Path

from openpyxl import Workbook
from openpyxl.utils import get_column_letter

from app.application.bank_association import common_identity
from app.application.bank_resolver import resolve_bank_code
from app.application.financial_document_export import write_financial_artifacts, write_financial_workbook
from app.application.models import AnalysisData, NormalizedTransaction, TransactionRow
from app.application.normalization.balance import opening_from_posting
from app.application.ofx_text import export_description, write_ofx_file
from app.application.ofx_writer import build_ofx_statement
from app.application.parsers.pdf.layout_specific.wise import WISE_CURRENCIES
from app.application.parsers.pdf.native_itau_monthly import PARSER as ITAU_NATIVE_MONTHLY_PARSER
from app.application.pdf_statement_export import build_pdf_statement, pdf_export_blocks
from app.application.spreadsheet_safety import force_text_cells, safe_csv_value, workbook_text_supported
from app.application.statement_account_export import statement_scopes


def _closing_date(content, closing_balance):
    """Use only the dated observation behind the actual exported amount."""
    if (closing_balance is None or content.get("convert_closing_balance") is not None
            or (content.get("pdf_processing_metrics") or {}).get("balance_bounds_unavailable")):
        return None
    reference = content.get("original_closing_reference")
    # Grouped statements already persist the full observation, including
    # in older snapshots. Never choose by amount across scopes or controls.
    included = [p for p in content.get("document_parts") or [] if p.get("included_in_statement")]
    if len(included) == 1 and "closing_origin" in included[0]:
        part = included[0]
        controls = [c for c in part.get("balance_controls", [])
                    if c.get("kind") == "closing" and c.get("nature") == "ledger"]
        if part["closing_origin"] != "printed" or len(controls) != 1 or controls[0].get("origin") != "printed":
            return None
        reference = controls[0]
    if not reference:
        return None
    try:
        day = date.fromisoformat(reference["date"])
        if day.isoformat() == reference["date"] and Decimal(str(reference["amount"])) == Decimal(str(closing_balance)):
            return day.isoformat()
    except (InvalidOperation, KeyError, TypeError, ValueError):
        # A missing or malformed legacy observation cannot supply a date.
        return None
    return None


def statement_export_options(review, closing_balance):
    from app.application.statement_period_history import statement_period_from_parts

    parts = review.get("document_parts")
    metrics = review.get("pdf_processing_metrics")
    options = {"closing_date": _closing_date(review, closing_balance)}
    if (metrics or {}).get("selected_parser") == ITAU_NATIVE_MONTHLY_PARSER:
        options["posting_columns_verified"] = True
    if review.get("file_type") == "pdf" and not statement_scopes(parts) and review.get("ofx_account_type") != "credit_card":
        identity, conflicts = common_identity(review.get("ofx_evidence"))
        if conflicts:
            options["bank_conflict"] = True
        if identity.get("account_type") == "SAVINGS":
            options["savings"] = True
    blocks = pdf_export_blocks(review)
    if blocks is not None:
        options["pdf_blocks"] = blocks
    if review.get("source_descriptions"):
        options["source_descriptions"] = review["source_descriptions"]
    if review.get("_review_balance_source"):
        options["reviewed_balances"] = {
            "opening": review.get("convert_opening_balance"),
            "closing": review.get("convert_closing_balance"),
            "calculated": (review.get("statement_balance_check") or {}).get("expected_balance"),
        }
    for part in parts or []:
        if "opening_origin" in part and part.get("balance_controls"):
            return {**options, "grouped_statement": part}
    period = statement_period_from_parts(parts) if blocks is None and (metrics or {}).get('statement_no_activity') else None
    return {**options, "statement_period": period} if period else options


class ExportArtifactService:
    def __init__(self, *, now_provider: Callable[[], datetime] | None = None):
        self.now_provider = now_provider

    def write_analysis_report_workbook(
        self,
        output_path: Path,
        *,
        report_rows: list[TransactionRow],
        snapshot: AnalysisData,
    ) -> None:
        if not workbook_text_supported(report_rows):
            output_path.unlink(missing_ok=True)
            return
        if snapshot.financial_document is not None:
            write_financial_workbook(output_path, snapshot.financial_document)
            return
        scopes = statement_scopes(snapshot.document_parts)
        if scopes or any(row.statement_account for row in report_rows):
            from app.application.statement_account_export import write_account_workbook

            write_account_workbook(output_path, report_rows, format_sheet=self._format_sheet,
                                   format_date=self._format_convert_date, report=True, scopes=scopes)
            return
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Transacoes"
        has_document = any(row.document_number is not None for row in self._active_rows(report_rows))
        sheet.append(["date", "description", "amount", "category", "reconciliation_status"] + (["document_number"] if has_document else []))
        for item in self._active_rows(report_rows):
            sheet.append([item.date, item.description, item.amount, item.category, item.reconciliation_status])
            if has_document:
                self._write_document_cell(sheet, item.document_number, 6)
        self._format_sheet(sheet)
        self._add_conciliacao_sheet(workbook, snapshot)
        workbook.save(output_path)

    def write_convert_artifacts(
        self,
        output_dir: Path,
        *,
        report_rows: list[TransactionRow],
        ofx_account_type: str | None = None,
        layout_inference_name: str | None = None,
        opening_balance: float | None = None,
        closing_balance: float | None = None,
        closing_date: str | None = None,
        bank_branch: str | None = None,
        account_number: str | None = None,
        bank_code: str | None = None,
        financial_document: dict | None = None,
        balance_bounds_unavailable: bool = False,
        statement_accounts: list[dict[str, object]] | None = None,
        allow_layout_bank_fallback: bool = True,
        bank_conflict: bool = False,
        savings: bool = False,
        statement_period: dict[str, str] | None = None,
        grouped_statement: dict | None = None,
        pdf_blocks: dict | None = None,
        reviewed_balances: dict | None = None,
        source_descriptions: dict[str, str] | None = None,
        posting_columns_verified: bool = False,
    ) -> str | None:
        generated_at = self.now_provider() if self.now_provider else None
        if financial_document is not None:
            return write_financial_artifacts(
                output_dir, financial_document, generated_at=generated_at, bank_code=bank_code,
                bank_branch=bank_branch, account_number=account_number, workbook_rows=report_rows,
            )
        active_rows = self._active_rows(report_rows)
        if statement_accounts or any(row.statement_account for row in report_rows):
            from app.application.statement_account_export import write_account_artifacts

            return write_account_artifacts(
                output_dir, report_rows, format_sheet=self._format_sheet, layout_name=layout_inference_name,
                format_date=self._format_convert_date, scopes=statement_accounts, generated_at=generated_at,
                source_descriptions=source_descriptions, pdf_blocks=pdf_blocks,
            )
        ofx_rows = [item for item in active_rows if posting_columns_verified or not self._is_opening_balance_row(item)]
        normalized_transactions = [
            NormalizedTransaction(
                date=item.date,
                description=export_description(item, source_descriptions),
                amount=item.amount,
                type="inflow" if item.amount >= 0 else "outflow",
                document_number=item.document_number,
                document_reference_type=item.document_reference_type,
            )
            for item in ofx_rows
        ]

        resolved_bank_code = bank_code if bank_code and not bank_code.isdigit() else resolve_bank_code(
            bank_code_override=bank_code,
            layout_inference_name=layout_inference_name if allow_layout_bank_fallback else None,
        )
        projection = ({"blocks": pdf_blocks, "row_ids": [row.transaction_id for row in ofx_rows]}
                      if pdf_blocks is not None else {"currency": WISE_CURRENCIES.get(layout_inference_name),
                                                      "statement_period": statement_period})
        issue = write_ofx_file(
            output_dir, build_pdf_statement if pdf_blocks is not None else build_ofx_statement, normalized_transactions,
            generated_at=generated_at,
            account_type="savings" if savings else ofx_account_type,
            bank_conflict=bank_conflict,
            closing_balance=closing_balance,
            closing_date=closing_date,
            bank_branch=bank_branch,
            account_number=account_number,
            bank_id=resolved_bank_code,
            **projection,
        )

        csv_buffer = StringIO()
        writer = csv.writer(csv_buffer)
        has_document = any(row.document_number is not None for row in active_rows)
        writer.writerow(["date", "description", "amount", "category", "reconciliation_status"]
                        + (["document_number"] if has_document else []))
        for item in active_rows:
            writer.writerow([safe_csv_value(value) for value in
                            [item.date, item.description, item.amount, item.category, item.reconciliation_status]
                            + ([item.document_number] if has_document else [])])
        (output_dir / "converted.csv").write_text(csv_buffer.getvalue(), encoding="utf-8", newline="")
        if not workbook_text_supported(active_rows):
            (output_dir / "converted.xlsx").unlink(missing_ok=True)
            return issue

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Conversao"
        sheet.append(["Data", "Historico", "Credito", "Debito", "Saldo"] + (["Documento"] if has_document else []))
        for item in active_rows:
            amount = float(item.amount)
            credit = round(amount, 2) if amount > 0 else None
            debit = round(abs(amount), 2) if amount < 0 else None
            sheet.append([self._format_convert_date(item.date), item.description, credit, debit, item.running_balance])
            if has_document:
                self._write_document_cell(sheet, item.document_number, 6)
        self._format_sheet(sheet)

        opening_balance_value, closing_balance_value = self._resolve_balance_bounds(
            active_rows,
            opening_balance_hint=opening_balance,
            closing_balance_hint=closing_balance,
        )
        if balance_bounds_unavailable or grouped_statement or reviewed_balances:
            opening_balance_value = self._coerce_balance_value(opening_balance)
            closing_balance_value = self._coerce_balance_value(closing_balance)
        summary_sheet = workbook.create_sheet(title="Resumo")
        summary_sheet.append(["Campo", "Valor"])
        if layout_inference_name == "accounts_payable_native_columns_v1":
            summary_sheet.append(["Documento", "Relatório de contas a pagar; não é um extrato bancário"])
            summary_sheet.append(["Datas", "Pagos: pagamento. Pendentes e parciais: vencimento."])
            summary_sheet.append(["Valores", "Total de cada conta, incluindo pendentes e parciais identificados no histórico."])
            summary_sheet.append(["Saldo bancário", "Não informado pelo documento"])
        elif grouped_statement:
            original = {c["kind"]: float(c["amount"]) for c in grouped_statement["balance_controls"]
                        if c["nature"] == "ledger"}
            inferred = grouped_statement["opening_origin"] == "inferred"
            if reviewed_balances and reviewed_balances["opening"] is not None:
                summary_sheet.append(["Saldo anterior revisado", opening_balance_value])
                if "opening" in original:
                    summary_sheet.append(["Saldo anterior informado no PDF", original["opening"]])
            else:
                summary_sheet.append(["Saldo anterior inferido" if inferred else "Saldo anterior", opening_balance_value])
            summary_sheet.append(["Saldo final informado no PDF", original.get("closing")])
            summary_sheet.append(["Saldo final calculado na conversão", grouped_statement.get("calculated_closing_balance")])
            if closing_balance_value is not None and (
                    closing_balance_value != original.get("closing") or reviewed_balances and reviewed_balances["closing"] is not None):
                summary_sheet.append(["Saldo final revisado", closing_balance_value])
        elif reviewed_balances:
            manual_open = reviewed_balances["opening"] is not None
            manual_close = reviewed_balances["closing"] is not None
            summary_sheet.append(["Saldo anterior revisado" if manual_open else "Saldo anterior", opening_balance_value])
            summary_sheet.append(["Saldo final revisado" if manual_close else "Saldo final", closing_balance_value])
            if reviewed_balances["calculated"] is not None:
                summary_sheet.append(["Saldo final calculado na conversão", reviewed_balances["calculated"]])
        else:
            summary_sheet.append(["Saldo anterior", opening_balance_value])
            summary_sheet.append(["Saldo final", closing_balance_value])
        self._format_sheet(summary_sheet)
        workbook.save(output_dir / "converted.xlsx")
        return issue

    def _active_rows(self, rows: list[TransactionRow]) -> list[TransactionRow]:
        return [item for item in rows if not item.is_deleted]

    @staticmethod
    def _write_document_cell(sheet, value: str | None, column: int) -> None:
        cell = sheet.cell(row=sheet.max_row, column=column, value=value)
        cell.data_type = "s"
        cell.number_format = "@"

    def _format_sheet(self, sheet) -> None:
        force_text_cells(sheet)
        if sheet.max_row >= 1 and sheet.max_column >= 1:
            sheet.freeze_panes = "A2"
            sheet.auto_filter.ref = sheet.dimensions

        for column_index in range(1, sheet.max_column + 1):
            column_letter = get_column_letter(column_index)
            max_len = 0
            for row_index in range(1, sheet.max_row + 1):
                cell_value = sheet.cell(row=row_index, column=column_index).value
                max_len = max(max_len, len(str(cell_value)) if cell_value is not None else 0)
            sheet.column_dimensions[column_letter].width = min(max(max_len + 2, 12), 80)

    def _add_conciliacao_sheet(self, workbook: Workbook, data: AnalysisData) -> None:
        sheet = workbook.create_sheet(title="Conciliacao")
        sheet.append(["metric", "value"])
        sheet.append(["matched_groups", data.matched_groups])
        sheet.append(["reversed_entries", data.reversed_entries])
        sheet.append(["potential_duplicates", data.potential_duplicates])
        sheet.append([])
        sheet.append(["date", "description", "amount", "category", "reconciliation_status"])
        for item in data.preview_transactions:
            if item.reconciliation_status != "unmatched":
                sheet.append([item.date, item.description, item.amount, item.category, item.reconciliation_status])

        if sheet.max_row == 6:
            sheet.append(["-", "No reconciled entries in preview", "", "", "unmatched"])

        self._format_sheet(sheet)

    def _format_convert_date(self, value: str) -> str:
        raw = str(value or "").strip()
        if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
            year, month, day = raw.split("-")
            if year.isdigit() and month.isdigit() and day.isdigit():
                return f"{day}-{month}-{year}"
        return raw

    def _resolve_balance_bounds(
        self,
        rows: list[TransactionRow],
        *,
        opening_balance_hint: float | str | None = None,
        closing_balance_hint: float | str | None = None,
    ) -> tuple[float | None, float | None]:
        opening_balance = self._coerce_balance_value(opening_balance_hint)
        if opening_balance is None:
            for item in rows:
                if self._is_opening_balance_row(item):
                    opening_balance = round(float(item.amount), 2)
                    break
            if opening_balance is None:
                opening_balance = opening_from_posting(rows)

        manual_closing_balance = self._coerce_balance_value(closing_balance_hint)
        if manual_closing_balance is not None:
            return opening_balance, manual_closing_balance

        last_balance_index: int | None = None
        closing_balance: float | None = None
        for index, item in enumerate(rows):
            if item.running_balance is None:
                continue
            last_balance_index = index
            closing_balance = round(float(item.running_balance), 2)
        if closing_balance is not None and last_balance_index is not None:
            trailing_amount = sum(float(item.amount) for item in rows[last_balance_index + 1 :])
            return opening_balance, round(closing_balance + trailing_amount, 2)

        if opening_balance is not None:
            transaction_amounts = sum(float(item.amount) for item in rows if not self._is_opening_balance_row(item))
            return opening_balance, round(opening_balance + transaction_amounts, 2)

        return None, None

    def _coerce_balance_value(self, value: float | str | None) -> float | None:
        if value is None or value == "":
            return None
        try:
            return round(float(value), 2)
        except (TypeError, ValueError):
            return None

    def _is_opening_balance_row(self, row: TransactionRow) -> bool:
        normalized = " ".join(str(row.description or "").strip().upper().split())
        return normalized in {"SALDO ANTERIOR", "SALDO INICIAL"}
