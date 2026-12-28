"""Fixed ledgers for a six-column statement. Only the printed baselines vary."""
from .oracle import Document, Fact

HEADER = [
    ("Itaú Empresas", .05, .04), ("Agência 9090 Conta 12345-0", .05, .07),
    ("Saldo total Limite da conta Utilizado Disponível", .05, .10),
    ("Lançamentos do período: 01/06/2024 até 30/06/2024", .05, .13),
    ("Data", .05, .17), ("Lançamentos", .17, .17), ("Razão Social", .38, .17),
    ("CNPJ/CPF", .61, .17), ("Valor (R$)", .79, .17), ("Saldo (R$)", .90, .17),
]
OPENING = [("31/05/2024", .05, .21), ("SALDO ANTERIOR", .17, .21), ("100,00", .90, .21)]
PROPERTIES = frozenset({"PF09", "PF10", "PF13", "PF20"})


def document(variant):
    """Moving a labelled detail past the midpoint cannot change its posting."""
    # The preview normalizes punctuation. The source and OFX retain the dash.
    book = (Fact("2030-12-28", -123456, "TAXA NORTE DOC 0047", "0047"),
            Fact("2031-01-02", 123456, "RECEBIMENTO", "0048"))
    page = [("Bradesco net empresa Extrato Mensal / Por Período", .024, .025),
            ("Extrato de: Ag: 4321 | CC: 00976-1 | Entre 24/12/2030 e 08/01/2031", .024, .05),
            ("Data da operação: 08/01/2031", .024, .074)]
    for y, row in [
        (713, ("Data", "Lançamento", "Dcto.", "Crédito (R$)", "Débito (R$)", "Saldo (R$)")),
        (685, ("23/12/2030", "SALDO ANTERIOR", "", "", "", "20,00")),
        (650, ("28/12/2030", "TAXA NORTE", "0047", "", "-1.234,56", "-1.214,56")),
        (626, ("02/01/2031", "RECEBIMENTO", "0048", "1.234,56", "", "20,00")),
        (520, ("", "Total", "", "1.234,56", "-1.234,56", "20,00")),
    ]:
        page.extend((text, x / 1000, 1 - y / 800)
                    for x, text in zip((24, 99, 264, 351, 433, 524), row, strict=True) if text)
    page.append(("DOC - 0047", .099, 1 - (636 if variant else 640) / 800))
    return Document(book, PROPERTIES | {"PF19"} | ({"PF04"} if variant else set()),
                    tuple(page), account="00976-1", opening=2000)


BOOK = (
    Fact("2024-06-03", -1275, "COMPRA LIVROS OFICINA AZUL 00 000 000 0000 00"),
    Fact("2024-06-03", 7300, "CREDITO OFICINA LARANJA 11 111 111 1111 11"),
    Fact("2024-06-04", -850, "TARIFA PLANO"),
)


def cells(variant):
    # Move a single word vertically. Later amounts precede dates in the PDF stream.
    page = HEADER + OPENING
    for i, (date, memo, party, ref, amount, y) in enumerate([
        ("03/06/2024", "COMPRA LIVROS", "OFICINA AZUL", "00.000.000/0000-00", "-12,75", .28),
        ("03/06/2024", "CREDITO", "OFICINA LARANJA", "11.111.111/1111-11", "73,00", .36),
        ("04/06/2024", "TARIFA PLANO", "", "", "-8,50", .52),
    ]):
        if i:
            page.append((amount, .79, y))
        page.append((date, .05, y))
        for text, x, role in [(memo, .17, 1), (party, .38, 2)]:
            if not i:
                first, last = text.split()
                page.extend([(first, x, y-.006), (last, x+.048, y+(.006 if variant == role else -.006))])
            elif text:
                page.append((text, x, y))
        if ref:
            page.append((ref, .61, y))
        if not i:
            page.append((amount, .79, y))
        else:
            page.extend([(date, .05, y+.06), ("SALDO TOTAL DISPONIVEL DIA", .17, y+.06),
                         ("160,25" if i == 1 else "151,75", .90, y+.06)])
    page.append(("Saldo da conta corrente", .05, .74))
    return Document(BOOK, PROPERTIES | ({"PF04"} if variant else set()), tuple(page), opening=10000)


NEIGHBORS = (
    Fact("2024-06-03", 1200, "PIX DOC 9101 CASA LAGO AZUL 101"),
    Fact("2024-06-03", 1200, "PIX DOC 9102 LOJA VALE VERDE 102"),
    Fact("2024-06-03", 1200, "PIX DOC 9103 GRUPO VILA NOVA 103"),
    Fact("2024-06-03", 1200, "PIX DOC 9104 REDE SERRA ALTA 104"),
    Fact("2024-06-03", 1200, "PIX AVULSO"),
)


def neighbors(variant):
    page = HEADER + OPENING
    for i, party in enumerate(("CASA LAGO AZUL", "LOJA VALE VERDE", "GRUPO VILA NOVA", "REDE SERRA ALTA", "")):
        y = .28 + .05*i
        page.extend([("12,00", .79, y), ("03/06/2024", .05, y)])
        if not party:
            page.append(("PIX AVULSO", .17, y))
            continue
        page.append(("PIX", .17, y))
        page.append((f"DOC: {9101+i}", .20, y+.012 if variant == 2 else y))
        if variant:
            page.extend((part, .38, y+offset) for part, offset in zip(party.split(), (-.012, 0, .012), strict=True))
        else:
            page.append((party, .38, y))
        page.append((str(101+i), .61, y))
    page.extend([("03/06/2024", .05, .55), ("SALDO TOTAL DISPONIVEL DIA", .17, .55),
                 ("160,00", .90, .55), ("Saldo da conta corrente", .05, .74)])
    return Document(NEIGHBORS, PROPERTIES | {"PF19"} | ({"PF04"} if variant else set()), tuple(page), opening=10000)
