"""Independent posting books. The chronological preview may reverse physical order."""
from dataclasses import dataclass

from .oracle import Bounds, Fact, ScopedDocument


@dataclass(frozen=True)
class NarrativeDocument(ScopedDocument):
    pages: tuple = ()
    physical: tuple = ()
    validated: bool = False


def ledger(kind, variant):
    from .cases import codes

    props = codes(4) if variant else codes()
    if kind == "narrative":
        book = (Fact("2025-04-11", -3699, "PAGAMENTO REF 04 DE ABRIL DE 2025"),
                Fact("2025-04-11", 3699, "ESTORNO REF 15 DE ABRIL DE 2025"))
        first = ("Santander", "Internet Banking Empresarial", "Sexta, 11 de abril de 2025",
                 "PAGAMENTO REF. 04 DE ABRIL DE 2025 DÉBITO R$ 36,99")
        last = ("ESTORNO REF. 15 DE ABRIL DE 2025 CRÉDITO R$ 36,99",)
        pages = (first, ("Emitido em 14 de abril de 2025", *last)) if variant else (first + last,)
        return NarrativeDocument(book, props | codes(13, 20, 30), pages, pages=(1, 1 + variant), physical=book)
    if kind == "footer":
        book = (Fact("2025-04-09", -3699, "PIX ENVIADO BURITI"),
                Fact("2025-04-11", 153209, "PIX RECEBIDO ARATICUM"))
        header = "Data e Hora Valor(R$) Tipo Descrição"
        first = ("Extrato bancário por período", "Saldo em 11/04/2025 R$ 1.640,90", header,
                 "11/04/2025 19:00 1.532,09 Pix recebido ARATICUM",
                 "Extrato bancário de 01/04/2025 a 11/04/2025")
        contact = ("Ainda com dúvidas?", "4003-6338 0800 023 6510")
        last = ("09/04/2025 10:04 - 36,99 Pix enviado BURITI", *contact)
        pages = (first + contact, (header, *last)) if variant else (first + last,)
        return NarrativeDocument(book, props | codes(21, 31), pages, bounds=Bounds(14580, 164090, "2025-04-11"),
                                 pages=(1 + variant, 1), physical=book[::-1])

    book = (Fact("2025-04-10", 153209, "PIX RECEBIDO CAJAMANGA", "010001"),
            Fact("2025-04-10", -3699, "PIX ENVIADO GRAVIOLA REF SALDO DO DIA", "010002"),
            Fact("2025-04-10", 3699, "ESTORNO PIX JATOBA", "010003"))
    header = ("Banco do Brasil", "Extrato de Conta Corrente", "Cliente: EMPRESA FICTÍCIA",
              "Agência: 0001-0 Conta: 000012-0", "Período: 01 a 30/04/2025", "Dia Lote Documento Histórico Valor")
    first = (*header, "31/03/2025 Saldo Anterior 150,00 (+)",
             "10/04/2025 14397 010001 PIX RECEBIDO CAJAMANGA 1.532,09 (+)")
    last = ("10/04/2025 14397 010003 ESTORNO PIX JATOBA 36,99 (+)",
            "10/04/2025 13105 Saldo do dia 1.682,09 (+)", "30/04/2025 S A L D O 1.682,09 (+)")
    if variant:
        pages = ((*first, "10/04/2025 13105 010002 PIX ENVIADO GRAVIOLA 36,99 (-)",
                  "REF. SALDO DO DIA", "Página: 1/2"), (*header, *last, "Página: 2/2"))
    else:
        pages = ((*first, "10/04/2025 13105 010002 PIX ENVIADO GRAVIOLA REF. SALDO DO DIA 36,99 (-)", *last),)
    return NarrativeDocument(book, props | codes(13, 20, 32), pages, account="000012-0",
                             bounds=Bounds(15000, 168209, "2025-04-30"), pages=(1, 1, 1 + variant),
                             physical=book, validated=True)
