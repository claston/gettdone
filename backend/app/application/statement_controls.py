"""Classify mixed statement rows before applying a destructive selection."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from app.application.errors import InvalidFileContentError
from app.application.normalization.text import normalize_upper_text

if TYPE_CHECKING:
    from app.application.movement_conservation import Candidate

_OPENING = {"SALDO ANTERIOR", "SALDO INICIAL"}
_DATED_OPENING = re.compile(r"\d{2} \d{2} \d{4} SALDO (?:ANTERIOR|INICIAL) \d+(?: \d{3})* \d{2}")
_POSITION = re.compile(r"(?:\d+ )*SALDO(?: FINAL)?")
_LABEL = re.compile(
    r"SALDO\s+(ANTERIOR|INICIAL|FINAL)"
    r"(?:(?:\s*[:–-]\s*|\s+)(DO PERIODO(?: SOLICITADO)?|(?:EM )?(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2}|\d{2}/\d{4})))?"
    r"\s*[:.]?"
)


@dataclass(frozen=True, slots=True)
class Control:
    index: int
    role: str
    amount: float


@dataclass(frozen=True, slots=True)
class Controls:
    excluded: frozenset[int] = frozenset()
    opening: float | None = None
    closing: float | None = None


def classify_controls(evidence: tuple[Control, ...]) -> Controls:
    return Controls(frozenset(item.index for item in evidence),
                    next((item.amount for item in evidence if item.role == "opening"), None),
                    next((item.amount for item in evidence if item.role == "closing"), None))


def _label(row: Candidate) -> tuple[str, bool] | None:
    # Do not use the ASCII matching key here. It erases counterparties and currency symbols.
    if row.description.isascii() and not row.description.upper().startswith("SALDO"):
        return None
    label = normalize_upper_text(row.description)
    match = _LABEL.fullmatch(label)
    if not match:
        return None
    if match[3]:
        stamp = match[3]
        try:
            if "/" in stamp:
                parts = list(map(int, stamp.split("/")))
                stamp_date = date(*reversed(parts)) if len(parts) == 3 else date(parts[1], parts[0], 1)
            else:
                stamp_date = date.fromisoformat(stamp)
        except ValueError:
            return None
        if stamp_date.isoformat() > row.date:
            return None
    return ("closing" if match[1] == "FINAL" else "opening", bool(match[2]))


def _ambiguous(row: Candidate):
    raise InvalidFileContentError(
        f"No registro {row.sequence}, não foi possível distinguir saldo de movimentação. "
        "Confira os saldos e identifique os lançamentos na coluna Documento antes de converter."
    )


def _tabular(rows: tuple[Candidate, ...]) -> tuple[Control, ...]:
    # Traverse in accounting order, keep physical indices for both publications.
    order = range(len(rows))
    if rows[-1].date < rows[0].date and all(rows[i - 1].date >= rows[i].date for i in range(1, len(rows))):
        order = order[::-1]
    first = rows[order[0]]
    label = _label(first)
    if not label or label[0] != "opening" or first.reference or first.position is not None:
        return ()
    decisions = [Control(order[0], "opening", first.amount)]
    last = rows[order[-1]]
    final_label = _label(last)
    paired = final_label and final_label[0] == "closing" and not last.reference
    balance = Decimal(str(first.amount))
    for offset in range(1, len(order)):
        index = order[offset]
        row = rows[index]
        role = _label(row)
        amount = Decimal(str(row.amount))
        if role and row.position is None:
            kind, qualified = role
            terminal = offset == len(order) - 1
            previous = rows[order[offset - 1]]
            following = None if terminal else rows[order[offset + 1]]
            # A referenced posting is not a control. A qualified boundary with a
            # serial number additionally needs exact, independent continuity.
            if not row.reference or (qualified and amount == balance and not row.explicit_type):
                if kind == "closing" and terminal:
                    if row.explicit_type and not qualified:
                        _ambiguous(row)
                    decisions.append(Control(index, "closing", row.amount))
                    continue
                if following and previous.date <= row.date <= following.date:
                    if kind == "closing":
                        next_label = _label(following)
                        boundary = next_label and next_label[0] == "opening"
                    else:
                        boundary = (previous.date[:7] != row.date[:7] or qualified
                                    or (paired and not row.explicit_type))
                    if boundary:
                        if amount != balance:
                            _ambiguous(row)
                        decisions.append(Control(index, "checkpoint", row.amount))
                        continue
        balance += amount
    return tuple(decisions)


def control_evidence(file_type: str, rows: tuple[Candidate, ...], *, confirmed: bool,
                     legacy_classifier=None, legacy_rows=None) -> tuple[Control, ...]:
    if not rows or confirmed:
        return ()
    if legacy_classifier:
        return tuple(Control(i, "legacy", row.amount) for i, row in enumerate(rows) if legacy_classifier(legacy_rows, i))
    if file_type in {"csv", "xlsx"}:
        return _tabular(rows)
    if file_type == "ofx":
        # Scoped literal controls and ambiguous replacements are rejected by the caller.
        return tuple(Control(i, "ofx", row.amount) for i, row in enumerate(rows)
                     if normalize_upper_text(row.description) in _OPENING)

    decisions = []
    for i, row in enumerate(rows):
        if row.reference:
            continue
        label = normalize_upper_text(row.description)
        if i == 0 and (label in _OPENING or _DATED_OPENING.fullmatch(label)):
            decisions.append(Control(i, "opening", row.amount))
        elif (i and row.position is None and rows[i - 1].position is not None and _POSITION.fullmatch(label)
              and abs(row.amount - rows[i - 1].position) <= 0.05):
            decisions.append(Control(i, "checkpoint", row.amount))
    return tuple(decisions)
