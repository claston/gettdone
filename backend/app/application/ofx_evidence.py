"""Passive REL-03.5 diagnosis over an authorized analysis snapshot.

No cache, storage access, FITID generation or dependency from publication.
Only the reader may supply documentary facts. Defaults describe existing
compatibility paths and never satisfy a missing field.
"""
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Literal

from app.application.bank_association import identifier
from app.application.errors import InvalidFileContentError
from app.application.export_artifact_service import _closing_date
from app.application.legacy_analysis_state import LegacyAnalysisState
from app.application.ofx_identity import FitIdScope
from app.application.ofx_text import ExportTextError, project_text
from app.application.parsers.ofx_statements import ofx_instant
from app.application.parsers.pdf.layout_specific.santander_ocr import SANTANDER_OCR_LAYOUT
from app.application.parsers.pdf.layout_specific.wise import WISE_CURRENCIES
from app.application.statement_account_export import account_groups, account_ledger_balance, statement_scopes
from app.application.statement_period_history import statement_period_from_parts

# SIX, ISO 4217 List One, 2026-09-17. Units with defined minor digits.
# Recognition alone does not validate a posting or permit rounding.
_CURRENCIES = frozenset("""
AED AFN ALL AMD AOA ARS AUD AWG AZN BAM BBD BDT BMD BND BOB BOV BRL BSD BTN BWP BYN BZD CAD CDF CHE CHF CHW CNY
COP COU CRC CUP CVE CZK DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GTQ GYD HKD HNL HTG HUF IDR ILS
INR IRR JMD KES KGS KHR KPW KYD KZT LAK LBP LKR LRD LSL MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MXV MYR
MZN NAD NGN NIO NOK NPR NZD PAB PEN PGK PHP PKR PLN QAR RON RSD RUB SAR SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP
STN SVC SYP SZL THB TJS TMT TOP TRY TTD TWD TZS UAH USD USN UYU UZS VED VES WST XAD XCD XCG YER ZAR ZMW ZWG
BHD IQD JOD KWD LYD OMR TND BIF CLP DJF GNF ISK JPY KMF KRW PYG RWF UGX UYI VND VUV XAF XOF XPF CLF UYW
""".split())
_LIMITS = {"bank_code": 9, "bank_branch": 22, "account_number": 22, "account_key": 22, "fid": 32, "org": 32}
_BANK_FIELDS = ("bank_code", "bank_branch", "account_type")
_CONTROLS = ("opening_balance", "closing_balance", "ledger_asof", "available_balance", "available_asof",
             "calculated_closing_balance")
_WINDOW = ("period_start", "period_end", "start_zone", "end_zone")


@dataclass(frozen=True)
class Evidence:
    value: str | float | None = None
    origin: Literal["document", "inferred", "manual", "unknown", "default"] = "unknown"
    source: str | None = None


@dataclass
class BlockDiagnosis:
    block_id: str
    row_ids: tuple[str, ...]
    fields: dict[str, Evidence] = field(default_factory=dict)
    original: dict[str, Evidence] = field(default_factory=dict)
    defaults: dict[str, Evidence] = field(default_factory=dict)
    postings: dict[str, dict[str, Evidence]] = field(default_factory=dict)
    ledger_eligible: bool = False
    missing: set[str] = field(default_factory=set)
    blocked: set[str] = field(default_factory=set)
    incomplete: set[str] = field(default_factory=set)
    warnings: set[str] = field(default_factory=set)

    @property
    def status(self):
        if self.blocked:
            return "blocked"
        if self.missing:
            return "confirmation_required"
        if self.incomplete:
            return "incomplete"
        return "ready"

    def record(self, key, value, source, origin="document"):
        if value is not None and value != "":
            self.fields[key] = Evidence(value, origin, source)

    def value(self, key):
        return self.fields[key].value


def _native(d, scope):
    for key in FitIdScope._fields:
        d.record(key, scope.get(key), "statement_account." + key)
    for side in ("start", "end"):
        raw = scope.get("dt" + side)
        d.record("period_" + side, raw, "DT" + side.upper())
        if raw and (zone := re.search(r"\[(.+)\]$", raw)):
            d.record(side + "_zone", zone[1], "DT" + side.upper())
    d.record("closing_balance", scope.get("closing_balance"), "LEDGERBAL.BALAMT")
    d.record("ledger_asof", scope.get("ledger_asof"), "LEDGERBAL.DTASOF")
    available = scope.get("available_balance") or {}
    d.record("available_balance", available.get("amount"), "AVAILBAL.BALAMT")
    d.record("available_asof", available.get("asof"), "AVAILBAL.DTASOF")
    d.ledger_eligible = d.value("closing_balance") is not None and bool(d.value("ledger_asof"))


