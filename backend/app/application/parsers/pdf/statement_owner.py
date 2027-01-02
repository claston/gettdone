"""Single-account declarations, checked both within and across independently read periods."""
import re
from dataclasses import dataclass, field

from app.application.errors import PdfFinancialValidationError

ACCOUNT_ERROR = ("Não foi possível confirmar que todos os lançamentos pertencem à mesma conta. "
                 "Confira a identificação da conta em cada seção do extrato.")


@dataclass
class StatementOwner:
    declarations: dict[str, str] = field(default_factory=dict)

    def observe(self, key: str, value: str) -> None:
        # Keep leading zeros, check digits and masks. Never fill in hidden digits.
        if key in {"bank_branch", "account_number"}:
            value = re.sub(r"[\s.]", "", value).replace("/", "-")
        previous = self.declarations.setdefault(key, value)
        if previous.replace("-", "") != value.replace("-", ""):
            raise PdfFinancialValidationError(ACCOUNT_ERROR)

    def number(self, key: str) -> str | None:
        value = self.declarations.get(key, "")
        return value if re.fullmatch(r"\d+(?:-[0-9X])?", value) else None


def common_owner(results):
    owners = [result.statement_owner for result in results if result.statement_owner is not None]
    if not owners:
        return None
    if len(owners) != len(results):
        raise PdfFinancialValidationError(ACCOUNT_ERROR)
    combined = StatementOwner()
    for owner in owners:
        for key, value in owner.declarations.items():
            combined.observe(key, value)
    return combined
