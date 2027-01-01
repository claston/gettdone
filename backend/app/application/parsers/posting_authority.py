"""Evidence about execution, before projection to a signed cash movement.

The same predicate has different force on a section, on a status cell and
inside a signed posting. A contradiction in the latter cannot erase a row.
"""
import re
from dataclasses import dataclass
from enum import Enum, auto

from app.application.errors import InvalidFileContentError, PdfFinancialValidationError
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.column_mapping import POSTING_DATES, normalize_header

_COMPLETED = r"(?:EFETIVAD|EFETUAD|REALIZAD|LIQUIDAD|CONCLUID|PROCESSAD|CONTABILIZAD|COMPENSAD|EXECUTAD|CONFIRMAD)[OA]"
_SETTLED = rf"(?:{_COMPLETED}|(?:PAG|DEBITAD|CREDITAD|LANCAD)[OA])"
_DENIED = (rf"NAO (?:FOI |HOUVE )?(?:{_SETTLED}|(?:AUTORIZAD|ENVIAD|ACEIT|APROVAD|FINALIZAD|PAGAD)[OA]|"
           r"LIQUIDACAO|EFETIVACAO|DEBITO|CREDITO)")
_STAGE = r"(?:APROVACAO|AUTORIZACAO|CONFIRMACAO|LIQUIDACAO|PAGAMENTO|COMPENSACAO|PROCESSAMENTO|EFETIVACAO|EXECUCAO)"
_WAITING = (r"(?:AGENDAD[OA]|PREVIST[OA]|FUTUR[OA]|PENDENTE|PROGRAMAD[OA]|PROVISIONAD[OA]|SIMULAD[OA]|"
            r"EM (?:ANALISE|APROVACAO|PROCESSAMENTO|AGUARDO|ABERTO)|PROCESSANDO|"
            rf"(?:AGUARDANDO|SUJEIT[OA] A|PENDENTE DE) {_STAGE}|"
            r"A (?:CONFIRMAR|COMPENSAR|EFETIVAR|LIQUIDAR|REALIZAR|PROCESSAR|DEBITAR|CREDITAR))")
_REJECTED = (rf"(?:(?:REJEITAD|RECUSAD|NEGAD|CANCELAD|BLOQUEAD)[OA]|FALHOU|FALHA N[OA] {_STAGE}|"
             rf"SEM (?:EFEITO|SUCESSO|{_STAGE}))")
_DISPUTED = r"(?:CONTESTAD|ESTORNAD|DEVOLVID)[OA]"
_UNRESOLVED = rf"(?:{_DENIED}|{_WAITING}|{_REJECTED}|{_DISPUTED})"
_STATUS = re.compile(rf"\b{_UNRESOLVED}S?\b")
_STATUS_TITLE = re.compile(
    r"(?:status|situacao|estado)(?: financeir[oa]| (?:d[aoe] )?(?:operacao|transacao|lancamento|movimentacao|pagamento|liquidacao))?"
    r"|(?:operation|transaction) status"
)
_SUBJECT = (r"(?:TRANSACOES|OPERACOES|MOVIMENTACOES|LIQUIDACOES|COBRANCAS|TRANSFERENCIAS|COMPRAS|ENTRADAS|"
            r"SAIDAS|PAGAMENTOS|DEBITOS|CREDITOS|LANCAMENTOS|MOVIMENTOS|RECEBIMENTOS)")
_UNIT = (rf"(?:{_SUBJECT}|TRANSACAO|OPERACAO|MOVIMENTACAO|LIQUIDACAO|COBRANCA|TRANSFERENCIA|COMPRA|ENTRADA|"
         r"SAIDA|PAGAMENTO|DEBITO|CREDITO|LANCAMENTO|MOVIMENTO|RECEBIMENTO|ITEM|ITENS|REGISTROS?)")
