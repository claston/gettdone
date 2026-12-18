from datetime import datetime, timezone
from typing import NamedTuple

from app.application.errors import InvalidFileContentError
from app.application.models import NormalizedTransaction
from app.application.normalization.money import money_float
from app.application.ofx_identity import FitIdScope, build_fit_id_sequence, transaction_key


def _posted_amount(transaction: NormalizedTransaction) -> str:
    return f"{money_float(transaction.amount):.2f}"


def published_fit_ids(transactions: list[NormalizedTransaction], account: FitIdScope) -> list[str]:
    # Use the same checked TRNAMT projection for identity and publication.
    return build_fit_id_sequence(transaction_key(row, account, posted_amount=_posted_amount(row)) for row in transactions)


def published_scope(*, native_scope, bank_id, bank_branch, account_number, currency, card):
    if native_scope is not None:
        return FitIdScope.from_native(native_scope)
    number = _normalize_numeric_identifier(account_number, fallback="000000")
    currency = currency if currency in {"BRL", "USD"} else None
    if card:
        return FitIdScope("CCACCTFROM", account_number=number, currency=currency)
    return FitIdScope("BANKACCTFROM", _normalize_numeric_identifier(bank_id, fallback="000"),
                      _normalize_numeric_identifier(bank_branch, fallback="0001"), number, "CHECKING", currency=currency)


class StatementResponse(NamedTuple):
    card: bool
    institution: list[str]
    lines: list[str]


def build_ofx_statement(
    transactions: list[NormalizedTransaction],
    *,
    account_type: str | None = None,
    closing_balance: float | None = None,
    closing_date: str | None = None,
    bank_branch: str | None = None,
    account_number: str | None = None,
    bank_id: str | None = None,
    currency: str | None = None,
    fit_ids: list[str] | None = None,
    statement_period: dict[str, str] | None = None,
    native_scope: dict | None = None,
    generated_at: datetime | None = None,
) -> str:
    response = build_statement_response(
        transactions, account_type=account_type, closing_balance=closing_balance, closing_date=closing_date,
        bank_branch=bank_branch, account_number=account_number, bank_id=bank_id, currency=currency,
        fit_ids=fit_ids, statement_period=statement_period, native_scope=native_scope,
    )
    return build_ofx_document([response], generated_at=generated_at)


def _generation_time() -> datetime:
    return datetime.now(timezone.utc)


def _success_lines() -> list[str]:
    # OFX 1.0.2 section 3.1.4. Generation succeeded even if the statement needs review.
    return ["      <STATUS>", "        <CODE>0", "        <SEVERITY>INFO", "      </STATUS>"]


def build_ofx_document(responses: list[StatementResponse], *, generated_at: datetime | None = None) -> str:
    # One technical timestamp per document, independent of posting and balance dates.
    timestamp = (generated_at or _generation_time()).astimezone(timezone.utc)
    lines = [
        "OFXHEADER:100",
        "DATA:OFXSGML",
        "VERSION:102",
        "SECURITY:NONE",
        "ENCODING:USASCII",
        "CHARSET:1252",
        "COMPRESSION:NONE",
        "OLDFILEUID:NONE",
        "NEWFILEUID:NONE",
        "",
        "<OFX>",
        "  <SIGNONMSGSRSV1>",
        "    <SONRS>",
        *_success_lines(),
        f"      <DTSERVER>{timestamp:%Y%m%d%H%M%S}[0:GMT]",
        "      <LANGUAGE>POR",
        *responses[0].institution,
        "    </SONRS>",
        "  </SIGNONMSGSRSV1>",
    ]
    # OFXMAIN.DTD permits each set once, bank first. Preserve block order within each set.
    for card, name in ((False, "BANKMSGSRSV1"), (True, "CREDITCARDMSGSRSV1")):
        group = [response for response in responses if response.card == card]
        if group:
            lines.append(f"  <{name}>")
            for response in group:
                lines.extend(response.lines)
            lines.append(f"  </{name}>")
    lines.extend(["</OFX>", ""])
    return "\n".join(lines)


