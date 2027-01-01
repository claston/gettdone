"""Small PDF ledgers with independent facts and physical cells."""

from .oracle import Document, Fact, ResumedDocument

PROPERTIES = {
    "timed_return": (1, 3, 6, 9, 10),
    "group_return": (1, 3, 6, 9, 10),
    "business_type": (5, 9, 10, 16, 17, 19),
    "business_empty": (5, 12),
    "business_conflict": (5, 12, 17),
    "components": (9, 10, 19),
    "compensating": (12,),
    "period": (9, 10, 19),
    "ambiguous_year": (12,),
    "daily": (9, 10, 17, 19),
    "retype": (5, 17),
    "empty_type": (5, 12),
    "pending_block": (1, 6),
    "posted_again": (1, 6),
    "short_type": (5, 17),
    "unsigned_fee": (16, 17),
    "resume": (6, 18),
    "portfolio": (6, 18),
    "sparse": (5, 10, 16),
    "carry": (15, 16),
    "print_header": (5, 6, 16),
    "optional_memo": (5, 15, 17),
    "reference": (9, 19),
}
PRINT_HEADER = "08/03/2025, 15:28 Extrato"
BUSINESS = ("Bradesco empresas e negócios", "Extrato", "Data e hora: 11/03/2025", "Busca de lançamentos",
            "Dados da empresa Agência Conta", "Lançamentos")
BUSINESS_HEADER = ("Data", "Descrição", "Documento", "Tipo", "Valor", "Saldo (R$)")
OPERATIONS = ("TED EFETIVADA", "PIX RECEBIDO", "ESTORNO", "RESGATE EFETIVADO",
              "TARIFA", "DÉBITO AUTOMÁTICO", "APLICAÇÃO EFETIVADA")