_NUMBER = rf"\d+(?: {_UNIT})?"
_COUNT = rf"(?:\s*\({_NUMBER}\)|\s*[-–—:]\s*{_NUMBER})?:?"
DECLARED_POSTINGS = re.compile(rf"EXTRATO DE (\d+) {_SUBJECT} {_COMPLETED}S")
POSTED_TITLE = re.compile(rf"{_SUBJECT} {_COMPLETED}S{_COUNT}")
UNPOSTED_TITLE = re.compile(
    rf"(?:AGENDAMENTOS(?: FUTUROS)?|PROXIMOS LANCAMENTOS|PENDENCIAS|{_SUBJECT} "
    rf"(?:{_WAITING}S?|{_DENIED}S|CANCELAD[OA]S|RECUSAD[OA]S|REJEITAD[OA]S))"
    rf"(?: (?:\((?:{_DENIED}S|A CONFIRMAR)\)|[-–—] (?:AINDA )?{_DENIED}S))?{_COUNT}"
)
_UNCERTAIN_TITLE = re.compile(rf"(?:{UNPOSTED_TITLE.pattern}|{POSTED_TITLE.pattern})(?=\s*[-–—:(]|\s+\d|\s+{_UNRESOLVED})")
# The modifying clause ends at the *original* transaction. No second
# predicate, trailing failure or ambiguous question can be consumed here.
_ORIGINAL = re.compile(
    rf"(?:ESTORNO|DEVOLUCAO|REEMBOLSO|TARIFA|TAXA)(?: {_SETTLED}| RECEBID[OA])? D[EOA] "
    rf"(?:PIX|TED|DOC|TRANSFERENCIA|PAGAMENTO|COMPRA|DEBITO|CREDITO)(?: \d+)? "
    rf"(?:{_DENIED}|{_DISPUTED}|(?:CANCELAD|RECUSAD|REJEITAD|AGENDAD)[OA])"
)
_EVENT = r"(?:PIX|TED|DOC|PAGAMENTO|TRANSFERENCIA|COMPRA|DEBITO|CREDITO|LANCAMENTO|ESTORNO|DEVOLUCAO)"
_EXECUTED = re.compile(
    rf"{_EVENT}(?: CREDITO| DEBITO)?(?: \d+)?(?: (?:AGENDAD[OA]|PROGRAMAD[OA]|CONTESTAD[OA])(?: E)?)? "
    rf"(?:FOI )?{_SETTLED}(?:,? (?:E |DEPOIS |POSTERIORMENTE )?CONTESTAD[OA])?\b"
)
_SCHEDULED_INSTRUCTION = re.compile(rf"{_EVENT}(?: \d+)? (?:AGENDAD[OA]|PROGRAMAD[OA])")
_COMPANY = re.compile(r"(?:[\w&.'-]+ )+FUTUR[OA]S? (?:[\w&.'-]+ )*(?:LTDA|ME|EIRELI|S/?A)")
_DETAIL_LABEL = re.compile(r"\s+(?:COMPLEMENTO|DETALHE|REFERENCIA):\s+")


def section_effect(text: str) -> bool | None:
    """True opens posted cash, False excludes. A column header never transitions."""
    label = upper(text)
    if POSTED_TITLE.fullmatch(label):
        return True
    if UNPOSTED_TITLE.fullmatch(label):
        return False
    return None


@dataclass
class PostingScope:
    """One ledger. Page breaks and repeated grids have no transition of their own."""
    excluded: bool = False
    negative: bool = False
    scheduled: int = 0
    unposted: int = 0

    def transition(self, title: str, *, excluded: bool | None = None) -> bool:
        if excluded is None:
            effect = section_effect(title)
            if effect is None:
                if _UNCERTAIN_TITLE.match(upper(title)):
                    raise PdfFinancialValidationError(
                        "Há informações conflitantes no título de uma seção. Confira quais operações foram efetivadas."
                    )
                return False
            excluded = not effect
        # A negative qualifier can continue a previously identified schedule.
        # Outside that context, lack of execution alone proves no schedule.
        label = upper(title)
        schedule = (self.excluded and not self.negative) or bool(
            re.match(rf"(?:AGENDAMENTOS|{_SUBJECT} (?:FUTUR[OA]S|AGENDAD[OA]S))\b", label)
        )
        self.excluded = excluded
        self.negative = bool(re.search(r"\b(?:CANCELAD|REJEITAD|RECUSAD|SIMULAD)[OA]S\b", label)
                             or (not schedule and re.search(rf"\b{_DENIED}S\b", label)))
        return True

    def omit(self, description: str) -> None:
        if _EXECUTED.match(upper(description)):
            raise PdfFinancialValidationError(
                "Uma operação consta como efetivada em outra seção. Confira se houve débito ou crédito no extrato."
            )
        if self.negative:
            self.unposted += 1
        else:
            self.scheduled += 1

    def metrics(self):
        return {k: n for k, n in (("scheduled_entries_excluded", self.scheduled), ("unposted_count", self.unposted)) if n}


