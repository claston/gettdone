"""Independent occurrence inventories on either side of a civil cutoff."""
from .oracle import Bounds, Fact, PeriodDocument

HEADER = ("Data", "Lançamento", "Dcto.", "Crédito (R$)", "Débito (R$)", "Saldo (R$)")
PRIMARY = (
    Fact("2032-03-03", 800, "VENDA AZUL", "0010"),
    Fact("2032-03-05", -300, "TARIFA MAR", "0011"),
)
FEE = Fact("2032-03-09", -200, "TAXA VALE", "0021")
RECENT = (Fact("2032-03-09", 600, "CREDITO PONTE", "0020"), FEE, FEE)
LATER = Fact("2032-03-12", 500, "VENDA CAMPO", "0030")


def mixed_book(kind, variant):
    conflict = kind == "gross_difference"
    rows = [
        "Bradesco net empresa Extrato Mensal / Por Período",
        "Extrato de: Ag: 4321 | CC: 00976-1 | Entre 01/03/2032 e 09/03/2032",
        HEADER,
        ("29/02/2032", "SALDO ANTERIOR", "", "", "", "15,00"),
        ("03/03/2032", "VENDA AZUL", "0010", "8,00", "", "23,00"),
        ("05/03/2032", "TARIFA MAR", "0011", "", "-3,00", "20,00"),
        ("", "Total", "", "8,00", "-3,00", "20,00"),
        "Últimos Lançamentos",
        HEADER,
        ("05/03/2032", "SALDO ANTERIOR", "", "", "", "20,00"),
        ("05/03/2032" if kind == "overlap" else "09/03/2032", "CREDITO PONTE", "0020", "6,00", "", "26,00"),
        ("", "TAXA VALE", "0021", "", "-2,00", "24,00"),
        ("", "TAXA VALE", "0021", "", "-2,00", "22,00"),
        ("12/03/2032", "VENDA CAMPO", "0030", "5,00", "", "27,00"),
        ("", "Total", "", "11,01" if conflict else "11,00", "-4,01" if conflict else "-4,00", "27,00"),
    ]
    cut = (len(rows), 7, 11, 13)[variant]
    pages = (tuple(rows[:cut]),) + ((tuple(rows[cut:]),) if variant else ())
    if kind == "overlap":
        return PeriodDocument(None, frozenset({"PF12", "PF25"}), pages)
    props = frozenset({"PF06", "PF10", "PF11", "PF13", "PF14", "PF19", "PF20", "PF21", "PF25"})
    return PeriodDocument(PRIMARY + RECENT, props | ({"PF04"} if variant else set()), pages,
                          account="00976-1", pages=tuple(1 + int(i >= cut) for i in (4, 5, 10, 11, 12)),
                          excluded=((LATER.day, 1 + int(13 >= cut)),), mismatch=conflict)


def routed_book(kind, variant):
    """Move the same query between reader candidates without changing its evidence."""
    conflict = kind == "route_overlap"
    crossing = kind == "route_crossing"
    rows = list(mixed_book("overlap" if conflict else "crossing", 0).rows[0])
    if variant:
        rows[0] = ("Bradesco net empresa Extrato por Período", "Bradesco net empresa",
                   "Bradesco net empresa Consulta", "Bradesco net empresa")[variant - 1]
    cut = (len(rows), len(rows), 7, 11, len(rows))[variant]
    if not (conflict or crossing):
        rows[1] = rows[1].replace("09/03", "08/03")
        # An independently opened ledger must never set the query closing.
        rows[9] = ("08/03/2032", "SALDO ANTERIOR", "", "", "", "90,00")
        for index, amount in enumerate(("96,00", "94,00", "92,00", "97,00", "97,00"), 10):
            rows[index] = (*rows[index][:-1], amount)
    pages = (tuple(rows[:cut]),) + ((tuple(rows[cut:]),) if cut < len(rows) else ())
    if variant == 4:
        # One text run per line, preserving an explicit document field.
        pages = (tuple("  ".join(filter(None, row)) if isinstance(row, tuple) else row for row in rows),)
    props = frozenset({"PF26"} if variant else set())
    if conflict:
        return PeriodDocument(None, props | {"PF12"}, pages)
    selected = PRIMARY + RECENT if crossing else PRIMARY
    tail = (LATER,) if crossing else (*RECENT, LATER)
    return PeriodDocument(selected, props | {"PF13", "PF14", "PF19", "PF20", "PF21"}, pages,
                          account="00976-1", bounds=Bounds(None, None, None) if crossing else Bounds(1500, 2000, None),
                          pages=tuple(1 + int(i >= cut) for i in (4, 5, 10, 11, 12)[:len(selected)]),
                          excluded=tuple((r.day, 1 + int(i >= cut)) for i, r in enumerate(tail, 14 - len(tail))),
                          requested=("2032-03-01", "2032-03-09" if crossing else "2032-03-08"),
                          positions=(2300, 2000, 2600, 2400, 2200)[:len(selected)])
