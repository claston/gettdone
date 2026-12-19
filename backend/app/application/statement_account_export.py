"""Preserve account scopes through reconciliation, editing and all export formats."""

import csv
import re
from collections import OrderedDict
from decimal import Decimal
from io import StringIO

from openpyxl import Workbook

from app.application.errors import InvalidFileContentError
from app.application.models import NormalizedTransaction
from app.application.ofx_text import ExportTextError, export_description, write_ofx_file
from app.application.ofx_writer import build_ofx_document, build_statement_response, published_fit_ids, published_scope
from app.application.reconciliation import ReconciliationResult
from app.application.spreadsheet_safety import safe_csv_value, workbook_text_supported
from app.application.statement_currency import declared_units


def reconcile_account_rows(transactions, scopes, reconcile):
    if len(scopes) != len(transactions) or any(not scope or not scope.get("account_id") for scope in scopes):
        raise InvalidFileContentError("Há lançamentos sem associação inequívoca à conta de origem.")
    groups = OrderedDict()
    for index, scope in enumerate(scopes):
        groups.setdefault(scope["account_id"], []).append(index)
    statuses, matched, reversed_count, duplicates = ["unmatched"] * len(transactions), 0, 0, 0
    for indices in groups.values():
        result = reconcile([transactions[i] for i in indices])
        for i, status in zip(indices, result.statuses, strict=True):
            statuses[i] = status
        matched += result.matched_groups
        reversed_count += result.reversed_entries
        duplicates += result.potential_duplicates
    return ReconciliationResult(statuses, matched, reversed_count, duplicates)


def statement_currency(content):
    from app.application.parsers.pdf.layout_specific.wise import WISE_CURRENCIES

    units = set(declared_units(content).values())
    units.discard(None)
    if len(units) == 1:
        return units.pop()
    if content.get("file_type") == "ofx":
        scopes = statement_scopes(content.get("document_parts"))
        if scopes and scopes[0].get("currency"):
            return scopes[0]["currency"]
    return WISE_CURRENCIES.get(content.get("layout_inference_name"), "BRL")


def statement_scopes(parts):
    return [dict(part["statement_account"]) for part in parts or [] if isinstance(part.get("statement_account"), dict)]


def block_scope(scope):
    # Only the account and its observations are common to a statement.
    # The posting's bank references never transfer to a new manual row.
    return {k: v for k, v in scope.items() if k != "ofx_source"}


def account_groups(rows, scopes=None):
    groups = OrderedDict((scope["block_id"], (dict(scope), [])) for scope in scopes or [])
    if scopes and len(groups) != len(scopes):
        raise InvalidFileContentError("Não foi possível distinguir os períodos das contas no extrato.")
    for row in rows:
        scope = row.statement_account
        if scope and scope.get("ofx_native"):
            scope = block_scope(scope)
            if scopes and (scope.get("block_id") not in groups or groups[scope["block_id"]][0] != scope):
                raise InvalidFileContentError("A conta do lançamento não corresponde ao extrato de origem.")
        elif not scope or any(not scope.get(key) for key in ("account_id", "block_id", "bank_code", "bank_branch", "account_number")):
            raise InvalidFileContentError("Um lançamento está sem sua conta de origem; a exportação foi interrompida.")
        key = scope["block_id"]
        if scopes and key not in groups:
            raise InvalidFileContentError("O lançamento não pertence a nenhuma das contas do extrato.")
        if key in groups and not groups[key][1]:
            original = groups[key][0]
            # Legacy reviews can lower eligibility on the rows. They cannot
            # replace the block's identity, period or observed controls.
            bound = ("account_id", "bank_code", "bank_branch", "account_number", "account_type", "currency",
                     "period_start", "period_end", "opening_balance", "closing_balance", "closing_date")
            if any(original.get(field) != scope.get(field) for field in bound):
                raise InvalidFileContentError("A conta do lançamento não corresponde ao bloco de origem.")
            groups[key] = (scope, [])
        if key in groups and groups[key][0] != scope:
            raise InvalidFileContentError("Há identidades ou controles conflitantes para o mesmo bloco de conta.")
        groups.setdefault(key, (scope, []))[1].append(row)
    return groups


def assert_account_overrides(rows, *, opening_balance=None, closing_balance=None, bank_branch=None, account_number=None, bank_code=None,
                             statement_accounts=None):
    scopes = [r.statement_account for r in rows if r.statement_account] or statement_accounts or []
    if scopes and (opening_balance is not None or closing_balance is not None or str(bank_branch or "").strip()
                   or str(account_number or "").strip()
                   or str(bank_code or "").strip() and any(str(s["bank_code"]) != str(bank_code).strip() for s in scopes)):
        if scopes[0].get("ofx_native"):
            raise InvalidFileContentError(
                "O ajuste substituiria os dados do extrato de origem. Baixe o OFX sem alterar a conta ou o saldo."
            )
        raise InvalidFileContentError("Este PDF contém várias contas. Um saldo ou uma conta únicos não podem substituir suas origens.")


