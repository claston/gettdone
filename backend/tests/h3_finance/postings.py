"""Source ledger in cents. Swap the physical lines without changing their owners."""

from dataclasses import dataclass, replace

from .oracle import Bounds, Fact, Published, ScopedDocument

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
