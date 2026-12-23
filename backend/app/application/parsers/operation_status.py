"""Resolve financial effect from the current record before mapping cells by name."""
import re
from collections.abc import Sequence

from app.application.errors import InvalidFileContentError
from app.application.normalization.text import normalize_upper_text
from app.application.parsers.column_mapping import FIELD_ALIASES, normalize_header

# Match whole roles. In particular, "Status de conciliação" is independent,
# and an unqualified "Estado" may just be a geographic field.
_SUBJECT = r"(?:operacao|transacao|movimentacao|movimento|lancamento|pagamento|liquidacao|transferencia|pix|compensacao)"
_FINANCIAL = re.compile(
    rf"(?:status|situacao|estado) (?:da |do |de )?{_SUBJECT}"
    r"(?: financeir[ao]| bancari[ao]| banco| atual| final| origem| (?:via )?(?:pix|ted|doc))?|"
    r"(?:status|situacao)(?: financeir[ao]| bancari[ao]| atual)?|(?:transaction|payment|settlement) status"
)
_POSTED = re.compile(r"(?:efetivad|liquidad|compensad|concluid|realizad|efetuad|pag|creditad|debitad)[ao]|posted|settled|completed")
_UNPOSTED = re.compile(
    r"(?:cancelad|recusad|simulad|agendad|rejeitad|negad|previst|futur)[ao]s?|"
    r"nao (?:efetivad|realizad|efetuad|liquidad|concluid|compensad|pag)[ao]s?|"
    r"pendentes?(?: de (?:pagamento|liquidacao|repasse|compensacao))?|"
    r"aguardando (?:pagamento|liquidacao|compensacao)|processando|em (?:processamento|analise)|"
    r"simulacao|sem efeito financeiro|cancell?ed|declined|pending|scheduled|processing|rejected"
)
_TITLE = re.compile(
    r"(?:relatorio de )?(?:somente |apenas )?"
    r"(?:(?:(?:situacao|status) d[ao]s )?(?:operacoes|transacoes|movimentacoes|pagamentos|transferencias|lancamentos)"
    rf"|(?:situacao|status)(?: d[ao] {_SUBJECT})?) (.+)"
)
_SCOPE_ERROR = (
    "Não foi possível confirmar quais operações movimentaram a conta. "
    "Confira os lançamentos no extrato bancário."
)
NO_POSTINGS = "O arquivo não contém operações efetivadas. Confira o período e a situação das operações no extrato."
_ROLES = {normalize_header(alias): role for role, aliases in FIELD_ALIASES.items() for alias in aliases}


def has_financial_status(headers: list[str]) -> bool:
    return any(_FINANCIAL.fullmatch(normalize_header(h)) for h in headers)


def _roles(headers: list[str]) -> list[str]:
    return ["status" if _FINANCIAL.fullmatch(h) else _ROLES.get(h.removesuffix(" r"), h) for h in headers]


def check_statement_preamble(rows: list[list[object]]) -> None:
    """Only explicit spreadsheet titles above the header can qualify the whole table."""
    for row in rows:
        title = normalize_header(" ".join(str(v) for v in row if v is not None))
        scope = _TITLE.fullmatch(title)
        if (scope and _UNPOSTED.fullmatch(scope[1])) or title in {
            "simulacao", "simulacao sem efeito financeiro", "relatorio de vendas", "relatorio de pedidos",
        }:
            raise InvalidFileContentError(_SCOPE_ERROR)


class OperationStatus:
    def __init__(self, headers: list[str], field_map: dict[str, str]):
        labels = [normalize_header(h) for h in headers]
        self.roles = _roles(labels)
        self.date_index = headers.index(field_map["date"])
        self.description_index = headers.index(field_map["description"])
        # A dictionary would silently merge identical status headers.
        self.indices = [i for i, role in enumerate(self.roles) if role == "status"]
        commercial = any(re.fullmatch(r"(?:status|situacao) (?:da venda|do pedido)", h) for h in labels)
        order = bool({"pedido", "numero do pedido"} & set(labels))
        generic = self.indices and all(labels[i] in {"status", "situacao"} for i in self.indices)
        if (commercial and not self.indices and ("produto" in labels or order)) or (order and "produto" in labels and generic):
            raise InvalidFileContentError(_SCOPE_ERROR)

    def effect(self, values: Sequence[object], line: int) -> bool | None:
        """True confirms a posting, False skips a record, None preserves the existing control selector."""
        if self.date_index < len(values) and not str(values[self.date_index]).strip()[:1].isdigit():
            if _roles([normalize_header(str(v or "")) for v in values]) == self.roles:
                return False
        if not self.indices:
            return None
        if len(values) > len(self.roles) and any(str(v).strip() for v in values[len(self.roles):] if v is not None):
            raise _uncertain(line)
        states = {normalize_upper_text(values[i]).lower() if i < len(values) and values[i] is not None else ""
                  for i in self.indices}
        if all(_UNPOSTED.fullmatch(s) for s in states):
            return False
        # Only an exact opening label is a control. A longer posted memo can mention the balance.
        memo = str(values[self.description_index]) if self.description_index < len(values) else ""
        opening = memo.strip().lower().startswith("saldo") and normalize_header(memo) in {"saldo anterior", "saldo inicial"}
        if opening and states == {""}:
            return None
        if all(_POSTED.fullmatch(s) for s in states):
            return None if opening else True
        raise _uncertain(line)


def _uncertain(line: int) -> InvalidFileContentError:
    return InvalidFileContentError(
        f"Não foi possível confirmar a situação da operação na linha {line}. "
        "Confira no extrato se ela foi efetivada e qual valor foi lançado."
    )
