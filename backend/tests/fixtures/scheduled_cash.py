"""Fictional cash book, oldest first. The statement prints it in reverse."""

from datetime import date, timedelta

from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf

HEADER = ("Extrato de conta corrente", "Agência 1234 Conta 123456-8", "Período: 01/01/2026 a 15/02/2026")
COLUMNS = "Data do movimento Descrição Valor (R$)"
POSTED = "Movimentações efetivadas"
FUTURE = "Lançamentos futuros"
INITIAL = 800_000


def currency(cents):
    units, fraction = divmod(abs(cents), 100)
    return ("-" if cents < 0 else "+") + f"{units},{fraction:02}"


def days():
    balance = INITIAL
    for offset in range(34):
        day = date(2026, 1, 1) + timedelta(days=offset)
        # Exact repeats are intentional. A reference in a memo is not a document column.
        entries = [("PIX ENVIADO LOJA LIMA", -1750), ("PIX ENVIADO LOJA LIMA", -1750),
                   ("PIX RECEBIDO OFICINA SOL", 13590 + offset), ("TARIFA DE SERVIÇO", -307)]
        if offset < 8:
            entries.append(("DEPÓSITO MERCADO AZUL", 2017))
        balance += sum(amount for _, amount in entries)
        yield day, entries, balance


def sample():
    """Return native PDF bytes and occurrence-level facts independent of the converter."""
    pages = [[*HEADER, FUTURE, COLUMNS]]
    for n in range(8):
        pages[0].append(f"{4+n:02}/02/2026 PIX ENVIADO LOJA LIMA -17,50")
    pages[0].extend((POSTED, COLUMNS))
    expected = []
    for index, (day, entries, balance) in enumerate(reversed(list(days()))):
        if index in (3, 6, 9, 12, 15, 18, 21, 24, 27, 30):
            pages.append([*HEADER, POSTED, COLUMNS])
        pages[-1].append(f"Saldo do dia {day:%d/%m/%Y} R$ {currency(balance)}")
        for memo, cents in reversed(entries):
            pages[-1].append(f"{day:%d/%m/%Y} {memo} {currency(cents)}")
            if memo.startswith(("PIX RECEBIDO", "TARIFA")):
                extra = f"Referência lote {day:%d%m} da filial Norte"
                pages[-1].append(extra)
                memo += " " + extra
            expected.append((day.isoformat(), cents, memo, None, len(pages), None))
    pages[-1].append(f"Saldo do dia 31/12/2025 R$ {currency(INITIAL)}")
    for page, lines in enumerate(pages, 1):
        lines.append(f"Página {page} de {len(pages)}")
    return generate_native_text_pdf(tuple(map(tuple, pages))), expected
