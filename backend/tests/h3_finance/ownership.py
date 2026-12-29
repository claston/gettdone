"""Synthetic two-date ledger. Freeze the book and the printed source of each value."""
from dataclasses import dataclass
from unittest.mock import patch

from .oracle import Document, Fact

CASES = ("binding", "wrong_sign", "lost_cell", "double_sign", "opposite_type", "wrong_row",
         "second_value", "position_collision", "other_account", "scheduled", "missing_memo",
         "missing_type", "currency_loss", "other_page", "damaged_cent", "unlabelled")


@dataclass(frozen=True)
class OwnershipDocument(Document):
    cells: tuple[tuple[int, int], ...] = ()
    checks: int = 0
    mismatch: bool = False


def ledger(kind="binding", variant=0, credit=5000):
    from .cases import codes, money

    book = (Fact("2033-04-03", credit, "ENTRADA SOL"),
            Fact("2033-04-04", -1234, "PAGAMENTO LAGO"),
            Fact("2033-04-04", -766, "PAGAMENTO VENTO"))
    if variant == 5:
        book += (book[-1],)
    if variant == 6:
        book = (book[0], Fact(book[1].day, -1234, "PAGAMENTO LIMITE R 23 45"), book[2])
    debit = 2766 if variant == 5 else 2000
    controls = 10000 + credit
    header = ("C6 BANK", "Agência: 0001 Conta: 742531", "Abril 2033 (01/04/2033 30/04/2033)",
              "Entradas: R$ " + money(credit), "Saídas: R$ " + money(debit),
              "Data lançamento Data contábil Tipo Descrição Valor")
    cells = [(1, text, .04, .03 + i * .024, None) for i, text in enumerate(header)]
    page = 2 if variant == 4 else 1

    def row(p, y, *items, owner=None):
        for i, (x, t) in enumerate(zip((.04, .21, .38, .54, .83), items, strict=True)):
            if t:
                cells.append((p, t, x, y, owner if i == 4 else None))

    row(1, .21, "03/04", "04/04", "Entrada", "SOL", "R$ " + money(credit), owner=0)
    row(1, .26, "Saldo do dia 03/04/33", "", "", "", "R$ " + money(controls))
    field = {"wrong_sign": "R$ 12,34", "lost_cell": "", "double_sign": "--R$ 12,34",
             "second_value": "-R$ 12,34 R$ 2,00", "currency_loss": "-0$ 12,34",
             "damaged_cent": "-R$ 12,3?"}.get(kind, "-R$ 12,34")
    label = {"opposite_type": "Entrada", "missing_type": ""}.get(kind, "Pagamento")
    memo = "" if kind == "missing_memo" else "LIMITE R$ 23,45" if variant == 6 else "LAGO"
    if kind in ("other_account", "scheduled"):
        cells.append((1, "Conta: 567890" if kind == "other_account" else "Agendamentos futuros", .04, .285, None))
    row(page, .32, "04/04", "04/04", label, memo, field, owner=1)
    row(page, .37, "04/04", "05/04", "Pagamento", "VENTO", "-R$ 7,66", owner=2)
    if variant == 5:
        row(page, .42, "04/04", "05/04", "Pagamento", "VENTO", "-R$ 7,66", owner=3)
    row(page, .48, "SaIdo do dia 04/04/33" if kind in ("currency_loss", "lost_cell") else "Saldo do dia 04/04/33",
        "", "", "", "R$ " + money(controls - debit + int(variant == 3)))
    if kind == "unlabelled":
        cells = [c for c in cells if not c[1].startswith("Saldo do dia 04")]
    a, b = (next((i for i, c in enumerate(cells) if c[4] == k), None) for k in (1, 2))
    if kind == "wrong_row":
        cells[a], cells[b] = (*cells[a][:3], .37, 1), (*cells[b][:3], .32, 2)
    if kind == "position_collision":
        cells[b] = (*cells[b][:3], .48, 2)
    if kind == "other_page":
        cells[a] = (2, *cells[a][1:])
    if variant == 1:
        cells[a], cells[b] = cells[b], cells[a]
    if variant == 2:
        cells[a:a+1] = [(1, "-R$", .83, .32, None), (1, "12,34", .87, .32, 1)]
    if variant == 8:
        # Reversed object order puts a balance label next to another
        # amount by chance. The printed rows have not changed.
        cells.reverse()
    blocks, owners, indices, table_ids = [], {}, {}, []
    for i, (p, text, x, y, owner) in enumerate(cells):
        indices[p] = indices.get(p, 0) + 1
        if owner is not None:
            owners[owner] = p, indices[p]
        box = dict(Left=x, Top=y - .005 + (.022*x if variant == 2 else 0), Height=.01, Width=.007*len(text))
        line = dict(Id=f"l{i}", Page=p, BlockType="LINE", Text=text, Confidence=99, Geometry=dict(BoundingBox=box))
        if variant == 1:
            word = dict(line, Id=f"w{i}", BlockType="WORD")
            blocks.append(word)
            line["Relationships"] = [dict(Type="CHILD", Ids=[word["Id"]])]
            if y in (.21, .32, .37):
                # Physical row identity is independent of LINE stream order.
                row = (.21, .32, .37).index(y) + 1
                col = (.04, .21, .38, .54, .83).index(x) + 1
                table_ids.append(f"c{i}")
                blocks.append(dict(line, Id=f"c{i}", BlockType="CELL", RowIndex=row, ColumnIndex=col))
        blocks.append(line)
    if table_ids:
        blocks.append(dict(Id="table", Page=1, BlockType="TABLE", Relationships=[dict(Type="CHILD", Ids=table_ids)]))
    data = ("analysis" if variant in (1, 7) else "text", tuple(blocks))
    if kind != "binding":
        return OwnershipDocument(None, codes(12, 27), data)
    props = codes(5, 9, 10, 13, 16, 19, 20, 27)
    if variant in (1, 2, 4, 7, 8):
        props |= codes(4)
    return OwnershipDocument(book, props, data, account="742531",
                             cells=tuple(owners[i] for i in range(len(book))), checks=3, mismatch=variant == 3)


def gateway_parser(rows):
    import os

    from app.application import pdf_parser

    mode, blocks = rows

    def parse(*args, **kwargs):
        with patch.dict(os.environ, TEXTRACT_ENABLED="true", TEXTRACT_FORCE="true", PDF_OCR_ENABLED="false",
                        TEXTRACT_TEMP_BUCKET="unused"), patch.object(pdf_parser.TextractGateway, "analyze_pdf") as gateway:
            gateway.return_value = dict(blocks=blocks, page_count=max(b["Page"] for b in blocks),
                                        metrics={"textract_mode": mode}, document_hash="synthetic")
            try:
                return pdf_parser.parse_pdf_transactions(*args, **kwargs)
            finally:
                gateway.assert_called_once()
    return parse
