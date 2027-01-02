"""Owner declarations and settlement evidence in the oriented InfinitePay grid."""
import re

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.statement_owner import ACCOUNT_ERROR
from app.application.parsers.pdf.verified_statements import fail
from app.application.parsers.posting_authority import section_effect as common_section_effect

# Same baseline as the reader uses to pair time and signed value.
ROW = .008
STATUS_ERROR = ("Não foi possível confirmar quais operações foram efetivadas. "
                "Confira a situação dos lançamentos no extrato da conta.")
OWNER_ERROR = ("Não foi possível associar todos os detalhes aos lançamentos. "
               "Confira as datas e os horários no extrato.")
_STATUS = re.compile(r"(?:SITUACAO|STATUS)\b(?: DA (?:OPERACAO|TRANSACAO))?\s*[:\-]?\s*(.*)")
_SETTLED = re.compile(r"(?:CONCLUID|LIQUIDAD|EFETIVAD|REALIZAD|EFETUAD)[AO]S?")
_UNSETTLED = re.compile(
    r"(?:(?:NAO (?:REALIZAD|EFETIVAD|LIQUIDAD|CONCLUID|EFETUAD)|CANCELAD|RECUSAD|SIMULAD|"
    r"AGENDAD|PREVIST|FUTUR|EXCLUID|NEGAD|REJEITAD)[AO]S?|PENDENTES?(?: DE (?:REPASSE|LIQUIDACAO|PAGAMENTO))?|"
    r"AGUARDANDO LIQUIDACAO|"
    r"EM (?:ANALISE|PROCESSAMENTO)|SEM EFEITO FINANCEIRO|SIMULACAO)"
)
_SUBJECT = r"(?:MOVIMENTACOES|TRANSACOES|OPERACOES|LANCAMENTOS|PAGAMENTOS|TRANSFERENCIAS|VENDAS|PEDIDOS)"
_SECTION = re.compile(rf"(?:INFINITEPAY )?(?:RELATORIO DE )?(?:SOMENTE |APENAS )?{_SUBJECT}\s*[-:–]?\s+(.+)")
_TYPE = re.compile(r"(?:PIX|PAGAMENTO|TRANSFERENCIA|OPERACAO|TRANSACAO|VENDA) (.+)")
# NFKD expands the ordinal indicator in 'Nº' to lowercase 'o'.
_NUMBER = r"(?:N(?:[Oo°]|UMERO)?\.?\s*:?\s*)?([0-9*X•][0-9*X• ./\-]*[0-9X*•]|[0-9])"
_LABEL = re.compile(r"(?:NUMERO DA )?(CONTA(?: DE PAGAMENTO| CORRENTE| POUPANCA)?|C/C|CC|CARTEIRA|"
                    r"AGENCIA|AG\.?|BANCO|INSTITUICAO|CODIGO DO BANCO)\b\s*[:.\-]?\s*(.*)")
_PAIR = re.compile(rf"(?:AGENCIA|AG\.?)\s*:?\s*{_NUMBER}\s*[|, ]+\s*((?:CONTA|C/C|CC)\b.*)")


def _effect(value):
    if _SETTLED.fullmatch(value):
        return True
    if _UNSETTLED.fullmatch(value):
        return False
    # Including 'estornada' alone: neither a second posting nor proof of no effect.
    fail(STATUS_ERROR)


def section_effect(text):
    common = common_section_effect(text)
    if common is not None:
        return common
    if re.fullmatch(r"(?:INFINITEPAY )?SIMULACAO(?: DE .+| SEM EFEITO FINANCEIRO)?", text):
        return False
    match = _SECTION.fullmatch(text)
    if match and re.fullmatch(r"ESTORNAD[AO]S", match[1]):
        fail(STATUS_ERROR)
    if match and (_SETTLED.fullmatch(match[1]) or _UNSETTLED.fullmatch(match[1])):
        return _effect(match[1])
    return None


def posting_effect(cells, *, status_x, type_x, name_x, section, top):
    """Read the status column or labelled supplements, never search free history."""
    states = set()
    history, evidence = [], []
    column_seen = False
    for cell in cells:
        text = upper(cell.text)
        x = cell.bbox["left"]
        if status_x is not None and abs(x - status_x) < .04:
            if column_seen or abs(cell.bbox["top"] - top) >= ROW:
                fail(STATUS_ERROR)
            column_seen = True
            states.add(_effect(text))
            evidence.append(cell)
        elif (match := _STATUS.fullmatch(text)) and (
            ":" in text or name_x is None or abs(x - name_x) >= .04
        ):
            states.add(_effect(match[1]))
            evidence.append(cell)
        else:
            if type_x is not None and abs(x - type_x) < .04:
                match = _TYPE.fullmatch(text)
                if _UNSETTLED.fullmatch(match[1] if match else text):
                    states.add(False)
            history.append(cell)
    if status_x is not None and not column_seen:
        fail(STATUS_ERROR)
    if section is not None:
        states.add(section)
    if len(states) > 1:
        fail(STATUS_ERROR)
    return False not in states, history, evidence


