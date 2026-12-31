"""Independent postings, then their printed cells. All values are fictitious."""
from dataclasses import dataclass
from datetime import date, timedelta

from tests.fixtures.positioned_cash_statements import positioned_pdf


@dataclass(frozen=True)
class Posting:
    day: str
    memo: str
    reference: str | None
    cents: int
    position: int
    page: int


def book(cooperative, *, large=False, party="Bradesco", detail="23/12 EMPORIO"):
    count = (2861 if cooperative else 29) if large else 5
    per_page = (35 if cooperative else 15) if large else 3
    opening = balance = 37000
    facts = []
    for i in range(count):
        page = 1 + (i * 83 // count if cooperative and large else i // per_page)
        when = date(2032, 1, 2) + timedelta(days=i * 25 // count if large else i // 2)
        delta = (-123, -123, 421, 320, -52)[i % 5]
        balance += delta
        memo = "PIX CREDITO" if delta > 0 else "PIX DEBITO"
        if cooperative:
            if i in (per_page, count - 1):
                memo += " " + party
            ref = None if i % 22 == 0 or i == count - 2 else f"R{i:06}"
        else:
            ref = f"01.{10000 + i}"
            if i != per_page - 1:
                memo += " " + (detail if i == per_page else "LOJA AZUL")
        facts.append(Posting(when.isoformat(), memo, ref, delta, balance, page))
    return opening, facts


def amount(cents, cd):
    value = f"{abs(cents) // 100},{abs(cents) % 100:02}"
    if cd:
        return value + (" D" if cents < 0 else " C")
    return ("-" if cents < 0 else "") + value


def cells(cooperative, opening, facts):
    header = ["Sicredi", "Cooperativa: 0132", "Conta: 005127-3",
              "Extrato (Período de 01/01/2032 a 31/01/2032)"] if cooperative else [
                  "Banco do Brasil", "Extrato Conta Corrente", "Emissão: 07/02/2032",
                  "Agência Conta Corrente", "0247 000512-9", "Lançamentos"]
    pages = [[(21, 785 - i * 13, s) for i, s in enumerate(header)]]
    pages[0].extend([(21, 695, "Data"), (98, 695, "Histórico"), (310, 695, "Documento"),
                     (420, 695, "Valor (R$)"), (515, 695, "Saldo (R$)")])
    if not cooperative:
        pages[0].append((21, 680, "31/12/2031"))
    pages[0].extend([(98, 680, "Saldo Anterior"), (519, 680, amount(opening, not cooperative))])
    y = 660
    for fact in facts:
        if fact.page > len(pages):
            pages[-1].append((20, 20, f"Pág. {len(pages)} de {facts[-1].page}"))
            pages.append([])
            y = 770
        page = pages[-1]
        day = date.fromisoformat(fact.day).strftime("%d/%m/%Y")
        memo = fact.memo if cooperative else " ".join(fact.memo.split()[:2])
        page.extend([(21, y, day), (98, y, memo)])
        if fact.reference:
            page.append((311, y, fact.reference))
        page.extend([(422, y, amount(fact.cents, not cooperative)),
                     (519, y, amount(fact.position, not cooperative))])
        y -= 16
        if not cooperative and memo != fact.memo:
            page.append((98, y, fact.memo[len(memo)+1:]))
            y -= 16
    if cooperative:
        pages[-1].append((21, y, "Lançamentos Futuros (Próximos 30 dias)"))
        for i in range(3):
            y -= 15
            pages[-1].extend([(21, y, "04/02/2032"), (98, y, "BOLETO"), (422, y, "-13,40")])
        pages[-1].append((21, y - 18, "SicrediFone 0800 000 0000"))
    else:
        pages[-1].extend([(21, y, "31/01/2032"), (98, y, "S A L D O"),
                          (519, y, amount(facts[-1].position, True))])
    return pages


def sample(cooperative, **options):
    opening, facts = book(cooperative, **options)
    return positioned_pdf(cells(cooperative, opening, facts)), facts