def statement(s):
    from .cases import codes, money

    props = codes(*PROPERTIES[s.kind])
    n = s.cents
    amount = money(n)
    day, later = "2025-03-03", "2025-03-04"
    first = Fact(day, n, "PIX ALFA")
    account = ("Extrato de conta corrente", "Agência 0010 Conta 90001-1")
    if s.kind in ("timed_return", "group_return"):
        # The second sheet restores two independent movements with zero net.
        # A repeated table heading alone has no effect on the section.
        title = ("Lançamentos efetivados", "Transações efetivadas (2)", "Lançamentos realizados (2):")[s.variant]
        credit = Fact("2026-09-11", 7320, "PIX RECEBIDO FIGO")
        pair = (Fact("2026-09-10", -n, "PIX ENVIADO JACARANDA"),
                Fact("2026-09-10", n, "ESTORNO PIX JACARANDA", reversal=True))
        owner = "Agência: 0001 Conta: 000000"
        if s.kind == "group_return":
            expected = (credit, *pair)
            pages = (("Santander", "Internet Banking Empresarial", owner, "Sexta, 11 de setembro de 2026",
                      "PIX RECEBIDO FIGO CREDITO R$ 73,20", "Agendamentos futuros (0)"),
                     (title, "Quinta, 10 de setembro de 2026", f"PIX ENVIADO JACARANDA DEBITO R$ {amount}",
                      f"ESTORNO PIX JACARANDA CREDITO R$ {amount}"))
        else:
            expected = (*pair, credit)
            header = "Data e Hora Valor(R$) Tipo Descrição"
            pages = (("Extrato bancário por período", "Extrato bancário de 01/09/2026 a 11/09/2026", owner,
                      "Saldo em 11/09/2026 R$ 173,20", header, "11/09/2026 16:30 73,20 PIX RECEBIDO FIGO",
                      "Agendamentos futuros (0)"),
                     (title, header, f"10/09/2026 15:21 {amount} ESTORNO PIX JACARANDA",
                      f"10/09/2026 15:20 - {amount} PIX ENVIADO JACARANDA", "Ainda com dúvidas?",
                      "4003-6338 0800 023 6510"))
    elif s.kind.startswith("business_"):
        expected = (Fact(day, n, "ESTORNO TARIFA", "0012"), Fact(later, -n, "PIX RECEBIDO 1234 CRÉDITO"))
        left = ("03/03/2025", "ESTORNO TARIFA", "0012", "Crédito", amount, "" if s.variant else money(10000 + n))
        right = ("04/03/2025", "PIX RECEBIDO 1234 CRÉDITO", "", "", "-" + amount, "100,00")
        if s.kind == "business_empty":
            expected = None
            right = (*right[:4], amount, "100,00")
        if s.kind == "business_conflict":
            expected = None
            right = (*right[:3], "Crédito", *right[4:])
        head = (*BUSINESS, BUSINESS_HEADER)
        pages = ((*head, left), (BUSINESS_HEADER, right)) if s.variant else ((*head, left, right),)
    elif s.kind in ("components", "compensating"):
        expected = (Fact(day, 187, "Juros aplicados"), Fact(day, n, "Bônus especial"), Fact(day, n, "Bônus especial"))
        start = ("Conta Poupança", "Período MARÇO/2025", "Data Lançamento Valor Saldo",
                 "Saldo total 100,00", "Lançamentos do dia 03/03", "03/03 Juros aplicados 1,87")
        component = ("" if s.variant else "03/03 ") + "Bônus especial " + amount
        closing = 10187 + 2 * n
        end = ("Saldo total " + money(closing),)
        if s.kind == "compensating":
            expected = None
            end = ("Saldo total " + money(closing - 1), "Lançamentos do dia 04/03", "04/03 Saque -1,00",
                   "Saldo total " + money(closing - 100))
        pages = ((*start, component, component, *end),)
    elif s.kind == "period":
        expected = (Fact("2024-02-29", n, "Juros aplicados"),)
        title = "Período FEVEREIRO/2024" if s.variant else "Período: 02/2024"
        head = ("Conta Poupança", "Emissão 01/03/2025", title, "Data Lançamento Valor")
        body = (f"29/02 Juros aplicados {amount}",)
        pages = (head, (title, *body)) if s.variant == 2 else (head + body,)
    elif s.kind == "ambiguous_year":
        expected = None
        pages = (("Conta Poupança", "Período: 01/01/2024 a 31/12/2025", f"08/02 Juros aplicados {amount}"),)
    elif s.kind == "daily":
        expected = (
            Fact(day, n, "Transferência recebida Alfa Projeto Norte"),
            Fact(day, n, "Transferência recebida Beta"),
            Fact(day, -n, "Aplicação RDB"),
            Fact(later, n, "Transferência recebida Beta"),
        )
        head = ("Nubank", "01 DE MARÇO DE 2025 a 31 DE MARÇO DE 2025 VALORES EM R$")
        start = (*head, "Movimentações", f"03 MAR 2025 Total de entradas + {money(2 * n)}",
                 f"Transferência recebida Alfa {amount}")
        end = ("Projeto Norte", f"Transferência recebida Beta {amount}", f"Total de saídas - {amount}",
               f"Aplicação RDB {amount}", f"04 MAR 2025 Total de entradas + {amount}", f"Transferência recebida Beta {amount}")
        cut = s.variant - 1
        pages = (start + end[:cut], head + end[cut:]) if s.variant else (start + end,)
    elif s.kind in ("resume", "portfolio"):
        op = s.memo
        credit = op in OPERATIONS[:4]
        tail = Fact(later, n if credit else -n, op)
        expected = (first, tail) if s.kind == "resume" else (first,)
        cash = (*account, "03/03/2025", first.memo, amount)
        section = ("Fundos de investimento", "Quantidade de cotas Valor da cota", "POSIÇÃO DISPONÍVEL 400,00")
        if s.kind == "portfolio":
            section = ("Posição patrimonial", "Data Ativo Valor da posição", "04/03/2025 FUNDO BETA 400,00")
        end = ("Movimentações em conta corrente", "04/03/2025", op, ("+" if credit else "-") + amount)
        pages = (cash, (*section, *end)) if s.kind == "resume" else (cash, section)
        if not s.variant:
            pages = (cash, end) if s.kind == "resume" else (cash,)
        elif s.variant == 2:
            pages = (cash + section, end) if s.kind == "resume" else (cash + section,)
    elif s.kind == "optional_memo":
        expected = (Fact(day, n, "CREDIT Pagamento Jade"), Fact(later, -901, "DEBIT Recebimento"))
        header = "Date Type Description Memo Amount" if s.variant else "Date Type Description Amount"
        pages = (("Bank statement", "Period", "2025-03-01 - 2025-03-31", "Current Balance", "R$482.76",
                  header, f"{day} CREDIT Pagamento Jade R${amount}", f"{later} DEBIT Recebimento -R$9.01"),)
    elif s.kind == "posted_again":
        head = ("Data", "Tipo", "Histórico", "Valor")
        start = (*account, head, ("03/03/2025", "Crédito", "PIX ALFA", amount))
        end = (head, ("04/03/2025", "Débito", "TARIFA BETA", amount))
        expected = (Fact(day, n, "Crédito PIX ALFA"), Fact(later, -n, "Débito TARIFA BETA"))
        if s.variant == 2:
            start += ("Lançamentos futuros", "Nenhum lançamento futuro")
            end = ("Movimentações em conta corrente", *end)
        elif s.variant:
            start += ("Lançamentos pendentes", head, ("03/03/2025", "Débito", "Compra", "8,00"))
            end = ("Lançamentos efetivados", *end)
        pages = (start, end)
    elif s.kind == "short_type":
        expected = (Fact(day, n, "PIX ALFA C"), Fact(later, -n, "PAGAMENTO CARTÃO CRÉDITO D"))
        pages = ((*account, ("Data", "Histórico", "Tipo", "Valor"),
                  ("03/03/2025", "PIX ALFA", "C", amount),
                  ("04/03/2025", "PAGAMENTO CARTÃO CRÉDITO", "D", amount)),)
    elif s.kind in ("retype", "empty_type", "pending_block"):
        first = Fact(day, 2500, "CREDIT Transfer Alpha")
        debit = s.memo.startswith("Credit")
        kind = "DEBIT" if debit else "CREDIT"
        tail = Fact(later, -n if debit else n, f"{s.memo} {kind}")
        expected = (first, tail)
        if s.kind == "empty_type":
            expected = None
        if s.kind == "pending_block":
            expected = (first,)
        head = ("Date", "Type", "Description", "Amount")
        start = ("Bank Statement", "Account: 123456", head, (day, "CREDIT", "Transfer Alpha", "25.00"))
        value = amount.replace(",", ".")
        if s.kind == "retype":
            end = (("Date", "Description", "Type", "Amount"), (later, s.memo, kind, value))
        else:
            end = (head, (later, "" if s.kind == "empty_type" else kind, s.memo, value))
            if s.kind == "pending_block":
                end = ("Pending transactions", *end)
        pages = (start, end) if s.variant else (start + end,)
    else:
        reference = s.kind == "reference"
        if reference:
            first = Fact(day, n, s.memo)
            second = Fact(day, n, "PIX BETA 0007", "0007")
        else:
            second = Fact(later, -n, "TARIFA BETA")
        expected = (first, second)
        balance = money(10000 + n)
        if reference:
            header = ("Data", "Histórico", "Documento", "Valor", "Saldo")
            rows = (("03/03/2025", first.memo, "", amount, balance),
                    ("03/03/2025", "PIX BETA", second.ref, amount, money(10000 + 2 * n)))
            pages = ((*account, header, *rows),)
        else:
            header = ("Data", "Histórico", "Valor", "Saldo")
            left = ("03/03/2025", first.memo, amount, balance)
            right = ("04/03/2025", second.memo, "-" + amount, "100,00")
            if s.kind == "unsigned_fee":
                header = (*header[:3], "Saldo disponível")
                if s.variant:
                    right = (*right[:2], amount, "100,00")
            if s.kind == "sparse" and s.variant:
                header = ("Data", "Histórico", "Movimento", s.header)
                left = (*left[:-1], "")
                if s.variant == 2:
                    header, left, right = [(*r[:2], r[3], r[2]) for r in (header, left, right)]
            middle = (("03/03/2025", "SALDO TRANSPORTADO", "", balance),) if s.kind == "carry" and s.variant else ()
            pages = ((*account, header, left), (header, *middle, right))
            if s.kind == "print_header":
                stamp = (PRINT_HEADER,) if s.variant else ()
                pages = ((*account, header, left, right, *stamp, "about:blank 1/1"),)
    if expected:
        props |= codes(13, 14, 20)
    if s.variant:
        props |= codes(4)
    if s.kind in ("timed_return", "group_return"):
        timed = s.kind == "timed_return"
        cells = ((2, 4), (2, 3), (1, 6)) if timed else ((1, 5), (2, 3), (2, 4))
        return ResumedDocument(expected, props, pages, cells=cells, descending=timed)
    return Document(expected, props, pages)


def positioned(pages):
    """Map logical cells to anchors. Empty cells still consume their column."""
    result = []
    for page in pages:
        cells = []
        for i, row in enumerate(page):
            if row == PRINT_HEADER:
                # Browser writes the visual header after the table.
                cells.append((28, 792, row))
                continue
            if row == "about:blank 1/1":
                cells.append((28, 18, row))
                continue
            if isinstance(row, str):
                row = (row,)
            xs = {1: (28,), 4: (28, 120, 310, 470), 5: (28, 120, 270, 385, 485),
                  6: (24, 99, 264, 351, 433, 524)}[len(row)]
            cells.extend((x, 770 - 16 * i, text) for x, text in zip(xs, row, strict=True) if text)
        result.append(cells)
    return result
