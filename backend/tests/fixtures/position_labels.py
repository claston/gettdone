"""Fictional daily openings and signed operations in cents, in printed order."""

from tests.fixtures.recovery_acceptance import grid_pdf

# The positions are independent observations. Do not derive them from the rows.
DAYS = (
    (2310, (5273, -1300, -1300)),
    (4983, (-1017, 211)),
    (4177, (-1450, 225)),
    (2952, (-3557, 1807)),
    (1202, (-1923, 1000, -805)),
    (-526, (-550, -155)),
    (-1231, (3900, -890)),
    (1779, (2106, -1201, 1080)),
    (3764, (-3731, 1260)),
    (1293, (2102, -301)),
    (3094, (782, -2678)),
    (1198, (-3799, 404, 1093)),
    (-1104, (-727, 230)),
    (-1601, (3718, -743)),
    (1374, (-610, -277)),
    (487, (812, -828)),
    (471, (1151, 1151, -502)),
)


def inventory():
    for day, (_, amounts) in enumerate(DAYS, 1):
        for cents in amounts:
            label = "PIX CREDITO" if cents > 0 else "PIX DEBITO"
            if day == 2 and cents < 0:
                label = "PAGAMENTO REFERENTE AO SALDO ANTERIOR"
            yield (f"2026-04-{day:02}", cents, label, None, 1 if day <= 9 else 2, None)


def _money(cents):
    return f"{abs(cents) // 100},{abs(cents) % 100:02} {'D' if cents < 0 else 'C'}"


def pages(indent=.179):
    header = [
        ("CRESOL", .05, .02),
        ("EXTRATO CONSOLIDADO DE CONTA CORRENTE", .2, .02),
        ("Agência: 0142 Conta: 002371-4", .05, .05),
        ("Período: 01/04/2026 a 17/04/2026", .4, .05),
        ("Data Movimento", .065, .10), ("Lançamento", .23, .10),
        ("Identificação", .61, .10), ("Valor", .87, .10),
    ]
    sheets = [header.copy(), header.copy()]
    records = iter(inventory())
    for day, (opening, amounts) in enumerate(DAYS, 1):
        sheet = sheets[0 if day <= 9 else 1]
        date = f"{day:02}/04/2026"
        for i, cents in enumerate((opening, *amounts)):
            y = .145 + (len(sheet) - len(header)) // 3 * .021
            text, left = ("SALDO ANTERIOR", indent) if i == 0 else (next(records)[2], .23)
            sheet.extend([(date, .065, y), (text, left, y), (_money(cents), .87, y)])
    sheets[1].extend([
        ("(=) SALDO:", .55, .71), ("22,71 C", .87, .71),
        ("Limite disponível", .55, .735), ("900,00 C", .87, .735),
        ("LANÇAMENTOS FUTUROS/PENDENTES", .25, .77),
    ])
    for i in range(7):
        y = .80 + i * .021
        sheets[1].extend([(f"{18+i:02}/04/2026", .065, y), ("PIX DEBITO", .23, y), ("71,04 D", .87, y)])
    for number, sheet in enumerate(sheets, 1):
        sheet.append((f"Página: {number} / 2", .80, .97))
    return sheets


def sample():
    return grid_pdf(pages()), list(inventory())
