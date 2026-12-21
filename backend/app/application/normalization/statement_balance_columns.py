"""Resolve a printed balance by its table role, independently of the bank."""
import re

from app.application.normalization.pdf_amount_tokens import AMOUNT_VALUE_TOKEN, find_amount_tokens, parse_pdf_amount
from app.application.normalization.text import normalize_upper_text

_OPENING_LABEL = re.compile(
    r"^(?:ATE )?[0-9*./:\s-]*S\s*A\s*L\s*D\s*O\s+(?:A\s*N\s*T\s*E\s*R\s*I\s*O\s*R|I\s*N\s*I\s*C\s*I\s*A\s*L|ANT)\b"
    r"(?: DO PERIODO| EM \d{2}/\d{2}(?:/\d{4})?)?\s*[:.]?\s*"
    rf"(?:{AMOUNT_VALUE_TOKEN}(?:\s+{AMOUNT_VALUE_TOKEN})?)?"
)


def has_opening_label(normalized: str) -> bool:
    return bool(_OPENING_LABEL.fullmatch(normalized))


def opening_balance_from_columns(text):
    balance_last = False
    for line in (text or "").splitlines():
        normalized = normalize_upper_text(line)
        if re.search(r"\b(?:VALOR|DEBITO|CREDITO)\b.*\bSALDO\s*(?:\(R\$\))?$", normalized):
            balance_last = True
            continue
        if balance_last and has_opening_label(normalized):
            tokens = find_amount_tokens(line)
            if len(tokens) >= 2 and not line[tokens[-1].end:].strip():
                return parse_pdf_amount(tokens[-1].value)
    return None
