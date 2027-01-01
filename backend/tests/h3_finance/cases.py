"""Small ledgers and metamorphic variants. Every effect is declared before serialization."""

from dataclasses import dataclass
from datetime import date

from . import monetary, postings, sicoob
from .oracle import Bounds, Document, Fact, ScopedDocument
from .ownership import CASES as OWNERSHIP
from .statements import PROPERTIES, statement

DAY = date(2026, 3, 7)


@dataclass(frozen=True)
class Scenario:
    kind: str
    fmt: str = "csv"
    cents: int = 2137
    day: date = DAY
    memo: str = "Pix recebido"
    more: tuple[int, ...] = ()
    header: str = "Situação"
    variant: int = 0
    diagnostic: bool = False

    @property
    def name(self):
        return f"{self.kind}-{self.fmt}-{self.variant}"


def codes(*numbers):
    return frozenset(f"PF{i:02}" for i in numbers)


def money(cents):
    return f"{'-' if cents < 0 else ''}{abs(cents) // 100},{abs(cents) % 100:02}"


# State, effect on the primary occurrence and contracts. Never parse the state string.
TABLE = {
    "posted": ("Efetivada", "keep", (5,)),
    "pair": ("Efetivada", "reverse", (3, 9, 10, 19)),
    "twins": ("Efetivada", "repeat", (10,)),
    "cancel": ("Cancelada", "mixed", (1, 3, 14)),
    "punctuation": ("Cancelada.", "mixed", (1, 3, 14)),
    "pending": ("Pendente", "mixed", (1, 3, 14)),
    "execution_conflict": ("Pendente", "hold", (1, 5, 12)),
    "question": ("Cancelada?", "hold", (12,)),
    "conflict": ("Efetivada", "hold", (5, 12)),
    "admin": ("Efetivada", "keep", (5, 14)),
    "balance": ("Efetivada", "keep", (5, 16)),
    "direction": ("Efetivada", "keep", (17,)),
    "reheader": ("Efetivada", "reverse", (3, 5, 10)),
    "opening": ("Efetivada", "keep", (5, 15)),
    "links": ("Efetivada", "links", (9, 10, 19)),
}


def table(s):
    state, effect, properties = TABLE[s.kind]
    day = s.day.isoformat()
    first = Fact(day, s.cents, "Pagamento anterior" if s.kind == "direction" else s.memo, "315")
    tail = tuple(Fact(day, n, "Crédito avulso", str(400 + i)) for i, n in enumerate(s.more))
    if effect in ("mixed", "reverse"):
        tail = (Fact(day, -s.cents, "Estorno Pix", "316", reversal=True), *tail)
    if effect == "links":
        tail = (Fact(day, s.cents, "Crédito distinto", "317"), *tail)
    if effect == "repeat":
        tail = (first, *tail)
    expected = None if effect == "hold" else tail if effect == "mixed" else (first, *tail)
    props = codes(*properties)
    if expected:
        props |= codes(13, 20)
    if s.variant:
        props |= codes(4)

    fields = ["Data", "Descrição", "Valor", "Documento", s.header]
    extra = {"admin": "Status de conciliação", "conflict": s.header, "balance": "Saldo", "direction": "Tipo"}.get(s.kind)
    if extra:
        fields.append(extra)
    rows = [fields]
    if s.kind == "opening":
        rows.append([s.day.strftime("%d/%m/%Y"), "Saldo inicial do período", "500,00", "", "Concluída"])
    balance = 50000
    for i, item in enumerate((first, *tail)):
        balance += item.cents
        row = [s.day.strftime("%d/%m/%Y"), item.memo, money(item.cents), item.ref, "Efetivada" if i else state]
        if extra:
            row.append({"Saldo": money(balance), "Tipo": "Crédito"}.get(extra, "Efetivada" if i else "Cancelada"))
        if s.kind == "reheader" and i == 1:
            rows.append(fields.copy())
        rows.append(row)
    if s.variant == 1:  # Permute columns, add an empty administrative field.
        rows = [[r[2], r[1], r[0], *r[3:], "Nota" if r == fields else ""] for r in rows]
    if s.variant == 2:
        for row in rows:
            if row[0] == "Data":
                row[1] = "DESCRICAO"
        target = rows[2 if s.kind == "opening" else 1]
        target[1] = "  " + target[1].upper().replace(" ", "\n") + "  "
    return Document(expected, props, tuple(tuple(row) for row in rows), opening=50000 if s.kind == "opening" else None)