def _pdf_controls(d, content, part, facts, rows, multiple):
    scope = part.get("statement_account")
    metrics = content.get("pdf_processing_metrics") or {}
    source = content.get("_review_balance_source") or {}
    calculated = (scope or {}).get("account_review") or part
    d.record("calculated_closing_balance", calculated.get("calculated_closing_balance"), "review", "inferred")
    if scope:
        for key in ("opening_balance", "closing_balance"):
            d.record(key, scope.get(key), "statement_account." + key)
        # Older edits could invalidate the rows while leaving the part untouched.
        d.ledger_eligible = (all(r.statement_account.get("controls_validated") for r in rows)
                             and account_ledger_balance(scope, rows) is not None)
        d.record("ledger_asof", scope.get("closing_date"), "statement_account.closing_date")
        if content.get("layout_inference_name") == SANTANDER_OCR_LAYOUT and d.ledger_eligible:
            d.record("ledger_asof", scope.get("period_end"), "santander.SALDO EM")
        return
    for kind in ("opening", "closing"):
        key = kind + "_balance"
        value = part.get(key) if multiple else source.get(kind, content.get(key))
        if kind == "opening" and (part.get("opening_origin") == "inferred"
                                  or not multiple and content.get("original_opening_inferred_from")):
            d.record(key, value, "opening_inferred_from", "inferred")
        elif facts.get(kind + "_observed") or multiple and facts.get("validated"):
            d.record(key, value, "reader." + key)
        elif value is not None:
            d.record(key, value, "analysis." + key, "inferred")
    if not multiple and content.get("original_closing_reference"):
        # Compare against the pre-edit value, never a coincidentally equal override.
        original = source.get("closing", content.get("closing_balance"))
        if source or content.get("convert_closing_balance") is None:
            day = _closing_date(dict(content, convert_closing_balance=None), original)
            if day:
                d.record("closing_balance", original, "original_closing_reference")
                d.record("ledger_asof", day, "original_closing_reference")
    d.record("ledger_asof", facts.get("ledger_date"), "reader.ledger_date")
    controls = defaultdict(list)
    for c in part.get("balance_controls", []):
        if c.get("origin") == "printed":
            controls[c.get("nature"), c.get("kind")].append(c)
    for matches in controls.values():
        if len(matches) != 1:
            d.warnings.add("ambiguous_control")
            continue
        control, = matches
        if control.get("nature") == "ledger" and control.get("kind") in {"opening", "closing"}:
            kind = control["kind"]
            d.record(kind + "_balance", float(control["amount"]), "balance_controls." + kind)
            if kind == "closing":
                d.record("ledger_asof", control.get("date"), "balance_controls.closing")
        elif control.get("nature") == "available" and control.get("kind") == "closing":
            d.record("available_balance", float(control["amount"]), "balance_controls.available")
            d.record("available_asof", control.get("date"), "balance_controls.available")
    rejected = (facts.get("rejected") or any("financial_validation_failed" in r.warning_types for r in rows)
                or "closing_origin" in part and part["closing_origin"] != "printed"
                and d.fields["closing_balance"].origin == "document")
    if rejected:
        d.warnings.add("rejected_control")
    allowed = facts.get("validated") if multiple else not metrics.get("balance_bounds_unavailable")
    d.ledger_eligible = bool(allowed and not rejected and d.fields["closing_balance"].origin == "document")


def _pdf(d, content, part, facts, rows, multiple):
    scope = part.get("statement_account") or {}
    header = facts.get("representation", "pdf") + ".header"
    for key in ("bank_code", "bank_branch", "account_number", "account_type"):
        if scope.get(key):
            d.record(key, scope[key], "statement_account." + key)
        elif facts.get(key):
            source = header
            if key == "bank_code" and facts.get("bank_code_source") == "footer":
                source = header.replace(".header", ".footer")
            d.record(key, facts[key], source)
        elif not multiple and not scope:
            d.record(key, content.get(key), "analysis." + key, "inferred")
    if scope and content.get("layout_inference_name") == SANTANDER_OCR_LAYOUT:
        d.record("account_type", "CHECKING", "santander.account_header")
    if d.value("account_type"):
        d.record("ofx_kind", "BANKACCTFROM", "account_type")
    elif content.get("ofx_account_type") == "credit_card":
        d.record("ofx_kind", "CCACCTFROM", "layout", "inferred")
    currencies = facts.get("currencies", [])
    if len(currencies) == 1:
        d.record("currency", currencies[0], header)
    elif currencies:
        d.blocked.add("currency_conflict")
    elif not multiple:
        d.record("currency", WISE_CURRENCIES.get(content.get("layout_inference_name")), "layout", "inferred")
    d.blocked.update(key + "_conflict" for key in facts.get("conflicts", []))
    period = statement_period_from_parts([part])
    if period:
        d.record("period_start", period["start_date"], "part.period")
        d.record("period_end", period["end_date"], "part.period")
    elif bounds := facts.get("period"):
        d.record("period_start", bounds[0], header)
        d.record("period_end", bounds[1], header)
    if zones := facts.get("zones"):
        d.record("start_zone", zones[0], "wise.period")
        d.record("end_zone", zones[1], "wise.period")
    _pdf_controls(d, content, part, facts, rows, multiple)


