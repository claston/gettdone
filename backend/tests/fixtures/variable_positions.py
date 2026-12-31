"""Independent ledger, from newest to oldest. All amounts in cents."""
from datetime import date, timedelta

from tests.fixtures.recovery_acceptance import grid_pdf


def ledger():
    movements = []
    index = 0
    for i in range(81):
        day = date(2026, 4, 27) - timedelta(days=i // 3)
        if i % 2 == 0 or i in (1, 3):
            amount = (11 + index) * 100 + (0 if index < 24 else 30)
            if index in (2, 9, 26, 37):
                amount = -amount
            index += 1
        else:
            amount = -2357 + (i % 3) * 100
        amount = -amount
        memo = "TRANSFERENCIA LARANJA" if amount > 0 else "ORDEM ACACIA"
        movements.append((day, amount, memo))
    position = -500_021
    rows = []
    for day, amount, memo in reversed(movements):
        position += amount
        rows.append((day.isoformat(), amount, memo, None, 1 if len(rows) >= 40 else 2, position))
    return rows[::-1]


def money(cents):
    return ("-" if cents < 0 else "") + f"{abs(cents) // 100},{abs(cents) % 100:02}"


def cells(rows, *, compact=True, title="Lançamento", gap=.12, dx=0, slope=0):
    sheets = []
    for number in (1, 2):
        page = [("Extrato de conta corrente", .04, .02), ("Conta: 002734-1", .04, .05),
                ("Período de 01/04/2026 a 30/04/2026", .04, .08),
                ("Data", .04, .12), (title, .19, .12), ("Valor", .69, .12), ("Saldo", .69 + gap, .12)]
        for j, (day, cents, memo, _, _, balance) in enumerate(r for r in rows if r[4] == number):
            y = .15 + j * .02
            amount = money(cents)
            if compact:
                amount = amount.rstrip("0").rstrip(",")
            page.extend([("/".join(reversed(day.split("-"))), .04, y), (memo, .19, y),
                         (amount, .69, y), (money(balance), .69 + gap, y)])
        sheets.append([(text, x + dx, y + x * slope) for text, x, y in page])
    return sheets


def sample(*, scale=1, **kwargs):
    rows = ledger()
    return grid_pdf(cells(rows, **kwargs), scale), rows
