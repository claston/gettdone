"""Independent signed-cent ledgers and directed materializations for REL-04.4.1.4."""
import csv
from dataclasses import dataclass
from decimal import Decimal
from io import BytesIO, StringIO
from random import Random

from openpyxl import Workbook


@dataclass(frozen=True)
class Entry:
    day: str
    memo: str
    cents: int
    ref: str = ""
    direction: str = ""


@dataclass(frozen=True)
class Statement:
    family: str
    opening: int | None
    postings: tuple[Entry, ...]
    # Observations are inserted before the indicated posting, or at the end.
    observations: tuple[tuple[int, Entry], ...] = ()
    category: str = "valid"
    layout: str = "amount"
    reverse: bool = False

    @property
    def net(self):
        return sum(p.cents for p in self.postings)

    @property
    def closing(self):
        return None if self.opening is None else self.opening + self.net

    def records(self):
        records = [(p, True) for p in self.postings]
        for offset, observation in reversed(self.observations):
            records.insert(offset, (observation, False))
        return records[::-1] if self.reverse else records

    def expected(self):
        return [(i, p.day, p.cents, p.ref, p.memo) for i, (p, active) in enumerate(self.records(), 1) if active]

    def render(self, fmt):
        split = self.layout == "split"
        columns = ["Data", "Histórico", "Documento", "Tipo", *(["Crédito", "Débito"] if split else ["Valor"])]
        if self.layout == "positions":
            columns.append("Saldo")
        table = [columns]
        running = self.opening
        for p, active in self.records():
            amount = money(p.cents)
            row = [p.day, p.memo, p.ref, p.direction]
            if split:
                row.extend([amount, ""] if p.cents >= 0 else ["", money(-p.cents)])
            else:
                row.append(amount)
            if self.layout == "positions":
                if active and running is not None:
                    running += p.cents
                row.append(money(running) if active and running is not None else "")
            table.append(row)
        if fmt == "csv":
            stream = StringIO()
            csv.writer(stream, delimiter=";").writerows(table)
            return stream.getvalue().encode("utf-8-sig")
        assert fmt == "xlsx"
        book = Workbook()
        for row in table:
            book.active.append(row)
        output = BytesIO()
        book.save(output)
        return output.getvalue()


def money(cents):
    return f"{Decimal(cents) / 100:.2f}".replace(".", ",")


FAMILIES = ("month", "terminal", "collision", "same_day", "total", "subtotal", "daily", "repeated",
            "reference", "terminal_type", "conflict", "named_start", "paired", "split", "positions",
            "cancel", "empty_period", "typed_collision", "commercial", "descending")
MONTHS = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()


def generate(seed, count):
    """Stratify by mechanism. Randomize the ledger independently within each stratum."""
    rng = Random(seed)
    for i in range(count):
        family = FAMILIES[i % len(FAMILIES)]
        month = rng.randint(1, 9)
        year = rng.randint(2020, 2036)
        first = f"{year}-{month:02d}"
        gap = rng.choice([1, 1, 2])
        second = f"{year}-{month + gap:02d}"
        doc = rng.choice(["00007", "20261231", "R-88", "000", "0013"])
        start = rng.choice([0, rng.randint(-20000, 20000), rng.randint(1, 60000)])
        credit = rng.randint(2, 30000)
        debit = -rng.randint(1, 15000)
        a = Entry(first + "-03", rng.choice(["PIX", "PIX SALDO FINAL", "PIX\nTOTAL", "PIX CrÉdito"]), credit, doc)
        b = Entry(first + "-18", "TARIFA", debit, rng.choice(["", doc, "007"]))
        at = second + "-01"
        carry = start + credit + debit
        stamp = f"{month:02d}/{year}"
        opening = Entry(first + "-01", "SALDO INICIAL", start)
        label = rng.choice(["SALDO ANTERIOR", "Saldo Inicial:", " sÁldo   INICIAL "]).strip()
        checkpoint = Entry(at, label, carry)
        z = Entry(second + "-07", "TED", rng.choice([-1, -credit, credit, 0]), "104")
        postings = (a, b, z)
        controls = [(0, opening)]
        category = "valid"
        if family == "month":
            qualifier = rng.choice(["", "de "]) + MONTHS[month + gap - 1]
            controls.append((2, Entry(at, "Saldo inicial " + qualifier, carry)))
        elif family in {"terminal", "descending"}:
            postings = (a, b)
            controls.append((2, checkpoint))
        elif family in {"collision", "same_day"}:
            # The following position proves that the identified posting participated.
            x = Entry(at, "SALDO FINAL " + stamp if family == "collision" else "TED", carry, doc)
            postings = (a, b, x, z)
            controls.append((3, Entry(at, "SALDO ANTERIOR", 2 * carry)))
        elif family in {"total", "subtotal"}:
            start = None
            postings = (a, b)
            controls = ([(2, Entry(first + "-28", "TOTAL", credit + debit))] if family == "total"
                        else [(1, Entry(first + "-04", "SUBTOTAL", credit))])
        elif family == "daily":
            controls.extend([(2, Entry(first + "-20", "SALDO DO DIA", carry)), (2, checkpoint),
                             (3, Entry(second + "-28", "SALDO FINAL", carry + z.cents))])
        elif family == "repeated":
            postings = (a, a, b, z)
            controls.append((3, Entry(at, label, carry + credit)))
        elif family == "reference":
            postings = (a, b, Entry(at, "SALDO FINAL " + stamp, carry, doc))
        elif family == "terminal_type":
            category = "ambiguous"
            postings = (a, b)
            controls.append((2, Entry(first + "-28", "SALDO FINAL " + stamp, -credit, "", "DEBIT")))
        elif family == "conflict":
            category = "contradictory"
            controls.append((2, Entry(at, label, carry + 1)))
        elif family == "named_start":
            controls = [(0, Entry(opening.day, f"Saldo inicial de {MONTHS[month - 1]} de {year}", start))]
        elif family == "paired":
            controls.extend([(2, Entry(first + "-28", "SALDO FINAL", carry)), (2, checkpoint)])
        elif family == "cancel":
            postings = (a, Entry(a.day, a.memo, -credit, doc), b, z)
        elif family == "empty_period":
            controls.extend([(2, Entry(first + "-28", "SALDO FINAL", carry)), (2, checkpoint)])
            postings = (a, b)
        elif family == "typed_collision":
            postings = (a, b, Entry(at, "SALDO ANTERIOR", carry, "", "CREDIT" if carry >= 0 else "DEBIT"), z)
            controls.append((4, Entry(second + "-28", "SALDO FINAL", 2 * carry + z.cents)))
        elif family == "commercial":
            postings = (a, Entry(b.day, "SUBTOTAL LOJA", credit), Entry(b.day, "TOTAL", debit, doc), z)
        layout = family if family in {"split", "positions"} else "amount"
        yield Statement(family, start, postings, tuple(controls), category, layout, family == "descending"), (
            "xlsx" if (i // len(FAMILIES) + i) % 2 else "csv")