def _destination(d, content, multiple):
    d.original = d.fields.copy()
    if multiple:
        if any(content.get("convert_" + k) is not None for k in
               ("bank_code", "bank_branch", "account_number", "opening_balance", "closing_balance")):
            d.blocked.add("ambiguous_override")
        return
    for key in ("bank_code", "bank_branch", "account_number"):
        value = content.get("convert_" + key)
        if not value:
            continue
        if d.value(key) is not None and identifier(value) != identifier(d.value(key)):
            # Existing overrides cannot distinguish a correction from a move.
            d.blocked.add("destination_unconfirmed")
            d.ledger_eligible = False
            for old in _WINDOW + _CONTROLS:
                d.fields[old] = Evidence()
        d.record(key, value, "convert_" + key, "manual")
    for key in ("opening_balance", "closing_balance"):
        if (value := content.get("convert_" + key)) is not None:
            d.record(key, value, "convert_" + key, "manual")
            if key == "closing_balance":
                d.fields["ledger_asof"] = Evidence()
                d.ledger_eligible = "destination_unconfirmed" not in d.blocked


def _identity(d, *, native, multiple):
    card = d.value("ofx_kind") == "CCACCTFROM"
    required = {"account_number", "currency"}
    if not card:
        required.update(("bank_code", "account_type"))
    elif any(d.value(k) for k in _BANK_FIELDS):
        d.warnings.add("card_bank_fields")
    if d.value("fid") and not d.value("org"):
        d.warnings.add("fid_without_org")
    if card and multiple and not (d.value("fid") and d.value("org")):
        d.blocked.add("card_issuer_unconfirmed")
    d.missing.update(k for k in required if d.fields[k].origin not in {"document", "manual"})
    if currency := d.value("currency"):
        if currency not in _CURRENCIES:
            d.blocked.add("unknown_currency")
    else:
        d.defaults["currency"] = Evidence("BRL", "default", "statement_currency")
    if not native:
        for key, default in (("bank_code", "000"), ("bank_branch", "0001"),
                             ("account_number", "000000"), ("account_type", "CHECKING")):
            if not d.value(key) and (not card or key == "account_number"):
                d.defaults[key] = Evidence(default, "default", "published_scope")
    if not card and d.value("account_type") and d.value("account_type") not in {"CHECKING", "SAVINGS", "MONEYMRKT", "CREDITLINE"}:
        d.blocked.add("invalid_account_type")
    for key, limit in _LIMITS.items():
        if value := d.value(key):
            try:
                project_text(value, key, limit)
            except ExportTextError:
                d.blocked.add("unrepresentable_" + key)
    if re.search(r"[*•]|[Xx]{3,}", d.value("account_number") or ""):
        d.blocked.add("masked_account")


def _period(d, rows, native, review):
    start, end = d.value("period_start"), d.value("period_end")
    if not start or not end or review.get("outside_start") or review.get("outside_end"):
        d.incomplete.add("period")
        return
    if native:
        start, end = ofx_instant(start), ofx_instant(end)
        if start >= end:
            d.incomplete.add("period")
            return
        for row in rows:
            posted = (row.statement_account.get("ofx_source") or {}).get("dtposted")
            if posted and posted[:8] == row.date.replace("-", ""):
                try:
                    if not start <= ofx_instant(posted) < end:
                        d.warnings.add("posting_outside_period")
                except InvalidFileContentError:
                    d.warnings.add("unverified_posting_time")
        if d.value("ledger_asof") and ofx_instant(d.value("ledger_asof")) < start:
            d.warnings.add("earlier_ledger")
    elif start > end or any(not start <= row.date <= end for row in rows):
        d.incomplete.add("period")


def _postings(d, rows):
    for row in rows:
        source = (row.statement_account or {}).get("ofx_source") or {}
        if source:
            d.postings[row.transaction_id] = {
                k: Evidence(source[k], "document", "ofx_source." + k) if k in source else Evidence()
                for k in ("dtposted", "original_currency", "currate")
            }
        if source.get("currency") and source["currency"] != d.value("currency"):
            d.blocked.add("currency_conflict")
        if original := source.get("original_currency"):
            try:
                rate = Decimal(str(source.get("currate", "0")).replace(",", "."))
                valid = rate.is_finite() and rate > 0
            except InvalidOperation:
                valid = False
            if not valid or original not in _CURRENCIES:
                d.warnings.add("incomplete_original_currency")


