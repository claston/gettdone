"""Ordered cash book before rendering. Coordinates are synthetic, in page units."""

from random import Random

from app.application.textract_extraction_mapper import map_textract_blocks_to_extraction

from .oracle import Bounds, Document, Fact, PaginatedDocument

HEAD = ("Data", "Lançamento", "Dcto.", "Crédito (R$)", "Débito (R$)", "Saldo (R$)")
LEFT = (.07, .19, .44, .57, .70, .85)


def second(dated=False):
    rows = [HEAD, ("04/06/2032", "SALDO ANTERIOR", "", "", "", "56,00"),
            ("05/06/2032" if dated else "", "PIX FAROL", "000071", "21,37", "", "77,37"),
            ("06/06/2032", "PIX AREIA", "000079", "", "-3,00", "74,37"),
            ("Total", "", "", "21,37", "-3,00", "74,37")]
    return [(2, t, x, .12 + i*.03) for i, row in enumerate(rows) for t, x in zip(row, LEFT) if t]


def columns(kind, variant, cents):
    from .cases import codes, money

    book = (Fact("2032-06-04", cents, "PIX FAROL", "000071"),
            Fact("2032-06-04", -825, "PAGAMENTO LAGO", "000072"),
            Fact("2032-06-04", -825, "PAGAMENTO LAGO", "000073"))
    split = variant == 3
    page = 2 if split else 1
    props = codes(5, 9, 10, 13, 15, 16, 19, 20, 21)
    if variant:
        props |= codes(4)
    if split:
        props |= codes(24)
    cells = [(1, "Bradesco Net Empresa", .08, .025), (1, "Extrato / Últimos Lançamentos", .28, .05),
             (1, "Extrato de: Ag: 1234 | CC: 12345-6", .08, .09)]

    def row(p, y, *values):
        cells.extend((p, value, x, y) for x, value in zip(LEFT, values) if value)

    row(1, .15, *HEAD)
    row(1, .19, "03/06/2032", "SALDO ANTERIOR", "", "", "", "120,00")
    row(1, .22, "04/06/2032", "PIX FAROL", "000071", money(cents), "", money(12000 + cents))
    if split:
        row(2, .15, *HEAD)
    row(page, .244, "", "PAGAMENTO")
    if variant == 1:
        cells[-2], cells[-1] = cells[-1], cells[-2]
    row(page, .256, "", "LAGO")
    row(page, .25, "", "", "000072", "", "-8,25", money(11175 + cents))
    row(page, .28, "", "PAGAMENTO LAGO", "000073", "", "-8,25", money(10350 + cents))
    row(page, .31, "Total", "", "", money(cents), "-16,50", money(10350 + cents))
    if kind == "missing_value":
        cells.remove((1, "-8,25", .70, .25))
        return Document(None, codes(5, 12, 16), tuple(cells))
    if kind == "after_total":
        row(1, .36, "05/06/2032", "PIX SOL", "000074", "9,00", "", money(11250 + cents))
        return Document(None, codes(6, 12), tuple(cells))
    if kind == "additional":
        cells.extend(second())
        row(2, .32, "Saldos de investimentos")
        row(2, .36, "06/06/2032", "SALDO INVESTIMENTO", "", "", "", "900,00")
        props |= codes(6, 11, 14, 18)
    if variant in (2, 3):
        cells = [(p, t, x, y + x * (.022 if p == 1 else -.016)) for p, t, x, y in cells]
        Random(41).shuffle(cells)
    return PaginatedDocument(book, props, tuple(cells), account="12345-6", bounds=Bounds(12000, 10350 + cents, book[-1].day),
                             pages=(1, page, page))


def extraction(cells):
    blocks = [{"BlockType": "LINE", "Page": page, "Text": text, "Id": str(i), "Confidence": 99,
               "Geometry": {"BoundingBox": {"Top": y - .004, "Left": x, "Height": .008, "Width": .075}}}
              for i, (page, text, x, y) in enumerate(cells)]
    return map_textract_blocks_to_extraction(document_hash="synthetic-columns", blocks=blocks)
