"""Transient source cells. A running position is evidence, not an exportable ledger."""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.application.errors import InvalidFileContentError
from app.application.normalization.amount import parse_amount
from app.application.normalization.text import normalize_upper_text

_OPERATIONS = {"COMPRA", "COMPRA CARTAO", "COMPRA NO CARTAO", "VENDA", "VENDA POS",
               "PAGAMENTO", "SAQUE", "PIX", "PIX RECEBIDO", "PIX ENVIADO", "TRANSFERENCIA", "DEPOSITO"}
_CONTROLS = {"RESUMO": "aggregate", "TOTAL": "aggregate", "SUBTOTAL": "aggregate",
             "POSICAO": "position", "SALDO": "position", "ABERTURA": "opening", "FECHAMENTO": "closing"}


def _nature(value: str) -> str | None:
    key = normalize_upper_text(value)
    if key in _OPERATIONS:
        return "posting"
    return _CONTROLS.get(key)


@dataclass(frozen=True, slots=True)
class TabularEvidence:
    raw_type: str = ""
    operation: str = ""
    balance: float | None = None
    invalid_balance: bool = False
    nature: str | None = None


_EMPTY = TabularEvidence()


def tabular_evidence(raw_type: str, operation: str, position: str) -> TabularEvidence:
    raw_type, operation, position = (cell.strip() if cell else "" for cell in (raw_type, operation, position))
    if not (raw_type or operation or position):
        return _EMPTY
    left, right = _nature(raw_type), _nature(operation)
    nature = left or right
    if left and right and left != right:
        if "position" in (left, right) and {left, right} & {"opening", "closing"}:
            nature = right if left == "position" else left
        else:
            nature = "conflict"
    balance = None
    if position and re.fullmatch(r"(?:R\$|US\$)?[\d.,()+\s−-]+", position, re.I):
        try:
            balance = parse_amount(position)
        except InvalidFileContentError:
            pass
    return TabularEvidence(raw_type, operation, balance, bool(position and balance is None), nature)
