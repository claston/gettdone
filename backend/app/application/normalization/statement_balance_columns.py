"""Resolve a printed balance by its table role, independently of the bank."""
import re

from app.application.normalization.pdf_amount_tokens import find_amount_tokens, parse_pdf_amount
from app.application.normalization.text import normalize_upper_text


def cites_opening(description: str) -> bool:
    """A posting can name a balance without reporting the account position."""
    text = normalize_upper_text(description)
    label = re.search(r"\bSALDO (?:ANTERIOR|INICIAL)\b", text)
    if not label:
        return False
    prefix = text[:label.start()]
    # Require a named operation. Dates, reference numbers and labels such
    # as TOTAL DO SALDO ANTERIOR cannot turn a position into a posting.
    return bool(re.match(r"^(?:\d{1,2}/\d{1,2}(?:/\d{2,4})?\s+)?"
                         r"(?:PIX|TED|PAGAMENTO|PAGTO|TRANSF(?:ERENCIA)?|ESTORNO|TARIFA|COMPRA|BOLETO|DEVOLUCAO|DEPOSITO|AJUSTE)\b",
                         prefix))


def opening_balance_from_columns(text):
    balance_last = False
    for line in (text or "").splitlines():
        normalized = normalize_upper_text(line)
        if re.search(r"\b(?:VALOR|DEBITO|CREDITO)\b.*\bSALDO\s*(?:\(R\$\))?$", normalized):
            balance_last = True
            continue
        if balance_last and re.search(r"\bSALDO (?:ANTERIOR|INICIAL)\b", normalized) and not cites_opening(normalized):
            tokens = find_amount_tokens(line)
            if len(tokens) >= 2 and not line[tokens[-1].end:].strip():
                return parse_pdf_amount(tokens[-1].value)
    return None
