"""Neutral page cuts in a known, descending cash ledger."""

from .oracle import Bounds, Fact, PaginatedDocument


def paginate(lines, cuts):
    if not all(0 < cut < len(lines) for cut in cuts) or tuple(sorted(set(cuts))) != cuts:
        raise ValueError("cuts must separate nonempty pages")
    return tuple(lines[a:b] for a, b in zip((0, *cuts), (*cuts, len(lines)), strict=True))


def daily_book(cents, variant, *, mismatch=False):
    from .cases import codes, money

    day = "2025-04-08"
    book = (
        Fact(day, cents, "Crédito loja Referência Alfa"),
        Fact(day, -500, "Tarifa mensal"),
        Fact(day, -500, "Tarifa mensal"),
        Fact(day, -700, "Compra local"),
        Fact(day, 700, "Estorno local"),
        Fact("2025-04-07", 2000, "Crédito feira"),
    )
    header = ("Extrato da conta corrente", "Agência 3456 Conta 678901-2", "Período 01/04/2025 a 30/04/2025",
              "Saldo inicial R$ 100,00", f"Entradas + R$ {money(cents + 2700)}", "Saídas - R$ 17,00",
              f"Saldo final R$ {money(11000 + cents)}")
    body = ("08 de abril de 2025", f"Crédito loja + R$ {money(cents)}", "Referência Alfa",
            "Tarifa mensal - R$ 5,00", "Tarifa mensal - R$ 5,00", "Compra local - R$ 7,00",
            "Estorno local + R$ 7,00", "07 de abril de 2025", "Crédito feira + R$ 20,00")
    cuts = ((), (1,), (2,), (3,), (4,), (5,), (6,), (7,), (8,), (2, 4, 5))[variant]
    if mismatch:
        # The printed totals include an extra pair. No effect on the net.
        header = (*header[:4], f"Entradas + R$ {money(cents + 3400)}", "Saídas - R$ 24,00", header[-1])
    pages = paginate(header + body, tuple(len(header) + i for i in cuts))
    source = tuple(1 + sum(i >= cut for cut in cuts) for i in (1, 3, 4, 5, 6, 8))
    props = codes(9, 10, 13, 19, 20, 21) | (codes(24) if cuts else frozenset())
    bounds = Bounds(None, None, None) if mismatch else Bounds(10000, 11000 + cents, None)
    return PaginatedDocument(book, props, pages, "678901-2", bounds=bounds, pages=source, mismatch=mismatch)
