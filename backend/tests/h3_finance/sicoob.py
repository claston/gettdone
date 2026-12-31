"""A11, A16 and K01. Independent cash book, printed cells, then recognition changes."""
from dataclasses import dataclass
from datetime import date, timedelta

from .ocr_graph import swap_lines, text_graph
from .oracle import Bounds, Fact, ScopedDocument, TerminalDocument

PAIRS = ("fragment", "agenda", "period_order")
QUOTED = ("quoted_period", "quoted_full")
HOLDS = ("no_witness", "control_witness", "far_reference", "no_heading", "orphan", "no_year", "two_periods")


@dataclass(frozen=True)
class CashBook:
    account: str
    period: tuple[date, date]
    postings: tuple[Fact, ...]
    scheduled: tuple[Fact, ...]
    bounds: Bounds


def book(kind, credit, year=2032, *, crossing=False):
    reference = kind in ("fragment", "no_witness", "control_witness", "far_reference")
    start = date(year, 12 if crossing else 7, 1)
    end = date(year + crossing, 1 if crossing else 7, 31)
    first = date(year, start.month, 31 if crossing else 3)
    second = first + timedelta(days=2)
    debit = 900 + credit % 137
    opening = 25600
    suffix = credit % 10
    memo = f"CONTRATO PERIODO 01 07 {year - 1} 31 07 {year - 1}" if kind in QUOTED else "PIX RECEBIDO"
    incoming = Fact(first.isoformat(), credit, memo, f"31 {suffix}" if reference else "")
    paid = Fact(second.isoformat(), -debit, "PAGAMENTO LUA")
    witness = f"86 {(suffix + 3) % 10}" if reference and kind not in ("no_witness", "control_witness") else ""
    postings = (incoming, Fact(paid.day, paid.cents, paid.memo, witness), paid)
    scheduled = (Fact((second + timedelta(days=2)).isoformat(), -debit, "Parcela prevista"),
                 Fact((end + timedelta(days=3)).isoformat(), debit, "Recebimento previsto"))
    closing = opening + sum(f.cents for f in postings)
    return CashBook("58002-4", (start, end), postings, scheduled, Bounds(opening, closing, paid.day))


def posting_cells(lines):
    # Stable printed anchors of the three postings, including both identical debits.
    # A split before the twins changes their serialized indices, never their owner.
    indices = {line["Id"]: i for i, line in enumerate(lines, 1)}
    return tuple((1, indices[key]) for key in ("day-1", "day-3", "day-4"))


