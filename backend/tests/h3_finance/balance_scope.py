"""Fictional cash ledger. Account and portfolio observations are separate facts."""
from .oracle import Bounds, Fact

UNKNOWN = Bounds(None, None, None)


def cash_book(credit=8000):
    return (
        Fact("2026-01-08", credit, "CREDITO TESTE"),
        Fact("2026-01-08", -5000, "APL APLIC AUT MAIS"),
        Fact("2026-01-09", 2000, "RES APLIC AUT MAIS"),
        Fact("2026-01-09", -1000, "TARIFA TESTE"),
    )


def table(*, credit=8000, opening=90000, prior=True, summary=True, reverse=False,
          fund_error=0, cash_error=0, total_error=0, investment=True, aggregate=True):
    from .cases import money

    # External credit and fee change the combined assets. The two transfers
    # move 50 into savings and 20 back into cash, without changing those assets.
    rows = [("06", "SALDO ANTERIOR", opening, True)]
    if prior and investment:
        rows.append(("07", "SALDO APLIC. AUT.", 75000, True))
    book = cash_book(credit)
    for day, movements, cash, fund, total in (
        ("08", book[:2], 10000 + credit + cash_error, 80000 + fund_error, 90000 + credit + total_error),
        ("09", book[2:], 11000 + credit, 78000, 89000 + credit),
    ):
        rows.extend((day, m.memo, m.cents, False) for m in movements)
        if aggregate:
            rows.append((day, "SALDO TOTAL DISPONIVEL DIA", total, True))
        rows.append((day, "SALDO MOVIMENTACAO CONTA", cash, True))
        if investment:
            rows.append((day, "SALDO APLIC. AUT.", fund, True))
    cells = [("Itaú Empresas", .05, .03), ("Lançamentos do período: 07/01/2026 até 09/01/2026", .05, .075),
             ("Data", .05, .13), ("Lançamentos", .18, .13), ("Razão Social", .38, .13),
             ("CNPJ/CPF", .60, .13), ("Valor (R$)", .79, .13), ("Saldo (R$)", .92, .13)]
    for i, (day, label, amount, control) in enumerate(reversed(rows) if reverse else rows):
        y = .20 + .048 * i
        cells.extend([(day + "/01/2026", .05, y), (label, .18, y), (money(amount), .92 if control else .79, y)])
    cells.append(("Saldo da conta corrente" if summary else "AVISO: EXEMPLO", .05, .92))
    return tuple(cells)
