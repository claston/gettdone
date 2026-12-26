"""Cash, automatic investment and aggregate controls in the complete table."""
import re
from dataclasses import asdict
from decimal import Decimal
from itertools import groupby

from app.application.parsers.pdf.itau_complete_rows import TERMINAL
from app.application.parsers.pdf.statement_review import financial_mismatch

CASH = "SALDO MOVIMENTACAO CONTA"
FUND = "SALDO APLIC. AUT."
TOTAL = "SALDO TOTAL DISPONIVEL DIA"
KINDS = {"SALDO ANTERIOR": "opening", CASH: "cash", FUND: "investment",
         TOTAL: "aggregate", TERMINAL: "terminal"}


def _evidence(record):
    return {
        "kind": KINDS[record["label"]], "label": record["fields"][0],
        "date": record["date"], "amount": str(record["value"]),
        "page": record["page"], "line": record["line"],
        "source_regions": [asdict(region) for region in record["regions"]],
    }


def _transfer(row):
    match = re.match(r"^(APL|RES) APLIC AUT MAIS\b", row["label"])
    if not match:
        return Decimal(0)
    if (match[1] == "APL" and row["value"] >= 0) or (match[1] == "RES" and row["value"] <= 0):
        return None
    return row["value"]


def control_part(records, start, end, scope):
    part = {
        "id": "statement-1", "document_type": "bank_statement", "included_in_statement": True,
        "pages": sorted({page for r in records for page, _ in r["refs"]}), "requires_review": True,
        "opening_scope": scope, "balance_controls": [_evidence(r) for r in records if r["control"]],
    }
    if start and end:
        part["period"] = {"start_date": start, "end_date": end, "basis": "document_metadata"}
    return part


def cash_opening(records):
    """Translate each dated observation back to its own opening, across gaps."""
    def conflict():
        financial_mismatch()
        return None, checks

    net = transfers = required_fund = Decimal(0)
    anchors = {}
    checks = 0
    cash_days = set()
    prior_fund = False
    moved = False
    last_control = None
    for row in records[1:]:
        if not row["control"]:
            transfer = _transfer(row)
            if transfer is None or row["date"] == last_control:
                return conflict()
            moved = True
            net += row["value"]
            transfers += transfer
            required_fund = max(required_fund, transfers)
            continue
        label = row["label"]
        last_control = row["date"]
        if label == CASH:
            cash_days.add(row["date"])
        if label == FUND and not moved:
            prior_fund = True
        # Paid income is external. Only actual subscriptions and redemptions
        # cancel between cash and the investment position.
        delta = {CASH: net, FUND: -transfers, TOTAL: net - transfers}[label]
        anchor = row["value"] - delta
        if label in anchors:
            checks += 1
            if anchors[label] != anchor:
                return conflict()
        anchors[label] = anchor
    # An automatic investment cannot finance a redemption before it exists.
    # A negative current-account balance, on the other hand, can be genuine.
    if ((FUND in anchors and anchors[FUND] < required_fund)
            or (TOTAL in anchors and anchors[TOTAL] - anchors[CASH] < required_fund)):
        return conflict()
    if FUND in anchors and TOTAL in anchors:
        checks += 1
        if anchors[CASH] + anchors[FUND] != anchors[TOTAL]:
            return conflict()
    opening = records[0]["value"]
    if opening == anchors[CASH]:
        return opening, checks + 1
    # A single matching total cannot establish the opening's scope.
    if opening == anchors.get(TOTAL):
        if FUND in anchors and (prior_fund or len(cash_days) > 1):
            return anchors[CASH], checks + 1
        return None, checks
    return conflict()


def check_terminal_table(records, controls, start, end):
    # Cash includes transfers to/from automatic investments. The combined
    # position excludes only those transfers, never the income actually paid.
    opening, terminal = records[0], records[-1]
    opening_scope = "unknown"
    previous = None
    checks = 0
    for date, group in groupby(records[1:-1], key=lambda r: r["date"]):
        daily = controls.get(date, {})
        net = transfers = Decimal(0)
        for row in group:
            if row["control"]:
                continue
            net += row["value"]
            transfer = _transfer(row)
            if transfer is None:
                financial_mismatch()
                transfer = row["value"]
            transfers += transfer
        if previous is None:
            # No printed cash opening. Matching a single total alone cannot
            # establish its scope or justify deriving either component.
            if {CASH, FUND, TOTAL} <= daily.keys():
                checks += 1
                matches_total = opening["value"] + net - transfers == daily[TOTAL]
                matches_cash = opening["value"] + net == daily[CASH]
                if not matches_total and not matches_cash:
                    financial_mismatch()
                elif matches_total and not matches_cash and daily[CASH] + daily[FUND] == daily[TOTAL]:
                    opening_scope = "aggregate"
        else:
            for label, change in ((CASH, net), (FUND, -transfers), (TOTAL, net - transfers)):
                if label in previous and label in daily:
                    checks += 1
                    if previous[label] + change != daily[label]:
                        financial_mismatch()
        previous = daily

    # Numerical agreement does not establish that both snapshots cover the
    # same assets or date. Neither is a verified closing for the OFX ledger.
    comparison = "unknown"
    if controls.get(terminal["date"], {}).get(CASH) == terminal["value"]:
        comparison = "matches_same_day_cash"
    elif TOTAL in previous:
        comparison = "equal" if terminal["value"] == previous[TOTAL] else "different"
        if comparison == "different":
            financial_mismatch()
    part = control_part(records, start, end, opening_scope)
    part["terminal_comparison"] = comparison
    return part, checks
