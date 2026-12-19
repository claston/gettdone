import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import NamedTuple
from unicodedata import normalize

from app.application.bank_association import identifier
from app.application.errors import InvalidFileContentError
from app.application.models import NormalizedTransaction
from app.application.normalization.money import money_float
from app.application.ofx_identity import FitIdScope, build_fit_id_sequence, transaction_key
from app.application.ofx_text import DOCUMENT_SEPARATOR, ExportTextError, project_text
from app.application.statement_currency import CURRENCIES


def _posted_amount(transaction: NormalizedTransaction) -> str:
    return f"{money_float(transaction.amount):.2f}"


def published_fit_ids(transactions: list[NormalizedTransaction], account: FitIdScope) -> list[str]:
    # Use the same checked TRNAMT projection for identity and publication.
    return build_fit_id_sequence(transaction_key(row, account, posted_amount=_posted_amount(row)) for row in transactions)


def _account_field(value, label, limit):
    try:
        return project_text(value, label, limit)
    except ExportTextError as exc:
        raise ExportTextError(
            f"O OFX não permite representar o campo de {label} como informado. "
            "Confira a identificação no extrato. Os lançamentos continuam disponíveis em CSV."
        ) from exc


def published_scope(*, native_scope, bank_id, bank_branch, account_number, currency, card, account_type=None):
    if native_scope is not None:
        return FitIdScope.from_native(native_scope)
    number = _account_field(identifier(account_number) or "000000", "conta", 22)
    currency = currency if currency in CURRENCIES else None
    if card:
        return FitIdScope("CCACCTFROM", account_number=number, currency=currency)
    return FitIdScope("BANKACCTFROM", _account_field(bank_id or "000", "banco", 9),
                      _account_field(identifier(bank_branch) or "0001", "agência", 22), number,
                      "SAVINGS" if account_type == "savings" else "CHECKING", currency=currency)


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
    bank_conflict: bool = False,
    ledger_zone: str | None = None,
    available_balance: tuple[float, str] | None = None,
) -> str:
    if bank_conflict:
        raise ExportTextError(
            "O extrato contém dados de conta conflitantes. Confira a identificação no documento antes de importar. "
            "Você pode baixar os lançamentos em CSV."
        )
    response = build_statement_response(
        transactions, account_type=account_type, closing_balance=closing_balance, closing_date=closing_date,
        bank_branch=bank_branch, account_number=account_number, bank_id=bank_id, currency=currency,
        fit_ids=fit_ids, statement_period=statement_period, native_scope=native_scope, available_balance=available_balance,
        ledger_zone=ledger_zone,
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
    available_balance: tuple[float, str] | None = None,
    ledger_zone: str | None = None,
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
                              account_number=account_number, currency=currency, card=is_credit_card_statement,
                              account_type=normalized_account_type)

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
                f"          <ACCTID>{_escape_ofx_text(account.account_number)}",
                "        </CCACCTFROM>",
            ]
            if is_credit_card_statement
            else [
                "        <BANKACCTFROM>",
                f"          <BANKID>{_escape_ofx_text(account.bank_code)}",
                f"          <BRANCHID>{_escape_ofx_text(account.bank_branch)}",
                f"          <ACCTID>{_escape_ofx_text(account.account_number)}",
                f"          <ACCTTYPE>{account.account_type}",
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
    if not native_scope and statement_period:
        if not transactions and "basis" not in statement_period:
            # Existing callers supplying an empty OFX list already pass the
            # output boundaries. Only documentary civil dates need conversion.
            start, end = (datetime.fromisoformat(statement_period[key]) for key in ("start_date", "end_date"))
            if start > end:
                raise ValueError("Invalid statement period")
            lines.extend([f"          <DTSTART>{start:%Y%m%d}000000", f"          <DTEND>{end:%Y%m%d}000000"])
        else:
            lines.extend(_civil_window(statement_period, transactions))
    fit_ids = published_fit_ids(transactions, account) if fit_ids is None else fit_ids
    for transaction, fit_id in zip(transactions, fit_ids, strict=True):
        source = (transaction.statement_account or {}).get("ofx_source") or {}
        description = project_text(transaction.description, "histórico", 255, formatting=True)
        reference_lines, memo = _document_reference(transaction, description)
        posted = source.get("dtposted", "")
        if posted[:8] != transaction.date.replace("-", ""):
            posted = format_ofx_date(transaction.date)
        lines.extend(
            [
                "          <STMTTRN>",
                f"            <TRNTYPE>{_transaction_type_tag(transaction.type)}",
                f"            <DTPOSTED>{_escape_ofx_text(posted)}",
                f"            <TRNAMT>{_posted_amount(transaction)}",
                f"            <FITID>{_escape_ofx_text(fit_id)}",
                *reference_lines,
                *_name_lines(description, source),
                f"            <MEMO>{_escape_ofx_text(memo)}",
                *_transaction_currency_lines(source),
                "          </STMTTRN>",
            ]
        )

    lines.append("        </BANKTRANLIST>")
    lines.extend(_native_balance_lines(native_scope if complete_statement else None))
    asof = _resolve_ledger_asof(transactions, closing_date) if closing_balance is not None and not native_scope else None
    if asof and closing_date and ledger_zone:
        asof = _civil_midnight(date.fromisoformat(closing_date), ledger_zone)
    if asof:
        ledger_lines = [
            "        <LEDGERBAL>",
            f"          <BALAMT>{money_float(closing_balance):.2f}",
            f"          <DTASOF>{asof}",
            "        </LEDGERBAL>",
        ]
        lines.extend(ledger_lines)
    if available_balance and not native_scope:
        amount, day = available_balance
        lines.extend(["        <AVAILBAL>", f"          <BALAMT>{money_float(amount):.2f}",
                      f"          <DTASOF>{format_ofx_date(day)}", "        </AVAILBAL>"])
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


def _transaction_currency_lines(source):
    original = source.get("original_currency")
    symbol = original or source.get("explicit_currency")
    if not symbol:
        return []
    tag = "ORIGCURRENCY" if original else "CURRENCY"
    lines = [f"            <{tag}>"]
    if source.get("currate"):
        lines.append(f"              <CURRATE>{_escape_ofx_text(source['currate'])}")
    return [*lines, f"              <CURSYM>{_escape_ofx_text(symbol)}", f"            </{tag}>"]


def _name_lines(description, source):
    # A complementary payee is independent of the editable history (MEMO).
    name = source.get("name")
    if name and source.get("memo") and name != source["memo"] and not source.get("generic_document"):
        name = project_text(name, "nome", 32, formatting=True)
    elif len(description) <= 32:
        name = description
    else:
        return []  # The complete description fits in MEMO alone.
    return [f"            <NAME>{_escape_ofx_text(name)}"]


def _document_reference(transaction, description):
    source = (transaction.statement_account or {}).get("ofx_source") or {}
    lines = []
    if source.get("refnum") and source.get("checknum"):
        check = project_text(source["checknum"], "número do cheque", 12)
        lines.append(f"            <CHECKNUM>{_escape_ofx_text(check)}")
    document = transaction.document_number
    if not document:
        return lines, description
    if not transaction.document_reference_type and len(normalize("NFC", document)) > 12:
        # A generic document does not attest to uniqueness. The reader verifies
        # the complete prefix and occurrence against V2 before recovering it.
        if lines or DOCUMENT_SEPARATOR in document or (len(description) > 32 and DOCUMENT_SEPARATOR in description):
            raise ExportTextError(
                "O OFX não comporta o documento e o histórico completos. Confira o lançamento ou baixe o CSV ou XLSX."
            )
        return lines, project_text(f"{description}{DOCUMENT_SEPARATOR}{document}", "histórico com documento", 255)
    if transaction.document_reference_type == "REFNUM":
        tag, value = "REFNUM", project_text(document, "referência bancária", 32)
    else:
        tag, value = "CHECKNUM", project_text(document, "número do cheque ou documento", 12)
    return [*lines, f"            <{tag}>{_escape_ofx_text(value)}"], description


def _civil_window(period, transactions):
    """The printed last day is inclusive. OFX ends at the next local midnight."""
    try:
        start, end = (date.fromisoformat(period[k]) for k in ("start_date", "end_date"))
    except (ValueError, KeyError, TypeError):
        return []
    if (start > end or end == date.max or period.get("basis") != "document_metadata"
            or any(not start.isoformat() <= t.date <= end.isoformat() for t in transactions)):
        return []
    lines = []
    for tag, day, zone in (("DTSTART", start, period.get("start_zone")),
                           ("DTEND", end + timedelta(days=1), period.get("end_zone"))):
        value = _civil_midnight(day, zone)
        if not value:
            return []
        lines.append(f"          <{tag}>{value}")
    return lines


def _civil_midnight(day, zone):
    if not zone or zone == "GMT-03:00":
        return format_ofx_date(day.isoformat())
    match = re.fullmatch(r"GMT([+-])(\d{2}):(00|15|30|45)", zone)
    if not match or int(match[2]) > 14 or (match[2] == "14" and match[3] != "00"):
        return None
    hours = int(match[2]) + Decimal(match[3]) / 60
    offset = -hours if match[1] == "-" else hours
    return f"{day:%Y%m%d}000000[{offset}]"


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
        .strip(" \r\n\t")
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