def report(s):
    if s.kind == "sale":
        expected = ()
        pages = (
            (
                "Adquirente Nimbo",
                "Relatório de vendas",
                "Venda Liquidação Produto Bruto Taxa Líquido",
                "07/03/2026 Venda 200,00 6,00 + 194,00",
            ),
        )
        return Document(expected, codes(2), pages)
    if s.kind == "position":
        expected = ()
        pages = (("Posição patrimonial", "Carteira de investimentos", "Data Ativo Valor da posição", "07/03/2026 FUNDO ALFA 975,00"),)
        return Document(expected, codes(18), pages)
    expected = (Fact(DAY.isoformat(), s.cents, "Depósito de vendas"),)
    title = (
        "Banco Brisa",
        "Extrato de conta corrente",
        "Agência 0421 Conta 88421-3",
        "Período de 01/03/2026 a 31/03/2026",
        "Data Histórico Valor Saldo",
    )
    body = ("01/03/2026 SALDO ANTERIOR 500,00", f"07/03/2026 DEPÓSITO DE VENDAS {money(s.cents)} {money(50000 + s.cents)}")
    pages = (title + body,) if not s.variant else (title + body[:1], title + body[1:])
    return Document(expected, codes(13, 14, 15, 16, 20) | (codes(4) if s.variant else codes()), pages)


GRID = {
    "stream": (3, 9, 10),
    "section": (1, 3, 6, 9, 14),
    "early": (3, 9),
    "owners": (7, 12),
    "recipient": (8,),
    "notice": (1, 11),
}


def grid(s):
    first = Fact(DAY.isoformat(), s.cents, "Pix PRAIA Recebido")
    second = Fact("2026-03-08" if s.kind == "early" else first.day, -s.cents, "Estorno SERRA Debitado", reversal=True)
    source = (first,) if s.kind in ("recipient", "notice") else (first, second)
    expected = {"section": (second,), "owners": None, "notice": ()}.get(s.kind, source)
    owner = "" if s.kind == "recipient" else "45678-1"
    props = codes(*GRID[s.kind])
    if expected:
        props |= codes(13, 20)
    if s.variant:
        props |= codes(4)
    cells = [
        ("InfinitePay Relatório de movimentações", 0.03, 0.025),
        ("Gerado em 30 Mar, 2026", 0.03, 0.048),
        ("Período selecionado: 01 Mar, 2026 - 15 Mar, 2026", 0.03, 0.072),
        ("07 Mar, 2026", 0.03, 0.36),
        ("Central de ajuda infinitepay.io", 0.03, 0.96),
    ]
    if s.fmt == "grid":
        # The native reader requires the reconciliation panel. OCR isolates the transaction grid.
        for i, (label, amount) in enumerate(
            (("Saldo inicial", 50000), ("Total de entradas", s.cents), ("Total de saídas", -s.cents), ("Saldo final do período", 50000))
        ):
            top = 0.122 + 0.037 * i
            cells.extend([(label, 0.48, top), (("- " if amount < 0 else "+ ") + money(abs(amount)), 0.91, top)])
        cells.extend([("Saldo do dia", 0.48, 0.72), ("+ 500,00", 0.91, 0.72)])
    if s.kind == "recipient":
        cells.extend([("Favorecido", 0.46, 0.062), ("Agência: 0001 Conta: 45678-1", 0.46, 0.083)])
    else:
        cells.append(("Titular | Agência: 0001 Conta: 45678-1", 0.46, 0.07))
    if s.kind == "owners":
        cells.append(("Titular | Agência: 0001 Conta: 99876-2", 0.46, 0.535))
    if s.kind == "notice":
        cells.extend([("Operações simuladas", 0.03, 0.326), ("Consulte operações efetivadas.", 0.03, 0.91)])
    if s.kind == "section":
        cells.extend([("Transações canceladas", 0.03, 0.326), ("Movimentações concluídas", 0.03, 0.51)])
    if s.kind == "early":
        cells.append(("08 Mar, 2026", 0.03, 0.565))
    columns = ("Data", "Hora", "Tipo de transação", "Nome", "Detalhe", "Valor (R$)")
    cells.extend((name, x, 0.29) for name, x in zip(columns, (0.03, 0.13, 0.23, 0.43, 0.62, 0.91), strict=True))
    for i, item in enumerate(source):
        y = 0.42 + i * (0.2 + 0.004 * s.variant)
        kind, name, detail = item.memo.split()
        cells.extend(
            [
                ("12:43" if i else "09:16", 0.13, y),
                (kind, 0.23, y),
                (name, 0.43 + 0.005 * s.variant, y - (0.019 if i and s.kind == "early" else 0)),
                (detail, 0.62, y),
                (("- " if i else "+ ") + money(s.cents), 0.91, y),
            ]
        )
    if s.variant:
        cells.reverse()
    return Document(expected, props, tuple(cells), owner)


