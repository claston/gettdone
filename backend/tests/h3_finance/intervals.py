"""A daily control can be wrong while every posting remains exact."""
from .oracle import Bounds, Fact, IntervalDocument

BOOK = (
    Fact("2032-04-02", 1130, "PIX RECEBIDO CASA LIMA", "601"),
    Fact("2032-04-03", -315, "TARIFA", "602"),
    Fact("2032-04-03", -315, "TARIFA", "603"),
)


def ledger(kind, wrap):
    page = [("Extrato de Conta Corrente", .05, .03), ("Cliente: LOJA MODELO", .05, .06),
            ("Período: 01 a 30/04/2032", .05, .09), ("Agência 1234 Conta 56789-0", .55, .09),
            ("Lançamentos", .05, .12), ("Dia", .05, .16), ("Lote", .18, .16),
            ("Documento", .28, .16), ("Histórico", .47, .16), ("Valor", .92, .16)]

    def line(day, y, memo, value, ref=""):
        page.extend([(day + "/04/2032", .05, y), (value, .87, y)])
        if ref:
            page.append((ref, .28, y))
        for i, part in enumerate(memo):
            page.append((part, .47, y + (i - (len(memo)-1)/2)*.014))

    anchored = kind != "unanchored"
    if anchored:
        line("01", .22, ["Saldo anterior"], "10,00 (+)")
    line("02", .30, ["PIX RECEBIDO", "CASA LIMA"] if wrap else ["PIX RECEBIDO CASA LIMA"], "11,30 (+)", "601")
    line("02", .38, ["Saldo do dia"], "21,31 (+)" if kind == "offsetting" else "21,30 (+)")
    line("03", .46, ["TARIFA"], "3,15 (-)", "602")
    line("03", .54, ["TARIFA"], "3,15 (-)", "603")
    line("30", .62, ["Saldo"], "15,01 (+)" if not anchored else "15,00 (+)")
    props = frozenset({"PF09", "PF10", "PF13", "PF19", "PF20", "PF21", "PF23"})
    return IntervalDocument(BOOK, props | ({"PF04"} if wrap else set()), tuple(page),
                            bounds=Bounds(1000, 1500, "2032-04-30") if anchored else Bounds(None, None, None),
                            checks=2 if anchored else 1, differences={"anchored": 0, "unanchored": 1, "offsetting": 2}[kind],
                            validated=kind == "anchored")
