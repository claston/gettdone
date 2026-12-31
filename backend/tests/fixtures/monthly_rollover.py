"""Fictional monthly ledger. Expected facts are independent of the OCR graph."""
from app.application.textract_extraction_mapper import map_textract_blocks_to_extraction
from tests.h3_finance.ocr_graph import geometry, text_graph

OPENING = 21000
CLOSING = 28600
BOOK = (
    ("2032-12-30", 3800, "CRÉDITO HORTA", "5012345", 1),
    ("2032-12-30", -1400, "COMPRA LINHO LOJA TESTE 30/12", "5012346", 1),
    ("2032-12-30", 1400, "ESTORNO LINHO", "5012347", 2),
    ("2033-01-02", 3800, "CRÉDITO HORTA", "5012345", 2),
)


def graph(*, fault="", reverse=False, dated=True, scale=1, tilt=0, continuation=True, extra=()):
    cells = []

    def put(page, top, *values):
        for left, text in values:
            if text:
                box = geometry(left, top * scale + left * tilt, min(.96 - left, .009 * len(text)), .012 * scale)
                cells.append(dict(Id=f"c{len(cells)}", Page=page, BlockType="LINE", Text=text, Geometry=box, Confidence=99))

    def columns(page, top, document="N.DOCTO"):
        put(page, top, (.10, "DIA"), (.23, "HISTÓRICO"), (.53, document), (.78, "VALOR"))

    for page in (1, 2):
        put(page, .03, (.08, "Bradesco"), (.38, "Extrato Mensal"))
        put(page, .88, (.49, "Página:"), (.61, "1" if fault == "pagination" else str(page)), (.68, "de"), (.75, "2"))
    put(1, .07, (.12, "REDE BRADESCO CONSULTA DE SALDO"))
    put(1, .10, (.12, "AGÊNCIA 5432 CONTA 123456-9"))
    put(1, .14, (.40, "Novembro/2032"))
    columns(1, .17, "N. DOCTO")
    put(1, .20, (.10, "31" if fault == "opening" else "28" if dated else ""), (.23, "SALDO ANTERIOR"), (.78, "210,00"))
    put(1, .26, (.40, "Dezembro/2032"))
    columns(1, .29)
    put(1, .33, (.10, "30"), (.23, "CRÉDITO HORTA"), (.53, "5012345"), (.78, "38,00"))
    put(1, .40, (.23, "COMPRA LINHO 5012346"), (.78, "14,00" if fault == "split" else "14,00-"))
    if fault == "split":
        put(1, .40, (.85, "-"))
    if fault == "account":
        put(2, .065, (.13, "AGÊNCIA 5432 CONTA 999999-8"))
    if continuation:
        put(2, .10, (.23, "LOJA TESTE"), (.60, "30/12"))
    else:
        put(1, .43, (.23, "LOJA TESTE 30/12"))
        put(1, .49, (.23, "SALDO EM"), (.53, "30/12"), (.78, "234,00"))
    put(2, .15, (.10, "" if continuation else "30"), (.23, "ESTORNO LINHO"), (.53, "5012347"), (.78, "14,00"))
    put(2, .19, (.23, "SALDO EM 30/12"), (.78, "248,01" if fault == "mismatch" else "248,00"))
    if fault not in ("missing_month", "plausible"):
        put(2, .26, (.40, "Janeiro/2034" if fault == "gap" else "Janeiro/2033"))
    columns(2, .29)
    printed = "" if fault == "missing_day" else "31" if fault == "plausible" else "02"
    put(2, .34, (.10, printed), (.23, "CRÉDITO HORTA"), (.53, "5012345"), (.78, "38,00"))
    put(2, .39, (.23, "SALDO EM"), (.53, "31/12" if fault == "plausible" else "02/01"), (.78, "286,00"))
    for page, top, *fields in extra:
        put(page, top, *fields)
    cells.sort(key=lambda cell: (cell["Page"], cell["Geometry"]["BoundingBox"]["Top"]))
    blocks = text_graph(cells)
    return tuple(reversed(blocks)) if reverse else blocks


def extraction(**options):
    return map_textract_blocks_to_extraction(document_hash="synthetic", blocks=graph(**options))