def build_statement_response(
    transactions: list[NormalizedTransaction],
    *,
    account_type: str | None = None,
    closing_balance: float | None = None,
    closing_date: str | None = None,
    bank_branch: str | None = None,
    account_number: str | None = None,
    bank_id: str | None = None,
    currency: str | None = None,
    fit_ids: list[str] | None = None,
    statement_period: dict[str, str] | None = None,
    native_scope: dict | None = None,
) -> StatementResponse:
    # This primitive writes one response. A caller with several source
    # blocks must use the document exporter, including for empty blocks.
    complete_statement = native_scope is not None
    if native_scope is None and any((row.statement_account or {}).get("ofx_native") for row in transactions):
        scopes = [row.statement_account or {} for row in transactions]
        if len({(s.get("account_id"), s.get("block_id")) for s in scopes}) != 1:
            raise InvalidFileContentError("Use a exportação por extrato para manter as contas e os períodos separados.")
        native_scope = scopes[0]  # A bare list cannot attest to completeness.
    if native_scope:
        from app.application.parsers.ofx_statements import CURRENCY_ERROR

        account_type = "credit_card" if native_scope["ofx_kind"] == "CCACCTFROM" else "bank"
        currency = native_scope["currency"]
        for row in transactions:
            scope = row.statement_account or {}
            source = scope.get("ofx_source") or {}
            if source.get("currency", currency) != currency or scope.get("currency") != currency:
                raise InvalidFileContentError(CURRENCY_ERROR)
            if any(scope.get(key) != native_scope.get(key) for key in ("block_id", "account_id")):
                raise InvalidFileContentError("A conta do lançamento não corresponde ao extrato de origem.")
    normalized_account_type = str(account_type or "").strip().lower()
    is_credit_card_statement = normalized_account_type in {"credit_card", "credit-card", "card", "cc"}
    prefix = "CC" if is_credit_card_statement else ""
    account = published_scope(native_scope=native_scope, bank_id=bank_id, bank_branch=bank_branch,
                              account_number=account_number, currency=currency, card=is_credit_card_statement)

    lines = [
        f"    <{prefix}STMTTRNRS>",
        # Section 3.2.3. This offline response has no client request ID to echo.
        "      <TRNUID>0",
        *_success_lines(),
        f"      <{prefix}STMTRS>",
        *([f"        <CURDEF>{_escape_ofx_text(currency)}"] if account.currency else []),
        *(
            _native_account_lines(native_scope) if native_scope else
            [
                "        <CCACCTFROM>",
                f"          <ACCTID>{account.account_number}",
                "        </CCACCTFROM>",
            ]
            if is_credit_card_statement
            else [
                "        <BANKACCTFROM>",
                f"          <BANKID>{account.bank_code}",
                f"          <BRANCHID>{account.bank_branch}",
                f"          <ACCTID>{account.account_number}",
                "          <ACCTTYPE>CHECKING",
                "        </BANKACCTFROM>",
            ]
        ),
        "        <BANKTRANLIST>",
    ]

    if complete_statement:
        review = native_scope.get("ofx_review") or {}
        for tag in ("DTSTART", "DTEND"):
            if review.get("outside_" + tag[2:].lower()):
                continue
            if value := native_scope.get(tag.lower()):
                lines.append(f"          <{tag}>{_escape_ofx_text(value)}")
    if not native_scope and not transactions and statement_period:
        start, end = (datetime.fromisoformat(statement_period[key]) for key in ('start_date', 'end_date'))
        if start > end:
            raise ValueError('Invalid statement period')
        period_end = end.strftime('%Y%m%d000000')
        lines.extend([f"          <DTSTART>{start.strftime('%Y%m%d000000')}", f'          <DTEND>{period_end}'])
    fit_ids = published_fit_ids(transactions, account) if fit_ids is None else fit_ids
    for transaction, fit_id in zip(transactions, fit_ids, strict=True):
        reference_lines, memo = _document_reference(transaction)
        source = (transaction.statement_account or {}).get("ofx_source") or {}
        posted = source.get("dtposted", "")
        if posted[:8] != transaction.date.replace("-", ""):
            posted = format_ofx_date(transaction.date)
        lines.extend(
            [
                "          <STMTTRN>",
                f"            <TRNTYPE>{_transaction_type_tag(transaction.type)}",
                f"            <DTPOSTED>{_escape_ofx_text(posted)}",
                f"            <TRNAMT>{_posted_amount(transaction)}",
                f"            <FITID>{fit_id}",
                *reference_lines,
                f"            <NAME>{_escape_ofx_text(transaction.description)}",
                f"            <MEMO>{_escape_ofx_text(memo)}",
                *_original_currency_lines(source),
                "          </STMTTRN>",
            ]
        )

    lines.append("        </BANKTRANLIST>")
    lines.extend(_native_balance_lines(native_scope if complete_statement else None))
    asof = _resolve_ledger_asof(transactions, closing_date) if closing_balance is not None and not native_scope else None
    if asof:
        ledger_lines = [
            "        <LEDGERBAL>",
            f"          <BALAMT>{money_float(closing_balance):.2f}",
            f"          <DTASOF>{asof}",
            "        </LEDGERBAL>",
        ]
        lines.extend(ledger_lines)
    lines.extend([f"      </{prefix}STMTRS>", f"    </{prefix}STMTTRNRS>"])
    return StatementResponse(is_credit_card_statement, _institution_lines(native_scope), lines)


