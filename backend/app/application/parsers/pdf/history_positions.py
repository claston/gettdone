"""Independent, ordered observations within one account and statement block."""
import re
from dataclasses import dataclass
from decimal import Decimal

from app.application.normalization.text import normalize_upper_text as upper

_PRODUCT = r"(?:APLIC\.? AUT\.?(?: MAIS)?|APLICACAO AUTOMATICA)"
_POSITION = re.compile(rf"SALDO ({_PRODUCT})")
_TRANSFER = re.compile(rf"(APL|APLICACAO|RES|RESGATE) ({_PRODUCT})")
_INFO = {
    "SALDO DISPONIVEL": "available",
    "SALDO BLOQUEADO": "blocked",
    "SALDO CONSOLIDADO": "consolidated",
    "LIMITE DE CREDITO": "credit_limit",
}


@dataclass(frozen=True)
class Position:
    role: str
    product: str
    date: str
    amount: Decimal
    refs: tuple[tuple[int, int], ...]
    after: int  # Number of preceding postings, including same-day occurrences.
    change: Decimal | None = None
    links: tuple[int, ...] = ()  # One-based cash occurrences within this block.
    unexplained: bool = False


def position_role(label):
    match = _POSITION.fullmatch(label)
    if match:
        return "automatic_investment", match[1].replace(".", "")
    if label in _INFO:
        return _INFO[label], ""
    return None


def observe(block, role, product, date, balance, refs):
    """A compatible interval is evidence of correspondence, never proof of cash coverage."""
    previous = next((p for p in reversed(block.positions) if product and p.product == product), None)
    change = None
    links = []
    unexplained = bool(product and balance < 0)
    if previous:
        unexplained |= previous.amount < 0
        change = balance - previous.amount
        net = Decimal(0)
        for i, row in enumerate(block.rows[previous.after:], previous.after + 1):
            transfer = _TRANSFER.fullmatch(upper(row.transaction.description))
            if not transfer or transfer[2].replace(".", "") != product:
                continue
            value = Decimal(str(row.transaction.amount))
            if not value or (value > 0) != transfer[1].startswith("RES"):
                unexplained = True
            net -= value
            unexplained |= previous.amount + net < 0
            links.append(i)
        if unexplained or net != change:
            unexplained = True
            links.clear()
    block.positions.append(Position(role, product, date, balance, refs, len(block.rows), change,
                                    tuple(links), unexplained))


def position_metrics(statement):
    blocks = [b for b, _ in statement.blocks] if statement.blocks else [statement]
    observations = [p for block in blocks for p in block.positions]
    return {
        "printed_terminal_debits": sum(b.printed_terminal_debits for b in blocks),
        "informational_positions": sum(not p.product for p in observations),
        "automatic_investment_positions": sum(bool(p.product) for p in observations),
        "investment_transitions_matched": sum(bool(p.links) for p in observations),
        "investment_transitions_unchanged": sum(
            p.change == 0 and not p.links and not p.unexplained for p in observations),
        "investment_transitions_unexplained": sum(p.change is not None and p.unexplained for p in observations),
    }