def ledger(kind, variant, credit, *, year=2032, crossing=False, full_dates=False, shift=0):
    from .cases import codes, money

    if (kind not in PAIRS + QUOTED + HOLDS or variant not in ((0, 1) if kind in PAIRS + ("quoted_period",) else (0,))
            or kind in QUOTED and (crossing or full_dates)
            or full_dates and kind == "no_year" or not -.02 <= shift <= .4):
        raise ValueError("unsupported Sicoob recipe")
    full_dates = full_dates or kind == "quoted_full"
    cash = book(kind, credit, year, crossing=crossing)
    first, second, last = cash.postings
    start, end = cash.period
    terminal = kind in ("agenda", "no_heading", "orphan")
    lines = []

    def cell(key, text, x, y, width=None, page=1):
        box = dict(Left=x, Top=y + shift, Width=width or .007 * len(text), Height=.009)
        lines.append(dict(Id=key, Page=page, Text=text, Geometry=dict(BoundingBox=box)))

    def columns(page, top):
        for i, (x, name) in enumerate(((.045, "Data"), (.12, "Documento"), (.25, "Histórico"), (.88, "Valor"))):
            cell(f"col-{page}-{i}", name, x, top, page=page)

    def row(key, fact, y, page=1):
        day = date.fromisoformat(fact.day).strftime("%d/%m/%Y" if full_dates else "%d/%m")
        cell(f"day-{key}", day, .035, y, page=page)
        if fact.ref:
            cell(f"ref-{key}", fact.ref, .119, y, .044, page)
        memo = fact.memo
        if kind in QUOTED and key == "1":
            # The quoted contract is a narrative, never a second statement header.
            memo = f"CONTRATO PERÍODO: 01/07/{year - 1} - 31/07/{year - 1}"
        cell(f"memo-{key}", memo, .25, y, page=page)
        marker = "C" if fact.cents >= 0 else "D"
        cell(f"value-{key}", f"R$ {money(abs(fact.cents))}{marker}", .844, y, page=page)

    cell("issuer", "SICOOB SISTEMA DE COOPERATIVAS DE CRÉDITO DO BRASIL", .04, .023)
    cell("platform", "PLATAFORMA DE SERVIÇOS FINANCEIROS DO SICOOB - SISBR", .04, .049)
    cell("title", "EXTRATO DE CONTA CORRENTE", .04, .076)
    cell("branch", "Cooperativa: 4721-0 / SICOOB FICTÍCIO", .04, .103)
    cell("account", f"Conta: {cash.account} / OFICINA LUA", .04, .13)
    cell("label", "Período:", .04, .156)
    if kind != "no_year":
        cell("range", f"{start:%d/%m/%Y} - {end:%d/%m/%Y}", .36, .156)
    if kind == "two_periods":
        cell("other", f"Período: 01/03/{year} - 31/03/{year}", .04, .18)
    columns(1, .22)
    opening = Fact((start - timedelta(days=1)).isoformat(), cash.bounds.opening, "SALDO ANTERIOR")
    misplaced = f"86 {(credit + 3) % 10}" if kind == "control_witness" else ""
    daily = Fact(first.day, opening.cents + first.cents, "SALDO DO DIA", misplaced)
    details = (opening, first, daily, second, last, Fact(last.day, cash.bounds.closing, "SALDO DO DIA"))
    for i, item in enumerate(details):
        row(str(i), item, .26 + .052 * (5 - i if terminal else i))
    if terminal and (variant or kind != "agenda"):
        if kind != "no_heading":
            cell("future", "Lançamentos futuros", .11, .06, page=2)
        columns(2, .115)
        for i, item in enumerate(cash.scheduled):
            row(f"future-{i}", item, .18 + i * .055, 2)
        cell("summary", "RESUMO", .12, .36, page=2)
        cell("balance", "Saldo em conta", .085, .405, page=2)
        cell("closing", money(cash.bounds.closing) + "C", .84, .405, page=2)
        if kind == "orphan":
            row("orphan", first, .51, 2)

    split = kind == "fragment" and variant or kind in ("no_witness", "control_witness", "far_reference")
    blocks = text_graph(lines, split="ref-1" if split else None, offset=.026 if kind == "far_reference" else 0)
    if kind == "quoted_full" or kind in ("period_order", "quoted_period") and variant:
        blocks = swap_lines(blocks, "label", "range")
    rows = ("text", blocks)
    if kind in HOLDS:
        return ScopedDocument(None, codes(12), rows)
    props = codes(10, 13, 14, 20, 21, 23)
    if kind == "fragment":
        props |= codes(9, 19)
    if kind == "agenda":
        props |= codes(1, 6)
    if variant:
        props |= codes(4)
    warning = {"agenda": "scheduled_transactions_excluded", "fragment": "manual_review_recommended"}.get(kind, "")
    if variant and warning:
        props |= codes(11)
    encoded = (b for b in blocks if b["BlockType"] == "LINE" and b["Page"] == 1)
    return TerminalDocument(cash.postings, props, rows, cash.account, bounds=cash.bounds, descending=terminal,
                            cells=posting_cells(encoded), control_cells=posting_cells(lines),
                            scheduled=len(cash.scheduled) if terminal and variant else 0,
                            warning=warning if variant else "")
