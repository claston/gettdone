import re

from app.application.errors import InvalidFileContentError
from app.application.normalization.money import MonetaryPrecisionError, money_float

_CURRENCY = r"(?:US\$|R\$|[$€£]|BRL|USD|EUR)"
_GROUP_SPACE = r"[ \u00a0\u202f\u2009]"
INVALID_AMOUNT = "Não foi possível identificar um valor. Confira os dígitos e os separadores no documento."
INVALID_DIRECTION = "Não foi possível determinar se o lançamento é débito ou crédito. Confira o sinal e a coluna de direção."


def parse_amount(raw: object) -> float:
    return amount_and_sign(raw)[0]


def _prefix(value: str) -> tuple[str, str, bool]:
    """Accept -R$ and R$ - without removing signs from inside the number."""
    sign = value[:1] if value[:1] in {"+", "-"} else ""
    if sign:
        value = value[1:].lstrip()
    currency = re.match(_CURRENCY, value, re.I)
    if currency:
        value = value[currency.end():].lstrip()
        if not sign and value[:1] in {"+", "-"}:
            sign = value[0]
            value = value[1:].lstrip()
    return value, sign, bool(currency)


def amount_and_sign(raw: object) -> tuple[float, int | None]:
    """Keep an unsigned magnitude distinct from explicit credit, even at zero."""
    value = str(raw).strip().replace("\u2212", "-")
    if re.fullmatch(r"[+-]?(?:inf(?:inity)?|s?nan|\d+(?:[.,]\d+)?e[+-]?\d+)", value, re.I):
        raise MonetaryPrecisionError
    # Known terminal statement marker. It cannot stand in for a missing cent.
    if re.search(r"[.,][0-9]{2}°$", value):
        value = value[:-1]
    unit = re.search(rf"(?<=\s){_CURRENCY}$", value, re.I)
    if unit:
        value = value[:unit.start()].rstrip()
    suffix = value[-1:].upper() if value[-1:].upper() in {"C", "D"} else ""
    if suffix:
        value = value[:-1].rstrip()

    value, prefix, currency = _prefix(value)
    enclosed = value.startswith("(") and value.endswith(")")
    if enclosed:
        value, inner_sign, inner_unit = _prefix(value[1:-1].strip())
        if (prefix and inner_sign) or (currency and inner_unit):
            raise InvalidFileContentError(INVALID_AMOUNT)
        prefix = prefix or inner_sign
        currency = currency or inner_unit
        if not suffix and value[-1:].upper() in {"C", "D"}:
            suffix = value[-1:].upper()
            value = value[:-1].rstrip()
    if unit and currency:
        raise InvalidFileContentError(INVALID_AMOUNT)
    trailing = value[-1:] if value[-1:] in {"+", "-"} else ""
    if trailing:
        value = value[:-1].rstrip()
    if prefix and trailing:
        raise InvalidFileContentError(INVALID_DIRECTION)
    debit = enclosed or (prefix or trailing) == "-" or suffix == "D"
    credit = (prefix or trailing) == "+" or suffix == "C"
    if credit and debit:
        raise InvalidFileContentError(INVALID_DIRECTION)

    magnitude = money_float(_normalize_numeric_separators(value))
    if debit:
        return -magnitude, -1
    return magnitude, 1 if credit else None


def apply_amount_role_sign(amount: float, role: str | None) -> float:
    if role == "credit":
        return abs(amount)
    if role == "debit":
        return -abs(amount)
    return amount


def _normalize_numeric_separators(value: str) -> str:
    # Validate groups before removing a single separator. Only a repeated
    # *same* separator can denote an integer such as 1.234.567.
    if grouped := re.fullmatch(r"[0-9]{1,3}([.,])[0-9]{3}(?:\1[0-9]{3})+", value):
        return value.replace(grouped[1], "")
    index = max(value.rfind(","), value.rfind("."))
    integer, fraction = (value[:index], value[index + 1:]) if index >= 0 else (value, None)
    if fraction is not None and not re.fullmatch("[0-9]+", fraction):
        raise InvalidFileContentError(INVALID_AMOUNT)
    if not integer and fraction:
        integer = "0"
    if not re.fullmatch("[0-9]+", integer):
        # Some statements repeat the grouping character for the decimal
        # separator too (84,043,32). Never concatenate incomplete groups.
        group = re.fullmatch(rf"[0-9]{{1,3}}([.,]|{_GROUP_SPACE})[0-9]{{3}}(?:\1[0-9]{{3}})*", integer)
        if not group:
            raise InvalidFileContentError(INVALID_AMOUNT)
        integer = integer.replace(group[1], "")
    return integer if fraction is None else f"{integer}.{fraction}"
