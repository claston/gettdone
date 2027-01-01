"""Resolve the monetary evidence of one CSV or workbook row."""

import re
import unicodedata

from app.application.errors import InvalidFileContentError
from app.application.normalization.amount import INVALID_AMOUNT, INVALID_DIRECTION, amount_and_sign
from app.application.parsers.column_mapping import DIRECTION_FIELDS

_DEBITS = {"d", "db", "deb", "debito", "debit", "saida", "outflow", "dr"}
_CREDITS = {"c", "cr", "cred", "credito", "credit", "entrada", "inflow"}


def _direction(raw: object, *, dedicated: bool) -> int | None:
    # Header normalization drops punctuation, turning e.g. "D?" into a certainty.
    text = unicodedata.normalize("NFD", str(raw).strip().lower().replace("−", "-"))
    label = "".join(c for c in text if not unicodedata.combining(c))
    if label in {"+", "-", "(+)", "(-)"}:
        return -1 if "-" in label else 1
    words = re.findall(r"\w+", label)
    if words and all(word in _DEBITS | _CREDITS for word in words):
        if not re.fullmatch(r"[a-z() +./:\-]+", label) or label.count("(") != label.count(")"):
            raise InvalidFileContentError(INVALID_DIRECTION)
        debit = "-" in label or any(word in _DEBITS for word in words)
        credit = "+" in label or any(word in _CREDITS for word in words)
        if debit and credit:
            raise InvalidFileContentError(INVALID_DIRECTION)
        return -1 if debit else 1
    # Generic Tipo and Natureza also hold operation categories such as Pix.
    if (dedicated or not words or (set(words) & _DEBITS and set(words) & _CREDITS)
            or re.fullmatch(r"[dc]\d+", label) or "".join(words) in _DEBITS | _CREDITS):
        raise InvalidFileContentError(INVALID_DIRECTION)
    return None


def _read_value(fields: dict[str, object]) -> tuple[float, int | None, int | None]:
    """Return magnitude, sign and any direction required by a lone placeholder."""
    values = {key: amount_and_sign(fields[key]) for key in ("debit", "credit")
              if fields.get(key) is not None and str(fields[key]).strip()}
    if len(values) == 2:
        # A zero placeholder cannot erase a second nonzero occurrence or
        # conceal an unreadable opposite cell.
        values = {key: pair for key, pair in values.items() if pair[0] or pair[1] is not None}
        if not values:
            raise InvalidFileContentError(INVALID_DIRECTION)
    if len(values) > 1 or ("amount" not in fields and not values):
        raise InvalidFileContentError("Confira se cada lançamento tem um valor em apenas uma das colunas de débito e crédito.")
    if not values:
        amount, explicit = amount_and_sign(fields["amount"])
        return amount, explicit, None
    column, (value, sign) = values.popitem()
    role = -1 if column == "debit" else 1
    if sign and sign != role:
        raise InvalidFileContentError(INVALID_DIRECTION)
    if "amount" in fields:
        amount, explicit = amount_and_sign(fields["amount"])
        if amount and not value and sign is None:
            # Only an independently signed posting on the opposite side
            # can explain a lone zero. The zero cannot assign its sign.
            return amount, explicit, -role
        if abs(amount) != abs(value):
            raise InvalidFileContentError(INVALID_AMOUNT)
        if explicit and explicit != role:
            raise InvalidFileContentError(INVALID_DIRECTION)
    return abs(value), role, None


class TabularAmounts:
    """One table. Even a later D/C marker can disambiguate the role of Tipo."""

    def __init__(self):
        self.directional: set[str] = set()
        self.unsigned_blanks: set[str] = set()

    def observe_excluded(self, fields: dict[str, object]) -> None:
        """An excluded instruction can identify a column, never assign a row's sign."""
        for key, raw in fields.items():
            if key.partition(":")[0] in DIRECTION_FIELDS and raw and str(raw).strip():
                try:
                    marker = _direction(raw, dedicated=False)
                except InvalidFileContentError:
                    continue
                if marker:
                    self.directional.add(key)
        if self.directional & self.unsigned_blanks:
            raise InvalidFileContentError(INVALID_DIRECTION)

    def resolve(self, fields: dict[str, object]) -> tuple[float, str]:
        amount, sign, opposite = _read_value(fields)
        blanks = set()
        ambiguous_category = False
        for key, raw in fields.items():
            role = key.partition(":")[0]
            if role not in DIRECTION_FIELDS:
                continue
            if role == "direction":
                self.directional.add(key)
            if raw is None or not str(raw).strip():
                blanks.add(key)
                continue
            direction = _direction(raw, dedicated=role == "direction")
            if not direction and re.match(r"(?:d[eé]bito|cr[eé]dito)\b", str(raw).strip(), re.I):
                # A payment category alone cannot prove a posting direction.
                ambiguous_category = True
            if direction:
                self.directional.add(key)
                if sign and sign != direction:
                    raise InvalidFileContentError(INVALID_DIRECTION)
                sign = direction
        if opposite is not None and sign != opposite:
            raise InvalidFileContentError(INVALID_DIRECTION)
        if not sign and amount:
            if ambiguous_category:
                raise InvalidFileContentError(INVALID_DIRECTION)
            self.unsigned_blanks.update(blanks)
        if self.directional & self.unsigned_blanks:
            raise InvalidFileContentError(INVALID_DIRECTION)
        if sign == -1:
            return -abs(amount), "outflow"
        return amount, "inflow"
