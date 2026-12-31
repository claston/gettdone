"""Source ledger in cents. Swap the physical lines without changing their owners."""

from dataclasses import dataclass, replace

from .oracle import Bounds, Document, Fact, Published, ScopedDocument

KINDS = ("forward", "reverse", "intraday", "cent_conflict")


@dataclass(frozen=True)
class Inactive:
    original: int | None
    dated: bool
    opening: int
    manual: int | None
    expected: Published


# A second, independent control per ledger. Values in cents. A manual amount
# equal to the document cannot borrow the date of the original observation.
INACTIVE = {
    "forward": Inactive(15000, False, 10000, None,
                        Published((10000, 15000), (), (), 0, origins=("manual", "analysis"))),
    "reverse": Inactive(15000, True, 15000, None,
                        Published((15000, 15000), (15000,), ("2031-05-31",), 1, origins=("manual", "document"))),
    "intraday": Inactive(15000, True, 0, 15000,
                         Published((0, 15000), (), (), 0, origins=("manual", "manual"))),
    "cent_conflict": Inactive(None, False, 0, None,
                              Published((0, 0), (), (), 0, origins=("manual", "calculated"))),
}


@dataclass(frozen=True)
class PostingDocument(ScopedDocument):
    positions: tuple[int, ...] = ()
    witness: Inactive | None = None


@dataclass(frozen=True)
class PositionGrid(Document):
    positions: tuple[int, ...] = ()
    balance_alerts: tuple[int, ...] = ()


def position_grid(kind, variant):
    facts = (Fact("2031-05-03", 1400, "ESTORNO"), Fact("2031-05-02", -350, "PIX LIMA"),
             Fact("2031-05-01", -350, "PIX LIMA"))
    offset = kind == "displaced"
    positions = (-3000, -4200 if offset else -4400, -4050)
    fields = ("14", "-3,5", "-3,5") if variant else ("14,00", "-3,50", "-3,50")
    balances = ("-30,00", "-42,00" if offset else "-44,00", "-40,50")
    header = ("Data", "Lançamento", "Valor", "Saldo")
    rows = [("03/05/2031", "ESTORNO", fields[0], balances[0]),
            ("02/05/2031", "PIX LIMA", fields[1], balances[1]),
            ("01/05/2031", "PIX LIMA", fields[2], balances[2])]
    if variant == 2:
        header, *rows = [(d, h, b, v) for d, h, v, b in [header, *rows]]
    properties = {"PF13", "PF16", "PF20"}
    if variant:
        properties.update(("PF04", "PF34"))
    return PositionGrid(facts, frozenset(properties), (("Extrato de conta corrente", header, *rows),),
                        positions=positions, balance_alerts=(1, 2) if offset else ())


def ledger(kind):
    first = Fact("2031-05-01", 3000, "PIX LIMA")
    last = Fact("2031-05-02", -1000, "TARIFA VERDE")
    if kind == "intraday":
        last = replace(last, day=first.day)
    conflict = kind == "cent_conflict"
    bounds = Bounds(None, None, None) if conflict else Bounds(10000, 12000, last.day)
    positions = (13000, 12001 if conflict else 12000)
    facts = (first, last)
    header = ("Banco Santander", "Extrato de conta corrente", "Agência 0421 Conta 88421-3",
              "Período de 01/05/2031 a 31/05/2031", "Data Histórico Valor Saldo")
    rows = ("01/05/2031 PIX LIMA 30,00 130,00",
            f"{last.day[-2:]}/05/2031 TARIFA VERDE -10,00 " + ("120,01" if conflict else "120,00"))
    if kind in {"reverse", "intraday"}:
        facts, rows, positions = facts[::-1], rows[::-1], positions[::-1]
    return PostingDocument(facts, frozenset({"PF13", "PF20", "PF21", "PF22", "PF33"}),
                           (header + rows,), account="88421-3", bounds=bounds, positions=positions, witness=INACTIVE[kind])