def build(s: Scenario) -> Document:
    if not isinstance(s.day, date) or not s.header.strip() or not s.memo.strip():
        raise ValueError("missing synthetic field")
    if any(type(n) is not int or not 0 < n <= 999999 for n in (s.cents, *s.more)):
        raise ValueError("invalid synthetic movement")
    if s.kind == "clock" and s.fmt == "pdf" and s.variant in range(5):
        from .clocks import ledger

        return ledger()
    if s.fmt == "ocr" and s.kind in sicoob.QUOTED:
        return sicoob.ledger(s.kind, s.variant, s.cents, year=2038)
    if s.fmt == "ocr" and s.kind in sicoob.PAIRS + sicoob.HOLDS:
        return sicoob.ledger(s.kind, s.variant, s.cents)
    if s.fmt == "ocr" and s.kind == "linked_day" and s.variant in (0, 1):
        from .temporal import linked_day

        return linked_day(s.variant)
    if s.fmt == "pdf" and s.kind in ("narrative", "footer", "memo") and s.variant in (0, 1):
        from .narratives import ledger

        return ledger(s.kind, s.variant)
    if s.fmt == "pdf" and s.kind in ("precision", "displaced") and s.variant in (0, 1, 2):
        return postings.position_grid(s.kind, s.variant)
    if s.fmt == "pdf" and s.kind in postings.KINDS and not s.variant:
        return postings.ledger(s.kind)
    if s.fmt == "ocr" and s.kind in ("day", "day_mismatch", "day_tie", "day_missing"):
        from .temporal import ledger as dated_ledger

        return dated_ledger(s.kind, s.variant)
    if s.fmt == "ocr" and s.kind in OWNERSHIP:
        from .ownership import ledger

        return ledger(s.kind, s.variant, s.cents)
    if s.fmt == "ocr" and ((s.kind == "columns" and s.variant in range(4))
                           or (s.kind in ("missing_value", "after_total", "additional") and not s.variant)):
        from .ocr_columns import columns

        return columns(s.kind, s.variant, s.cents)
    if s.fmt == "pdf" and s.kind in ("route_period", "route_crossing", "route_overlap") and s.variant in range(5):
        from .mixed_periods import routed_book

        return routed_book(s.kind, s.variant)
    if s.fmt == "pdf" and s.kind in ("crossing", "gross_difference", "overlap") and s.variant in range(4):
        from .mixed_periods import mixed_book

        return mixed_book(s.kind, s.variant)
    if s.fmt == "pdf" and s.kind in ("pagination", "offsetting") and s.variant in range(10):
        from .pagination import daily_book

        return daily_book(s.cents, s.variant, mismatch=s.kind == "offsetting")
    if s.fmt in ("csv", "xlsx") and s.kind in monetary.KINDS and s.variant in (range(6) if s.kind == "money" else (0,)):
        return monetary.ledger(s)
    if s.fmt in ("csv", "xlsx") and s.kind in TABLE and s.variant in (0, 1, 2):
        return table(s)
    if s.fmt == "pdf" and s.kind in PROPERTIES and s.variant in (0, 1, 2):
        return statement(s)
    if s.fmt == "grid" and s.kind in ("anchored", "unanchored", "offsetting") and s.variant in (0, 1):
        from .intervals import ledger

        return ledger(s.kind, s.variant)
    if s.fmt == "grid" and s.kind == "document" and s.variant in (0, 1):
        from .multiline_cells import document

        return document(s.variant)
    if s.fmt == "grid" and s.kind in ("cells", "neighbors") and s.variant in (0, 1, 2):
        from .multiline_cells import cells, neighbors

        return (cells if s.kind == "cells" else neighbors)(s.variant)
    if s.fmt == "grid" and s.kind in ("cash", "combined", "conflicting") and not s.variant:
        from .balance_scope import UNKNOWN, cash_book
        from .balance_scope import table as cash_table

        bounds = UNKNOWN if s.kind == "conflicting" else Bounds(15000, 11000 + s.cents, "2026-01-09")
        props = codes(13, 18, 20, 21, 22) | (codes(11) if s.kind != "cash" else frozenset())
        rows = cash_table(credit=s.cents, opening=15000 if s.kind == "cash" else 90000,
                          fund_error=int(s.kind == "conflicting"))
        return ScopedDocument(cash_book(s.cents), props, rows, bounds=bounds)
    if s.kind in GRID and (s.fmt == "ocr" or (s.fmt == "grid" and s.kind == "stream")) and s.variant in (0, 1):
        return grid(s)
    if s.fmt == "pdf" and s.kind in ("sale", "position", "deposit") and (not s.variant or (s.kind == "deposit" and s.variant == 1)):
        return report(s)
    raise ValueError(f"unsupported combination: {s.name}")