def _isolation(blocks):
    projected = defaultdict(list)
    for d in blocks:
        key = FitIdScope.from_native({k: d.value(k) for k in FitIdScope._fields})
        if not key.org:
            key = key._replace(fid=None)
        if key.ofx_kind == "CCACCTFROM":
            key = key._replace(bank_code=None, bank_branch=None, account_type=None)
        projected[key].append(d)
    for group in projected.values():
        if len({tuple(d.original[k].value for k in FitIdScope._fields) for d in group}) > 1:
            for d in group:
                d.blocked.add("scope_collision")


def diagnose_ofx(content: dict, *, canonical_currency: str | None = None) -> list[BlockDiagnosis]:
    """Evaluate the current version, including empty blocks and deleted rows."""
    parts = [p for p in content.get("document_parts") or [] if p.get("included_in_statement")]
    parts = parts or [{"id": "statement-1"}]
    rows = LegacyAnalysisState()._parse_transaction_rows(content.get("report_transactions") or content.get("preview_transactions"))
    evidence = content.get("ofx_evidence") or {}
    facts = evidence.get("blocks", {}) if evidence.get("version") == 1 else {}
    scopes = statement_scopes(parts)
    multiple = len(parts) > 1
    ambiguous = not scopes and any(r.statement_account for r in rows)
    groups = defaultdict(list)
    if scopes:
        try:
            groups.update({k: items for k, (_, items) in account_groups(rows, scopes).items()})
            ambiguous = len(groups) != len(parts)
        except InvalidFileContentError:
            ambiguous = True
    elif multiple:
        owners = defaultdict(list)
        for part in parts:
            for row_id in facts.get(part["id"], {}).get("row_ids", []):
                owners[row_id].append(part["id"])
        for row in rows:
            if len(owners[row.transaction_id]) == 1:
                groups[owners[row.transaction_id][0]].append(row)
            elif not row.is_deleted:
                ambiguous = True
    else:
        groups[parts[0]["id"]] = rows

    result = []
    for part in parts:
        key = part["id"]
        scope = part.get("statement_account") or {}
        native = bool(scope.get("ofx_native"))
        active = [r for r in groups[key] if not r.is_deleted]
        d = BlockDiagnosis(key, tuple(r.transaction_id for r in active))
        d.fields = {k: Evidence() for k in FitIdScope._fields + _CONTROLS + _WINDOW}
        if native:
            _native(d, scope)
        elif content.get("file_type") == "pdf" and not content.get("financial_document"):
            _pdf(d, content, part, facts.get(key, {}), groups[key], multiple)
        _destination(d, content, multiple)
        _identity(d, native=native, multiple=multiple)
        if canonical_currency and d.value("currency") and d.value("currency") != canonical_currency:
            d.blocked.add("canonical_currency_conflict")
        if ambiguous:
            d.blocked.add("ambiguous_block")
            d.ledger_eligible = False
        if (content.get("pdf_processing_metrics") or {}).get("partial_statement"):
            d.warnings.add("partial_statement")
        if (content.get("export_errors") or {}).get("ofx"):
            d.blocked.add("existing_export_error")
        if content.get("financial_document") and "ofx" not in content["financial_document"]["export"]["available_formats"]:
            d.blocked.add("unsupported_document")
        review = scope.get("ofx_review") or scope.get("account_review") or {}
        if review.get("difference") or not multiple and (content.get("statement_balance_check") or {}).get("difference"):
            d.warnings.add("balance_difference")
        if review.get("net_change"):
            d.warnings.add("net_change")
        if not d.ledger_eligible:
            d.incomplete.add("ledger")
        elif not d.value("ledger_asof"):
            d.incomplete.add("ledger_date")
        _period(d, active, native, review)
        _postings(d, active)
        result.append(d)

    if multiple:
        _isolation(result)
        if len({d.value("currency") for d in result if d.value("currency")}) > 1:
            for d in result:
                d.blocked.add("currency_conflict")
        if not scopes:
            for left, right in zip(result, result[1:]):
                end, start = left.value("period_end"), right.value("period_start")
                if end and start and date.fromisoformat(start) - date.fromisoformat(end) != timedelta(days=1):
                    issue = "coverage_gap" if start > end else "coverage_overlap"
                    left.warnings.add(issue)
                    right.warnings.add(issue)
    return result