def account_ledger_balance(scope, rows):
    opening, closing = scope.get("opening_balance"), scope.get("closing_balance")
    if not scope.get("controls_validated") or opening is None or closing is None:
        return None
    if review := scope.get("account_review"):
        return closing if review.get("ledger_eligible") else None
    active = [r for r in rows if not r.is_deleted]
    if any(not scope["period_start"] <= r.date <= scope["period_end"] for r in active):
        return None
    calculated = Decimal(str(opening)) + sum((Decimal(str(r.amount)) for r in active), Decimal(0))
    return closing if calculated == Decimal(str(closing)) else None


def refresh_edited_account_rows(preview_rows, report_rows, block_ids):
    for rows in (preview_rows, report_rows):
        running = {}
        for row in rows:
            scope = row.statement_account
            if not scope or scope.get("block_id") not in block_ids:
                continue
            row.statement_account = {**scope, "controls_validated": False}
            row.warning_types = list(dict.fromkeys([*row.warning_types, "manual_review_recommended", "statement_account_edited"]))
            key = scope.get("block_id")
            if key not in running:
                # Older reviews can identify an account without independent
                # statement blocks. Never combine their balances under a fake block.
                running[key] = Decimal(str(scope["opening_balance"])) if key and scope.get("opening_balance") is not None else None
            if not row.is_deleted and running[key] is not None:
                running[key] += Decimal(str(row.amount))
            row.running_balance = float(running[key]) if running[key] is not None else None


def _account_columns(row):
    scope = row.statement_account
    values = [scope["bank_code"], scope["bank_branch"], scope["account_number"], scope["block_id"], row.source_page]
    if scope.get("ofx_native"):
        source = scope.get("ofx_source") or {}
        values.extend([scope["currency"], scope["ofx_kind"], scope["account_type"], scope["account_key"],
                       scope.get("fid"), source.get("fitid"), source.get("original_currency"), source.get("currate"),
                       source.get("name"), source.get("memo"), source.get("checknum"), source.get("refnum")])
    return values


def write_account_workbook(path, rows, *, format_sheet, format_date, report=False, scopes=None):
    groups = account_groups(rows, scopes)
    native = any(scope.get("ofx_native") for scope, _ in groups.values())
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Transacoes" if report else "Conversao"
    has_document = any(row.document_number is not None for row in rows if not row.is_deleted)
    sheet.append((["date", "description", "amount", "category", "reconciliation_status"] if report
                  else ["Data", "Histórico", "Crédito", "Débito", "Saldo"])
                 + ["Banco", "Agência", "Conta", "Bloco", "Página de origem"]
                 + (["Moeda", "Origem", "Tipo de conta", "Chave da conta", "Instituição", "FITID de origem",
                     "Moeda original", "Taxa informada", "Nome de origem", "Histórico de origem",
                     "Cheque de origem", "Referência de origem"] if native else [])
                 + (["Documento"] if has_document else []))
    for row in rows:
        if row.is_deleted:
            continue
        fields = ([row.date, row.description, row.amount, row.category, row.reconciliation_status] if report
                  else [format_date(row.date), row.description, row.amount if row.amount > 0 else None,
                        abs(row.amount) if row.amount < 0 else None, row.running_balance])
        sheet.append(fields + _account_columns(row))
        if has_document:
            cell = sheet.cell(sheet.max_row, sheet.max_column, row.document_number)
            cell.data_type = "s"
            cell.number_format = "@"
    summary = workbook.create_sheet("Resumo")
    reviewed_pdf = any(scope.get("account_review") for scope, _ in groups.values())
    extra = []
    if native:
        extra = ["Moeda", "Data do saldo contábil", "Saldo disponível de origem", "Data do saldo disponível",
                 "Líquido original", "Líquido revisado", "Variação líquida"]
    elif reviewed_pdf:
        extra = ["Saldo final calculado", "Diferença (impresso menos calculado)", "Variação líquida"]
    summary.append(["Banco", "Agência", "Conta", "Bloco", "Início", "Fim", "Saldo anterior",
                    "Saldo contábil de origem" if native else "Saldo final impresso", "Conferência"] + extra)
    for scope, block_rows in groups.values():
        available = scope.get("available_balance") or {}
        review = scope.get("ofx_review") or scope.get("account_review") or {}
        verified = not review and account_ledger_balance(scope, block_rows) is not None
        status = "Conciliado por conta" if verified else "Revisão necessária"
        if not native and (review.get("outside_start") or review.get("outside_end")):
            status = "Há data fora do período original. Confira os lançamentos."
        if native:
            status = "Sem conferência independente"
            if review.get("net_change"):
                status = "O líquido revisado diverge do original. Confira os lançamentos."
            elif scope.get("edited"):
                status = "Lançamentos alterados. Confira o extrato original."
            if review.get("outside_start") or review.get("outside_end"):
                status += " Há data fora do período original."
        values = []
        if native:
            values = [scope["currency"], scope["ledger_asof"], available.get("amount"), available.get("asof"),
                      review.get("original_net"), review.get("reviewed_net"), review.get("net_change")]
        elif reviewed_pdf:
            values = [review.get("calculated_closing_balance"), review.get("difference"), review.get("net_change")]
        summary.append([scope["bank_code"], scope["bank_branch"], scope["account_number"], scope["block_id"],
                        scope["period_start"], scope["period_end"], scope.get("opening_balance"), scope.get("closing_balance"),
                        status] + values)
    for current in workbook:
        format_sheet(current)
    workbook.save(path)


