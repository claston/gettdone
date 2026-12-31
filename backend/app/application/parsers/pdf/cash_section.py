"""Section titles that cannot establish posted cash activity."""

import re

from app.application.normalization.text import normalize_upper_text as upper

_UNSETTLED_HEADING = re.compile(
    r"^(?:AGENDAMENTOS?|PENDENCIAS|FUTUR[OA]S|PROXIMOS LANCAMENTOS|"
    r"(?:(?:(?:TRANSAC|OPERAC|MOVIMENTAC|LIQUIDAC)(?:AO|OES)|COBRANCAS?|TRANSFERENCIAS?|COMPRAS?|"
    r"ENTRADAS?|SAIDAS?|PAGAMENTOS?|DEBITOS?|CREDITOS?|LANCAMENTOS?|MOVIMENTOS?|PIX) )?"
    r"(?:FUTUR[OA]S?|AGENDAD[OA]S?|PENDENTES?|PREVIST[OA]S?|PROVISIONAD[OA]S?|"
    r"A (?:CONFIRMAR|REALIZAR|COMPENSAR|EFETIVAR)|EM PROCESSAMENTO|NAO EFETIVAD[OA]S?))\b"
)


def unsettled_heading(text):
    return bool(_UNSETTLED_HEADING.match(upper(text).strip(" -:•")))


def unposted_status(text):
    """A payment status can contradict the role suggested by a cash grid."""
    label = re.sub(r"^\d{3}\s+", "", upper(text))
    return unsettled_heading(label) or bool(re.search(
        r"\b(?:NAO (?:EFETIVAD|REALIZAD|CONCLUID)|CANCELAD|RECUSAD|PROGRAMAD|AGENDAD)[OA]S?\b"
        r"|\bPENDENTES?\b", label))


_UNSETTLED_POSTING = re.compile(
    r"\b(?:CANCELAD[OA]|REJEITAD[OA]|BLOQUEAD[OA]|PROVISIONAD[OA]|"
    r"NAO (?:EFETIVAD[OA]|REALIZAD[OA]|CONCLUID[OA]|PROCESSAD[OA])|EM (?:ANALISE|APROVACAO|PROCESSAMENTO)|"
    r"A (?:CONFIRMAR|COMPENSAR|EFETIVAR|LIQUIDAR|REALIZAR))S?\b"
)


def unsettled_posting(description):
    """Check the complete posting again after attaching each detail line."""
    return unsettled_heading(description) or bool(_UNSETTLED_POSTING.search(upper(description)))


def scheduled_title(label):
    # A status inside a memo, a singular payment or a summary is not a section.
    title = upper(label or "").strip(" -:•")
    title = re.sub(r"\s*\(\d+\)$", "", title).rstrip(":")
    if title == "AGENDAMENTOS FUTUROS" or re.match(r"^LANCAMENTOS FUTUROS\b", title):
        return True
    return title.partition(" ")[0].endswith("S") and bool(_UNSETTLED_HEADING.fullmatch(title))
