"""Explicit BB pending deposits are not available cash transactions."""

import re

from app.application.normalization.text import normalize_upper_text


def signed_balance_role(label):
    """Only a complete position label, possibly dated, can close a ledger.

    Strip one optional lot in text exports. In OCR the input is the history
    cell alone. Padding or noise in an adjacent cell cannot establish cash.
    """
    text = re.sub(r"^\d{5} ", "", normalize_upper_text(label))
    role = re.fullmatch(r"(SALDOANTERIOR|SALDODODIA|SALDOATUAL|SALDO)"
                        r"(?:[.:\-]*(?:EM)?\(?\d{1,2}/\d{2}(?:/\d{2,4})?\)?)?[.:\-*]*", text.replace(" ", ""))
    return role[1] if role else None


def is_ledger_header(label):
    return (label in {"BANCO DO BRASIL", "EXTRATO DE CONTA CORRENTE", "LANCAMENTOS"}
            or label.startswith(("CLIENTE:", "PERIODO:", "DIA LOTE DOCUMENTO HISTORICO VALOR"))
            or bool(re.fullmatch(r"PAGINA:? *\d+ *(?:/|DE) *\d+|AGENCIA:? *[\d.-]+ CONTA(?: CORRENTE)?:? *[\d.-]+", label)))


def is_pending_deposit(text):
    normalized = normalize_upper_text(text)
    return bool(re.search(r"\b(?:DEPOSITOS? BLOQUEAD(?:O|OS)?\.?|DEPOS CHQ IMAGEM \d+ DIAS?)\b", normalized)
                and re.search(r"\d[\d.]*,\d{2}\s*\*$", normalized))