# Promote a diagnostic by moving it into the mandatory group, keeping the same contract.
CASES = (
    *(Scenario("clock", "pdf", variant=i) for i in range(1, 5)),
    *(Scenario(kind, "ocr", variant=1) for kind in ("fragment", "agenda", "linked_day")),
    *(Scenario(kind, "ocr") for kind in sicoob.HOLDS),
    Scenario("period_order", "ocr"),
    Scenario("period_order", "ocr", variant=1),
    Scenario("quoted_full", "ocr", cents=4321),
    *(Scenario("quoted_period", "ocr", cents=4321, variant=i) for i in (0, 1)),
    *(Scenario(kind, "pdf", variant=i) for kind in ("narrative", "footer", "memo") for i in range(2)),
    Scenario("posted"),
    *(Scenario("execution_conflict", fmt, memo=memo, more=(100,), variant=i)
      for fmt in ("csv", "xlsx")
      for i, memo in enumerate(("PIX CREDITADO", "123 PIX CREDITADO", "DOC 031 - PIX LIQUIDADO - PEDIDO 411"))),
    *(Scenario(kind, "pdf") for kind in postings.KINDS),
    *(Scenario(kind, "pdf", variant=i) for kind in ("precision", "displaced") for i in range(3)),
    *(Scenario(kind, fmt, variant=i) for fmt in ("csv", "xlsx") for kind in monetary.KINDS
      for i in range(6 if kind == "money" else 1)),
    *(Scenario(kind, "pdf", variant=i) for kind in ("route_period", "route_crossing", "route_overlap")
      for i in range(5)),
    *(Scenario("crossing", "pdf", variant=i) for i in range(4)),
    Scenario("gross_difference", "pdf"),
    Scenario("overlap", "pdf"),
    *(Scenario(kind, "grid", variant=i) for kind in ("anchored", "unanchored", "offsetting") for i in range(2)),
    Scenario("pair"),
    Scenario("twins", "xlsx"),
    Scenario("admin"),
    Scenario("balance", variant=1),
    Scenario("direction"),
    Scenario("links", "xlsx"),
    Scenario("opening"),
    Scenario("opening", "xlsx"),
    Scenario("pair", "xlsx", variant=2),
    Scenario("period", "pdf", variant=1),
    Scenario("period", "pdf", variant=2),
    Scenario("ambiguous_year", "pdf"),
    Scenario("components", "pdf"),
    Scenario("components", "pdf", variant=1),
    Scenario("compensating", "pdf"),
    Scenario("deposit", "pdf"),
    Scenario("deposit", "pdf", variant=1),
    Scenario("daily", "pdf", variant=1),
    Scenario("daily", "pdf", variant=2),
    *(Scenario("pagination", "pdf", variant=i) for i in range(10)),
    Scenario("offsetting", "pdf", variant=5),
    Scenario("stream", "ocr"),
    *(Scenario("day", "ocr", variant=i) for i in range(8)),
    Scenario("day_mismatch", "ocr", variant=1),
    Scenario("day_tie", "ocr"),
    Scenario("day_missing", "ocr"),
    *(Scenario(kind, "ocr") for kind in OWNERSHIP),
    *(Scenario("binding", "ocr", variant=i) for i in range(1, 9)),
    *(Scenario("columns", "ocr", variant=i) for i in range(4)),
    Scenario("missing_value", "ocr"),
    Scenario("after_total", "ocr"),
    Scenario("additional", "ocr"),
    Scenario("stream", "grid"),
    Scenario("stream", "grid", variant=1),
    *(Scenario("document", "grid", variant=i) for i in range(2)),
    *(Scenario(kind, "grid", variant=i) for kind in ("cells", "neighbors") for i in range(3)),
    *(Scenario(kind, "grid", cents=8000) for kind in ("cash", "combined", "conflicting")),
    *(
        Scenario(kind, fmt, variant=variant)
        for fmt in ("csv", "xlsx")
        for kind in ("cancel", "punctuation", "pending", "question", "conflict", "reheader")
        for variant in (0, 1, 2)
    ),
    *(Scenario(kind, "ocr", variant=v) for kind in ("section", "early", "owners", "recipient", "notice") for v in (0, 1)),
    Scenario("sale", "pdf"),
    *(Scenario(kind, "pdf", variant=v) for kind in ("timed_return", "group_return") for v in (0, 1, 2)),
    Scenario("position", "pdf"),
    Scenario("retype", "pdf", memo="Debit card refund", cents=700, variant=1),
    Scenario("retype", "pdf", memo="Credit reversal"),
    Scenario("empty_type", "pdf", memo="Debit reversal"),
    Scenario("pending_block", "pdf", memo="Credit reversal"),
    Scenario("posted_again", "pdf", variant=1),
    Scenario("posted_again", "pdf", variant=2),
    Scenario("short_type", "pdf"),
    Scenario("business_type", "pdf"),
    Scenario("business_type", "pdf", variant=1),
    Scenario("business_empty", "pdf"),
    Scenario("business_conflict", "pdf"),
    Scenario("unsigned_fee", "pdf", variant=1),
    Scenario("resume", "pdf", memo="TED EFETIVADA", variant=1),
    Scenario("resume", "pdf", memo="APLICAÇÃO EFETIVADA", variant=2),
    Scenario("portfolio", "pdf", variant=1),
    Scenario("sparse", "pdf", header="Saldo", variant=1),
    Scenario("sparse", "pdf", header="Saldo disponível", variant=2),
    Scenario("reference", "pdf", memo="PIX LOJA 42"),
    Scenario("carry", "pdf", variant=1),
    Scenario("print_header", "pdf", variant=1),
    Scenario("optional_memo", "pdf", variant=1),
)
