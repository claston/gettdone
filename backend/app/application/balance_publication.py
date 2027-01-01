"""Provenance and permission of the selected bounds for a single statement."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

from app.application.balance_checks import parse_balance_check
from app.application.normalization.money import MonetaryPrecisionError, money_float


def closing_date(content, closing_balance):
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
        if (part["closing_origin"] != "printed" or not controls or any(c.get("origin") != "printed" for c in controls)
                or any((c.get("date"), c.get("amount")) != (controls[0].get("date"), controls[0].get("amount"))
                       for c in controls)):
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


def rejected_control(content, rows):
    metrics = content.get("pdf_processing_metrics") or {}
    blocks = (content.get("ofx_evidence") or {}).get("blocks", {})
    return (metrics.get("balance_bounds_unavailable") or metrics.get("statement_validation_failed")
            or any("financial_validation_failed" in row.warning_types for row in rows)
            or any(facts.get("rejected") for facts in blocks.values()))


def original_observed(content, side, value):
    if value is None:
        return False
    metrics = content.get("pdf_processing_metrics") or {}
    if metrics.get("printed_" + side + "_balance") == value:
        return True
    if side == "closing" and closing_date(dict(content, convert_closing_balance=None), value):
        return True
    blocks = (content.get("ofx_evidence") or {}).get("blocks", {})
    # A verified opening can itself come from a later position.
    return side == "closing" and len(blocks) == 1 and bool(next(iter(blocks.values())).get("closing_observed"))


@dataclass(frozen=True)
class Bound:
    amount: float | None
    origin: Literal["document", "analysis", "calculated", "manual", "unknown"]
    ledger_allowed: bool = False
    original: float | None = None
    basis: str | None = None

    @property
    def ledger(self):
        return self.amount if self.ledger_allowed else None


def select_bound(content, side, authorized):
    """The caller passes the approved value, never an arithmetic fallback."""
    legacy = content.get("_legacy_balance_source") or {}
    source = content.get("_review_balance_source") or legacy
    closing = side == "closing"
    if authorized is None:
        if closing and legacy.get("closing_observed"):
            return Bound(legacy["closing"], "document")
        if closing and legacy.get("calculated_closing") is not None and content.get("convert_closing_balance") is None:
            return Bound(legacy["calculated_closing"], "calculated")
        return Bound(None, "unknown")
    if content.get("convert_" + side + "_balance") is not None:
        return Bound(authorized, "manual", closing, source.get(side))
    if closing and content.get("original_closing_calculated"):
        return Bound(authorized, "calculated", True, basis="analysis")
    if not closing:
        basis = content.get("original_opening_inferred_from") or ("posting" if legacy.get("inferred") else None)
        if basis:
            return Bound(authorized, "calculated", basis=basis)
    if original_observed(content, side, authorized):
        return Bound(authorized, "document", closing)
    return Bound(authorized, "analysis", closing)


def summary_note(bound, side, check=None):
    if bound.amount is None or bound.origin == "unknown":
        return None
    name = "Saldo anterior" if side == "opening" else "Saldo final"
    if bound.origin == "manual":
        note = f"{name} informado manualmente. Confira o valor com o extrato."
        if bound.original is not None:
            try:
                value = f"{money_float(bound.original):.2f}".replace(".", ",")
            except MonetaryPrecisionError:
                pass  # Do not manufacture a number from an incomplete old snapshot.
            else:
                note += f" Valor da análise original de {value}."
    elif bound.origin == "document":
        note = f"{name} registrado no documento."
    elif bound.origin == "analysis":
        note = f"{name} da análise original."
    elif bound.basis == "analysis":
        note = "Saldo final calculado na análise original. Confira o valor com o extrato."
    elif bound.basis:
        basis = "do fechamento" if bound.basis == "closing" else "de um saldo posterior"
        note = f"Saldo anterior calculado a partir {basis}. Confira o valor com o extrato."
    else:
        return None  # The calculated closing already has its own row label.
    comparison = parse_balance_check(check)
    if comparison and comparison.difference:
        expected = f"{comparison.expected_balance:.2f}".replace(".", ",")
        reported = f"{comparison.reported_balance:.2f}".replace(".", ",")
        note += f" O fechamento original de {reported} diverge do cálculo de {expected}. Confira as movimentações e a abertura."
    return note
