"""Fictional ledgers. Build the expected occurrences before laying out the PDF."""
from dataclasses import dataclass
from datetime import date

from app.application.document_extraction_models import ExtractedLine, ExtractedPage, RawDocumentExtraction
from tests.fixtures.statement_issuer import amount


@dataclass(frozen=True)
class Entry:
    day: str
    cents: int
    memo: str
    reference: str | None
    position: int | None
    page: int


def btg_book(count=28):
    return [Entry(f"2034-01-{2 + i // 4:02}", v, "PIX LOJA AZUL" if v < 0 else "PIX RECEBIDO",
                  None, None, 2 if i < count // 2 else 1)
            for i in range(count) for v in [(-179, -179, 512, 283)[i % 4]]]


def _date(day):
    return date.fromisoformat(day).strftime("%d/%m/%Y")


def btg_pages(book, dash="-"):
    period = "Período de 01/01/2034 a 31/01/2034"
    incoming = sum(max(f.cents, 0) for f in book)
    outgoing = sum(max(-f.cents, 0) for f in book)
    summary = ["Resumo do saldo", "Saldo total", f"Saldo de abertura 01/01/2034 {dash}",
               f"Saldo de fechamento 31/01/2034 {dash}", "Saldo bloqueado 02/02/2034 R$ 0,00",
               "Total de entradas R$ " + amount(incoming, False),
               "Total de saídas R$ " + amount(outgoing, False), "Lançamentos", period]
    pages = []
    for number in (1, 2):
        lines = list(summary) if number == 1 else []
        lines.append("Data de lançamento Descrição do lançamento Entradas/Saídas Saldo")
        if number == 1:
            lines.append(f"31/01/2034 Saldo de fechamento {dash}")
        for f in reversed(book):
            if f.page != number:
                continue
            sign = "- " if f.cents < 0 else ""
            lines.extend([f"{_date(f.day)} {f.memo}", f"{sign}R$ {amount(abs(f.cents), False)} {dash}"])
        if number == 2:
            lines.append(f"01/01/2034 Saldo de abertura {dash}")
        lines.extend(["Extrato conta corrente", period,
                      "Banco 208 · Agência 0012 · Conta 00072841 · PDF gerado em 02/02/2034",
                      f"© 2034 BTG Pactual. {number} / 2"])
        pages.append(lines)
    return pages


def bb_book(count=88):
    opening = position = 57000
    book = []
    for i in range(count):
        delta = (-213, -213, 781, 159, -157)[i % 5]
        position += delta
        memo = "Pix enviado" if delta < 0 else "Pix recebido"
        if i in (5, 23):
            memo += " MERCADO LARANJA"
        book.append(Entry(f"2034-01-{2 + i // 4:02}", delta, memo, f"00.{310000 + i}",
                          position if i % 5 == 2 else None, 1 + i // 22))
    return opening, book, position


def bb_pages(book, opening, closing, *, appendix=True, split=True):
    header = ["Banco do Brasil", "Consultas - Extrato de conta corrente", "Cliente - Conta atual",
              "Agência 0217-2", "Conta corrente 000381-4 LOJA FICTICIA", "Lançamentos"]
    pages = [[(18, 775 - i * 14, s) for i, s in enumerate(header)]]
    pages[0].extend([(20, 680, "Dt. balancete"), (111, 680, "Dt. movimento"), (181, 680, "Ag. origem"),
                     (226, 680, "Lote"), (260, 680, "Histórico"), (383, 680, "Documento"),
                     (462, 680, "Valor R$"), (538, 680, "Saldo")])
    pages[0].extend([(20, 660, "31/12/2033"), (260, 660, "000 Saldo Anterior"), (539, 660, amount(opening, True))])
    y = 640
    for i, f in enumerate(book):
        if f.page > len(pages):
            pages.append([])
            y = 765
        row = pages[-1]
        row.append((20, y, "03/01/2034" if i == 3 else _date(f.day)))
        if i < 6:
            row.append((111, y, _date(f.day)))
        code = "144 " if f.cents < 0 else "821 "
        row.extend([(182, y, "0000"), (226, y, "13105"), (260, y, code + f.memo.split(" MERCADO")[0]),
                    (384, y, f.reference), (463, y, amount(f.cents, True))])
        if f.position is not None:
            row.append((539, y, amount(f.position, True)))
        if "MERCADO" in f.memo:
            row.append((260, y - 10, "MERCADO LARANJA"))
        y -= 23
    last = pages[-1]
    last.extend([(20, y, "31/01/2034"), (226, y, "00000"), (539, y, amount(closing, True))])
    if split:
        last.extend([(260, y, "999"), (284, y - 7, "S A L D O")])
    else:
        last.append((260, y, "999 S A L D O"))
    if appendix:
        last.extend([(20, y - 31, "Lançamentos futuros"), (20, y - 48, "Data"),
                     (260, y - 48, "Histórico"), (462, y - 48, "Valor R$"),
                     (20, y - 68, "05/02/2034"), (260, y - 68, "Pagamento"), (463, y - 68, "91,23 D")])
    return pages


def inactive_lines():
    return ["Extrato exportado no dia 2 de janeiro de 2035 às 14:06", "C6 BANK",
            "Agência: 0002 Conta: 00419307", "Extrato", "Período 01/12/2034 a 31/12/2034",
            "Saldo do dia 02/01/2035", "R$ 0,00", "Dezembro 2034 (01/12/2034 31/12/2034)",
            "Entradas:", "R$ 0,00", "Saídas:", "R$ 0,00", "Sem lançamentos no mês",
            "Informações sujeitas a alteração até o final do dia"]


def textract(*pages):
    return RawDocumentExtraction("aws_textract", "synthetic", [
        ExtractedPage(p, lines=[ExtractedLine(f"p{p}l{i}", p, i, text, confidence=99,
            bbox={"left": .06, "top": .03 + i * .025, "height": .014, "width": .65})
            for i, text in enumerate(lines, 1)]) for p, lines in enumerate(pages, 1)], {})
