"""Section, status and ownership evidence for statement cash grids."""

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


_COMPLETED = r"(?:EFETIVAD|EFETUAD|REALIZAD|LIQUIDAD|CONCLUID|PROCESSAD)[OA]"
_UNSETTLED_POSTING = re.compile(
    r"\b(?:(?:CANCELAD|REJEITAD|RECUSAD|PROGRAMAD|BLOQUEAD|PROVISIONAD)[OA]|"
    rf"NAO {_COMPLETED}|(?:STATUS|SITUACAO)\s*[:\-]?\s*(?:AGENDAD[OA]|PENDENTE)|"
    r"EM (?:ANALISE|APROVACAO|PROCESSAMENTO)|"
    r"A (?:CONFIRMAR|COMPENSAR|EFETIVAR|LIQUIDAR|REALIZAR))S?\b"
)


def unsettled_posting(description):
    """Check the complete posting again after attaching each detail line."""
    label = re.sub(r"^\d{3}\s+", "", upper(description))
    # Only an explicitly completed reversal can assign the negative
    # status to its original payment. Consume the entire description.
    if re.fullmatch(rf"(?:ESTORNO|DEVOLUCAO) {_COMPLETED} D[OA] (?:PIX|TED|TRANSFERENCIA|PAGAMENTO) "
                    r"(?:REJEITAD[OA]|RECUSAD[OA]|NAO PROCESSAD[OA])", label):
        return False
    return unsettled_heading(label) or bool(_UNSETTLED_POSTING.search(label))


def unposted_status(text):
    """Flat BB and BTG memos have no separate narrative detail column."""
    return unsettled_posting(text) or bool(re.search(r"\b(?:AGENDAD[OA]|PENDENTE)S?\b", upper(text)))


def explicit_completion(text):
    """A positive execution status contradicts classification as future cash."""
    return bool(re.search(rf"(?<!NAO )\b{_COMPLETED}S?\b", upper(text)))


def counterparty_context(text):
    """Only apply to metadata associated with an account, never posted memos."""
    return bool(re.search(
        r"\b(?:DESTINATARI[OA]|BENEFICIARI[OA]|FAVORECID[OA]|CONTRAPARTE|RECEBEDORA?|PAGADORA?|REMETENTE)\b",
        upper(text)))


def scheduled_title(label):
    # A status inside a memo, a singular payment or a summary is not a section.
    title = upper(label or "").strip(" -:•")
    title = re.sub(r"\s*\(\d+\)$", "", title).rstrip(":")
    if title == "AGENDAMENTOS FUTUROS" or re.match(r"^LANCAMENTOS FUTUROS\b", title):
        return True
    return title.partition(" ")[0].endswith("S") and bool(_UNSETTLED_HEADING.fullmatch(title))
