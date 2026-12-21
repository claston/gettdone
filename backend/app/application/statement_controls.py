"""Classify mixed statement rows before applying a destructive selection."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

from app.application.errors import InvalidFileContentError
from app.application.normalization.date import FULL_MONTH_PATTERN, FULL_MONTH_TO_NUMBER, MONTH_PATTERN, MONTH_TO_NUMBER
from app.application.normalization.text import normalize_upper_text

if TYPE_CHECKING:
    from app.application.movement_conservation import Candidate

_OPENING = {"SALDO ANTERIOR", "SALDO INICIAL"}
_DATED_OPENING = re.compile(r"\d{2} \d{2} \d{4} SALDO (?:ANTERIOR|INICIAL) \d+(?: \d{3})* \d{2}")
_POSITION = re.compile(r"(?:\d+ )*SALDO(?: FINAL)?")
_LABEL = re.compile(r"SALDO (ANTERIOR|INICIAL|FINAL|DE ABERTURA|DO DIA)(?:(?: *[:–-] *| )(.+))?")
_MONTH = re.compile(rf"(?:DE )?({FULL_MONTH_PATTERN}|{MONTH_PATTERN})\.?(?:(?: DE | *[./-] *| )(\d{{2}}|\d{{4}}))?")
_STAMP = re.compile(r"(?:EM |MES )?(\d{2}[./]\d{2}(?:[./]\d{4})?|\d{4}-\d{2}-\d{2}|\d{2}/\d{4})")
_TOTAL = re.compile(r"(SUBTOTAL|TOTAL|SOMA)(?: (GERAL|DO PERIODO|DO DIA|DE LANCAMENTOS|D[EO]S? (CREDITOS|DEBITOS)))?")
_PREFIXES = ("SALDO", "ABERTURA", "TOTAL", "SUBTOTAL", "SOMA")


@dataclass(frozen=True, slots=True)
class Control:
    index: int
    role: str
    amount: float
    coverage_gap: bool = False
    mismatch: bool = False


@dataclass(frozen=True, slots=True)
class Controls:
    excluded: frozenset[int] = frozenset()
    opening: float | None = None
    closing: float | None = None


def classify_controls(evidence: tuple[Control, ...]) -> Controls:
    return Controls(frozenset(item.index for item in evidence),
                    next((item.amount for item in evidence if item.role == "opening"), None),
                    next((item.amount for item in evidence if item.role == "closing"), None))


def closing_from_anchor(rows: tuple[Candidate, ...], decisions: tuple[Control, ...], controls: Controls):
    """A position inside a fragment only covers postings that follow it."""
    anchor = next((d for d in reversed(decisions) if d.role == "checkpoint"), None)
    if anchor is None:
        return None
    tail = (range(anchor.index - 1, -1, -1) if rows[-1].date < rows[0].date
            else range(anchor.index + 1, len(rows)))
    return float(sum((Decimal(str(rows[i].amount)) for i in tail if i not in controls.excluded),
                     Decimal(str(anchor.amount))))


def _label(row: Candidate) -> tuple[str, bool] | None:
    # Preserve punctuation, symbols and counterparties. A search key would erase them.
    text = row.description
    if row.position is not None or (text.isascii() and not text.upper().startswith(_PREFIXES)):
        return None
    label = normalize_upper_text(text).removesuffix(":").removesuffix(".").strip()
    total = _TOTAL.fullmatch(label)
    if total and (not row.reference and not row.explicit_type or row.evidence and row.evidence.nature == "aggregate"):
        return (total[3] or total[1], False)
    if label == "ABERTURA DO MES":
        return "opening", True
    if label.startswith("SALDO EM ") and _STAMP.fullmatch(label[6:]):
        label = "SALDO ANTERIOR " + label[6:]
    match = _LABEL.fullmatch(label)
    if not match:
        return None
    kind = {"FINAL": "closing", "DO DIA": "daily"}.get(match[1], "opening")
    qualifier = match[2]
    if not qualifier:
        return kind, False
    if qualifier.startswith("(") and qualifier.endswith(")"):
        qualifier = qualifier[1:-1].strip()
    if qualifier in {"DO PERIODO", "DO PERIODO SOLICITADO", "DO MES", "R$"}:
        return kind, True
    month = _MONTH.fullmatch(qualifier)
    stamp = _STAMP.fullmatch(qualifier)
    if not month and not stamp:
        return None
    try:
        current = date.fromisoformat(row.date)
        if month:
            number = MONTH_TO_NUMBER.get(month[1]) or FULL_MONTH_TO_NUMBER[month[1]]
            if number not in (current.month, current.month - 1 or 12):
                return None
            year = current.year - int(number > current.month)
            if month[2] and month[2] != str(year)[-len(month[2]):]:
                return None
        elif stamp:
            value = stamp[1].replace(".", "/")
            if "/" in value:
                parts = list(map(int, value.split("/")))
                if len(parts) == 3:
                    observed = date(*reversed(parts))
                elif len(value) == 7:
                    observed = date(parts[1], parts[0], 1)
                else:
                    # A day/month qualifies a label. It never supplies a posting date.
                    observed = date(current.year - int(parts[1] > current.month), parts[1], parts[0])
            else:
                observed = date.fromisoformat(value)
            if observed > current:
                return None
    except ValueError:
        return None
    return kind, True


_AGGREGATES = {"TOTAL", "SUBTOTAL", "SOMA", "CREDITOS", "DEBITOS", "DAY"}
_POSITIONS = {"opening", "closing", "daily"}


def admissible_control(row: Candidate, decision: Control | None) -> bool:
    """Check the source independently of the selected set, including omitted controls."""
    nature = row.evidence.nature if row.evidence else None
    if decision is None:
        return nature in {None, "posting"}
    if nature in {"posting", "conflict"}:
        return False
    if decision.role == "legacy":
        return True
    if decision.amount != row.amount:
        return False
    label = _label(row)
    kind = label[0] if label else None
    if decision.role == "aggregate":
        return nature == "aggregate" or (nature is None and kind in _AGGREGATES)
    if nature == "aggregate":
        return False
    if decision.role == "checkpoint":
        return nature in _POSITIONS or nature == "position" or kind in _POSITIONS
    return decision.role in {"opening", "closing"} and decision.role == (nature if nature in _POSITIONS else kind)


def _dispute(row: Candidate):
    raise InvalidFileContentError(
        f"No registro {row.sequence}, não foi possível distinguir um lançamento de um saldo ou total. "
        "Confira a operação e os valores desse registro no extrato antes de converter."
    )


def _supported_label(row: Candidate, previous: Candidate | None) -> tuple[str, bool] | None:
    label = _label(row)
    cells = row.evidence
    if not cells:
        return label
    nature = cells.nature
    if nature == "conflict":
        _dispute(row)
    if not label and not nature:
        return None
    kind = label[0] if label else None
    # Adjacent printed positions can distinguish a posting from an unchanged
    # control. Never use an inferred balance or the candidate itself as predecessor.
    before = previous.evidence if previous else None
    if (before and previous.account == row.account and before.balance is not None
            and cells.balance is not None and row.amount):
        delta = Decimal(str(cells.balance)) - Decimal(str(before.balance))
        if delta == Decimal(str(row.amount)):
            if nature and nature != "posting":
                _dispute(row)
            return None
        if not delta and label and nature == "posting":
            _dispute(row)
    if nature == "posting":
        return None
    if nature == "aggregate":
        if kind in _POSITIONS:
            _dispute(row)
        return label or ("TOTAL", True)
    if nature in {"opening", "closing", "position"}:
        if kind in _AGGREGATES:
            _dispute(row)
        if nature == "position":
            return label or ("daily", True)
        return nature, True
    return label


def _ambiguous(row: Candidate):
    raise InvalidFileContentError(
        f"No registro {row.sequence}, não foi possível distinguir saldo de movimentação. "
        "Confira esse registro no extrato e use uma versão que separe saldos e lançamentos."
    )


def _serial_pair(row: Candidate, last: Candidate) -> bool:
    # A single numbered boundary is also a plausible posting. Require two
    # consecutive, equally formatted serials and continuity at both ends.
    a, b = row.reference, last.reference
    return bool(a and b and len(a) == len(b) <= 32 and a.isdecimal() and b.isdecimal()
                and int(a) + 1 == int(b) and not row.explicit_type and not last.explicit_type)


@dataclass(slots=True)
class _Period:
    credit: Decimal = Decimal(0)
    debit: Decimal = Decimal(0)
    subtotal: Decimal = Decimal(0)
    count: int = 0
    section_count: int = 0
    daily: Decimal = Decimal(0)
    monthly_credit: Decimal = Decimal(0)
    monthly_debit: Decimal = Decimal(0)

    def post(self, amount: Decimal):
        if amount > 0:
            self.credit += amount
            self.monthly_credit += amount
        else:
            self.debit += amount
            self.monthly_debit += amount
        self.subtotal += amount
        self.daily += amount
        self.count += 1
        self.section_count += 1

    def matches(self, kind: str, amount: Decimal, *, monthly: bool = False) -> bool:
        if not self.count:
            return False
        if kind == "DAY":
            return amount == self.daily
        if kind == "SUBTOTAL":
            if not self.section_count or amount != self.subtotal:
                return False
            self.subtotal, self.section_count = Decimal(0), 0
            return True
        if kind == "DEBITOS":
            return abs(amount) == abs(self.monthly_debit if monthly else self.debit)
        if kind == "CREDITOS":
            return amount == (self.monthly_credit if monthly else self.credit)
        return amount == self.credit + self.debit


def _unchanged_position(row: Candidate, previous: Candidate | None) -> bool:
    return bool(previous and previous.evidence and row.evidence and row.evidence.balance is not None
                and row.evidence.balance == previous.evidence.balance and previous.account == row.account)


def _declared_position(row: Candidate) -> bool:
    return bool(row.evidence and row.evidence.nature in {"opening", "position", "closing"})


def _accounting_order(rows: tuple[Candidate, ...]) -> range:
    order = range(len(rows))
    if rows and rows[-1].date < rows[0].date and all(rows[i - 1].date >= rows[i].date for i in range(1, len(rows))):
        return order[::-1]
    return order


def auxiliary_mismatch(rows: tuple[Candidate, ...], controls: Controls) -> bool:
    """Check adjacent observations after selection. Never change a posting to repair a position."""
    previous = None
    for i in _accounting_order(rows):
        row = rows[i]
        cells = row.evidence
        if (cells and cells.balance is not None and previous and previous.evidence
                and previous.evidence.balance is not None and previous.account == row.account
                and previous.date <= row.date and i not in controls.excluded):
            delta = Decimal(str(cells.balance)) - Decimal(str(previous.evidence.balance))
            if delta != Decimal(str(row.amount)):
                return True
        previous = row
    return False


def _tabular(rows: tuple[Candidate, ...]) -> tuple[Control, ...]:
    order = _accounting_order(rows)
    # Sparse by design. Most spreadsheets have no controls. No per-row search
    # backwards or forwards, even for thousands of repeated checkpoints.
    labels = {}
    previous = None
    for i in order:
        label = _supported_label(rows[i], previous)
        if label:
            labels[i] = label
        previous = rows[i]
    if not labels:
        return ()
    first, last = rows[order[0]], rows[order[-1]]
    initial = labels.get(order[0], (None, False))[0] == "opening" and (
        not first.reference or _declared_position(first))
    final, qualified_end = labels.get(order[-1], (None, False))
    paired = final == "closing" and (not last.reference or _declared_position(last))
    decisions = []
    balance = None
    if initial:
        decisions.append(Control(order[0], "opening", first.amount))
        balance = Decimal(str(first.amount))

    # Only the final uninterrupted run of postings can corroborate the last
    # candidate before a printed closing. Never solve arbitrary subsets.
    boundary = None
    tail = Decimal(0)
    if final == "closing" and len(order) > 1:
        for i in order[-2::-1]:
            if i in labels:
                boundary = i
                break
            tail += Decimal(str(rows[i].amount))
    serial = False
    period = _Period()
    prior_net = Decimal(0)
    prior_month = first.date[:7]
    day = first.date
    gross_months: dict[str, str] = {}
    for offset in range(int(initial), len(order)):
        index = order[offset]
        row = rows[index]
        amount = Decimal(str(row.amount))
        previous = rows[order[offset - 1]] if offset else None
        following = rows[order[offset + 1]] if offset + 1 < len(order) else None
        if previous and day != row.date:
            prior_month, day = previous.date[:7], row.date
            period.daily = Decimal(0)
            if prior_month != day[:7]:
                period.monthly_credit = period.monthly_debit = Decimal(0)
        role = labels.get(index)
        stable = bool(role and _unchanged_position(row, previous))
        if role and (_declared_position(row) or (stable and role[0] in _POSITIONS
                                                  and row.evidence.balance == row.amount and row.amount != 0)):
            kind = role[0]
            closing = kind == "closing" and not following
            gap = bool(kind == "opening" and previous and decisions and decisions[-1].index == order[offset - 1]
                       and labels.get(order[offset - 1], (None, False))[0] == "closing"
                       and date.fromisoformat(row.date) - date.fromisoformat(previous.date) > timedelta(days=1))
            decisions.append(Control(index, "closing" if closing else "checkpoint", row.amount,
                                     coverage_gap=gap, mismatch=balance is not None and balance != amount))
            if balance is None:
                balance = amount
            if kind == "opening":
                prior_net += period.credit + period.debit
                period = _Period()
            continue
        if role and previous and previous.date <= row.date and (not following or row.date <= following.date):
            kind, qualified = role
            # A sole parcel and a bare terminal label do not establish an
            # aggregate or ledger. Either reading would change the sequence.
            if (not following and balance is None and period.count == 1 and not row.reference
                    and not row.explicit_type and not (row.evidence and row.evidence.nature)
                    and not (kind in _AGGREGATES and previous.reference and previous.date < row.date
                             and not (row.evidence and (row.evidence.operation or row.evidence.raw_type))
                             and amount == period.credit + period.debit)
                    and not stable):
                _dispute(row)
            if kind in _AGGREGATES:
                declared = row.evidence and row.evidence.nature == "aggregate"
                # A dated footer on a day with no postings can summarize the
                # section (e.g. a month-end subtotal printed after the last posting).
                if previous.date == row.date and normalize_upper_text(row.description).endswith(" DO DIA"):
                    kind = "DAY"
                grand_total = (kind == "TOTAL" and normalize_upper_text(row.description) == "TOTAL GERAL"
                               and period.count and amount == prior_net + period.credit + period.debit)
                # Repeated declared gross summaries across months may cover
                # that month even if no new opening was printed.
                monthly = kind in gross_months and gross_months[kind] < day[:7]
                matches = grand_total or period.matches(kind, amount, monthly=monthly)
                if declared and kind in {"DEBITOS", "CREDITOS"}:
                    gross_months[kind] = day[:7]
                if matches or declared or stable:
                    if kind == "SUBTOTAL" and not matches:
                        period.subtotal, period.section_count = Decimal(0), 0
                    decisions.append(Control(index, "aggregate", row.amount, mismatch=not matches))
                    continue
            elif kind == "closing" and not following and (paired or serial):
                if row.explicit_type:
                    _ambiguous(row)
                if stable and row.evidence.balance != row.amount and balance is None:
                    _dispute(row)
                if balance is not None or serial or (period.count >= 2 and previous.date < row.date):
                    decisions.append(Control(index, "closing", row.amount))
                    continue
            elif kind in {"closing", "daily"} and not row.reference and balance is not None:
                next_kind = labels.get(order[offset + 1], (None, False))[0] if following else None
                if next_kind == "opening" or kind == "daily":
                    if amount != balance or row.explicit_type:
                        _ambiguous(row)
                    decisions.append(Control(index, "checkpoint", row.amount))
                    continue
            elif kind == "opening":
                month_change = prior_month != row.date[:7]
                limit = month_change or qualified or (paired and not row.explicit_type)
                if (balance is None and month_change and following and not row.reference and not row.explicit_type
                        and previous.reference and previous.explicit_type and following.reference and following.explicit_type
                        and previous.date < row.date <= following.date and row.date.endswith("-01")):
                    balance = amount
                    prior_net += period.credit + period.debit
                    period = _Period()
                    decisions.append(Control(index, "checkpoint", row.amount))
                    continue
                if limit and balance is not None:
                    before_end = (index == boundary and final == "closing" and not last.explicit_type)
                    end = Decimal(str(last.amount))
                    if row.reference:
                        # Compare only this boundary. A preceding closing and
                        # a separate final position must exclude the posting hypothesis.
                        if (before_end and paired and month_change and not row.explicit_type
                                and amount == balance and amount != 0 and balance + tail == end
                                and decisions and decisions[-1].index == order[offset - 1]
                                and labels.get(order[offset - 1], (None, False))[0] == "closing"):
                            gap = date.fromisoformat(row.date) - date.fromisoformat(previous.date) > timedelta(days=1)
                            decisions.append(Control(index, "checkpoint", row.amount, coverage_gap=gap))
                            prior_net += period.credit + period.debit
                            period = _Period()
                            continue
                        if (before_end and qualified and qualified_end and _serial_pair(row, last)
                                and amount == balance and balance + tail == end):
                            serial = True
                            prior_net += period.credit + period.debit
                            period = _Period()
                            decisions.append(Control(index, "checkpoint", row.amount))
                            continue
                        if (month_change and amount == balance and not row.explicit_type
                                and not (before_end and paired and amount != 0 and balance + amount + tail == end)):
                            _ambiguous(row)
                    elif (row.explicit_type and before_end and paired and amount != 0
                          and balance + amount + tail == end):
                        # A typed posting explains the independent closing. Keep it.
                        pass
                    else:
                        if amount != balance:
                            _ambiguous(row)
                        # A matching amount cannot prove that a missing interval
                        # between two declared boundaries contained no activity.
                        gap = (labels.get(order[offset - 1], (None, False))[0] == "closing"
                               and not previous.reference
                               and date.fromisoformat(row.date) - date.fromisoformat(previous.date) > timedelta(days=1))
                        decisions.append(Control(index, "checkpoint", row.amount, coverage_gap=gap))
                        prior_net += period.credit + period.debit
                        period = _Period()
                        continue
        if balance is not None:
            balance += amount
        period.post(amount)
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