def _institution_lines(scope):
    if not scope or not (scope.get("fid") or scope.get("org")):
        return []
    fields = [f"        <{k}>{_escape_ofx_text(scope[k.lower()])}" for k in ("ORG", "FID") if scope.get(k.lower())]
    return ["      <FI>", *fields, "      </FI>"]


def _native_account_lines(scope):
    kind = scope["ofx_kind"]
    if not kind:
        return []
    tags = (("BANKID", "bank_code"), ("BRANCHID", "bank_branch"), ("ACCTID", "account_number"),
            ("ACCTTYPE", "account_type"), ("ACCTKEY", "account_key"))
    return [f"        <{kind}>",
            *(f"          <{tag}>{_escape_ofx_text(scope[key])}" for tag, key in tags if scope.get(key)),
            f"        </{kind}>"]


def _native_balance_lines(scope):
    if not scope:
        return []
    available = scope.get("available_balance") or {}
    lines = []
    for tag, amount, asof in (("LEDGERBAL", scope["closing_balance"], scope["ledger_asof"]),
                              ("AVAILBAL", available.get("amount"), available.get("asof"))):
        if amount is not None and asof:
            lines.extend([f"        <{tag}>", f"          <BALAMT>{money_float(amount):.2f}",
                          f"          <DTASOF>{_escape_ofx_text(asof)}", f"        </{tag}>"])
    return lines


def _original_currency_lines(source):
    if not source or not source.get("original_currency"):
        return []
    lines = ["            <ORIGCURRENCY>"]
    if source.get("currate"):
        lines.append(f"              <CURRATE>{_escape_ofx_text(source['currate'])}")
    return [*lines, f"              <CURSYM>{_escape_ofx_text(source['original_currency'])}", "            </ORIGCURRENCY>"]


def _document_reference(transaction: NormalizedTransaction) -> tuple[list[str], str]:
    document = transaction.document_number
    if not document:
        return [], transaction.description
    # CHECKNUM also permits other reference numbers. A generic bank document
    # is not proof of uniqueness; only an explicit source REFNUM retains that role.
    tag = "REFNUM" if transaction.document_reference_type == "REFNUM" else "CHECKNUM"
    limit = 32 if tag == "REFNUM" else 12
    if len(document) <= limit and not any(ord(char) < 32 for char in document):
        return [f"            <{tag}>{_escape_ofx_text(document)}"], transaction.description
    # Preserve the complete reference rather than truncate it or invent a unique ID.
    return [], f"{transaction.description} | Documento: {document}"


def format_ofx_date(raw_date: str) -> str:
    parsed_date = datetime.strptime(raw_date[:10], "%Y-%m-%d")
    return parsed_date.strftime("%Y%m%d000000[-3:BRT]")


def _transaction_type_tag(raw_type: str) -> str:
    value = str(raw_type).strip().lower()
    if value == "inflow":
        return "CREDIT"
    return "DEBIT"


def _escape_ofx_text(raw_text: str) -> str:
    return (
        str(raw_text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .strip()
    )


def _resolve_ledger_asof(transactions: list[NormalizedTransaction], closing_date: str | None) -> str | None:
    # OFX 1.0.2 OFXBANK.DTD pairs BALAMT with DTASOF. Neither the
    # statement window nor file generation establishes the balance date.
    if closing_date:
        return format_ofx_date(closing_date)
    if transactions:
        # Compatibility reference only. Never store this as a printed date.
        return format_ofx_date(max(transaction.date for transaction in transactions))
    return None


def _normalize_numeric_identifier(value: str | None, *, fallback: str) -> str:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    return digits or fallback