def _read_account(owner, cell, text, lines):
    if pair := _PAIR.fullmatch(text):
        owner.observe("bank_branch", pair[1])
        text = pair[2]
    match = _LABEL.fullmatch(text)
    if not match:
        return set()
    label, raw = match.groups()
    ids = {cell.id}
    if not raw:
        right = sorted((c for c in lines if c.bbox["left"] > cell.bbox["left"]
                        and abs(c.bbox["top"] - cell.bbox["top"]) < ROW), key=lambda c: c.bbox["left"])
        if right and re.fullmatch(_NUMBER, upper(right[0].text)):
            if len(right) > 1 and re.fullmatch(_NUMBER, upper(right[1].text)):
                fail(ACCOUNT_ERROR)
            value = right[0]
        else:
            # Stacked labels: only the next cell of this column can supply the value.
            value = next((c for c in lines if c.bbox["top"] > cell.bbox["top"] + ROW
                          and abs(c.bbox["left"] - cell.bbox["left"]) < .04), None)
            if not value or not re.fullmatch(_NUMBER, upper(value.text)):
                fail(ACCOUNT_ERROR)
        raw = upper(value.text)
        ids.add(value.id)
    if label in {"BANCO", "INSTITUICAO", "CODIGO DO BANCO"}:
        owner.observe("bank_code" if raw.isdigit() else "bank", raw)
    elif number := re.fullmatch(_NUMBER, raw):
        if label in {"AG", "AG.", "AGENCIA"}:
            owner.observe("bank_branch", number[1])
        else:
            owner.observe("account_number", number[1])
            if label.startswith("CONTA "):
                owner.observe("kind", label)
    elif ":" in text:
        fail(ACCOUNT_ERROR)
    else:
        return set()
    return ids


def check_unpositioned(text):
    if _STATUS.fullmatch(text) or section_effect(text) is False:
        fail(STATUS_ERROR)
    if _LABEL.fullmatch(text):
        fail(ACCOUNT_ERROR)


def grid_scope(lines, texts, time_x, owner):
    """Separate the owner's headings from counterparty details in posting columns."""
    boundaries, ignored = {}, set()
    headings = [c.bbox["top"] for c in lines if texts[c.id] == "HORA"]
    status_columns = [c for c in lines if (match := _STATUS.fullmatch(texts[c.id])) and not match[1]
                      and any(abs(c.bbox["top"] - h) < ROW for h in headings)]
    if len(status_columns) not in (0, len(headings)):
        fail(STATUS_ERROR)
    status_x = status_columns[0].bbox["left"] if status_columns else None
    if any(abs(c.bbox["left"] - status_x) >= .04 for c in status_columns):
        fail(STATUS_ERROR)
    ignored.update(c.id for c in status_columns)
    declared = None
    # In a repeated table, a header following a closing control is also owner evidence.
    closed = True
    for cell in lines:
        x, y = cell.bbox["left"], cell.bbox["top"]
        text = texts[cell.id]
        if re.fullmatch(r"\d{2}:\d{2}", text) and abs(x - time_x) < .04:
            closed = False
        if text == "SALDO DO DIA":
            closed = True
        status = _STATUS.fullmatch(text)
        if status_x is not None and y >= headings[0] - ROW and abs(x - status_x) < .04:
            continue
        preamble = y < headings[0] - ROW
        if not (preamble or x < time_x + .045 or closed):
            # A new declaration between rows must never become a wrapped memo.
            if _LABEL.fullmatch(text) and ":" in text and re.search(r"\d", text):
                fail(ACCOUNT_ERROR)
            continue
        if preamble:
            if holder := re.fullmatch(r"TITULAR\s*:\s*(.+)", text):
                owner.observe("holder", holder[1])
            for document in re.finditer(r"\b(CPF|CNPJ)\s*:?\s*([\d./*X•-]+)", text):
                owner.observe(document[1], re.sub(r"[./-]", "", document[2]))
        if ids := _read_account(owner, cell, text, lines):
            ignored.update(ids)
            if not preamble:
                boundaries[cell.id] = None
            continue
        if status:
            if not _effect(status[1]):
                fail(STATUS_ERROR)
            declared = True
            ignored.add(cell.id)
        effect = section_effect(text)
        if effect is not None:
            if preamble:
                if not effect:
                    fail(STATUS_ERROR)
                declared = effect
            else:
                boundaries[cell.id] = effect
        elif _UNSETTLED.fullmatch(text):
            fail(STATUS_ERROR)
    return status_x, boundaries, ignored, declared
