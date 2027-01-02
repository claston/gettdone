"""Evidence about execution, before projection to a signed cash movement.

The same predicate has different force on a section, on a status cell and
inside a signed posting. A contradiction in the latter cannot erase a row.
"""
import re
from dataclasses import dataclass, field
from enum import Enum, auto

from app.application.errors import InvalidFileContentError, PdfFinancialValidationError
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.column_mapping import FIELD_ALIASES, POSTING_DATES, normalize_header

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
_STATUS_SUBJECT = r"(?:operacao|transacao|movimentacao|movimento|lancamento|pagamento|liquidacao|transferencia|pix|compensacao)"
_STATUS_TITLE = re.compile(
    rf"(?:status|situacao|estado) (?:da |do |de )?{_STATUS_SUBJECT}"
    r"(?: financeir[ao]| bancari[ao]| banco| atual| final| origem| (?:via )?(?:pix|ted|doc))?|"
    r"(?:status|situacao|estado)(?: financeir[ao]| bancari[ao]| atual)?|(?:operation|transaction|payment|settlement) status"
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
_EVENT = (r"(?:PIX|TED|DOC|PAGAMENTO|TRANSFERENCIA|COMPRA|DEBITO|CREDITO|LANCAMENTO|ESTORNO|DEVOLUCAO|"
          r"TARIFA|TAXA|REEMBOLSO|BOLETO|SAQUE|DEPOSITO|APLICACAO|RESGATE|OPERACAO|TRANSACAO)")
_INSTRUMENT = r"(?:TRANSFERENCIA VIA (?:PIX|TED|DOC)|PAGAMENTO DE (?:BOLETO|FATURA|TITULO))"
_EXECUTED = re.compile(
    rf"(?:{_INSTRUMENT}|{_EVENT})(?: BANCARI[OA])?"
    r"(?: (?:AGENDAD[OA]|PROGRAMAD[OA]|CONTESTAD[OA]|ENVIAD[OA]|RECEBID[OA])(?: E)?)? "
    rf"(?:(?:DEPOIS|POSTERIORMENTE|JA) )?(?:FOI )?{_SETTLED}(?: (?:E |DEPOIS |POSTERIORMENTE )?CONTESTAD[OA])?\b"
)
_SCHEDULED_INSTRUCTION = re.compile(rf"{_EVENT} (?:AGENDAD[OA]|PROGRAMAD[OA])")
_SCHEDULE_SUBJECT = re.compile(rf"(?:{_INSTRUMENT}|{_EVENT}) (?:AGENDAMENTO|PROGRAMACAO|AGENDAD[OA]|PROGRAMAD[OA])\b")
_PRIOR_STATUS = re.compile(
    rf"(?:\b(?:REF|REFERENCIA|REFERENTE A)|^(?:ESTORNO|TARIFA|REEMBOLSO|DEVOLUCAO) AGENDAMENTO DE) "
    rf"(?:{_INSTRUMENT}|{_EVENT}) (?:ANTERIOR|ORIGINAL) (?:COM )?STATUS (?:EM FILA|FALHA)\b"
)
_COMPANY = re.compile(r"(?:[\w&']+ )+FUTUR[OA]S? (?:[\w&']+ )*(?:LTDA|ME|EIRELI|S ?A)")
_DETAIL_LABEL = re.compile(r" (COMPLEMENTO|DETALHE|REFERENCIA) *: *")
_SEPARATORS = re.compile(r"[\s.:;,|/\\#()\[\]{}*–—−-]+")
_IDENTIFIER = re.compile(r"(?=[A-Z0-9]*[0-9])[A-Z0-9]+")
_CODE_LABEL = re.compile(r"COD(?:IGO)?|DOC(?:UMENTO)?|REF(?:ERENCIA)?|NSU|ID|NRO|NO|N°|NUMERO|BANCO|BCO|AUT(?:ENTICACAO)?|PEDIDO")
_SUBJECT_WORD = re.compile(_EVENT)
_SPLIT_WORD = re.compile(rf"{_EVENT}|{_SETTLED}|{_UNRESOLVED}|NAO")
_CONFIRMATION = re.compile(rf"\b{_SETTLED}S?\b")
_NEGATED = re.compile(rf"\b{_DENIED}S?\b")
_CITATION = re.compile(
    r"\b(?:REF|REFERENCIA|REFERENTE|NOTA|FAVORECID[OA]|PAGADOR|BENEFICIARI[OA]|DESTINATARI[OA]|PARA|"
    r"DE OUTR[OA]|LOJA|EMPRESA|COMERCIO|OFICINA|MERCADO|(?:ESTORNO|DEVOLUCAO|REEMBOLSO|TARIFA|TAXA) D[EOA])\b"
)
_QUALIFIER = re.compile(r"(?:AGENDAD|PROGRAMAD|CONTESTAD|ENVIAD|RECEBID|BANCARI)[OA]")


def _identifiers(words, index, *, prefix=False):
    """Read adjacent identifiers, never an unnumbered reference to another event."""
    doc = reference = None
    while index < len(words):
        pos = index
        if _CODE_LABEL.fullmatch(words[pos]):
            pos += 1
        if pos == len(words) or not _IDENTIFIER.fullmatch(words[pos]):
            break
        if prefix and words[index] == "DOC":
            doc = index
        if not prefix and words[index] in {"REF", "REFERENCIA"}:
            reference = index
        index = pos + 1
    # DOC may itself be the instrument. Look past the whole identifier,
    # including check digits, before deciding there is another subject.
    if doc is not None and (index == len(words) or not _SUBJECT_WORD.fullmatch(words[index])):
        return doc
    if reference is not None and index < len(words) and _SUBJECT_WORD.fullmatch(words[index]):
        return reference
    return index


def _predicate_label(description):
    """A read-only view of one occurrence. Keep the original text for S2 and OFX."""
    # NFKD decomposes the ordinal indicator in Nº into a lower-case o.
    text = re.sub(r"\bN\.?[o°](?=\W|\d|$)", "NO ", upper(description))
    parts = _DETAIL_LABEL.split(text)
    fragments = [parts[0]]
    for key, value in zip(parts[1::2], parts[2::2], strict=True):
        if section_effect(value) is None:
            # A reference can name a different event. A detail can finish the verb.
            fragments.extend(("REF" if key == "REFERENCIA" else "", value))
    words = []
    text = re.sub(r"\b([A-Z]+)-(?=\d)", lambda m: m[0] if _SPLIT_WORD.fullmatch(m[1]) else m[1],
                  " ".join(fragments))
    # A single letter after a hyphen can be the check digit (00.128-X).
    text = re.sub(r"(?<=\d)-(?=[A-Z]\b)", "", text)
    for word in _SEPARATORS.split(text):
        if not word:
            continue
        if words and _SPLIT_WORD.fullmatch(words[-1] + word):
            words[-1] += word
        else:
            words.append(word)
    start = _identifiers(words, 0, prefix=True)
    if start >= len(words):
        return ""
    if not _SUBJECT_WORD.fullmatch(words[start]):
        return " ".join(words[start:])
    tail = _identifiers(words, start + 1)
    if tail < len(words) and words[tail] in {"CREDITO", "DEBITO"}:
        tail = _identifiers(words, tail + 1)
    subject = [words[start]]
    if tail + 1 < len(words) and re.fullmatch(_INSTRUMENT, " ".join([*subject, *words[tail:tail + 2]])):
        subject.extend(words[tail:tail + 2])
        tail = _identifiers(words, tail + 2)
    if tail < len(words) and _QUALIFIER.fullmatch(words[tail]):
        subject.append(words[tail])
        tail = _identifiers(words, tail + 1)
    end = len(words)
    if end - tail >= 2 and _CODE_LABEL.fullmatch(words[-2]) and _IDENTIFIER.fullmatch(words[-1]):
        end -= 2
    return " ".join([*subject, *words[tail:end]])


def starts_posting(description):
    return bool(re.match(rf"{_EVENT}\b", _predicate_label(description)))


def _conflicts_with_exclusion(label):
    if _EXECUTED.match(label) or _CONFIRMATION.match(label):
        return True
    # An unresolved affirmative in the governing clause is enough to stop
    # exclusion, never to publish a movement. A cited event has its own scope.
    if re.search(r" (?:LTDA|ME|EIRELI|S ?A)$", label):
        return False
    clause = _CITATION.split(label, maxsplit=1)[0]
    return bool(_CONFIRMATION.search(_NEGATED.sub("", clause)))


def explicit_completion(description):
    return _conflicts_with_exclusion(_predicate_label(description))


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
    _fragments: list[str] = field(default_factory=list, init=False, repr=False)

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
        self.finish_omission()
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

    def start_omission(self, description: str) -> None:
        """A wrapped memo is one occurrence. Count it only after its final fragment."""
        self.finish_omission()
        self._fragments.append(description)

    def extend_omission(self, detail: str) -> None:
        if self._fragments:
            self._fragments.append(detail)
        elif explicit_completion(detail):
            raise PdfFinancialValidationError(
                "Não foi possível associar a confirmação de uma operação. Confira as linhas do extrato."
            )

    def finish_omission(self) -> None:
        if self._fragments:
            self.omit(" ".join(self._fragments))
            self._fragments.clear()

    def omit(self, description: str) -> None:
        if explicit_completion(description):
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
    return _unsettled(_predicate_label(description))


def _unsettled(label):
    # Explicit status on an instruction can contradict an apparent confirmation.
    # Neither a company named Falha nor the word Agendamento alone is a status.
    if (_SCHEDULE_SUBJECT.match(label)
            and re.search(r"\bSTATUS (?:EM FILA|FALHA)\b", _PRIOR_STATUS.sub("", label))):
        return True
    executed = _EXECUTED.match(label)
    if executed and label[executed.end():].lstrip().startswith("?"):
        return True
    if not _STATUS.search(label) or re.fullmatch(r"SIMULAD[AO] (?:INDUSTRIA|COMERCIO|SERVICOS)(?: LTDA)?", label):
        return False
    # A schedule can subsequently be executed. A dispute can follow a real
    # debit. Neither predicate by itself asserts that there was a second leg.
    if _ORIGINAL.fullmatch(label) or (executed and not _STATUS.search(label, executed.end())):
        return False
    if _COMPANY.fullmatch(label) and not _STATUS.search(re.sub(r"\bFUTUR[OA]S?\b", "", label)):
        return False
    # A narrative annotation or trade name is not an execution column.
    # Do not allow it to swallow a subsequent explicit status.
    if re.fullmatch(rf"{_EVENT}(?: ENVIADO| RECEBIDO)? (?:NOTA|REF\.?|REFERENTE A) {_EVENT} {_UNRESOLVED}", label):
        return False
    if re.fullmatch(rf"{_EVENT}(?: ENVIADO| RECEBIDO)? (?:LOJA|EMPRESA|COMERCIO|OFICINA|MERCADO) "
                    r"(?:AGENDAD[OA]|CANCELAD[OA]|PENDENTE|FUTUR[OA])(?: LTDA| ME| EIRELI| S ?A)?", label):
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
    if re.fullmatch(rf"{_WAITING}|{_DENIED}|{_REJECTED}|CANCELLED|CANCELED|PENDING|SCHEDULED|"
                    r"FAILED|DECLINED|REJECTED|PROCESSING|SEM EFEITO FINANCEIRO", state):
        return Execution.EXCLUDED
    return Execution.UNKNOWN


def include_posting(description: str, statuses) -> bool:
    states = {execution(value) for value in statuses}
    memo = _predicate_label(description)
    # A negative status on a row describing the reversal of a rejected
    # instruction leaves two possible subjects for that status.
    if states == {Execution.EXCLUDED} and not (_conflicts_with_exclusion(memo) or _ORIGINAL.fullmatch(memo)):
        return False
    if states == {Execution.POSTED} and _SCHEDULED_INSTRUCTION.fullmatch(memo):
        return True
    if (states and states != {Execution.POSTED}) or _unsettled(memo):
        raise InvalidFileContentError(
            "Não foi possível confirmar quais operações foram efetivadas. Confira a situação de cada lançamento no arquivo."
        )
    return True


_TITLE = re.compile(
    r"(?:relatorio de )?(?:somente |apenas )?"
    r"(?:(?:(?:situacao|status) d[ao]s )?(?:operacoes|transacoes|movimentacoes|pagamentos|transferencias|lancamentos)"
    rf"|(?:situacao|status)(?: d[ao] {_STATUS_SUBJECT})?) (.+)"
)
_SCOPE_ERROR = (
    "Não foi possível confirmar quais operações movimentaram a conta. "
    "Confira os lançamentos no extrato bancário."
)
_ROLES = {normalize_header(alias): role for role, aliases in FIELD_ALIASES.items() for alias in aliases}


def _roles(headers: list[str]) -> list[str]:
    return ["status" if _STATUS_TITLE.fullmatch(h) else _ROLES.get(h.removesuffix(" r"), h) for h in headers]


def check_statement_preamble(rows: list[list[object]]) -> None:
    """Only explicit spreadsheet titles above the header can qualify the whole table."""
    for row in rows:
        title = normalize_header(" ".join(str(v) for v in row if v is not None))
        scope = _TITLE.fullmatch(title)
        if (scope and execution(scope[1].removesuffix("s")) is Execution.EXCLUDED) or title in {
            "simulacao", "simulacao sem efeito financeiro", "relatorio de vendas", "relatorio de pedidos",
        }:
            raise InvalidFileContentError(_SCOPE_ERROR)


_UF = frozenset("AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split())


class PostingTable:
    """Bind all execution columns by index, before a mapping can collapse duplicates."""

    def __init__(self, headers: list[str], mapping: dict[str, str]):
        self.header = tuple(upper(h) for h in headers)
        self.labels = [normalize_header(h) for h in headers]
        self.roles = _roles(self.labels)
        self.excluded = 0
        self.columns = [i for i, h in enumerate(headers) if _STATUS_TITLE.fullmatch(normalize_header(h))]
        commercial = any(re.fullmatch(r"(?:status|situacao|estado) (?:da venda|do pedido)", h) for h in self.labels)
        order = bool({"pedido", "numero do pedido"} & set(self.labels))
        generic = all(self.labels[i] in {"status", "situacao", "estado"} for i in self.columns)
        if generic and ((commercial and ("produto" in self.labels or order)) or (order and "produto" in self.labels)):
            raise InvalidFileContentError(_SCOPE_ERROR)

        self.amount_basis = {}
        self._check_basis(self.labels)
        self.state_roles = {}
        self.description = headers.index(mapping["description"])
        self.days = [i for i, h in enumerate(headers) if normalize_header(h) in POSTING_DATES or h == mapping["date"]]

    def _check_basis(self, labels):
        # An unqualified repeat can abbreviate the original title. Two
        # explicit and different monetary bases cannot share one mapping.
        for index, label in enumerate(labels):
            if self.roles[index] == "amount" and (basis := re.search(r"\b(bruto|liquido)\b", label)):
                if self.amount_basis.setdefault(index, basis[1]) != basis[1]:
                    raise InvalidFileContentError(
                        "A coluna de valor alterna entre bruto e líquido. Confira qual valor movimentou a conta."
                    )

    def posting_date(self, values, parse):
        if any(i >= len(values) or not str(values[i] or "").strip() for i in self.days):
            raise InvalidFileContentError("Falta a data de uma operação. Confira as colunas de data do arquivo.")
        days = {parse(values[i]) for i in self.days}
        if len(days) != 1:
            raise InvalidFileContentError("Há datas diferentes para a mesma operação. Confira a data de lançamento no arquivo.")
        return days.pop()

    def includes(self, values):
        if len(values) == len(self.roles) and not str(values[self.days[0]]).strip()[:1].isdigit():
            if tuple(upper(v if v is not None else "") for v in values) == self.header:
                return False
            # Only a repeated status-bearing grid can abbreviate its labels.
            # Keep the original strict mapping for ordinary amount tables.
            labels = [normalize_header(str(v or "")) for v in values]
            if self.columns and _roles(labels) == self.roles:
                self._check_basis(labels)
                return False
        description = values[self.description] if self.description < len(values) else ""
        states = []
        for i in self.columns:
            value = values[i] if i < len(values) else None
            if self.labels[i] == "estado":
                geographic = upper(value) in _UF
                if self.state_roles.setdefault(i, geographic) != geographic:
                    raise InvalidFileContentError(_SCOPE_ERROR)
                if geographic:
                    continue
            states.append(value)
        if upper(description) in {"SALDO ANTERIOR", "SALDO INICIAL"} and not any(upper(v or "") for v in states):
            return True
        included = include_posting(description, states)
        if not included:
            self.excluded += 1
        return included

    def report(self, transactions, metrics):
        if self.excluded and not transactions:
            raise InvalidFileContentError(
                "Não foi possível identificar operações efetivadas no arquivo. Confira a situação das operações."
            )
        if self.excluded and metrics is not None:
            metrics["unposted_count"] = self.excluded
