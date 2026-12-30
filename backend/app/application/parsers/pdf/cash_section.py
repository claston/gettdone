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
