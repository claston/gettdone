"""Independent occurrence inventories on either side of a civil cutoff."""
from .oracle import Fact, PeriodDocument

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