def _account_statement(rows, scopes, layout_name, generated_at, source_descriptions, pdf_blocks):
    from app.application.parsers.pdf.layout_specific.santander_ocr import SANTANDER_OCR_LAYOUT

    groups = account_groups(rows, scopes)
    account_transactions = OrderedDict()
    owners = {}
    blocks = []
    for scope, block_rows in groups.values():
        transactions = [NormalizedTransaction(r.date, export_description(r, source_descriptions), r.amount,
                                              "inflow" if r.amount >= 0 else "outflow",
                                              document_number=r.document_number, document_reference_type=r.document_reference_type,
                                              statement_account=r.statement_account)
                        for r in block_rows if not r.is_deleted]
        native = scope.get("ofx_native")
        card = scope.get("ofx_kind") == "CCACCTFROM"
        export_scope = scope if native else None
        block = (pdf_blocks or {}).get(scope["block_id"])
        currency = block.currency if block else scope.get("currency")
        # Historical local single-account exports join a numeric check digit.
        # Never normalize opaque IDs or coalesce two native statement blocks.
        if (native and len(groups) == 1 and not card and not scope.get("account_type")
                and not scope.get("account_key") and not scope.get("currency")
                and re.fullmatch(r"\d+-\d", scope.get("account_number") or "")):
            export_scope = dict(scope, account_number=scope["account_number"].replace("-", ""))
        account = published_scope(native_scope=export_scope, bank_id=scope["bank_code"], bank_branch=scope["bank_branch"],
                                  account_number=scope["account_number"], currency=currency, card=card,
                                  account_type=str(scope.get("account_type") or "").lower())
        if not native and owners.setdefault(account, scope["account_id"]) != scope["account_id"]:
            raise ExportTextError(
                "Duas contas ficariam com a mesma identificação no OFX. Confira os lançamentos por conta no CSV."
            )
        blocks.append((scope, block_rows, transactions, export_scope, account, block))
        account_transactions.setdefault(account, []).extend(transactions)
    fit_ids = {key: iter(published_fit_ids(rows_for_account, key))
               for key, rows_for_account in account_transactions.items()}
    responses = []
    for scope, block_rows, transactions, export_scope, account, block in blocks:
        balance = account_ledger_balance(scope, block_rows)
        # Santander's native and OCR block readers require a dated SALDO EM
        # row matching this boundary. Other scopes cannot imply that contract.
        closing_date = scope.get("closing_date")
        if closing_date is None and layout_name == SANTANDER_OCR_LAYOUT and balance is not None:
            closing_date = scope["period_end"]
        card = account.ofx_kind == "CCACCTFROM"
        statement = build_statement_response(
            transactions, bank_id=scope["bank_code"], bank_branch=scope["bank_branch"],
            account_number=scope["account_number"], closing_balance=balance, closing_date=closing_date,
            currency=account.currency, statement_period=block.period if block else None,
            account_type="credit_card" if card else account.account_type,
            native_scope=export_scope, fit_ids=[next(fit_ids[account]) for _ in transactions],
        )
        responses.append(statement)
    return build_ofx_document(responses, generated_at=generated_at)


def write_account_artifacts(output_dir, rows, *, format_sheet, format_date, scopes=None, layout_name=None, generated_at=None,
                            source_descriptions=None, pdf_blocks=None):
    issue = write_ofx_file(output_dir, _account_statement, rows, scopes, layout_name, generated_at, source_descriptions, pdf_blocks)
    native = any(scope.get("ofx_native") for scope, _ in account_groups(rows, scopes).values())
    buffer = StringIO()
    writer = csv.writer(buffer)
    has_document = any(row.document_number is not None for row in rows if not row.is_deleted)
    writer.writerow(["date", "description", "amount", "category", "reconciliation_status",
                     "bank_code", "bank_branch", "account_number", "statement_block", "source_page"]
                    + (["currency", "account_origin", "account_type", "account_key", "institution_id", "source_fitid",
                        "original_currency", "currency_rate", "source_name", "source_memo", "source_checknum",
                        "source_refnum"] if native else [])
                    + (["document_number"] if has_document else []))
    for row in rows:
        if not row.is_deleted:
            writer.writerow([safe_csv_value(value) for value in
                            [row.date, row.description, row.amount, row.category, row.reconciliation_status] + _account_columns(row)
                            + ([row.document_number] if has_document else [])])
    (output_dir / "converted.csv").write_text(buffer.getvalue(), encoding="utf-8", newline="")
    if not workbook_text_supported(rows):
        (output_dir / "converted.xlsx").unlink(missing_ok=True)
        return issue
    write_account_workbook(output_dir / "converted.xlsx", rows, format_sheet=format_sheet, format_date=format_date, scopes=scopes)
    return issue