def unsettled_posting(description: str) -> bool:
    """Apply the predicate to its subject after joining the occurrence's own cells."""
    label = re.sub(r"^\d{3}\s+", "", upper(description)).rstrip(".")
    parts = _DETAIL_LABEL.split(label)
    label = " ".join([parts[0], *(part for part in parts[1:] if section_effect(part) is None)])
    if not _STATUS.search(label):
        return False
    # A schedule can subsequently be executed. A dispute can follow a real
    # debit. Neither predicate by itself asserts that there was a second leg.
    if _ORIGINAL.fullmatch(label) or _EXECUTED.fullmatch(label):
        return False
    if _COMPANY.fullmatch(label) and not _STATUS.search(re.sub(r"\bFUTUR[OA]S?\b", "", label)):
        return False
    # A narrative annotation or trade name is not an execution column.
    # Do not allow it to swallow a subsequent explicit status.
    if re.fullmatch(rf"{_EVENT}(?: ENVIADO| RECEBIDO)? (?:NOTA|REF\.?|REFERENTE A) {_EVENT} {_UNRESOLVED}", label):
        return False
    if re.fullmatch(rf"{_EVENT}(?: ENVIADO| RECEBIDO)? (?:LOJA|EMPRESA|COMERCIO|OFICINA|MERCADO) "
                    r"(?:AGENDAD[OA]|CANCELAD[OA]|PENDENTE|FUTUR[OA])(?: LTDA| ME| EIRELI| S/?A)?", label):
        return False
    return True


class Execution(Enum):
    POSTED = auto()
    EXCLUDED = auto()
    UNKNOWN = auto()


def execution(text: object) -> Execution:
    """Only the whole dedicated cell is authoritative. Keep question marks."""
    state = upper(text).removesuffix(".")
    if re.fullmatch(rf"{_SETTLED}|SUCESSO|COMPLETED|POSTED|SETTLED|PAID", state):
        return Execution.POSTED
    if re.fullmatch(rf"{_WAITING}|{_DENIED}|{_REJECTED}|CANCELLED|CANCELED|PENDING|SCHEDULED|FAILED", state):
        return Execution.EXCLUDED
    return Execution.UNKNOWN


def include_posting(description: str, statuses) -> bool:
    states = {execution(value) for value in statuses}
    memo = upper(description).rstrip(".")
    if states == {Execution.EXCLUDED}:
        if not (_EXECUTED.match(memo) or _ORIGINAL.fullmatch(memo)):
            return False
    if states == {Execution.POSTED} and _SCHEDULED_INSTRUCTION.fullmatch(memo):
        return True
    if (states and states != {Execution.POSTED}) or unsettled_posting(description):
        raise InvalidFileContentError(
            "Não foi possível confirmar quais operações foram efetivadas. Confira a situação de cada lançamento no arquivo."
        )
    return True


class PostingTable:
    """Bind all execution columns by index, before a mapping can collapse duplicates."""

    def __init__(self, headers: list[str], mapping: dict[str, str]):
        self.header = tuple(upper(h) for h in headers)
        self.excluded = 0
        self.columns = [i for i, h in enumerate(headers) if _STATUS_TITLE.fullmatch(normalize_header(h))]
        self.description = headers.index(mapping["description"])
        self.days = [i for i, h in enumerate(headers) if normalize_header(h) in POSTING_DATES or h == mapping["date"]]

    def posting_date(self, values, parse):
        if any(i >= len(values) or not str(values[i] or "").strip() for i in self.days):
            raise InvalidFileContentError("Falta a data de uma operação. Confira as colunas de data do arquivo.")
        days = {parse(values[i]) for i in self.days}
        if len(days) != 1:
            raise InvalidFileContentError("Há datas diferentes para a mesma operação. Confira a data de lançamento no arquivo.")
        return days.pop()

    def includes(self, values):
        if len(values) == len(self.header) and all(upper(v if v is not None else "") == h
                                                   for v, h in zip(values, self.header, strict=True)):
            return False
        description = values[self.description] if self.description < len(values) else ""
        included = include_posting(description, (values[i] if i < len(values) else None for i in self.columns))
        if not included:
            self.excluded += 1
        return included

    def report(self, transactions, metrics):
        if self.excluded and not transactions:
            raise InvalidFileContentError(
                "O arquivo não contém operações com efetivação confirmada. Confira a situação das operações."
            )
        if self.excluded and metrics is not None:
            metrics["unposted_count"] = self.excluded
