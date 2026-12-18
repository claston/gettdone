"""Lossless boundary between decimal amounts and the converter's numeric model."""
from decimal import Decimal, DecimalException, localcontext

from app.application.canonical_movements import exact_amount
from app.application.errors import InvalidFileContentError


class MonetaryPrecisionError(InvalidFileContentError):
    def __init__(self):
        super().__init__(
            "Não foi possível preservar um valor em centavos. "
            "Confira os valores e os totais no documento antes de continuar."
        )


def money_float(value: object) -> float:
    """Check the original decimal, JSON round trip and both numeric export formats."""
    try:
        cents = exact_amount(value)
    except (ValueError, DecimalException) as exc:
        raise MonetaryPrecisionError from exc
    number = float(cents)
    # A shortest JSON spelling can survive even when the two-place OFX or
    # openpyxl's 16 significant digits would publish a different number.
    if Decimal(format(number, ".2f")) != cents or float(format(number, ".16g")) != number:
        raise MonetaryPrecisionError
    return number


def monetary_totals(rows):
    """Sum signed decimals before projecting any total back to the shared model."""
    with localcontext() as context:
        # The monetary contract permits 16 integral digits and two cents digits.
        context.prec = max(28, 18 + len(str(len(rows))))
        inflows = outflows = Decimal(0)
        for row in rows:
            amount = Decimal(str(row.amount))
            if amount > 0:
                inflows += amount
            else:
                outflows += amount
        # Empty sums historically serialize as integer 0. A real cancellation
        # between nonzero movements still produces a monetary 0.0.
        return (
            money_float(inflows) if inflows else 0,
            money_float(outflows) if outflows else 0,
            money_float(inflows + outflows) if inflows or outflows else 0,
        )
