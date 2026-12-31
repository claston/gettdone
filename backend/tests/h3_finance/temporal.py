"""Printed days and day-end controls. No date is inferred from a balance."""
from dataclasses import dataclass, replace

from .ocr_graph import text_graph
from .oracle import Document, Fact

BOOK = (Fact("2026-09-02", 4695, "PIX NINHO", "4000000"),
        Fact("2026-09-03", -424, "PIX FREVO", "4000001"),
        Fact("2026-09-03", 424, "PIX CEDRO", "4000002"))
HEADER = (("bradesco", .11, .03), ("Extrato Mensal", .11, .05),
          ("REDE BRADESCO CONSULTA DE SALDO", .11, .07), ("AGENCIA 0000 CONTA 000000-0", .11, .09),
          ("Setembro/2026", .11, .11), ("DIA", .08, .14), ("HISTORICO", .18, .14),
          ("N.DOCTO", .55, .14), ("VALOR", .79, .14))


@dataclass(frozen=True)
class DatedDocument(Document):
    cells: tuple = ()
    mismatch: bool = False
    day_boxes: tuple = ()


def monthly(*, top=.34, left=.08, scale=1, slope=0, reverse=False, grouped=False, split=False,
            missing=False, mismatch=False, extra=(), last=.4):
    lines = [(1, *item) for item in HEADER]
    lines.extend([(1, "SALDO ANTERIOR", .18, .18), (1, "1.000,00", .79, .18),
                  (1, "02", .08, .24), (1, "PIX NINHO", .18, .24), (1, "4000000", .55, .24),
                  (1, "46,95", .79, .24), (1, "SALDO EM", .18, .28), (1, "02/09", .55, .28),
                  (1, "1.046,96" if mismatch else "1.046,95", .79, .28)])
    if not missing:
        lines.append((1, "03", left, top))
    lines.extend([(1, "PIX FREVO", .18, .34), (1, "4000001", .55, .34), (1, "4,24-", .79, .34)])
    lines.extend(extra)
    page = 2 if split else 1
    if split:
        lines.extend((2, *item) for item in HEADER)
    if not grouped:
        lines.append((page, "03", .08, last))
    lines.extend([(page, "PIX CEDRO", .18, last), (page, "4000002", .55, last),
                  (page, "4,24", .79, last), (page, "SALDO EM", .18, .44),
                  (page, "03/09", .55, .44), (page, "1.046,95", .79, .44)])
    if reverse:
        lines.reverse()
    blocks, counts, owners = [], {}, {}
    for i, (p, text, x, y) in enumerate(lines):
        counts[p] = counts.get(p, 0) + 1
        if text in ("46,95", "4,24-", "4,24"):
            owners[text] = (p, counts[p])
        box = dict(Left=x, Top=y * scale + x * slope, Height=.006 * scale, Width=.04)
        blocks.append(dict(Id=f"l{i}", Page=p, BlockType="LINE", Text=text, Confidence=99,
                           Geometry=dict(BoundingBox=box)))
    return ("text", tuple(blocks)), tuple(owners[t] for t in ("46,95", "4,24-", "4,24"))


def ledger(kind, variant):
    from .cases import codes

    if kind in ("day_tie", "day_missing"):
        rows, _ = monthly(top=.37, missing=kind == "day_missing")
        return DatedDocument(None, codes(12, 29), rows)
    options = ({}, dict(top=.335), dict(top=.345), dict(left=.11, top=.337, reverse=True),
               dict(grouped=True, split=True, slope=.018, scale=.8), dict(top=.345, last=.358, scale=1.4),
               dict(top=.328), dict(top=.352, reverse=True))
    mismatch = kind == "day_mismatch"
    params = options[variant]
    rows, cells = monthly(**params, mismatch=mismatch)
    # Expected links are fixed by the printed book, independently of the
    # arrival order of the LINE objects. A blank continuation has no new day.
    def box(x, y):
        return (1, x, y * params.get("scale", 1) + x * params.get("slope", 0))

    days = (box(.08, .24), box(params.get("left", .08), params.get("top", .34)),
            None if params.get("grouped") else box(.08, params.get("last", .4)))
    props = codes(9, 13, 20, 29) | (codes(4) if variant else codes())
    return DatedDocument(BOOK, props, rows, opening=100000, cells=cells, mismatch=mismatch, day_boxes=days)


def linked_day(variant):
    """Reuse the printed day offset of PF29 with PAGE, LINE and WORD evidence."""
    doc = ledger("day", 6 if variant else 0)
    return replace(doc, rows=("text", text_graph(doc.rows[1])))
