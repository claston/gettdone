"""Itaú complete table with a separately dated terminal snapshot."""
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
            transfer = re.match(r"^(APL|RES) APLIC AUT MAIS\b", row["label"])
            if transfer:
                if (transfer[1] == "APL" and row["value"] >= 0) or (transfer[1] == "RES" and row["value"] <= 0):
                    financial_mismatch()
                transfers += row["value"]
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
    part = {
        "id": "statement-1", "document_type": "bank_statement", "included_in_statement": True,
        "pages": sorted({page for r in records for page, _ in r["refs"]}), "requires_review": True,
        "opening_scope": opening_scope, "terminal_comparison": comparison,
        "balance_controls": [_evidence(r) for r in records if r["control"]],
    }
    if start and end:
        part["period"] = {"start_date": start, "end_date": end, "basis": "document_metadata"}
    return part, checks
